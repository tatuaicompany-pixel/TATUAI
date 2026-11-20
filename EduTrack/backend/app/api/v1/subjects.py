"""Subject management: list (any user), create/edit/deactivate (admin or teacher)."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import Subject, User
from app.schemas.subject import SubjectCreate, SubjectOut, SubjectUpdate

router = APIRouter()


@router.get("", response_model=list[SubjectOut])
def list_subjects(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = select(Subject).order_by(Subject.name)
    if user.role not in ("admin", "teacher"):
        query = query.where(Subject.is_active.is_(True))
    return db.scalars(query).all()


@router.post("", response_model=SubjectOut, status_code=status.HTTP_201_CREATED)
def create_subject(
    payload: SubjectCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "teacher")),
):
    if db.scalar(select(Subject).where(Subject.name == payload.name)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Subject already exists")

    subject = Subject(
        name=payload.name,
        description=payload.description,
        knowledge_area=payload.knowledge_area,
        teacher_id=user.id if user.role == "teacher" else None,
        is_active=True,
    )
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return SubjectOut.model_validate(subject)


@router.get("/{subject_id}", response_model=SubjectOut)
def get_subject(
    subject_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    return SubjectOut.model_validate(subject)


@router.patch("/{subject_id}", response_model=SubjectOut)
def update_subject(
    subject_id: int,
    payload: SubjectUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "teacher")),
):
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")

    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(subject, field, value)
    db.commit()
    db.refresh(subject)
    return SubjectOut.model_validate(subject)


@router.post("/{subject_id}/deactivate", response_model=SubjectOut)
def deactivate_subject(
    subject_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "teacher")),
):
    subject = db.get(Subject, subject_id)
    if subject is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
    subject.is_active = False
    db.commit()
    db.refresh(subject)
    return SubjectOut.model_validate(subject)
