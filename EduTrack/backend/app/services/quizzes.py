"""Quiz attempt lifecycle and server-side scoring."""
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AttemptAnswer, Quiz, QuizAttempt, QuizQuestion
from app.models.base import utcnow

OBJECTIVE_TYPES = {"multiple_choice", "true_false", "short_answer", "calculation"}
REVIEW_TYPES = {"essay", "text_interpretation", "problem_solving", "contextualized"}


class QuizAccessError(Exception):
    pass


def is_objective(question_type: str) -> bool:
    return question_type in OBJECTIVE_TYPES


def _normalize_text(value) -> str:
    return str(value).strip().lower()


def _compare(question: QuizQuestion, answer):
    """Deterministic comparison of a submitted answer against the answer key."""
    qtype = question.question_type
    correct = question.correct_answer
    if qtype == "multiple_choice":
        selected = answer.get("key") if isinstance(answer, dict) else answer
        keys = correct if isinstance(correct, list) else [correct]
        keys = [k.get("key") if isinstance(k, dict) else k for k in keys]
        return selected in keys
    if qtype == "true_false":
        return bool(answer) == bool(correct)
    if qtype == "short_answer":
        accepted = correct if isinstance(correct, list) else [correct]
        return _normalize_text(answer) in {_normalize_text(a) for a in accepted}
    if qtype == "calculation":
        try:
            return abs(float(answer) - float(correct)) < 1e-6
        except (TypeError, ValueError):
            return False
    return None  # manual review (rubric)


def start_attempt(db: Session, student_id: int, quiz_id: int) -> QuizAttempt:
    quiz = db.get(Quiz, quiz_id)
    if quiz is None or quiz.status != "published":
        raise QuizAccessError("Quiz is not available")

    for _ in range(3):
        max_number = db.scalar(
            select(func.max(QuizAttempt.attempt_number)).where(
                QuizAttempt.student_id == student_id,
                QuizAttempt.quiz_id == quiz_id,
            )
        ) or 0
        attempt = QuizAttempt(
            student_id=student_id,
            quiz_id=quiz_id,
            attempt_number=max_number + 1,
            status="in_progress",
            started_at=utcnow(),
        )
        db.add(attempt)
        try:
            db.commit()
            db.refresh(attempt)
            return attempt
        except IntegrityError:
            db.rollback()
    raise QuizAccessError("Could not create attempt (concurrent attempts)")


def submit_attempt(db: Session, attempt: QuizAttempt, answers, response_time_seconds=None) -> QuizAttempt:
    if attempt.status != "in_progress":
        raise QuizAccessError("Attempt has already been submitted")

    questions = db.execute(
        select(QuizQuestion).where(QuizQuestion.quiz_id == attempt.quiz_id).order_by(QuizQuestion.position)
    ).scalars().all()
    q_by_id = {q.id: q for q in questions}

    submitted: dict[int, object] = {}
    seen: set[int] = set()
    for a in answers:
        if a.question_id in seen:
            raise QuizAccessError("Duplicate answer for a question")
        seen.add(a.question_id)
        if a.question_id not in q_by_id:
            raise QuizAccessError("Answer references a question not in this quiz")
        submitted[a.question_id] = a.answer

    correct = incorrect = unanswered = answered = 0
    has_review = False

    for q in questions:
        if not is_objective(q.question_type):
            has_review = True
            db.add(
                AttemptAnswer(
                    attempt_id=attempt.id,
                    question_id=q.id,
                    answer=submitted.get(q.id),
                    is_correct=None,
                    score=None,
                )
            )
            continue
        if q.id in submitted:
            answered += 1
            ok = bool(_compare(q, submitted[q.id]))
            if ok:
                correct += 1
            else:
                incorrect += 1
            db.add(
                AttemptAnswer(
                    attempt_id=attempt.id,
                    question_id=q.id,
                    answer=submitted[q.id],
                    is_correct=ok,
                    score=1.0 if ok else 0.0,
                )
            )
        else:
            unanswered += 1

    total_objective = correct + incorrect + unanswered
    attempt.correct_count = correct
    attempt.incorrect_count = incorrect
    attempt.unanswered_count = unanswered
    attempt.questions_answered = answered
    attempt.score = (correct / total_objective) if total_objective > 0 else None
    attempt.status = "submitted" if has_review else "graded"
    attempt.submitted_at = utcnow()
    attempt.response_time_seconds = response_time_seconds
    db.commit()
    db.refresh(attempt)
    return attempt
