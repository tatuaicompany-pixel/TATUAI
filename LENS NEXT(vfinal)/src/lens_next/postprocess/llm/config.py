"""Configuração da revisão textual por LLM (Groq).

Fontes, em ordem de precedência: variáveis de ambiente (GROQ_*) e, só para a chave, o cofre local protegido
por DPAPI (`secret_store.py`). Nada aqui é editável pela interface web: a chave nunca trafega pela API local
(ADR-0008). A chave nunca aparece em `repr`, `describe()`, logs ou mensagens de erro.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal, Mapping
from urllib.parse import urlparse

DEFAULT_BASE_URL = "https://api.groq.com/openai/v1"

# Preferência de modelos para revisão textual (modelos de produção da Groq conferidos em 2026-11-12 em
# console.groq.com/docs/models). A disponibilidade real é consultada em tempo de execução (GET /models)
# quando o modelo configurado é recusado: nada aqui presume que um modelo continuará existindo.
PREFERRED_MODELS: tuple[str, ...] = (
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
)

# Modelos com saída estruturada estrita (json_schema + strict) segundo console.groq.com/docs/structured-outputs.
# Os demais usam json_object (JSON válido sem garantia de esquema) e dependem da validação local, que é sempre feita.
STRICT_SCHEMA_MODELS = frozenset({
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
    "meta-models/muse-spark-open",
})

ResponseFormat = Literal["auto", "json_schema", "json_object"]
FallbackPolicy = Literal["original", "error"]


class ConfigError(ValueError):
    """Configuração inválida. A mensagem cita a variável, nunca o valor de segredos."""


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "sim", "on"):
        return True
    if value in ("0", "false", "no", "nao", "não", "off"):
        return False
    raise ConfigError(f"{name}: use true ou false.")


def _number(env: Mapping[str, str], name: str, default: float, low: float, high: float, *, integer: bool = False):
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return int(default) if integer else float(default)
    try:
        value = int(raw) if integer else float(raw.replace(",", "."))
    except ValueError as exc:
        raise ConfigError(f"{name}: valor numérico inválido.") from exc
    if not (low <= value <= high):
        raise ConfigError(f"{name}: deve estar entre {low:g} e {high:g}.")
    return value


def _optional_price(env: Mapping[str, str], name: str) -> float | None:
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return None
    return _number(env, name, 0, 0, 1000)


def _choice(env: Mapping[str, str], name: str, default: str, options: tuple[str, ...]) -> str:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    if raw not in options:
        raise ConfigError(f"{name}: valores aceitos: {', '.join(options)}.")
    return raw


def validate_base_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        # A chave vai no cabeçalho Authorization: nunca enviá-la sem TLS.
        raise ConfigError("GROQ_BASE_URL: precisa ser um endereço https://.")
    return url.rstrip("/")


@dataclass(frozen=True)
class GroqConfig:
    enabled: bool = True
    api_key: str | None = field(default=None, repr=False)
    key_source: Literal["env", "local_file"] | None = None
    model: str = PREFERRED_MODELS[0]
    model_from_env: bool = False
    base_url: str = DEFAULT_BASE_URL
    timeout_s: float = 30.0
    max_retries: int = 2
    max_total_seconds: float = 120.0
    temperature: float = 0.0
    reasoning_effort: str | None = "low"
    response_format: ResponseFormat = "auto"
    max_completion_tokens: int = 2048
    max_input_tokens: int = 2000
    max_requests: int = 6
    max_segment_chars: int = 700
    max_span_words: int = 3
    min_suspicious_occurrences: int = 1
    contextual_ratio_threshold: float = 0.15
    low_confidence_threshold: float = 0.80
    require_local_evidence: bool = False
    fallback_policy: FallbackPolicy = "original"
    price_input_per_mtok: float | None = None
    price_output_per_mtok: float | None = None
    prompt_version: str | None = None  # None = prompts.DEFAULT_PROMPT_VERSION

    # ------------------------------------------------------------------------------------------
    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None, *, secret_path: Path | None = None,
                 use_local_secret: bool = True) -> "GroqConfig":
        env = os.environ if environ is None else environ
        key = (env.get("GROQ_API_KEY") or "").strip() or None
        source: Literal["env", "local_file"] | None = "env" if key else None
        if key is None and use_local_secret:
            from .secret_store import load_api_key

            key = load_api_key(secret_path)
            source = "local_file" if key else None
        model_raw = (env.get("GROQ_MODEL") or "").strip()
        effort_raw = env.get("GROQ_REASONING_EFFORT")
        effort = "low" if effort_raw is None else (effort_raw.strip() or None)
        if effort is not None and effort not in ("low", "medium", "high"):
            raise ConfigError("GROQ_REASONING_EFFORT: valores aceitos: low, medium, high (ou vazio).")
        from .prompts import PROMPTS

        prompt_version = (env.get("GROQ_PROMPT_VERSION") or "").strip() or None
        if prompt_version is not None and prompt_version not in PROMPTS:
            raise ConfigError(f"GROQ_PROMPT_VERSION: valores aceitos: {', '.join(PROMPTS)}.")
        return cls(
            enabled=_bool(env, "GROQ_ENABLED", True),
            api_key=key,
            key_source=source,
            model=model_raw or PREFERRED_MODELS[0],
            model_from_env=bool(model_raw),
            base_url=validate_base_url((env.get("GROQ_BASE_URL") or "").strip() or DEFAULT_BASE_URL),
            timeout_s=_number(env, "GROQ_TIMEOUT", 30, 1, 300),
            max_retries=_number(env, "GROQ_MAX_RETRIES", 2, 0, 6, integer=True),
            max_total_seconds=_number(env, "GROQ_MAX_TOTAL_SECONDS", 120, 5, 1800),
            temperature=_number(env, "GROQ_TEMPERATURE", 0, 0, 2),
            reasoning_effort=effort,
            response_format=_choice(env, "GROQ_RESPONSE_FORMAT", "auto", ("auto", "json_schema", "json_object")),  # type: ignore[arg-type]
            max_completion_tokens=_number(env, "GROQ_MAX_COMPLETION_TOKENS", 2048, 128, 65536, integer=True),
            max_input_tokens=_number(env, "GROQ_MAX_INPUT_TOKENS", 2000, 200, 100000, integer=True),
            max_requests=_number(env, "GROQ_MAX_REQUESTS", 6, 1, 100, integer=True),
            max_segment_chars=_number(env, "GROQ_MAX_SEGMENT_CHARS", 700, 80, 20000, integer=True),
            max_span_words=_number(env, "GROQ_MAX_SPAN_WORDS", 3, 1, 6, integer=True),
            min_suspicious_occurrences=_number(env, "GROQ_MIN_SUSPICIOUS", 1, 1, 1000, integer=True),
            contextual_ratio_threshold=_number(env, "GROQ_CONTEXTUAL_RATIO", 0.15, 0.01, 1.0),
            low_confidence_threshold=_number(env, "GROQ_LOW_CONFIDENCE", 0.80, 0.0, 1.0),
            require_local_evidence=_bool(env, "GROQ_REQUIRE_LOCAL_EVIDENCE", False),
            fallback_policy=_choice(env, "GROQ_FALLBACK", "original", ("original", "error")),  # type: ignore[arg-type]
            price_input_per_mtok=_optional_price(env, "GROQ_PRICE_INPUT_PER_MTOK"),
            price_output_per_mtok=_optional_price(env, "GROQ_PRICE_OUTPUT_PER_MTOK"),
            prompt_version=prompt_version,
        )

    @property
    def effective_prompt_version(self) -> str:
        from .prompts import DEFAULT_PROMPT_VERSION

        return self.prompt_version or DEFAULT_PROMPT_VERSION

    # ------------------------------------------------------------------------------------------
    @property
    def key_configured(self) -> bool:
        return bool(self.api_key)

    @property
    def available(self) -> bool:
        return self.enabled and self.key_configured

    def unavailable_reason(self) -> str | None:
        if not self.enabled:
            return "Revisão por LLM desativada (GROQ_ENABLED=false)."
        if not self.key_configured:
            return ("Chave da API Groq não configurada. Defina a variável de ambiente GROQ_API_KEY ou salve a chave "
                    "no cofre local pelo aplicativo TATUAI LENS PostProcessor.")
        return None

    def uses_strict_schema(self, model: str | None = None) -> bool:
        if self.response_format == "json_schema":
            return True
        if self.response_format == "json_object":
            return False
        return (model or self.model) in STRICT_SCHEMA_MODELS

    def with_model(self, model: str) -> "GroqConfig":
        return replace(self, model=model)

    def describe(self) -> dict[str, object]:
        """Resumo seguro para interface, auditoria e logs (sem a chave)."""

        return {
            "provider": "groq",
            "enabled": self.enabled,
            "key_configured": self.key_configured,
            "key_source": self.key_source,
            "model": self.model,
            "model_from_env": self.model_from_env,
            "base_url": self.base_url,
            "timeout_s": self.timeout_s,
            "max_retries": self.max_retries,
            "max_total_seconds": self.max_total_seconds,
            "response_format": "json_schema" if self.uses_strict_schema() else "json_object",
            "max_completion_tokens": self.max_completion_tokens,
            "max_input_tokens": self.max_input_tokens,
            "max_requests": self.max_requests,
            "max_segment_chars": self.max_segment_chars,
            "min_suspicious_occurrences": self.min_suspicious_occurrences,
            "contextual_ratio_threshold": self.contextual_ratio_threshold,
            "low_confidence_threshold": self.low_confidence_threshold,
            "require_local_evidence": self.require_local_evidence,
            "fallback_policy": self.fallback_policy,
            "prompt_version": self.effective_prompt_version,
        }


__all__ = ["ConfigError", "DEFAULT_BASE_URL", "GroqConfig", "PREFERRED_MODELS", "STRICT_SCHEMA_MODELS",
           "validate_base_url"]
