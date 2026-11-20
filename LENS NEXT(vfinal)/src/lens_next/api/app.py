"""API HTTP v1 do núcleo. A interface (frontend/) consome exclusivamente estas rotas (ADR-0001)."""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
from contextlib import asynccontextmanager
from typing import Any, Literal
from urllib.parse import quote

from pydantic import BaseModel, Field

from fastapi import FastAPI, File, Form, Header, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import APP_ID, __version__
from ..acquisition import SUPPORTED_FORMATS, sniff_format
from ..capabilities import allowed_script_hints, describe, script_catalog
from ..config import EDITABLE_FIELDS, SUPPORTED_LANGUAGE_CANDIDATES
from ..contracts import JobState
from ..errors import DocumentTooLarge, InvalidDocument, InvalidOption, LensError, NotFound
from ..export import export_result
from ..jobs import is_job_id
from ..logging_setup import get_logger, recent_records
from ..paths import FRONTEND_DIR, PROJECT_ROOT
from ..services import Services
from ..system.hardware import memory_snapshot
from ..system.runtime import Maintenance
from .security import make_guard

API_PREFIX = "/api/v1"
_CHUNK = 1 << 20


class LlmReviewRequest(BaseModel):
    consent: bool = False
    mode: Literal["auto", "selective", "contextual"] | None = None
    # Captura automática: consentimento dado uma vez para a sessão de captura (ADR-0009); registrado em cada envio.
    capture_session: str | None = Field(None, pattern=r"^[A-Za-z0-9-]{8,64}$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
log = get_logger("api")


def clean_document_name(raw: str | None, fallback: str) -> str:
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFC", _CONTROL.sub("", name)).strip(" .")
    return name[:180] or fallback


def _dir_size(path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file()) if path.exists() else 0


def create_app(services: Services, *, allowed_hosts: set[str] | None = None, background: bool = True) -> FastAPI:
    maintenance = Maintenance(
        services.runtime,
        idle_minutes=lambda: services.settings.current.system.idle_shutdown_minutes,
        has_active=services.jobs.has_active,
        periodic=lambda: (services.jobs.purge_retention(),
                          services.registry.unload_idle(services.settings.current.processing.model_idle_unload_minutes)),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if background:
            services.jobs.start()
            maintenance.start()
        yield
        if background:
            maintenance.stop()
            services.jobs.stop()
        services.registry.unload_all()

    app = FastAPI(title="TATU'AI LENS NEXT", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=f"{API_PREFIX}/openapi.json")

    def hosts() -> set[str]:
        if allowed_hosts is not None:
            return allowed_hosts
        port = services.runtime.port
        return {f"127.0.0.1:{port}", f"localhost:{port}"} if port else set()

    def max_body() -> int:
        return services.settings.current.limits.max_upload_mb * 1024 * 1024 + 1024 * 1024

    app.middleware("http")(make_guard(hosts, max_body))

    @app.exception_handler(LensError)
    async def lens_error(_: Request, exc: LensError):
        return JSONResponse({"error": exc.to_dict()}, status_code=exc.http_status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        return JSONResponse({"error": {"code": "invalid_request", "message": "Requisição inválida.",
                                       "details": {"errors": json.loads(json.dumps(exc.errors(), default=str))}}},
                            status_code=422)

    # saúde e sistema ---------------------------------------------------------------------
    @app.get(f"{API_PREFIX}/health")
    def health() -> dict[str, Any]:
        ocr_engines = services.registry.installed_for("printed_ocr")
        worker_alive = services.jobs._worker is not None and services.jobs._worker.is_alive() if background else True
        checks = {
            "storage": "ok" if services.paths.data.is_dir() else "error",
            "worker": "ok" if worker_alive else "error",
            "printed_ocr_engine": "ok" if ocr_engines else "missing",
        }
        status = "ok" if all(value == "ok" for value in checks.values()) else "degraded"
        return {"status": status, "app": APP_ID, "version": __version__, "instance_id": services.runtime.instance_id,
                "started_at": services.runtime.started_at, "checks": checks}

    @app.get(f"{API_PREFIX}/system/summary")
    def summary() -> dict[str, Any]:
        return services.jobs.summary()

    @app.post(f"{API_PREFIX}/system/heartbeat", status_code=204)
    def heartbeat() -> Response:
        services.runtime.heartbeat()
        return Response(status_code=204)

    @app.post(f"{API_PREFIX}/system/shutdown", status_code=202)
    def shutdown() -> dict[str, Any]:
        accepted = services.runtime.request_shutdown("solicitado pela interface ou pelo encerrador")
        return {"accepted": accepted}

    @app.get(f"{API_PREFIX}/acquisition/limits")
    def limits() -> dict[str, Any]:
        current = services.settings.current.limits
        return {
            "formats": [{"label": f.label, "media_type": f.media_type, "extension": f.extension} for f in SUPPORTED_FORMATS],
            "accept": ",".join(sorted({f.media_type for f in SUPPORTED_FORMATS} |
                                      {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".pdf"})),
            "max_upload_mb": current.max_upload_mb,
            "max_pages": current.max_pdf_pages,
            "max_image_megapixels": current.max_image_megapixels,
        }

    # tarefas -----------------------------------------------------------------------------
    def _check_script(script: str | None) -> str:
        script = (script or "auto").strip() or "auto"
        if script == "auto":
            return script
        if script not in allowed_script_hints(services.registry):
            raise InvalidOption(f"Escrita não disponível para escolha manual: {script}.",
                                details={"allowed": sorted(allowed_script_hints(services.registry))})
        return script

    @app.post(f"{API_PREFIX}/jobs", status_code=202)
    async def create_job(
        file: UploadFile = File(...),
        source: str = Form("upload"),
        script: str = Form("auto"),
        idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        if source not in ("upload", "paste", "camera"):
            raise InvalidDocument("Origem do documento inválida.")
        script = _check_script(script)
        if idempotency_key and len(idempotency_key) > 100:
            raise InvalidDocument("Chave de idempotência inválida.")
        existing = services.jobs.existing_for_key(idempotency_key)
        if existing is not None:
            return services.jobs.view(existing.id).model_dump(mode="json")
        services.jobs.ensure_capacity()  # fila limitada: recusa antes de gravar o arquivo
        limit = services.settings.current.limits.max_upload_mb * 1024 * 1024
        job_id = services.jobs.new_job_id()
        directory = services.jobs.documents_dir(job_id)
        directory.mkdir(parents=True, exist_ok=True)
        temp_path = directory / "upload.part"
        size = 0
        head = b""
        try:
            with temp_path.open("wb") as target:
                while chunk := await file.read(_CHUNK):
                    if len(head) < 1024:
                        head += chunk[: 1024 - len(head)]
                    size += len(chunk)
                    if size > limit:
                        raise DocumentTooLarge(f"O arquivo excede o limite de {limit // 1_048_576} MB.")
                    target.write(chunk)
            if size == 0:
                raise InvalidDocument("O arquivo está vazio.")
            fmt = sniff_format(head)
            original = directory / f"original.{fmt.extension}"
            temp_path.replace(original)
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        finally:
            await file.close()
        name = clean_document_name(file.filename, f"documento.{fmt.extension}")
        job = services.jobs.submit(job_id=job_id, original_path=original, name=name, size=size,
                                   extension=fmt.extension, media_type=fmt.media_type, source=source,
                                   idempotency_key=idempotency_key, script_hint=script)
        return services.jobs.view(job.id).model_dump(mode="json")

    @app.post(f"{API_PREFIX}/jobs/{{job_id}}/reprocess", status_code=202)
    async def reprocess_job(job_id: str, request: Request) -> dict[str, Any]:
        try:
            body = await request.json()
        except ValueError as exc:
            raise InvalidDocument("Corpo da requisição inválido.") from exc
        if not isinstance(body, dict):
            raise InvalidDocument("Corpo da requisição inválido.")
        services.jobs.ensure_capacity()
        job = services.jobs.reprocess(job_id, script_hint=_check_script(body.get("script")))
        return services.jobs.view(job.id).model_dump(mode="json")

    # revisão textual por LLM (Groq), sob demanda e com consentimento por documento (ADR-0008) ---------
    @app.get(f"{API_PREFIX}/llm/status")
    def llm_status() -> dict[str, Any]:
        return services.llm.status()  # type: ignore[union-attr]

    @app.post(f"{API_PREFIX}/jobs/{{job_id}}/llm-review")
    def llm_review(job_id: str, payload: LlmReviewRequest) -> dict[str, Any]:
        # rota síncrona: roda no pool de threads, a chamada remota não bloqueia o laço de eventos
        if not is_job_id(job_id):
            raise NotFound("Tarefa não encontrada.")
        return services.llm.review(job_id, mode=payload.mode, consent=payload.consent,  # type: ignore[union-attr]
                                   capture_session=payload.capture_session)

    @app.get(f"{API_PREFIX}/ocr/scripts")
    def ocr_scripts() -> dict[str, Any]:
        return script_catalog(services.registry)

    @app.get(f"{API_PREFIX}/jobs/{{job_id}}")
    def get_job(job_id: str) -> dict[str, Any]:
        return services.jobs.view(job_id).model_dump(mode="json")

    @app.post(f"{API_PREFIX}/jobs/{{job_id}}/cancel")
    def cancel_job(job_id: str) -> dict[str, Any]:
        return services.jobs.cancel(job_id).model_dump(mode="json")

    @app.get(f"{API_PREFIX}/jobs/{{job_id}}/result")
    def get_result(job_id: str) -> dict[str, Any]:
        return services.jobs.result(job_id)

    @app.get(f"{API_PREFIX}/jobs/{{job_id}}/pages/{{page}}/image")
    def page_image(job_id: str, page: int) -> FileResponse:
        return FileResponse(services.jobs.page_preview(job_id, page), media_type="image/png")

    @app.get(f"{API_PREFIX}/jobs/{{job_id}}/export/{{fmt}}")
    def export(job_id: str, fmt: str, variant: str = Query("processed")) -> Response:
        data, media_type, filename = export_result(services.jobs.result(job_id), fmt, variant)
        ascii_name = filename.encode("ascii", "replace").decode().replace("?", "_")
        disposition = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"
        return Response(content=data, media_type=media_type, headers={"Content-Disposition": disposition})

    # histórico ---------------------------------------------------------------------------
    @app.get(f"{API_PREFIX}/history")
    def history(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> dict[str, Any]:
        rows, total = services.jobs.history(limit, offset)
        items = []
        for row in rows:
            view = services.jobs.view_from_row(row).model_dump(mode="json")
            view.update({"language": row["language"], "engines": row["engines"], "char_count": row["char_count"],
                         "engine_confidence": row["engine_confidence"], "quality_level": row["quality_level"],
                         "completed_at": row["completed_at"]})
            items.append(view)
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    @app.delete(f"{API_PREFIX}/history/{{job_id}}", status_code=204)
    def delete_history_item(job_id: str) -> Response:
        services.jobs.delete(job_id)
        return Response(status_code=204)

    @app.delete(f"{API_PREFIX}/history")
    def delete_history() -> dict[str, Any]:
        return {"deleted": services.jobs.delete_all()}

    # capacidades, configurações e diagnóstico ----------------------------------------------
    @app.get(f"{API_PREFIX}/capabilities")
    def capabilities() -> dict[str, Any]:
        return describe(services.registry).model_dump(mode="json")

    @app.get(f"{API_PREFIX}/settings")
    def get_settings() -> dict[str, Any]:
        return {"settings": services.settings.current.model_dump(mode="json"),
                "editable": {section: list(fields) for section, fields in EDITABLE_FIELDS.items()},
                "language_options": list(SUPPORTED_LANGUAGE_CANDIDATES),
                "paths": {"runtime_home": str(services.paths.home), "data": str(services.paths.data),
                          "logs": str(services.paths.logs)}}

    @app.put(f"{API_PREFIX}/settings")
    async def put_settings(request: Request) -> dict[str, Any]:
        try:
            changes = await request.json()
        except ValueError as exc:
            raise InvalidDocument("Corpo da requisição inválido.") from exc
        if not isinstance(changes, dict):
            raise InvalidDocument("Corpo da requisição inválido.")
        services.settings.update(changes)
        log.info("configurações atualizadas: %s", ", ".join(sorted(changes)))
        return get_settings()

    @app.get(f"{API_PREFIX}/diagnostics")
    def diagnostics() -> dict[str, Any]:
        hw = services.hardware
        rows, total = services.jobs.history(20, 0)
        latencies = []
        for row in rows:
            if row["state"] in (JobState.COMPLETED, JobState.PARTIAL) and row["result_available"]:
                try:
                    metrics = services.jobs.result(row["id"])["metrics"]
                    if metrics["cache"]["result"] == "miss":
                        latencies.append({"job_id": row["id"], "pages": metrics["page_count"],
                                          "latency_ms": metrics["latency_ms_total"]})
                except LensError:
                    continue
        return {
            "app": {"version": __version__, "instance_id": services.runtime.instance_id,
                    "started_at": services.runtime.started_at, "port": services.runtime.port,
                    "python": hw.python, "project_root": str(PROJECT_ROOT), "runtime_home": str(services.paths.home)},
            "hardware": {"cpu": hw.cpu_name, "logical_cores": hw.logical_cores, "ram_total_mb": hw.ram_total_mb,
                         "os": hw.os, "gpus": [gpu.__dict__ for gpu in hw.gpus], "onnx_providers": hw.onnx_providers,
                         "gpu_execution_available": hw.gpu_execution_available},
            "memory": memory_snapshot(),
            "engines": describe(services.registry).model_dump(mode="json")["engines"],
            "storage": {"documents_bytes": _dir_size(services.paths.documents),
                        "results_bytes": _dir_size(services.paths.results),
                        "database_bytes": services.paths.database.stat().st_size if services.paths.database.exists() else 0,
                        "job_count": total, "retention": services.settings.current.retention.model_dump()},
            "recent_latencies": latencies,
            "benchmarks": {"approved": [], "detail": "Nenhum benchmark aprovado registrado. O LAB é separado da aplicação."},
            "remote_transmissions": services.store.remote_transmissions(),
            "recent_events": recent_records.snapshot()[-50:],
        }

    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app


__all__ = ["API_PREFIX", "create_app", "clean_document_name", "is_job_id"]
