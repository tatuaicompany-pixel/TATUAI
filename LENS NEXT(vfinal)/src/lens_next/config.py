"""Configuração: padrões versionados (config/default.toml) + preferências do usuário (settings.json).

Somente os campos de EDITABLE_FIELDS podem ser alterados pela interface. Rede, limites de entrada e
host nunca são editáveis remotamente (ADR-0006).
"""

from __future__ import annotations

import json
import threading
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .errors import InvalidSettings
from .paths import DEFAULT_CONFIG_FILE

SUPPORTED_LANGUAGE_CANDIDATES = ("pt", "en", "es", "fr", "de", "it")


class ServerSettings(BaseModel):
    host: Literal["127.0.0.1"] = "127.0.0.1"
    port: int = Field(8765, ge=1024, le=65535)


class LimitSettings(BaseModel):
    max_upload_mb: int = Field(50, ge=1, le=500)
    max_pdf_pages: int = Field(20, ge=1, le=500)
    max_image_megapixels: int = Field(80, ge=1, le=400)
    pdf_render_dpi: int = Field(200, ge=72, le=400)
    max_page_side_px: int = Field(4000, ge=500, le=12000)
    preview_max_side_px: int = Field(2000, ge=300, le=6000)


class ProcessingSettings(BaseModel):
    device: Literal["auto", "cpu", "gpu"] = "auto"
    model_idle_unload_minutes: int = Field(10, ge=0, le=1440)
    stage_timeout_seconds: int = Field(300, ge=10, le=7200)
    # Tarefas aguardando na fila (sem contar a que está em processamento). Protege contra acúmulo ilimitado,
    # por exemplo na captura automática pela câmera; acima do limite o envio é recusado com 429 queue_full.
    max_queued_jobs: int = Field(12, ge=1, le=500)


class LanguageSettings(BaseModel):
    candidates: list[str] = Field(default_factory=lambda: list(SUPPORTED_LANGUAGE_CANDIDATES))

    def model_post_init(self, __context: Any) -> None:
        unknown = [c for c in self.candidates if c not in SUPPORTED_LANGUAGE_CANDIDATES]
        if unknown:
            raise ValueError(f"idiomas não suportados pelo identificador: {unknown}")
        if not self.candidates:
            raise ValueError("selecione ao menos um idioma candidato")


class RetentionSettings(BaseModel):
    documents_days: int = Field(7, ge=0, le=3650)
    results_days: int = Field(90, ge=1, le=3650)


class SystemSettings(BaseModel):
    idle_shutdown_minutes: int = Field(5, ge=0, le=1440)


class LlmSettings(BaseModel):
    """Revisão textual por LLM remoto (Groq), opcional e sob demanda (ADR-0008).

    Desligada por padrão. Mesmo ligada, nada é enviado sem um clique de consentimento por documento; só o texto
    reconhecido é enviado (nunca a imagem). A chave da API nunca passa por aqui: vem do ambiente ou do cofre local.
    """

    enabled: bool = False
    mode: Literal["auto", "selective", "contextual"] = "auto"


class Settings(BaseModel):
    server: ServerSettings = Field(default_factory=ServerSettings)
    limits: LimitSettings = Field(default_factory=LimitSettings)
    processing: ProcessingSettings = Field(default_factory=ProcessingSettings)
    language: LanguageSettings = Field(default_factory=LanguageSettings)
    retention: RetentionSettings = Field(default_factory=RetentionSettings)
    system: SystemSettings = Field(default_factory=SystemSettings)
    llm: LlmSettings = Field(default_factory=LlmSettings)


EDITABLE_FIELDS: dict[str, tuple[str, ...]] = {
    "processing": ("device", "model_idle_unload_minutes"),
    "language": ("candidates",),
    "retention": ("documents_days", "results_days"),
    "system": ("idle_shutdown_minutes",),
    "llm": ("enabled", "mode"),
}


def load_defaults(path: Path = DEFAULT_CONFIG_FILE) -> dict[str, Any]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _merge_editable(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    merged = json.loads(json.dumps(base))
    for section, fields in EDITABLE_FIELDS.items():
        values = overrides.get(section)
        if not isinstance(values, dict):
            continue
        for name in fields:
            if name in values:
                merged.setdefault(section, {})[name] = values[name]
    return merged


class SettingsStore:
    """Mantém a configuração efetiva e persiste somente os campos editáveis."""

    def __init__(self, settings_file: Path, defaults_file: Path = DEFAULT_CONFIG_FILE):
        self._file = settings_file
        self._defaults = load_defaults(defaults_file)
        self._lock = threading.Lock()
        self._overrides = self._read_overrides()
        self._settings = self._build(self._overrides)

    def _read_overrides(self) -> dict[str, Any]:
        if not self._file.exists():
            return {}
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _build(self, overrides: dict[str, Any]) -> Settings:
        try:
            return Settings.model_validate(_merge_editable(self._defaults, overrides))
        except (ValidationError, ValueError) as exc:
            raise InvalidSettings("Configuração inválida.", details={"errors": str(exc)}) from exc

    @property
    def current(self) -> Settings:
        return self._settings

    def update(self, changes: dict[str, Any]) -> Settings:
        for section, values in changes.items():
            allowed = EDITABLE_FIELDS.get(section)
            if allowed is None or not isinstance(values, dict):
                raise InvalidSettings(f"Seção não editável: {section}")
            blocked = [name for name in values if name not in allowed]
            if blocked:
                raise InvalidSettings(f"Campos não editáveis em {section}: {', '.join(blocked)}")
        with self._lock:
            overrides = json.loads(json.dumps(self._overrides))
            for section, values in changes.items():
                overrides.setdefault(section, {}).update(values)
            settings = self._build(overrides)
            self._file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._file.with_suffix(".tmp")
            tmp.write_text(json.dumps(overrides, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._file)
            self._overrides = overrides
            self._settings = settings
            return settings
