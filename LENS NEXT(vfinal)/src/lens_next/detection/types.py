"""Tipos do subsistema de detecção, independentes de contratos de serialização.

Ficam aqui (e não em `orchestrator/detectors.py`) para que um detector possa ser escrito e medido
sem depender do orquestrador nem do pydantic. O orquestrador reexporta estes tipos.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Literal

from PIL import Image

ContentKind = Literal["printed_text", "handwriting", "math", "music_notation", "marks", "figure"]
DetectionStatus = Literal["detected", "not_detected", "unavailable", "failed"]


@dataclass(frozen=True)
class DetectedRegion:
    """Região devolvida por um detector, em pixels da página original (x0, y0, x1, y1)."""

    page_index: int
    bbox: tuple[float, float, float, float]
    confidence: float | None
    evidence: str


@dataclass(frozen=True)
class Detection:
    """Resultado de um detector sobre uma página.

    `detected` exige ao menos uma região. `not_detected` significa que o detector examinou a
    entrada e não encontrou evidência suficiente — nunca que o conteúdo não existe. `unavailable`
    é ausência de implementação, modelo ou dependência. `failed` é erro durante a execução.
    """

    status: DetectionStatus
    detail: str
    regions: tuple[DetectedRegion, ...] = ()
    confidence: float | None = None
    limitations: tuple[str, ...] = ()
    method: str = ""


DetectFn = Callable[[int, Image.Image], Detection]

__all__ = ["ContentKind", "DetectFn", "Detection", "DetectedRegion", "DetectionStatus"]
