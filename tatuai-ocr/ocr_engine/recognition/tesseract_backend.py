from __future__ import annotations

import os
import time
from typing import Tuple

import numpy as np

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.logging_setup import get_logger
from ocr_engine.core.models import OCRDetection
from ocr_engine.recognition.base import BackendResult, OCRBackend
from ocr_engine.recognition.tesseract_path import find_tesseract_cmd

logger = get_logger("recognition.tesseract")


class TesseractBackend(OCRBackend):
    """Experimental. pytesseract não basta: o binário precisa existir."""

    name = "tesseract"

    def __init__(self, config: EngineConfig):
        self.config = config

    def available(self) -> Tuple[bool, str]:
        cmd = self.config.tesseract_cmd or find_tesseract_cmd()
        if not cmd:
            return False, (
                "binário tesseract ausente. Instale o Tesseract-OCR e defina "
                "TESSERACT_CMD ou adicione-o ao PATH. pytesseract sozinho não executa OCR."
            )
        try:
            import pytesseract  # noqa: F401
        except ImportError:
            return False, f"binário encontrado em {cmd}, mas pytesseract não está instalado"
        return True, f"ok ({cmd})"

    def recognize(self, image: np.ndarray, variant: str = "") -> BackendResult:
        ok, reason = self.available()
        if not ok:
            return BackendResult("", 0.0, motor=self.name, available=False, error=reason)
        import pytesseract

        cmd = self.config.tesseract_cmd or find_tesseract_cmd()
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        tessdata = os.environ.get("TESSDATA_PREFIX", "").strip()
        extra = {}
        if tessdata:
            extra["prefix"] = tessdata
        langs = [self.config.tesseract_lang, "por+eng", "eng", "por"]
        last_error = None
        data = None
        start = time.time()
        for lang in dict.fromkeys([item for item in langs if item]):
            try:
                data = pytesseract.image_to_data(
                    image, lang=lang, output_type=pytesseract.Output.DICT, **extra
                )
                break
            except Exception as exc:
                last_error = exc
                logger.warning("Tesseract lang=%s falhou: %s", lang, exc)
        if data is None:
            logger.error("Tesseract falhou na variante %s: %s", variant, last_error)
            return BackendResult("", 0.0, motor=self.name, available=True, error=str(last_error))

        detections = []
        confs = []
        lines = []
        n = len(data.get("text", []))
        for i in range(n):
            text = (data["text"][i] or "").strip()
            if not text:
                continue
            try:
                conf = float(data["conf"][i])
            except (TypeError, ValueError):
                conf = -1.0
            if conf < 0:
                continue
            x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
            bbox = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
            detections.append(OCRDetection(text=text, confidence=conf / 100.0, bbox=bbox, variant=variant, index=i))
            confs.append(conf)
            lines.append(text)
        elapsed = time.time() - start
        avg = (sum(confs) / len(confs)) if confs else 0.0
        return BackendResult(
            text=" ".join(lines).strip(),
            confidence=avg,
            detections=detections,
            timed_out=elapsed > self.config.processing_timeout,
            motor=self.name,
            latency_ms=elapsed * 1000.0,
        )
