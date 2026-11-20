"""Logs técnicos sem conteúdo documental.

Política (ADR-0006): os logs registram identificadores de tarefa, formatos, tamanhos, tempos e códigos
de erro. Nunca registram texto reconhecido, nomes de arquivo ou bytes do documento.
"""

from __future__ import annotations

import collections
import logging
import logging.handlers
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

LOGGER_NAME = "lens_next"


class RecentRecords(logging.Handler):
    """Memória circular de avisos e erros para a tela de diagnóstico."""

    def __init__(self, capacity: int = 200):
        super().__init__(level=logging.WARNING)
        self._items: collections.deque[dict[str, str]] = collections.deque(maxlen=capacity)
        self._lock_items = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        item = {
            "at": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        with self._lock_items:
            self._items.append(item)

    def snapshot(self) -> list[dict[str, str]]:
        with self._lock_items:
            return list(self._items)


recent_records = RecentRecords()


def configure_logging(log_dir: Path, *, console: bool | None = None) -> logging.Logger:
    logger = logging.getLogger(LOGGER_NAME)
    if getattr(logger, "_lens_log_dir", None) == log_dir:
        return logger
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        if handler is not recent_records:
            handler.close()
    logger.setLevel(logging.INFO)
    log_dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "lens-next.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(recent_records)
    if console is None:
        console = sys.stderr is not None and getattr(sys.stderr, "isatty", lambda: False)()
    if console:
        stream = logging.StreamHandler()
        stream.setFormatter(formatter)
        logger.addHandler(stream)
    logger.propagate = False
    logger._lens_log_dir = log_dir  # type: ignore[attr-defined]
    return logger


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}")
