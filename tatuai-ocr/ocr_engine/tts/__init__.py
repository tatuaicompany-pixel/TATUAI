"""Texto -> fala com as vozes do Windows (offline): Maria (feminina) e Daniel (masculino)."""

from ocr_engine.tts.windows_voice import (  # noqa: F401
    DEFAULT_VOICE,
    INSTALL_HINT,
    VOICES,
    Speaker,
    VoiceError,
    installed_voices,
    synthesize,
)
