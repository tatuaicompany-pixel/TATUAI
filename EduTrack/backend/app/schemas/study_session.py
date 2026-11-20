"""Study session schemas."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class StudySessionStart(BaseModel):
    subject_id: int
    client_event_id: str = Field(min_length=8, max_length=128)
    source: str = "web"


class StudySessionEventIn(BaseModel):
    client_event_id: str = Field(min_length=8, max_length=128)


class StudySessionEnd(StudySessionEventIn):
    reason: str = "user_ended"


class StudySessionOut(BaseModel):
    id: int
    subject_id: int
    status: str
    started_at: datetime
    ended_at: Optional[datetime]
    effective_duration_seconds: int
    live_duration_seconds: int
    paused_seconds: int
    pause_count: int
    end_reason: Optional[str]
    is_demo: bool
