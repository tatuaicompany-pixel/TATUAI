from __future__ import annotations

import math
from typing import Any, Dict


class ConfidenceCalibration:
    """Calibração heurística. Status explícito: não é calibração supervisionada."""

    @staticmethod
    def calibrate(raw_confidence: float) -> Dict[str, Any]:
        raw = max(0.0, min(100.0, raw_confidence))
        calibrated = 100.0 * (1.0 - math.exp(-raw / 55.0))
        calibrated = min(100.0, max(0.0, calibrated))
        return {
            "raw_confidence": round(raw, 3),
            "normalized_confidence": round(raw / 100.0, 4),
            "calibrated_confidence": round(calibrated, 3),
            "calibration_status": "heuristic",
        }
