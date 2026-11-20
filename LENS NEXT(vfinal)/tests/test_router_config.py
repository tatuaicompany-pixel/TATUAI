import json

import pytest

from lens_next.capabilities import describe
from lens_next.config import SettingsStore
from lens_next.contracts import RoutingSignal
from lens_next.errors import InvalidSettings
from lens_next.orchestrator import plan_routing, run_detectors
from lens_next.recognition import EngineRegistry
from lens_next.system.hardware import GpuInfo, HardwareInfo

from .conftest import HARDWARE, ScriptedEngine


def test_router_selects_base_engine_and_records_unverified_detectors():
    registry = EngineRegistry([ScriptedEngine()])
    plan = plan_routing(run_detectors([]), registry, device_preference="auto", hardware=HARDWARE)
    assert [(d.capability, d.status) for d in plan.decisions] == [("printed_ocr", "selected")]
    assert plan.decisions[0].engine_id == "scripted-test-engine"
    assert len(plan.limitations) == 4 and all(item.startswith("Não verificado") for item in plan.limitations)
    assert plan.device == "cpu"


def test_router_adds_required_capability_without_engine():
    registry = EngineRegistry([ScriptedEngine()])
    signals = [RoutingSignal(detector_id="handwriting", name="Texto manuscrito", status="detected",
                             confidence=0.9, detail="sinal de teste")]
    plan = plan_routing(signals, registry, device_preference="auto", hardware=HARDWARE)
    htr = next(d for d in plan.decisions if d.capability == "htr")
    assert htr.status == "no_engine" and htr.engine_id is None
    assert any("sem motor instalado" in item for item in plan.limitations)


def test_router_never_runs_engines_for_undetected_capabilities():
    registry = EngineRegistry([ScriptedEngine()])
    signals = [RoutingSignal(detector_id="math", name="Expressões matemáticas", status="not_detected", detail="-")]
    plan = plan_routing(signals, registry, device_preference="auto", hardware=HARDWARE)
    assert [d.capability for d in plan.decisions] == ["printed_ocr"]


def test_router_gpu_request_falls_back_to_cpu_with_reason():
    hardware = HardwareInfo(cpu_name="c", logical_cores=4, ram_total_mb=1, os="w", python="3.12",
                            gpus=[GpuInfo("NVIDIA GeForce MX550", "NVIDIA", 2048)], onnx_providers=["CPUExecutionProvider"])
    plan = plan_routing([], EngineRegistry([ScriptedEngine()]), device_preference="gpu", hardware=hardware)
    assert plan.device == "cpu" and "GPU" in plan.device_reason


def test_router_without_engine_reports_no_engine():
    plan = plan_routing([], EngineRegistry([]), device_preference="auto", hardware=HARDWARE)
    assert plan.decisions[0].status == "no_engine"


def test_capability_catalog_is_honest():
    caps = {c.id: c for c in describe(EngineRegistry([ScriptedEngine()])).capabilities}
    assert len(caps) == 17
    assert caps["ffc"].status == "blocked"
    for missing in ("htr", "omr", "math", "vision", "llm_postprocess", "translation"):
        assert caps[missing].status == "not_installed"
    assert caps["printed_ocr"].status == "available" and "provisório" in caps["printed_ocr"].detail
    no_engine = {c.id: c for c in describe(EngineRegistry([])).capabilities}
    assert no_engine["printed_ocr"].status == "not_installed"


def test_settings_update_persists_only_editable(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    store.update({"retention": {"documents_days": 0}, "language": {"candidates": ["pt", "en"]}})
    assert store.current.retention.documents_days == 0
    reloaded = SettingsStore(tmp_path / "settings.json")
    assert reloaded.current.language.candidates == ["pt", "en"]
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert set(saved) == {"retention", "language"}


@pytest.mark.parametrize("changes", [
    {"server": {"port": 9999}},
    {"limits": {"max_upload_mb": 500}},
    {"processing": {"stage_timeout_seconds": 10}},
    {"processing": {"device": "quantum"}},
    {"language": {"candidates": ["xx"]}},
    {"language": {"candidates": []}},
    {"retention": {"results_days": 0}},
])
def test_settings_reject_invalid_or_locked(tmp_path, changes):
    store = SettingsStore(tmp_path / "settings.json")
    with pytest.raises(InvalidSettings):
        store.update(changes)
    assert not (tmp_path / "settings.json").exists()
