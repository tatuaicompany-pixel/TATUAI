from __future__ import annotations

import time
from typing import Tuple

import numpy as np

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.logging_setup import get_logger
from ocr_engine.core.models import OCRDetection
from ocr_engine.recognition.base import BackendResult, OCRBackend

logger = get_logger("recognition.paddle")


class PaddleOCRBackend(OCRBackend):
    """Experimental. Só entra em produção após benchmark contra EasyOCR."""

    name = "paddleocr"

    def __init__(self, config: EngineConfig):
        self.config = config
        self._ocr = None

    def available(self) -> Tuple[bool, str]:
        try:
            import paddleocr  # noqa: F401
        except ImportError:
            return False, "pacote paddleocr não instalado"
        except Exception as exc:
            return False, f"paddleocr importou com erro: {exc}"
        return True, "ok (experimental; não usado em produção sem benchmark)"

    def recognize(self, image: np.ndarray, variant: str = "") -> BackendResult:
        ok, reason = self.available()
        if not ok:
            return BackendResult("", 0.0, motor=self.name, available=False, error=reason)
        start = time.time()
        try:
            from paddleocr import PaddleOCR

            if self._ocr is None:
                self._ocr = PaddleOCR(use_angle_cls=True, lang="pt", show_log=False)
            result = self._ocr.ocr(image, cls=True)
        except Exception as exc:
            logger.exception("PaddleOCR falhou na variante %s", variant)
            return BackendResult("", 0.0, motor=self.name, available=True, error=str(exc))

        detections = []
        confs = []
        lines = []
        pages = result or []
        for page in pages:
            if not page:
                continue
            for idx, item in enumerate(page):
                if not item or len(item) < 2:
                    continue
                box, payload = item[0], item[1]
                text = payload[0] if payload else ""
                conf = float(payload[1]) if payload and len(payload) > 1 else 0.0
                if not str(text).strip():
                    continue
                lines.append(str(text).strip())
                confs.append(conf)
                detections.append(
                    OCRDetection(text=str(text), confidence=conf, bbox=box or [], variant=variant, index=idx)
                )
        elapsed = time.time() - start
        avg = (sum(confs) / len(confs) * 100.0) if confs else 0.0
        return BackendResult(
            text="\n".join(lines).strip(),
            confidence=avg,
            detections=detections,
            timed_out=elapsed > self.config.processing_timeout,
            motor=self.name,
            latency_ms=elapsed * 1000.0,
        )
