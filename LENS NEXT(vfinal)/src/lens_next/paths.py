"""Localização do código e dos dados de execução.

Os dados de execução (documentos, resultados, logs, venv, perfil do navegador) ficam fora do
OneDrive e fora de %LOCALAPPDATA% — ver ADR-0002. O local pode ser sobreposto por LENS_NEXT_HOME.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

# No executável compilado (PyInstaller), frontend/ e config/ ficam na pasta de recursos do pacote (sys._MEIPASS).
PROJECT_ROOT = Path(getattr(sys, "_MEIPASS")) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]
FRONTEND_DIR = PROJECT_ROOT / "frontend"
DEFAULT_CONFIG_FILE = PROJECT_ROOT / "config" / "default.toml"


def default_runtime_home() -> Path:
    override = os.environ.get("LENS_NEXT_HOME")
    if override:
        return Path(override)
    return Path.home() / ".tatuai" / "lens-next"


def default_models_dir() -> Path:
    """Pesos dos modelos: recurso da máquina, compartilhado entre pastas de execução (como o venv).

    Fica em `<runtime home padrão>/models` (fora do OneDrive e do Git); sobreposto por LENS_NEXT_MODELS.
    """

    override = os.environ.get("LENS_NEXT_MODELS")
    if override:
        return Path(override)
    return default_runtime_home() / "models"


@dataclass(frozen=True)
class RuntimePaths:
    home: Path

    @property
    def data(self) -> Path:
        return self.home / "data"

    @property
    def documents(self) -> Path:
        return self.data / "documents"

    @property
    def results(self) -> Path:
        return self.data / "results"

    @property
    def database(self) -> Path:
        return self.data / "lens-next.sqlite3"

    @property
    def settings_file(self) -> Path:
        return self.data / "settings.json"

    @property
    def logs(self) -> Path:
        return self.home / "logs"

    @property
    def run(self) -> Path:
        return self.home / "run"

    @property
    def run_file(self) -> Path:
        return self.run / "server.json"

    @property
    def cache(self) -> Path:
        return self.home / "cache"

    def ensure(self) -> None:
        for directory in (self.data, self.documents, self.results, self.logs, self.run, self.cache):
            directory.mkdir(parents=True, exist_ok=True)

    def job_documents(self, job_id: str) -> Path:
        return self.documents / job_id

    def job_result(self, job_id: str) -> Path:
        return self.results / f"{job_id}.json"
