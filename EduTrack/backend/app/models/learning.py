"""Study sessions, their idempotent event log, and learning events."""
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    text,
)

from app.models.base import Base, utcnow


class StudySession(Base):
    __tablename__ = "study_sessions"
    # Only ONE non-terminal session (active or paused) per student+subject.
    # Enforced at the database level to prevent duplicate/conflicting sessions.
    __table_args__ = (
        Index(
            "uq_active_session_per_student_subject",
            "student_id",
            "subject_id",
            unique=True,
            sqlite_where=text("status IN ('active','paused')"),
            postgresql_where=text("status IN ('active','paused')"),
        ),
    )

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    effective_duration_seconds = Column(Integer, nullable=False, default=0)
    status = Column(String(32), nullable=False, default="active")  # active|paused|completed|abandoned|cancelled
    end_reason = Column(String(32), nullable=True)  # user_ended|timeout|disconnect|duplicate_reconciled|admin_ended
    source = Column(String(32), nullable=False, default="web")
    # Timer bookkeeping (server-side authority for time accounting):
    last_active_at = Column(DateTime(timezone=True), nullable=True)   # start of current active segment
    paused_at = Column(DateTime(timezone=True), nullable=True)        # start of current paused segment
    last_activity_at = Column(DateTime(timezone=True), nullable=True)  # last client activity (heartbeat/event)
    paused_seconds = Column(Integer, nullable=False, default=0, server_default="0")
    pause_count = Column(Integer, nullable=False, default=0, server_default="0")
    is_demo = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)



class StudySessionEvent(Base):
    """Durable event log for idempotency and reconciliation.

    client_event_id provides idempotency: a repeated event with the same
    (session_id, client_event_id) is ignored.
    """
    __tablename__ = "study_session_events"
    __table_args__ = (UniqueConstraint("session_id", "client_event_id", name="uq_session_event"),)

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("study_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(32), nullable=False)  # start|pause|resume|end|heartbeat|reconcile
    occurred_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    client_event_id = Column(String(128), nullable=True)
    payload = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class LearningEvent(Base):
    __tablename__ = "learning_events"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=True)
    event_type = Column(String(32), nullable=False)  # see LearningEventType
    occurred_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    payload = Column(JSON, nullable=False, default=dict)
    is_demo = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
