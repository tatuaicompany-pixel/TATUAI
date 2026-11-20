from __future__ import annotations

from typing import List, Tuple

import numpy as np

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.models import OCRDetection
from ocr_engine.recognition.easyocr_backend import EasyOCRBackend

# Mantido para compatibilidade com imports existentes. A implementação vive no backend.


class TextRecognizer:
    def __init__(self, config: EngineConfig):
        self.config = config
        self.backend = EasyOCRBackend(config)

    def _get_reader(self):
        return self.backend._get_reader()

    def recognize(self, image: np.ndarray, variant: str = "") -> Tuple[str, float, List[OCRDetection], bool]:
        result = self.backend.recognize(image, variant)
        return result.text, result.confidence, result.detections, result.timed_out
