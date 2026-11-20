from __future__ import annotations

"""Detecção de idioma local, sem dependência nova e sem chamada de rede.

Escopo deliberado: pt, en, es. São os idiomas que o corpus e o EasyOCR
configurado (`pt`+`en`) realmente produzem. Idioma fora desse conjunto é
reportado como `unknown` em vez de ser forçado ao mais parecido.

Não é um classificador estatístico calibrado: `method` sempre informa
`heuristic-stopwords`.
"""

import re
import unicodedata
from typing import Any, Dict, List, Tuple

NAMES = {
    "pt": "Português",
    "en": "Inglês",
    "es": "Espanhol",
    "unknown": "Desconhecido",
}

# Palavras funcionais frequentes. Peso 1.
STOPWORDS: Dict[str, frozenset] = {
    "pt": frozenset(
        """a ao aos as até com como da das de do dos e em entre era essa esse esta este eu
        foi isso já mais mas me mesmo meu minha muito na nas no nos não num numa o os ou
        para pela pelo por qual quando que quem se sem ser seu sua são também te tem ter teu
        um uma vez você às é""".split()
    ),
    "en": frozenset(
        """a an and are as at be been but by can for from had has have he her his if in
        is it its of on or our that the their there they this to was we were what when which
        will with you your""".split()
    ),
    "es": frozenset(
        """al como con cuando de del donde el ella ellos en entre era ese esta este fue ha han
        hasta la las le lo los me mi mucho muy nos o para pero por porque que quien se sin sobre
        su sus también tiene todo un una y ya""".split()
    ),
}

# Marcadores praticamente exclusivos. Peso 2. Casam por palavra inteira: casar
# por substring fazia "documento" ativar o inglês "document".
MARKERS: Dict[str, frozenset] = {
    "pt": frozenset(
        """não são você está então também referente quantia mensalidade informação avaliação
        decisão atenção endereço português nome nascimento valor vencimento saldo total
        anterior atual documento pagamento cliente data assunto""".split()
    ),
    "en": frozenset(
        """the and of with document intelligence amount invoice customer name date subject
        total balance payment due""".split()
    ),
    "es": frozenset(
        """los las del muy años usted señor dirección nombre fecha importe saldo
        vencimiento cliente""".split()
    ),
}

# Sequências de caracteres típicas. Peso 1.5 por ocorrência (limitado).
CHAR_SIGNALS: Dict[str, Tuple[str, ...]] = {
    "pt": ("ção", "ções", "ão", "õe", "nh", "lh", "ç"),
    "en": ("th", "sh", "ing", "ould"),
    "es": ("ñ", "ción", "¿", "¡", "ll"),
}

WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
MIN_CHARS = 12
MIN_WORDS = 3


class LanguageDetector:
    """Pontuação por evidência lexical. Determinística e offline."""

    method = "heuristic-stopwords"
    supported = ("pt", "en", "es")

    def detect(self, text: str) -> Dict[str, Any]:
        raw = (text or "").strip()
        if len(raw) < MIN_CHARS:
            return self._unknown("texto curto demais para inferir idioma", raw)
        lowered = unicodedata.normalize("NFC", raw.lower())
        words = WORD_RE.findall(lowered)
        if len(words) < MIN_WORDS:
            return self._unknown("poucas palavras reconhecidas", raw)

        scores: Dict[str, float] = {code: 0.0 for code in self.supported}
        hits: Dict[str, List[str]] = {code: [] for code in self.supported}
        word_set = set(words)
        for code in self.supported:
            stop = STOPWORDS[code]
            for word in words:
                if word in stop:
                    scores[code] += 1.0
                    hits[code].append(word)
            for marker in MARKERS[code] & word_set:
                scores[code] += 2.0
                hits[code].append(marker)
            for signal in CHAR_SIGNALS[code]:
                occurrences = lowered.count(signal)
                if occurrences:
                    scores[code] += 1.5 * min(occurrences, 3)

        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        top_code, top_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        total = sum(scores.values())
        if top_score <= 0 or total <= 0:
            return self._unknown("nenhum marcador lexical encontrado", raw)

        share = top_score / total
        margin = (top_score - second_score) / top_score
        coverage = min(1.0, len(hits[top_code]) / max(3.0, len(words) * 0.5))
        confidence = round(max(0.0, min(1.0, 0.5 * share + 0.3 * margin + 0.2 * coverage)), 3)
        if confidence < 0.35:
            return {
                "code": "unknown",
                "name": NAMES["unknown"],
                "confidence": confidence,
                "method": self.method,
                "status": "low_confidence",
                "reason": f"melhor candidato {top_code} sem margem suficiente",
                "candidates": self._candidates(scores),
            }
        return {
            "code": top_code,
            "name": NAMES[top_code],
            "confidence": confidence,
            "method": self.method,
            "status": "ok" if confidence >= 0.6 else "probable",
            "candidates": self._candidates(scores),
        }

    def _candidates(self, scores: Dict[str, float]) -> List[Dict[str, Any]]:
        return [
            {"code": code, "name": NAMES[code], "score": round(score, 2)}
            for code, score in sorted(scores.items(), key=lambda item: item[1], reverse=True)
        ]

    def _unknown(self, reason: str, raw: str) -> Dict[str, Any]:
        return {
            "code": "unknown",
            "name": NAMES["unknown"],
            "confidence": 0.0,
            "method": self.method,
            "status": "unknown",
            "reason": reason,
            "characters": len(raw),
            "candidates": [],
        }


_DETECTOR = LanguageDetector()


def detect_language(text: str) -> Dict[str, Any]:
    """Nunca levanta exceção: falha de idioma não é falha de OCR."""
    try:
        return _DETECTOR.detect(text)
    except Exception as exc:  # pragma: no cover - proteção do pipeline
        return {
            "code": "unknown",
            "name": NAMES["unknown"],
            "confidence": 0.0,
            "method": LanguageDetector.method,
            "status": "error",
            "reason": str(exc),
            "candidates": [],
        }
