"""Métricas de texto do protocolo `lnx-bench-1` (§2) — CER, WER, EM e piso de charset.

Este módulo é do LAB: a aplicação (`src/`) não o importa. Ele é o instrumento que decide se um
motor entra no LENS NEXT, então precisa estar correto antes de existir qualquer candidato medido.

Decisões que o protocolo exige e que ficam explícitas aqui:

* **Alinhamento** por distância de Levenshtein com custo unitário e backtrace. O total de edições é
  único; a divisão em S/D/I é a de **um** alinhamento ótimo. Regra de desempate declarada:
  substituição > remoção > inserção.
* **Unidade** é o ponto de código Unicode após a normalização `fiel`, que é NFC e **nada mais**:
  não remove acento, pontuação, espaço nem caixa. Normalizar além disso esconderia erro de
  fidelidade, que é exatamente o que se quer medir.
* **CER cru**: pode passar de 100%. Proibido publicar "acurácia"; se necessário, escrever `1 − CER`
  e dizer que não é probabilidade de acerto.
* **`N_ref = 0`** torna o CER indefinido (`None` + motivo). O que o motor emitiu nesses itens é
  contado à parte, como indicador de alucinação.
* **Agregado oficial `all_inputs`**: falha, rejeição ou timeout entram como hipótese vazia. É
  proibido tirar item do denominador por tamanho, formato ou falha.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, Literal, Sequence

METRIC_VERSION = "lnx-bench-1/metrics/1"
NORMALIZATION = "fiel"

Status = Literal["ok", "failed", "timeout", "rejected"]


def normalize(text: str, form: str = NORMALIZATION) -> str:
    """Normaliza para comparação.

    * `fiel` (oficial): NFC e nada mais. Acento, pontuação, caixa e espaço ficam como estão.
    * `normalizado` (secundária, sempre rotulada): NFC + sequências de espaço em branco reduzidas a
      um espaço + espaços nas pontas de cada linha removidos. **Não** remove acento, pontuação nem
      caixa: serve para separar erro de espaçamento de erro de caractere, não para melhorar número.
    """

    if form == "fiel":
        return unicodedata.normalize("NFC", text)
    if form == "normalizado":
        composto = unicodedata.normalize("NFC", text)
        linhas = [" ".join(linha.split()) for linha in composto.split("\n")]
        return "\n".join(linha for linha in linhas)
    raise ValueError(f"normalização não suportada por {METRIC_VERSION}: {form!r}")


@dataclass(frozen=True)
class EditCounts:
    substitutions: int
    deletions: int
    insertions: int

    @property
    def total(self) -> int:
        return self.substitutions + self.deletions + self.insertions


def align(reference: Sequence[str], hypothesis: Sequence[str]) -> EditCounts:
    """Levenshtein com backtrace. Desempate: substituição > remoção > inserção."""

    rows, cols = len(reference), len(hypothesis)
    distance = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(1, rows + 1):
        distance[i][0] = i
    for j in range(1, cols + 1):
        distance[0][j] = j
    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            cost = 0 if reference[i - 1] == hypothesis[j - 1] else 1
            distance[i][j] = min(distance[i - 1][j - 1] + cost,  # substituição/acerto
                                 distance[i - 1][j] + 1,          # remoção
                                 distance[i][j - 1] + 1)          # inserção
    substitutions = deletions = insertions = 0
    i, j = rows, cols
    while i > 0 or j > 0:
        if i > 0 and j > 0:
            cost = 0 if reference[i - 1] == hypothesis[j - 1] else 1
            if distance[i][j] == distance[i - 1][j - 1] + cost:
                substitutions += cost
                i, j = i - 1, j - 1
                continue
        if i > 0 and distance[i][j] == distance[i - 1][j] + 1:
            deletions += 1
            i -= 1
            continue
        insertions += 1
        j -= 1
    return EditCounts(substitutions, deletions, insertions)


def align_ops(reference: Sequence[str], hypothesis: Sequence[str]) -> list[tuple[str, str | None, str | None]]:
    """Mesmo alinhamento de `align`, devolvendo as operações: (op, ref, hyp).

    `op` ∈ {"equal", "sub", "del", "ins"}. Usado pela análise de erros; a contagem resultante é
    idêntica à de `align`, o que é verificado por teste.
    """

    rows, cols = len(reference), len(hypothesis)
    distance = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(1, rows + 1):
        distance[i][0] = i
    for j in range(1, cols + 1):
        distance[0][j] = j
    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            cost = 0 if reference[i - 1] == hypothesis[j - 1] else 1
            distance[i][j] = min(distance[i - 1][j - 1] + cost, distance[i - 1][j] + 1,
                                 distance[i][j - 1] + 1)
    operacoes: list[tuple[str, str | None, str | None]] = []
    i, j = rows, cols
    while i > 0 or j > 0:
        if i > 0 and j > 0:
            cost = 0 if reference[i - 1] == hypothesis[j - 1] else 1
            if distance[i][j] == distance[i - 1][j - 1] + cost:
                operacoes.append(("equal" if cost == 0 else "sub", reference[i - 1], hypothesis[j - 1]))
                i, j = i - 1, j - 1
                continue
        if i > 0 and distance[i][j] == distance[i - 1][j] + 1:
            operacoes.append(("del", reference[i - 1], None))
            i -= 1
            continue
        operacoes.append(("ins", None, hypothesis[j - 1]))
        j -= 1
    operacoes.reverse()
    return operacoes


def words(text: str) -> list[str]:
    """Tokens separados por espaço, com a pontuação colada ao token (§2.3, intencional)."""

    return text.split()


@dataclass
class ItemResult:
    """Medida de um item (linha ou região) contra sua referência."""

    item_id: str
    reference: str
    hypothesis: str
    status: Status = "ok"
    form: str = NORMALIZATION
    chars: EditCounts = field(init=False)
    ref_chars: int = field(init=False)
    hyp_chars: int = field(init=False)
    matches: int = field(init=False)
    precision: float | None = field(init=False)
    recall: float | None = field(init=False)
    f1: float | None = field(init=False)
    word_edits: EditCounts = field(init=False)
    ref_words: int = field(init=False)
    exact_match: bool = field(init=False)

    def __post_init__(self) -> None:
        reference = normalize(self.reference, self.form)
        # all_inputs: item que falhou entra como hipótese vazia, nunca sai do denominador.
        hypothesis = normalize(self.hypothesis, self.form) if self.status == "ok" else ""
        self.ref_chars = len(reference)
        self.hyp_chars = len(hypothesis)
        self.chars = align(reference, hypothesis)
        # Acertos alinhados: tudo o que não é substituição nem remoção da referência.
        self.matches = max(0, self.ref_chars - self.chars.substitutions - self.chars.deletions)
        self.precision = None if self.hyp_chars == 0 else self.matches / self.hyp_chars
        self.recall = None if self.ref_chars == 0 else self.matches / self.ref_chars
        if self.precision is None or self.recall is None or (self.precision + self.recall) == 0:
            self.f1 = None if self.precision is None or self.recall is None else 0.0
        else:
            self.f1 = 2 * self.precision * self.recall / (self.precision + self.recall)
        reference_words, hypothesis_words = words(reference), words(hypothesis)
        self.ref_words = len(reference_words)
        self.word_edits = align(reference_words, hypothesis_words)
        self.exact_match = reference == hypothesis

    @property
    def cer(self) -> float | None:
        """CER do item. `None` quando a referência é vazia (indefinido, §2.2)."""

        return None if self.ref_chars == 0 else self.chars.total / self.ref_chars

    @property
    def wer(self) -> float | None:
        return None if self.ref_words == 0 else self.word_edits.total / self.ref_words

    @property
    def hyp_chars_on_empty_reference(self) -> int:
        """Caracteres emitidos onde não há referência: indicador de alucinação (§2.2)."""

        return self.chars.insertions if self.ref_chars == 0 else 0


@dataclass
class Aggregate:
    metric_version: str
    normalization: str
    scope: str
    items: int
    items_by_status: dict[str, int]
    cer_micro: float | None
    cer_macro: float | None
    wer_micro: float | None
    exact_match_rate: float | None
    char_edits: EditCounts
    word_edits: EditCounts
    ref_chars: int
    ref_words: int
    items_without_reference: int
    hyp_chars_on_empty_reference: int
    undefined_cer_reason: str | None = None
    hyp_chars: int = 0
    matches: int = 0
    precision_micro: float | None = None
    recall_micro: float | None = None
    f1_micro: float | None = None


def aggregate(results: Iterable[ItemResult], *, scope: str = "all_inputs") -> Aggregate:
    """Agrega itens. `all_inputs` é o número oficial; `successful` filtra antes de chamar."""

    results = list(results)
    by_status: dict[str, int] = {}
    for item in results:
        by_status[item.status] = by_status.get(item.status, 0) + 1

    subs = sum(r.chars.substitutions for r in results)
    dels = sum(r.chars.deletions for r in results)
    ins = sum(r.chars.insertions for r in results)
    w_subs = sum(r.word_edits.substitutions for r in results)
    w_dels = sum(r.word_edits.deletions for r in results)
    w_ins = sum(r.word_edits.insertions for r in results)
    ref_chars = sum(r.ref_chars for r in results)
    ref_words = sum(r.ref_words for r in results)
    hyp_chars = sum(r.hyp_chars for r in results)
    matches = sum(r.matches for r in results)
    defined = [r.cer for r in results if r.cer is not None]
    sem_referencia = sum(1 for r in results if r.ref_chars == 0)

    precisao = None if hyp_chars == 0 else matches / hyp_chars
    revocacao = None if ref_chars == 0 else matches / ref_chars
    f1 = (None if precisao is None or revocacao is None or (precisao + revocacao) == 0
          else 2 * precisao * revocacao / (precisao + revocacao))

    return Aggregate(
        metric_version=METRIC_VERSION,
        normalization=NORMALIZATION,
        scope=scope,
        items=len(results),
        items_by_status=by_status,
        cer_micro=None if ref_chars == 0 else (subs + dels + ins) / ref_chars,
        cer_macro=None if not defined else sum(defined) / len(defined),
        wer_micro=None if ref_words == 0 else (w_subs + w_dels + w_ins) / ref_words,
        exact_match_rate=None if not results else sum(r.exact_match for r in results) / len(results),
        char_edits=EditCounts(subs, dels, ins),
        word_edits=EditCounts(w_subs, w_dels, w_ins),
        ref_chars=ref_chars,
        ref_words=ref_words,
        items_without_reference=sem_referencia,
        hyp_chars_on_empty_reference=sum(r.hyp_chars_on_empty_reference for r in results),
        undefined_cer_reason=None if ref_chars else "nenhuma referência tem caracteres",
        hyp_chars=hyp_chars,
        matches=matches,
        precision_micro=precisao,
        recall_micro=revocacao,
        f1_micro=f1,
    )


def charset_floor(references: Iterable[str], charset: Iterable[str]) -> tuple[float | None, dict[str, int]]:
    """Piso de CER imposto pelo vocabulário do reconhecedor (§2.7).

    Caractere que não está no charset do motor jamais poderá ser acertado. Devolve o piso e a
    contagem por caractere ausente. Um motor cujo piso supere o CER da produção é eliminado
    **antes** de rodar.
    """

    vocabulary = set(charset)
    faltantes: dict[str, int] = {}
    total = 0
    for reference in references:
        for character in normalize(reference):
            total += 1
            if character not in vocabulary:
                faltantes[character] = faltantes.get(character, 0) + 1
    if total == 0:
        return None, faltantes
    return sum(faltantes.values()) / total, faltantes


def percentile(values: Sequence[float], fraction: float) -> float | None:
    """Percentil por interpolação linear; ``None`` para sequência vazia."""

    if not values:
        return None
    ordenados = sorted(values)
    if len(ordenados) == 1:
        return ordenados[0]
    posicao = (len(ordenados) - 1) * min(max(fraction, 0.0), 1.0)
    inferior = int(posicao)
    superior = min(inferior + 1, len(ordenados) - 1)
    peso = posicao - inferior
    return ordenados[inferior] * (1 - peso) + ordenados[superior] * peso


def bootstrap_ratio(numerators: Sequence[float], denominators: Sequence[float], *,
                    n_boot: int = 1000, seed: int = 7,
                    alpha: float = 0.05) -> dict[str, float | int | None]:
    """IC percentílico por reamostragem de **itens** para uma razão agregada.

    Com 30 imagens isto é evidência exploratória: o intervalo descreve a variabilidade do corpus,
    não uma garantia de superioridade estatística. O ponto é sempre recalculado dos dados.
    """

    import random

    if len(numerators) != len(denominators):
        raise ValueError("numeradores e denominadores com tamanhos diferentes")
    if not numerators:
        return {"point": None, "low": None, "high": None, "n_boot": 0}
    total_num = sum(numerators)
    total_den = sum(denominators)
    point = None if total_den == 0 else total_num / total_den
    rng = random.Random(seed)
    amostras: list[float] = []
    indices = range(len(numerators))
    for _ in range(max(1, n_boot)):
        sorteio = [rng.choice(indices) for _ in indices]
        num = sum(numerators[i] for i in sorteio)
        den = sum(denominators[i] for i in sorteio)
        if den:
            amostras.append(num / den)
    return {
        "point": point,
        "low": percentile(amostras, alpha / 2),
        "high": percentile(amostras, 1 - alpha / 2),
        "n_boot": len(amostras),
    }


def bootstrap_mean(values: Sequence[float], *, n_boot: int = 1000, seed: int = 7,
                   alpha: float = 0.05) -> dict[str, float | int | None]:
    """IC percentílico para uma média (usado em Exact Match por item)."""

    import random

    if not values:
        return {"point": None, "low": None, "high": None, "n_boot": 0}
    rng = random.Random(seed)
    amostras = []
    for _ in range(max(1, n_boot)):
        sorteio = [rng.choice(values) for _ in values]
        amostras.append(sum(sorteio) / len(sorteio))
    return {"point": sum(values) / len(values), "low": percentile(amostras, alpha / 2),
            "high": percentile(amostras, 1 - alpha / 2), "n_boot": len(amostras)}


__all__ = ["Aggregate", "EditCounts", "ItemResult", "METRIC_VERSION", "NORMALIZATION", "aggregate",
           "align", "align_ops", "bootstrap_mean", "bootstrap_ratio", "charset_floor", "normalize",
           "percentile", "words"]
