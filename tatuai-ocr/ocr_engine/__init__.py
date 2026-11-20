"""TATUAI OCR — motor modular extraído do baseline v2.3."""

from ocr_engine.core.config import ENGINE_VERSION, SCHEMA_VERSION, EngineConfig
from ocr_engine.core.models import DiagnosticsReport, OCRDetection, VariantResult
from ocr_engine.engine import OCREngine, process_image

__all__ = [
    "ENGINE_VERSION",
    "SCHEMA_VERSION",
    "EngineConfig",
    "DiagnosticsReport",
    "OCRDetection",
    "VariantResult",
    "OCREngine",
    "process_image",
]
