"""Subject schemas."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class SubjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    description: Optional[str] = None
    knowledge_area: Optional[str] = Field(default=None, max_length=255)


class SubjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    description: Optional[str] = None
    knowledge_area: Optional[str] = Field(default=None, max_length=255)
    is_active: Optional[bool] = None
    teacher_id: Optional[int] = None


class SubjectOut(BaseModel):
    id: int
    name: str
    description: Optional[str]
    knowledge_area: Optional[str]
    teacher_id: Optional[int]
    is_active: bool
    is_demo: bool
    created_at: datetime

    model_config = {"from_attributes": True}
