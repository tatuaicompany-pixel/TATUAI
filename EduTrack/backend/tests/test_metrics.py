"""Tests for the metrics aggregation service and endpoints."""
from datetime import date, datetime, timedelta

from conftest import auth_headers, create_subject, create_user

from app.models import ClassMember, Quiz, QuizAttempt, SchoolClass, StudySession
from app.services import metrics


def _add_session(db, student, subject, seconds, started_at, status="completed", is_demo=False):
    db.add(
        StudySession(
            student_id=student.id, subject_id=subject.id,
            effective_duration_seconds=seconds, status=status,
            started_at=started_at, ended_at=started_at + timedelta(seconds=seconds),
            is_demo=is_demo,
        )
    )


def _add_attempt(db, student, subject, correct, incorrect, unanswered, submitted_at, status="graded", is_demo=False, number=1):
    quiz = Quiz(
        subject_id=subject.id, author_id=None,
        title=f"quiz-{subject.id}-{number}-{submitted_at.isoformat()}",
        status="published", is_demo=is_demo,
    )
    db.add(quiz)
    db.flush()
    attempt = QuizAttempt(
        student_id=student.id, quiz_id=quiz.id, attempt_number=number, status=status,
        correct_count=correct, incorrect_count=incorrect, unanswered_count=unanswered,
        submitted_at=submitted_at, is_demo=is_demo,
    )
    db.add(attempt)
    db.flush()
    return attempt


def _link_teacher_student(db, teacher_id, student_id):
    klass = SchoolClass(name=f"T-{teacher_id}-{student_id}", description="")
    db.add(klass)
    db.flush()
    db.add(ClassMember(class_id=klass.id, user_id=teacher_id, role="teacher", status="active"))
    db.add(ClassMember(class_id=klass.id, user_id=student_id, role="student", status="active"))
    db.commit()
    return klass


# --- timezone-aware day bucketing ---

def test_day_bucket_uses_app_timezone():
    # 02:00 UTC == 23:00 (previous day) in America/Sao_Paulo (UTC-3).
    assert metrics._day_bucket(datetime(2026, 1, 2, 2, 0, 0)) == "2026-01-01"
    # 23:00 UTC == 20:00 same day in Sao Paulo.
    assert metrics._day_bucket(datetime(2026, 1, 2, 23, 0, 0)) == "2026-01-02"


def test_classify_trend_thresholds():
    assert metrics._classify_trend([0.4, 0.5, 0.6, 0.7])["trend"] == "improvement"
    assert metrics._classify_trend([0.7, 0.6, 0.5, 0.4])["trend"] == "decline"
    assert metrics._classify_trend([0.5, 0.5, 0.5, 0.5])["trend"] == "stable"
    assert metrics._classify_trend([0.5, 0.6])["trend"] == "insufficient_data"
    assert metrics._classify_trend([])["trend"] == "insufficient_data"


# --- session time accounting in metrics ---

def test_summary_counts_only_countable_sessions(db):
    student = create_user(db, email="m@escola.com", role="student")
    mat = create_subject(db, name="Matemática")
    fis = create_subject(db, name="Física")
    qui = create_subject(db, name="Química")
    bio = create_subject(db, name="Biologia")
    base = datetime(2026, 1, 5, 12, 0, 0)

    _add_session(db, student, mat, 3600, base, status="completed")
    _add_session(db, student, mat, 1800, base + timedelta(days=1), status="abandoned")
    # Not countable (distinct subjects to respect the single-session index):
    _add_session(db, student, fis, 9000, base + timedelta(days=2), status="active")
    _add_session(db, student, qui, 9000, base + timedelta(days=2), status="paused")
    _add_session(db, student, bio, 9000, base + timedelta(days=2), status="cancelled")
    db.commit()

    s = metrics.summary(db, [student.id], None, None, None, None)
    assert s["total_study_seconds"] == 5400  # 3600 + 1800
    assert s["sessions"] == 2
    assert s["days_studied"] == 2


def test_study_per_day_fills_gaps(db):
    student = create_user(db, email="m@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    _add_session(db, student, subject, 3600, datetime(2026, 1, 5, 15, 0, 0))
    _add_session(db, student, subject, 1800, datetime(2026, 1, 7, 15, 0, 0))
    db.commit()

    start, end = metrics._local_dates_to_utc_bounds(date(2026, 1, 5), date(2026, 1, 7))
    points = metrics.study_per_day(db, [student.id], start, end, None, None)
    by_date = {p["date"]: p["seconds"] for p in points}
    assert by_date["2026-01-05"] == 3600
    assert by_date["2026-01-06"] == 0  # gap filled with zero
    assert by_date["2026-01-07"] == 1800


def test_period_filter_is_applied(db):
    student = create_user(db, email="m@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    _add_session(db, student, subject, 3600, datetime(2026, 1, 5, 15, 0, 0))
    _add_session(db, student, subject, 1800, datetime(2026, 3, 5, 15, 0, 0))
    db.commit()

    start, end = metrics._local_dates_to_utc_bounds(date(2026, 2, 1), date(2026, 2, 28))
    s = metrics.summary(db, [student.id], start, end, None, None)
    assert s["total_study_seconds"] == 0  # neither session is in February


def test_empty_state(db):
    student = create_user(db, email="m@escola.com", role="student")
    result = metrics.dashboard(db, [student.id], None, None, None, None)
    assert result["summary"]["total_study_seconds"] == 0
    assert result["summary"]["accuracy_rate"] is None
    assert result["data_source"]["source"] == "empty"
    assert result["study_per_day"] == []
    assert result["by_subject"] == []
    assert result["trends"] == []


# --- quiz accuracy ---

def test_accuracy_uses_only_objective_questions(db):
    student = create_user(db, email="m@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    base = datetime(2026, 1, 10, 12, 0, 0)
    # 2 correct, 1 incorrect, 1 unanswered => accuracy 2/4.
    _add_attempt(db, student, subject, correct=2, incorrect=1, unanswered=1, submitted_at=base)
    # Discursive-only attempt (objective total 0) must not affect accuracy.
    _add_attempt(db, student, subject, correct=0, incorrect=0, unanswered=0, submitted_at=base + timedelta(days=1))
    db.commit()

    s = metrics.summary(db, [student.id], None, None, None, None)
    assert s["correct"] == 2
    assert s["incorrect"] == 1
    assert s["unanswered"] == 1
    assert s["quizzes_completed"] == 2
    assert abs(s["accuracy_rate"] - 0.5) < 1e-6


def test_subject_filter_applied(db):
    student = create_user(db, email="m@escola.com", role="student")
    mat = create_subject(db, name="Matemática")
    hist = create_subject(db, name="História")
    _add_session(db, student, mat, 3600, datetime(2026, 1, 5, 12, 0, 0))
    _add_session(db, student, hist, 7200, datetime(2026, 1, 5, 13, 0, 0))
    db.commit()

    s = metrics.summary(db, [student.id], None, None, [mat.id], None)
    assert s["total_study_seconds"] == 3600

    by_subject = metrics.by_subject(db, [student.id], None, None, [mat.id], None)
    assert [x["subject_id"] for x in by_subject] == [mat.id]


def test_demo_isolation_does_not_contaminate_real_metrics(db):
    student = create_user(db, email="m@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    _add_session(db, student, subject, 1000, datetime(2026, 1, 5, 12, 0, 0), is_demo=True)
    _add_session(db, student, subject, 500, datetime(2026, 1, 5, 13, 0, 0), is_demo=False)
    db.commit()

    real = metrics.summary(db, [student.id], None, None, None, demo=False)
    demo = metrics.summary(db, [student.id], None, None, None, demo=True)
    assert real["total_study_seconds"] == 500
    assert demo["total_study_seconds"] == 1000

    src = metrics.data_source(db, [student.id], None, None, None)
    assert src["has_demo"] is True
    assert src["has_real"] is True
    assert src["source"] == "mixed"


def test_compare_equal_duration_periods(db):
    student = create_user(db, email="m@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    _add_session(db, student, subject, 3600, datetime(2026, 2, 10, 12, 0, 0))  # previous period
    _add_session(db, student, subject, 7200, datetime(2026, 3, 10, 12, 0, 0))  # current period
    db.commit()

    curr_start, curr_end = metrics._local_dates_to_utc_bounds(date(2026, 3, 1), date(2026, 3, 31))
    prev_start, prev_end = metrics._local_dates_to_utc_bounds(date(2026, 2, 1), date(2026, 2, 28))
    cmp = metrics.compare_periods(db, [student.id], (curr_start, curr_end), (prev_start, prev_end), None, None)
    assert cmp["current"]["total_study_seconds"] == 7200
    assert cmp["previous"]["total_study_seconds"] == 3600
    assert cmp["delta"]["total_study_seconds"] == 3600


# --- permission isolation (HTTP) ---

def test_student_cannot_view_other_student(client, db):
    create_user(db, email="a@escola.com", role="student")
    b = create_user(db, email="b@escola.com", role="student")
    headers_a = auth_headers(client, "a@escola.com")

    r = client.get(f"/api/v1/metrics/dashboard?student_id={b.id}", headers=headers_a)
    assert r.status_code == 403


def test_student_can_view_own_dashboard(client, db):
    create_user(db, email="a@escola.com", role="student")
    headers = auth_headers(client, "a@escola.com")
    r = client.get("/api/v1/metrics/dashboard", headers=headers)
    assert r.status_code == 200
    assert r.json()["summary"]["total_study_seconds"] == 0


def test_teacher_can_only_view_their_students(client, db):
    teacher = create_user(db, email="prof@escola.com", role="teacher")
    own_student = create_user(db, email="s1@escola.com", role="student")
    other_student = create_user(db, email="s2@escola.com", role="student")
    _link_teacher_student(db, teacher.id, own_student.id)
    headers = auth_headers(client, "prof@escola.com")

    ok = client.get(f"/api/v1/metrics/dashboard?student_id={own_student.id}", headers=headers)
    assert ok.status_code == 200

    denied = client.get(f"/api/v1/metrics/dashboard?student_id={other_student.id}", headers=headers)
    assert denied.status_code == 403


def test_student_cannot_access_class_overview(client, db):
    create_user(db, email="a@escola.com", role="student")
    headers = auth_headers(client, "a@escola.com")
    assert client.get("/api/v1/metrics/class-overview", headers=headers).status_code == 403


def test_teacher_class_overview(client, db):
    teacher = create_user(db, email="prof@escola.com", role="teacher")
    student = create_user(db, email="s1@escola.com", role="student")
    _link_teacher_student(db, teacher.id, student.id)
    headers = auth_headers(client, "prof@escola.com")

    r = client.get("/api/v1/metrics/class-overview", headers=headers)
    assert r.status_code == 200
    assert r.json()["student_count"] == 1

