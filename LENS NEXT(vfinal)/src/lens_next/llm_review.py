"""Revisão textual por LLM sob demanda no LENS NEXT (ADR-0008).

Nunca roda dentro do pipeline de OCR. Depois do resultado pronto, o usuário pode pedir a revisão de UM documento:
1. exige `llm.enabled` nas configurações, GROQ_ENABLED≠false, chave configurada e `consent: true` no pedido;
2. monta os trechos a partir dos blocos do resultado (proveniência `ocr`, confiança por linha do motor);
3. registra a transmissão em `remote_transmissions` ANTES do primeiro envio (sem conteúdo documental);
4. grava `text.llm_corrected`, `text.llm_status`, a transformação `llm-review` e a auditoria `llm_correction`.
`text.raw`, `text.processed`, páginas, linhas e o cache do OCR não são alterados.
"""

from __future__ import annotations

import hashlib
import re
import threading
import unicodedata
from datetime import datetime, timezone
from typing import Any, Callable

from .config import SettingsStore
from .contracts import DocumentResult
from .errors import ConsentRequired, InvalidOption, LlmUnavailable
from .jobs import JobManager
from .logging_setup import get_logger
from .persistence import Store
from .postprocess.llm import ConfigError, GroqConfig, GroqTextPostProcessor, PostProcessResult, Segment, segment_text
from .postprocess.llm.correction_validator import VALIDATOR_VERSION

log = get_logger("llm_review")

MODES = ("auto", "selective", "contextual")
PRIVACY_NOTE = ("Somente o texto reconhecido deste documento é enviado à Groq (nunca a imagem ou o arquivo), e só "
                "depois do seu clique. Cada envio fica registrado em Serviços remotos.")
_SPACES = re.compile(r"[ \t ]{2,}")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _like_processed(text: str) -> str:
    """Mesma normalização do texto processado (NFC + espaços), para localizar blocos e linhas nele."""

    nfc = unicodedata.normalize("NFC", text)
    return "\n".join(_SPACES.sub(" ", line).rstrip() for line in nfc.split("\n")).strip("\n")


def build_segments(result: DocumentResult) -> list[Segment]:
    """Trechos (um por bloco) sobre `text.processed`, com confiança e trechos incertos vindos das linhas do motor."""

    text = result.text.processed
    threshold = result.metrics.uncertainty_threshold
    lines_by_id = {line.id: line for page in result.pages for run in page.engine_runs for line in run.lines}
    segments: list[Segment] = []
    cursor = 0
    for page in result.pages:
        if page.status != "ok":
            continue
        for block in page.blocks:
            normalized = _like_processed(block.text)
            if not normalized.strip():
                continue
            position = text.find(normalized, cursor)
            if position == -1:
                continue  # bloco não localizado: fica fora da revisão (nunca é alterado)
            lines = [lines_by_id[i] for i in block.line_ids if i in lines_by_id]
            weighted = [(line.confidence, len(line.text)) for line in lines if line.confidence is not None and line.text]
            total = sum(weight for _, weight in weighted)
            spans: list[tuple[int, int]] = []
            line_cursor = 0
            for line in lines:
                line_text = _like_processed(line.text).strip()
                if not line_text:
                    continue
                at = normalized.find(line_text, line_cursor)
                if at == -1:
                    continue
                if line.uncertain or (line.confidence is not None and line.confidence < threshold):
                    spans.append((at, at + len(line_text)))
                line_cursor = at + len(line_text)
            segments.append(Segment(
                id=f"s{len(segments) + 1}", text=normalized, start=position, end=position + len(normalized),
                provenance="ocr", confidence=round(sum(c * w for c, w in weighted) / total, 4) if total else None,
                low_confidence_spans=spans, source_ids=[block.id, *block.line_ids], page=page.index,
            ))
            cursor = position + len(normalized)
    if not segments and text.strip():
        return segment_text(text)
    return segments


def review_language(result: DocumentResult, candidates: list[str]) -> str | None:
    """Idioma para as regras do analisador.

    Textos curtos (ex.: uma captura pela câmera) muitas vezes ficam com idioma "indeterminado"; sem idioma, as regras
    específicas do português não se aplicam e o modo seletivo não encontra nada. Se o texto é latino (≥ 90% das
    letras), usa-se o idioma principal configurado (`language.candidates[0]`, padrão "pt").
    """

    if result.language.status == "identified" and result.language.language:
        return result.language.language
    latin = next((share.share for share in result.scripts.scripts if share.script == "Latin"), 0.0)
    return candidates[0] if candidates and latin >= 0.9 else None


def status_message(outcome: PostProcessResult) -> str:
    model = outcome.model or "Groq"
    if outcome.correction_status == "applied":
        return (f"Revisado pela Groq ({model}): {outcome.accepted} correção(ões) aceita(s) e {outcome.rejected} "
                f"rejeitada(s) pelo validador.")
    if outcome.correction_status == "no_changes":
        return f"Revisado pela Groq ({model}): nenhum erro de reconhecimento encontrado."
    if outcome.correction_status == "all_rejected":
        return (f"Revisado pela Groq ({model}): {outcome.rejected} proposta(s) rejeitada(s) pelo validador; o texto "
                f"processado foi mantido.")
    if outcome.correction_status == "not_needed":
        return f"Análise local: {outcome.status_detail} Nada foi enviado à Groq."
    return outcome.status_detail


class LlmReviewService:
    def __init__(self, *, settings: SettingsStore, jobs: JobManager, store: Store,
                 config_loader: Callable[[], GroqConfig] = GroqConfig.from_env,
                 processor_factory: Callable[[GroqConfig], GroqTextPostProcessor] = GroqTextPostProcessor):
        self._settings = settings
        self._jobs = jobs
        self._store = store
        self._loader = config_loader
        self._factory = processor_factory
        self._lock = threading.Lock()

    def _config(self) -> tuple[GroqConfig | None, str | None]:
        try:
            return self._loader(), None
        except ConfigError as exc:
            return None, str(exc)

    def status(self) -> dict[str, Any]:
        settings = self._settings.current.llm
        config, problem = self._config()
        reason: str | None = None
        if not settings.enabled:
            reason = "Revisão por LLM desligada. Ative em Configurações › Serviços remotos."
        elif problem:
            reason = f"Configuração da Groq inválida: {problem}"
        elif config is not None:
            reason = config.unavailable_reason()
        return {
            "provider": "groq",
            "setting_enabled": settings.enabled,
            "mode": settings.mode,
            "env_enabled": bool(config and config.enabled),
            "key_configured": bool(config and config.key_configured),
            "key_source": config.key_source if config else None,
            "model": config.model if config else None,
            "available": reason is None,
            "reason": reason,
            "privacy": PRIVACY_NOTE,
        }

    def review(self, job_id: str, *, mode: str | None, consent: bool,
               capture_session: str | None = None) -> dict[str, Any]:
        if consent is not True:
            raise ConsentRequired("Confirme o consentimento para enviar o texto reconhecido à Groq.")
        settings = self._settings.current.llm
        if not settings.enabled:
            raise LlmUnavailable("A revisão por LLM está desligada. Ative em Configurações › Serviços remotos.",
                                 code="llm_disabled")
        config, problem = self._config()
        if config is None:
            raise LlmUnavailable(f"Configuração da Groq inválida: {problem}", code="llm_config_invalid")
        if not config.enabled:
            raise LlmUnavailable(config.unavailable_reason() or "Revisão desativada.", code="llm_disabled")
        if not config.key_configured:
            raise LlmUnavailable(config.unavailable_reason() or "Chave ausente.", code="llm_not_configured")
        mode = mode or settings.mode
        if mode not in MODES:
            raise InvalidOption(f"Modo de revisão inválido: {mode}.", details={"allowed": list(MODES)})

        data = self._jobs.result(job_id)
        result = DocumentResult.model_validate(data)
        processed = result.text.processed
        consent_at = _now()
        consent_reference = (
            f"consentimento por sessão de captura automática {capture_session} (confirmado na interface); "
            f"configuração llm.enabled=true" if capture_session
            else f"consentimento na interface em {consent_at}; configuração llm.enabled=true")

        def before_send(info: dict[str, Any]) -> None:
            self._store.record_transmission(
                at=_now(), job_id=job_id, provider="groq",
                purpose=(f"Revisão textual por LLM — somente texto ({info['mode']}, {info['windows']} trecho(s), "
                         f"modelo {info['model']})"),
                consent_reference=consent_reference,
            )

        with self._lock:
            processor = self._factory(config)
            language = review_language(result, self._settings.current.language.candidates)
            outcome = processor.process(processed, segments=build_segments(result),
                                        language=language, mode=mode,  # type: ignore[arg-type]
                                        on_before_send=before_send)
        reviewed = any(request.status == "ok" for request in outcome.requests)
        data["text"]["llm_corrected"] = outcome.final_text if reviewed else None
        data["text"]["llm_status"] = status_message(outcome)
        data["llm_correction"] = outcome.audit(include_texts=False)
        transformations = [t for t in data.get("transformations", []) if t.get("applied_to") != "llm_corrected"]
        if reviewed:
            transformations.append({
                "id": "t-llm", "step": "llm-review",
                "version": f"{outcome.versions.get('prompt')}+{outcome.versions.get('validator', VALIDATOR_VERSION)}",
                "description": (f"Revisão textual por LLM ({outcome.model}, modo {outcome.mode_applied}); só correções "
                                f"pontuais com evidência são aceitas pelo validador local."),
                "deterministic": False, "applied_to": "llm_corrected", "changes": outcome.accepted,
                "input_sha256": _sha(processed), "output_sha256": _sha(outcome.final_text),
            })
        data["transformations"] = transformations
        self._jobs.save_result(job_id, data)
        log.info("tarefa %s: revisão llm %s (aceitas %d, rejeitadas %d)", job_id, outcome.correction_status,
                 outcome.accepted, outcome.rejected)
        return data


__all__ = ["LlmReviewService", "MODES", "PRIVACY_NOTE", "build_segments", "status_message"]
