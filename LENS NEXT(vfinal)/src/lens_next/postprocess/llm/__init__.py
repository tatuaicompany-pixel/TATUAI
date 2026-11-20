"""Pós-processamento textual inteligente (LLM) — camada POSTERIOR ao OCR, opcional e sob demanda.

O motor OCR continua responsável pelo reconhecimento. Esta camada só revisa o texto já reconhecido: analisa
localmente, decide se vale consultar o LLM (Groq), valida cada correção proposta e preserva a transcrição
original. Nenhuma imagem é enviada. Ver docs/ai/llm-postprocessing.md e ADR-0008.
"""

from .config import ConfigError, GroqConfig, PREFERRED_MODELS
from .groq_client import (
    GroqAuthError,
    GroqClient,
    GroqError,
    GroqRateLimitError,
    GroqTimeoutError,
    GroqUnavailableError,
    HttpResponse,
)
from .schemas import CorrectionRecord, PostProcessResult, Segment
from .text_analyzer import RULE_LABELS, TextAnalysis, analyze_text, segment_text
from .text_corrector import GroqTextPostProcessor

__all__ = [
    "ConfigError", "CorrectionRecord", "GroqAuthError", "GroqClient", "GroqConfig", "GroqError",
    "GroqRateLimitError", "GroqTextPostProcessor", "GroqTimeoutError", "GroqUnavailableError", "HttpResponse",
    "PREFERRED_MODELS", "PostProcessResult", "RULE_LABELS", "Segment", "TextAnalysis", "analyze_text",
    "segment_text",
]
