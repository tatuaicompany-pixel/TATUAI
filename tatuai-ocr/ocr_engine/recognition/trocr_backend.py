from __future__ import annotations

import time
from typing import Tuple

import numpy as np

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.logging_setup import get_logger
from ocr_engine.recognition.base import BackendResult, OCRBackend

logger = get_logger("recognition.trocr")


class TrOCRBackend(OCRBackend):
    """Experimental e pesado. Não carrega o modelo só para sondar disponibilidade."""

    name = "trocr"
    MODEL_ID = "microsoft/trocr-base-printed"

    def __init__(self, config: EngineConfig):
        self.config = config
        self._processor = None
        self._model = None

    def available(self) -> Tuple[bool, str]:
        if not self.config.enable_trocr:
            return False, "desabilitado (enable_trocr=False); modelo ~500 MB, CPU lenta"
        try:
            import transformers  # noqa: F401
        except ImportError:
            return False, "pacote transformers não instalado"
        try:
            import torch  # noqa: F401
        except ImportError:
            return False, "pacote torch não instalado (necessário para TrOCR)"
        return True, f"ok experimental ({self.MODEL_ID}); não usado em produção sem benchmark"

    def recognize(self, image: np.ndarray, variant: str = "") -> BackendResult:
        ok, reason = self.available()
        if not ok:
            return BackendResult("", 0.0, motor=self.name, available=False, error=reason)
        start = time.time()
        try:
            from PIL import Image
            from transformers import TrOCRProcessor, VisionEncoderDecoderModel

            if self._processor is None or self._model is None:
                logger.warning("Carregando TrOCR %s — primeira carga pode baixar centenas de MB", self.MODEL_ID)
                self._processor = TrOCRProcessor.from_pretrained(self.MODEL_ID)
                self._model = VisionEncoderDecoderModel.from_pretrained(self.MODEL_ID)
            if image.ndim == 2:
                pil = Image.fromarray(image).convert("RGB")
            else:
                import cv2

                pil = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            pixels = self._processor(images=pil, return_tensors="pt").pixel_values
            generated = self._model.generate(pixels)
            text = self._processor.batch_decode(generated, skip_special_tokens=True)[0]
        except Exception as exc:
            logger.exception("TrOCR falhou na variante %s", variant)
            return BackendResult("", 0.0, motor=self.name, available=True, error=str(exc))
        elapsed = time.time() - start
        return BackendResult(
            text=(text or "").strip(),
            confidence=0.0,
            timed_out=elapsed > self.config.processing_timeout,
            motor=self.name,
            latency_ms=elapsed * 1000.0,
        )
