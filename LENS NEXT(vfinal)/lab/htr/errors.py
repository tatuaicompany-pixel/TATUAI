"""Classificação de erros a partir do alinhamento (Fase 8).

Nada aqui presume que um tipo de erro vai acontecer: todo contador parte de zero e só sobe com
ocorrência medida. As classes seguem o alinhamento de Levenshtein com backtrace de `lab/metrics.py`.
"""

from __future__ import annotations

import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from metrics import align_ops, normalize  # noqa: E402

ERRORS_VERSION = "htr-errors/1"
PUNCTUATION = set(""".,;:!?'"“”‘’«»()[]{}-–—…/\\*+=<>%&#@§º ª°""")


def _base_letter(character: str) -> str:
    """Letra sem marca combinante: 'á' → 'a'. Usado só para classificar erro, nunca para medir."""

    return "".join(c for c in unicodedata.normalize("NFD", character) if not unicodedata.combining(c))


def _has_diacritic(character: str) -> bool:
    return any(unicodedata.combining(c) for c in unicodedata.normalize("NFD", character))


@dataclass
class ErrorProfile:
    substitutions: int = 0
    deletions: int = 0
    insertions: int = 0
    accent_lost: int = 0          # 'á' lido como 'a'
    accent_added: int = 0         # 'a' lido como 'á'
    case_errors: int = 0          # mesma letra, caixa trocada
    punctuation_errors: int = 0   # substituição/remoção/inserção de pontuação
    digit_errors: int = 0         # referência era dígito
    space_errors: int = 0         # espaço removido (fusão) ou inserido (separação)
    confusions: Counter = field(default_factory=Counter)      # (ref, hyp) → contagem
    lost_characters: Counter = field(default_factory=Counter)
    invented_characters: Counter = field(default_factory=Counter)

    @property
    def total(self) -> int:
        return self.substitutions + self.deletions + self.insertions

    def as_dict(self) -> dict:
        return {
            "substitutions": self.substitutions, "deletions": self.deletions,
            "insertions": self.insertions, "accent_lost": self.accent_lost,
            "accent_added": self.accent_added, "case_errors": self.case_errors,
            "punctuation_errors": self.punctuation_errors, "digit_errors": self.digit_errors,
            "space_errors": self.space_errors,
            "top_confusions": [f"{a}→{b}:{n}" for (a, b), n in self.confusions.most_common(12)],
            "top_lost": [f"{c}:{n}" for c, n in self.lost_characters.most_common(12)],
            "top_invented": [f"{c}:{n}" for c, n in self.invented_characters.most_common(12)],
        }


def profile(reference: str, hypothesis: str, into: ErrorProfile | None = None) -> ErrorProfile:
    resultado = into or ErrorProfile()
    for operacao, origem, destino in align_ops(normalize(reference), normalize(hypothesis)):
        if operacao == "equal":
            continue
        if operacao == "sub":
            resultado.substitutions += 1
            resultado.confusions[(origem, destino)] += 1
            if origem.isspace() or destino.isspace():
                resultado.space_errors += 1
            elif _base_letter(origem) == _base_letter(destino) and origem != destino:
                if _has_diacritic(origem) and not _has_diacritic(destino):
                    resultado.accent_lost += 1
                elif _has_diacritic(destino) and not _has_diacritic(origem):
                    resultado.accent_added += 1
                else:
                    resultado.case_errors += 1
            elif origem.lower() == destino.lower():
                resultado.case_errors += 1
            if origem in PUNCTUATION or destino in PUNCTUATION:
                resultado.punctuation_errors += 1
            if origem.isdigit():
                resultado.digit_errors += 1
        elif operacao == "del":
            resultado.deletions += 1
            resultado.lost_characters[origem] += 1
            if origem.isspace():
                resultado.space_errors += 1
            if origem in PUNCTUATION:
                resultado.punctuation_errors += 1
            if origem.isdigit():
                resultado.digit_errors += 1
        else:
            resultado.insertions += 1
            resultado.invented_characters[destino] += 1
            if destino.isspace():
                resultado.space_errors += 1
            if destino in PUNCTUATION:
                resultado.punctuation_errors += 1
    return resultado


__all__ = ["ERRORS_VERSION", "ErrorProfile", "profile"]
