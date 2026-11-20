"""Reproducible synthetic demo data (clearly flagged with is_demo=True).

Creates fictitious teachers/students, a demo class, study sessions and quizzes
with varied, plausible trends over several weeks. Reversible via
``remove_demo_data``, which never touches real (non-demo) records.
"""
import random
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import (
    AttemptAnswer,
    ClassMember,
    ClassSubject,
    Quiz,
    QuizAttempt,
    QuizQuestion,
    SchoolClass,
    StudentProfile,
    StudySession,
    Subject,
    TeacherProfile,
    User,
)
from app.models.base import utcnow

DEMO_PASSWORD = "demo12345"
DEMO_EMAIL_DOMAIN = "demo.edutrack.com"
CORE_SUBJECTS = ["Matemática", "Português", "História", "Química", "Física", "Biologia"]


def _get_or_create_user(db: Session, display_name: str, email: str, role: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        return user
    user = User(
        display_name=display_name,
        email=email,
        password_hash=hash_password(DEMO_PASSWORD),
        role=role,
        account_status="active",
        is_demo=True,
    )
    db.add(user)
    db.flush()
    if role == "teacher":
        db.add(TeacherProfile(user_id=user.id, can_create_content=True, can_manage_content=True))
    else:
        db.add(StudentProfile(user_id=user.id, enrollment_status="active", learning_preferences={}))
    return user


def _get_or_create_class(db: Session, name: str) -> SchoolClass:
    klass = db.scalar(select(SchoolClass).where(SchoolClass.name == name))
    if klass is not None:
        return klass
    klass = SchoolClass(name=name, description="Turma de demonstração (dados simulados)", is_demo=True)
    db.add(klass)
    db.flush()
    return klass


def _add_member(db: Session, class_id: int, user_id: int, role: str) -> None:
    exists = db.scalar(
        select(ClassMember).where(ClassMember.class_id == class_id, ClassMember.user_id == user_id)
    )
    if exists is None:
        db.add(ClassMember(class_id=class_id, user_id=user_id, role=role, status="active", is_demo=True))


def _link_subject(db: Session, class_id: int, subject_id: int) -> None:
    exists = db.scalar(
        select(ClassSubject).where(ClassSubject.class_id == class_id, ClassSubject.subject_id == subject_id)
    )
    if exists is None:
        db.add(ClassSubject(class_id=class_id, subject_id=subject_id))


def _get_or_create_quiz(db: Session, subject_id: int, author_id: int, title: str, n: int = 5) -> Quiz:
    quiz = db.scalar(select(Quiz).where(Quiz.title == title, Quiz.is_demo.is_(True)))
    if quiz is not None:
        return quiz
    quiz = Quiz(
        subject_id=subject_id,
        author_id=author_id,
        title=title,
        description="Quiz de demonstração (dados simulados).",
        difficulty="medium",
        status="published",
        source="manual",
        is_demo=True,
        published_at=utcnow(),
    )
    db.add(quiz)
    db.flush()
    for i in range(n):
        db.add(
            QuizQuestion(
                quiz_id=quiz.id,
                position=i + 1,
                prompt=f"{title} — Questão {i + 1} (simulada)",
                question_type="multiple_choice",
                options=[
                    {"key": "A", "text": "Alternativa A"},
                    {"key": "B", "text": "Alternativa B"},
                    {"key": "C", "text": "Alternativa C"},
                    {"key": "D", "text": "Alternativa D"},
                ],
                correct_answer={"key": "A"},
                explanation="Justificativa simulada.",
                difficulty="medium",
                is_demo=True,
            )
        )
    # Flush so questions are visible to subsequent queries in the same session
    # (autoflush is disabled for explicit control over flush boundaries).
    db.flush()
    return quiz


def seed_demo_data(db: Session, weeks: int = 8, seed: int = 42) -> dict:
    if db.scalar(select(User.id).where(User.is_demo.is_(True))) is not None:
        return {"skipped": True, "message": "Demo data already present"}

    rng = random.Random(seed)
    teacher = _get_or_create_user(db, "Professor Demo", f"professor@{DEMO_EMAIL_DOMAIN}", "teacher")
    students = [
        _get_or_create_user(db, f"Aluno Demo {i}", f"aluno{i}@{DEMO_EMAIL_DOMAIN}", "student")
        for i in range(1, 9)
    ]

    klass = _get_or_create_class(db, "Turma Demo 1º Ano")
    _add_member(db, klass.id, teacher.id, "teacher")
    for s in students:
        _add_member(db, klass.id, s.id, "student")

    subjects = db.scalars(select(Subject).where(Subject.name.in_(CORE_SUBJECTS))).all()
    for subj in subjects:
        _link_subject(db, klass.id, subj.id)
    subjects_by_name = {s.name: s for s in subjects}

    session_count = _generate_sessions(db, students, list(subjects_by_name.values()), rng, weeks)
    attempt_count = _generate_attempts(db, students, subjects_by_name, teacher.id, rng, weeks)

    db.commit()
    return {
        "skipped": False,
        "students": len(students),
        "teacher": 1,
        "classes": 1,
        "study_sessions": session_count,
        "quiz_attempts": attempt_count,
    }


def _generate_sessions(db: Session, students, subjects, rng: random.Random, weeks: int) -> int:
    count = 0
    for student in students:
        trend = rng.choice(["improving", "stable", "declining"])
        for week in range(weeks):
            if trend == "improving":
                days = min(4, 1 + week // 2)
            elif trend == "declining":
                days = max(1, 4 - week // 2)
            else:
                days = rng.randint(1, 4)
            for _ in range(days):
                subject = rng.choice(subjects)
                duration = rng.randint(15 * 60, 75 * 60)  # seconds
                started = utcnow() - timedelta(weeks=weeks - week, days=rng.randint(0, 6), hours=rng.randint(0, 9))
                ended = started + timedelta(seconds=duration)
                db.add(
                    StudySession(
                        student_id=student.id,
                        subject_id=subject.id,
                        started_at=started,
                        ended_at=ended,
                        effective_duration_seconds=duration,
                        status="completed",
                        end_reason="user_ended",
                        source="seed",
                        is_demo=True,
                    )
                )
                count += 1
    return count


def _generate_attempts(db: Session, students, subjects_by_name, teacher_id: int, rng: random.Random, weeks: int) -> int:
    quizzes = []
    for name in ["Matemática", "Português", "História", "Química"]:
        subject = subjects_by_name.get(name)
        if subject is not None:
            quizzes.append(_get_or_create_quiz(db, subject.id, teacher_id, f"{name} — Quiz simulado"))

    count = 0
    for student in students:
        ability = rng.uniform(0.4, 0.6)
        trend = rng.choice([-0.04, 0.0, 0.0, 0.03, 0.05])
        attempt_number = 1
        for week in range(weeks):
            if rng.random() < 0.45:
                continue
            quiz = rng.choice(quizzes)
            eff = min(0.95, max(0.15, ability + trend * week + rng.uniform(-0.12, 0.12)))
            questions = db.scalars(
                select(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id).order_by(QuizQuestion.position)
            ).all()
            correct = 0
            answers = []
            for q in questions:
                ok = rng.random() < eff
                if ok:
                    correct += 1
                answers.append((q.id, ok, "A" if ok else "B"))
            total = len(questions)
            started = utcnow() - timedelta(weeks=weeks - week, days=rng.randint(0, 6))
            attempt = QuizAttempt(
                student_id=student.id,
                quiz_id=quiz.id,
                attempt_number=attempt_number,
                status="graded",
                started_at=started,
                submitted_at=started + timedelta(minutes=rng.randint(3, 12)),
                score=correct / total if total else None,
                questions_answered=total,
                correct_count=correct,
                incorrect_count=total - correct,
                unanswered_count=0,
                response_time_seconds=rng.randint(180, 720),
                is_demo=True,
            )
            db.add(attempt)
            db.flush()
            for qid, ok, key in answers:
                db.add(
                    AttemptAnswer(
                        attempt_id=attempt.id,
                        question_id=qid,
                        answer={"key": key},
                        is_correct=ok,
                        score=1.0 if ok else 0.0,
                    )
                )
            attempt_number += 1
            count += 1
    return count


def remove_demo_data(db: Session) -> dict:
    """Delete all demo rows explicitly (children first). Never touches real data."""
    demo_attempt_ids = select(QuizAttempt.id).where(QuizAttempt.is_demo.is_(True))
    demo_quiz_ids = select(Quiz.id).where(Quiz.is_demo.is_(True))
    demo_session_ids = select(StudySession.id).where(StudySession.is_demo.is_(True))
    demo_class_ids = select(SchoolClass.id).where(SchoolClass.is_demo.is_(True))
    demo_user_ids = select(User.id).where(User.is_demo.is_(True))

    db.execute(delete(AttemptAnswer).where(AttemptAnswer.attempt_id.in_(demo_attempt_ids)))
    db.execute(delete(QuizAttempt).where(QuizAttempt.is_demo.is_(True)))
    db.execute(delete(QuizQuestion).where(QuizQuestion.quiz_id.in_(demo_quiz_ids)))
    db.execute(delete(Quiz).where(Quiz.is_demo.is_(True)))
    db.execute(delete(StudySession).where(StudySession.is_demo.is_(True)))
    db.execute(delete(ClassSubject).where(ClassSubject.class_id.in_(demo_class_ids)))
    db.execute(delete(ClassMember).where(ClassMember.class_id.in_(demo_class_ids)))
    db.execute(delete(SchoolClass).where(SchoolClass.is_demo.is_(True)))
    db.execute(delete(StudentProfile).where(StudentProfile.user_id.in_(demo_user_ids)))
    db.execute(delete(TeacherProfile).where(TeacherProfile.user_id.in_(demo_user_ids)))
    db.execute(delete(User).where(User.is_demo.is_(True)))
    db.commit()
    return {"removed": True}


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Seed or remove EduTrack demo data.")
    parser.add_argument("--remove", action="store_true", help="Remove all demo data (real data untouched).")
    parser.add_argument("--weeks", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    db = SessionLocal()
    try:
        if args.remove:
            print(remove_demo_data(db))
        else:
            print(seed_demo_data(db, weeks=args.weeks, seed=args.seed))
    finally:
        db.close()


if __name__ == "__main__":
    main()


