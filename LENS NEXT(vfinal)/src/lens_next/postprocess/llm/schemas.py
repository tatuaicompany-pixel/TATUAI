"""Esquemas da revisão textual por LLM (lens.llm-correction/1).

- `Segment`: trecho do texto com proveniência (`native` | `ocr` | `derived`). Só `ocr` é elegível para correção.
- `LlmProposal`/`LlmResponse`: o que o LLM pode devolver (alterações pontuais, nunca um texto reescrito).
- `CorrectionRecord`: auditoria de cada proposta (aceita ou rejeitada, com motivo e evidências).
- `PostProcessResult`: resultado completo. `raw_text` é a transcrição original e nunca é alterada.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RESULT_SCHEMA = "lens.llm-correction/1"

Provenance = Literal["native", "ocr", "derived"]
CorrectionType = Literal["character_confusion", "accent", "punctuation", "segmentation", "incomplete_word",
                         "grammar", "other"]
CORRECTION_TYPES: tuple[str, ...] = ("character_confusion", "accent", "punctuation", "segmentation",
                                     "incomplete_word", "grammar", "other")
RequestedMode = Literal["auto", "selective", "contextual"]
AppliedMode = Literal["none", "selective", "contextual"]
CorrectionStatus = Literal[
    "disabled",        # GROQ_ENABLED=false ou desligado pelo usuário: nenhuma análise remota
    "not_configured",  # sem chave
    "not_needed",      # análise local não encontrou nada que justifique a chamada
    "applied",         # ao menos uma correção aceita
    "no_changes",      # o LLM revisou e não propôs correções
    "all_rejected",    # o LLM propôs, o validador rejeitou todas
    "partial",         # parte dos trechos não foi revisada (limite, erro em um lote) — correções aceitas aplicadas
    "unavailable",     # API indisponível/erro: entregue o texto original (fallback)
]


class Segment(BaseModel):
    id: str
    text: str
    start: int                      # posição no texto completo (inclusive)
    end: int                        # posição no texto completo (exclusiva)
    provenance: Provenance = "ocr"
    confidence: float | None = None  # confiança do OCR para o trecho (não calibrada), quando houver
    low_confidence_spans: list[tuple[int, int]] = Field(default_factory=list)  # relativas ao trecho
    source_ids: list[str] = Field(default_factory=list)  # ex.: bloco e linhas do lens.result/1
    page: int | None = None


class SuspiciousToken(BaseModel):
    segment_id: str
    start: int
    end: int
    text: str
    rules: list[str]
    low_confidence: bool = False


class ProtectedSpan(BaseModel):
    start: int
    end: int
    kind: Literal["number", "measure", "url", "email", "formula", "code", "acronym", "proper_name"]
    text: str


class AnalysisReport(BaseModel):
    method: str
    language: str | None
    rules_profile: str
    total_tokens: int
    word_tokens: int
    suspicious: list[SuspiciousToken]
    suspicious_count: int
    suspicious_ratio: float
    low_confidence_segments: int
    eligible_segments: int
    ineligible_segments: int
    protected_count: int
    protected_by_kind: dict[str, int]
    decision: AppliedMode = "none"
    decision_reason: str = ""
    segments_selected: list[str] = Field(default_factory=list)


class LlmProposal(BaseModel):
    model_config = ConfigDict(extra="ignore")

    segment_id: str
    original: str
    corrected: str
    type: CorrectionType
    reason: str = Field(max_length=400)


class LlmResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    corrections: list[Any]


class CorrectionRecord(BaseModel):
    id: str
    segment_id: str
    window_id: str
    provenance: Provenance
    original: str
    corrected: str
    start: int | None = None            # posição no texto completo da 1ª ocorrência alterada
    end: int | None = None
    spans: list[tuple[int, int]] = Field(default_factory=list)  # todas as ocorrências alteradas (texto completo)
    occurrences: int = 0
    type: str
    reason: str
    status: Literal["accepted", "rejected"]
    rejection_code: str | None = None
    rejection_reason: str | None = None
    edit_class: str | None = None
    evidence: list[str] = Field(default_factory=list)
    engine: str
    model: str
    at: str


class RequestRecord(BaseModel):
    batch: int
    windows: list[str]
    model: str
    status: Literal["ok", "invalid_response", "error", "skipped"]
    error_code: str | None = None
    attempts: int = 0
    latency_ms: float = 0.0
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    estimated_input_tokens: int = 0
    request_id: str | None = None
    proposals: int = 0


class UsageReport(BaseModel):
    requests: int = 0
    attempts: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms_total: float = 0.0
    estimated_cost_usd: float | None = None
    cost_basis: str = "Preço por token não configurado (GROQ_PRICE_INPUT_PER_MTOK / GROQ_PRICE_OUTPUT_PER_MTOK)."


class PostProcessResult(BaseModel):
    schema_version: str = RESULT_SCHEMA
    provider: str = "groq"
    raw_text: str
    corrected_text: str | None
    final_text: str
    correction_applied: bool
    correction_details: list[CorrectionRecord]
    correction_engine: str
    correction_status: CorrectionStatus
    status_detail: str
    mode_requested: RequestedMode
    mode_applied: AppliedMode
    model: str | None
    analysis: AnalysisReport
    usage: UsageReport
    requests: list[RequestRecord] = Field(default_factory=list)
    windows_sent: list[str] = Field(default_factory=list)
    windows_skipped: list[str] = Field(default_factory=list)
    accepted: int = 0
    rejected: int = 0
    started_at: str
    completed_at: str
    raw_sha256: str
    final_sha256: str
    versions: dict[str, str]
    errors: list[str] = Field(default_factory=list)

    def audit(self, *, include_texts: bool = True) -> dict[str, Any]:
        """Documento de auditoria (JSON). Sem `include_texts`, omite os textos completos (já presentes no resultado)."""

        data = self.model_dump(mode="json")
        if not include_texts:
            for name in ("raw_text", "corrected_text", "final_text"):
                data.pop(name, None)
        return data


def response_json_schema() -> dict[str, Any]:
    """Esquema JSON exigido do LLM (modo estrito: todos os campos obrigatórios, sem campos extras)."""

    return {
        "type": "object",
        "properties": {
            "corrections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "segment_id": {"type": "string"},
                        "original": {"type": "string"},
                        "corrected": {"type": "string"},
                        "type": {"type": "string", "enum": list(CORRECTION_TYPES)},
                        "reason": {"type": "string"},
                    },
                    "required": ["segment_id", "original", "corrected", "type", "reason"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["corrections"],
        "additionalProperties": False,
    }


__all__ = ["AnalysisReport", "AppliedMode", "CORRECTION_TYPES", "CorrectionRecord", "CorrectionStatus",
           "CorrectionType", "LlmProposal", "LlmResponse", "PostProcessResult", "ProtectedSpan", "Provenance",
           "RESULT_SCHEMA", "RequestRecord", "RequestedMode", "Segment", "SuspiciousToken", "UsageReport",
           "response_json_schema"]
