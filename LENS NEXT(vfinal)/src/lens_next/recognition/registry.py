"""Registro de motores com carregamento sob demanda e descarregamento controlado.

Política de memória (hardware de referência: 16 GB RAM, MX550 2 GB): no máximo `max_loaded` motores
carregados ao mesmo tempo (LRU); motores ociosos são descarregados após o tempo configurado.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from ..logging_setup import get_logger
from .base import RecognitionEngine

log = get_logger("recognition.registry")


class EngineRegistry:
    def __init__(self, engines: list[RecognitionEngine], *, max_loaded: int = 1):
        self._engines = {engine.info.id: engine for engine in engines}
        self._max_loaded = max_loaded
        self._last_used: dict[str, float] = {}
        self._lock = threading.RLock()

    def all(self) -> list[RecognitionEngine]:
        return list(self._engines.values())

    def get(self, engine_id: str) -> RecognitionEngine | None:
        return self._engines.get(engine_id)

    def installed_for(self, capability: str) -> list[RecognitionEngine]:
        engines = [e for e in self._engines.values() if e.info.capability == capability and e.installed()[0]]
        return sorted(engines, key=lambda e: e.info.priority)

    def acquire(self, engine: RecognitionEngine, device: str) -> str:
        """Garante o motor carregado. Retorna 'warm' (já estava) ou 'cold' (carregado agora)."""

        with self._lock:
            self._last_used[engine.info.id] = time.monotonic()
            if engine.loaded:
                return "warm"
            loaded = [e for e in self._engines.values() if e.loaded]
            while len(loaded) >= self._max_loaded:
                victim = min(loaded, key=lambda e: self._last_used.get(e.info.id, 0.0))
                log.info("descarregando motor %s (limite de motores carregados)", victim.info.id)
                victim.unload()
                loaded.remove(victim)
            started = time.perf_counter()
            engine.load(device)
            log.info("motor %s carregado em %.0f ms (%s)", engine.info.id, (time.perf_counter() - started) * 1000, device)
            return "cold"

    def unload_idle(self, idle_minutes: int) -> list[str]:
        if idle_minutes <= 0:
            return []
        threshold = time.monotonic() - idle_minutes * 60
        unloaded = []
        with self._lock:
            for engine in self._engines.values():
                if engine.loaded and self._last_used.get(engine.info.id, 0.0) < threshold:
                    engine.unload()
                    unloaded.append(engine.info.id)
        for engine_id in unloaded:
            log.info("motor %s descarregado por ociosidade", engine_id)
        return unloaded

    def unload_all(self) -> None:
        with self._lock:
            for engine in self._engines.values():
                if engine.loaded:
                    engine.unload()


def build_default_registry(models_dir: Path | None = None) -> EngineRegistry:
    """Motores de OCR impresso, em ordem de prioridade.

    1. PP-OCRv5 mobile multiescrita (prioridade 10) — usado quando os pesos estão instalados;
    2. RapidOCR · PP-OCRv6 small (prioridade 100) — continua instalado e assume se os pesos PP-OCRv5 faltarem.
    """

    from ..paths import default_models_dir
    from .engines.ppocrv5_engine import PpOcrV5Engine
    from .engines.rapidocr_engine import RapidOcrEngine
    from .ppocrv5.store import ModelStore

    store = ModelStore(models_dir or default_models_dir())
    return EngineRegistry([PpOcrV5Engine(store), RapidOcrEngine()], max_loaded=1)
