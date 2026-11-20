"""Class (turma) and membership schemas."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class ClassCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    description: Optional[str] = None


class ClassUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    description: Optional[str] = None


class ClassOut(BaseModel):
    id: int
    name: str
    description: Optional[str]
    is_demo: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class ClassMemberCreate(BaseModel):
    user_id: int
    role: str = Field(default="student", pattern="^(teacher|student)$")
    status: str = Field(default="active", pattern="^(active|inactive|pending)$")


class ClassSubjectLink(BaseModel):
    subject_id: int
