"""GroqTextPostProcessor: camada inteligente de pós-processamento textual, POSTERIOR ao OCR.

Fluxo: transcrição original (imutável) → análise local de qualidade → decisão (nenhum / seletivo / contextual) →
revisão pela Groq só quando necessário → validação independente de cada proposta → reconstrução textual → saída.

Garantias:
- `raw_text` nunca é alterado; `corrected_text` e `final_text` são campos separados.
- Só trechos de proveniência `ocr` são enviados e corrigidos; `native` e `derived` ficam intactos.
- Se a API estiver indisponível (rede, autenticação, limite, prazo), o texto original é entregue (fallback) e o
  motivo é registrado — o pipeline nunca é interrompido, salvo `GROQ_FALLBACK=error`.
- Logs técnicos registram só contagens, tempos, modelo e códigos de erro; nunca texto nem a chave.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import unicodedata
from datetime import datetime, timezone
from typing import Any, Callable

from pydantic import ValidationError

from .config import PREFERRED_MODELS, GroqConfig
from .correction_strategy import STRATEGY_VERSION, Batch, Window, decide, plan_correction
from .correction_validator import VALIDATOR_VERSION, CorrectionValidator, global_integrity
from .groq_client import (
    ChatResult,
    GroqAuthError,
    GroqClient,
    GroqError,
    GroqModelNotFoundError,
    GroqNotConfiguredError,
    GroqRateLimitError,
    GroqResponseError,
    GroqUnavailableError,
    Transport,
)
from .prompts import build_messages
from .schemas import (
    RESULT_SCHEMA,
    CorrectionRecord,
    LlmProposal,
    PostProcessResult,
    RequestRecord,
    RequestedMode,
    Segment,
    UsageReport,
    response_json_schema,
)
from .text_analyzer import ANALYZER_VERSION, TextAnalysis, analyze_text

log = logging.getLogger("lens_next.postprocess.llm")

BeforeSend = Callable[[dict[str, Any]], None]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _response_format(config: GroqConfig, model: str) -> dict[str, Any]:
    if config.uses_strict_schema(model):
        return {"type": "json_schema",
                "json_schema": {"name": "ocr_corrections", "strict": True, "schema": response_json_schema()}}
    return {"type": "json_object"}


def _parse_content(content: str) -> list[Any]:
    text = content.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    try:
        data = json.loads(text)
    except ValueError:
        raise GroqResponseError("O LLM não devolveu JSON válido.") from None
    if not isinstance(data, dict) or not isinstance(data.get("corrections"), list):
        raise GroqResponseError("O JSON do LLM não segue o esquema {\"corrections\": [...]}.")
    return data["corrections"]


class GroqTextPostProcessor:
    """Revisor textual pós-OCR com a API Groq (modular: o cliente é substituível por outro provedor)."""

    def __init__(self, config: GroqConfig | None = None, *, client: GroqClient | None = None,
                 transport: Transport | None = None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self._config = config or GroqConfig.from_env()
        self._client = client
        self._transport = transport
        self._sleep = sleep
        self._clock = clock

    @property
    def config(self) -> GroqConfig:
        return self._config

    def client(self) -> GroqClient:
        if self._client is None:
            self._client = GroqClient(self._config, transport=self._transport, sleep=self._sleep, clock=self._clock)
        return self._client

    # ------------------------------------------------------------------------------------------
    def analyze(self, text: str, *, segments: list[Segment] | None = None, language: str | None = None,
                mode: RequestedMode = "auto") -> TextAnalysis:
        """Somente análise local (sem rede): palavras suspeitas, conteúdo protegido e a decisão de modo."""

        analysis = analyze_text(text, segments=segments, language=language,
                                low_confidence_threshold=self._config.low_confidence_threshold)
        applied, reason = decide(analysis, mode, self._config)
        analysis.report.decision = applied
        analysis.report.decision_reason = reason
        if applied != "none":
            plan = plan_correction(analysis, applied, self._config, reason)
            analysis.report.segments_selected = list(dict.fromkeys(w.segment_id for w in plan.windows))
        return analysis

    def process(self, text: str, *, segments: list[Segment] | None = None, language: str | None = None,
                mode: RequestedMode = "auto", on_before_send: BeforeSend | None = None) -> PostProcessResult:
        config = self._config
        started_at = _now()
        t0 = self._clock()
        raw_text = text  # imutável: nada abaixo escreve nesta variável
        analysis = self.analyze(raw_text, segments=segments, language=language, mode=mode)
        applied = analysis.report.decision
        reason = analysis.report.decision_reason
        prompt_version = config.effective_prompt_version
        versions = {"schema": RESULT_SCHEMA, "analyzer": ANALYZER_VERSION, "strategy": STRATEGY_VERSION,
                    "validator": VALIDATOR_VERSION, "prompt": prompt_version}

        def finish(status: str, detail: str, *, records: list[CorrectionRecord] | None = None,
                   corrected: str | None = None, requests: list[RequestRecord] | None = None,
                   sent: list[str] | None = None, skipped: list[str] | None = None, errors: list[str] | None = None,
                   model: str | None = None, usage: UsageReport | None = None, mode_applied: str = applied) -> PostProcessResult:
            records = records or []
            accepted = sum(1 for r in records if r.status == "accepted")
            applied_ok = corrected is not None and accepted > 0
            final = corrected if applied_ok else raw_text
            result = PostProcessResult(
                raw_text=raw_text, corrected_text=corrected if applied_ok else None, final_text=final,
                correction_applied=applied_ok, correction_details=records,
                correction_engine=f"groq:{model}" if model and requests else "none",
                correction_status=status,  # type: ignore[arg-type]
                status_detail=detail, mode_requested=mode, mode_applied=mode_applied,  # type: ignore[arg-type]
                model=model if requests else None, analysis=analysis.report, usage=usage or UsageReport(),
                requests=requests or [], windows_sent=sent or [], windows_skipped=skipped or [],
                accepted=accepted, rejected=len(records) - accepted, started_at=started_at, completed_at=_now(),
                raw_sha256=_sha(raw_text), final_sha256=_sha(final), versions=versions, errors=errors or [],
            )
            log.info("revisão llm: status=%s modo=%s/%s janelas=%d aceitas=%d rejeitadas=%d requisições=%d "
                     "tokens=%d latência=%.0fms modelo=%s", status, mode, result.mode_applied, len(result.windows_sent),
                     result.accepted, result.rejected, result.usage.requests, result.usage.total_tokens,
                     (self._clock() - t0) * 1000, result.model or "-")
            return result

        if not config.enabled:
            analysis.report.decision = "none"
            return finish("disabled", config.unavailable_reason() or "Revisão desativada.", mode_applied="none")
        if applied == "none":
            return finish("not_needed", reason)
        if not config.key_configured:
            if config.fallback_policy == "error":
                raise GroqNotConfiguredError(config.unavailable_reason() or "Chave ausente.")
            return finish("not_configured", (config.unavailable_reason() or "Chave ausente.") +
                          " O texto original foi mantido.")

        plan = plan_correction(analysis, applied, config, reason)
        client = self.client()
        validator = CorrectionValidator(analysis, config)
        deadline = self._clock() + config.max_total_seconds
        model = config.model
        model_switch_tried = False
        records: list[CorrectionRecord] = []
        requests: list[RequestRecord] = []
        usage = UsageReport()
        errors: list[str] = []
        edits: list[tuple[int, int, str]] = []
        sent: list[str] = []
        fatal: GroqError | None = None
        notified = False

        def chat(batch: Batch) -> ChatResult:
            return client.chat(build_messages(batch, language=language, mode=applied, prompt_version=prompt_version),
                               model=model,
                               response_format=_response_format(config, model), deadline=deadline)

        for batch in plan.batches:
            record = RequestRecord(batch=batch.number, windows=[w.id for w in batch.windows], model=model,
                                   status="ok", estimated_input_tokens=batch.estimated_tokens)
            if fatal is not None:
                record.status = "skipped"
                record.error_code = fatal.code
                requests.append(record)
                continue
            if not notified and on_before_send is not None:
                # registro de transmissão ANTES do primeiro envio (consentimento/auditoria do chamador)
                on_before_send({"provider": "groq", "model": model, "mode": applied,
                                "windows": len(plan.windows), "batches": len(plan.batches)})
                notified = True
            sent.extend(w.id for w in batch.windows)
            try:
                try:
                    result = chat(batch)
                except GroqModelNotFoundError:
                    # o modelo configurado pode ter sido descontinuado: consulta /models e usa o próximo preferido
                    if model_switch_tried:
                        raise
                    model_switch_tried = True
                    available = client.list_models(deadline=deadline)
                    candidates = [m for m in PREFERRED_MODELS if m in available and m != model]
                    if not candidates:
                        raise
                    errors.append(f"Modelo {model} indisponível; usando {candidates[0]} (consulta a /models).")
                    model = candidates[0]
                    record.model = model
                    result = chat(batch)
            except (GroqAuthError, GroqNotConfiguredError, GroqUnavailableError, GroqRateLimitError,
                    GroqModelNotFoundError) as exc:
                fatal = exc
                record.status = "error"
                record.error_code = exc.code
                record.attempts = client.last_attempts
                errors.append(exc.message)
                requests.append(record)
                continue
            except GroqError as exc:  # requisição inválida ou resposta inválida: só este lote é perdido
                record.status = "invalid_response" if isinstance(exc, GroqResponseError) else "error"
                record.error_code = exc.code
                record.attempts = client.last_attempts
                errors.append(exc.message)
                requests.append(record)
                continue
            record.attempts = result.attempts
            record.latency_ms = round(result.latency_ms, 1)
            record.request_id = result.request_id
            record.prompt_tokens = result.usage.get("prompt_tokens")
            record.completion_tokens = result.usage.get("completion_tokens")
            record.total_tokens = result.usage.get("total_tokens")
            usage.requests += 1
            usage.attempts += result.attempts
            usage.prompt_tokens += int(record.prompt_tokens or 0)
            usage.completion_tokens += int(record.completion_tokens or 0)
            usage.total_tokens += int(record.total_tokens or 0)
            usage.latency_ms_total = round(usage.latency_ms_total + result.latency_ms, 1)
            try:
                items = _parse_content(result.content)
            except GroqResponseError as exc:
                record.status = "invalid_response"
                record.error_code = exc.code
                errors.append(exc.message)
                requests.append(record)
                continue
            record.proposals = len(items)
            requests.append(record)
            windows = {w.id: w for w in batch.windows}
            for item in items:
                records.append(self._judge(item, windows, validator, edits, model, len(records) + 1))

        if config.price_input_per_mtok is not None and config.price_output_per_mtok is not None:
            usage.estimated_cost_usd = round(usage.prompt_tokens / 1e6 * config.price_input_per_mtok +
                                             usage.completion_tokens / 1e6 * config.price_output_per_mtok, 6)
            usage.cost_basis = (f"Estimativa com {config.price_input_per_mtok} US$/M tokens de entrada e "
                                f"{config.price_output_per_mtok} US$/M de saída (configurados).")
        skipped = [w.id for w in plan.skipped] + [wid for r in requests if r.status == "skipped" for wid in r.windows]
        ok_requests = [r for r in requests if r.status == "ok"]

        if not ok_requests:
            if fatal is not None and config.fallback_policy == "error":
                raise fatal
            message = fatal.message if fatal is not None else (errors[-1] if errors else "Nenhuma resposta válida.")
            return finish("unavailable", f"{message} O texto original do OCR foi mantido.", records=records,
                          requests=requests, sent=sent, skipped=skipped, errors=errors, model=model, usage=usage)

        corrected: str | None = None
        if edits:
            corrected = raw_text
            for a, b, replacement in sorted(edits, key=lambda e: e[0], reverse=True):
                corrected = corrected[:a] + replacement + corrected[b:]
            accepted_count = sum(1 for r in records if r.status == "accepted")
            problem = global_integrity(raw_text, corrected, accepted_count, analysis)
            if problem:
                for item in records:
                    if item.status == "accepted":
                        item.status = "rejected"
                        item.spans = []
                        item.rejection_code = "global_integrity_failed"
                        item.rejection_reason = f"Verificação final falhou: {problem} Todas as correções foram descartadas."
                errors.append(f"Verificação final de integridade: {problem}")
                corrected = None
        accepted = sum(1 for r in records if r.status == "accepted")
        incomplete = bool(skipped) or len(ok_requests) < len(requests)
        if incomplete:
            status = "partial"
            detail = (f"Revisão parcial: {len(ok_requests)} de {len(requests)} lote(s) revisado(s)"
                      + (f"; {len(plan.skipped)} trecho(s) acima do limite de requisições não enviado(s)"
                         if plan.skipped else "")
                      + f"; {accepted} correção(ões) aceita(s). Trechos não revisados mantêm o texto original.")
        elif accepted:
            status = "applied"
            detail = f"{accepted} correção(ões) aceita(s) e {len(records) - accepted} rejeitada(s) pelo validador."
        elif records:
            status = "all_rejected"
            detail = (f"O LLM propôs {len(records)} alteração(ões); todas foram rejeitadas pelo validador por falta "
                      f"de evidência. O texto original foi mantido.")
        else:
            status = "no_changes"
            detail = "O LLM revisou os trechos e não encontrou erros de reconhecimento."
        return finish(status, detail, records=records, corrected=corrected, requests=requests, sent=sent,
                      skipped=skipped, errors=errors, model=model, usage=usage)

    # ------------------------------------------------------------------------------------------
    def _judge(self, item: Any, windows: dict[str, Window], validator: CorrectionValidator,
               edits: list[tuple[int, int, str]], model: str, number: int) -> CorrectionRecord:
        at = _now()
        base = {"id": f"c{number}", "engine": "groq", "model": model, "at": at, "provenance": "ocr"}
        try:
            proposal = LlmProposal.model_validate(item)
        except ValidationError:
            data = item if isinstance(item, dict) else {}
            return CorrectionRecord(**base, segment_id="?", window_id=str(data.get("segment_id", "?"))[:40],
                                    original=str(data.get("original", ""))[:200],
                                    corrected=str(data.get("corrected", ""))[:200], type=str(data.get("type", "?"))[:40],
                                    reason=str(data.get("reason", ""))[:400], status="rejected",
                                    rejection_code="invalid_schema",
                                    rejection_reason="Proposta fora do esquema JSON exigido.")
        window = windows.get(proposal.segment_id)
        if window is None:
            return CorrectionRecord(**base, segment_id="?", window_id=proposal.segment_id[:40],
                                    original=proposal.original, corrected=proposal.corrected, type=proposal.type,
                                    reason=proposal.reason, status="rejected", rejection_code="unknown_segment",
                                    rejection_reason="Identificador de trecho inexistente neste lote.")
        verdict = validator.validate(proposal, window)
        record = CorrectionRecord(**base, segment_id=window.segment_id, window_id=window.id,
                                  original=proposal.original, corrected=proposal.corrected, type=proposal.type,
                                  reason=proposal.reason, status="accepted" if verdict.accepted else "rejected",
                                  rejection_code=verdict.code, rejection_reason=verdict.reason,
                                  edit_class=verdict.edit_class, evidence=verdict.evidence,
                                  occurrences=len(verdict.spans))
        if verdict.accepted:
            record.start, record.end = verdict.spans[0]
            record.spans = list(verdict.spans)
            replacement = unicodedata.normalize("NFC", proposal.corrected)
            for a, b in verdict.spans:
                edits.append((a, b, replacement))
        return record


__all__ = ["GroqTextPostProcessor"]
