from __future__ import annotations

import re
from typing import Any, Dict, List

from ocr_engine.core.models import TokenInfo, VariantResult
from ocr_engine.postprocessing.normalization import TextNormalizer


class ResultParser:
    """Normaliza e estrutura o texto final. Sem extração de campos de domínio ainda."""

    EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)
    DATE = re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b")
    NUMBER = re.compile(r"\b\d+(?:[.,]\d+)?\b")
    CPF = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
    CNPJ = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
    PHONE = re.compile(r"\b(?:\+55\s?)?(?:\(?\d{2}\)?\s?)?\d{4,5}-?\d{4}\b")

    def __init__(self, normalizer: TextNormalizer):
        self.normalizer = normalizer

    def parse(self, best: VariantResult) -> Dict[str, Any]:
        text = best.text or ""
        tokens = best.tokens or self._tokenize(text, best)
        emails = self.EMAIL.findall(text)
        dates = self.DATE.findall(text)
        numbers = self.NUMBER.findall(text)
        alpha = sum(1 for c in text if c.isalpha())
        unreadable = sum(1 for c in text if not c.isprintable())
        parsing_confidence = 70.0
        if text and alpha / max(1, len(text)) >= 0.5:
            parsing_confidence += 15
        if tokens:
            parsing_confidence += 10
        if unreadable:
            parsing_confidence -= min(30, unreadable * 5)
        return {
            "normalized_text": self.normalizer.normalize(text),
            "lines": [line for line in text.splitlines() if line.strip()],
            "line_count": len(text.splitlines()) if text else 0,
            "token_count": len(tokens),
            "emails": emails,
            "dates": dates,
            "cpf": self.CPF.findall(text),
            "cnpj": self.CNPJ.findall(text),
            "phones": self.PHONE.findall(text),
            "numbers": numbers[:50],
            "unreadable_char_rate": (unreadable / len(text)) if text else 0.0,
            "mean_token_confidence": round(
                (sum(float(t.confidence) for t in tokens) / len(tokens)) if tokens else 0.0,
                4,
            ),
            "parsing_confidence": round(max(0.0, min(100.0, parsing_confidence)), 2),
        }

    def _tokenize(self, text: str, best: VariantResult) -> List[TokenInfo]:
        tokens = []
        for word in text.split():
            bbox = None
            conf = 0.0
            for det in best.detections:
                if det.text.strip() == word:
                    bbox = det.bbox
                    conf = det.confidence
                    break
            tokens.append(
                TokenInfo(
                    text=word,
                    length=len(word),
                    is_alpha=word.isalpha(),
                    is_numeric=word.isdigit(),
                    variant=best.variant,
                    confidence=conf,
                    bbox=bbox,
                )
            )
        return tokens
