from __future__ import annotations

import numpy as np

from ocr_engine.core.config import EngineConfig
from ocr_engine.preprocessing.pipeline import Preprocessor


def test_two_images_do_not_share_preprocess_state():
    """Regressão: o baseline cacheava grayscale por id() da array, reutilizado pelo GC."""
    pre = Preprocessor(EngineConfig())
    a = np.zeros((60, 80, 3), dtype=np.uint8)
    b = np.full((60, 80, 3), 255, dtype=np.uint8)
    ga = pre.process(a, "grayscale")
    gb = pre.process(b, "grayscale")
    assert ga.mean() < 5
    assert gb.mean() > 250
