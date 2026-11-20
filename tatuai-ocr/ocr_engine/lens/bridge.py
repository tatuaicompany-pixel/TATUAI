"""Localiza o pacote `lens_next` (TATU'AI LENS NEXT) e a pasta de pesos dos modelos.

Ordem de busca do código:
1. já importável (venv com `pip install -e "LENS NEXT(vfinal)"` ou executável PyInstaller que o embutiu);
2. variável de ambiente ``LENS_NEXT_SRC`` apontando para a pasta ``src`` do LENS NEXT;
3. pasta irmã ``LENS NEXT(vfinal)/src`` em algum diretório acima deste arquivo (layout da Área de Trabalho).

Ordem de busca dos pesos:
1. ``LENS_NEXT_MODELS``;
2. pasta ``lens_models`` embutida no executável;
3. padrão do LENS NEXT: ``%USERPROFILE%\\.tatuai\\lens-next\\models``.

Nada aqui carrega modelos: só resolve caminhos e importa módulos leves.
"""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Iterator, Optional, Tuple

LENS_FOLDER_NAME = "LENS NEXT(vfinal)"
BUNDLED_MODELS_DIR = "lens_models"

_lock = threading.Lock()
_state: Optional[Tuple[bool, str]] = None


def _bundle_dir() -> Optional[Path]:
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass) if meipass else None


def _candidate_src_dirs() -> Iterator[Path]:
    env = os.environ.get("LENS_NEXT_SRC")
    if env:
        yield Path(env)
    here = Path(__file__).resolve()
    for parent in here.parents:
        yield parent / LENS_FOLDER_NAME / "src"


def ensure_importable() -> Tuple[bool, str]:
    """(ok, detalhe). Resultado memorizado: a busca no disco acontece uma vez por processo."""

    global _state
    with _lock:
        if _state is not None:
            return _state
        try:
            import lens_next  # noqa: F401

            _state = (True, f"lens_next em {Path(lens_next.__file__).parent}")
            return _state
        except ImportError:
            pass
        for src in _candidate_src_dirs():
            if (src / "lens_next" / "__init__.py").is_file():
                if str(src) not in sys.path:
                    sys.path.append(str(src))
                break
        try:
            import lens_next  # noqa: F401
        except ImportError as exc:
            _state = (False, f"pacote lens_next não encontrado ({exc}); defina LENS_NEXT_SRC")
            return _state
        _state = (True, f"lens_next em {Path(lens_next.__file__).parent}")
        return _state


def models_dir() -> Path:
    env = os.environ.get("LENS_NEXT_MODELS")
    if env:
        return Path(env)
    bundle = _bundle_dir()
    if bundle is not None and (bundle / BUNDLED_MODELS_DIR).is_dir():
        return bundle / BUNDLED_MODELS_DIR
    from lens_next.paths import default_models_dir

    return default_models_dir()


def reset_for_tests() -> None:
    global _state
    with _lock:
        _state = None
