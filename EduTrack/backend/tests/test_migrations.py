"""Verify Alembic migrations apply cleanly and produce the full schema."""
import os
import sys
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

BACKEND_DIR = Path(__file__).resolve().parents[1]

EXPECTED_TABLES = {
    "users", "teachers", "students", "subjects", "teacher_subjects",
    "classes", "class_members", "class_subjects",
    "study_sessions", "study_session_events", "learning_events",
    "quizzes", "quiz_questions", "quiz_attempts", "attempt_answers",
    "lectures", "transcripts", "transcript_segments",
    "audit_logs", "app_settings", "alembic_version",
}


def test_migrations_apply_cleanly():
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    tmpdir = tempfile.mkdtemp()
    db_path = os.path.join(tmpdir, "edutrack_test.db")

    cfg = Config()
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")

    command.upgrade(cfg, "head")

    engine = create_engine(f"sqlite:///{db_path}")
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    missing = EXPECTED_TABLES - tables
    assert not missing, f"Missing tables after migration: {missing}"

    # Verify the new unique indexes from migrations 0002/0003.
    ss_indexes = {i["name"] for i in inspector.get_indexes("study_sessions")}
    assert "uq_active_session_per_student_subject" in ss_indexes

    qa_indexes = {i["name"] for i in inspector.get_indexes("quiz_attempts")}
    assert "uq_attempt_number" in qa_indexes

    aa_indexes = {i["name"] for i in inspector.get_indexes("attempt_answers")}
    assert "uq_attempt_answer" in aa_indexes
    engine.dispose()

