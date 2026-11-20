from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Optional

WINDOWS_CANDIDATES = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
)


def find_tesseract_cmd() -> Optional[str]:
    """Localiza o binário sem instalar nada.

    Ordem: TESSERACT_CMD → PATH → caminhos comuns no Windows.
    """
    env = os.environ.get("TESSERACT_CMD", "").strip().strip('"')
    if env:
        path = Path(env)
        if path.is_file():
            return str(path)
    which = shutil.which("tesseract")
    if which:
        return which
    for candidate in WINDOWS_CANDIDATES:
        if candidate.is_file():
            return str(candidate)
    return None
