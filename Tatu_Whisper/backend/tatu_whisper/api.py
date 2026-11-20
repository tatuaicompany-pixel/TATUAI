"""Tatu_Whisper HTTP API, mounted by EduTrack at /api/v1/whisper (no second server)."""
from __future__ import annotations

import io
import time
import wave
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import User
from tatu_whisper import edutrack, telemetry
from tatu_whisper.config import CORRECTION_LEVELS, KEY_RX, LOG, STT_MODELS, api_key, mask, setting, write_env
from tatu_whisper.groq_client import GroqClient, GroqError
from tatu_whisper.sessions import ChunkMeta, Conflict, LectureSession, Registry, flush, ingest_chunk, kick

VERSION = "1.0.0"
MAX_CHUNK_BYTES = 1_200_000  # 30 s of 16 kHz mono PCM16 + header
SID = r"^[0-9a-fA-F-]{36}$"

router = APIRouter()
groq = GroqClient()
registry = Registry()
_manage = require_roles("admin", "teacher")  # the Groq key is server-wide: students cannot change it


def _err(status: int, message: str, kind: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"detail": message, "kind": kind}, status_code=status, headers=headers)


def _groq_err(exc: GroqError) -> JSONResponse:
    # Never 401 here: the EduTrack frontend treats 401 as "log out".
    status = {"rate_limited": 429, "unavailable": 503, "not_configured": 409}.get(exc.kind, 502)
    headers = {"Retry-After": str(int(exc.retry_after or 5))} if exc.kind == "rate_limited" else None
    return _err(status, exc.message, exc.kind, headers)


def _session(sid: str, user: User) -> LectureSession:
    try:
        return registry.get(sid, user.id)
    except KeyError:
        raise HTTPException(404, "Sessão de legendagem não encontrada (o servidor pode ter reiniciado).") from None


# --------------------------------------------------------------------------- health & settings
@router.get("/health")
def health():
    return {"status": "ok", "module": "tatu_whisper", "version": VERSION}


def metrics_snapshot(reg: Registry, window_s: float = 3600.0) -> dict:
    """Só números agregados (sem texto, sem áudio, sem usuário): latência da transcrição e confiança da revisão."""
    stages = telemetry.summary(time.time() - window_s)
    sessions = list(reg.sessions.values())
    segs = [s for sess in sessions for s in sess.segments]
    reviewed = [s for s in segs if s.review in ("corrected", "unchanged", "uncertain")]
    confs = [s.confidence for s in reviewed if s.confidence is not None]
    newest = max(sessions, key=lambda s: s.updated_at, default=None)
    last = newest.stt.get("last_latency_s") if newest else None
    return {
        "stt_ms": stages.get("groq_stt", {"n": 0}),      # chamada ao Whisper (Groq)
        "chunk_ms": stages.get("chunk", {"n": 0}),        # tempo total no servidor por bloco de áudio
        "last_stt_ms": round(last * 1000, 1) if last else None,
        "segments": len(segs), "reviewed": len(reviewed),
        "uncertain": sum(s.review == "uncertain" for s in segs),
        "confidence_mean": round(sum(confs) / len(confs), 3) if confs else None,
        "active_sessions": sum(s.status == "active" for s in sessions),
        "at": time.time(),
    }


@router.get("/metrics")
def metrics():
    # Sem login de propósito: o EduTrack só escuta em 127.0.0.1 e aqui não sai nenhum conteúdo das aulas.
    # Usado pelo canto de métricas do TATUAI (modo auditivo).
    return metrics_snapshot(registry)


def _status() -> dict:
    key, source = api_key()
    conn = dict(groq.connection)
    if not key:
        conn = {"state": "not_configured", "message": "Cole a chave da Groq e salve.", "checked_at": None}
    return {
        "groq": conn | {"configured": bool(key), "key_masked": mask(key), "key_source": source},
        "stt_model": setting("TATU_WHISPER_STT_MODEL"), "stt_models": list(STT_MODELS),
        "llm_model": setting("TATU_WHISPER_LLM_MODEL"),
        "correction_level": int(setting("TATU_WHISPER_CORRECTION_LEVEL")),
        "auto_review": setting("TATU_WHISPER_AUTO_REVIEW") == "1",
        "language": setting("TATU_WHISPER_LANGUAGE"),
    }


@router.get("/status")
def status(_: User = Depends(get_current_user)):
    return _status()


class SettingsIn(BaseModel):
    stt_model: Literal["whisper-large-v3-turbo", "whisper-large-v3"] | None = None
    correction_level: int | None = Field(None, ge=1, le=3)
    auto_review: bool | None = None
    language: str | None = Field(None, pattern=r"^(auto|[a-z]{2})$")


@router.put("/settings")
def update_settings(body: SettingsIn, _: User = Depends(_manage)):
    updates = {}
    if body.stt_model:
        updates["TATU_WHISPER_STT_MODEL"] = body.stt_model
    if body.correction_level in CORRECTION_LEVELS:
        updates["TATU_WHISPER_CORRECTION_LEVEL"] = str(body.correction_level)
    if body.auto_review is not None:
        updates["TATU_WHISPER_AUTO_REVIEW"] = "1" if body.auto_review else "0"
    if body.language:
        updates["TATU_WHISPER_LANGUAGE"] = body.language
    if updates:
        write_env(updates)
    return _status()


async def _check(key: str) -> dict:
    """Real test: authentication, availability, configured models, and a valid structured reply from the LLM."""
    t0 = time.perf_counter()
    try:
        ids = await groq.list_models(key)
        stt, llm = setting("TATU_WHISPER_STT_MODEL"), setting("TATU_WHISPER_LLM_MODEL")
        missing = [m for m in (stt, llm) if m not in ids]
        if missing:
            groq._mark("model_unavailable", f"Modelo(s) indisponível(is) na conta: {', '.join(missing)}.")
        else:
            reply = await groq.chat_json(key, llm, [{"role": "user", "content": 'Responda {"ok": true}.'}],
                                         {"type": "object", "properties": {"ok": {"type": "boolean"}},
                                          "required": ["ok"], "additionalProperties": False}, "teste", 30, retries=0)
            if reply.get("ok") is not True:
                groq._mark("model_unavailable", "O modelo respondeu, mas não com uma resposta válida.")
    except GroqError as exc:
        if exc.kind == "bad_request":
            groq._mark("model_unavailable", exc.message)
    out = dict(groq.connection)
    out["latency_ms"] = int((time.perf_counter() - t0) * 1000)
    return out


@router.post("/settings/test")
async def test_connection(_: User = Depends(_manage)):
    key, _src = api_key()
    if not key:
        return _status()
    await _check(key)
    return _status()


class KeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=200)


@router.put("/settings/key")
async def save_key(body: KeyIn, _: User = Depends(_manage)):
    candidate = body.api_key.strip()
    if not KEY_RX.match(candidate):
        return _err(422, "Formato de chave inválido: a chave da Groq começa com gsk_.", "invalid_format")
    current, _src = api_key()
    try:
        await groq.list_models(candidate)
    except GroqError as exc:
        if exc.kind == "invalid_key":
            return _err(400, "A Groq recusou esta chave. A chave anterior foi mantida.", "invalid_key")
        if current:
            return _err(503, f"Não foi possível verificar a nova chave agora ({exc.message}) "
                             "A chave anterior foi mantida.", exc.kind)
        write_env({"GROQ_API_KEY": candidate})  # nothing to lose; saved but shown as not verified
        LOG.info("groq key saved without verification (%s)", exc.kind)
        return _status()
    write_env({"GROQ_API_KEY": candidate})
    LOG.info("groq key saved and verified")
    await _check(candidate)
    return _status()


# --------------------------------------------------------------------------- sessions
class SegmentIn(BaseModel):
    id: int
    start_ms: int
    end_ms: int
    raw: str = Field(max_length=2000)
    corrected: str | None = Field(None, max_length=2000)
    review: str | None = None
    language: str | None = None


class LabIn(BaseModel):
    """Per-session overrides for controlled experiments (benchmark); never touch the saved settings."""
    stt_model: Literal["whisper-large-v3-turbo", "whisper-large-v3"] | None = None
    language: str | None = Field(None, pattern=r"^(auto|[a-z]{2})$")
    prompt: bool | None = None
    auto_review: bool | None = None
    correction_level: int | None = Field(None, ge=1, le=3)


class SessionIn(BaseModel):
    session_id: str = Field(pattern=SID)
    force: bool = False
    restore: list[SegmentIn] | None = Field(None, max_length=5000)
    lab: LabIn | None = None


_LAB_KEYS = {"stt_model": "TATU_WHISPER_STT_MODEL", "language": "TATU_WHISPER_LANGUAGE",
             "prompt": "TATU_WHISPER_STT_PROMPT", "auto_review": "TATU_WHISPER_AUTO_REVIEW",
             "correction_level": "TATU_WHISPER_CORRECTION_LEVEL"}


@router.post("/sessions")
def open_session(body: SessionIn, user: User = Depends(get_current_user)):
    if body.lab and user.role not in ("admin", "teacher"):
        raise HTTPException(403, "Sessões de laboratório são restritas a professores e administradores.")
    try:
        sess = registry.open(body.session_id, user.id, body.force,
                             [s.model_dump() for s in body.restore] if body.restore else None)
    except Conflict as c:
        return _err(409, "Já existe uma legendagem ativa para este usuário (outra aba ou janela).",
                    "session_active", {"X-Active-Session": c.active_id})
    except KeyError:
        raise HTTPException(403, "Sessão pertence a outro usuário.") from None
    if body.lab:
        sess.options = {_LAB_KEYS[k]: ("1" if v is True else "0" if v is False else v)
                        for k, v in body.lab.model_dump(exclude_none=True).items()}
    return sess.delta(0) | {"groq": groq.connection}


@router.get("/sessions/{sid}")
async def get_session(sid: str, since: int = Query(0, ge=0), user: User = Depends(get_current_user)):
    sess = _session(sid, user)
    if sess.status == "active":
        kick(sess, groq)  # time-based review/classification triggers
    return sess.delta(since) | {"groq": groq.connection}


@router.post("/sessions/{sid}/chunks")
async def post_chunk(sid: str, request: Request, seq: int = Query(ge=0), start_ms: int = Query(ge=0),
                     end_ms: int = Query(gt=0), overlap_ms: int = Query(0, ge=0, le=3000),
                     voiced_ms: int = Query(0, ge=0), user: User = Depends(get_current_user)):
    t0 = time.perf_counter()
    sess = _session(sid, user)
    if sess.status == "finished":  # paused still accepts the speech buffered before the pause
        return _err(409, "A legendagem foi finalizada.", "not_active")
    if int(request.headers.get("content-length") or 0) > MAX_CHUNK_BYTES:
        return _err(413, "Bloco de áudio grande demais.", "too_large")
    body = await request.body()
    try:
        with wave.open(io.BytesIO(body[:MAX_CHUNK_BYTES + 1]), "rb") as w:
            ok = w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == 16000
            seconds = w.getnframes() / 16000
    except (wave.Error, EOFError):
        return _err(400, "Áudio inválido: esperado WAV PCM 16 bits, mono, 16 kHz.", "bad_audio")
    if len(body) > MAX_CHUNK_BYTES or not ok or not 0.2 <= seconds <= 30 or end_ms <= start_ms:
        return _err(400, "Bloco de áudio fora do formato ou da duração aceitos.", "bad_audio")
    try:
        added = await ingest_chunk(sess, groq, body, ChunkMeta(seq, start_ms, end_ms, overlap_ms, voiced_ms))
    except GroqError as exc:
        telemetry.record("chunk", (time.perf_counter() - t0) * 1000, ok=False, kind=exc.kind)
        return _groq_err(exc)
    if added:
        kick(sess, groq)
    server_ms = (time.perf_counter() - t0) * 1000
    telemetry.record("chunk", server_ms, audio_ms=end_ms - start_ms)
    return {"segments": [s.public() for s in added], "version": sess.version, "language": sess.language,
            "stt": sess.stt, "timing": {"server_ms": round(server_ms, 1),
                                        "groq_ms": round((sess.stt.get("last_latency_s") or 0) * 1000, 1)}}


class StateIn(BaseModel):
    status: Literal["active", "paused"]


@router.post("/sessions/{sid}/state")
def set_state(sid: str, body: StateIn, user: User = Depends(get_current_user)):
    sess = _session(sid, user)
    if sess.status != "finished":
        sess.status = body.status
        sess.bump()
    return sess.delta(sess.version)


@router.post("/sessions/{sid}/finish")
async def finish(sid: str, user: User = Depends(get_current_user)):
    sess = _session(sid, user)
    sess.status = "finished"
    await flush(sess, groq)
    sess.bump()
    return sess.delta(0) | {"groq": groq.connection}


class SaveIn(BaseModel):
    subject_id: int | None = None
    final: bool = False


@router.post("/sessions/{sid}/save")
def save(sid: str, body: SaveIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    sess = _session(sid, user)
    t0 = time.perf_counter()
    try:
        result = edutrack.persist(db, user, sess, body.subject_id, body.final or sess.status == "finished")
        telemetry.record("save", (time.perf_counter() - t0) * 1000)
    except edutrack.SubjectRequired as exc:
        sess.saved = sess.saved | {"state": "needs_subject", "error": str(exc)}
        return _err(422, str(exc), "subject_required")
    sess.saved = {"state": "saved", "lecture_id": result["lecture_id"], "at": time.time(), "error": None,
                  "subject": result["subject"]}
    sess.bump()
    return sess.saved


@router.get("/telemetry")
def get_telemetry(since: float = 0.0, _: User = Depends(_manage)):
    """Server-side stage latencies (p50/p90/p95/p99, mean, max, failures) and the last Groq quota headers."""
    return {"stages": telemetry.summary(since), "groq_limits": groq.limits, "at": time.time()}


# --------------------------------------------------------------------------- library
@router.get("/library")
def list_library(q: str | None = Query(None, max_length=200), subject_id: int | None = None,
                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return edutrack.library(db, user, q, subject_id)


@router.get("/library/{lecture_id}")
def get_library_item(lecture_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    item = edutrack.detail(db, user, lecture_id)
    if item is None:
        raise HTTPException(404, "Material não encontrado.")
    return item
