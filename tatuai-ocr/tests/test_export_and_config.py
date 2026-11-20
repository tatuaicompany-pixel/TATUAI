from __future__ import annotations

from pathlib import Path

from ocr_engine.core.config import EngineConfig
from ocr_engine.core.exceptions import ConfigurationError
from ocr_engine.core.models import DiagnosticsReport
from ocr_engine.exporting import export_bundle


def test_invalid_strategy_rejected():
    config = EngineConfig(strategy_mode="turbo")
    try:
        config.validate()
        assert False
    except ConfigurationError:
        pass


def test_export_bundle(tmp_path: Path):
    report = DiagnosticsReport(text="olá mundo", quality_score=80, engine_confidence=70, actual_latency_ms=120)
    paths = export_bundle(report, tmp_path, "amostra")
    assert Path(paths["txt"]).read_text(encoding="utf-8") == "olá mundo"
    assert "quality_score" in Path(paths["json"]).read_text(encoding="utf-8")
    assert Path(paths["csv"]).exists()
    assert Path(paths["docx"]).exists()
