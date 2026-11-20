from __future__ import annotations

import asyncio
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from ocr_engine.core.config import ENGINE_VERSION, EngineConfig, STRATEGY_MODES
from ocr_engine.core.exceptions import IngestionError, OCREngineError, UnsupportedFormatError
from ocr_engine.core.logging_setup import configure_logging, get_logger
from ocr_engine.core.models import DiagnosticsReport
from ocr_engine.engine import OCREngine
from ocr_engine.exporting import export_csv, export_docx, export_json, export_txt
from ocr_engine.history import (
    append_history,
    clear_history,
    delete_history,
    get_history,
    list_history,
)
from ocr_engine.ingestion.document_loader import resolve_input, validate_upload
from ocr_engine.language.detector import LanguageDetector
from ocr_engine.recognition.registry import LEGACY_MOTOR, PRODUCTION_MOTOR, probe_backends, resolve_primary_motor

configure_logging("INFO")
logger = get_logger("web")

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
FRONTEND = STATIC_DIR / "index.html"
MAX_UPLOAD_MB = 25

# O frontend de desenvolvimento roda em :5500 (Live Server) e o backend em :8000.
# Origens explícitas em vez de "*", conforme exigido.
ALLOWED_ORIGINS = [
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
]

app = FastAPI(title="TATUAI OCR API", version=ENGINE_VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
    expose_headers=["Content-Disposition", "Content-Length", "Content-Type"],
)

ENGINE_LOCK = threading.Lock()
ENGINE: OCREngine | None = None
LAST_REPORT: DiagnosticsReport | None = None

ERROR_CODES = {
    400: "INVALID_FILE",
    404: "NOT_FOUND",
    413: "FILE_TOO_LARGE",
    415: "UNSUPPORTED_FORMAT",
    422: "INVALID_CONTENT",
    500: "INTERNAL_ERROR",
    503: "ENGINE_UNAVAILABLE",
}


def error_payload(status: int, message: str, code: Optional[str] = None) -> Dict[str, Any]:
    return {
        "error": True,
        "code": code or ERROR_CODES.get(status, "ERROR"),
        "message": message,
        "status": status,
    }


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, dict):
        return JSONResponse(status_code=exc.status_code, content=detail)
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(exc.status_code, str(detail)),
    )


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    logger.exception("Falha não tratada em %s", request.url.path)
    return JSONResponse(
        status_code=500,
        content=error_payload(500, "Falha interna no servidor OCR."),
    )


def get_engine() -> OCREngine:
    global ENGINE
    if ENGINE is None:
        ENGINE = OCREngine(EngineConfig())
    return ENGINE


def http_from_domain(exc: Exception) -> HTTPException:
    if isinstance(exc, UnsupportedFormatError):
        return HTTPException(status_code=415, detail=str(exc))
    if isinstance(exc, IngestionError):
        message = str(exc)
        if "excede" in message.lower():
            return HTTPException(status_code=413, detail=message)
        return HTTPException(status_code=400, detail=message)
    if isinstance(exc, OCREngineError):
        return HTTPException(status_code=500, detail=str(exc))
    return HTTPException(status_code=500, detail="Falha interna no OCR.")


@app.get("/api/health")
def health():
    backends = probe_backends()
    primary = resolve_primary_motor()
    lens_ready = primary == PRODUCTION_MOTOR
    if lens_ready:
        fallback = LEGACY_MOTOR if backends.get(LEGACY_MOTOR, {}).get("available") else ""
    else:
        fallback = "tesseract" if backends.get("tesseract", {}).get("available") else ""
    return {
        "status": "online",
        "engine": "TATUAI OCR + LENS NEXT" if lens_ready else "TATUAI OCR",
        "engine_version": ENGINE_VERSION,
        "ocr_version": ENGINE_VERSION,
        "backends": backends,
        "production_motor": primary,
        "primary_engine": primary,
        "fallback_engine": fallback,
        "lens_next": _lens_description(),
        "language_detection": {
            "method": "lens_next:function-words/1 + " + LanguageDetector.method if lens_ready else LanguageDetector.method,
            "supported": ["pt", "en", "es", "fr", "de", "it"] if lens_ready else list(LanguageDetector.supported),
            "offline": True,
        },
        "max_upload_mb": MAX_UPLOAD_MB,
        "max_pdf_pages": EngineConfig().max_pdf_pages,
        "allowed_origins": ALLOWED_ORIGINS,
    }


def _lens_description() -> Dict[str, Any]:
    try:
        from ocr_engine.lens import get_runtime

        return get_runtime().describe()
    except Exception as exc:  # health nunca falha por causa do LENS
        return {"available": False, "detail": str(exc)}


@app.get("/api/engines")
def engines():
    return {
        "backends": probe_backends(),
        "production_motor": resolve_primary_motor(),
        "lens_next": _lens_description(),
    }


@app.get("/api/history")
def history(limit: int = 20):
    return {"items": list_history(limit=min(max(limit, 1), 200))}


@app.get("/api/history/{entry_id}")
def history_item(entry_id: str):
    record = get_history(entry_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Registro de histórico não encontrado.")
    return record


@app.delete("/api/history/{entry_id}")
def history_delete(entry_id: str):
    if not delete_history(entry_id):
        raise HTTPException(status_code=404, detail="Registro de histórico não encontrado.")
    return {"deleted": entry_id, "items": list_history(limit=100)}


@app.delete("/api/history")
def history_clear():
    removed = clear_history()
    return {"deleted_count": removed, "items": []}


@app.post("/api/ocr")
async def ocr(
    file: UploadFile = File(...),
    strategy: str = Form("balanced"),
    gpu: bool = Form(False),
    languages: str = Form("pt,en"),
):
    if strategy not in STRATEGY_MODES:
        raise HTTPException(status_code=400, detail=f"Estratégia inválida. Use: {', '.join(STRATEGY_MODES)}")
    content = await file.read()
    try:
        sniffed = validate_upload(file.filename or "", content, MAX_UPLOAD_MB)
    except OCREngineError as exc:
        raise http_from_domain(exc) from exc

    lang_list = [part.strip() for part in languages.split(",") if part.strip()] or ["pt", "en"]

    with tempfile.TemporaryDirectory(prefix="tatuai_") as tmp:
        tmp_dir = Path(tmp)
        original = tmp_dir / f"upload{sniffed}"
        original.write_bytes(content)
        try:
            pages, meta = resolve_input(original, tmp_dir, EngineConfig(max_pdf_pages=20))
        except OCREngineError as exc:
            raise http_from_domain(exc) from exc

        def run_engine():
            with ENGINE_LOCK:
                engine = get_engine()
                engine.config.strategy_mode = strategy
                engine.config.easyocr_gpu = bool(gpu)
                engine.config.gpu_requested = bool(gpu)
                engine.config.easyocr_languages = lang_list
                engine.config.cancel_event = threading.Event()
                return engine.process_document(
                    pages,
                    source_name=file.filename or original.name,
                    pages_total=meta.get("pages_total"),
                    truncated=bool(meta.get("truncated")),
                )

        try:
            report = await asyncio.to_thread(run_engine)
        except OCREngineError as exc:
            logger.exception("Falha no OCR web")
            raise http_from_domain(exc) from exc

    global LAST_REPORT
    LAST_REPORT = report
    payload = report.to_dict()
    payload["request_file_name"] = file.filename
    payload["pdf_first_page_only"] = bool(
        meta.get("pdf") and payload.get("page_count") == 1 and payload.get("pages_total", 1) > 1
    )
    payload["pdf"] = bool(meta.get("pdf"))
    record = append_history(
        {
            "file_name": file.filename,
            "text": report.text,
            "character_count": report.character_count,
            "word_count": report.word_count,
            "quality_score": report.final_quality_score or report.quality_score,
            "engine_confidence": report.engine_confidence,
            "confidence_type": report.confidence_type,
            "latency_ms": report.actual_latency_ms,
            "variant": report.preprocessing_variant,
            "motors_used": report.motors_used,
            "variants_used": report.variants_used,
            "language": report.language,
            "page_count": report.page_count,
            "pages_total": report.pages_total,
            "pdf_truncated": report.pdf_truncated,
            "cache_status": report.cache_status,
        }
    )
    payload["history_id"] = record["id"]
    payload["subject"] = record["subject"]
    return payload


def _report_from_record(record: Dict[str, Any]) -> DiagnosticsReport:
    return DiagnosticsReport(
        image_name=record.get("file_name") or "documento",
        request_file_name=record.get("file_name") or "documento",
        text=record.get("text") or "",
        raw_text=record.get("text") or "",
        quality_score=float(record.get("quality_score") or 0.0),
        final_quality_score=float(record.get("quality_score") or 0.0),
        engine_confidence=float(record.get("engine_confidence") or 0.0),
        actual_latency_ms=float(record.get("latency_ms") or 0.0),
        latency_ms=float(record.get("latency_ms") or 0.0),
        preprocessing_variant=record.get("variant") or "unknown",
        selected_variant=record.get("variant") or "unknown",
        motors_used=list(record.get("motors_used") or []),
        variants_used=list(record.get("variants_used") or []),
        language=dict(record.get("language") or {}),
        character_count=int(record.get("character_count") or 0),
        word_count=int(record.get("word_count") or 0),
        page_count=int(record.get("page_count") or 1),
        pages_total=int(record.get("pages_total") or 1),
        pages_processed=int(record.get("page_count") or 1),
        timestamp=record.get("timestamp") or "",
    )


def _resolve_export_report(history_id: Optional[str]) -> DiagnosticsReport:
    if history_id:
        record = get_history(history_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Registro de histórico não encontrado.")
        if not (record.get("text") or "").strip():
            # Registros gravados antes da 5.3.0 só guardavam o preview.
            raise HTTPException(
                status_code=422,
                detail=(
                    "Este registro foi salvo por uma versão antiga e não tem o texto completo. "
                    "Refaça a leitura para poder exportar."
                ),
            )
        return _report_from_record(record)
    if LAST_REPORT is None:
        raise HTTPException(
            status_code=404,
            detail="Nenhum resultado para exportar. Execute o OCR primeiro.",
        )
    return LAST_REPORT


def _build_export(fmt: str, report: DiagnosticsReport) -> Response:
    stem = Path(report.request_file_name or report.image_name or "ocr").stem or "ocr"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        if fmt == "txt":
            path = export_txt(report, tmp_dir / f"{stem}.txt")
            media = "text/plain; charset=utf-8"
        elif fmt == "json":
            path = export_json(report, tmp_dir / f"{stem}.json")
            media = "application/json"
        elif fmt == "csv":
            path = export_csv(report, tmp_dir / f"{stem}.csv")
            media = "text/csv"
        elif fmt == "docx":
            path = export_docx(report, tmp_dir / f"{stem}.docx")
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            raise HTTPException(status_code=400, detail="Formato de exportação inválido.")
        data = path.read_bytes()
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{stem}.{fmt}"'},
    )


@app.get("/api/export/{fmt}")
def export_last(fmt: str, history_id: Optional[str] = None):
    return _build_export(fmt, _resolve_export_report(history_id))


@app.post("/api/export/{fmt}")
def export_post(fmt: str, payload: Optional[Dict[str, Any]] = Body(default=None)):
    history_id = (payload or {}).get("history_id")
    return _build_export(fmt, _resolve_export_report(history_id))


@app.get("/")
def root():
    return FileResponse(FRONTEND)


STATIC_DIR.mkdir(exist_ok=True)
# Dois mounts de propósito: `/static/*` mantém compatibilidade e a montagem na
# raiz permite que index.html use caminhos relativos, funcionando igual em
# :8000 (servido pelo FastAPI) e em :5500 (servidor estático).
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
