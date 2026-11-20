"""Quizzes, questions, attempts and answers."""
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)

from app.models.base import Base, utcnow


class Quiz(Base):
    __tablename__ = "quizzes"

    id = Column(Integer, primary_key=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    difficulty = Column(String(32), nullable=False, default="medium")  # easy|medium|hard
    status = Column(String(32), nullable=False, default="draft")  # draft|review|published|archived
    version = Column(Integer, nullable=False, default=1)
    source = Column(String(32), nullable=False, default="manual")  # manual|ai
    generation_model = Column(String(255), nullable=True)  # model id used for AI generation
    generation_prompt_version = Column(String(64), nullable=True)
    references = Column(JSON, nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    is_demo = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class QuizQuestion(Base):
    __tablename__ = "quiz_questions"

    id = Column(Integer, primary_key=True)
    quiz_id = Column(Integer, ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False, index=True)
    position = Column(Integer, nullable=False, default=0)
    prompt = Column(Text, nullable=False)  # enunciado
    question_type = Column(String(32), nullable=False)  # see QuestionType
    options = Column(JSON, nullable=True)  # list of {"key": "A", "text": "..."}
    correct_answer = Column(JSON, nullable=True)  # deterministic gabarito for objective questions
    rubric = Column(Text, nullable=True)  # explicit criteria for essay/short answer
    explanation = Column(Text, nullable=True)  # justificativa
    difficulty = Column(String(32), nullable=False, default="medium")
    version = Column(Integer, nullable=False, default=1)
    is_demo = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    # Attempt number is unique per student+quiz (prevents duplicate numbering).
    # Modeled as a unique index (portable across SQLite and PostgreSQL).
    __table_args__ = (
        Index("uq_attempt_number", "student_id", "quiz_id", "attempt_number", unique=True),
    )

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    quiz_id = Column(Integer, ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False, index=True)
    attempt_number = Column(Integer, nullable=False, default=1)
    status = Column(String(32), nullable=False, default="in_progress")  # in_progress|submitted|graded
    started_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    score = Column(Float, nullable=True)  # normalized 0..1
    questions_answered = Column(Integer, nullable=False, default=0)
    correct_count = Column(Integer, nullable=False, default=0)
    incorrect_count = Column(Integer, nullable=False, default=0)
    unanswered_count = Column(Integer, nullable=False, default=0)
    response_time_seconds = Column(Integer, nullable=True)
    is_demo = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class AttemptAnswer(Base):
    __tablename__ = "attempt_answers"
    # One answer per question per attempt (prevents duplicate submissions).
    __table_args__ = (
        Index("uq_attempt_answer", "attempt_id", "question_id", unique=True),
    )

    id = Column(Integer, primary_key=True)
    attempt_id = Column(Integer, ForeignKey("quiz_attempts.id", ondelete="CASCADE"), nullable=False, index=True)
    question_id = Column(Integer, ForeignKey("quiz_questions.id", ondelete="CASCADE"), nullable=False)
    answer = Column(JSON, nullable=True)  # resposta fornecida
    is_correct = Column(Boolean, nullable=True)  # null for manual grading
    score = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
