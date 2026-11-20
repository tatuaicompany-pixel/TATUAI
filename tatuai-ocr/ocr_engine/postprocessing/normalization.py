from __future__ import annotations

import string
import unicodedata
from typing import Optional

from ocr_engine.core.config import EngineConfig


class TextNormalizer:
    """Normalização configurável. Preserva o original por padrão."""

    def __init__(self, config: Optional[EngineConfig] = None):
        self.config = config or EngineConfig()

    def normalize(
        self,
        text: str,
        case_fold: Optional[bool] = None,
        remove_accents: Optional[bool] = None,
        remove_punctuation: Optional[bool] = None,
        unicode_mode: Optional[str] = None,
        collapse_spaces: bool = True,
        remove_linebreaks: bool = False,
    ) -> str:
        if text is None:
            return ""
        if case_fold is None:
            case_fold = self.config.normalization_case_fold
        if remove_accents is None:
            remove_accents = self.config.normalization_remove_accents
        if remove_punctuation is None:
            remove_punctuation = self.config.normalization_remove_punctuation
        if unicode_mode is None:
            unicode_mode = self.config.normalization_unicode

        if unicode_mode.upper() in ("NFC", "NFKC"):
            text = unicodedata.normalize(unicode_mode.upper(), text)
        if case_fold:
            text = text.casefold()
        if remove_accents:
            text = "".join(
                c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn"
            )
        if remove_punctuation:
            punct = set(string.punctuation) | set("¡¿—–“”‘’")
            text = "".join(c for c in text if c not in punct)
        if remove_linebreaks:
            text = text.replace("\n", " ").replace("\r", " ")
        if collapse_spaces:
            text = " ".join(text.split())
        return text

    def normalize_for_metrics(self, text: str) -> str:
        return self.normalize(
            text,
            case_fold=True,
            remove_accents=True,
            remove_punctuation=True,
            unicode_mode="NFC",
            collapse_spaces=True,
            remove_linebreaks=True,
        )
