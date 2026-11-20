"""Quiz schemas."""
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field

QUESTION_TYPES = (
    "multiple_choice",
    "true_false",
    "short_answer",
    "essay",
    "calculation",
    "text_interpretation",
    "problem_solving",
    "contextualized",
)


class QuestionIn(BaseModel):
    prompt: str
    question_type: str = Field(pattern="^(" + "|".join(QUESTION_TYPES) + ")$")
    options: Optional[list[dict]] = None
    correct_answer: Optional[Any] = None
    rubric: Optional[str] = None
    explanation: Optional[str] = None
    difficulty: str = "medium"


class QuizCreate(BaseModel):
    subject_id: int
    title: str = Field(min_length=2, max_length=255)
    description: Optional[str] = None
    difficulty: str = "medium"
    questions: list[QuestionIn] = Field(min_length=1)


class QuestionOut(BaseModel):
    id: int
    position: int
    prompt: str
    question_type: str
    options: Optional[list[dict]]
    correct_answer: Optional[Any]
    rubric: Optional[str]
    explanation: Optional[str]
    difficulty: str


class StudentQuestionOut(BaseModel):
    """Question without the answer key (never exposed to students)."""
    id: int
    position: int
    prompt: str
    question_type: str
    options: Optional[list[dict]]
    difficulty: str


class QuizOut(BaseModel):
    id: int
    subject_id: int
    author_id: Optional[int]
    title: str
    description: Optional[str]
    difficulty: str
    status: str
    version: int
    source: str
    is_demo: bool
    published_at: Optional[datetime]
    created_at: datetime
    questions: list[QuestionOut]


class StudentQuizOut(BaseModel):
    id: int
    subject_id: int
    title: str
    description: Optional[str]
    difficulty: str
    status: str
    questions: list[StudentQuestionOut]
