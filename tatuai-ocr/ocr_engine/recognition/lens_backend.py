from __future__ import annotations

import time
from typing import List, Tuple

import numpy as np

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.logging_setup import get_logger
from ocr_engine.core.models import OCRDetection
from ocr_engine.recognition.base import BackendResult, OCRBackend

logger = get_logger("recognition.lens")

LENS_VARIANT = "lens_page"


class LensNextBackend(OCRBackend):
    """Motores do TATU'AI LENS NEXT: PP-OCRv5 mobile multiescrita (principal) e RapidOCR · PP-OCRv6 (reserva).

    Recebe a página inteira (BGR) — o LENS faz o próprio preparo (orientação, contraste) e não deve receber
    variantes binarizadas: medido no LENS NEXT, Otsu piorou o CER em 3,4 p.p. e CLAHE em 1,7 p.p.
    """

    name = "lens_next"

    def __init__(self, config: EngineConfig):
        self.config = config

    @staticmethod
    def _runtime():
        from ocr_engine.lens import get_runtime

        return get_runtime()

    def available(self) -> Tuple[bool, str]:
        try:
            return self._runtime().available()
        except Exception as exc:  # pragma: no cover - proteção
            return False, f"LENS NEXT indisponível: {exc}"

    def recognize(self, image: np.ndarray, variant: str = LENS_VARIANT) -> BackendResult:
        start = time.time()
        try:
            out = self._runtime().process_page(
                image,
                script_hint=self.config.lens_script_hint,
                language_candidates=self.config.lens_language_candidates,
                preprocess=self.config.lens_preprocess,
                detect_handwriting=self.config.lens_detect_handwriting,
            )
        except Exception as exc:
            logger.exception("LENS NEXT falhou na variante %s", variant)
            return BackendResult("", 0.0, motor=self.name, available=True, error=str(exc),
                                 latency_ms=(time.time() - start) * 1000.0)

        detections: List[OCRDetection] = []
        for idx, line in enumerate(out.lines):
            if not str(line.get("text", "")).strip():
                continue
            detections.append(
                OCRDetection(
                    text=line["text"],
                    confidence=float(line.get("confidence") or 0.0),
                    bbox=[[float(x), float(y)] for x, y in line.get("polygon") or []],
                    variant=variant,
                    index=idx,
                )
            )
        elapsed = time.time() - start
        return BackendResult(
            text=out.text.strip(),
            confidence=out.confidence,
            detections=detections,
            timed_out=elapsed > self.config.processing_timeout,
            motor=self.name,
            latency_ms=elapsed * 1000.0,
            extras={"lens": out.info, "blocks": out.blocks, "lines": out.lines, "rotation": out.rotation,
                    "engine_id": out.engine_id, "upright_bgr": out.upright_bgr},
        )
