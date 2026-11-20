"""Quiz attempt schemas."""
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel


class AnswerIn(BaseModel):
    question_id: int
    answer: Optional[Any] = None


class AttemptSubmit(BaseModel):
    answers: list[AnswerIn]
    response_time_seconds: Optional[int] = None


class AttemptAnswerOut(BaseModel):
    question_id: int
    is_correct: Optional[bool]
    score: Optional[float]


class AttemptOut(BaseModel):
    id: int
    quiz_id: int
    attempt_number: int
    status: str
    score: Optional[float]
    correct_count: int
    incorrect_count: int
    unanswered_count: int
    questions_answered: int
    started_at: datetime
    submitted_at: Optional[datetime]
    answers: list[AttemptAnswerOut] = []
