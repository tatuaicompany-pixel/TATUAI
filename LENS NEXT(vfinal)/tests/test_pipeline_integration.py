"""Pipeline completo em memória: o orquestrador despacha e o resultado preserva a proveniência.

Exercita `run_pipeline` sem a camada HTTP, com dublês de motor e de detector (só em tests/).
Complementa test_api.py, que cobre o mesmo caminho através da API com o motor real.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from lens_next.config import Settings
from lens_next.contracts import RoutingSignal, Stage
from lens_next.errors import JobCancelled
from lens_next.orchestrator import DetectedRegion, Detection, Detector, pipeline as pipeline_module
from lens_next.orchestrator.detectors import DETECTORS
from lens_next.orchestrator.pipeline import PipelineInput, run_pipeline
from lens_next.recognition import EngineRegistry

from .test_orchestrator_engines import HARDWARE, FakeEngine

PAGE = (800, 1000)


class Ctx:
    def __init__(self, job_id: str = "job-teste", cancel_at: int | None = None):
        self.job_id = job_id
        self.stages: list[Stage] = []
        self.progress: list[tuple[int, int]] = []
        self.cancel_at = cancel_at
        self._checks = 0

    def enter_stage(self, stage, detail=None):
        self.stages.append(stage)

    def finish_stage(self, status="done", detail=None):
        return None

    def set_progress(self, done, total):
        self.progress.append((done, total))

    def set_document(self, loaded):
        self.document = loaded

    def check_cancelled(self):
        self._checks += 1
        if self.cancel_at is not None and self._checks >= self.cancel_at:
            raise JobCancelled("cancelado no teste")

    def find_cached(self, sha256, fingerprint):
        return None


@pytest.fixture
def document(tmp_path: Path) -> PipelineInput:
    original = tmp_path / "documento.png"
    Image.new("RGB", PAGE, "white").save(original)
    return PipelineInput(original_path=original, pages_dir=tmp_path / "pages", document_name="documento.png",
                         source="upload", created_at="2026-10-31T00:00:00+00:00")


def _patch_handwriting(monkeypatch, regions: tuple[DetectedRegion, ...] | None, *, status="detected"):
    """Instala um detector de manuscrito controlado no pipeline (dublê de teste)."""

    if regions is None:
        def fake_run_detectors(_pages, *, first_index=0):
            return [RoutingSignal(detector_id="handwriting", name="Texto manuscrito", status="detected",
                                  detail="detectado sem região (dublê)", regions=[])]
    else:
        def detect(page_index, _image):
            da_pagina = tuple(r for r in regions if r.page_index == page_index)
            return Detection(status=status, detail="dublê de detector", regions=da_pagina, confidence=0.9)

        detector = Detector("handwriting", "Texto manuscrito", "htr", "handwriting", "n/a", (), detect)
        others = tuple(d for d in DETECTORS if d.id != "handwriting")

        def fake_run_detectors(pages, *, first_index=0):
            from lens_next.orchestrator.detectors import run_detectors as real
            return real(pages, (detector,) + others, first_index=first_index)

    monkeypatch.setattr(pipeline_module, "run_detectors", fake_run_detectors)


def run(document, registry, ctx=None):
    return run_pipeline(ctx or Ctx(), document, settings=Settings(), registry=registry, hardware=HARDWARE)


def test_pipeline_so_com_ocr_registra_regiao_de_pagina_inteira(document):
    ocr = FakeEngine("ocr", "printed_ocr", text="impresso")
    result = run(document, EngineRegistry([ocr], max_loaded=1))

    assert result.status == "completed"
    page = result.pages[0]
    assert page.status == "ok" and page.selected_engine_id == "ocr"
    assert [r.source for r in page.regions] == ["full_page"]
    assert [(r.capability, r.region_id, r.status) for r in page.engine_runs] == [("printed_ocr", "p1-full", "ok")]
    assert page.engine_runs[0].lines and page.text_raw.startswith("impresso")
    assert [s.capability for s in result.engines_run] == ["printed_ocr"]
    assert result.engines_run[0].regions == 1


def test_pipeline_executa_ocr_e_htr_quando_ha_regiao(document, monkeypatch):
    _patch_handwriting(monkeypatch, (DetectedRegion(0, (100, 600, 500, 700), 0.9, "traço contínuo"),))
    ocr = FakeEngine("ocr", "printed_ocr", text="impresso", local_box=(10, 20, 300, 60))
    htr = FakeEngine("htr", "htr", text="manuscrito", local_box=(5, 10, 200, 40))
    result = run(document, EngineRegistry([ocr, htr], max_loaded=2))

    page = result.pages[0]
    executadas = {(r.capability, r.region_id, r.status) for r in page.engine_runs}
    assert executadas == {("printed_ocr", "p1-full", "ok"), ("htr", "p1-handwriting-1", "ok")}
    assert ocr.calls == 1 and htr.calls == 1
    assert htr.received_sizes == [(400, 100)], "o motor de manuscrito só pode receber a região"

    # Texto reconstruído na ordem da página: impresso (y≈20) antes do manuscrito (y≈610).
    assert page.text_raw.splitlines() == ["impresso-0", "manuscrito-0"]
    assert {s.capability for s in result.engines_run} == {"printed_ocr", "htr"}

    # Cada linha pertence a exatamente um motor, sem identificadores repetidos.
    ids = [line.id for r in page.engine_runs for line in r.lines]
    assert len(ids) == len(set(ids)) == 2
    assert result.metrics.line_count == 2


def test_sinal_positivo_sem_regiao_nao_aciona_motor(document, monkeypatch):
    """Um detector que diz "há manuscrito" sem dizer onde não pode acionar motor algum.

    Acionar exigiria entregar a página inteira ao motor de manuscrito — a varredura indiscriminada
    que a etapa 1 eliminou. O sinal é rebaixado e a capacidade não entra no plano.
    """

    _patch_handwriting(monkeypatch, None)
    ocr = FakeEngine("ocr", "printed_ocr", text="impresso")
    htr = FakeEngine("htr", "htr")
    result = run(document, EngineRegistry([ocr, htr], max_loaded=2))

    assert htr.calls == 0
    assert all(d.capability != "htr" for d in result.routing.decisions)
    sinal = next(s for s in result.routing.signals if s.detector_id == "handwriting")
    assert sinal.status == "not_detected" and not sinal.regions


def test_pipeline_isola_falha_de_regiao_especializada(document, monkeypatch):
    _patch_handwriting(monkeypatch, (DetectedRegion(0, (100, 600, 500, 700), 0.9, "traço"),))
    ocr = FakeEngine("ocr", "printed_ocr", text="impresso")
    htr = FakeEngine("htr", "htr", fail_on={0})
    result = run(document, EngineRegistry([ocr, htr], max_loaded=2))

    page = result.pages[0]
    assert page.status == "ok", "falha de capacidade secundária não invalida a página"
    htr_run = next(r for r in page.engine_runs if r.capability == "htr")
    assert htr_run.status == "failed" and htr_run.error == "RuntimeError"
    assert page.text_raw.startswith("impresso")


def test_pipeline_propaga_cancelamento(document):
    ocr = FakeEngine("ocr", "printed_ocr")
    with pytest.raises(JobCancelled):
        run(document, EngineRegistry([ocr], max_loaded=1), ctx=Ctx(cancel_at=4))


def test_proveniencia_lista_todos_os_motores_executados(document, monkeypatch):
    _patch_handwriting(monkeypatch, (DetectedRegion(0, (100, 600, 500, 700), 0.9, "traço"),))
    result = run(document, EngineRegistry(
        [FakeEngine("ocr", "printed_ocr"), FakeEngine("htr", "htr")], max_loaded=2))

    engines = result.provenance["engines"]
    assert {e["capability"] for e in engines} == {"printed_ocr", "htr"}
    assert result.provenance["execution"] == "execution/1"


# ------------------------------------------------- caminho completo com manuscrito real (corpus)

CORPUS = Path.home() / "OneDrive" / "Área de Trabalho" / "dataset" / "lines"


def _pagina_manuscrita_real(destino: Path) -> tuple[Path, list[tuple[int, int]]]:
    """Grava uma página A4 com linhas manuscritas reais em posições conhecidas.

    Corpus local sob CC BY-NC-ND 4.0: aberto e medido localmente, nunca copiado para o repositório.
    A composição existe apenas no diretório temporário do teste.
    """

    import glob
    import random as _random

    import numpy as np
    from lens_next.detection import handwriting as hw

    arquivos = sorted(glob.glob(str(CORPUS / "*" / "*" / "*.png")))
    escolhidas: list[Image.Image] = []
    for caminho in _random.Random(4).sample(arquivos, min(len(arquivos), 60)):
        imagem = Image.open(caminho).convert("RGB")
        if hw.detect(0, imagem).status == "detected":
            escolhidas.append(imagem)
        if len(escolhidas) == 2:
            break
    if len(escolhidas) < 2:
        pytest.skip("corpus sem duas linhas mensuráveis")

    fundo = int(np.median(np.asarray(escolhidas[0].convert("L"))))
    pagina = Image.new("RGB", (1654, 2339), (fundo, fundo, fundo))
    posicoes = []
    for indice, linha in enumerate(escolhidas):
        escala = min(1.0, (1654 - 300) / linha.width)
        if escala < 1.0:
            linha = linha.resize((int(linha.width * escala), int(linha.height * escala)), Image.LANCZOS)
        y = 400 + indice * 600
        pagina.paste(linha, (150, y))
        posicoes.append((y, y + linha.height))
    pagina.save(destino)
    return destino, posicoes


@pytest.fixture
def documento_manuscrito(tmp_path: Path) -> tuple[PipelineInput, list[tuple[int, int]]]:
    if not CORPUS.is_dir():
        pytest.skip("corpus de manuscrito real não disponível nesta máquina")
    caminho, posicoes = _pagina_manuscrita_real(tmp_path / "manuscrito.png")
    entrada = PipelineInput(original_path=caminho, pages_dir=tmp_path / "pages",
                            document_name="manuscrito.png", source="upload",
                            created_at="2026-11-01T00:00:00+00:00")
    return entrada, posicoes


def test_caminho_completo_imagem_detector_roteador_executor_motor_reconstrucao(documento_manuscrito):
    """Imagem real → detector real → região → roteador → executor → motor → reconstrução.

    O único dublê é o motor de HTR: o LENS NEXT ainda não tem motor de manuscrito instalado, e
    simular o reconhecimento seria inventar resultado. Tudo antes dele é o código de produção.
    """

    entrada, posicoes = documento_manuscrito
    ocr = FakeEngine("ocr", "printed_ocr", text="impresso")
    htr = FakeEngine("htr", "htr", text="manuscrito", local_box=(5, 10, 200, 40))
    resultado = run(entrada, EngineRegistry([ocr, htr], max_loaded=2))

    pagina = resultado.pages[0]

    # 1. o detector real recebeu a imagem e produziu regiões
    sinal = next(s for s in resultado.routing.signals if s.detector_id == "handwriting")
    assert sinal.status == "detected", sinal.detail
    assert sinal.method == "handwriting-strokes/1"
    assert sinal.regions

    # 2. cada linha colada é coberta, e nenhuma região aparece fora delas
    def intersecta(regiao, faixa) -> bool:
        y_topo, y_base = faixa
        return not (regiao.bbox[3] < y_topo or regiao.bbox[1] > y_base)

    for faixa in posicoes:
        assert any(intersecta(r, faixa) for r in sinal.regions), f"linha {faixa} sem região"
    for regiao in sinal.regions:
        assert any(intersecta(regiao, f) for f in posicoes), f"região {regiao.bbox} fora das linhas"
        assert regiao.evidence and regiao.confidence is not None

    # 3. o roteador escolheu a capacidade e amarrou as regiões à decisão
    decisao = next(d for d in resultado.routing.decisions if d.capability == "htr")
    assert decisao.status == "selected" and decisao.engine_id == "htr"
    assert decisao.region_ids == [r.id for r in sinal.regions]

    # 4. o executor chamou o motor uma vez por região, só com o recorte
    execucoes = [r for r in pagina.engine_runs if r.capability == "htr"]
    assert len(execucoes) == len(sinal.regions) and all(r.status == "ok" for r in execucoes)
    assert htr.calls == len(sinal.regions)
    assert all(tamanho != (1654, 2339) for tamanho in htr.received_sizes), "motor recebeu a página inteira"

    # 5. as coordenadas voltaram ao sistema da página e a reconstrução preservou tudo
    for execucao in execucoes:
        regiao = next(r for r in sinal.regions if r.id == execucao.region_id)
        for linha in execucao.lines:
            assert regiao.bbox[0] <= linha.bbox[0] <= regiao.bbox[2]
            assert regiao.bbox[1] <= linha.bbox[1] <= regiao.bbox[3] + 50
    assert "manuscrito" in pagina.text_raw and "impresso" in pagina.text_raw
    assert {s.capability for s in resultado.engines_run} == {"printed_ocr", "htr"}


def test_pagina_impressa_real_nao_gera_regiao_de_manuscrito(document):
    """Contraprova: sem evidência de manuscrito, o sistema não inventa região."""

    from PIL import ImageDraw, ImageFont

    imagem = Image.new("RGB", (1654, 2339), "white")
    desenho = ImageDraw.Draw(imagem)
    try:
        fonte = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 30)
    except OSError:
        fonte = ImageFont.load_default()
    for indice in range(18):
        desenho.text((110, 150 + indice * 57), "O relatorio anual foi aprovado pela assembleia.",
                     fill="black", font=fonte)
    imagem.save(document.original_path)

    htr = FakeEngine("htr", "htr")
    resultado = run(document, EngineRegistry([FakeEngine("ocr", "printed_ocr"), htr], max_loaded=2))

    sinal = next(s for s in resultado.routing.signals if s.detector_id == "handwriting")
    assert sinal.status == "not_detected" and not sinal.regions
    assert all(d.capability != "htr" for d in resultado.routing.decisions)
    assert htr.calls == 0


def test_sem_motor_de_htr_a_limitacao_fica_explicita(documento_manuscrito):
    """Estado real do produto: há detecção, não há motor. Isso precisa aparecer, não sumir."""

    entrada, _ = documento_manuscrito
    resultado = run(entrada, EngineRegistry([FakeEngine("ocr", "printed_ocr")], max_loaded=1))

    decisao = next(d for d in resultado.routing.decisions if d.capability == "htr")
    assert decisao.status == "no_engine" and decisao.engine_id is None
    assert any("sem motor instalado" in item for item in resultado.routing.limitations)
    assert resultado.status == "partial"
