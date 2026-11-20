from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .common import JOB_SCHEMA, JobState, Stage

Source = Literal["upload", "paste", "camera"]


class JobProgress(BaseModel):
    """Progresso real: só existe quando há contagem de páginas conhecida."""

    pages_done: int
    pages_total: int


class JobError(BaseModel):
    code: str
    message: str


class StageRecord(BaseModel):
    stage: Stage
    label: str
    status: Literal["running", "done", "skipped", "failed"]
    started_at: str
    finished_at: str | None = None
    detail: str | None = None


class DocumentSummary(BaseModel):
    name: str
    media_type: str | None = None
    extension: str | None = None
    size_bytes: int
    page_count: int | None = None


class JobView(BaseModel):
    schema_version: str = JOB_SCHEMA
    id: str
    state: JobState
    stage: Stage
    stage_label: str
    source: Source
    created_at: str
    updated_at: str
    document: DocumentSummary
    progress: JobProgress | None = None
    stages: list[StageRecord] = []
    queue_position: int | None = None
    error: JobError | None = None
    result_available: bool = False
    documents_available: bool = False
    script_hint: str = "auto"   # acrescentado em lens.job/1.1: escrita escolhida na submissão ("auto" = automática)
