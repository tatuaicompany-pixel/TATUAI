"""Gerenciador de tarefas documentais assíncronas.

- Fila única com um trabalhador (limita memória: um documento e um modelo por vez no hardware de referência).
- Estados e etapas reais, persistidos a cada transição; recuperação após encerramento inesperado.
- Cancelamento cooperativo, idempotência de envio e política de retenção.
"""

from __future__ import annotations

import json
import queue
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .acquisition.loader import LoadedDocument
from .config import SettingsStore
from .contracts import (
    STAGE_LABELS,
    DocumentResult,
    DocumentSummary,
    JobError,
    JobProgress,
    JobState,
    JobView,
    Stage,
    StageRecord,
)
from .errors import Conflict, JobCancelled, LensError, NotFound, QueueFull
from .logging_setup import get_logger
from .orchestrator.pipeline import PipelineInput, pipeline_fingerprint, run_pipeline
from .paths import RuntimePaths
from .persistence import Store
from .preprocessing import PagePreparer
from .recognition import EngineRegistry
from .system.hardware import HardwareInfo

log = get_logger("jobs")

JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
IDEMPOTENCY_TTL_SECONDS = 600


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_job_id(value: str) -> bool:
    return bool(JOB_ID_PATTERN.match(value))


@dataclass
class LiveJob:
    id: str
    source: str
    created_at: str
    doc_name: str
    doc_size: int
    doc_extension: str | None
    doc_media_type: str | None
    original_path: Path
    updated_at: str = ""
    completed_at: str | None = None
    page_count: int | None = None
    sha256: str | None = None
    state: JobState = JobState.QUEUED
    stage: Stage = Stage.RECEIVED
    stages: list[StageRecord] = field(default_factory=list)
    progress: JobProgress | None = None
    error: JobError | None = None
    result_available: bool = False
    documents_available: bool = True
    language: str | None = None
    engines: list[str] = field(default_factory=list)
    char_count: int | None = None
    engine_confidence: float | None = None
    quality_level: str | None = None
    fingerprint: str | None = None
    script_hint: str = "auto"
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def record(self) -> dict[str, Any]:
        return {
            "id": self.id, "created_at": self.created_at, "updated_at": self.updated_at,
            "completed_at": self.completed_at, "state": self.state.value, "stage": self.stage.value,
            "source": self.source, "doc_name": self.doc_name, "doc_extension": self.doc_extension,
            "doc_media_type": self.doc_media_type, "doc_size": self.doc_size, "doc_sha256": self.sha256,
            "page_count": self.page_count, "language": self.language, "engines": self.engines,
            "char_count": self.char_count, "engine_confidence": self.engine_confidence,
            "quality_level": self.quality_level, "error_code": self.error.code if self.error else None,
            "error_message": self.error.message if self.error else None,
            "result_available": self.result_available, "documents_available": self.documents_available,
            "pipeline_fingerprint": self.fingerprint,
        }


class _JobContext:
    def __init__(self, manager: "JobManager", job: LiveJob):
        self._manager = manager
        self._job = job
        self.job_id = job.id

    def _touch(self) -> None:
        self._job.updated_at = now_iso()
        self._manager._persist(self._job)

    def enter_stage(self, stage: Stage, detail: str | None = None) -> None:
        job = self._job
        if job.stages and job.stages[-1].status == "running":
            job.stages[-1].status = "done"
            job.stages[-1].finished_at = now_iso()
        job.stage = stage
        job.stages.append(StageRecord(stage=stage, label=STAGE_LABELS[stage], status="running",
                                      started_at=now_iso(), detail=detail))
        if stage not in (Stage.ANALYZING_QUALITY, Stage.RECOGNIZING):
            job.progress = None
        self._touch()

    def finish_stage(self, status: str = "done", detail: str | None = None) -> None:
        if self._job.stages:
            record = self._job.stages[-1]
            record.status = status  # type: ignore[assignment]
            record.finished_at = now_iso()
            if detail is not None:
                record.detail = detail
        self._touch()

    def set_progress(self, done: int, total: int) -> None:
        self._job.progress = JobProgress(pages_done=done, pages_total=total)
        self._job.updated_at = now_iso()

    def set_document(self, loaded: LoadedDocument) -> None:
        job = self._job
        job.page_count = loaded.page_count
        job.sha256 = loaded.sha256
        job.doc_media_type = loaded.format.media_type
        job.doc_extension = loaded.format.extension
        self._touch()

    def check_cancelled(self) -> None:
        if self._job.cancel_event.is_set():
            raise JobCancelled("Processamento cancelado pelo usuário.")

    def find_cached(self, sha256: str, fingerprint: str) -> tuple[DocumentResult, str] | None:
        self._job.fingerprint = fingerprint
        return self._manager._load_cached(self._job, sha256, fingerprint)


class JobManager:
    def __init__(self, *, settings: SettingsStore, paths: RuntimePaths, store: Store,
                 registry: EngineRegistry, hardware: HardwareInfo, preparer: PagePreparer | None = None):
        self._preparer = preparer
        self._settings = settings
        self._paths = paths
        self._store = store
        self._registry = registry
        self._hardware = hardware
        self._jobs: dict[str, LiveJob] = {}
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._queued: list[str] = []
        self._idempotency: dict[str, tuple[str, float]] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._running_id: str | None = None
        self.session_started = now_iso()

    # ciclo de vida -------------------------------------------------------------------------
    def start(self) -> None:
        interrupted = self._store.mark_interrupted(now_iso())
        if interrupted:
            log.warning("%d tarefa(s) interrompida(s) na sessão anterior marcada(s) como falha", interrupted)
        self.purge_retention()
        self._worker = threading.Thread(target=self._work, name="lens-worker", daemon=True)
        self._worker.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        with self._lock:
            for job in self._jobs.values():
                if not job.state.terminal:
                    job.cancel_event.set()
        if self._worker:
            self._worker.join(timeout)
        self.purge_retention(session_end=True)

    # envio -------------------------------------------------------------------------------
    def new_job_id(self) -> str:
        return uuid.uuid4().hex

    def documents_dir(self, job_id: str) -> Path:
        if not is_job_id(job_id):
            raise NotFound("Tarefa não encontrada.")
        return self._paths.job_documents(job_id)

    def ensure_capacity(self) -> None:
        """Recusa novos envios quando a fila de espera atingiu `processing.max_queued_jobs`."""

        limit = self._settings.current.processing.max_queued_jobs
        with self._lock:
            waiting = len(self._queued)
        if waiting >= limit:
            raise QueueFull(f"A fila de processamento está cheia ({waiting} documento(s) aguardando). Aguarde o "
                            f"processamento ou cancele tarefas.", details={"queued": waiting, "limit": limit})

    def existing_for_key(self, key: str | None) -> LiveJob | None:
        if not key:
            return None
        with self._lock:
            now = time.monotonic()
            self._idempotency = {k: v for k, v in self._idempotency.items() if now - v[1] < IDEMPOTENCY_TTL_SECONDS}
            entry = self._idempotency.get(key)
            return self._jobs.get(entry[0]) if entry else None

    def submit(self, *, job_id: str, original_path: Path, name: str, size: int, extension: str,
               media_type: str, source: str, idempotency_key: str | None, script_hint: str = "auto") -> LiveJob:
        created = now_iso()
        job = LiveJob(id=job_id, source=source, created_at=created, updated_at=created, doc_name=name,
                      doc_size=size, doc_extension=extension, doc_media_type=media_type, original_path=original_path,
                      script_hint=script_hint or "auto")
        job.stages.append(StageRecord(stage=Stage.RECEIVED, label=STAGE_LABELS[Stage.RECEIVED], status="done",
                                      started_at=created, finished_at=created))
        with self._lock:
            self._jobs[job_id] = job
            self._queued.append(job_id)
            if idempotency_key:
                self._idempotency[idempotency_key] = (job_id, time.monotonic())
        self._persist(job)
        self._queue.put(job_id)
        log.info("tarefa %s recebida (%s, %d bytes, origem %s, escrita %s)", job_id, extension, size, source,
                 job.script_hint)
        return job

    def reprocess(self, job_id: str, *, script_hint: str) -> LiveJob:
        """Nova leitura do MESMO documento original (ex.: outra escrita escolhida após resultado ambíguo)."""

        if not is_job_id(job_id):
            raise NotFound("Tarefa não encontrada.")
        row = self._store.get_job(job_id)
        if row is None:
            raise NotFound("Tarefa não encontrada.")
        originals = sorted(self.documents_dir(job_id).glob("original.*"))
        if not originals:
            raise NotFound("O documento original desta leitura não está mais disponível (política de retenção). "
                           "Envie o arquivo novamente.")
        new_id = self.new_job_id()
        target_dir = self.documents_dir(new_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / originals[0].name
        shutil.copy2(originals[0], target)
        return self.submit(job_id=new_id, original_path=target, name=row["doc_name"], size=target.stat().st_size,
                           extension=row["doc_extension"] or originals[0].suffix.lstrip("."),
                           media_type=row["doc_media_type"] or "application/octet-stream", source=row["source"],
                           idempotency_key=None, script_hint=script_hint)

    # consulta ----------------------------------------------------------------------------
    def view(self, job_id: str) -> JobView:
        if not is_job_id(job_id):
            raise NotFound("Tarefa não encontrada.")
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                position = self._queued.index(job_id) + 1 if job_id in self._queued else None
                return JobView(
                    id=job.id, state=job.state, stage=job.stage, stage_label=STAGE_LABELS[job.stage],
                    source=job.source,  # type: ignore[arg-type]
                    created_at=job.created_at, updated_at=job.updated_at,
                    document=DocumentSummary(name=job.doc_name, media_type=job.doc_media_type,
                                             extension=job.doc_extension, size_bytes=job.doc_size,
                                             page_count=job.page_count),
                    progress=job.progress, stages=[s.model_copy() for s in job.stages], queue_position=position,
                    error=job.error, result_available=job.result_available,
                    documents_available=job.documents_available, script_hint=job.script_hint,
                )
        row = self._store.get_job(job_id)
        if row is None:
            raise NotFound("Tarefa não encontrada.")
        return self.view_from_row(row)

    @staticmethod
    def view_from_row(row: dict[str, Any]) -> JobView:
        stage = Stage(row["stage"])
        return JobView(
            id=row["id"], state=JobState(row["state"]), stage=stage, stage_label=STAGE_LABELS[stage],
            source=row["source"], created_at=row["created_at"], updated_at=row["updated_at"],
            document=DocumentSummary(name=row["doc_name"], media_type=row["doc_media_type"],
                                     extension=row["doc_extension"], size_bytes=row["doc_size"],
                                     page_count=row["page_count"]),
            error=JobError(code=row["error_code"], message=row["error_message"]) if row["error_code"] else None,
            result_available=row["result_available"], documents_available=row["documents_available"],
        )

    def history(self, limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
        return self._store.list_jobs(limit, offset)

    def has_active(self) -> bool:
        with self._lock:
            return any(not job.state.terminal for job in self._jobs.values())

    def summary(self) -> dict[str, Any]:
        rows, total = self._store.list_jobs(limit=1)
        last = None
        if rows:
            row = rows[0]
            last = {
                "id": row["id"], "state": row["state"], "stage_label": STAGE_LABELS[Stage(row["stage"])],
                "completed_at": row["completed_at"], "language": row["language"],
                "engine_confidence": row["engine_confidence"], "char_count": row["char_count"],
                "page_count": row["page_count"],
            }
        with self._lock:
            active = sum(1 for job in self._jobs.values() if not job.state.terminal)
        return {"history_count": total, "active_jobs": active, "last": last}

    def result(self, job_id: str) -> dict[str, Any]:
        if not is_job_id(job_id):
            raise NotFound("Tarefa não encontrada.")
        path = self._paths.job_result(job_id)
        if not path.is_file():
            raise NotFound("Resultado não disponível para esta tarefa.")
        return json.loads(path.read_text(encoding="utf-8"))

    def save_result(self, job_id: str, data: dict[str, Any]) -> None:
        """Regrava o resultado (ex.: revisão por LLM acrescentada). Validação de contrato + escrita atômica."""

        if not is_job_id(job_id):
            raise NotFound("Tarefa não encontrada.")
        path = self._paths.job_result(job_id)
        if not path.is_file():
            raise NotFound("Resultado não disponível para esta tarefa.")
        payload = DocumentResult.model_validate(data).model_dump_json()
        with self._lock:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(path)

    def page_preview(self, job_id: str, page_number: int) -> Path:
        path = self.documents_dir(job_id) / f"page-{page_number}.png"
        if page_number < 1 or not path.is_file():
            raise NotFound("Imagem da página não disponível (removida pela política de retenção ou inexistente).")
        return path

    # ações -------------------------------------------------------------------------------
    def cancel(self, job_id: str) -> JobView:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.state.terminal:
                return self.view(job_id)
            job.cancel_event.set()
            if job.state == JobState.QUEUED:
                if job_id in self._queued:
                    self._queued.remove(job_id)
                self._finish_cancelled(job)
        return self.view(job_id)

    def delete(self, job_id: str) -> None:
        if not is_job_id(job_id):
            raise NotFound("Tarefa não encontrada.")
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None and job.state == JobState.RUNNING:
                raise Conflict("A tarefa está em processamento; cancele e aguarde a conclusão antes de excluir.")
            if job is not None and not job.state.terminal:
                job.cancel_event.set()
                if job_id in self._queued:
                    self._queued.remove(job_id)
            self._jobs.pop(job_id, None)
        existed = self._store.delete_job(job_id)
        self._remove_files(job_id)
        if not existed and job is None:
            raise NotFound("Tarefa não encontrada.")
        log.info("tarefa %s excluída pelo usuário", job_id)

    def delete_all(self) -> int:
        rows, _ = self._store.list_jobs(limit=100_000)
        count = 0
        for row in rows:
            try:
                self.delete(row["id"])
                count += 1
            except LensError:
                continue
        return count

    # interno -----------------------------------------------------------------------------
    def _remove_files(self, job_id: str) -> None:
        shutil.rmtree(self._paths.job_documents(job_id), ignore_errors=True)
        self._paths.job_result(job_id).unlink(missing_ok=True)

    def _persist(self, job: LiveJob) -> None:
        with self._lock:
            if self._jobs.get(job.id) is not job:
                return  # excluída pelo usuário: não recriar o registro
        self._store.upsert_job(job.record())

    def _finish_cancelled(self, job: LiveJob) -> None:
        job.state = JobState.CANCELLED
        if job.stages and job.stages[-1].status == "running":
            job.stages[-1].status = "skipped"
            job.stages[-1].finished_at = now_iso()
            job.stages[-1].detail = "Interrompido por cancelamento."
        job.stage = Stage.CANCELLED
        job.progress = None
        job.completed_at = now_iso()
        job.updated_at = job.completed_at
        self._persist(job)
        log.info("tarefa %s cancelada", job.id)

    def _load_cached(self, job: LiveJob, sha256: str, fingerprint: str) -> tuple[DocumentResult, str] | None:
        source_id = self._store.find_cached(sha256, fingerprint)
        if not source_id or source_id == job.id:
            return None
        path = self._paths.job_result(source_id)
        if not path.is_file():
            return None
        try:
            result = DocumentResult.model_validate_json(path.read_text(encoding="utf-8"))
        except ValueError:
            return None
        source_pages = self._paths.job_documents(source_id)
        target_pages = self._paths.job_documents(job.id)
        target_pages.mkdir(parents=True, exist_ok=True)
        for preview in source_pages.glob("page-*.png"):
            shutil.copy2(preview, target_pages / preview.name)
        return result, source_id

    def _work(self) -> None:
        while not self._stop.is_set():
            try:
                job_id = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            with self._lock:
                job = self._jobs.get(job_id)
                if job_id in self._queued:
                    self._queued.remove(job_id)
                if job is None or job.state.terminal:
                    continue
                job.state = JobState.RUNNING
                self._running_id = job_id
            try:
                self._run(job)
            finally:
                with self._lock:
                    self._running_id = None
                self._registry.unload_idle(self._settings.current.processing.model_idle_unload_minutes)
                if self._preparer is not None and not any(e.loaded for e in self._registry.all()):
                    self._preparer.unload()

    def _run(self, job: LiveJob) -> None:
        settings = self._settings.current
        context = _JobContext(self, job)
        started = time.perf_counter()
        try:
            result = run_pipeline(
                context,
                PipelineInput(original_path=job.original_path, pages_dir=self._paths.job_documents(job.id),
                              document_name=job.doc_name, source=job.source, created_at=job.created_at,
                              script_hint=job.script_hint),
                settings=settings, registry=self._registry, hardware=self._hardware, preparer=self._preparer,
            )
            path = self._paths.job_result(job.id)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(result.model_dump_json(), encoding="utf-8")
            tmp.replace(path)
            job.result_available = True
            job.language = result.language.language
            job.engines = [engine.engine_id for engine in result.engines_run]
            job.char_count = result.metrics.char_count
            job.engine_confidence = result.metrics.engine_confidence
            job.quality_level = result.quality_level
            job.fingerprint = result.provenance.get("fingerprint")  # type: ignore[assignment]
            job.state = JobState.PARTIAL if result.status == "partial" else JobState.COMPLETED
            job.stage = Stage.PARTIAL if result.status == "partial" else Stage.COMPLETED
            job.progress = None
            job.completed_at = now_iso()
            job.updated_at = job.completed_at
            self._persist(job)
            log.info("tarefa %s concluída (%s) em %.0f ms", job.id, job.state.value, (time.perf_counter() - started) * 1000)
        except JobCancelled:
            self._finish_cancelled(job)
        except LensError as exc:
            self._fail(job, exc.code, exc.message)
            log.warning("tarefa %s falhou: %s", job.id, exc.code)
        except Exception:
            log.exception("erro inesperado na tarefa %s", job.id)
            self._fail(job, "internal_error", "Erro inesperado ao processar o documento. Consulte o diagnóstico.")

    def _fail(self, job: LiveJob, code: str, message: str) -> None:
        if job.stages and job.stages[-1].status == "running":
            job.stages[-1].status = "failed"
            job.stages[-1].finished_at = now_iso()
        job.state = JobState.FAILED
        job.stage = Stage.FAILED
        job.error = JobError(code=code, message=message)
        job.progress = None
        job.completed_at = now_iso()
        job.updated_at = job.completed_at
        self._persist(job)

    def purge_retention(self, *, session_end: bool = False, now: datetime | None = None) -> dict[str, int]:
        policy = self._settings.current.retention
        moment = now or datetime.now(timezone.utc)
        session_start = datetime.fromisoformat(self.session_started)
        purged_docs = purged_results = 0
        for row in self._store.terminal_jobs():
            stamp = datetime.fromisoformat(row["completed_at"] or row["updated_at"])
            age = moment - stamp
            if age > timedelta(days=policy.results_days):
                self._remove_files(row["id"])
                self._store.delete_job(row["id"])
                with self._lock:
                    self._jobs.pop(row["id"], None)
                purged_results += 1
                continue
            if not row["documents_available"]:
                continue
            if policy.documents_days == 0:
                expired = session_end or stamp < session_start
            else:
                expired = age > timedelta(days=policy.documents_days)
            if expired:
                shutil.rmtree(self._paths.job_documents(row["id"]), ignore_errors=True)
                row["documents_available"] = False
                self._store.upsert_job(row)
                with self._lock:
                    live = self._jobs.get(row["id"])
                    if live is not None:
                        live.documents_available = False
                purged_docs += 1
        if purged_docs or purged_results:
            log.info("retenção: %d documento(s) e %d resultado(s) removidos", purged_docs, purged_results)
        return {"documents": purged_docs, "results": purged_results}
