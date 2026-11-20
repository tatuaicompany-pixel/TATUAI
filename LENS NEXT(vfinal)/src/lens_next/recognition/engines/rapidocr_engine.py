"""Adaptador do motor de OCR impresso provisório: RapidOCR + PP-OCRv6 small (ONNX Runtime, CPU).

Estado: PROVISÓRIO (não promovido). Escolhido para a fundação por ser local, leve, sem download em
tempo de execução (modelos incluídos no pacote, com SHA256 declarado pelo fornecedor) e por cobrir o
português. A promoção depende do benchmark do LAB e da auditoria independente (ADR-0004).

Fidelidade: `text_score=0` — nenhuma linha é descartada por baixa confiança; linhas duvidosas são
marcadas como incertas no resultado, nunca escondidas.
"""

from __future__ import annotations

import threading
from importlib import metadata
from pathlib import Path

import numpy as np
from PIL import Image

from ..base import EngineInfo, RawLine, RecognitionEngine

_MODEL_FILES = ("PP-OCRv6_det_small.onnx", "PP-OCRv6_rec_small.onnx", "ch_ppocr_mobile_v2.0_cls_mobile.onnx")
_LANGUAGES = ("pt", "en", "es", "fr", "de", "it", "nl", "ca", "gl", "ro", "pl", "cs", "tr", "vi", "la", "ch", "japan")


def _version(package: str) -> str:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return "não instalado"


def _models_dir() -> Path | None:
    try:
        import rapidocr
    except ImportError:
        return None
    return Path(rapidocr.__file__).parent / "models"


class RapidOcrEngine(RecognitionEngine):
    def __init__(self, *, max_side_len: int = 4000):
        self.info = EngineInfo(
            id="rapidocr-ppocrv6-small",
            name="RapidOCR · PP-OCRv6 small",
            version=f"rapidocr {_version('rapidocr')} · onnxruntime {_version('onnxruntime')}",
            capability="printed_ocr",
            maturity="provisional",
            license="Apache-2.0 (RapidOCR e pesos PP-OCR) — confirmação no relatório R-002",
            model_ids=tuple(name.removesuffix(".onnx") for name in _MODEL_FILES),
            languages=_LANGUAGES,
            devices=("cpu",),
            memory_estimate_mb=600,
        )
        self._max_side_len = max_side_len
        self._engine = None
        self._lock = threading.Lock()

    def installed(self) -> tuple[bool, str]:
        models = _models_dir()
        if models is None:
            return False, "Pacote rapidocr não instalado."
        missing = [name for name in _MODEL_FILES if not (models / name).is_file()]
        if missing:
            return False, f"Modelos ausentes: {', '.join(missing)}"
        return True, "Modelos PP-OCRv6 small incluídos no pacote."

    @property
    def loaded(self) -> bool:
        return self._engine is not None

    def load(self, device: str) -> None:
        if device != "cpu":
            raise ValueError(f"Dispositivo não suportado por este motor: {device}")
        from rapidocr import RapidOCR

        with self._lock:
            if self._engine is None:
                self._engine = RapidOCR(
                    params={
                        "Global.log_level": "warning",
                        "Global.text_score": 0.0,
                        "Global.max_side_len": self._max_side_len,
                    }
                )

    def unload(self) -> None:
        with self._lock:
            self._engine = None

    def recognize(self, image: Image.Image) -> list[RawLine]:
        if self._engine is None:
            raise RuntimeError("Motor não carregado.")
        with self._lock:
            output = self._engine(image.copy())
        if output.boxes is None or output.txts is None:
            return []
        lines: list[RawLine] = []
        for box, text, score in zip(output.boxes, output.txts, output.scores):
            polygon = tuple((float(x), float(y)) for x, y in np.asarray(box).tolist())
            lines.append(RawLine(text=str(text), confidence=float(score), polygon=polygon))
        return lines
