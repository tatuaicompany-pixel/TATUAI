from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

import numpy as np

from ocr_engine.core.models import OCRDetection


@dataclass
class BackendResult:
    text: str
    confidence: float
    detections: List[OCRDetection] = field(default_factory=list)
    timed_out: bool = False
    motor: str = ""
    available: bool = True
    error: str | None = None
    latency_ms: float = 0.0
    extras: Dict[str, Any] = field(default_factory=dict)  # diagnóstico específico do motor (ex.: LENS NEXT)


class OCRBackend(ABC):
    """Contrato comum. Backends opcionais não devem derrubar o pipeline."""

    name: str = "unknown"

    @abstractmethod
    def available(self) -> Tuple[bool, str]:
        """(ok, motivo). Não deve carregar modelos pesados."""

    @abstractmethod
    def recognize(self, image: np.ndarray, variant: str = "") -> BackendResult:
        """OCR de uma imagem já pré-processada."""
