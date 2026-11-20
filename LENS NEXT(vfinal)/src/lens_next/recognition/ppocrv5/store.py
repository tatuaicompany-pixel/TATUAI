"""Armazenamento local dos pesos PP-OCRv5: verificação de integridade e download controlado.

* Local: `<runtime home>/models/<model_id>/inference.{onnx,yml}` — fora do OneDrive e do Git.
* `quick_status` confere presença e tamanho (barato; usado por `installed()` a cada consulta).
* `verify` confere SHA256 de todos os arquivos (usado pelo lançador e pelo comando `models verify`).
* `install` baixa somente o que falta ou está corrompido, da revisão fixada no manifesto, valida SHA256 e
  tamanho antes de mover o arquivo para o lugar definitivo (escrita atômica). Nada além de pesos sai ou entra:
  nenhum documento do usuário é transmitido.
"""

from __future__ import annotations

import hashlib
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import urlparse

from .manifest import MODELS, ModelSpec

ALLOWED_HOST = "huggingface.co"
_CHUNK = 1 << 20


class ModelIntegrityError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelStatus:
    model_id: str
    present: bool
    verified: bool | None  # None = não verificado por hash nesta consulta
    detail: str


def default_models_dir(home: Path) -> Path:
    return home / "models"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


class ModelStore:
    def __init__(self, root: Path):
        self.root = root

    def path(self, model_id: str, filename: str = "inference.onnx") -> Path:
        return self.root / model_id / filename

    # consulta -----------------------------------------------------------------------------
    def quick_status(self, model_id: str) -> ModelStatus:
        spec = MODELS[model_id]
        for filename, file_spec in spec.files.items():
            path = self.path(model_id, filename)
            if not path.is_file():
                return ModelStatus(model_id, False, None, f"{filename} ausente")
            if path.stat().st_size != file_spec.size:
                return ModelStatus(model_id, False, None, f"{filename} com tamanho inesperado")
        return ModelStatus(model_id, True, None, "presente")

    def missing(self, model_ids: Iterable[str]) -> list[str]:
        return [model_id for model_id in model_ids if not self.quick_status(model_id).present]

    def verify(self, model_id: str) -> ModelStatus:
        quick = self.quick_status(model_id)
        if not quick.present:
            return ModelStatus(model_id, False, False, quick.detail)
        for filename, file_spec in MODELS[model_id].files.items():
            if _sha256(self.path(model_id, filename)) != file_spec.sha256:
                return ModelStatus(model_id, True, False, f"{filename}: SHA256 divergente do manifesto")
        return ModelStatus(model_id, True, True, "íntegro (SHA256 conferido)")

    # instalação ---------------------------------------------------------------------------
    def install(self, model_ids: Iterable[str] | None = None, *, force: bool = False,
                on_progress: Callable[[str, str], None] | None = None,
                opener: Callable[[str], object] | None = None) -> list[str]:
        """Baixa os modelos ausentes ou corrompidos. Retorna os ids efetivamente baixados."""

        downloaded: list[str] = []
        for model_id in list(model_ids or MODELS):
            spec = MODELS[model_id]
            if not force and self.verify(model_id).verified:
                continue
            for filename in spec.files:
                self._download(spec, filename, opener=opener)
            downloaded.append(model_id)
            if on_progress:
                on_progress(model_id, "baixado e conferido")
        return downloaded

    def _download(self, spec: ModelSpec, filename: str, *, opener: Callable[[str], object] | None) -> None:
        url = spec.url(filename)
        if urlparse(url).hostname != ALLOWED_HOST:
            raise ModelIntegrityError(f"Origem não permitida: {url}")
        expected = spec.files[filename]
        target = self.path(spec.id, filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        digest = hashlib.sha256()
        size = 0
        open_url = opener or (lambda u: urllib.request.urlopen(u, timeout=120))  # noqa: S310 (host verificado)
        try:
            with open_url(url) as response, partial.open("wb") as handle:  # type: ignore[attr-defined]
                while chunk := response.read(_CHUNK):
                    handle.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
            if size != expected.size or digest.hexdigest() != expected.sha256:
                raise ModelIntegrityError(f"{spec.id}/{filename}: download não confere com o manifesto")
            os.replace(partial, target)
        finally:
            if partial.exists():
                partial.unlink()
