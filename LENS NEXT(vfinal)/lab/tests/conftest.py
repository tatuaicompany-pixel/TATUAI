"""Fixtures de teste adaptadas ao sandbox do Windows.

O plugin ``tmpdir`` do pytest cria diretórios com DACL restritiva, que o usuário restrito do
sandbox não consegue limpar. Esta fixture cria o diretório temporário dentro do workspace com a
DACL herdada e sem a limpeza automática problemática. Use ``-p no:tmpdir`` ao rodar a suíte.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parents[2] / ".lab_runtime" / "pytest_cases"


@pytest.fixture
def tmp_path(request) -> Path:
    BASE.mkdir(parents=True, exist_ok=True)
    nome = "".join(c if c.isalnum() or c in "-_" else "_" for c in request.node.name)[:48]
    destino = BASE / f"{nome}_{uuid.uuid4().hex[:8]}"
    destino.mkdir()
    return destino
