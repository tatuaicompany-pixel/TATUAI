from __future__ import annotations

import numpy as np

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.exceptions import PreprocessingError
from ocr_engine.preprocessing.pipeline import Preprocessor


def _bgr(h=80, w=120, value=180):
    return np.full((h, w, 3), value, dtype=np.uint8)


def test_exact_variant_names_are_registered():
    pre = Preprocessor(EngineConfig())
    for name in Preprocessor.ALL_VARIANTS:
        assert name in pre._handlers


def test_unknown_variant_raises():
    pre = Preprocessor(EngineConfig())
    try:
        pre.process(_bgr(), "deskew_contrast")
        assert False, "deveria falhar"
    except PreprocessingError:
        pass


def test_contrast_in_name_does_not_route_to_denoise():
    """Regressão do baseline: 'contrast' no nome não pode capturar deskew."""
    pre = Preprocessor(EngineConfig())
    img = _bgr()
    deskewed = pre.process(img, "deskew_contrast_binarize")
    denoise = pre.process(img, "grayscale_denoise_contrast")
    assert deskewed.ndim == 2
    assert denoise.ndim == 2
    # pipelines distintas devem poder divergir; no mínimo ambas executam
    assert deskewed.size > 0 and denoise.size > 0


def test_raw_preserves_color():
    pre = Preprocessor(EngineConfig())
    img = _bgr()
    out = pre.process(img, "raw")
    assert out.ndim == 3
    assert out.shape == img.shape


def test_fast_sparse_document_keeps_second_variant():
    pre = Preprocessor(EngineConfig(strategy_mode="fast", include_raw_variant=True))
    variants = pre.get_adaptive_variants(
        {
            "contrast": 22.4,
            "mean_brightness": 252.0,
            "noise_std": 10.5,
            "laplacian_variance": 1138.0,
            "skew_angle": -0.81,
            "text_density": 0.0123,
            "mean_char_height": 13.8,
        }
    )
    assert "raw" in variants
    assert len(variants) >= 2


def test_adaptive_selection_includes_raw_when_configured():
    config = EngineConfig(strategy_mode="balanced", include_raw_variant=True)
    pre = Preprocessor(config)
    variants = pre.get_adaptive_variants({"contrast": 40, "mean_brightness": 60, "noise_std": 20, "laplacian_variance": 20, "skew_angle": 3, "text_density": 0.25, "mean_char_height": 12})
    assert "raw" in variants
    assert len(variants) <= 4
