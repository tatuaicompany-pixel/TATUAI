from __future__ import annotations

from pathlib import Path

import numpy as np

from ocr_engine.core.cache import SimpleCache
from ocr_engine.core.config import EngineConfig
from ocr_engine.core.models import VariantResult
from ocr_engine.postprocessing.consensus import ConsensusEngine
from ocr_engine.preprocessing.pipeline import Preprocessor
from ocr_engine.recognition.paddle_backend import PaddleOCRBackend
from ocr_engine.recognition.registry import probe_backends
from ocr_engine.recognition.tesseract_backend import TesseractBackend
from ocr_engine.recognition.trocr_backend import TrOCRBackend


def test_optional_backends_do_not_crash_when_missing():
    config = EngineConfig()
    paddle = PaddleOCRBackend(config).recognize(np.zeros((40, 80), dtype=np.uint8), "raw")
    tess = TesseractBackend(config).recognize(np.zeros((40, 80), dtype=np.uint8), "raw")
    trocr = TrOCRBackend(config).recognize(np.zeros((40, 80), dtype=np.uint8), "raw")
    assert paddle.motor == "paddleocr"
    assert tess.motor == "tesseract"
    assert trocr.motor == "trocr"
    assert paddle.available is False or paddle.error is None or paddle.text is not None
    if not tess.available:
        assert "tesseract" in (tess.error or "").lower() or "binário" in (tess.error or "").lower() or "binario" in (tess.error or "").lower()
    assert trocr.available is False


def test_probe_backends_never_raises():
    probe = probe_backends(EngineConfig())
    assert "easyocr" in probe
    assert "lens_next" in probe
    # LENS NEXT é o principal quando instalado; sem ele, o EasyOCR assume.
    expected = "lens_next" if probe["lens_next"]["available"] else "easyocr"
    assert probe[expected]["production"] is True
    assert sum(1 for info in probe.values() if info["production"]) == 1
    assert probe["paddleocr"]["production"] is False

    legacy = probe_backends(EngineConfig(ocr_engine="easyocr"))
    assert legacy["easyocr"]["production"] is True
    assert legacy["lens_next"]["production"] is False


def test_experimental_preprocess_variants_exist():
    pre = Preprocessor(EngineConfig())
    img = np.full((60, 80, 3), 180, dtype=np.uint8)
    for name in Preprocessor.EXPERIMENTAL_VARIANTS:
        out = pre.process(img, name)
        assert out.ndim == 2
        assert out.size > 0
    assert "gaussian_blur" not in Preprocessor.ALL_VARIANTS


def test_cache_key_uses_content_not_object_id(tmp_path: Path):
    cache = SimpleCache()
    config = EngineConfig()
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    same = tmp_path / "same.png"
    a.write_bytes(b"hello-bytes-aaaa")
    b.write_bytes(b"hello-bytes-bbbb")
    same.write_bytes(b"hello-bytes-aaaa")
    ka = cache.make_key(a, config, a.read_bytes())
    kb = cache.make_key(b, config, b.read_bytes())
    ks = cache.make_key(same, config, same.read_bytes())
    assert "id(" not in ka
    assert ka != kb
    assert ka == ks
    arr = np.zeros((8, 8), dtype=np.uint8)
    assert str(id(arr)) not in ka


def test_cache_stores_by_hash_not_array_identity():
    src = Path("ocr_engine/core/cache.py").read_text(encoding="utf-8")
    engine = Path("ocr_engine/engine.py").read_text(encoding="utf-8")
    pre = Path("ocr_engine/preprocessing/pipeline.py").read_text(encoding="utf-8")
    assert "id(img)" not in src
    assert "id(image)" not in src
    assert "id(numpy" not in src.lower()
    assert "id(img)" not in engine
    assert "id(img)" not in pre


def test_consensus_exposes_levenshtein_agreement():
    engine = ConsensusEngine(EngineConfig())
    a = VariantResult("Capítulo I: O início", 80.0, "raw")
    b = VariantResult("Capitulo I: O inicio", 80.0, "clahe")
    noisy = VariantResult("zzzz zzzz zzzz", 99.0, "otsu")
    best, report = engine.select_best([a, b, noisy])
    assert best.variant != "otsu"
    evidence = report["evidence"]
    assert "levenshtein_agreement" in evidence
    assert evidence["levenshtein_agreement"] >= 0


def test_tesseract_reading_order_override():
    from ocr_engine.recognition.routing import prefer_tesseract_for_reading_order, should_try_tesseract

    assert should_try_tesseract({"text_density": 0.012}, EngineConfig())
    assert not should_try_tesseract({"text_density": 0.2}, EngineConfig())
    easy = "RECIBO referente à mensalidade de agosto. Recebi de Ana Costa a quantia de RS 90,00"
    tess = "RECIBO Recebi de Ana Costa a quantia de R$ 90,00 referente à mensalidade de agosto."
    assert prefer_tesseract_for_reading_order(easy, tess)
    assert not prefer_tesseract_for_reading_order("Capítulo I: O início", "")
    assert prefer_tesseract_for_reading_order("", "hello world")


def test_diagnostics_preserve_raw_text():
    from ocr_engine.core.models import DiagnosticsReport

    report = DiagnosticsReport(text="abc", raw_text="abc", parsing={"emails": []})
    data = report.to_dict()
    assert data["raw_text"] == "abc"
    assert data["confidence_type"] == "heuristic"
    assert "motors_used" in data
    assert "variants_used" in data
