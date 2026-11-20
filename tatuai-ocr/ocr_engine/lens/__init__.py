"""Integração dos motores do TATU'AI LENS NEXT (PP-OCRv5 multiescrita, RapidOCR, preparo de página, layout,
escrita/idioma e detecção de manuscrito) ao pipeline do TATUAI OCR."""

from ocr_engine.lens.runtime import LensPageOutput, LensRuntime, get_runtime, language_to_tatuai

__all__ = ["LensPageOutput", "LensRuntime", "get_runtime", "language_to_tatuai"]
