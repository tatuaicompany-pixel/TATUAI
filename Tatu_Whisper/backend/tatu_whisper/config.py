"""Tatu_Whisper configuration and Groq key store.

Settings live in `Tatu_Whisper/backend/.env` (written by the settings screen) and fall back to the process
environment (the `GROQ_API_KEY` user variable already used by TATU'AI). The key never leaves the backend:
it is not logged, not returned by the API (only a masked form) and the file is git-ignored.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]

STT_MODELS = ("whisper-large-v3-turbo", "whisper-large-v3")
CORRECTION_LEVELS = (1, 2, 3)
DEFAULTS = {
    "TATU_WHISPER_STT_MODEL": "whisper-large-v3-turbo",
    "TATU_WHISPER_LLM_MODEL": "qwen/qwen3.8-27b",
    # The account limits qwen3.8-27b to ~1000 output tokens/min and rejects larger max outputs (measured by TATU'AI).
    "TATU_WHISPER_LLM_MAX_TOKENS": "900",
    "TATU_WHISPER_CORRECTION_LEVEL": "2",
    "TATU_WHISPER_AUTO_REVIEW": "1",
    "TATU_WHISPER_LANGUAGE": "auto",
}
KEY_RX = re.compile(r"^gsk_[A-Za-z0-9]{20,120}$")
_SECRET_RX = re.compile(r"gsk_[A-Za-z0-9]{6,}")
_lock = threading.Lock()


def env_file() -> Path:
    return Path(os.environ.get("TATU_WHISPER_ENV_FILE") or BACKEND_DIR / ".env")


def read_env() -> dict[str, str]:
    path = env_file()
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def write_env(updates: dict[str, str]) -> None:
    """Update keys in the .env file atomically, keeping every other line untouched."""
    path = env_file()
    with _lock:
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        done: set[str] = set()
        new: list[str] = []
        for line in lines:
            key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
            if key in updates:
                new.append(f"{key}={updates[key]}")
                done.add(key)
            else:
                new.append(line)
        new += [f"{k}={v}" for k, v in updates.items() if k not in done]
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text("\n".join(new) + "\n", encoding="utf-8")
        os.replace(tmp, path)


def setting(name: str) -> str:
    return read_env().get(name) or os.environ.get(name) or DEFAULTS.get(name, "")


def api_key() -> tuple[str, str | None]:
    """(key, source). Source: 'tatu_whisper' (.env saved by the UI) or 'ambiente' (GROQ_API_KEY variable)."""
    saved = read_env().get("GROQ_API_KEY", "")
    if saved:
        return saved, "tatu_whisper"
    env = os.environ.get("GROQ_API_KEY", "").strip()
    return (env, "ambiente") if env else ("", None)


def mask(key: str) -> str:
    return f"{key[:4]}{'•' * 16}{key[-4:]}" if key else ""


def redact(text: str) -> str:
    return _SECRET_RX.sub("gsk_••••", text)


class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = None
        return True


LOG = logging.getLogger("tatu_whisper")
LOG.addFilter(_RedactFilter())
