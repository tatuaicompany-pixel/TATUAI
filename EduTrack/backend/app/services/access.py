"""Access-control helpers based on class memberships and subject links."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClassMember, ClassSubject


def student_can_access_subject(db: Session, student_id: int, subject_id: int) -> bool:
    return (
        db.scalar(
            select(ClassSubject.id)
            .join(ClassMember, ClassMember.class_id == ClassSubject.class_id)
            .where(
                ClassMember.user_id == student_id,
                ClassMember.role == "student",
                ClassMember.status == "active",
                ClassSubject.subject_id == subject_id,
            )
        )
        is not None
    )


def list_student_subject_ids(db: Session, student_id: int) -> list[int]:
    return list(
        db.scalars(
            select(ClassSubject.subject_id)
            .join(ClassMember, ClassMember.class_id == ClassSubject.class_id)
            .where(
                ClassMember.user_id == student_id,
                ClassMember.role == "student",
                ClassMember.status == "active",
            )
            .distinct()
        ).all()
    )


def _teacher_class_ids(db: Session, teacher_id: int):
    return select(ClassMember.class_id).where(
        ClassMember.user_id == teacher_id,
        ClassMember.role == "teacher",
        ClassMember.status == "active",
    )


def list_teacher_student_ids(db: Session, teacher_id: int) -> list[int]:
    return list(
        db.scalars(
            select(ClassMember.user_id)
            .where(
                ClassMember.role == "student",
                ClassMember.status == "active",
                ClassMember.class_id.in_(_teacher_class_ids(db, teacher_id)),
            )
            .distinct()
        ).all()
    )


def teacher_has_student(db: Session, teacher_id: int, student_id: int) -> bool:
    return (
        db.scalar(
            select(ClassMember.id).where(
                ClassMember.user_id == student_id,
                ClassMember.role == "student",
                ClassMember.status == "active",
                ClassMember.class_id.in_(_teacher_class_ids(db, teacher_id)),
            )
        )
        is not None
    )


def list_all_student_ids(db: Session) -> list[int]:
    return list(
        db.scalars(
            select(ClassMember.user_id)
            .where(ClassMember.role == "student", ClassMember.status == "active")
            .distinct()
        ).all()
    )
