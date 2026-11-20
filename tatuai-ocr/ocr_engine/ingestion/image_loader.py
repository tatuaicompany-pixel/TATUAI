from __future__ import annotations

from pathlib import Path
from typing import Tuple

from ocr_engine.core.config import ALLOWED_IMAGE_EXTENSIONS, EngineConfig
from ocr_engine.core.exceptions import IngestionError, UnsupportedFormatError
from ocr_engine.preprocessing.pipeline import Preprocessor


def load_image(path: Path, config: EngineConfig):
    suffix = path.suffix.lower()
    if suffix not in ALLOWED_IMAGE_EXTENSIONS:
        raise UnsupportedFormatError(f"Formato de imagem não suportado: {suffix}")
    return Preprocessor(config).load_and_resize(path)
