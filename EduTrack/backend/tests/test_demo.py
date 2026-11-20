"""Tests for the synthetic demo-data seeder."""
from sqlalchemy import func, select

from app.models import Quiz, QuizAttempt, StudySession, User
from app.seed import demo
from app.seed.subjects import seed_subjects
from conftest import create_user


def test_demo_data_flagged_reproducible_and_reversible(db):
    seed_subjects(db)

    result = demo.seed_demo_data(db, weeks=8, seed=42)
    assert result["skipped"] is False
    assert result["students"] == 8
    assert result["study_sessions"] > 0
    assert result["quiz_attempts"] > 0

    # Every generated record is flagged is_demo=True.
    assert db.scalar(select(func.count()).select_from(StudySession).where(StudySession.is_demo.is_(True))) == result["study_sessions"]
    assert db.scalar(select(func.count()).select_from(Quiz).where(Quiz.is_demo.is_(True))) == 4
    assert db.scalar(select(func.count()).select_from(User).where(User.is_demo.is_(True))) == 9

    # No degenerate attempts: every attempt has at least one objective question.
    zero_total = db.scalar(
        select(func.count()).select_from(QuizAttempt).where(
            QuizAttempt.is_demo.is_(True),
            (QuizAttempt.correct_count + QuizAttempt.incorrect_count + QuizAttempt.unanswered_count) == 0,
        )
    )
    assert zero_total == 0

    # Idempotent: seeding again is a no-op.
    assert demo.seed_demo_data(db, weeks=8, seed=42)["skipped"] is True

    # Reversible + reproducible: remove, reseed, same counts.
    demo.remove_demo_data(db)
    assert db.scalar(select(func.count()).select_from(User).where(User.is_demo.is_(True))) == 0

    reseeded = demo.seed_demo_data(db, weeks=8, seed=42)
    assert reseeded["study_sessions"] == result["study_sessions"]
    assert reseeded["quiz_attempts"] == result["quiz_attempts"]


def test_remove_demo_data_preserves_real_data(db):
    seed_subjects(db)
    real_user = create_user(db, email="real@escola.com", role="student")

    demo.seed_demo_data(db, weeks=2, seed=1)
    demo.remove_demo_data(db)

    # Real data untouched.
    assert db.get(User, real_user.id) is not None
    # All demo data removed.
    assert db.scalar(select(func.count()).select_from(User).where(User.is_demo.is_(True))) == 0
    assert db.scalar(select(func.count()).select_from(StudySession).where(StudySession.is_demo.is_(True))) == 0
    assert db.scalar(select(func.count()).select_from(Quiz).where(Quiz.is_demo.is_(True))) == 0
