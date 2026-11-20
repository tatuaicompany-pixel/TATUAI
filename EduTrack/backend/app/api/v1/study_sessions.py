"""Study session timer endpoints (server-side authority for time accounting)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import StudySession, Subject, User
from app.models.base import as_utc_naive
from app.models.enums import SessionStatus
from app.schemas.study_session import (
    StudySessionEnd,
    StudySessionEventIn,
    StudySessionOut,
    StudySessionStart,
)
from app.services import study_sessions as svc

router = APIRouter()

ACTIVE = SessionStatus.active.value
PAUSED = SessionStatus.paused.value


def _serialize(session: StudySession) -> StudySessionOut:
    now = svc._now()
    paused = session.paused_seconds or 0
    if session.status == PAUSED and session.paused_at:
        paused += svc._paused_elapsed(session, now)
    return StudySessionOut(
        id=session.id,
        subject_id=session.subject_id,
        status=session.status,
        started_at=as_utc_naive(session.started_at),
        ended_at=as_utc_naive(session.ended_at),
        effective_duration_seconds=session.effective_duration_seconds or 0,
        live_duration_seconds=svc.live_duration_seconds(session, now),
        paused_seconds=max(paused, 0),
        pause_count=session.pause_count or 0,
        end_reason=session.end_reason,
        is_demo=session.is_demo,
    )


def _run(action):
    try:
        return action()
    except svc.NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except svc.SessionStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/start", response_model=StudySessionOut)
def start_session(
    payload: StudySessionStart,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("student")),
):
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=404, detail="Subject not found")

    def _do():
        return svc.start_session(
            db,
            student_id=user.id,
            subject_id=payload.subject_id,
            source=payload.source,
            client_event_id=payload.client_event_id,
        )

    return _serialize(_run(_do))


@router.get("/current", response_model=StudySessionOut)
def current_session(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("student")),
):
    session = db.execute(
        select(StudySession)
        .where(
            StudySession.student_id == user.id,
            StudySession.status.in_([ACTIVE, PAUSED]),
        )
        .order_by(StudySession.id.desc())
    ).scalars().first()
    if session is None:
        raise HTTPException(status_code=404, detail="No active study session")
    return _serialize(session)


@router.post("/{session_id}/pause", response_model=StudySessionOut)
def pause_session(
    session_id: int,
    payload: StudySessionEventIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("student")),
):
    return _serialize(
        _run(lambda: svc.pause_session(db, session_id=session_id, student_id=user.id, client_event_id=payload.client_event_id))
    )


@router.post("/{session_id}/resume", response_model=StudySessionOut)
def resume_session(
    session_id: int,
    payload: StudySessionEventIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("student")),
):
    return _serialize(
        _run(lambda: svc.resume_session(db, session_id=session_id, student_id=user.id, client_event_id=payload.client_event_id))
    )


@router.post("/{session_id}/end", response_model=StudySessionOut)
def end_session(
    session_id: int,
    payload: StudySessionEnd,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("student")),
):
    return _serialize(
        _run(lambda: svc.end_session(db, session_id=session_id, student_id=user.id, client_event_id=payload.client_event_id, reason=payload.reason))
    )


@router.post("/{session_id}/heartbeat", response_model=StudySessionOut)
def heartbeat(
    session_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("student")),
):
    return _serialize(_run(lambda: svc.heartbeat(db, session_id=session_id, student_id=user.id)))


@router.post("/reconcile")
def reconcile(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    count = svc.reconcile_abandoned_sessions(db)
    return {"reconciled": count}
