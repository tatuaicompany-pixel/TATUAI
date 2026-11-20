"""Attempt submission endpoint."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import AttemptAnswer, QuizAttempt, User
from app.schemas.attempt import AttemptAnswerOut, AttemptOut, AttemptSubmit
from app.services import quizzes as quiz_svc

router = APIRouter()


def _attempt_out(attempt: QuizAttempt, answers) -> AttemptOut:
    return AttemptOut(
        id=attempt.id,
        quiz_id=attempt.quiz_id,
        attempt_number=attempt.attempt_number,
        status=attempt.status,
        score=attempt.score,
        correct_count=attempt.correct_count or 0,
        incorrect_count=attempt.incorrect_count or 0,
        unanswered_count=attempt.unanswered_count or 0,
        questions_answered=attempt.questions_answered or 0,
        started_at=attempt.started_at,
        submitted_at=attempt.submitted_at,
        answers=answers,
    )


@router.post("/{attempt_id}/submit", response_model=AttemptOut)
def submit_attempt(
    attempt_id: int,
    payload: AttemptSubmit,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("student")),
):
    attempt = db.get(QuizAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    if attempt.student_id != user.id:
        raise HTTPException(status_code=403, detail="Attempt does not belong to this user")

    try:
        attempt = quiz_svc.submit_attempt(db, attempt, payload.answers, payload.response_time_seconds)
    except quiz_svc.QuizAccessError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    answer_rows = db.execute(
        select(AttemptAnswer).where(AttemptAnswer.attempt_id == attempt.id)
    ).scalars().all()
    answers = [
        AttemptAnswerOut(question_id=a.question_id, is_correct=a.is_correct, score=a.score)
        for a in answer_rows
    ]
    return _attempt_out(attempt, answers)
