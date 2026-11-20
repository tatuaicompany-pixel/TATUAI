"""Compatibilidade do runtime PaddleOCR no Windows deste projeto (Fase 7).

Este módulo existe por três fatos medidos neste ambiente, não por precaução genérica:

1. **Caminho não-ASCII quebra o motor C++ do Paddle.** O projeto está em
   ``...\\Área de Trabalho\\LENS NEXT``; ``paddle_inference.create_predictor`` falha com
   ``json.exception.parse_error`` ao abrir pesos num caminho com acento. A contorno é apontar o
   cache de modelos para o caminho curto 8.3 (todo ASCII) do mesmo diretório.
2. **``tempfile.mkdtemp`` cria DACL restritiva.** O processo do sandbox não consegue escrever nos
   diretórios criados por ele; o download/extração de pesos falha com ``WinError 5``. A correção é
   criar o diretório com a DACL herdada.
3. **oneDNN do Paddle 3.3.1 quebra o detector PP-OCRv5/v6** (``ConvertPirAttribute2RuntimeAttribute
   not support``). O runtime roda com ``FLAGS_use_mkldnn=0`` e ``enable_mkldnn=False``.

Nada aqui instala pacotes, altera a aplicação ou troca pesos. Tudo é configuração de processo,
explicitamente registrada no relatório de ambiente.
"""

from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_ROOT = PROJECT_ROOT / ".lab_runtime"
RUNTIME_VERSION = "htr-runtime/1"


def _ascii_short_path(path: Path) -> Path:
    """Caminho curto 8.3 quando ele existe e é ASCII; senão devolve o original.

    O Paddle Inference no Windows não abre pesos sob caminho com caractere não-ASCII. O caminho
    curto aponta para o mesmo arquivo e evita o problema sem mover o projeto.
    """

    if os.name != "nt":
        return path
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        tamanho = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 32768)
        candidato = Path(buffer.value)
        if tamanho and candidato.exists() and str(candidato).isascii():
            return candidato
    except Exception:
        pass
    return path


def _patch_tempfile() -> bool:
    """Faz ``tempfile.mkdtemp`` herdar a DACL do diretório pai.

    Sem isso, o diretório temporário criado pelo PaddleX fica inacessível ao usuário restrito do
    sandbox e a extração dos pesos falha. A função é idempotente.
    """

    if getattr(tempfile, "_lens_next_patched", False):
        return True

    def mkdtemp(suffix: str | None = None, prefix: str | None = None, dir: str | None = None) -> str:
        base = dir or tempfile.gettempdir()
        nome = os.path.join(base, (prefix or "tmp") + uuid.uuid4().hex + (suffix or ""))
        os.makedirs(nome)
        return nome

    tempfile.mkdtemp = mkdtemp  # type: ignore[assignment]
    tempfile._lens_next_patched = True  # type: ignore[attr-defined]
    return True


@dataclass(frozen=True)
class RuntimePaths:
    project_root: str
    runtime_root: str
    cache_home: str
    cache_home_short: str
    temp_dir: str
    hf_home: str
    model_source: str
    tempfile_patched: bool
    ascii_short_path_used: bool
    mkldnn_disabled: bool

    def as_dict(self) -> dict:
        return asdict(self)


def prepare_paddle_runtime(*, cache_name: str = "paddlex_cache",
                           model_source: str | None = None) -> RuntimePaths:
    """Configura o processo para executar PaddleOCR e devolve o que foi aplicado.

    Deve ser chamado **antes** de importar ``paddleocr``/``paddlex``. É idempotente.
    """

    RUNTIME_ROOT.mkdir(parents=True, exist_ok=True)
    cache = RUNTIME_ROOT / cache_name
    tmp = RUNTIME_ROOT / "tmp"
    hf = RUNTIME_ROOT / "hf"
    for diretorio in (cache, tmp, hf):
        diretorio.mkdir(parents=True, exist_ok=True)

    cache_short = _ascii_short_path(cache)
    tmp_short = _ascii_short_path(tmp)
    hf_short = _ascii_short_path(hf)

    fonte = (model_source or os.environ.get("PADDLE_PDX_MODEL_SOURCE") or "huggingface").lower()
    os.environ["PADDLE_PDX_CACHE_HOME"] = str(cache_short)
    os.environ["PADDLE_PDX_MODEL_SOURCE"] = fonte
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    os.environ["FLAGS_use_mkldnn"] = "0"
    os.environ["TEMP"] = str(tmp_short)
    os.environ["TMP"] = str(tmp_short)
    os.environ["HF_HOME"] = str(hf_short)
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

    # O módulo tempfile já foi importado pelo interpretador: fixar o diretório em cache também.
    tempfile.tempdir = str(tmp_short)
    patch = _patch_tempfile()

    return RuntimePaths(
        project_root=str(PROJECT_ROOT),
        runtime_root=str(RUNTIME_ROOT),
        cache_home=str(cache),
        cache_home_short=str(cache_short),
        temp_dir=str(tmp_short),
        hf_home=str(hf_short),
        model_source=fonte,
        tempfile_patched=patch,
        ascii_short_path_used=(cache_short != cache),
        mkldnn_disabled=True,
    )


def ensure_utf8_stdio() -> None:
    """Saída UTF-8: os modelos chineses emitem ``，`` e o console cp1252 quebra a impressão."""

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:
            pass


def package_versions() -> dict[str, str | None]:
    from importlib import metadata

    nomes = ("paddleocr", "paddlepaddle", "paddlepaddle-gpu", "paddlex", "rapidocr",
             "onnxruntime", "opencv-python-headless", "opencv-python", "numpy", "pillow",
             "pytest", "psutil")
    resultado: dict[str, str | None] = {}
    for nome in nomes:
        try:
            resultado[nome] = metadata.version(nome)
        except metadata.PackageNotFoundError:
            resultado[nome] = None
    return resultado


__all__ = ["PROJECT_ROOT", "RUNTIME_ROOT", "RUNTIME_VERSION", "RuntimePaths", "ensure_utf8_stdio",
           "package_versions", "prepare_paddle_runtime"]
