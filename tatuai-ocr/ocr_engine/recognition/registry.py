from __future__ import annotations

from typing import Dict, List, Tuple

from ocr_engine.core.config import EngineConfig
from ocr_engine.recognition.base import OCRBackend
from ocr_engine.recognition.easyocr_backend import EasyOCRBackend
from ocr_engine.recognition.lens_backend import LensNextBackend
from ocr_engine.recognition.paddle_backend import PaddleOCRBackend
from ocr_engine.recognition.tesseract_backend import TesseractBackend
from ocr_engine.recognition.trocr_backend import TrOCRBackend

# Motor principal: LENS NEXT (PP-OCRv5 multiescrita). EasyOCR é a reserva automática quando o LENS falta ou falha.
PRODUCTION_MOTOR = "lens_next"
LEGACY_MOTOR = "easyocr"

_BACKENDS = {
    "lens_next": LensNextBackend,
    "lens": LensNextBackend,
    "easyocr": EasyOCRBackend,
    "paddleocr": PaddleOCRBackend,
    "paddle": PaddleOCRBackend,
    "tesseract": TesseractBackend,
    "trocr": TrOCRBackend,
}


def build_backend(name: str, config: EngineConfig) -> OCRBackend:
    cls = _BACKENDS.get((name or "").lower())
    if cls is None:
        return EasyOCRBackend(config)
    return cls(config)


def resolve_primary_motor(config: EngineConfig | None = None) -> str:
    """Motor que realmente atende como principal agora: o configurado, ou EasyOCR se o LENS não estiver pronto."""

    cfg = config or EngineConfig()
    wanted = (cfg.ocr_engine or PRODUCTION_MOTOR).lower()
    if wanted in ("lens_next", "lens"):
        ok, _ = LensNextBackend(cfg).available()
        return PRODUCTION_MOTOR if ok else LEGACY_MOTOR
    return wanted


def probe_backends(config: EngineConfig | None = None) -> Dict[str, Dict[str, object]]:
    """Sonda leve: import/PATH/presença de pesos apenas, sem carregar modelos."""
    cfg = config or EngineConfig()
    primary = resolve_primary_motor(cfg)
    out: Dict[str, Dict[str, object]] = {}
    for name, cls in (
        ("lens_next", LensNextBackend),
        ("easyocr", EasyOCRBackend),
        ("paddleocr", PaddleOCRBackend),
        ("tesseract", TesseractBackend),
        ("trocr", TrOCRBackend),
    ):
        ok, reason = cls(cfg).available()
        out[name] = {
            "available": ok,
            "reason": reason,
            "production": name == primary,
        }
    return out


def list_available(config: EngineConfig | None = None) -> List[Tuple[str, str]]:
    probe = probe_backends(config)
    return [(name, str(info["reason"])) for name, info in probe.items() if info["available"]]
