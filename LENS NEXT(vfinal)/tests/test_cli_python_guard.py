"""`serve` e `check` recusam qualquer interpretador que não seja o runtime oficial: Python 3.12.10 do venv oficial.

Regressões de 2026-11-04: o servidor foi iniciado com o Python 3.14 do sistema (fora do venv e do inicializador) e,
em testes, com um venv temporário. Regra completa em docs/engineering/python-runtime.md.
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from lens_next import __main__ as cli
from lens_next.system import interpreter


@pytest.fixture
def fake_home(monkeypatch, tmp_path):
    home = tmp_path / "user"
    venv = home / ".tatuai" / "lens-next" / "venv"
    venv.mkdir(parents=True)
    base = tmp_path / "pythoncore-3.12-64"
    base.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    return types.SimpleNamespace(home=home, venv=venv, base=base)


def _runtime(monkeypatch, *, version, prefix, base_prefix):
    monkeypatch.setattr(sys, "version_info", version)
    monkeypatch.setattr(sys, "prefix", str(prefix))
    monkeypatch.setattr(sys, "base_prefix", str(base_prefix))


def test_venv_oficial_nao_gera_problema(monkeypatch, fake_home):
    _runtime(monkeypatch, version=(3, 12, 10, "final", 0), prefix=fake_home.venv, base_prefix=fake_home.base)
    assert interpreter.interpreter_problems() == []
    assert cli.unsupported_python() is None


def test_venv_oficial_independe_de_lens_next_home(monkeypatch, fake_home, tmp_path):
    monkeypatch.setenv("LENS_NEXT_HOME", str(tmp_path / "dados-temporarios"))
    assert interpreter.official_venv() == fake_home.venv


@pytest.mark.parametrize("version", [(3, 12, 9, "final", 0), (3, 12, 11, "final", 0), (3, 14, 3, "final", 0)])
def test_versao_diferente_de_3_12_10_e_recusada(monkeypatch, fake_home, version):
    _runtime(monkeypatch, version=version, prefix=fake_home.venv, base_prefix=fake_home.base)
    problems = interpreter.interpreter_problems()
    assert len(problems) == 1 and "Python 3.12.10 é necessário" in problems[0]


def test_python_global_sem_venv_e_recusado(monkeypatch, fake_home):
    _runtime(monkeypatch, version=(3, 12, 10, "final", 0), prefix=fake_home.base, base_prefix=fake_home.base)
    assert any("não está num ambiente virtual" in problem for problem in interpreter.interpreter_problems())


def test_venv_de_outro_lugar_e_recusado(monkeypatch, fake_home, tmp_path):
    outro = tmp_path / "lens_e2e_home" / "venv"
    outro.mkdir(parents=True)
    _runtime(monkeypatch, version=(3, 12, 10, "final", 0), prefix=outro, base_prefix=fake_home.base)
    assert any("Ambiente virtual não oficial" in problem for problem in interpreter.interpreter_problems())


def test_modulo_fora_do_venv_e_detectado(monkeypatch, fake_home):
    monkeypatch.setattr(sys, "prefix", str(fake_home.venv))
    dentro = types.SimpleNamespace(__file__=str(fake_home.venv / "Lib" / "site-packages" / "x" / "__init__.py"))
    fora = types.SimpleNamespace(__file__=str(fake_home.base / "Lib" / "site-packages" / "x" / "__init__.py"))
    assert interpreter.module_outside_venv(dentro) is None
    assert interpreter.module_outside_venv(fora) == fora.__file__


def test_serve_recusa_python_nao_oficial(monkeypatch, fake_home, tmp_path, capsys):
    _runtime(monkeypatch, version=(3, 14, 3, "final", 0), prefix=fake_home.base, base_prefix=fake_home.base)
    code = cli.main(["--home", str(tmp_path / "home"), "--models", str(tmp_path / "models"), "serve", "--port", "0"])
    assert code == 2
    message = capsys.readouterr().err
    assert "Python 3.12.10 é necessário" in message
    assert "Start-LensNext.ps1" in message
    assert not (tmp_path / "home" / "run" / "server.json").exists()


def test_check_relata_python_nao_oficial(monkeypatch, fake_home, tmp_path, capsys):
    _runtime(monkeypatch, version=(3, 14, 3, "final", 0), prefix=fake_home.base, base_prefix=fake_home.base)
    code = cli.main(["--home", str(tmp_path / "home"), "--models", str(tmp_path / "models"), "check"])
    report = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert code == 1
    assert any("Python 3.12.10 é necessário" in problem for problem in report["problems"])
    assert report["interpreter"]["official_venv"] == str(fake_home.venv)
