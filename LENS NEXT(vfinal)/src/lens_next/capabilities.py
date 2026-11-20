"""Fonte única de verdade sobre o estado real dos 17 subsistemas previstos no M0.

A interface exibe este catálogo; nenhum controle de recurso ausente pode aparecer como funcional.
"""

from __future__ import annotations

from dataclasses import dataclass

from .contracts import CapabilitiesView, CapabilityStatus, CapabilityView, EngineView
from .layout.reading_order import LAYOUT_LIMITATION
from .recognition import EngineRegistry
from .recognition.ppocrv5.manifest import LANGUAGE_LIMITS, RECOGNIZERS, UNSUPPORTED_SCRIPTS, VALIDATION, VALIDATION_SOURCE
from .recognition.ppocrv5.script_router import ROUTER_METHOD


@dataclass(frozen=True)
class CapabilitySpec:
    id: str
    subsystem: int
    name: str
    status: CapabilityStatus
    detail: str
    engine_capability: str | None = None


CATALOG: tuple[CapabilitySpec, ...] = (
    CapabilitySpec("acquisition", 1, "Aquisição documental", CapabilityStatus.PARTIAL,
                   "Upload, arrastar e soltar, colar (Ctrl+V) e câmera do navegador; PNG, JPG, BMP, TIFF, WEBP e PDF. "
                   "Captura contínua, multipágina e seleção de área: planejadas."),
    CapabilitySpec("quality", 2, "Análise visual e qualidade", CapabilityStatus.PARTIAL,
                   "Medidas objetivas (brilho, contraste, nitidez, resolução). Classificação heurística não calibrada."),
    CapabilitySpec("language_script", 3, "Identificação de idiomas e escritas", CapabilityStatus.PARTIAL,
                   "Escrita por faixas Unicode do texto reconhecido; idioma por palavras-função (pt, en, es, fr, de, it). "
                   "Identificação visual de escrita antes do OCR: não instalada."),
    CapabilitySpec("printed_ocr", 4, "OCR impresso", CapabilityStatus.NOT_INSTALLED,
                   "Reconhecimento de texto impresso.", engine_capability="printed_ocr"),
    CapabilitySpec("htr", 5, "ICR/HTR manuscrito", CapabilityStatus.NOT_INSTALLED,
                   "Nenhum modelo de manuscrito instalado. Depende de modelo com licença compatível ou dados próprios autorizados.",
                   engine_capability="htr"),
    CapabilitySpec("omr", 6, "OMR", CapabilityStatus.NOT_INSTALLED,
                   "Nenhum motor instalado. Decisão pendente: marcas/gabaritos (Optical Mark) e/ou partituras (Optical Music).",
                   engine_capability="omr"),
    CapabilitySpec("math", 7, "Reconhecimento matemático", CapabilityStatus.NOT_INSTALLED,
                   "Nenhum motor de fórmulas instalado.", engine_capability="math"),
    CapabilitySpec("vision", 8, "Inteligência visual e visão computacional", CapabilityStatus.NOT_INSTALLED,
                   "Nenhum modelo de visão instalado (figuras, fotos, diagramas).", engine_capability="vision"),
    CapabilitySpec("ffc", 9, "FFC", CapabilityStatus.BLOCKED,
                   "Bloqueado até a recuperação da definição original. Nenhuma implementação por suposição."),
    CapabilitySpec("llm_postprocess", 10, "Pós-processamento linguístico por LLM", CapabilityStatus.NOT_INSTALLED,
                   "Nenhum LLM local instalado. Revisão remota opcional pela Groq (só texto, sob demanda, consentimento "
                   "por documento) em Configurações › Serviços remotos. Correções nunca substituem o texto bruto."),
    CapabilitySpec("translation", 11, "Tradução", CapabilityStatus.NOT_INSTALLED,
                   "Nenhum motor de tradução instalado."),
    CapabilitySpec("layout", 12, "Layout e reconstrução documental", CapabilityStatus.PARTIAL, LAYOUT_LIMITATION),
    CapabilitySpec("orchestrator", 13, "Orquestrador central", CapabilityStatus.AVAILABLE,
                   "router/1: detectores → capacidades necessárias → motores disponíveis, com limitações registradas."),
    CapabilitySpec("accessibility_tts", 14, "Acessibilidade e TTS", CapabilityStatus.PARTIAL,
                   "Leitura por voz com vozes locais do sistema (via navegador), pausa, retomada e navegação por blocos. "
                   "Exportação de áudio: não implementada."),
    CapabilitySpec("export", 15, "Exportação", CapabilityStatus.AVAILABLE, "TXT, JSON (lens.result/1) e DOCX."),
    CapabilitySpec("evaluation", 16, "Avaliação e benchmarks", CapabilityStatus.PLANNED,
                   "Protocolo em elaboração no LAB (ambiente separado). A aplicação não exibe CER/WER sem ground truth."),
    CapabilitySpec("security_storage", 17, "Segurança, privacidade e armazenamento", CapabilityStatus.PARTIAL,
                   "Somente 127.0.0.1; bloqueio de requisições de outras origens; logs sem conteúdo; retenção configurável; "
                   "nenhuma transmissão remota. Isolamento por sessão de usuário: planejado."),
)

CAPABILITY_NAMES = {spec.id: spec.name for spec in CATALOG}


def describe(registry: EngineRegistry) -> CapabilitiesView:
    engines = []
    for engine in registry.all():
        installed, detail = engine.installed()
        info = engine.info
        engines.append(EngineView(
            id=info.id, name=info.name, version=info.version, capability=info.capability, maturity=info.maturity,
            license=info.license, model_ids=list(info.model_ids), languages=list(info.languages),
            devices=list(info.devices), installed=installed, loaded=engine.loaded, detail=detail,
        ))
    capabilities = []
    for spec in CATALOG:
        status, detail, engine_ids = spec.status, spec.detail, []
        if spec.engine_capability:
            installed = registry.installed_for(spec.engine_capability)
            engine_ids = [engine.info.id for engine in installed]
            if installed:
                provisional = any(engine.info.maturity != "approved" for engine in installed)
                status = CapabilityStatus.AVAILABLE
                detail = f"{spec.detail} Motor: {installed[0].info.name}" + (
                    " — provisório, benchmark e auditoria pendentes." if provisional else "."
                )
        if spec.id == "language_script" and _script_engine(registry) is not None:
            detail = ("Escrita: identificação visual antes de ler todas as linhas, por sondagem com os reconhecedores "
                      f"PP-OCRv5 de cada escrita ({ROUTER_METHOD}), com escolha manual opcional; também pelas faixas "
                      "Unicode do texto reconhecido. Idioma por palavras-função (pt, en, es, fr, de, it).")
        capabilities.append(CapabilityView(
            id=spec.id, subsystem=spec.subsystem, name=spec.name, status=status, detail=detail, engines=engine_ids,
        ))
    return CapabilitiesView(capabilities=capabilities, engines=engines)


def _script_engine(registry: EngineRegistry):
    engines = registry.installed_for("printed_ocr")
    if engines and engines[0].info.script_options:
        return engines[0]
    return None


def script_catalog(registry: EngineRegistry) -> dict:
    """Escritas que o usuário pode escolher manualmente, com disponibilidade e estado de validação medido."""

    engine = _script_engine(registry)
    options: list[dict] = [{
        "key": "auto", "label": "Automática (recomendado)", "available": engine is not None,
        "languages": "identificação visual entre as escritas instaladas", "model_id": None,
        "validation": None, "validation_detail": None, "note": "",
    }]
    if engine is not None:
        available = set(engine.available_scripts()) if hasattr(engine, "available_scripts") else set(
            engine.info.script_options)
        for key in engine.info.script_options:
            spec = RECOGNIZERS.get(key)
            if spec is None:
                continue
            status, summary = VALIDATION.get(key, ("not_validated", "Validação pendente."))
            options.append({
                "key": key, "label": spec.label, "available": key in available, "languages": spec.languages,
                "model_id": spec.model_id, "validation": status, "validation_detail": summary, "note": spec.note,
            })
    return {
        "engine_id": engine.info.id if engine else None,
        "manual_selection": engine is not None,
        "method": ROUTER_METHOD if engine else None,
        "options": options,
        "unsupported": [{"script": script, "label": label} for script, label in UNSUPPORTED_SCRIPTS.items()],
        "language_limits": [dict(item) for item in LANGUAGE_LIMITS] if engine else [],
        "validation_source": VALIDATION_SOURCE if engine else None,
        "detail": ("Escritas sem reconhecedor convencional oficial instalado não são anunciadas como suportadas."
                   if engine else "O motor de OCR disponível não oferece reconhecedores por escrita."),
    }


def allowed_script_hints(registry: EngineRegistry) -> set[str]:
    return {option["key"] for option in script_catalog(registry)["options"] if option["available"]}
