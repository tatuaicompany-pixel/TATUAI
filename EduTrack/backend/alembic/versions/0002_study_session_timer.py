"""Study session timer bookkeeping and duplicate-session guard.

Revision ID: 0002_study_session_timer
Revises: 76d93c551c00
Create Date: 2026-10-15

Adds server-side timer columns and a partial unique index that prevents more
than one active/paused session per (student, subject), enforced by the database.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_study_session_timer"
down_revision: Union[str, None] = "76d93c551c00"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("study_sessions", sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("study_sessions", sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("study_sessions", sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("study_sessions", sa.Column("paused_seconds", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("study_sessions", sa.Column("pause_count", sa.Integer(), nullable=False, server_default="0"))

    op.create_index(
        "uq_active_session_per_student_subject",
        "study_sessions",
        ["student_id", "subject_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('active','paused')"),
        sqlite_where=sa.text("status IN ('active','paused')"),
    )


def downgrade() -> None:
    op.drop_index("uq_active_session_per_student_subject", table_name="study_sessions")
    op.drop_column("study_sessions", "pause_count")
    op.drop_column("study_sessions", "paused_seconds")
    op.drop_column("study_sessions", "last_activity_at")
    op.drop_column("study_sessions", "paused_at")
    op.drop_column("study_sessions", "last_active_at")
