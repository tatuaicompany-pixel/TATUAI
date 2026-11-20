"""EduTrack adapter: stores lecture material in EduTrack's EXISTING tables (no schema change, no migration).

Mapping
- lectures            -> the class itself (subject, title = topic, language, status, timestamps)
- transcripts(raw)    -> Whisper's original transcription, segment by segment (start/end ms)
- transcripts(corrected) -> LLM-reviewed text (falls back to the original where no correction was accepted)
- learning_events     -> owner (user_id) + pedagogical metadata in `payload` (event_type "lecture_material");
                         `payload.session_id` makes saving idempotent (no duplicated lectures).
Audio is never stored (audio_storage_key stays NULL).
"""
from __future__ import annotations

import threading
from collections import defaultdict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import LearningEvent, Lecture, Subject, Transcript, TranscriptSegment, User
from tatu_whisper.pedagogy import UNKNOWN
from tatu_whisper.reconcile import norm
from tatu_whisper.sessions import LectureSession

EVENT_TYPE = "lecture_material"
# Classification categories whose EduTrack subject has another name.
ALIASES = {"lingua portuguesa": "portugues"}
_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


class SubjectRequired(Exception):
    pass


def _key(name: str) -> str:
    return " ".join(norm(name).split())


def resolve_subject(db: Session, classified: str | None, override_id: int | None) -> Subject:
    if override_id:
        subject = db.get(Subject, override_id)
        if subject is None or not subject.is_active:
            raise SubjectRequired("Disciplina escolhida não existe ou está inativa no EduTrack.")
        return subject
    if classified and classified != UNKNOWN:
        wanted = ALIASES.get(_key(classified), _key(classified))
        for subject in db.scalars(select(Subject).where(Subject.is_active.is_(True))):
            if _key(subject.name) == wanted:
                return subject
    raise SubjectRequired("A disciplina desta aula não foi identificada ou não está cadastrada no EduTrack. "
                          "Escolha a disciplina para salvar.")


def _event(db: Session, user_id: int, session_id: str) -> LearningEvent | None:
    return db.scalar(select(LearningEvent).where(
        LearningEvent.user_id == user_id, LearningEvent.event_type == EVENT_TYPE,
        LearningEvent.payload["session_id"].as_string() == session_id))


def _transcript(db: Session, lecture: Lecture, kind: str) -> Transcript:
    t = db.scalar(select(Transcript).where(Transcript.lecture_id == lecture.id, Transcript.kind == kind))
    if t is None:
        t = Transcript(lecture_id=lecture.id, kind=kind, language=lecture.language)
        db.add(t)
        db.flush()
    return t


def persist(db: Session, user: User, sess: LectureSession, subject_id: int | None, final: bool) -> dict:
    """Create or update (idempotent per session) the lecture material of `sess`."""
    if not sess.segments:
        raise SubjectRequired("Ainda não há legendas para salvar.")
    with _locks[sess.id]:
        c = sess.classification or {}
        subject = resolve_subject(db, c.get("subject"), subject_id)
        language = sess.language or next((s.language for s in sess.segments if s.language), None) or "pt"
        event = _event(db, user.id, sess.id)
        lecture = db.get(Lecture, event.payload.get("lecture_id")) if event else None
        if lecture is None:
            lecture = Lecture(subject_id=subject.id, title="", language=language,
                              teacher_id=user.id if user.role == "teacher" else None, audio_storage_key=None)
            db.add(lecture)
            db.flush()
        lecture.subject_id = subject.id
        lecture.title = (c.get("topic") or f"Aula de {subject.name}")[:255]
        lecture.language = language[:16]
        lecture.transcription_status = "completed" if final else "in_progress"

        for kind in ("raw", "corrected"):
            t = _transcript(db, lecture, kind)
            t.language = lecture.language
            db.execute(delete(TranscriptSegment).where(TranscriptSegment.transcript_id == t.id))
            db.add_all(TranscriptSegment(transcript_id=t.id, sequence=s.id, start_ms=s.start_ms, end_ms=s.end_ms,
                                         text=s.raw if kind == "raw" else s.best) for s in sess.segments)

        payload = {
            "session_id": sess.id, "lecture_id": lecture.id, "source": "tatu_whisper",
            "classified_subject": c.get("subject"), "knowledge_area": c.get("knowledge_area"),
            "topic": c.get("topic"), "subtopics": c.get("subtopics", []), "concepts": c.get("concepts", []),
            "keywords": c.get("keywords", []), "definitions": c.get("definitions", []),
            "formulas": c.get("formulas", []), "names": c.get("names", []), "summary": c.get("summary", ""),
            "confidence": c.get("confidence"), "classification_status": c.get("classification_status", "pending"),
            "subject_overridden": bool(subject_id), "stt_model": sess.stt.get("model"),
            "review": {str(s.id): {"state": s.review, "uncertain": s.uncertain, "changes": s.changes}
                       for s in sess.segments if s.review in ("corrected", "uncertain")},
            "duration_ms": sess.segments[-1].end_ms, "final": final,
        }
        if event is None:
            event = LearningEvent(user_id=user.id, subject_id=subject.id, event_type=EVENT_TYPE, payload=payload)
            db.add(event)
        else:
            event.subject_id = subject.id
            event.payload = payload  # reassign: JSON columns do not track in-place mutation
        db.commit()
        return {"lecture_id": lecture.id, "subject_id": subject.id, "subject": subject.name}


# --------------------------------------------------------------------------- library
def _item(event: LearningEvent, lecture: Lecture, subject: Subject | None) -> dict:
    p = event.payload or {}
    return {
        "lecture_id": lecture.id, "session_id": p.get("session_id"),
        "subject_id": lecture.subject_id, "subject": subject.name if subject else None,
        "topic": lecture.title, "subtopics": p.get("subtopics", []), "keywords": p.get("keywords", []),
        "summary": p.get("summary", ""), "confidence": p.get("confidence"),
        "classification_status": p.get("classification_status"), "language": lecture.language,
        "status": lecture.transcription_status, "duration_ms": p.get("duration_ms"),
        "created_at": lecture.created_at.isoformat() if lecture.created_at else None,
        "updated_at": lecture.updated_at.isoformat() if lecture.updated_at else None,
    }


def _owned(db: Session, user: User):
    rows = db.execute(
        select(LearningEvent, Lecture, Subject)
        .join(Lecture, Lecture.id == LearningEvent.payload["lecture_id"].as_integer())
        .outerjoin(Subject, Subject.id == Lecture.subject_id)
        .where(LearningEvent.user_id == user.id, LearningEvent.event_type == EVENT_TYPE)
        .order_by(Lecture.created_at.desc())
    ).all()
    return rows


def library(db: Session, user: User, q: str | None, subject_id: int | None) -> list[dict]:
    rows = [r for r in _owned(db, user) if not subject_id or r[1].subject_id == subject_id]
    if not q or not q.strip():
        return [_item(*r) for r in rows]
    needle = _key(q)
    texts: dict[int, str] = defaultdict(str)
    if rows:
        for lecture_id, text in db.execute(
                select(Transcript.lecture_id, TranscriptSegment.text)
                .join(TranscriptSegment, TranscriptSegment.transcript_id == Transcript.id)
                .where(Transcript.lecture_id.in_([r[1].id for r in rows]))):
            texts[lecture_id] += " " + text
    out = []
    for event, lecture, subject in rows:
        p = event.payload or {}
        hay = " ".join([lecture.title or "", subject.name if subject else "", p.get("summary", ""),
                        " ".join(p.get("keywords", []) + p.get("subtopics", []) + p.get("concepts", [])),
                        texts.get(lecture.id, "")])
        if needle in _key(hay):
            out.append(_item(event, lecture, subject))
    return out


def detail(db: Session, user: User, lecture_id: int) -> dict | None:
    row = next((r for r in _owned(db, user) if r[1].id == lecture_id), None)
    if row is None:
        return None
    event, lecture, subject = row
    p = event.payload or {}
    out = _item(event, lecture, subject) | {
        "knowledge_area": p.get("knowledge_area"), "concepts": p.get("concepts", []),
        "definitions": p.get("definitions", []), "formulas": p.get("formulas", []), "names": p.get("names", []),
        "review": p.get("review", {}), "transcripts": {},
    }
    for t in db.scalars(select(Transcript).where(Transcript.lecture_id == lecture.id)):
        out["transcripts"][t.kind] = [
            {"sequence": s.sequence, "start_ms": s.start_ms, "end_ms": s.end_ms, "text": s.text}
            for s in db.scalars(select(TranscriptSegment).where(TranscriptSegment.transcript_id == t.id)
                                .order_by(TranscriptSegment.sequence))]
    return out
