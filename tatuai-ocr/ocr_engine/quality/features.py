from __future__ import annotations

from typing import List

from ocr_engine.core.models import VariantResult
from ocr_engine.metrics.string_metrics import StringMetrics


class TextFeatures:
    """Sinais de qualidade textuais compartilhados por consenso e scorer."""

    @staticmethod
    def structural(text: str) -> float:
        if not text:
            return 0.0
        score = 0.0
        words = text.split()
        if words:
            normal = sum(1 for w in words if 2 <= len(w) <= 20)
            score += (normal / len(words)) * 50
        space_ratio = text.count(" ") / len(text)
        if 0.05 <= space_ratio <= 0.3:
            score += 30
        elif space_ratio > 0:
            score += 15
        if len(set(text)) > 5:
            score += 20
        return min(100.0, score)

    @staticmethod
    def plausibility(text: str) -> float:
        if not text:
            return 0.0
        alpha = sum(1 for c in text if c.isalpha())
        digit = sum(1 for c in text if c.isdigit())
        space = sum(1 for c in text if c.isspace())
        punct = len(text) - alpha - digit - space
        ratio_alpha = alpha / len(text)
        ratio_punct = punct / len(text)
        words = text.split()
        if not words:
            return 20.0
        avg_word_len = sum(len(w) for w in words) / len(words)
        score = 50.0
        if 0.6 <= ratio_alpha <= 0.95:
            score += 20
        if ratio_punct < 0.15:
            score += 15
        if 3.0 <= avg_word_len <= 12.0:
            score += 15
        return min(100.0, max(0.0, score))

    @staticmethod
    def line_structure(text: str) -> float:
        lines = text.split("\n")
        if not lines:
            return 0.0
        short = sum(1 for line in lines if len(line.strip()) < 2)
        return max(0.0, 100.0 - (short / len(lines) * 50))

    @staticmethod
    def anomaly_penalty(text: str) -> float:
        penalty = 0.0
        words = text.split()
        if len(words) > 5 and len(set(words)) / len(words) < 0.3:
            penalty += 20
        strange = sum(1 for c in text if (ord(c) < 32 and c not in "\n\r\t") or 126 < ord(c) < 160)
        if strange:
            penalty += min(20, strange * 5)
        if text and sum(1 for c in text if c.isdigit()) / len(text) > 0.5:
            penalty += 15
        if words and sum(1 for w in words if len(w) == 1) / len(words) > 0.3:
            penalty += 15
        return min(50.0, penalty)

    @staticmethod
    def spatial(result: VariantResult) -> float:
        if not result.detections:
            return 0.0
        centers = [d.center for d in result.detections]
        if len(centers) < 2:
            return 100.0
        sorted_centers = sorted(centers, key=lambda c: (c[1], c[0]))
        mismatches = sum(1 for i, c in enumerate(centers) if c != sorted_centers[i])
        return max(0.0, 100.0 - (mismatches / len(centers) * 100.0))

    @staticmethod
    def pairwise_f1(best: VariantResult, results: List[VariantResult], kind: str) -> float:
        scores = []
        metric = StringMetrics.diacritic_metrics if kind == "diacritic" else StringMetrics.punctuation_metrics
        for other in results:
            if other.text:
                scores.append(metric(best.text, other.text)["f1"])
        if not scores:
            return 100.0
        return float(sum(scores) / len(scores) * 100.0)
