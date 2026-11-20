"""Orquestração multi-motor: cada capacidade executa somente nas regiões atribuídas.

Usa dublês controlados (não existem fora de tests/) para exercitar o despacho de forma
determinística. O motor real continua sendo exercitado em test_engine_real.py.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from PIL import Image

from lens_next.contracts import Region, RoutingSignal, Transformation
from lens_next.orchestrator import DETECTORS, Detection, DetectedRegion, Detector, plan_routing, run_detectors
from lens_next.orchestrator.detectors import full_page_regions
from lens_next.orchestrator.execution import execute_plan
from lens_next.recognition import EngineInfo, EngineRegistry, RawLine, RecognitionEngine
from lens_next.system.hardware import HardwareInfo

HARDWARE = HardwareInfo(cpu_name="test-cpu", logical_cores=4, ram_total_mb=16000, os="test", python="3.12",
                        gpus=[], onnx_providers=["CPUExecutionProvider"])
PAGE_SIZE = (800, 1000)


class FakeEngine(RecognitionEngine):
    """Motor controlado: devolve uma linha por chamada e registra o que recebeu."""

    def __init__(self, engine_id: str, capability: str, *, text: str = "linha",
                 fail_on: set[int] | None = None, local_box=(10.0, 20.0, 110.0, 50.0)):
        self.info = EngineInfo(id=engine_id, name=engine_id, version="fake/1", capability=capability,
                               maturity="provisional", license="n/a", model_ids=("none",), languages=("pt",),
                               devices=("cpu",), memory_estimate_mb=1)
        self.text = text
        self.fail_on = fail_on or set()
        self.local_box = local_box
        self.calls = 0
        self.load_count = 0
        self.received_sizes: list[tuple[int, int]] = []
        self._loaded = False

    def installed(self):
        return True, "dublê de teste"

    @property
    def loaded(self):
        return self._loaded

    def load(self, device):
        self.load_count += 1
        self._loaded = True

    def unload(self):
        self._loaded = False

    def recognize(self, image):
        index = self.calls
        self.calls += 1
        self.received_sizes.append((image.width, image.height))
        if index in self.fail_on:
            raise RuntimeError("falha simulada do motor")
        x0, y0, x1, y1 = self.local_box
        return [RawLine(f"{self.text}-{index}", 0.9, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))]


@dataclass
class FakePage:
    index: int
    image: Image.Image


def pages_factory(count: int = 1):
    def factory():
        return [FakePage(i, Image.new("RGB", PAGE_SIZE, "white")) for i in range(count)]
    return factory


def handwriting_detector(regions: tuple[DetectedRegion, ...], status="detected") -> tuple[Detector, ...]:
    """Dublê do detector de manuscrito: devolve as regiões previstas para cada página."""

    def detect(page_index, _image):
        da_pagina = tuple(r for r in regions if r.page_index == page_index)
        return Detection(status=status, detail="dublê de detector", regions=da_pagina, confidence=0.91,
                         method="dublê/1")

    replaced = Detector("handwriting", "Texto manuscrito", "htr", "handwriting",
                        "n/a", ("método de teste",), detect)
    return (replaced,) + tuple(d for d in DETECTORS if d.id != "handwriting")


def blank_pages(count: int = 1) -> list[Image.Image]:
    return [Image.new("RGB", PAGE_SIZE, "white") for _ in range(count)]


def build_plan(signals, registry, pages=1):
    base = full_page_regions([PAGE_SIZE] * pages, "printed_ocr")
    plan = plan_routing(signals, registry, device_preference="auto", hardware=HARDWARE, base_regions=base)
    regions = {r.id: r for r in base}
    for signal in signals:
        for region in signal.regions:
            regions[region.id] = region
    return plan, regions


def run(plan, regions, registry, *, pages=1, cancel_after=None, deadline=False, skip=frozenset()):
    calls = {"n": 0}

    def check_cancelled():
        calls["n"] += 1
        if cancel_after is not None and calls["n"] > cancel_after:
            raise KeyboardInterrupt("cancelado")

    return execute_plan(plan, registry=registry, regions_by_id=regions, page_iter=pages_factory(pages),
                        base_capability="printed_ocr", skip_pages=set(skip),
                        deadline_check=lambda: deadline, check_cancelled=check_cancelled)


# --------------------------------------------------------------------------------------- despacho

def test_executa_todas_as_capacidades_selecionadas_e_nao_so_o_ocr():
    ocr, htr = FakeEngine("ocr", "printed_ocr", text="impresso"), FakeEngine("htr", "htr", text="manuscrito")
    registry = EngineRegistry([ocr, htr], max_loaded=2)
    signals = run_detectors(blank_pages(), handwriting_detector((DetectedRegion(0, (100, 200, 400, 300), 0.9, "traço"),)))
    plan, regions = build_plan(signals, registry)

    assert {d.capability: d.status for d in plan.decisions} == {"printed_ocr": "selected", "htr": "selected"}
    report = run(plan, regions, registry)

    executadas = {(r.capability, r.region_id, r.status) for r in report.runs_by_page[0]}
    assert ("printed_ocr", "p1-full", "ok") in executadas
    assert ("htr", "p1-handwriting-1", "ok") in executadas
    assert ocr.calls == 1 and htr.calls == 1


def test_motor_especializado_recebe_apenas_o_recorte_da_regiao():
    ocr, htr = FakeEngine("ocr", "printed_ocr"), FakeEngine("htr", "htr")
    registry = EngineRegistry([ocr, htr], max_loaded=2)
    signals = run_detectors(blank_pages(), handwriting_detector((DetectedRegion(0, (100, 200, 400, 300), 0.9, "traço"),)))
    plan, regions = build_plan(signals, registry)
    run(plan, regions, registry)

    assert ocr.received_sizes == [PAGE_SIZE]          # capacidade base: página inteira (região declarada)
    assert htr.received_sizes == [(300, 100)]          # 400-100 x 300-200: só a região


def test_coordenadas_da_regiao_voltam_para_o_sistema_da_pagina():
    htr = FakeEngine("htr", "htr", text="manuscrito", local_box=(10.0, 20.0, 110.0, 50.0))
    registry = EngineRegistry([FakeEngine("ocr", "printed_ocr", text="impresso"), htr], max_loaded=2)
    signals = run_detectors(blank_pages(), handwriting_detector((DetectedRegion(0, (100, 200, 400, 300), 0.9, "traço"),)))
    plan, regions = build_plan(signals, registry)
    report = run(plan, regions, registry)

    manuscritas = [raw for raw in report.raw_by_page[0] if raw.text.startswith("manuscrito")]
    xs = [x for raw in manuscritas for x, _ in raw.polygon]
    ys = [y for raw in manuscritas for _, y in raw.polygon]
    assert min(xs) == 110.0 and min(ys) == 220.0       # 100+10 e 200+20


# ------------------------------------------------------------------------------- sem varredura cega

def test_capacidade_com_motor_mas_sem_regiao_nao_executa():
    htr = FakeEngine("htr", "htr")
    registry = EngineRegistry([FakeEngine("ocr", "printed_ocr"), htr], max_loaded=2)
    sinal_sem_regiao = RoutingSignal(detector_id="handwriting", name="Texto manuscrito", status="detected",
                                     detail="detectado por outro meio", regions=[])
    plan, regions = build_plan([sinal_sem_regiao], registry)

    decisao = next(d for d in plan.decisions if d.capability == "htr")
    assert decisao.status == "no_region" and decisao.engine_id == "htr"
    assert any("nenhuma região delimitada" in item for item in plan.limitations)

    report = run(plan, regions, registry)
    assert htr.calls == 0, "motor sem região não pode ser executado sobre a página inteira"


def test_detector_positivo_sem_regiao_nao_vira_rota():
    signals = run_detectors(blank_pages(), handwriting_detector(()))
    sinal = next(s for s in signals if s.detector_id == "handwriting")
    assert sinal.status == "not_detected"
    assert "sem região delimitada" in sinal.detail


def test_detectores_nao_instalados_continuam_indisponiveis():
    """Só o de manuscrito está implementado; os outros três permanecem indisponíveis."""

    signals = {s.detector_id: s for s in run_detectors(blank_pages())}
    assert {s.status for i, s in signals.items() if i != "handwriting"} == {"unavailable"}
    assert signals["handwriting"].status == "not_detected"   # examinou a página em branco e nada achou
    assert signals["handwriting"].method == "handwriting-strokes/1"
    assert all(not s.regions for s in signals.values())


def test_sem_paginas_o_detector_fica_indisponivel_e_nao_nega_conteudo():
    sinal = next(s for s in run_detectors([]) if s.detector_id == "handwriting")
    assert sinal.status == "unavailable"
    assert "nenhuma página" in sinal.detail


# ------------------------------------------------------------------------- resiliência e controle

def test_falha_em_uma_regiao_nao_derruba_as_demais():
    htr = FakeEngine("htr", "htr", fail_on={0})
    ocr = FakeEngine("ocr", "printed_ocr")
    registry = EngineRegistry([ocr, htr], max_loaded=2)
    signals = run_detectors(blank_pages(), handwriting_detector((
        DetectedRegion(0, (100, 200, 400, 300), 0.9, "r1"),
        DetectedRegion(0, (100, 400, 400, 500), 0.9, "r2"),
    )))
    plan, regions = build_plan(signals, registry)
    report = run(plan, regions, registry)

    htr_runs = sorted((r.region_id, r.status) for r in report.runs_by_page[0] if r.capability == "htr")
    assert htr_runs == [("p1-handwriting-1", "failed"), ("p1-handwriting-2", "ok")]
    assert any(r.capability == "printed_ocr" and r.status == "ok" for r in report.runs_by_page[0])
    assert 0 in report.base_ok_pages


def test_tempo_limite_marca_regioes_como_puladas_sem_chamar_o_motor():
    ocr = FakeEngine("ocr", "printed_ocr")
    registry = EngineRegistry([ocr], max_loaded=1)
    plan, regions = build_plan(run_detectors([]), registry)
    report = run(plan, regions, registry, deadline=True)

    assert ocr.calls == 0
    assert report.timed_out is True
    assert [r.status for r in report.runs_by_page[0]] == ["skipped"]


def test_cancelamento_interrompe_a_execucao():
    ocr = FakeEngine("ocr", "printed_ocr")
    registry = EngineRegistry([ocr], max_loaded=1)
    plan, regions = build_plan(run_detectors([]), registry, pages=3)
    base = full_page_regions([PAGE_SIZE] * 3, "printed_ocr")
    regions = {r.id: r for r in base}
    plan.decisions[0].region_ids = [r.id for r in base]

    with pytest.raises(KeyboardInterrupt):
        run(plan, regions, registry, pages=3, cancel_after=2)
    assert ocr.calls < 3


def test_agrupa_por_motor_para_respeitar_o_limite_de_memoria():
    ocr, htr = FakeEngine("ocr", "printed_ocr"), FakeEngine("htr", "htr")
    registry = EngineRegistry([ocr, htr], max_loaded=1)
    detector = handwriting_detector((
        DetectedRegion(0, (100, 200, 400, 300), 0.9, "r1"),
        DetectedRegion(1, (100, 200, 400, 300), 0.9, "r2"),
    ))
    signals = run_detectors(blank_pages(2), detector)
    base = full_page_regions([PAGE_SIZE] * 2, "printed_ocr")
    plan = plan_routing(signals, registry, device_preference="auto", hardware=HARDWARE, base_regions=base)
    regions = {r.id: r for r in base}
    for signal in signals:
        for region in signal.regions:
            regions[region.id] = region

    run(plan, regions, registry, pages=2)
    # Duas páginas por motor: agrupado por motor, cada um carrega uma única vez mesmo com max_loaded=1.
    assert ocr.load_count == 1 and htr.load_count == 1
    assert ocr.calls == 2 and htr.calls == 2


def test_resumo_por_motor_registra_regioes_e_capacidade():
    ocr, htr = FakeEngine("ocr", "printed_ocr"), FakeEngine("htr", "htr")
    registry = EngineRegistry([ocr, htr], max_loaded=2)
    signals = run_detectors(blank_pages(), handwriting_detector((DetectedRegion(0, (100, 200, 400, 300), 0.9, "r1"),)))
    plan, regions = build_plan(signals, registry)
    report = run(plan, regions, registry)

    por_capacidade = {s.capability: s for s in report.summaries}
    assert set(por_capacidade) == {"printed_ocr", "htr"}
    assert por_capacidade["htr"].regions == 1 and por_capacidade["htr"].pages == 1
    assert por_capacidade["printed_ocr"].status == "ok"


# ------------------------------------------------------------------------------------- contratos

def test_transformacao_aceita_os_tres_destinos():
    for destino in ("processed", "llm_corrected", "translated"):
        t = Transformation(id="t", step="s", version="v", description="d", deterministic=True,
                           applied_to=destino, changes=0, input_sha256="a", output_sha256="b")
        assert t.applied_to == destino


def test_regiao_de_pagina_inteira_declara_origem():
    regioes = full_page_regions([PAGE_SIZE], "printed_ocr")
    assert len(regioes) == 1
    assert regioes[0].source == "full_page" and regioes[0].bbox == (0.0, 0.0, 800.0, 1000.0)
    assert isinstance(regioes[0], Region)
