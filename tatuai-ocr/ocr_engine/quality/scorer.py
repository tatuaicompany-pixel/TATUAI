from __future__ import annotations

from typing import Dict, List

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.models import VariantResult
from ocr_engine.metrics.string_metrics import StringMetrics
from ocr_engine.quality.features import TextFeatures


class QualityScorer:
    def __init__(self, config: EngineConfig):
        self.config = config
        total = sum(config.quality_weights.values())
        if total <= 0:
            n = max(1, len(config.quality_weights))
            self.weights = {k: 1.0 / n for k in config.quality_weights}
        else:
            self.weights = {k: v / total for k, v in config.quality_weights.items()}

    def evaluate(self, best: VariantResult, all_results: List[VariantResult]) -> Dict[str, float]:
        if not best.text:
            scores = {k: 0.0 for k in self.weights}
            scores["final_score"] = 0.0
            scores["levenshtein_agreement"] = 0.0
            return scores
        scores = {
            "engine_confidence": best.confidence,
            "consensus": self._consensus(best, all_results),
            "stability": self._stability(best, all_results),
            "structural": TextFeatures.structural(best.text),
            "completeness": self._completeness(best, all_results),
            "plausibility": TextFeatures.plausibility(best.text),
            "diacritic_preservation": TextFeatures.pairwise_f1(best, all_results, "diacritic"),
            "punctuation_preservation": TextFeatures.pairwise_f1(best, all_results, "punctuation"),
            "spatial_consistency": TextFeatures.spatial(best),
            "line_structure": TextFeatures.line_structure(best.text),
        }
        final = sum(scores.get(k, 0.0) * self.weights.get(k, 0.0) for k in self.weights)
        final = max(0.0, min(100.0, final - TextFeatures.anomaly_penalty(best.text)))
        scores["final_score"] = round(final, 2)
        others = [r for r in all_results if r is not best and r.text]
        if others:
            mean_cer = sum(float(StringMetrics.evaluate_pair(best.text, r.text)["cer"]) for r in others) / len(others)
            scores["levenshtein_agreement"] = round(max(0.0, (1.0 - mean_cer) * 100.0), 2)
        else:
            scores["levenshtein_agreement"] = 50.0 if best.text else 0.0
        for key in list(scores):
            if key != "final_score":
                scores[key] = round(scores[key], 2)
        return scores

    def _consensus(self, best: VariantResult, results: List[VariantResult]) -> float:
        others = [r for r in results if r is not best and r.text]
        if not others:
            return 50.0
        sims = [StringMetrics.similarity(best.text, r.text) for r in others]
        return float(sum(sims) / len(sims) * 100.0)

    def _stability(self, best: VariantResult, results: List[VariantResult]) -> float:
        others = [r for r in results if r is not best and r.text]
        if not others:
            return 50.0
        threshold = self.config.similarity_threshold
        stable = sum(1 for r in others if StringMetrics.similarity(best.text, r.text) >= threshold)
        return (stable / len(others)) * 100.0

    def _completeness(self, best: VariantResult, results: List[VariantResult]) -> float:
        max_len = max((len(r.text) for r in results if r.text), default=1)
        length_score = (len(best.text) / max_len * 60) if max_len else 0
        max_det = max((len(r.detections) for r in results if r.detections), default=1)
        det_score = (len(best.detections) / max_det * 40) if max_det else 0
        return min(100.0, length_score + det_score)
