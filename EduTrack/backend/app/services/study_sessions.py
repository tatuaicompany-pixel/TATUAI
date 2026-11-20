"""Server-side authority for study-session time accounting.

The browser clock is never trusted: the backend computes every duration delta
from server timestamps. Events are idempotent via ``client_event_id``, and the
database enforces a single active/paused session per (student, subject) through
a partial unique index.
"""
from datetime import timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import StudySession, StudySessionEvent
from app.models.base import as_utc_naive, utcnow
from app.models.enums import SessionStatus

ACTIVE = SessionStatus.active.value
PAUSED = SessionStatus.paused.value
COMPLETED = SessionStatus.completed.value
ABANDONED = SessionStatus.abandoned.value
CANCELLED = SessionStatus.cancelled.value

NON_TERMINAL = (ACTIVE, PAUSED)
TERMINAL = (COMPLETED, ABANDONED, CANCELLED)


class NotFoundError(Exception):
    pass


class SessionStateError(Exception):
    pass


def _now():
    return utcnow()


def _get_for_update(db: Session, session_id: int) -> Optional[StudySession]:
    return db.execute(
        select(StudySession).where(StudySession.id == session_id).with_for_update()
    ).scalar_one_or_none()


def _ensure_owner(session: StudySession, student_id: int) -> None:
    if session.student_id != student_id:
        raise SessionStateError("Session does not belong to this user")


def _active_elapsed(session: StudySession, now) -> int:
    if session.last_active_at is None:
        return 0
    elapsed = int((now - as_utc_naive(session.last_active_at)).total_seconds())
    return max(elapsed, 0)


def _paused_elapsed(session: StudySession, now) -> int:
    if session.paused_at is None:
        return 0
    elapsed = int((now - as_utc_naive(session.paused_at)).total_seconds())
    return max(elapsed, 0)


def _event_exists(db: Session, session_id: int, client_event_id: Optional[str]) -> bool:
    if not client_event_id:
        return False
    return (
        db.scalar(
            select(StudySessionEvent.id).where(
                StudySessionEvent.session_id == session_id,
                StudySessionEvent.client_event_id == client_event_id,
            )
        )
        is not None
    )


def _record_event(db: Session, session_id: int, event_type: str, client_event_id: Optional[str] = None, payload: Optional[dict] = None) -> None:
    db.add(
        StudySessionEvent(
            session_id=session_id,
            event_type=event_type,
            occurred_at=_now(),
            client_event_id=client_event_id,
            payload=payload or {},
        )
    )


def _commit_or_recover(db: Session, session_id: int) -> StudySession:
    """Commit; on a unique-constraint race, roll back and return committed state."""
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        session = _get_for_update(db, session_id)
        if session is None:
            raise NotFoundError("Session not found")
        db.commit()
        return session
    return _get_for_update(db, session_id)


def start_session(db: Session, *, student_id: int, subject_id: int, source: str = "web", client_event_id: Optional[str] = None) -> StudySession:
    """Start (or idempotently return) the open session for a student+subject."""
    existing = db.execute(
        select(StudySession)
        .where(
            StudySession.student_id == student_id,
            StudySession.subject_id == subject_id,
            StudySession.status.in_(NON_TERMINAL),
        )
        .with_for_update()
    ).scalars().first()
    if existing is not None:
        db.commit()
        return existing

    now = _now()
    session = StudySession(
        student_id=student_id,
        subject_id=subject_id,
        source=source,
        status=ACTIVE,
        started_at=now,
        last_active_at=now,
        last_activity_at=now,
        effective_duration_seconds=0,
        paused_seconds=0,
        pause_count=0,
    )
    db.add(session)
    try:
        db.flush()
        _record_event(db, session.id, "start", client_event_id, {"subject_id": subject_id})
        db.commit()
        return session
    except IntegrityError:
        # Concurrent start created the session first (partial unique index).
        db.rollback()
        existing = db.execute(
            select(StudySession)
            .where(
                StudySession.student_id == student_id,
                StudySession.subject_id == subject_id,
                StudySession.status.in_(NON_TERMINAL),
            )
        ).scalars().first()
        if existing is None:
            raise SessionStateError("Could not start session")
        db.commit()
        return existing


def pause_session(db: Session, *, session_id: int, student_id: int, client_event_id: str) -> StudySession:
    session = _get_for_update(db, session_id)
    if session is None:
        raise NotFoundError("Session not found")
    _ensure_owner(session, student_id)

    if session.status == PAUSED or _event_exists(db, session_id, client_event_id):
        db.commit()
        return session
    if session.status != ACTIVE:
        raise SessionStateError(f"Cannot pause a session in status '{session.status}'")

    now = _now()
    session.effective_duration_seconds += _active_elapsed(session, now)
    session.last_active_at = None
    session.status = PAUSED
    session.paused_at = now
    session.pause_count = (session.pause_count or 0) + 1
    session.last_activity_at = now
    _record_event(db, session.id, "pause", client_event_id, {})
    return _commit_or_recover(db, session_id)


def resume_session(db: Session, *, session_id: int, student_id: int, client_event_id: str) -> StudySession:
    session = _get_for_update(db, session_id)
    if session is None:
        raise NotFoundError("Session not found")
    _ensure_owner(session, student_id)

    if session.status == ACTIVE or _event_exists(db, session_id, client_event_id):
        db.commit()
        return session
    if session.status != PAUSED:
        raise SessionStateError(f"Cannot resume a session in status '{session.status}'")

    now = _now()
    session.paused_seconds = (session.paused_seconds or 0) + _paused_elapsed(session, now)
    session.paused_at = None
    session.status = ACTIVE
    session.last_active_at = now
    session.last_activity_at = now
    _record_event(db, session.id, "resume", client_event_id, {})
    return _commit_or_recover(db, session_id)


def end_session(db: Session, *, session_id: int, student_id: int, client_event_id: str, reason: str = "user_ended") -> StudySession:
    session = _get_for_update(db, session_id)
    if session is None:
        raise NotFoundError("Session not found")
    _ensure_owner(session, student_id)

    if session.status in TERMINAL or _event_exists(db, session_id, client_event_id):
        db.commit()
        return session

    now = _now()
    if session.status == ACTIVE:
        session.effective_duration_seconds += _active_elapsed(session, now)
        session.last_active_at = None
    elif session.status == PAUSED:
        session.paused_seconds = (session.paused_seconds or 0) + _paused_elapsed(session, now)
        session.paused_at = None
    else:
        raise SessionStateError(f"Cannot end a session in status '{session.status}'")

    session.status = COMPLETED
    session.end_reason = reason
    session.ended_at = now
    session.last_activity_at = now
    _record_event(db, session.id, "end", client_event_id, {"reason": reason})
    return _commit_or_recover(db, session_id)


def heartbeat(db: Session, *, session_id: int, student_id: int) -> StudySession:
    session = _get_for_update(db, session_id)
    if session is None:
        raise NotFoundError("Session not found")
    _ensure_owner(session, student_id)
    if session.status != ACTIVE:
        raise SessionStateError("Session is not active")
    session.last_activity_at = _now()
    db.commit()
    return session


def reconcile_abandoned_sessions(
    db: Session,
    *,
    now=None,
    idle_timeout_minutes: Optional[int] = None,
    max_duration_hours: Optional[int] = None,
) -> int:
    """Detect and close sessions that were apparently abandoned.

    Rule 1 (idle): an ACTIVE session with no activity for longer than the idle
    timeout accrues active time only up to its last activity, then is abandoned.
    Rule 2 (max duration): any ACTIVE/PAUSED session running longer than the max
    duration is capped and abandoned.
    """
    now = now or _now()
    idle_minutes = idle_timeout_minutes or settings.session_idle_timeout_minutes
    max_hours = max_duration_hours or settings.session_max_duration_hours
    idle_cutoff = now - timedelta(minutes=idle_minutes)
    closed = 0

    idle_sessions = db.execute(
        select(StudySession)
        .where(
            StudySession.status == ACTIVE,
            StudySession.last_activity_at < idle_cutoff,
        )
        .with_for_update()
    ).scalars().all()

    for s in idle_sessions:
        last_activity = as_utc_naive(s.last_activity_at) or as_utc_naive(s.started_at)
        if s.last_active_at is not None:
            s.effective_duration_seconds += _active_elapsed(s, last_activity)
        s.last_active_at = None
        s.paused_at = None
        s.status = ABANDONED
        s.end_reason = "timeout"
        s.ended_at = last_activity
        closed += 1

    max_start_cutoff = now - timedelta(hours=max_hours)
    long_sessions = db.execute(
        select(StudySession)
        .where(
            StudySession.status.in_(NON_TERMINAL),
            StudySession.started_at < max_start_cutoff,
        )
        .with_for_update()
    ).scalars().all()

    for s in long_sessions:
        cap = as_utc_naive(s.started_at) + timedelta(hours=max_hours)
        if s.status == ACTIVE and s.last_active_at is not None:
            end_time = min(cap, as_utc_naive(s.last_activity_at) or cap)
            s.effective_duration_seconds += _active_elapsed(s, end_time)
        s.last_active_at = None
        s.paused_at = None
        s.status = ABANDONED
        s.end_reason = "timeout"
        s.ended_at = cap
        closed += 1

    db.commit()
    return closed


def live_duration_seconds(session: StudySession, now=None) -> int:
    """Effective duration including the current in-flight active segment."""
    now = now or _now()
    effective = session.effective_duration_seconds or 0
    if session.status == ACTIVE:
        effective += _active_elapsed(session, now)
    return max(effective, 0)

