from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel

from .common import CAPABILITIES_SCHEMA


class CapabilityStatus(StrEnum):
    AVAILABLE = "available"          # implementado e integrado (pode estar provisório; ver maturity do motor)
    PARTIAL = "partial"              # implementado com limitações declaradas
    NOT_INSTALLED = "not_installed"  # previsto na arquitetura, sem motor instalado
    PLANNED = "planned"              # previsto, ainda sem contrato de motor
    BLOCKED = "blocked"              # bloqueado por decisão (ex.: FFC sem definição original)


class EngineView(BaseModel):
    id: str
    name: str
    version: str
    capability: str
    maturity: str
    license: str
    model_ids: list[str]
    languages: list[str]
    devices: list[str]
    installed: bool
    loaded: bool
    detail: str


class CapabilityView(BaseModel):
    id: str
    subsystem: int
    name: str
    status: CapabilityStatus
    detail: str
    engines: list[str] = []


class CapabilitiesView(BaseModel):
    schema_version: str = CAPABILITIES_SCHEMA
    capabilities: list[CapabilityView]
    engines: list[EngineView]
