from __future__ import annotations

import threading
import time
from typing import List, Tuple

import numpy as np

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.exceptions import RecognitionError
from ocr_engine.core.logging_setup import get_logger
from ocr_engine.core.models import OCRDetection
from ocr_engine.postprocessing.reconstruction import TextReconstructor
from ocr_engine.recognition.base import BackendResult, OCRBackend

logger = get_logger("recognition.easyocr")


class EasyOCRBackend(OCRBackend):
    name = "easyocr"

    def __init__(self, config: EngineConfig):
        self.config = config
        self._reader = None
        self._lock = threading.Lock()

    def available(self) -> Tuple[bool, str]:
        try:
            import easyocr  # noqa: F401
        except ImportError:
            return False, "pacote easyocr não instalado"
        return True, "ok"

    def _get_reader(self):
        if self._reader is None:
            with self._lock:
                if self._reader is None:
                    ok, reason = self.available()
                    if not ok:
                        raise RecognitionError(f"EasyOCR indisponível: {reason}")
                    import easyocr

                    logger.info(
                        "Inicializando EasyOCR languages=%s gpu=%s",
                        self.config.easyocr_languages,
                        self.config.easyocr_gpu,
                    )
                    self._reader = easyocr.Reader(
                        self.config.easyocr_languages,
                        gpu=self.config.easyocr_gpu,
                        verbose=self.config.easyocr_verbose,
                    )
        return self._reader

    def recognize(self, image: np.ndarray, variant: str = "") -> BackendResult:
        start = time.time()
        try:
            reader = self._get_reader()
            results = reader.readtext(image, detail=1, paragraph=self.config.easyocr_paragraph)
        except RecognitionError as exc:
            return BackendResult("", 0.0, motor=self.name, available=False, error=str(exc))
        except Exception as exc:
            logger.exception("EasyOCR falhou na variante %s", variant)
            raise RecognitionError(f"EasyOCR falhou ({variant}): {exc}") from exc

        detections: List[OCRDetection] = []
        confs: List[float] = []
        for idx, item in enumerate(results):
            if len(item) >= 3 and str(item[1]).strip():
                det = OCRDetection(
                    text=item[1],
                    confidence=float(item[2]),
                    bbox=item[0],
                    variant=variant,
                    index=idx,
                )
                detections.append(det)
                confs.append(float(item[2]))
        text = TextReconstructor.reconstruct_from_detections(detections)
        avg_conf = (sum(confs) / len(confs) * 100.0) if confs else 0.0
        elapsed = time.time() - start
        return BackendResult(
            text=text.strip(),
            confidence=avg_conf,
            detections=detections,
            timed_out=elapsed > self.config.processing_timeout,
            motor=self.name,
            latency_ms=elapsed * 1000.0,
        )
