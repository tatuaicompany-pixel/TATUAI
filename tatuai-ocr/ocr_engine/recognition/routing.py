from __future__ import annotations

from typing import Any, Dict

from ocr_engine.core.config import EngineConfig


def should_try_tesseract(image_quality: Dict[str, Any], config: EngineConfig) -> bool:
    """Tesseract só entra em documentos esparsos, onde EasyOCR inverte linhas.

    Evidência (receipt.png): EasyOCR CER 0.735 por ordem de leitura;
    Tesseract CER 0.024. Em tilted, Tesseract devolve vazio e é ignorado.
    """
    if not getattr(config, "use_tesseract_on_sparse", True):
        return False
    density = float(image_quality.get("text_density") or 1.0)
    return density < 0.04


def prefer_tesseract_for_reading_order(easy_text: str, tess_text: str) -> bool:
    """Se o vocabulário é o mesmo, Tesseract costuma preservar a ordem das linhas."""
    easy = (easy_text or "").strip()
    tess = (tess_text or "").strip()
    if tess and not easy:
        return True
    if not tess:
        return False
    a = {w.lower() for w in easy.split() if w}
    b = {w.lower() for w in tess.split() if w}
    if not a or not b:
        return False
    jaccard = len(a & b) / len(a | b)
    return jaccard >= 0.55
