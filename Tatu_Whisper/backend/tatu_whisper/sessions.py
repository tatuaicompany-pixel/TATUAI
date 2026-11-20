"""Lecture sessions: incremental Whisper ingestion and the asynchronous LLM review that never blocks captions.

Captions are committed as soon as Whisper answers. Classification and correction run in a single-flight background
task per session, sharing the same lecture context (the classification feeds the correction prompt).
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass, field

from tatu_whisper import telemetry
from tatu_whisper.config import LOG, api_key, setting
from tatu_whisper.groq_client import GroqClient, GroqError
from tatu_whisper.pedagogy import (CLASSIFICATION_SCHEMA, CORRECTION_SCHEMA, classify_messages, clean_classification,
                                   correction_messages, judge_correction)
from tatu_whisper.reconcile import LANG_CODES, is_hallucination, overlap_cut, same_text

CLASSIFY_FIRST_CHARS = 300      # first classification once there is a little content
CLASSIFY_EVERY_CHARS = 1500     # then again after this much new text...
CLASSIFY_EVERY_S = 120          # ...or after this long with some new text (output-token budget ~1000/min)
CORRECT_BATCH_CHARS = 280       # correct when this much text is pending...
CORRECT_MAX_WAIT_S = 20         # ...or when the oldest pending segment waited this long
CORRECT_MAX_CHARS = 1200
SESSION_TTL_S = 6 * 3600
ALIVE_S = 30  # a tab with an open session polls every 2.5 s; silence longer than this means it was abandoned


@dataclass
class Segment:
    id: int
    start_ms: int
    end_ms: int
    raw: str
    language: str | None = None
    corrected: str | None = None
    review: str = "pending"  # pending | corrected | unchanged | uncertain | skipped
    confidence: float | None = None
    uncertain: list[str] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)
    version: int = 0
    created: float = field(default_factory=time.time)

    def public(self) -> dict:
        d = asdict(self)
        d.pop("created")
        return d

    @property
    def best(self) -> str:
        return self.corrected or self.raw


@dataclass
class ChunkMeta:
    seq: int
    start_ms: int
    end_ms: int
    overlap_ms: int = 0
    voiced_ms: int = 0


class LectureSession:
    def __init__(self, sid: str, user_id: int):
        self.id, self.user_id = sid, user_id
        self.status = "active"  # active | paused | finished
        self.created_at = self.updated_at = self.seen = time.time()
        self.segments: list[Segment] = []
        self.version = 0
        self.last_seq = -1
        self.classification: dict | None = None
        self.class_version = 0
        self.chars_at_classify = 0
        self.classified_at = 0.0
        self.llm: dict = {"state": "idle", "error": None}
        self.llm_pause_until = 0.0
        self.lang_votes: Counter = Counter()
        self.language: str | None = None
        self.stt: dict = {"chunks": 0, "last_latency_s": None, "model": None}
        self.saved: dict = {"state": "never", "lecture_id": None, "at": None, "error": None}
        self.chunk_lock = asyncio.Lock()
        self.review_task: asyncio.Task | None = None
        self.options: dict = {}  # per-session overrides of settings (lab/benchmark sessions only)

    def opt(self, name: str) -> str:
        return str(self.options[name]) if name in self.options else setting(name)

    # ---- state
    def bump(self, seg: Segment | None = None) -> None:
        self.version += 1
        if seg is not None:
            seg.version = self.version
        self.updated_at = time.time()

    def text(self, max_chars: int | None = None) -> str:
        t = " ".join(s.best for s in self.segments)
        return t[-max_chars:] if max_chars else t

    def delta(self, since: int = 0) -> dict:
        return {
            "session_id": self.id, "status": self.status, "version": self.version,
            "segments": [s.public() for s in self.segments if s.version > since],
            "classification": self.classification if self.class_version > since or since == 0 else None,
            "llm": self.llm, "language": self.language or (self.lang_votes.most_common(1) or [(None, 0)])[0][0],
            "stt": self.stt, "saved": self.saved,
        }

    def restore(self, items: list[dict]) -> None:
        """Rebuild after a server restart from the client's local copy (the client keeps every segment)."""
        for it in items[:5000]:
            seg = Segment(id=int(it["id"]), start_ms=int(it["start_ms"]), end_ms=int(it["end_ms"]),
                          raw=str(it["raw"])[:2000], language=it.get("language"),
                          corrected=(str(it["corrected"])[:2000] if it.get("corrected") else None),
                          review=it.get("review") if it.get("review") in ("corrected", "unchanged", "uncertain",
                                                                         "skipped") else "pending")
            self.segments.append(seg)
            self.bump(seg)


class Conflict(Exception):
    def __init__(self, active_id: str):
        super().__init__(active_id)
        self.active_id = active_id


class Registry:
    """In-memory sessions; one active lecture per user (protects against duplicated captures)."""

    def __init__(self):
        self.sessions: dict[str, LectureSession] = {}

    def prune(self) -> None:
        now = time.time()
        for sid in [k for k, s in self.sessions.items() if now - s.updated_at > SESSION_TTL_S]:
            del self.sessions[sid]

    def open(self, sid: str, user_id: int, force: bool, restore: list[dict] | None) -> LectureSession:
        self.prune()
        sess = self.sessions.get(sid)
        if sess is not None:
            if sess.user_id != user_id:
                raise KeyError(sid)
            if sess.status == "finished":
                sess.status = "active"
                sess.bump()
            return sess
        others = [s for s in self.sessions.values() if s.user_id == user_id and s.status != "finished"]
        alive = [s for s in others if time.time() - s.seen < ALIVE_S]
        if alive and not force:
            raise Conflict(alive[0].id)  # another tab is captioning right now
        # abandoned sessions (tab closed without "Finalizar") are closed; their text stays saved by autosave
        for other in others:
            other.status = "finished"
            other.bump()
        sess = LectureSession(sid, user_id)
        if restore:
            sess.restore(restore)
        self.sessions[sid] = sess
        return sess

    def get(self, sid: str, user_id: int) -> LectureSession:
        sess = self.sessions.get(sid)
        if sess is None or sess.user_id != user_id:
            raise KeyError(sid)
        sess.seen = time.time()
        return sess


# --------------------------------------------------------------------------- transcription
def stt_prompt(sess: LectureSession) -> str | None:
    """Whisper prompt: lecture context + the last words, for continuity of terms and punctuation."""
    if sess.opt("TATU_WHISPER_STT_PROMPT") == "0":
        return None
    c = sess.classification or {}
    ctx = f"Aula de {c['subject']}: {c['topic']}. " if c.get("classification_status") == "classified" else ""
    tail = " ".join(sess.text(400).split()[-30:])
    prompt = (ctx + tail).strip()
    return prompt[-600:] or None


async def ingest_chunk(sess: LectureSession, groq: GroqClient, wav: bytes, meta: ChunkMeta) -> list[Segment]:
    async with sess.chunk_lock:  # chunks are applied strictly in order
        if meta.seq <= sess.last_seq:
            return []  # client retry of a chunk already applied
        key, _ = api_key()
        lang_setting = sess.opt("TATU_WHISPER_LANGUAGE")
        language = sess.language if lang_setting == "auto" else lang_setting
        model = sess.opt("TATU_WHISPER_STT_MODEL")
        try:
            res = await groq.transcribe(key, wav, model, language, stt_prompt(sess))
        except GroqError as exc:
            telemetry.record("groq_stt", 0, ok=False, kind=exc.kind)
            raise
        telemetry.record("groq_stt", res.get("_latency_s", 0) * 1000, model=model)
        sess.last_seq = meta.seq
        sess.stt = {"chunks": sess.stt["chunks"] + 1, "last_latency_s": res.get("_latency_s"), "model": model}

        detected = LANG_CODES.get(str(res.get("language") or "").lower())
        if detected and lang_setting == "auto" and not sess.language:
            sess.lang_votes[detected] += 1
            top, n = sess.lang_votes.most_common(1)[0]
            if n >= 3 and n / sum(sess.lang_votes.values()) >= 0.7:
                sess.language = top  # stop per-chunk language flips on short, ambiguous chunks

        raw_segments = res.get("segments") or [{"text": res.get("text", ""), "start": 0,
                                                "end": (meta.end_ms - meta.start_ms) / 1000}]
        prev_tail = " ".join(s.raw for s in sess.segments[-2:])
        added: list[Segment] = []
        for s in raw_segments:
            start = meta.start_ms + int(float(s.get("start", 0)) * 1000)
            end = min(meta.end_ms, meta.start_ms + int(float(s.get("end", 0)) * 1000))
            if meta.overlap_ms and end <= meta.start_ms + meta.overlap_ms:
                continue  # entirely inside audio already transcribed
            if is_hallucination(s, meta.voiced_ms):
                continue
            text = " ".join(str(s.get("text", "")).split())
            if not added and meta.overlap_ms:
                text = overlap_cut(prev_tail, text)
            if not re.search(r"\w", text):
                continue
            last = added[-1] if added else (sess.segments[-1] if sess.segments else None)
            if last and same_text(last.raw, text) and start - last.end_ms < 2000:
                continue  # duplicated decode
            start = max(start, last.end_ms if last else 0)
            seg = Segment(id=(sess.segments[-1].id + 1 if sess.segments else 1), start_ms=start,
                          end_ms=max(end, start), raw=text, language=detected,
                          review="pending" if sess.opt("TATU_WHISPER_AUTO_REVIEW") == "1" else "skipped")
            sess.segments.append(seg)
            sess.bump(seg)
            added.append(seg)
        return added


# --------------------------------------------------------------------------- LLM review (background)
def kick(sess: LectureSession, groq: GroqClient) -> None:
    """Start the review task if idle. Called after chunks and on polls (time-based triggers)."""
    if sess.review_task is None or sess.review_task.done():
        sess.review_task = asyncio.create_task(review_once(sess, groq))


def _pending(sess: LectureSession) -> list[Segment]:
    return [s for s in sess.segments if s.review == "pending"]


async def review_once(sess: LectureSession, groq: GroqClient, force: bool = False) -> None:
    key, _ = api_key()
    if not key:
        sess.llm = {"state": "disabled", "error": "Chave da Groq não configurada."}
        return
    if not force and time.time() < sess.llm_pause_until:
        return
    model = sess.opt("TATU_WHISPER_LLM_MODEL")
    max_tokens = int(sess.opt("TATU_WHISPER_LLM_MAX_TOKENS"))
    stage = "classify"
    try:
        total = sum(len(s.raw) for s in sess.segments)
        fresh = total - sess.chars_at_classify
        if ((sess.classification is None and total >= CLASSIFY_FIRST_CHARS) or fresh >= CLASSIFY_EVERY_CHARS
                or (fresh >= 200 and time.time() - sess.classified_at >= CLASSIFY_EVERY_S) or (force and fresh > 0)):
            sess.llm = {"state": "classifying", "error": None}
            t0 = time.perf_counter()
            data = await groq.chat_json(key, model, classify_messages(sess.text(6000), sess.classification),
                                        CLASSIFICATION_SCHEMA, "classificacao_pedagogica", max_tokens)
            telemetry.record("classify", (time.perf_counter() - t0) * 1000)
            sess.classification = clean_classification(data)
            sess.chars_at_classify, sess.classified_at = total, time.time()
            sess.bump()
            sess.class_version = sess.version

        pending = _pending(sess)
        if pending and (force or sum(len(s.raw) for s in pending) >= CORRECT_BATCH_CHARS
                        or time.time() - pending[0].created >= CORRECT_MAX_WAIT_S):
            batch, size = [], 0
            for s in pending:
                if batch and size + len(s.raw) > CORRECT_MAX_CHARS:
                    break
                batch.append(s)
                size += len(s.raw)
            first = sess.segments.index(batch[0])
            context = " ".join(s.best for s in sess.segments[max(0, first - 2):first])
            level = int(sess.opt("TATU_WHISPER_CORRECTION_LEVEL"))
            sess.llm = {"state": "correcting", "error": None}
            stage, t0 = "correct", time.perf_counter()
            data = await groq.chat_json(key, model, correction_messages(
                [{"id": s.id, "text": s.raw} for s in batch], context, sess.classification, level),
                CORRECTION_SCHEMA, "revisao_legendas", max_tokens)
            telemetry.record("correct", (time.perf_counter() - t0) * 1000, segments=len(batch))
            proposals = {int(c["id"]): c for c in data.get("corrections", []) if isinstance(c, dict) and "id" in c}
            for s in batch:
                c = proposals.get(s.id)
                if c is None:
                    s.review, s.corrected = "unchanged", None
                else:
                    state, text, changes = judge_correction(s.raw, str(c.get("text", "")),
                                                            float(c.get("confidence") or 0), level)
                    s.uncertain = [u for u in (c.get("uncertain") or []) if isinstance(u, str) and u][:5]
                    s.review = "uncertain" if state == "unchanged" and s.uncertain else state
                    s.corrected = text if state == "corrected" else None
                    s.confidence, s.changes = float(c.get("confidence") or 0), changes
                sess.bump(s)
        sess.llm = {"state": "idle", "error": None}
    except GroqError as exc:
        telemetry.record(stage, 0, ok=False, kind=exc.kind)
        LOG.warning("review failed for session %s: %s (%s)", sess.id, exc.kind, exc.status)
        sess.llm = {"state": "error", "error": exc.message, "kind": exc.kind}
        sess.llm_pause_until = time.time() + min(60.0, exc.retry_after or 15.0)
        sess.bump()


async def flush(sess: LectureSession, groq: GroqClient, timeout_s: float = 45.0) -> None:
    """Finish pending review before closing (best effort, bounded)."""
    async def run():
        if sess.review_task and not sess.review_task.done():
            await sess.review_task
        for _ in range(6):
            await review_once(sess, groq, force=True)
            if not _pending(sess) or sess.llm.get("state") == "error":
                return
    try:
        await asyncio.wait_for(run(), timeout_s)
    except asyncio.TimeoutError:
        sess.llm = {"state": "error", "error": "Revisão final excedeu o tempo; o texto original foi mantido."}
