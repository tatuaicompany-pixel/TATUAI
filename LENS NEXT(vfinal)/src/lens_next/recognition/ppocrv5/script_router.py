"""Identificação automática de escrita por sondagem com reconhecedores (probe-ctc/1).

Não existe classificador visual de escrita pré-treinado, aberto e mantido para estas escritas (pesquisa R-002,
§8). A técnica adotada é a da lição do legado "N reconhecedores + escolha por confiança e consistência":

1. uma amostra de linhas detectadas (as maiores) é lida por cada reconhecedor candidato;
2. cada leitura recebe o escore  `confiança × fração das letras emitidas que pertencem às escritas nativas do
   reconhecedor`. Letras latinas emitidas por um reconhecedor não latino NÃO contam a favor dele (todos os
   dicionários oficiais incluem A–Z), o que impede que qualquer modelo "vença" um texto latino;
3. o escore da página é a média dos escores por linha, ponderada pela largura da linha;
4. a decisão é `identified` quando a COBERTURA (média ponderada, por linha, do melhor escore entre os
   reconhecedores da rota — principal + secundários de páginas mistas) atinge a evidência mínima do reconhecedor
   principal (`RecognizerSpec.min_evidence`) e o vencedor tem margem sobre o segundo; `ambiguous` quando a margem é
   pequena; `undetermined` quando a evidência é insuficiente (ex.: só dígitos, ou escrita sem reconhecedor
   instalado — medido: armênio, hebraico, georgiano, khmer e laosiano ficam abaixo dos limiares). Ambiguidade e indeterminação NÃO escondem o resultado: o vencedor é usado,
   a incerteza é declarada e a escolha manual fica disponível.

Decisão por linha/página, nunca por caractere isolado: letras como Т/T e Р/P têm o mesmo desenho.
Os limiares foram calibrados num conjunto sintético separado do conjunto de avaliação
(lab/ppocrv5/README.md); são heurísticos e não calibrados como probabilidade.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ...language.scripts import script_of
from .manifest import RECOGNIZERS
from .onnx_ops import RecognizedText

ROUTER_METHOD = "probe-ctc/1"
MIN_MARGIN = 0.10         # margem mínima sobre o segundo colocado
SECONDARY_LINE_SCORE = 0.75
SECONDARY_LINE_MARGIN = 0.15
MAX_SECONDARY = 2


@dataclass
class LineEvidence:
    weight: float
    readings: dict[str, RecognizedText] = field(default_factory=dict)


@dataclass(frozen=True)
class CandidateScore:
    key: str
    score: float
    lines_won: int


@dataclass(frozen=True)
class ScriptDecision:
    status: str  # identified | ambiguous | undetermined | no_text | manual
    primary: str
    secondary: tuple[str, ...]
    candidates: tuple[CandidateScore, ...]
    margin: float | None
    probe_lines: int
    informative_lines: int
    detail: str

    @property
    def route(self) -> tuple[str, ...]:
        return (self.primary, *self.secondary)


def letter_profile(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for char in text:
        script = script_of(char)
        if script is not None:
            counts[script] = counts.get(script, 0) + 1
    return counts


def line_score(key: str, reading: RecognizedText) -> float | None:
    """Escore da leitura de uma linha por um reconhecedor; None quando a leitura não tem letras."""

    profile = letter_profile(reading.text)
    total = sum(profile.values())
    if not total:
        return None
    native = sum(count for script, count in profile.items() if script in RECOGNIZERS[key].native_scripts)
    return reading.confidence * native / total


def best_reading(keys: tuple[str, ...] | list[str], readings: dict[str, RecognizedText]) -> tuple[str, float | None]:
    """Escolhe, para uma linha, o reconhecedor de maior escore (empate → ordem de `keys`)."""

    best_key, best_score = keys[0], None
    for key in keys:
        if key not in readings:
            continue
        score = line_score(key, readings[key])
        if score is not None and (best_score is None or score > best_score + 1e-9):
            best_key, best_score = key, score
    if best_score is None:  # nenhuma leitura com letras: fica a de maior confiança bruta
        present = [k for k in keys if k in readings]
        if present:
            best_key = max(present, key=lambda k: (readings[k].confidence, -keys.index(k)))
    return best_key, best_score


def decide(evidence: list[LineEvidence], keys: tuple[str, ...]) -> ScriptDecision:
    if not evidence:
        return ScriptDecision("no_text", keys[0], (), (), None, 0, 0, "Nenhuma linha de texto detectada.")
    sums = {key: 0.0 for key in keys}
    per_line: list[tuple[float, dict[str, float]]] = []
    wins = {key: 0 for key in keys}
    strong_wins: dict[str, int] = {key: 0 for key in keys}
    total_weight = 0.0
    informative = 0
    for line in evidence:
        scores = {key: line_score(key, line.readings[key]) for key in keys if key in line.readings}
        valid = {key: value for key, value in scores.items() if value is not None}
        if not valid:
            continue
        informative += 1
        total_weight += line.weight
        per_line.append((line.weight, valid))
        for key in keys:
            sums[key] += line.weight * valid.get(key, 0.0)
        ranked = sorted(valid.items(), key=lambda item: (-item[1], keys.index(item[0])))
        winner, top = ranked[0]
        wins[winner] += 1
        runner = ranked[1][1] if len(ranked) > 1 else 0.0
        if top >= SECONDARY_LINE_SCORE and top - runner >= SECONDARY_LINE_MARGIN:
            strong_wins[winner] += 1
    if not informative:
        return ScriptDecision(
            "undetermined", keys[0], (), tuple(CandidateScore(k, 0.0, 0) for k in keys), None, len(evidence), 0,
            "As linhas detectadas não contêm letras (ex.: só números ou símbolos); escrita não determinável. "
            f"Usado o reconhecedor padrão ({RECOGNIZERS[keys[0]].label}).",
        )
    page = {key: sums[key] / total_weight for key in keys}
    ranked = sorted(keys, key=lambda k: (-page[k], keys.index(k)))
    primary = ranked[0]
    margin = page[primary] - page[ranked[1]] if len(ranked) > 1 else page[primary]
    candidates = tuple(CandidateScore(k, round(page[k], 4), wins[k]) for k in ranked)
    secondary = tuple(k for k in ranked[1:] if strong_wins[k] > 0)[:MAX_SECONDARY]
    route = (primary, *secondary)
    coverage = sum(weight * max(valid.get(k, 0.0) for k in route) for weight, valid in per_line) / total_weight
    label = RECOGNIZERS[primary].label
    if coverage < RECOGNIZERS[primary].min_evidence:
        status = "undetermined"
        detail = (f"Evidência insuficiente para as escritas instaladas (melhor: {label}, cobertura "
                  f"{coverage:.2f} < {RECOGNIZERS[primary].min_evidence:.2f}). A escrita pode não ter reconhecedor "
                  f"instalado; confira o resultado ou escolha a escrita manualmente.")
    elif margin < MIN_MARGIN:
        status = "ambiguous"
        second = RECOGNIZERS[ranked[1]].label
        detail = (f"Ambíguo entre {label} ({page[primary]:.2f}) e {second} ({page[ranked[1]]:.2f}). "
                  f"Usado {label}; escolha a escrita manualmente se o texto estiver incorreto.")
    else:
        status = "identified"
        detail = f"Escrita identificada: {label} (escore {page[primary]:.2f}, margem {margin:.2f})."
    if secondary:
        detail += " Linhas em outras escritas: " + ", ".join(RECOGNIZERS[k].label for k in secondary) + "."
    return ScriptDecision(status, primary, secondary, candidates, round(margin, 4), len(evidence), informative, detail)


def manual_decision(key: str, lines: int) -> ScriptDecision:
    return ScriptDecision("manual", key, (), (), None, 0, lines,
                          f"Escrita escolhida manualmente: {RECOGNIZERS[key].label}.")
