"""Contratos versionados entre núcleo, orquestrador, motores e interface.

Toda mudança incompatível incrementa o sufixo de versão do esquema (ex.: lens.result/1 → /2) e
exige ADR. A interface consome somente estes contratos via API HTTP (ADR-0001).
"""

from .common import JOB_SCHEMA, RESULT_SCHEMA, CAPABILITIES_SCHEMA, JobState, Stage, STAGE_LABELS, PIPELINE_STAGES
from .job import JobError, JobProgress, JobView, StageRecord, DocumentSummary
from .result import (
    Block,
    CacheInfo,
    DocumentInfo,
    DocumentResult,
    EngineRun,
    EngineRunSummary,
    LanguageCandidate,
    LanguageReport,
    Line,
    PagePreprocessing,
    PageResult,
    PageScriptDetection,
    QualityReport,
    Region,
    ResultMetrics,
    RoutingDecision,
    RoutingPlan,
    RoutingSignal,
    ScriptCandidate,
    ScriptReport,
    ScriptShare,
    TextVariants,
    Transformation,
)
from .capabilities import CapabilityStatus, CapabilityView, CapabilitiesView, EngineView

__all__ = [
    "JOB_SCHEMA", "RESULT_SCHEMA", "CAPABILITIES_SCHEMA", "JobState", "Stage", "STAGE_LABELS", "PIPELINE_STAGES",
    "JobError", "JobProgress", "JobView", "StageRecord", "DocumentSummary",
    "Block", "CacheInfo", "DocumentInfo", "DocumentResult", "EngineRun", "EngineRunSummary",
    "LanguageCandidate", "LanguageReport", "Line", "PagePreprocessing", "PageResult", "PageScriptDetection", "QualityReport", "Region", "ResultMetrics",
    "RoutingDecision", "RoutingPlan", "RoutingSignal", "ScriptCandidate", "ScriptReport", "ScriptShare", "TextVariants",
    "Transformation", "CapabilityStatus", "CapabilityView", "CapabilitiesView", "EngineView",
]
