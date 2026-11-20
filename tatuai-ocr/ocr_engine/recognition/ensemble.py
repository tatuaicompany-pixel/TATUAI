from __future__ import annotations

from typing import List, Optional, Tuple

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.models import VariantResult
from ocr_engine.metrics.string_metrics import StringMetrics
from ocr_engine.recognition.base import BackendResult


class EnsembleSelector:
    """Compara candidatos de motores diferentes. Não assume que mais motores = melhor."""

    def __init__(self, config: EngineConfig):
        self.config = config

    def pick(
        self,
        primary: VariantResult,
        secondary: Optional[BackendResult],
        quality_score: float,
    ) -> Tuple[VariantResult, dict]:
        if secondary is None or not secondary.text or secondary.error:
            return primary, {"decision": "primary_only", "reason": "secondary_unavailable_or_empty"}
        threshold = self.config.secondary_quality_threshold
        if quality_score >= threshold and primary.text:
            return primary, {
                "decision": "keep_primary",
                "reason": "quality_above_threshold",
                "quality_score": quality_score,
                "threshold": threshold,
            }
        sim = StringMetrics.similarity(primary.text, secondary.text)
        # Se discordam muito e a qualidade primária é baixa, preferir o texto mais longo e plausível.
        if sim >= self.config.similarity_threshold:
            return primary, {"decision": "keep_primary", "reason": "high_agreement", "similarity": round(sim, 3)}
        if len(secondary.text) > len(primary.text) * 1.2 and quality_score < threshold:
            merged = VariantResult(
                text=secondary.text,
                confidence=secondary.confidence,
                variant=primary.variant,
                detections=secondary.detections,
            )
            merged.motor = secondary.motor
            return merged, {
                "decision": "use_secondary",
                "reason": "low_primary_quality_and_longer_secondary",
                "similarity": round(sim, 3),
                "secondary_motor": secondary.motor,
            }
        return primary, {
            "decision": "keep_primary",
            "reason": "no_measured_advantage",
            "similarity": round(sim, 3),
        }
