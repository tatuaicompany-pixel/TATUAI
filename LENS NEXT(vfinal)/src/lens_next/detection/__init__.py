"""Subsistema de detecção: localiza e classifica regiões para o orquestrador roteá-las.

Um detector não reconhece conteúdo. Ele responde onde há indício de um tipo de conteúdo, com que
evidência e com que limitações.
"""

from .types import ContentKind, DetectFn, Detection, DetectedRegion, DetectionStatus

__all__ = ["ContentKind", "DetectFn", "Detection", "DetectedRegion", "DetectionStatus"]
