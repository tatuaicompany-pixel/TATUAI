"""Import all models so that Base.metadata is fully populated for migrations."""
from app.models.base import Base
from app.models.user import User, TeacherProfile, StudentProfile
from app.models.academic import Subject, TeacherSubject, SchoolClass, ClassMember, ClassSubject
from app.models.learning import StudySession, StudySessionEvent, LearningEvent
from app.models.assessment import Quiz, QuizQuestion, QuizAttempt, AttemptAnswer
from app.models.lecture import Lecture, Transcript, TranscriptSegment
from app.models.meta import AuditLog, AppSetting

__all__ = [
    "Base",
    "User",
    "TeacherProfile",
    "StudentProfile",
    "Subject",
    "TeacherSubject",
    "SchoolClass",
    "ClassMember",
    "ClassSubject",
    "StudySession",
    "StudySessionEvent",
    "LearningEvent",
    "Quiz",
    "QuizQuestion",
    "QuizAttempt",
    "AttemptAnswer",
    "Lecture",
    "Transcript",
    "TranscriptSegment",
    "AuditLog",
    "AppSetting",
]
