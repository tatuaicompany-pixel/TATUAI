"""Centralized string enums used across models and schemas.

Values are stored as plain VARCHAR columns for portability between
SQLite and PostgreSQL. Enum `.value` equals `.name` for all members.
"""
import enum


class UserRole(str, enum.Enum):
    student = "student"
    teacher = "teacher"
    admin = "admin"


class AccountStatus(str, enum.Enum):
    active = "active"
    inactive = "inactive"
    suspended = "suspended"
    pending = "pending"


class EnrollmentStatus(str, enum.Enum):
    active = "active"
    inactive = "inactive"
    pending = "pending"


class ClassMemberRole(str, enum.Enum):
    teacher = "teacher"
    student = "student"


class SessionStatus(str, enum.Enum):
    active = "active"
    paused = "paused"
    completed = "completed"
    abandoned = "abandoned"
    cancelled = "cancelled"


class SessionEventType(str, enum.Enum):
    start = "start"
    pause = "pause"
    resume = "resume"
    end = "end"
    heartbeat = "heartbeat"
    reconcile = "reconcile"


class SessionEndReason(str, enum.Enum):
    user_ended = "user_ended"
    timeout = "timeout"
    disconnect = "disconnect"
    duplicate_reconciled = "duplicate_reconciled"
    admin_ended = "admin_ended"


class QuizStatus(str, enum.Enum):
    draft = "draft"
    review = "review"
    published = "published"
    archived = "archived"


class QuizSource(str, enum.Enum):
    manual = "manual"
    ai = "ai"


class QuestionType(str, enum.Enum):
    multiple_choice = "multiple_choice"
    true_false = "true_false"
    short_answer = "short_answer"
    essay = "essay"
    calculation = "calculation"
    text_interpretation = "text_interpretation"
    problem_solving = "problem_solving"
    contextualized = "contextualized"


class Difficulty(str, enum.Enum):
    easy = "easy"
    medium = "medium"
    hard = "hard"


class AttemptStatus(str, enum.Enum):
    in_progress = "in_progress"
    submitted = "submitted"
    graded = "graded"


class LearningEventType(str, enum.Enum):
    subject_entered = "subject_entered"
    session_start = "session_start"
    session_pause = "session_pause"
    session_resume = "session_resume"
    subject_exited = "subject_exited"
    quiz_start = "quiz_start"
    quiz_complete = "quiz_complete"
    exercise_submitted = "exercise_submitted"
    content_viewed = "content_viewed"


class TranscriptionStatus(str, enum.Enum):
    not_started = "not_started"
    in_progress = "in_progress"
    completed = "completed"
    failed = "failed"


class TranscriptKind(str, enum.Enum):
    raw = "raw"
    corrected = "corrected"
