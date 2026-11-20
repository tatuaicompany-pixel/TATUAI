"""Runtime Python oficial do LENS NEXT: Python 3.12.10 do venv em %USERPROFILE%\\.tatuai\\lens-next\\venv.

Regra do projeto (docs/engineering/python-runtime.md): nenhuma operação da aplicação roda em outro interpretador,
nem em silêncio. Este módulo é a única fonte da verdade em Python; o inicializador PowerShell repete a mesma
verificação antes de chamar o `check`.

Verificações (todas obrigatórias):
1. `sys.version_info` é exatamente 3.12.10;
2. o interpretador está dentro de um venv (`sys.prefix` != `sys.base_prefix`);
3. `sys.prefix` é o venv oficial (independe de LENS_NEXT_HOME, que só muda a pasta de dados);
4. os pacotes importados vêm do `site-packages` desse venv.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import ModuleType

OFFICIAL_VERSION = (3, 12, 10)
OFFICIAL_VERSION_TEXT = ".".join(str(part) for part in OFFICIAL_VERSION)


def official_venv() -> Path:
    """Venv oficial. Fixo: não acompanha LENS_NEXT_HOME, para que testes com dados temporários usem o mesmo runtime."""

    return Path.home() / ".tatuai" / "lens-next" / "venv"


def official_python() -> Path:
    return official_venv() / "Scripts" / "python.exe"


def _norm(path: str | os.PathLike[str]) -> str:
    return os.path.normcase(os.path.realpath(os.fspath(path)))


def interpreter_report() -> dict[str, object]:
    return {
        "executable": sys.executable,
        "version": sys.version.split()[0],
        "prefix": sys.prefix,
        "base_prefix": sys.base_prefix,
        "official_venv": str(official_venv()),
    }


def interpreter_problems() -> list[str]:
    """Lista vazia quando o interpretador é o oficial; senão, uma mensagem legível por violação."""

    problems: list[str] = []
    found = ".".join(str(part) for part in tuple(sys.version_info[:3]))
    if getattr(sys, "frozen", False):
        # Exceção aprovada em 2026-11-12 (ADR-0009): o executável compilado embute o próprio Python 3.12.10 e as
        # dependências do lock; não há venv. A versão continua obrigatória; a origem dos módulos é conferida no
        # autoteste do executável (todos dentro do pacote).
        if tuple(sys.version_info[:3]) != OFFICIAL_VERSION:
            problems.append(f"Executável compilado com Python {found}; o exigido é {OFFICIAL_VERSION_TEXT}.")
        return problems
    hint = (f"Inicie o LENS NEXT pelo atalho oficial (launcher/Start-LensNext.ps1) ou chame explicitamente "
            f"\"{official_python()}\" -m lens_next ...")
    if tuple(sys.version_info[:3]) != OFFICIAL_VERSION:
        problems.append(f"Python {OFFICIAL_VERSION_TEXT} é necessário (encontrado {found} em {sys.executable}). {hint}")
    if _norm(sys.prefix) == _norm(sys.base_prefix):
        problems.append(f"O interpretador não está num ambiente virtual (sys.prefix = {sys.prefix}). {hint}")
    elif _norm(sys.prefix) != _norm(official_venv()):
        problems.append(f"Ambiente virtual não oficial: {sys.prefix} (oficial: {official_venv()}). {hint}")
    return problems


def module_outside_venv(module: ModuleType) -> str | None:
    """Caminho do módulo quando ele foi carregado de fora de `sys.prefix` (ex.: site-packages do Python global)."""

    location = getattr(module, "__file__", None)
    if not location:
        return None
    prefix = _norm(sys.prefix) + os.sep
    return None if _norm(location).startswith(prefix) else location
