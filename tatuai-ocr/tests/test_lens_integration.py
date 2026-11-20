"""Integração dos motores do LENS NEXT ao TATUAI OCR.

Testes unitários usam dublês (não precisam de pesos). Os testes marcados com `lens_models` rodam o PP-OCRv5 real
e são pulados quando o LENS NEXT ou os pesos não estão instalados.
"""

from __future__ import annotations

import threading
from pathlib import Path

import cv2
import numpy as np
import pytest

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.models import OCRDetection
from ocr_engine.engine import OCREngine
from ocr_engine.lens.runtime import language_to_tatuai
from ocr_engine.recognition.base import BackendResult
from ocr_engine.recognition.lens_backend import LENS_VARIANT, LensNextBackend


def _page(tmp_path: Path, name: str = "page.png", lines=("Primeira linha de teste", "Segunda linha")) -> Path:
    img = np.full((600, 900, 3), 255, dtype=np.uint8)
    for i, text in enumerate(lines):
        cv2.putText(img, text, (40, 120 + i * 90), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 0, 0), 3, cv2.LINE_AA)
    path = tmp_path / name
    cv2.imwrite(str(path), img)
    return path


def _lens_result(text: str, *, rotation: int = 0, image=None) -> BackendResult:
    det = OCRDetection(text=text, confidence=0.97, bbox=[[10, 10], [200, 10], [200, 40], [10, 40]],
                       variant=LENS_VARIANT)
    return BackendResult(
        text=text, confidence=97.0, detections=[det], motor="lens_next", latency_ms=12.0,
        extras={
            "lens": {
                "engine": {"id": "ppocrv5-mobile", "model_state": "warm"},
                "language": {"status": "identified", "language": "pt", "confidence": 0.9, "method": "function-words/1",
                             "candidates": [{"language": "pt", "score": 0.9}], "detail": "ok"},
                "timings": {"lens_recognition_ms": 10.0},
                "warnings": [{"code": "HANDWRITING_DETECTED", "message": "x"}],
            },
            "blocks": [{"id": "p1-b1", "text": text}],
            "lines": [{"id": "p1-l1", "text": text}],
            "rotation": rotation,
            "engine_id": "ppocrv5-mobile",
            "upright_bgr": image,
        },
    )


class _Spy:
    def __init__(self, result=("legado", 80.0, [], False)):
        self.calls = 0
        self.result = result

    def __call__(self, image, variant=""):
        self.calls += 1
        return self.result


def _engine(monkeypatch, *, lens_ok=True, lens_result=None, **cfg) -> tuple[OCREngine, _Spy]:
    engine = OCREngine(EngineConfig(enable_cache=False, log_level="WARNING", **cfg))
    monkeypatch.setattr(engine.lens, "available", lambda: (lens_ok, "dublê"))
    if lens_result is not None:
        monkeypatch.setattr(engine.lens, "recognize", lambda image, variant=LENS_VARIANT: lens_result)
    spy = _Spy()
    monkeypatch.setattr(engine.recognizer, "recognize", spy)
    return engine, spy


def test_lens_is_primary_and_skips_legacy_variants(tmp_path, monkeypatch):
    engine, spy = _engine(monkeypatch, lens_result=_lens_result("Texto lido pelo LENS"))
    report = engine.process(_page(tmp_path))
    assert report.text == "Texto lido pelo LENS"
    assert report.selected_motor == "lens_next"
    assert report.primary_engine == "lens_next"
    assert report.selected_variant == LENS_VARIANT
    assert report.motors_used == ["lens_next"]
    assert spy.calls == 0
    assert report.lens["status"] == "ok" and report.lens["selected"] is True
    assert report.lens["blocks"][0]["text"] == "Texto lido pelo LENS"
    assert report.language["code"] == "pt" and report.language["method"].startswith("lens_next:")
    assert "HANDWRITING_DETECTED" in {w["code"] for w in report.warnings}
    assert "upright_bgr" not in report.lens
    report.to_json()


def test_lens_failure_falls_back_to_easyocr(tmp_path, monkeypatch):
    failed = BackendResult("", 0.0, motor="lens_next", error="pesos corrompidos")
    engine, spy = _engine(monkeypatch, lens_result=failed, strategy_mode="fast")
    report = engine.process(_page(tmp_path))
    assert spy.calls >= 1
    assert report.text == "legado"
    assert report.selected_motor == "easyocr"
    assert report.fallback_engine == "easyocr"
    codes = {w["code"] for w in report.warnings}
    assert {"LENS_ERROR", "LENS_FALLBACK_EASYOCR"} <= codes
    assert report.lens["status"] == "failed"


def test_lens_unavailable_falls_back(tmp_path, monkeypatch):
    engine, spy = _engine(monkeypatch, lens_ok=False, strategy_mode="fast")
    report = engine.process(_page(tmp_path))
    assert spy.calls >= 1 and report.selected_motor == "easyocr"
    assert "LENS_UNAVAILABLE" in {w["code"] for w in report.warnings}


def test_fallback_can_be_disabled(tmp_path, monkeypatch):
    failed = BackendResult("", 0.0, motor="lens_next", error="falhou")
    engine, spy = _engine(monkeypatch, lens_result=failed, lens_fallback_to_easyocr=False)
    report = engine.process(_page(tmp_path))
    assert spy.calls == 0
    assert report.text == ""


def test_legacy_mode_never_calls_lens(tmp_path, monkeypatch):
    engine, spy = _engine(monkeypatch, ocr_engine="easyocr", strategy_mode="fast")

    def boom(*_a, **_k):
        raise AssertionError("LENS não deveria rodar no modo easyocr")

    monkeypatch.setattr(engine.lens, "recognize", boom)
    report = engine.process(_page(tmp_path))
    assert spy.calls >= 1
    assert report.primary_engine == "easyocr" and report.selected_motor == "easyocr"
    assert report.lens == {}


def test_full_analysis_compares_legacy_but_keeps_lens(tmp_path, monkeypatch):
    engine, spy = _engine(monkeypatch, lens_result=_lens_result("Texto LENS"), strategy_mode="full_analysis")
    report = engine.process(_page(tmp_path))
    assert spy.calls >= 1
    assert report.selected_motor == "lens_next" and report.text == "Texto LENS"
    assert set(report.motors_used) == {"lens_next", "easyocr"}
    assert "legacy_comparison" in report.consensus_report


def test_rotation_from_lens_becomes_result_page(tmp_path, monkeypatch):
    rotated = np.full((900, 600, 3), 255, dtype=np.uint8)
    engine, _ = _engine(monkeypatch, lens_result=_lens_result("Texto", rotation=90, image=rotated))
    report = engine.process(_page(tmp_path))
    assert report.processed_dimensions == "600x900"
    assert any(e["event"] == "LENS_PAGE_ROTATED" for e in report.optimization_events)


def test_multipage_document_aggregates_lens(tmp_path, monkeypatch):
    engine, _ = _engine(monkeypatch, lens_result=_lens_result("Página do documento"))
    monkeypatch.setattr(engine.lens._runtime(), "identify_text", lambda text, candidates=None: None)
    pages = [_page(tmp_path, f"p{i}.png") for i in range(2)]
    report = engine.process_document(pages, source_name="doc.pdf", pages_total=2)
    assert report.page_count == 2
    assert [p["motor"] for p in report.pages] == ["lens_next", "lens_next"]
    assert len(report.lens["pages"]) == 2
    assert report.primary_engine == "lens_next"


def test_language_conversion():
    assert language_to_tatuai(None) is None
    ok = language_to_tatuai({"status": "identified", "language": "fr", "confidence": 0.82, "method": "m",
                             "candidates": [{"language": "fr", "score": 0.82}], "detail": "d"})
    assert ok["code"] == "fr" and ok["name"] == "Francês" and ok["status"] == "ok"
    und = language_to_tatuai({"status": "undetermined", "language": None, "confidence": None, "method": "m",
                              "candidates": [], "detail": "pouco texto"})
    assert und["code"] == "unknown" and und["status"] == "low_confidence"


def test_text_presence_accepts_lens_detector():
    from camera.text_presence import TextPresence

    box = np.array([[1, 1], [10, 1], [10, 5], [1, 5]], dtype=np.float32)
    presence = TextPresence(None, threading.Lock(), threading.Event(), width=100,
                            detect_fn=lambda frame: [box], detector_name="lens_ppocrv5_det")
    det = presence._detect(np.zeros((50, 200, 3), dtype=np.uint8), frame_at=1.0)
    assert det.count == 1
    assert det.boxes[0][1][0] == 20  # coordenadas devolvidas na escala do frame original (200/100)
    assert presence.info(None)["detector"] == "lens_ppocrv5_det"
    with pytest.raises(ValueError):
        TextPresence(None, threading.Lock(), threading.Event())


# --- motores reais (precisam dos pesos PP-OCRv5) -------------------------------------------------

_LENS_READY = LensNextBackend(EngineConfig()).available()[0]
lens_models = pytest.mark.skipif(not _LENS_READY, reason="LENS NEXT ou pesos PP-OCRv5 não instalados")


@lens_models
def test_real_lens_reads_page_and_corrects_rotation(tmp_path):
    page = _page(tmp_path, lines=("Leitura local de documentos", "com o motor PP-OCRv5", "na mesma maquina"))
    turned = tmp_path / "turned.png"
    cv2.imwrite(str(turned), cv2.rotate(cv2.imread(str(page)), cv2.ROTATE_90_CLOCKWISE))
    engine = OCREngine(EngineConfig(enable_cache=False, log_level="WARNING"))
    for path in (page, turned):
        report = engine.process(path)
        assert report.selected_motor == "lens_next"
        text = report.text.lower()
        assert "leitura local" in text and "pp-ocrv5" in text
        assert report.lens["engine"]["id"] in ("ppocrv5-mobile", "rapidocr-ppocrv6-small")
        assert report.lens["script_detection"] is None or report.lens["script_detection"]["script"] in (None, "latin")
    prep = report.lens["preprocessing"]
    if prep and prep["orientation_status"] == "applied":
        assert report.processed_dimensions == "900x600"


@lens_models
def test_real_lens_text_detector_for_camera(tmp_path):
    engine = OCREngine(EngineConfig(enable_cache=False, log_level="WARNING"))
    detect, name = engine.text_presence_detector()
    assert name == "lens_ppocrv5_det"
    boxes = detect(cv2.imread(str(_page(tmp_path))))
    assert len(boxes) >= 2
