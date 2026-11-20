"""User management schemas."""
from typing import Optional

from pydantic import BaseModel, EmailStr, Field


class UserCreate(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(default="student", pattern="^(student|teacher|admin)$")
    account_status: str = Field(default="active", pattern="^(active|inactive|suspended|pending)$")


class UserUpdate(BaseModel):
    display_name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    role: Optional[str] = Field(default=None, pattern="^(student|teacher|admin)$")
    account_status: Optional[str] = Field(default=None, pattern="^(active|inactive|suspended|pending)$")
