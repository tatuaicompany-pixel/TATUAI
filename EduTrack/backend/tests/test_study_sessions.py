"""Tests for the study-session timer (server-side time authority)."""
from datetime import timedelta

from sqlalchemy import func, select

from app.models import StudySession
from app.models.base import utcnow
from app.services import study_sessions as svc
from conftest import auth_headers, create_subject, create_user


def _start(client, headers, subject_id, client_event_id):
    return client.post(
        "/api/v1/study-sessions/start",
        json={"subject_id": subject_id, "client_event_id": client_event_id},
        headers=headers,
    )


def test_full_lifecycle_and_idempotency(client, db):
    create_user(db, email="aluno@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    headers = auth_headers(client, "aluno@escola.com")

    r = _start(client, headers, subject.id, "evt-start-0001")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "active"
    session_id = body["id"]

    r2 = _start(client, headers, subject.id, "evt-start-0002")
    assert r2.status_code == 200
    assert r2.json()["id"] == session_id

    r = client.post(
        f"/api/v1/study-sessions/{session_id}/pause",
        json={"client_event_id": "evt-pause-0001"},
        headers=headers,
    )
    assert r.json()["status"] == "paused"
    assert r.json()["pause_count"] == 1

    r_dup = client.post(
        f"/api/v1/study-sessions/{session_id}/pause",
        json={"client_event_id": "evt-pause-0001"},
        headers=headers,
    )
    assert r_dup.json()["status"] == "paused"
    assert r_dup.json()["pause_count"] == 1

    r = client.post(
        f"/api/v1/study-sessions/{session_id}/resume",
        json={"client_event_id": "evt-resume-0001"},
        headers=headers,
    )
    assert r.json()["status"] == "active"

    r = client.post(
        f"/api/v1/study-sessions/{session_id}/end",
        json={"client_event_id": "evt-end-0001", "reason": "user_ended"},
        headers=headers,
    )
    assert r.json()["status"] == "completed"
    assert r.json()["end_reason"] == "user_ended"

    r = client.post(
        f"/api/v1/study-sessions/{session_id}/end",
        json={"client_event_id": "evt-end-0002", "reason": "user_ended"},
        headers=headers,
    )
    assert r.json()["status"] == "completed"


def test_invalid_transition_rejected(client, db):
    create_user(db, email="aluno@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    headers = auth_headers(client, "aluno@escola.com")

    session_id = _start(client, headers, subject.id, "evt-start-0001").json()["id"]
    client.post(f"/api/v1/study-sessions/{session_id}/pause", json={"client_event_id": "evt-pause-1"}, headers=headers)
    client.post(f"/api/v1/study-sessions/{session_id}/resume", json={"client_event_id": "evt-resume-1"}, headers=headers)
    client.post(f"/api/v1/study-sessions/{session_id}/end", json={"client_event_id": "evt-end-1"}, headers=headers)

    r = client.post(
        f"/api/v1/study-sessions/{session_id}/resume",
        json={"client_event_id": "evt-resume-2"},
        headers=headers,
    )
    assert r.status_code == 409


def test_ownership_isolation(client, db):
    create_user(db, email="aluno@escola.com", role="student")
    create_user(db, email="outro@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    headers_a = auth_headers(client, "aluno@escola.com")
    headers_b = auth_headers(client, "outro@escola.com")

    session_id = _start(client, headers_a, subject.id, "evt-start-0001").json()["id"]

    r = client.post(
        f"/api/v1/study-sessions/{session_id}/pause",
        json={"client_event_id": "evt-pause-0001"},
        headers=headers_b,
    )
    assert r.status_code == 409


def test_pause_accrues_active_time(db):
    student = create_user(db, email="tempo@escola.com", role="student")
    subject = create_subject(db, name="Física")

    session = svc.start_session(db, student_id=student.id, subject_id=subject.id, client_event_id="evt-1")
    session.last_active_at = utcnow() - timedelta(seconds=120)
    db.commit()

    paused = svc.pause_session(db, session_id=session.id, student_id=student.id, client_event_id="evt-2")
    assert 119 <= paused.effective_duration_seconds <= 200


def test_reconcile_abandons_idle_session(db):
    student = create_user(db, email="abandono@escola.com", role="student")
    subject = create_subject(db, name="História")

    session = svc.start_session(db, student_id=student.id, subject_id=subject.id, client_event_id="evt-1")
    session.last_activity_at = utcnow() - timedelta(hours=2)
    session.last_active_at = utcnow() - timedelta(hours=2)
    db.commit()

    closed = svc.reconcile_abandoned_sessions(db, idle_timeout_minutes=30, max_duration_hours=12)
    assert closed >= 1

    db.refresh(session)
    assert session.status == "abandoned"
    assert session.end_reason == "timeout"
    assert session.effective_duration_seconds == 0


def test_partial_unique_index_blocks_duplicate_active_sessions(client, db):
    create_user(db, email="aluno@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    headers = auth_headers(client, "aluno@escola.com")

    s1 = _start(client, headers, subject.id, "evt-start-0001").json()
    s2 = _start(client, headers, subject.id, "evt-start-0002").json()
    assert s1["id"] == s2["id"]

    count = db.scalar(
        select(func.count())
        .select_from(StudySession)
        .where(StudySession.subject_id == subject.id, StudySession.status.in_(["active", "paused"]))
    )
    assert count == 1

