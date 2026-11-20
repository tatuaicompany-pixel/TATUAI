"""Learning analytics endpoints (backend is the sole authority for metrics)."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.services import access, metrics

router = APIRouter()


def _parse_subject_ids(raw: Optional[str]) -> Optional[list[int]]:
    if not raw:
        return None
    try:
        return [int(x.strip()) for x in raw.split(",") if x.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="subject_ids must be comma-separated integers") from exc


def _resolve_bounds(start_date: Optional[date], end_date: Optional[date]):
    if (start_date is None) != (end_date is None):
        raise HTTPException(status_code=400, detail="start_date and end_date must be provided together")
    if start_date is None:
        return None, None
    if start_date > end_date:
        raise HTTPException(status_code=400, detail="start_date must be <= end_date")
    return metrics._local_dates_to_utc_bounds(start_date, end_date)


def _build_result(db: Session, student_ids, start, end, subjects, demo, compare, start_date, end_date) -> dict:
    result = metrics.dashboard(db, student_ids, start, end, subjects, demo)
    if compare:
        if start_date is None:
            raise HTTPException(status_code=400, detail="compare requires start_date and end_date")
        prev_start, prev_end = metrics.previous_period(start_date, end_date)
        prev_bounds = metrics._local_dates_to_utc_bounds(prev_start, prev_end)
        result["comparison"] = metrics.compare_periods(db, student_ids, (start, end), prev_bounds, subjects, demo)
    return result


@router.get("/dashboard")
def dashboard(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    subject_ids: Optional[str] = None,
    demo: Optional[bool] = None,
    compare: bool = False,
    student_id: Optional[int] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    subjects = _parse_subject_ids(subject_ids)
    start, end = _resolve_bounds(start_date, end_date)

    if user.role == "student":
        if student_id is not None and student_id != user.id:
            raise HTTPException(status_code=403, detail="Cannot view another student's data")
        target_id = user.id
    elif user.role == "teacher":
        if student_id is None:
            raise HTTPException(status_code=400, detail="student_id is required for teachers")
        if not access.teacher_has_student(db, user.id, student_id):
            raise HTTPException(status_code=403, detail="Student is not in your classes")
        target_id = student_id
    else:  # admin
        if student_id is None:
            raise HTTPException(status_code=400, detail="student_id is required")
        target_id = student_id

    return _build_result(db, [target_id], start, end, subjects, demo, compare, start_date, end_date)


@router.get("/class-overview")
def class_overview(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    subject_ids: Optional[str] = None,
    demo: Optional[bool] = None,
    compare: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if user.role == "student":
        raise HTTPException(status_code=403, detail="Students cannot access class overview")

    subjects = _parse_subject_ids(subject_ids)
    start, end = _resolve_bounds(start_date, end_date)

    if user.role == "teacher":
        student_ids = access.list_teacher_student_ids(db, user.id)
    else:
        student_ids = access.list_all_student_ids(db)

    result = _build_result(db, student_ids, start, end, subjects, demo, compare, start_date, end_date)
    result["student_count"] = len(student_ids)
    return result
