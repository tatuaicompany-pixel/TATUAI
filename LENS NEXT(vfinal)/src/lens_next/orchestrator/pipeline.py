"""Pipeline documental (pipeline/1) executado pelo orquestrador para cada tarefa.

Etapas: validação → qualidade + preparo da página (orientação, contraste) → escrita (visual) → detecção +
roteamento → reconhecimento (com identificação de escrita por sondagem, quando o motor oferece) →
reconstrução (layout, texto processado, escrita/idioma pelo texto) → finalização.

Cancelamento e timeout são cooperativos: verificados entre etapas e entre páginas. Uma inferência já
iniciada em uma página não é interrompida (limitação declarada).
"""

from __future__ import annotations

import hashlib
import json
import platform
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from .. import __version__
from ..acquisition.loader import LoadedDocument, encode_preview, open_document
from ..config import Settings
from ..contracts import (
    CacheInfo,
    DocumentInfo,
    DocumentResult,
    EngineRun,
    PageResult,
    PageScriptDetection,
    ResultMetrics,
    ScriptCandidate,
    ScriptReport,
    Stage,
    TextVariants,
)
from ..errors import EngineFailure
from ..language import LANGUAGE_METHOD, SCRIPT_METHOD, identify_language, identify_scripts
from ..layout import LAYOUT_VERSION, order_page
from ..logging_setup import get_logger
from ..postprocess import compose_processed_text
from ..preprocessing import PREPROCESS_METHOD, PagePlan, PagePreparer, recognition_input, upright
from ..quality import QUALITY_METHOD, analyze_quality
from ..recognition import EngineRegistry
from ..recognition.base import PageScriptAnalysis
from ..recognition.ppocrv5.manifest import RECOGNIZERS
from ..system.hardware import HardwareInfo
from .detectors import full_page_regions, merge_signals, run_detectors, run_visual_script_detector
from .execution import EXECUTION_VERSION, execute_plan
from .router import BASE_CAPABILITY, ROUTER_VERSION, plan_routing

PIPELINE_VERSION = "pipeline/1"
UNCERTAINTY_THRESHOLD = 0.80
# A revisão por LLM nunca roda dentro do pipeline de OCR: é sob demanda, depois do resultado (ADR-0008).
LLM_NOT_REQUESTED = ("Não solicitada. A revisão por LLM (Groq) é opcional, posterior ao OCR e exige consentimento "
                     "por documento.")
CONFIDENCE_KIND = (
    "Média das probabilidades do reconhecedor por linha, ponderada pelo número de caracteres. "
    "Não calibrada: não equivale a taxa de acerto (CER/WER exigem ground truth)."
)

log = get_logger("orchestrator.pipeline")


class PipelineContext(Protocol):
    job_id: str

    def enter_stage(self, stage: Stage, detail: str | None = None) -> None: ...
    def finish_stage(self, status: str = "done", detail: str | None = None) -> None: ...
    def set_progress(self, done: int, total: int) -> None: ...
    def set_document(self, loaded: LoadedDocument) -> None: ...
    def check_cancelled(self) -> None: ...
    def find_cached(self, sha256: str, fingerprint: str) -> tuple[DocumentResult, str] | None: ...


@dataclass
class PipelineInput:
    original_path: Path
    pages_dir: Path
    document_name: str
    source: str
    created_at: str
    script_hint: str = "auto"  # escrita escolhida pelo usuário; "auto" = identificação automática


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def pipeline_fingerprint(settings: Settings, registry: EngineRegistry, *, script_hint: str = "auto",
                         preparer: PagePreparer | None = None) -> str:
    engines = sorted((e.info.id, e.info.version, e.info.model_ids) for e in registry.all() if e.installed()[0])
    payload = {
        "app": __version__, "pipeline": PIPELINE_VERSION, "router": ROUTER_VERSION, "layout": LAYOUT_VERSION,
        "execution": EXECUTION_VERSION,
        "engines": engines, "dpi": settings.limits.pdf_render_dpi, "max_side": settings.limits.max_page_side_px,
        "languages": settings.language.candidates, "device": settings.processing.device,
        "uncertainty": UNCERTAINTY_THRESHOLD, "script_hint": script_hint or "auto",
        "preprocess": [PREPROCESS_METHOD, bool(preparer and preparer.orientation_available)],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=list).encode()).hexdigest()[:16]


def _timed(timings: dict[str, float], stage: Stage, started: float) -> None:
    timings[stage.value] = round((time.perf_counter() - started) * 1000, 1)


def run_pipeline(
    ctx: PipelineContext,
    data: PipelineInput,
    *,
    settings: Settings,
    registry: EngineRegistry,
    hardware: HardwareInfo,
    preparer: PagePreparer | None = None,
) -> DocumentResult:
    job_started = time.perf_counter()
    timings: dict[str, float] = {}
    warnings: list[str] = []

    # 1. Validação profunda
    started = time.perf_counter()
    ctx.enter_stage(Stage.VALIDATING)
    loaded = open_document(data.original_path, settings.limits)
    ctx.set_document(loaded)
    warnings.extend(loaded.warnings)
    ctx.finish_stage(detail=f"{loaded.format.label} · {loaded.page_count} página(s)")
    _timed(timings, Stage.VALIDATING, started)
    ctx.check_cancelled()

    document = DocumentInfo(
        name=data.document_name, media_type=loaded.format.media_type, extension=loaded.format.extension,
        size_bytes=loaded.size_bytes, sha256=loaded.sha256, page_count=loaded.page_count,
        source=data.source,  # type: ignore[arg-type]
    )
    script_hint = data.script_hint or "auto"
    fingerprint = pipeline_fingerprint(settings, registry, script_hint=script_hint, preparer=preparer)

    cached = ctx.find_cached(loaded.sha256, fingerprint)
    if cached is not None:
        return _from_cache(ctx, cached, data, document, timings, job_started)

    # 2. Qualidade visual (e prévias para o visualizador)
    started = time.perf_counter()
    ctx.enter_stage(Stage.ANALYZING_QUALITY)
    data.pages_dir.mkdir(parents=True, exist_ok=True)
    pages: list[PageResult] = []
    page_signals: list[list] = []
    plans: dict[int, PagePlan] = {}
    detection_ms = 0.0
    for page in loaded.pages():
        ctx.check_cancelled()
        quality = analyze_quality(page.image)
        # Preparo adaptativo: orientação da página (só com confiança alta) e contraste (só se baixo).
        page_plan = preparer.plan(page.image, quality) if preparer is not None else None
        if page_plan is not None:
            plans[page.index] = page_plan
        image = upright(page.image, page_plan)
        # Os detectores examinam a imagem já decodificada (e endireitada) aqui: não há segunda aquisição.
        detection_started = time.perf_counter()
        page_signals.append(run_detectors([image], first_index=page.index))
        detection_ms += (time.perf_counter() - detection_started) * 1000
        (data.pages_dir / f"page-{page.index + 1}.png").write_bytes(
            encode_preview(image, settings.limits.preview_max_side_px)
        )
        pages.append(PageResult(
            index=page.index, width_px=image.width, height_px=image.height, status="ok",
            quality=quality, image_available=True, preprocessing=page_plan.report if page_plan else None,
        ))
        ctx.set_progress(len(pages), loaded.page_count)
        if len(pages) >= loaded.page_count:
            break
    timings["detection"] = round(detection_ms, 1)
    levels = [p.quality.level for p in pages if p.quality]
    quality_level = "poor" if "poor" in levels else "fair" if "fair" in levels else "good" if levels else None
    ctx.finish_stage(detail=f"Qualidade geral: {quality_level}")
    _timed(timings, Stage.ANALYZING_QUALITY, started)

    # 3. Identificação visual de escrita
    started = time.perf_counter()
    ctx.enter_stage(Stage.IDENTIFYING_SCRIPT)
    base_engines = registry.installed_for(BASE_CAPABILITY)
    base_engine = base_engines[0] if base_engines else None
    if base_engine is not None and base_engine.info.script_options:
        if script_hint != "auto" and script_hint in base_engine.info.script_options:
            label = RECOGNIZERS[script_hint].label if script_hint in RECOGNIZERS else script_hint
            ctx.finish_stage(detail=f"Escrita escolhida manualmente: {label}.")
        else:
            ctx.finish_stage(detail=("Identificação visual por sondagem com os reconhecedores de cada escrita "
                                     "(probe-ctc/1), feita sobre as linhas detectadas durante o reconhecimento."))
    else:
        visual_signal = run_visual_script_detector([])
        ctx.finish_stage(status="skipped", detail=visual_signal.detail)
    if script_hint != "auto" and (base_engine is None or script_hint not in base_engine.info.script_options):
        warnings.append(f"Escolha manual de escrita '{script_hint}' ignorada: o motor de OCR disponível não "
                        f"oferece reconhecedores por escrita.")
    _timed(timings, Stage.IDENTIFYING_SCRIPT, started)
    ctx.check_cancelled()

    # 4. Detecção de características + roteamento automático
    started = time.perf_counter()
    ctx.enter_stage(Stage.SELECTING_ENGINES)
    signals = merge_signals(page_signals)
    base_regions = full_page_regions([(page.width_px, page.height_px) for page in pages], BASE_CAPABILITY)
    plan = plan_routing(signals, registry, device_preference=settings.processing.device, hardware=hardware,
                        base_regions=base_regions)
    regions_by_id = {region.id: region for region in base_regions}
    for signal in signals:
        for region in signal.regions:
            regions_by_id[region.id] = region
    regions_by_page: dict[int, list] = {}
    for region in regions_by_id.values():
        regions_by_page.setdefault(region.page_index, []).append(region)
    for page_result in pages:
        page_result.regions = regions_by_page.get(page_result.index, [])
    selected = [d for d in plan.decisions if d.status == "selected"]
    detectados = [s for s in signals if s.status == "detected"]
    ctx.finish_stage(detail=", ".join(d.detail for d in selected) or "Nenhum motor disponível")
    if detectados:
        log.info("tarefa %s: detectores positivos %s", ctx.job_id,
                 {s.detector_id: len(s.regions) for s in detectados})
    _timed(timings, Stage.SELECTING_ENGINES, started)
    ctx.check_cancelled()

    base_decision = next((d for d in plan.decisions if d.capability == BASE_CAPABILITY), None)
    if base_decision is None or base_decision.engine_id is None:
        raise EngineFailure("Nenhum motor de OCR impresso está instalado. Verifique a instalação em Configurações.")

    # 5. Reconhecimento — o orquestrador despacha TODAS as decisões selecionadas, cada motor
    #    somente nas regiões que lhe foram atribuídas (ver orchestrator/execution.py).
    started = time.perf_counter()
    ctx.enter_stage(Stage.RECOGNIZING)
    ctx.set_progress(0, loaded.page_count)
    timeout = settings.processing.stage_timeout_seconds
    done_pages: set[int] = set()

    def _deadline_reached() -> bool:
        return time.perf_counter() - started > timeout

    def _page_done(index: int) -> None:
        done_pages.add(index)
        ctx.set_progress(len(done_pages), loaded.page_count)

    class _PreparedPage:
        __slots__ = ("index", "image")

        def __init__(self, index: int, image) -> None:
            self.index = index
            self.image = image

    def _prepared_pages():
        for loaded_page in loaded.pages():
            yield _PreparedPage(loaded_page.index, recognition_input(loaded_page.image, plans.get(loaded_page.index)))

    report = execute_plan(
        plan,
        registry=registry,
        regions_by_id=regions_by_id,
        page_iter=_prepared_pages,
        base_capability=BASE_CAPABILITY,
        skip_pages={page.index for page in pages if page.status != "ok"},
        deadline_check=_deadline_reached,
        check_cancelled=ctx.check_cancelled,
        on_page_done=_page_done,
        script_hint=None if script_hint == "auto" else script_hint,
    )

    for page_result in pages:
        runs = report.runs_by_page.get(page_result.index, [])
        page_result.engine_runs.extend(runs)
        analysis = report.script_by_page.get(page_result.index)
        if analysis is not None:
            page_result.script_detection = _script_detection(analysis)
        base_runs = [run for run in runs if run.capability == BASE_CAPABILITY]
        if page_result.index in report.base_ok_pages:
            page_result.status = "ok"
            page_result.selected_engine_id = next((r.engine_id for r in base_runs if r.status == "ok"), None)
        elif any(run.status == "skipped" for run in base_runs) or not base_runs:
            page_result.status = "skipped"
            page_result.error = f"Página não processada: tempo limite de {timeout} s da etapa excedido."
        else:
            page_result.status = "failed"
            page_result.error = "Falha do motor ao reconhecer esta página."

    if report.timed_out:
        warnings.append(f"Tempo limite de reconhecimento ({timeout} s) excedido; páginas restantes não processadas.")
    for decision in plan.decisions:
        if decision.status == "no_region":
            warnings.append(f"{decision.capability_name}: {decision.detail}")
    pages_ok = sum(1 for p in pages if p.status == "ok")
    recognized_detail = f"{pages_ok} de {len(pages)} página(s) reconhecida(s)"
    visual_labels = sorted({p.script_detection.script_label for p in pages
                            if p.script_detection and p.script_detection.script_label
                            and p.script_detection.status != "no_text"})
    if visual_labels:
        recognized_detail += " · escrita: " + ", ".join(visual_labels)
    ctx.finish_stage(status="done" if pages_ok else "failed", detail=recognized_detail)
    _timed(timings, Stage.RECOGNIZING, started)
    if pages_ok == 0:
        raise EngineFailure("Nenhuma página pôde ser reconhecida.")
    ctx.check_cancelled()

    # 6. Reconstrução documental
    started = time.perf_counter()
    ctx.enter_stage(Stage.RECONSTRUCTING)
    for page_result in pages:
        ordered = order_page(report.raw_by_page.get(page_result.index, []), page_result.index, UNCERTAINTY_THRESHOLD)
        for line, origin in zip(ordered.lines, ordered.origins):
            owner = report.owner_of_raw.get(id(origin))
            if owner is not None:
                owner.lines.append(line)
        page_result.blocks = ordered.blocks
        page_result.text_raw = "\n".join(line.text for line in ordered.lines)
    raw_text = "\n\n".join(p.text_raw for p in pages if p.status == "ok")
    processed, transformations = compose_processed_text(raw_text, [p.blocks for p in pages if p.status == "ok"])
    scripts = _with_visual(identify_scripts(raw_text), pages)
    if pages_ok and not raw_text.strip():
        warnings.append("Nenhum texto foi detectado na imagem. Verifique se o documento está visível, nítido e "
                        "bem iluminado.")
    for page_result in pages:
        detection = page_result.script_detection
        if detection is not None and detection.status in ("ambiguous", "undetermined"):
            warnings.append(f"Página {page_result.index + 1}: {detection.detail}")
    language = identify_language(raw_text, settings.language.candidates, scripts)
    ctx.finish_stage(detail=f"{sum(len(p.blocks) for p in pages)} bloco(s) de texto")
    _timed(timings, Stage.RECONSTRUCTING, started)

    # 7. Finalização: métricas e proveniência
    started = time.perf_counter()
    ctx.enter_stage(Stage.FINALIZING)
    all_lines = [line for p in pages for run in p.engine_runs for line in run.lines]
    weighted = [(line.confidence, len(line.text)) for line in all_lines if line.confidence is not None and line.text]
    total_chars = sum(weight for _, weight in weighted)
    confidence = round(sum(c * w for c, w in weighted) / total_chars, 4) if total_chars else None
    states = set(report.model_states)
    model_state = "not_used" if not states else states.pop() if len(states) == 1 else "mixed"
    partial_reasons = [p for p in pages if p.status != "ok"]
    missing_capabilities = [d for d in plan.decisions if d.status in ("no_engine", "no_region")]
    status = "partial" if partial_reasons or missing_capabilities else "completed"
    _timed(timings, Stage.FINALIZING, started)
    result = DocumentResult(
        job_id=ctx.job_id,
        status=status,  # type: ignore[arg-type]
        created_at=data.created_at,
        completed_at=_now(),
        document=document,
        pages=pages,
        text=TextVariants(
            raw=raw_text, processed=processed,
            llm_status=LLM_NOT_REQUESTED,
            translation_status="Indisponível: nenhum motor de tradução instalado.",
        ),
        transformations=transformations,
        language=language,
        scripts=scripts,
        quality_level=quality_level,  # type: ignore[arg-type]
        routing=plan,
        engines_run=report.summaries,
        metrics=ResultMetrics(
            char_count=len(processed.replace("\n", "")),
            word_count=len(processed.split()),
            line_count=len(all_lines),
            page_count=len(pages),
            pages_ok=pages_ok,
            engine_confidence=confidence,
            confidence_kind=CONFIDENCE_KIND,
            uncertain_lines=sum(1 for line in all_lines if line.uncertain),
            uncertainty_threshold=UNCERTAINTY_THRESHOLD,
            latency_ms_total=round((time.perf_counter() - job_started) * 1000, 1),
            latency_ms_by_stage=timings,
            cache=CacheInfo(result="miss", model=model_state),  # type: ignore[arg-type]
        ),
        provenance={
            "app_version": __version__, "pipeline": PIPELINE_VERSION, "router": ROUTER_VERSION,
            "layout": LAYOUT_VERSION, "quality": QUALITY_METHOD, "scripts": SCRIPT_METHOD,
            "language": LANGUAGE_METHOD, "fingerprint": fingerprint, "python": platform.python_version(),
            "execution": EXECUTION_VERSION, "preprocessing": PREPROCESS_METHOD, "script_hint": script_hint,
            "engines": [{"id": summary.engine_id, "version": summary.version, "capability": summary.capability,
                         "maturity": summary.maturity, "regions": summary.regions}
                        for summary in report.summaries],
        },
        warnings=warnings,
    )
    ctx.finish_stage(detail="Resultado registrado")
    return result


def _from_cache(ctx: PipelineContext, cached: tuple[DocumentResult, str], data: PipelineInput,
                document: DocumentInfo, timings: dict[str, float], job_started: float) -> DocumentResult:
    previous, source_job = cached
    for stage in (Stage.ANALYZING_QUALITY, Stage.IDENTIFYING_SCRIPT, Stage.SELECTING_ENGINES,
                  Stage.RECOGNIZING, Stage.RECONSTRUCTING):
        ctx.enter_stage(stage)
        ctx.finish_stage(status="skipped", detail="Resultado reutilizado do cache (mesmo arquivo e mesma configuração).")
    ctx.enter_stage(Stage.FINALIZING)
    previews_available = data.pages_dir.is_dir() and any(data.pages_dir.glob("page-*.png"))
    result = previous.model_copy(deep=True)
    result.job_id = ctx.job_id
    result.created_at = data.created_at
    result.completed_at = _now()
    result.document = document
    for page in result.pages:
        page.image_available = previews_available and (data.pages_dir / f"page-{page.index + 1}.png").is_file()
    result.metrics.cache = CacheInfo(result="hit", result_source_job=source_job, model="not_used")
    # A revisão por LLM é por tarefa e por consentimento: não é herdada do resultado em cache.
    result.text.llm_corrected = None
    result.text.llm_status = LLM_NOT_REQUESTED
    result.llm_correction = None
    result.transformations = [t for t in result.transformations if t.applied_to != "llm_corrected"]
    result.metrics.latency_ms_by_stage = timings
    result.metrics.latency_ms_total = round((time.perf_counter() - job_started) * 1000, 1)
    ctx.finish_stage(detail="Resultado reutilizado do cache")
    return result


def _script_detection(analysis: PageScriptAnalysis) -> PageScriptDetection:
    def label(key: str | None) -> str | None:
        return RECOGNIZERS[key].label if key in RECOGNIZERS else key

    return PageScriptDetection(
        method=analysis.method, mode=analysis.mode,  # type: ignore[arg-type]
        status=analysis.status,  # type: ignore[arg-type]
        script=analysis.script if analysis.status != "no_text" else None,
        script_label=label(analysis.script) if analysis.status != "no_text" else None,
        secondary=list(analysis.secondary),
        candidates=[ScriptCandidate(script=c.script, label=label(c.script) or c.script, score=c.score,
                                    lines_won=c.lines_won) for c in analysis.candidates],
        margin=analysis.margin, probe_lines=analysis.probe_lines, informative_lines=analysis.informative_lines,
        lines_flipped=analysis.lines_flipped, detail=analysis.detail,
    )


def _with_visual(report: ScriptReport, pages: list[PageResult]) -> ScriptReport:
    """Acrescenta ao relatório textual de escritas o resumo da identificação visual por página."""

    detections = [p.script_detection for p in pages if p.script_detection is not None]
    if not detections:
        return report
    statuses = {d.status for d in detections}
    used: list[str] = []
    for page in pages:
        for run in page.engine_runs:
            for line in run.lines:
                if line.script and line.script not in used:
                    used.append(line.script)
    if statuses == {"no_text"}:
        status = "no_text"
    elif "manual" in statuses:
        status = "manual"
    elif "undetermined" in statuses:
        status = "undetermined"
    elif "ambiguous" in statuses:
        status = "ambiguous"
    elif len(used) > 1:
        status = "mixed"
    else:
        status = "identified"
    details = []
    for page in pages:
        if page.script_detection is not None:
            prefix = f"Página {page.index + 1}: " if len(pages) > 1 else ""
            details.append(prefix + page.script_detection.detail)
    report.visual_identification = status  # type: ignore[assignment]
    report.visual_method = detections[0].method
    report.visual_scripts = used
    report.visual_detail = " ".join(details)
    return report


def page_preview_path(pages_dir: Path, index: int) -> Path:
    return pages_dir / f"page-{index + 1}.png"


__all__ = ["PIPELINE_VERSION", "PipelineContext", "PipelineInput", "run_pipeline", "pipeline_fingerprint",
           "UNCERTAINTY_THRESHOLD", "page_preview_path"]
