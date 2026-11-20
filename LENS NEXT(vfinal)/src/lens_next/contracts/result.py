"""Contrato lens.result/1 — resultado documental completo com proveniência.

Preserva separadamente: resultado de cada motor (EngineRun.lines), texto bruto (text.raw), texto
processado por transformações determinísticas registradas (transformations), e reserva campos para
correção por LLM e tradução, que nunca substituem o texto bruto.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from .common import RESULT_SCHEMA


class DocumentInfo(BaseModel):
    name: str
    media_type: str
    extension: str
    size_bytes: int
    sha256: str
    page_count: int
    source: Literal["upload", "paste", "camera"]


class QualityReport(BaseModel):
    """Medidas objetivas da imagem; `level` é heurístico e não calibrado."""

    width_px: int
    height_px: int
    megapixels: float
    brightness_mean: float
    contrast_std: float
    sharpness_laplacian_var: float
    level: Literal["good", "fair", "poor"]
    level_method: str
    notes: list[str] = []


class Line(BaseModel):
    id: str
    text: str
    confidence: float | None
    bbox: tuple[float, float, float, float]
    polygon: list[tuple[float, float]]
    uncertain: bool
    script: str | None = None             # acrescentado em lens.result/1.2: reconhecedor por escrita (ex.: "latin")
    recognizer_id: str | None = None      # acrescentado em lens.result/1.2: modelo que leu a linha
    direction: Literal["ltr", "rtl"] = "ltr"  # acrescentado em lens.result/1.2 ("rtl" = convertido p/ ordem lógica)


class EngineRun(BaseModel):
    engine_id: str
    engine_version: str
    model_ids: list[str]
    device: str
    status: Literal["ok", "failed", "skipped"]
    latency_ms: float
    model_state: Literal["warm", "cold"]
    capability: str = "printed_ocr"       # acrescentado em lens.result/1.1
    region_id: str | None = None          # None = execução herdada (página inteira), resultados anteriores
    lines: list[Line] = []
    error: str | None = None


class Block(BaseModel):
    id: str
    kind: Literal["paragraph"]
    line_ids: list[str]
    bbox: tuple[float, float, float, float]
    text: str


class Region(BaseModel):
    """Área da página destinada a uma capacidade de reconhecimento.

    `full_page` é a região implícita da capacidade base: texto impresso pode estar em qualquer
    lugar da página. Toda outra região vem de um detector e carrega a evidência que a justificou.
    """

    id: str
    page_index: int
    bbox: tuple[float, float, float, float]
    content_kind: Literal["printed_text", "handwriting", "math", "music_notation", "marks", "figure"]
    capability: str
    source: Literal["full_page", "detector"]
    detector_id: str | None = None
    confidence: float | None = None
    evidence: str = ""


class ScriptCandidate(BaseModel):
    script: str
    label: str
    score: float
    lines_won: int


class PageScriptDetection(BaseModel):
    """Identificação visual de escrita de uma página (acrescentado em lens.result/1.2)."""

    method: str
    mode: Literal["auto", "manual"]
    status: Literal["identified", "ambiguous", "undetermined", "no_text", "manual"]
    script: str | None
    script_label: str | None
    secondary: list[str] = []
    candidates: list[ScriptCandidate] = []
    margin: float | None = None
    probe_lines: int = 0
    informative_lines: int = 0
    lines_flipped: int = 0
    detail: str


class PagePreprocessing(BaseModel):
    """Correções aplicadas à página antes do reconhecimento (acrescentado em lens.result/1.2)."""

    method: str
    rotation_degrees: int = 0                 # rotação aplicada para endireitar a página (sentido horário)
    orientation_status: Literal["applied", "not_needed", "low_confidence", "not_applicable", "unavailable", "failed"]
    orientation_confidence: float | None = None
    steps: list[str] = []                     # ex.: "autocontraste (corte 1%) — contraste baixo"
    detail: str


class PageResult(BaseModel):
    index: int
    width_px: int
    height_px: int
    status: Literal["ok", "failed", "skipped"]
    quality: QualityReport | None = None
    engine_runs: list[EngineRun] = []
    selected_engine_id: str | None = None
    regions: list[Region] = []            # acrescentado em lens.result/1.1
    script_detection: PageScriptDetection | None = None  # acrescentado em lens.result/1.2
    preprocessing: PagePreprocessing | None = None       # acrescentado em lens.result/1.2
    blocks: list[Block] = []
    text_raw: str = ""
    image_available: bool = False
    error: str | None = None


class Transformation(BaseModel):
    id: str
    step: str
    version: str
    description: str
    deterministic: bool
    applied_to: Literal["processed", "llm_corrected", "translated"]
    changes: int
    input_sha256: str
    output_sha256: str


class TextVariants(BaseModel):
    raw: str
    processed: str
    llm_corrected: str | None = None
    translated: str | None = None
    llm_status: str
    translation_status: str


class LanguageCandidate(BaseModel):
    language: str
    score: float


class LanguageReport(BaseModel):
    status: Literal["identified", "undetermined", "not_applicable"]
    language: str | None
    confidence: float | None
    confidence_kind: str
    method: str
    basis_tokens: int
    candidates: list[LanguageCandidate] = []
    detail: str


class ScriptShare(BaseModel):
    script: str
    share: float
    characters: int


class ScriptReport(BaseModel):
    method: str
    scripts: list[ScriptShare]
    mixed_script_tokens: int
    # "unavailable" mantido para resultados anteriores e motores sem identificação visual
    visual_identification: Literal["unavailable", "identified", "ambiguous", "undetermined", "no_text", "manual",
                                   "mixed"] = "unavailable"
    visual_method: str | None = None          # acrescentado em lens.result/1.2
    visual_scripts: list[str] = []            # acrescentado em lens.result/1.2: reconhecedores usados no documento
    visual_detail: str | None = None          # acrescentado em lens.result/1.2
    detail: str


class RoutingSignal(BaseModel):
    detector_id: str
    name: str
    status: Literal["detected", "not_detected", "unavailable", "failed"]
    confidence: float | None = None
    detail: str
    regions: list[Region] = []            # acrescentado em lens.result/1.1
    limitations: list[str] = []
    method: str = ""                      # identificador do método do detector, quando houver


class RoutingDecision(BaseModel):
    capability: str
    capability_name: str
    required_because: str
    engine_id: str | None
    status: Literal["selected", "no_engine", "no_region"]
    detail: str
    region_ids: list[str] = []            # acrescentado em lens.result/1.1


class RoutingPlan(BaseModel):
    router_version: str
    signals: list[RoutingSignal]
    decisions: list[RoutingDecision]
    limitations: list[str]
    device: str
    device_reason: str


class EngineRunSummary(BaseModel):
    engine_id: str
    name: str
    version: str
    capability: str
    status: str
    maturity: str
    pages: int
    latency_ms: float
    device: str
    regions: int = 0                      # acrescentado em lens.result/1.1


class CacheInfo(BaseModel):
    result: Literal["hit", "miss"]
    result_source_job: str | None = None
    model: Literal["warm", "cold", "mixed", "not_used"]


class ResultMetrics(BaseModel):
    char_count: int
    word_count: int
    line_count: int
    page_count: int
    pages_ok: int
    engine_confidence: float | None
    confidence_kind: str
    uncertain_lines: int
    uncertainty_threshold: float
    latency_ms_total: float
    latency_ms_by_stage: dict[str, float]
    cache: CacheInfo


class DocumentResult(BaseModel):
    schema_version: str = RESULT_SCHEMA
    job_id: str
    status: Literal["completed", "partial"]
    created_at: str
    completed_at: str
    document: DocumentInfo
    pages: list[PageResult]
    text: TextVariants
    transformations: list[Transformation]
    language: LanguageReport
    scripts: ScriptReport
    quality_level: Literal["good", "fair", "poor"] | None
    routing: RoutingPlan
    engines_run: list[EngineRunSummary]
    metrics: ResultMetrics
    provenance: dict[str, object]
    warnings: list[str] = []
    # acrescentado em lens.result/1.3: auditoria da revisão por LLM sob demanda (lens.llm-correction/1, ver
    # lens_next/postprocess/llm/schemas.py). Sem os textos completos: eles ficam em text.processed/llm_corrected.
    llm_correction: dict[str, Any] | None = None
