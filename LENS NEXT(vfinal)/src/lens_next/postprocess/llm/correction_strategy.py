"""Estratégia de decisão: quando consultar o LLM e quais trechos enviar.

Modos aplicados:
- `none`: nada é enviado (texto adequado, ou sem trechos de OCR elegíveis).
- `selective` (padrão): só os trechos com palavras suspeitas ou baixa confiança do OCR (janela = parágrafo, ou a
  frase em parágrafos longos), economizando tokens e latência.
- `contextual`: todos os trechos de OCR, em lotes, preservando a estrutura.

A decisão usa somente evidências locais (regras do analisador e confiança do OCR), nunca a "confiança" do LLM.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .config import GroqConfig
from .schemas import AppliedMode, RequestedMode
from .text_analyzer import TextAnalysis

STRATEGY_VERSION = "selective-first/1"
CHARS_PER_TOKEN = 3.0  # estimativa conservadora para português (o tokenizador real costuma render ~3,5–4)
PROMPT_OVERHEAD_TOKENS = 450


def estimate_tokens(text: str) -> int:
    return int(math.ceil(len(text) / CHARS_PER_TOKEN))


@dataclass
class Window:
    id: str
    segment_id: str
    start: int
    end: int
    text: str
    suspicious: list[str] = field(default_factory=list)
    low_confidence: bool = False
    confidence: float | None = None
    priority: int = 0

    @property
    def estimated_tokens(self) -> int:
        return estimate_tokens(self.text) + 30


@dataclass
class Batch:
    number: int
    windows: list[Window]

    @property
    def estimated_tokens(self) -> int:
        return PROMPT_OVERHEAD_TOKENS + sum(w.estimated_tokens for w in self.windows)


@dataclass
class CorrectionPlan:
    mode: AppliedMode
    reason: str
    batches: list[Batch]
    skipped: list[Window]

    @property
    def windows(self) -> list[Window]:
        return [w for batch in self.batches for w in batch.windows]


def decide(analysis: TextAnalysis, requested: RequestedMode, config: GroqConfig) -> tuple[AppliedMode, str]:
    report = analysis.report
    if report.eligible_segments == 0:
        return "none", "Nenhum trecho de OCR elegível (texto vazio ou somente conteúdo nativo/derivado)."
    flagged = report.suspicious_count
    low = report.low_confidence_segments
    if requested == "contextual":
        return "contextual", "Modo contextual solicitado: todos os trechos de OCR são revisados."
    has_evidence = flagged >= config.min_suspicious_occurrences or low > 0
    if requested == "selective":
        if not has_evidence:
            return "none", "Modo seletivo: nenhuma palavra suspeita nem trecho de baixa confiança; nenhuma chamada necessária."
        return "selective", f"Modo seletivo: {flagged} palavra(s) suspeita(s), {low} trecho(s) de baixa confiança."
    if not has_evidence:
        return "none", ("Análise local: nenhuma palavra suspeita e nenhum trecho de baixa confiança do OCR; "
                        "a chamada à API não é necessária.")
    if report.suspicious_ratio >= config.contextual_ratio_threshold:
        return "contextual", (f"Automático → contextual: {report.suspicious_ratio:.0%} das palavras são suspeitas "
                              f"(limiar {config.contextual_ratio_threshold:.0%}); o texto precisa de contexto completo.")
    if report.eligible_segments >= 2 and low / report.eligible_segments >= 0.5:
        return "contextual", (f"Automático → contextual: {low} de {report.eligible_segments} trechos com baixa "
                              f"confiança do OCR.")
    return "selective", (f"Automático → seletivo: {flagged} palavra(s) suspeita(s) e {low} trecho(s) de baixa "
                         f"confiança; só esses trechos são enviados.")


_SENTENCE_BREAK = re.compile(r"(?<=[.!?…;:])\s+|\n")


def _sentences(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    cursor = 0
    for match in _SENTENCE_BREAK.finditer(text):
        if match.start() > cursor:
            spans.append((cursor, match.start()))
        cursor = match.end()
    if cursor < len(text):
        spans.append((cursor, len(text)))
    return spans


def _cut(text: str, start: int, end: int, limit: int) -> list[tuple[int, int]]:
    """Corta [start, end) em pedaços de até `limit` caracteres, sempre em espaços."""

    pieces: list[tuple[int, int]] = []
    while end - start > limit:
        split = text.rfind(" ", start, start + limit)
        if split <= start:
            split = start + limit
        pieces.append((start, split))
        start = split
        while start < end and text[start] == " ":
            start += 1
    if end > start:
        pieces.append((start, end))
    return pieces


def _windows_for_segment(analysis: TextAnalysis, segment_id: str, *, selective: bool, limit: int,
                         counter: list[int]) -> list[Window]:
    segment = analysis.segment(segment_id)
    tokens = [t for t in analysis.tokens if t.segment_id == segment_id]
    flagged = [t for t in tokens if t.rules]
    if selective and not flagged:
        return []
    if len(segment.text) <= limit:
        spans = [(0, len(segment.text))]
    else:
        spans = []
        for a, b in _sentences(segment.text):
            spans.extend(_cut(segment.text, a, b, limit))
        if selective:
            spans = [(a, b) for a, b in spans
                     if any(t.start - segment.start < b and t.end - segment.start > a for t in flagged)]
        # junta frases vizinhas enquanto couberem no limite (mais contexto, menos janelas)
        merged: list[tuple[int, int]] = []
        for a, b in spans:
            if merged and b - merged[-1][0] <= limit and segment.text[merged[-1][1]:a].strip() == "":
                merged[-1] = (merged[-1][0], b)
            else:
                merged.append((a, b))
        spans = merged
    windows: list[Window] = []
    for a, b in spans:
        counter[0] += 1
        inside = [t for t in tokens if t.start - segment.start >= a and t.end - segment.start <= b]
        hints = [t.core for t in inside if t.rules and t.core]
        windows.append(Window(
            id=f"w{counter[0]}", segment_id=segment_id, start=segment.start + a, end=segment.start + b,
            text=segment.text[a:b], suspicious=list(dict.fromkeys(hints))[:20],
            low_confidence=any(t.low_confidence for t in inside), confidence=segment.confidence,
            priority=sum(len(t.local_rules) * 2 + (1 if t.low_confidence else 0) for t in inside),
        ))
    return windows


def plan_correction(analysis: TextAnalysis, mode: AppliedMode, config: GroqConfig, reason: str = "") -> CorrectionPlan:
    if mode == "none":
        return CorrectionPlan(mode="none", reason=reason, batches=[], skipped=[])
    counter = [0]
    windows: list[Window] = []
    budget_chars = max(80, int((config.max_input_tokens - PROMPT_OVERHEAD_TOKENS - 60) * CHARS_PER_TOKEN))
    limit = min(config.max_segment_chars, budget_chars) if mode == "selective" else budget_chars
    for segment in analysis.segments:
        if segment.provenance != "ocr" or not segment.text.strip():
            continue
        windows.extend(_windows_for_segment(analysis, segment.id, selective=(mode == "selective"), limit=limit,
                                            counter=counter))
    # empacota em lotes pela ordem do texto, respeitando o limite de tokens de entrada por requisição
    batches: list[Batch] = []
    for window in windows:
        if batches and batches[-1].estimated_tokens + window.estimated_tokens <= config.max_input_tokens:
            batches[-1].windows.append(window)
        else:
            batches.append(Batch(number=len(batches) + 1, windows=[window]))
    skipped: list[Window] = []
    if len(batches) > config.max_requests:
        # prioriza os lotes com mais evidência; os demais ficam registrados como não revisados
        ranked = sorted(batches, key=lambda b: (-sum(w.priority for w in b.windows), b.number))
        keep = {b.number for b in ranked[: config.max_requests]}
        skipped = [w for b in batches if b.number not in keep for w in b.windows]
        batches = [b for b in batches if b.number in keep]
        for index, batch in enumerate(batches, start=1):
            batch.number = index
    return CorrectionPlan(mode=mode, reason=reason, batches=batches, skipped=skipped)


__all__ = ["Batch", "CorrectionPlan", "STRATEGY_VERSION", "Window", "decide", "estimate_tokens", "plan_correction"]
