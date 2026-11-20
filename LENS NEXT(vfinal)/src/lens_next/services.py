"""Montagem dos serviços do núcleo (injeção explícita, sem estado global)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import SettingsStore
from .jobs import JobManager
from .llm_review import LlmReviewService
from .paths import RuntimePaths, default_models_dir
from .persistence import Store
from .postprocess.llm import GroqConfig, GroqTextPostProcessor
from .preprocessing import PagePreparer
from .recognition import EngineRegistry, build_default_registry
from .recognition.ppocrv5.store import ModelStore
from .system.hardware import HardwareInfo, detect_hardware
from .system.runtime import RuntimeState


@dataclass
class Services:
    paths: RuntimePaths
    settings: SettingsStore
    store: Store
    registry: EngineRegistry
    hardware: HardwareInfo
    jobs: JobManager
    runtime: RuntimeState
    preparer: PagePreparer | None = None
    llm: LlmReviewService | None = None


def build_services(paths: RuntimePaths, *, registry: EngineRegistry | None = None,
                   hardware: HardwareInfo | None = None, preparer: PagePreparer | None = None,
                   models_dir: Path | None = None,
                   llm_config_loader: Callable[[], GroqConfig] | None = None,
                   llm_processor_factory: Callable[[GroqConfig], GroqTextPostProcessor] | None = None) -> Services:
    """Monta os serviços. Com `registry` explícito (testes com dublês), o preparo de página só é ativado se
    um `preparer` também for passado; na montagem padrão ele usa os mesmos pesos dos motores.

    `llm_config_loader`/`llm_processor_factory` permitem testar a revisão por LLM com transporte simulado."""

    paths.ensure()
    settings = SettingsStore(paths.settings_file)
    store = Store(paths.database)
    if registry is None:
        models = models_dir or default_models_dir()
        registry = build_default_registry(models)
        preparer = preparer or PagePreparer(ModelStore(models))
    hardware = hardware or detect_hardware()
    jobs = JobManager(settings=settings, paths=paths, store=store, registry=registry, hardware=hardware,
                      preparer=preparer)
    llm = LlmReviewService(settings=settings, jobs=jobs, store=store,
                           config_loader=llm_config_loader or GroqConfig.from_env,
                           processor_factory=llm_processor_factory or GroqTextPostProcessor)
    return Services(paths=paths, settings=settings, store=store, registry=registry, hardware=hardware,
                    jobs=jobs, runtime=RuntimeState(), preparer=preparer, llm=llm)
