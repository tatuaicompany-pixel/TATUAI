"""Class (turma) management, memberships and subject links."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import ClassMember, ClassSubject, SchoolClass, Subject, User
from app.schemas.classroom import ClassCreate, ClassMemberCreate, ClassOut, ClassSubjectLink, ClassUpdate

router = APIRouter()


@router.get("", response_model=list[ClassOut])
def list_classes(db: Session = Depends(get_db), _: User = Depends(require_roles("admin", "teacher"))):
    return db.scalars(select(SchoolClass).order_by(SchoolClass.name)).all()


@router.post("", response_model=ClassOut, status_code=status.HTTP_201_CREATED)
def create_class(
    payload: ClassCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "teacher")),
):
    if db.scalar(select(SchoolClass).where(SchoolClass.name == payload.name)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Class already exists")
    school_class = SchoolClass(name=payload.name, description=payload.description)
    db.add(school_class)
    db.commit()
    db.refresh(school_class)
    return ClassOut.model_validate(school_class)


@router.patch("/{class_id}", response_model=ClassOut)
def update_class(
    class_id: int,
    payload: ClassUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "teacher")),
):
    school_class = db.get(SchoolClass, class_id)
    if school_class is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(school_class, field, value)
    db.commit()
    db.refresh(school_class)
    return ClassOut.model_validate(school_class)


@router.post("/{class_id}/members", status_code=status.HTTP_201_CREATED)
def add_member(
    class_id: int,
    payload: ClassMemberCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "teacher")),
):
    if db.get(SchoolClass, class_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    if db.get(User, payload.user_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if db.scalar(
        select(ClassMember).where(
            ClassMember.class_id == class_id, ClassMember.user_id == payload.user_id
        )
    ) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Membership already exists")

    member = ClassMember(
        class_id=class_id,
        user_id=payload.user_id,
        role=payload.role,
        status=payload.status,
    )
    db.add(member)
    db.commit()
    return {"id": member.id, "class_id": class_id, "user_id": payload.user_id, "role": payload.role}


@router.post("/{class_id}/subjects", status_code=status.HTTP_201_CREATED)
def link_subject(
    class_id: int,
    payload: ClassSubjectLink,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "teacher")),
):
    if db.get(SchoolClass, class_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Class not found")
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    if db.scalar(
        select(ClassSubject).where(
            ClassSubject.class_id == class_id, ClassSubject.subject_id == payload.subject_id
        )
    ) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Link already exists")

    link = ClassSubject(class_id=class_id, subject_id=payload.subject_id)
    db.add(link)
    db.commit()
    return {"id": link.id, "class_id": class_id, "subject_id": payload.subject_id}
