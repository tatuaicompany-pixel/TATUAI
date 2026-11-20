"""Estado da instância em execução, heartbeat da interface, manutenção e encerramento seguro.

O arquivo run/server.json identifica a instância (pid, porta, instance_id, executável). O inicializador
usa esse arquivo + /api/v1/health para evitar servidores duplicados, e o encerrador só finaliza o
processo cujo pid, executável e instance_id coincidem (ADR-0005).
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from ..logging_setup import get_logger

log = get_logger("system.runtime")


class RuntimeState:
    def __init__(self) -> None:
        self.instance_id = uuid.uuid4().hex
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.port: int | None = None
        self._shutdown_callback: Callable[[], None] | None = None
        self._last_heartbeat: float | None = None
        self._lock = threading.Lock()
        self.shutdown_reason: str | None = None

    def set_shutdown_callback(self, callback: Callable[[], None]) -> None:
        self._shutdown_callback = callback

    def heartbeat(self) -> None:
        with self._lock:
            self._last_heartbeat = time.monotonic()

    def seconds_since_heartbeat(self) -> float | None:
        with self._lock:
            return None if self._last_heartbeat is None else time.monotonic() - self._last_heartbeat

    def request_shutdown(self, reason: str) -> bool:
        if self._shutdown_callback is None:
            return False
        self.shutdown_reason = reason
        log.info("encerramento solicitado: %s", reason)
        self._shutdown_callback()
        return True


class Maintenance(threading.Thread):
    """Encerramento por ociosidade, retenção periódica e descarregamento de modelos ociosos."""

    def __init__(self, runtime: RuntimeState, *, idle_minutes: Callable[[], int], has_active: Callable[[], bool],
                 periodic: Callable[[], None], interval: float = 15.0, periodic_every: float = 600.0):
        super().__init__(name="lens-maintenance", daemon=True)
        self._runtime = runtime
        self._idle_minutes = idle_minutes
        self._has_active = has_active
        self._periodic = periodic
        self._interval = interval
        self._periodic_every = periodic_every
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        last_periodic = time.monotonic()
        while not self._stop.wait(self._interval):
            if time.monotonic() - last_periodic >= self._periodic_every:
                last_periodic = time.monotonic()
                try:
                    self._periodic()
                except Exception:
                    log.exception("falha na manutenção periódica")
            minutes = self._idle_minutes()
            idle = self._runtime.seconds_since_heartbeat()
            if minutes > 0 and idle is not None and idle > minutes * 60 and not self._has_active():
                self._runtime.request_shutdown(f"interface fechada há mais de {minutes} min e nenhuma tarefa ativa")
                return


def write_run_file(path: Path, *, runtime: RuntimeState, port: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "app": "lens-next",
        "pid": os.getpid(),
        "port": port,
        "instance_id": runtime.instance_id,
        "executable": sys.executable,
        "started_at": runtime.started_at,
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def remove_run_file(path: Path, *, instance_id: str) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if data.get("instance_id") == instance_id:
        path.unlink(missing_ok=True)
