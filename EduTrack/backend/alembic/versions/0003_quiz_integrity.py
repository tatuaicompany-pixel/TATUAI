"""Quiz/attempt integrity constraints.

Revision ID: 0003_quiz_integrity
Revises: 0002_study_session_timer
Create Date: 2026-10-15

- Attempt number is unique per (student, quiz).
- One answer per question per attempt.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0003_quiz_integrity"
down_revision: Union[str, None] = "0002_study_session_timer"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "uq_attempt_number",
        "quiz_attempts",
        ["student_id", "quiz_id", "attempt_number"],
        unique=True,
    )
    op.create_index(
        "uq_attempt_answer",
        "attempt_answers",
        ["attempt_id", "question_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_attempt_answer", table_name="attempt_answers")
    op.drop_index("uq_attempt_number", table_name="quiz_attempts")
