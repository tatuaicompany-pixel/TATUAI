from __future__ import annotations

from enum import StrEnum

JOB_SCHEMA = "lens.job/1"
RESULT_SCHEMA = "lens.result/1"
CAPABILITIES_SCHEMA = "lens.capabilities/1"


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        return self in (JobState.COMPLETED, JobState.PARTIAL, JobState.FAILED, JobState.CANCELLED)


class Stage(StrEnum):
    RECEIVED = "received"
    VALIDATING = "validating"
    ANALYZING_QUALITY = "analyzing_quality"
    IDENTIFYING_SCRIPT = "identifying_script"
    SELECTING_ENGINES = "selecting_engines"
    RECOGNIZING = "recognizing"
    RECONSTRUCTING = "reconstructing"
    FINALIZING = "finalizing"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


STAGE_LABELS: dict[Stage, str] = {
    Stage.RECEIVED: "Documento recebido",
    Stage.VALIDATING: "Validando arquivo",
    Stage.ANALYZING_QUALITY: "Analisando qualidade",
    Stage.IDENTIFYING_SCRIPT: "Identificando escrita",
    Stage.SELECTING_ENGINES: "Selecionando motores",
    Stage.RECOGNIZING: "Reconhecendo conteúdo",
    Stage.RECONSTRUCTING: "Reconstruindo documento",
    Stage.FINALIZING: "Finalizando",
    Stage.COMPLETED: "Concluído",
    Stage.PARTIAL: "Concluído parcialmente",
    Stage.FAILED: "Falha no processamento",
    Stage.CANCELLED: "Cancelado",
}

PIPELINE_STAGES: tuple[Stage, ...] = (
    Stage.RECEIVED,
    Stage.VALIDATING,
    Stage.ANALYZING_QUALITY,
    Stage.IDENTIFYING_SCRIPT,
    Stage.SELECTING_ENGINES,
    Stage.RECOGNIZING,
    Stage.RECONSTRUCTING,
    Stage.FINALIZING,
)
