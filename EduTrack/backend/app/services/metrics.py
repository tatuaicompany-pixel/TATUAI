"""Backend authority for learning-analytics aggregation.

Every metric is computed here from server-side records; the frontend only
renders the result. Period, subject and demo filters are applied consistently
across all indicators, and data isolation (student/teacher/admin) is enforced
by the API layer.
"""
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Quiz, QuizAttempt, StudySession, Subject
from app.models.base import as_utc_naive

# Only terminal sessions with effective, server-accrued time are counted.
# Active/paused sessions are in-flight; cancelled sessions have no study time.
COUNTABLE_STATUSES = ("completed", "abandoned")
# 'graded' and 'submitted' both carry objective scoring (discursive questions
# are excluded from these counts because they remain is_correct=None).
GRADED_STATUSES = ("graded", "submitted")

TREND_MIN_ATTEMPTS = 4
IMPROVEMENT_THRESHOLD = 0.02
DECLINE_THRESHOLD = -0.02


def _tz() -> ZoneInfo:
    return ZoneInfo(settings.app_timezone)


def _day_bucket(dt) -> Optional[str]:
    """Return 'YYYY-MM-DD' in the configured timezone from a naive-UTC datetime."""
    dt = as_utc_naive(dt)
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone(_tz()).date().isoformat()


def _utc_to_local_date(dt):
    dt = as_utc_naive(dt)
    return dt.replace(tzinfo=timezone.utc).astimezone(_tz()).date()


def _local_dates_to_utc_bounds(start_date, end_date):
    """Convert local (app timezone) dates to inclusive naive-UTC bounds."""
    tz = _tz()
    start_local = datetime.combine(start_date, time.min, tzinfo=tz)
    end_local = datetime.combine(end_date, time.max, tzinfo=tz)
    return (
        start_local.astimezone(timezone.utc).replace(tzinfo=None),
        end_local.astimezone(timezone.utc).replace(tzinfo=None),
    )


def _sessions(db: Session, student_ids, start, end, subject_ids, demo):
    q = select(StudySession).where(
        StudySession.student_id.in_(student_ids),
        StudySession.status.in_(COUNTABLE_STATUSES),
    )
    if start is not None:
        q = q.where(StudySession.started_at >= start)
    if end is not None:
        q = q.where(StudySession.started_at <= end)
    if subject_ids:
        q = q.where(StudySession.subject_id.in_(subject_ids))
    if demo is not None:
        q = q.where(StudySession.is_demo.is_(demo))
    return db.execute(q).scalars().all()


def _attempts(db: Session, student_ids, start, end, subject_ids, demo):
    q = (
        select(QuizAttempt, Quiz.subject_id)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .where(
            QuizAttempt.student_id.in_(student_ids),
            QuizAttempt.status.in_(GRADED_STATUSES),
        )
    )
    if start is not None:
        q = q.where(QuizAttempt.submitted_at >= start)
    if end is not None:
        q = q.where(QuizAttempt.submitted_at <= end)
    if subject_ids:
        q = q.where(Quiz.subject_id.in_(subject_ids))
    if demo is not None:
        q = q.where(QuizAttempt.is_demo.is_(demo))
    return db.execute(q).all()


def _objective_total(attempt) -> int:
    return (attempt.correct_count or 0) + (attempt.incorrect_count or 0) + (attempt.unanswered_count or 0)


def _accuracy(attempt):
    total = _objective_total(attempt)
    if total <= 0:
        return None
    return (attempt.correct_count or 0) / total


def _subject_names(db: Session, subject_ids) -> dict[int, str]:
    q = select(Subject.id, Subject.name)
    if subject_ids:
        q = q.where(Subject.id.in_(subject_ids))
    return {sid: name for sid, name in db.execute(q).all()}


def study_per_day(db: Session, student_ids, start, end, subject_ids, demo) -> list[dict]:
    """Chart 1 — effective study seconds per day (pauses/abandonment already excluded)."""
    per_day = defaultdict(int)
    for s in _sessions(db, student_ids, start, end, subject_ids, demo):
        bucket = _day_bucket(s.started_at)
        if bucket is not None:
            per_day[bucket] += s.effective_duration_seconds or 0

    if start is not None and end is not None:
        filled = defaultdict(int, per_day)
        start_local = _utc_to_local_date(start)
        end_local = _utc_to_local_date(end)
        day = start_local
        while day <= end_local:
            filled.setdefault(day.isoformat(), 0)
            day += timedelta(days=1)
        per_day = filled

    return [
        {"date": d, "seconds": v, "hours": round(v / 3600, 2)}
        for d, v in sorted(per_day.items())
    ]


def by_subject(db: Session, student_ids, start, end, subject_ids, demo) -> list[dict]:
    """Charts 2 & 4 — study hours/sessions and quiz results per subject."""
    names = _subject_names(db, subject_ids)
    agg = defaultdict(lambda: {
        "study_seconds": 0, "sessions": 0,
        "correct": 0, "incorrect": 0, "unanswered": 0, "attempts": 0,
    })

    for s in _sessions(db, student_ids, start, end, subject_ids, demo):
        a = agg[s.subject_id]
        a["study_seconds"] += s.effective_duration_seconds or 0
        a["sessions"] += 1

    for attempt, subject_id in _attempts(db, student_ids, start, end, subject_ids, demo):
        a = agg[subject_id]
        a["correct"] += attempt.correct_count or 0
        a["incorrect"] += attempt.incorrect_count or 0
        a["unanswered"] += attempt.unanswered_count or 0
        a["attempts"] += 1

    result = []
    for subject_id, a in agg.items():
        denominator = a["correct"] + a["incorrect"] + a["unanswered"]
        result.append({
            "subject_id": subject_id,
            "name": names.get(subject_id, f"#{subject_id}"),
            "study_seconds": a["study_seconds"],
            "study_hours": round(a["study_seconds"] / 3600, 2),
            "sessions": a["sessions"],
            "correct": a["correct"],
            "incorrect": a["incorrect"],
            "unanswered": a["unanswered"],
            "attempts": a["attempts"],
            "accuracy_rate": round(a["correct"] / denominator, 4) if denominator else None,
        })
    result.sort(key=lambda x: x["name"])
    return result


def accuracy_over_time(db: Session, student_ids, start, end, subject_ids, demo) -> list[dict]:
    """Chart 3 — accuracy rate per day, computed only from effectively graded questions."""
    per_day = defaultdict(lambda: {"correct": 0, "total": 0, "attempts": 0})
    for attempt, _subject_id in _attempts(db, student_ids, start, end, subject_ids, demo):
        bucket = _day_bucket(attempt.submitted_at)
        if bucket is None:
            continue
        per_day[bucket]["correct"] += attempt.correct_count or 0
        per_day[bucket]["total"] += _objective_total(attempt)
        per_day[bucket]["attempts"] += 1

    result = []
    for day, v in sorted(per_day.items()):
        result.append({
            "date": day,
            "accuracy": round(v["correct"] / v["total"], 4) if v["total"] else None,
            "correct": v["correct"],
            "total": v["total"],
            "attempts": v["attempts"],
        })
    return result


def _linear_slope(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mean_x = sum(xs) / n
    mean_y = sum(values) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, values))
    den = sum((x - mean_x) ** 2 for x in xs)
    return num / den if den else 0.0


def _classify_trend(scores: list[float]) -> dict:
    """Explicit, transparent rule for longitudinal classification."""
    if len(scores) < TREND_MIN_ATTEMPTS:
        return {"trend": "insufficient_data", "slope": None, "attempts": len(scores)}
    slope = _linear_slope(scores)
    if slope >= IMPROVEMENT_THRESHOLD:
        trend = "improvement"
    elif slope <= DECLINE_THRESHOLD:
        trend = "decline"
    else:
        trend = "stable"
    return {"trend": trend, "slope": round(slope, 4), "attempts": len(scores)}


def trends(db: Session, student_ids, subject_ids, demo) -> list[dict]:
    """Chart 5 — longitudinal classification (improvement/stable/decline/insufficient)."""
    names = _subject_names(db, subject_ids)
    by_subject_scores = defaultdict(list)
    for attempt, subject_id in _attempts(db, student_ids, None, None, subject_ids, demo):
        acc = _accuracy(attempt)
        if acc is not None:
            by_subject_scores[subject_id].append((attempt.submitted_at, acc))

    result = []
    for subject_id, items in by_subject_scores.items():
        items.sort(key=lambda x: x[0])
        scores = [acc for _, acc in items]
        classification = _classify_trend(scores)
        result.append({
            "subject_id": subject_id,
            "name": names.get(subject_id, f"#{subject_id}"),
            "attempts": classification["attempts"],
            "trend": classification["trend"],
            "slope": classification["slope"],
            "scores": [round(s, 4) for s in scores],
        })
    result.sort(key=lambda x: x["name"])
    return result


def summary(db: Session, student_ids, start, end, subject_ids, demo) -> dict:
    sessions = _sessions(db, student_ids, start, end, subject_ids, demo)
    total_seconds = sum(s.effective_duration_seconds or 0 for s in sessions)
    days = {_day_bucket(s.started_at) for s in sessions}
    days.discard(None)

    correct = incorrect = unanswered = 0
    attempts_count = 0
    for attempt, _subject_id in _attempts(db, student_ids, start, end, subject_ids, demo):
        attempts_count += 1
        correct += attempt.correct_count or 0
        incorrect += attempt.incorrect_count or 0
        unanswered += attempt.unanswered_count or 0

    denominator = correct + incorrect + unanswered
    sessions_count = len(sessions)
    return {
        "total_study_seconds": total_seconds,
        "total_study_hours": round(total_seconds / 3600, 2),
        "days_studied": len(days),
        "sessions": sessions_count,
        "avg_session_seconds": round(total_seconds / sessions_count, 1) if sessions_count else 0,
        "quizzes_completed": attempts_count,
        "correct": correct,
        "incorrect": incorrect,
        "unanswered": unanswered,
        "accuracy_rate": round(correct / denominator, 4) if denominator else None,
    }


def data_source(db: Session, student_ids, start, end, subject_ids) -> dict:
    has_demo = bool(_sessions(db, student_ids, start, end, subject_ids, demo=True)
                    or _attempts(db, student_ids, start, end, subject_ids, demo=True))
    has_real = bool(_sessions(db, student_ids, start, end, subject_ids, demo=False)
                    or _attempts(db, student_ids, start, end, subject_ids, demo=False))
    if has_demo and has_real:
        source = "mixed"
    elif has_demo:
        source = "demo"
    elif has_real:
        source = "real"
    else:
        source = "empty"
    return {"has_demo": has_demo, "has_real": has_real, "source": source}


def dashboard(db: Session, student_ids, start, end, subject_ids, demo) -> dict:
    return {
        "summary": summary(db, student_ids, start, end, subject_ids, demo),
        "study_per_day": study_per_day(db, student_ids, start, end, subject_ids, demo),
        "by_subject": by_subject(db, student_ids, start, end, subject_ids, demo),
        "accuracy_over_time": accuracy_over_time(db, student_ids, start, end, subject_ids, demo),
        "trends": trends(db, student_ids, subject_ids, demo),
        "data_source": data_source(db, student_ids, start, end, subject_ids),
    }


def previous_period(start_date, end_date):
    """Return the immediately preceding period of equal duration."""
    length = (end_date - start_date).days + 1
    return start_date - timedelta(days=length), start_date - timedelta(days=1)


def compare_periods(db: Session, student_ids, current, previous, subject_ids, demo) -> dict:
    """Compare two equal-duration periods. Deltas are current - previous."""
    curr = summary(db, student_ids, current[0], current[1], subject_ids, demo)
    prev = summary(db, student_ids, previous[0], previous[1], subject_ids, demo)

    def _delta(key):
        if curr[key] is None or prev[key] is None:
            return None
        return round(curr[key] - prev[key], 4)

    return {
        "current": curr,
        "previous": prev,
        "delta": {
            "total_study_seconds": _delta("total_study_seconds"),
            "days_studied": _delta("days_studied"),
            "sessions": _delta("sessions"),
            "quizzes_completed": _delta("quizzes_completed"),
            "accuracy_rate": _delta("accuracy_rate"),
        },
    }

