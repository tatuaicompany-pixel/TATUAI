"""Aplicativo independente (TATUAI LENS PostProcessor): autoteste, ausência de chaves no código e executável compilado."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXE = ROOT / "dist" / "TATUAI_LENS_PostProcessor.exe"
if str(ROOT / "standalone") not in sys.path:
    sys.path.insert(0, str(ROOT / "standalone"))


def test_autoteste_pelo_codigo_fonte_inclui_a_interface():
    from postprocessor.selftest import run_selftest

    report = run_selftest(gui=True)
    assert report["ok"], json.dumps(report["checks"], ensure_ascii=False)
    assert set(report["checks"]) == {"config", "pipeline", "fallback", "dpapi", "gui"}


def test_versao_pela_linha_de_comando(capsys):
    from postprocessor.app import main

    assert main(["--version"]) == 0
    assert "Intelligent Text Post-Processor" in capsys.readouterr().out


def test_nenhuma_chave_groq_no_codigo_distribuido():
    pattern = re.compile(r"gsk_[A-Za-z0-9]{20,}")
    folders = ["src", "standalone", "frontend", "config", "launcher", "tests", "lab/llm_postprocess"]
    offenders = [str(path.relative_to(ROOT)) for folder in folders for path in (ROOT / folder).rglob("*")
                 if path.is_file() and path.suffix in {".py", ".js", ".json", ".toml", ".ps1", ".spec", ".txt", ".md",
                                                       ".html", ".css"}
                 and pattern.search(path.read_text(encoding="utf-8", errors="ignore"))]
    assert offenders == []


@pytest.mark.skipif(not EXE.is_file(), reason="executável ainda não compilado (standalone/postprocessor/build.ps1)")
def test_executavel_compilado_passa_no_autoteste(tmp_path):
    out = tmp_path / "selftest.json"
    completed = subprocess.run([str(EXE), "--selftest", "--selftest-out", str(out)], timeout=120)
    report = json.loads(out.read_text(encoding="utf-8"))
    assert completed.returncode == 0 and report["ok"] and report["frozen"] is True, report
    assert report["checks"]["gui"]["ok"]
