from __future__ import annotations

"""Detecta se há texto no quadro antes de liberar a captura.

Com o LENS NEXT ativo, usa o detector PP-OCRv5_mobile_det (o mesmo que o
reconhecimento usa, já carregado). Sem ele, usa o detector CRAFT do EasyOCR.
Roda numa cópia reduzida do frame, numa thread própria sobre o frame mais
recente, e pausa enquanto o OCR trabalha, para não disputar o modelo nem a CPU.
"""

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

import cv2
import numpy as np

from ocr_engine.core.logging_setup import get_logger

logger = get_logger("camera.text")


@dataclass
class TextDetection:
    boxes: List[np.ndarray] = field(default_factory=list)  # polígonos em coordenadas do frame original
    frame_at: float = 0.0
    latency_ms: float = 0.0

    @property
    def count(self) -> int:
        return len(self.boxes)


class TextPresence:
    def __init__(
        self,
        get_reader: Optional[Callable[[], Any]],
        reader_lock: threading.Lock,
        pause: threading.Event,
        width: int = 640,
        min_regions: int = 1,
        max_age_s: float = 1.5,
        detect_fn: Optional[Callable[[np.ndarray], List[np.ndarray]]] = None,
        detector_name: str = "easyocr_craft",
    ):
        if get_reader is None and detect_fn is None:
            raise ValueError("TextPresence precisa de get_reader (EasyOCR) ou detect_fn (LENS NEXT).")
        self.get_reader = get_reader
        self.detect_fn = detect_fn
        self.detector_name = detector_name if detect_fn is not None else "easyocr_craft"
        self.reader_lock = reader_lock
        self.pause = pause
        self.width = width
        self.min_regions = min_regions
        self.max_age_s = max_age_s
        self.last = TextDetection()
        self._frame: Optional[np.ndarray] = None
        self._frame_at = 0.0
        self._new = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._new.set()

    def feed(self, frame: np.ndarray) -> None:
        self._frame, self._frame_at = frame, time.time()
        self._new.set()

    def found(self, stable_since: Optional[float]) -> bool:
        """Texto identificado num frame tirado depois que a cena parou e ainda recente."""
        det = self.last
        if stable_since is None or det.frame_at < stable_since:
            return False
        if time.time() - det.frame_at > self.max_age_s:
            return False
        return det.count >= self.min_regions

    def info(self, stable_since: Optional[float]) -> Dict[str, Any]:
        return {
            "identified": self.found(stable_since),
            "regions": self.last.count,
            "min_regions": self.min_regions,
            "detector": self.detector_name,
            "detect_latency_ms": round(self.last.latency_ms, 1),
        }

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._new.wait(0.5)
            self._new.clear()
            if self._stop.is_set():
                break
            if self.pause.is_set() or self._frame is None:
                continue
            frame, frame_at = self._frame, self._frame_at
            try:
                self.last = self._detect(frame, frame_at)
            except Exception:
                logger.exception("Falha na detecção de texto")
                time.sleep(0.5)

    def _detect(self, frame: np.ndarray, frame_at: float) -> TextDetection:
        h, w = frame.shape[:2]
        scale = self.width / w if w > self.width else 1.0
        small = cv2.resize(frame, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA) if scale < 1.0 else frame
        start = time.time()
        if self.detect_fn is not None:
            with self.reader_lock:
                found = self.detect_fn(small)
            boxes = [(np.asarray(b, dtype=np.float32) / scale).astype(np.int32) for b in found]
            return TextDetection(boxes=boxes, frame_at=frame_at, latency_ms=(time.time() - start) * 1000)
        with self.reader_lock:
            horizontal, free = self.get_reader().detect(small, min_size=10, text_threshold=0.7, low_text=0.4)
        boxes = []
        for x_min, x_max, y_min, y_max in horizontal[0] if horizontal else []:
            boxes.append(np.array([[x_min, y_min], [x_max, y_min], [x_max, y_max], [x_min, y_max]], dtype=np.float32))
        for poly in free[0] if free else []:
            boxes.append(np.array(poly, dtype=np.float32))
        boxes = [(b / scale).astype(np.int32) for b in boxes]
        return TextDetection(boxes=boxes, frame_at=frame_at, latency_ms=(time.time() - start) * 1000)
