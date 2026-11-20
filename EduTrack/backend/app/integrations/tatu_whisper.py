"""Optional mount of the Tatu_Whisper captioning module (developed in its own `Tatu_Whisper` directory).

The module is found via TATU_WHISPER_DIR or as a `Tatu_Whisper` folder next to any parent of this repo.
Without it EduTrack starts normally.
"""
import logging
import os
import sys
from pathlib import Path

from fastapi import FastAPI

log = logging.getLogger(__name__)


def find_tatu_whisper() -> Path | None:
    candidates = [Path(os.environ["TATU_WHISPER_DIR"])] if os.environ.get("TATU_WHISPER_DIR") else []
    candidates += [p / "Tatu_Whisper" for p in Path(__file__).resolve().parents]
    return next((c for c in candidates if (c / "backend" / "tatu_whisper" / "api.py").is_file()), None)


def mount_tatu_whisper(app: FastAPI, prefix: str) -> bool:
    root = find_tatu_whisper()
    if root is None:
        log.warning("Tatu_Whisper not found; captioning endpoints disabled.")
        return False
    backend = str(root / "backend")
    if backend not in sys.path:
        sys.path.append(backend)
    from tatu_whisper.api import router  # noqa: PLC0415  (import only when the module exists)

    app.include_router(router, prefix=f"{prefix}/whisper", tags=["tatu-whisper"])
    log.info("Tatu_Whisper mounted from %s", root)
    return True
