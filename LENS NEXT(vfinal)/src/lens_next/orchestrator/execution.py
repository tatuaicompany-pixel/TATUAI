"""Execução das decisões do roteador, região a região (execution/1).

Cada decisão `selected` do plano traz as regiões em que o motor correspondente deve atuar. Aqui elas
são executadas. Princípios:

* **Nenhuma varredura indiscriminada.** Um motor só recebe a imagem das regiões que lhe foram
  atribuídas. A capacidade base recebe a página inteira porque essa é a sua região declarada
  (`source="full_page"`); qualquer outra capacidade precisa de região vinda de detector.
* **Concorrência respeitando a memória.** O registro mantém no máximo `max_loaded` motores
  carregados (LRU). Executar página a página trocando de motor provocaria carga e descarga a cada
  página, então o trabalho é agrupado por motor: carrega uma vez, percorre suas regiões, segue.
* **Cancelamento e tempo limite cooperativos**, verificados entre regiões e entre páginas.
* **Falha isolada por região**: o erro de uma região não derruba a página nem as demais capacidades.
* **Proveniência individual**: cada execução vira um `EngineRun` com capacidade, região, dispositivo,
  latência e estado do modelo.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field, replace
from typing import Callable, Iterable, Protocol

from ..contracts import EngineRun, EngineRunSummary, Region, RoutingPlan
from ..logging_setup import get_logger
from ..recognition import EngineRegistry, RawLine
from ..recognition.base import PageScriptAnalysis

EXECUTION_VERSION = "execution/1"

log = get_logger("orchestrator.execution")


class LoadedPage(Protocol):
    index: int
    image: object  # PIL.Image.Image


@dataclass
class _RunRecord:
    page_index: int
    run: EngineRun
    raw_lines: list[RawLine]


@dataclass
class ExecutionReport:
    runs_by_page: dict[int, list[EngineRun]] = field(default_factory=lambda: defaultdict(list))
    raw_by_page: dict[int, list[RawLine]] = field(default_factory=lambda: defaultdict(list))
    owner_of_raw: dict[int, EngineRun] = field(default_factory=dict)
    summaries: list[EngineRunSummary] = field(default_factory=list)
    model_states: set[str] = field(default_factory=set)
    timed_out: bool = False
    base_ok_pages: set[int] = field(default_factory=set)
    script_by_page: dict[int, PageScriptAnalysis] = field(default_factory=dict)


def _offset(raw: RawLine, dx: float, dy: float) -> RawLine:
    """Converte as coordenadas de um recorte para as coordenadas da página."""

    if dx == 0.0 and dy == 0.0:
        return raw
    return replace(raw, polygon=tuple((x + dx, y + dy) for x, y in raw.polygon))


def execute_plan(
    plan: RoutingPlan,
    *,
    registry: EngineRegistry,
    regions_by_id: dict[str, Region],
    page_iter: Callable[[], Iterable[LoadedPage]],
    base_capability: str,
    skip_pages: set[int],
    deadline_check: Callable[[], bool],
    check_cancelled: Callable[[], None],
    on_page_done: Callable[[int], None] | None = None,
    script_hint: str | None = None,
) -> ExecutionReport:
    """`script_hint` (escrita escolhida pelo usuário) só é repassado à capacidade base e só a motores que
    declaram a escrita em `info.script_options`; os demais motores nunca o recebem."""

    report = ExecutionReport()
    selected = [d for d in plan.decisions if d.status == "selected" and d.engine_id]
    # A capacidade base primeiro: é ela que define o estado da página e o texto de referência.
    selected.sort(key=lambda d: (d.capability != base_capability, d.capability))

    for decision in selected:
        engine = registry.get(decision.engine_id or "")
        if engine is None:
            continue
        regions = [regions_by_id[rid] for rid in decision.region_ids if rid in regions_by_id]
        if not regions:
            continue
        by_page: dict[int, list[Region]] = defaultdict(list)
        for region in regions:
            by_page[region.page_index].append(region)

        records: list[_RunRecord] = []
        latency_total = 0.0
        failed = 0
        for page in page_iter():
            if page.index not in by_page:
                continue
            check_cancelled()
            if page.index in skip_pages:
                continue
            if deadline_check():
                report.timed_out = True
                for region in by_page[page.index]:
                    records.append(_RunRecord(page.index, _skipped_run(engine, decision, plan.device, region,
                                                                      "Tempo limite da etapa excedido."), []))
                continue
            for region in by_page[page.index]:
                check_cancelled()
                started = time.perf_counter()
                try:
                    state = registry.acquire(engine, plan.device)
                    report.model_states.add(state)
                    image = page.image
                    dx = dy = 0.0
                    if region.source != "full_page":
                        x0, y0, x1, y1 = _clamp(region.bbox, image.width, image.height)  # type: ignore[attr-defined]
                        if x1 - x0 < 2 or y1 - y0 < 2:
                            records.append(_RunRecord(page.index, _skipped_run(
                                engine, decision, plan.device, region,
                                "Região menor que o mínimo utilizável após recorte."), []))
                            continue
                        image = image.crop((x0, y0, x1, y1))  # type: ignore[attr-defined]
                        dx, dy = float(x0), float(y0)
                    hint = None
                    if (decision.capability == base_capability and script_hint
                            and script_hint in engine.info.script_options):
                        hint = script_hint
                    output = engine.recognize_page(image, script_hint=hint)
                    raw_lines = [_offset(raw, dx, dy) for raw in output.lines]
                    if decision.capability == base_capability and output.script is not None:
                        report.script_by_page[page.index] = output.script
                    run = EngineRun(
                        engine_id=engine.info.id, engine_version=engine.info.version,
                        model_ids=list(output.model_ids or engine.info.model_ids), device=plan.device, status="ok",
                        latency_ms=round((time.perf_counter() - started) * 1000, 1), model_state=state,
                        capability=decision.capability, region_id=region.id,
                    )
                    latency_total += run.latency_ms
                    records.append(_RunRecord(page.index, run, raw_lines))
                    if decision.capability == base_capability:
                        report.base_ok_pages.add(page.index)
                except Exception as exc:  # falha isolada por região
                    log.warning("falha de %s na região %s: %s", engine.info.id, region.id, type(exc).__name__)
                    failed += 1
                    run = EngineRun(
                        engine_id=engine.info.id, engine_version=engine.info.version,
                        model_ids=list(engine.info.model_ids), device=plan.device, status="failed",
                        latency_ms=round((time.perf_counter() - started) * 1000, 1),
                        model_state="warm" if engine.loaded else "cold",
                        capability=decision.capability, region_id=region.id,
                        error=type(exc).__name__,
                    )
                    latency_total += run.latency_ms
                    records.append(_RunRecord(page.index, run, []))
            if on_page_done is not None and decision.capability == base_capability:
                on_page_done(page.index)

        for record in records:
            report.runs_by_page[record.page_index].append(record.run)
            for raw in record.raw_lines:
                report.raw_by_page[record.page_index].append(raw)
                report.owner_of_raw[id(raw)] = record.run

        pages_touched = {r.page_index for r in records}
        ok_runs = sum(1 for r in records if r.run.status == "ok")
        status = "ok" if ok_runs and not failed else "partial" if ok_runs else "failed"
        report.summaries.append(EngineRunSummary(
            engine_id=engine.info.id, name=engine.info.name, version=engine.info.version,
            capability=decision.capability, status=status, maturity=engine.info.maturity,
            pages=len(pages_touched), latency_ms=round(latency_total, 1), device=plan.device,
            regions=len(records),
        ))
    return report


def _clamp(bbox: tuple[float, float, float, float], width: int, height: int) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = bbox
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    return (max(0, int(x0)), max(0, int(y0)), min(width, int(round(x1))), min(height, int(round(y1))))


def _skipped_run(engine, decision, device: str, region: Region, reason: str) -> EngineRun:
    return EngineRun(
        engine_id=engine.info.id, engine_version=engine.info.version, model_ids=list(engine.info.model_ids),
        device=device, status="skipped", latency_ms=0.0,
        model_state="warm" if engine.loaded else "cold",
        capability=decision.capability, region_id=region.id, error=reason,
    )


__all__ = ["EXECUTION_VERSION", "ExecutionReport", "execute_plan"]
