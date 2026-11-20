"""Modo auditivo: localizar Tatu_Whisper/EduTrack, conferir requisitos e ler erros do lançador (sem iniciar nada)."""

from __future__ import annotations

import pytest

import hearing_mode as hm


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """Árvore falsa: <ws>/Tatu_Whisper (com lançador) e <ws>/EduTrack (com a integração), app em <ws>/app/dist."""
    for var in ("TATU_WHISPER_DIR", "TATU_EDUTRACK_DIR", "GROQ_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    ws = tmp_path / "ws"
    (ws / "Tatu_Whisper" / "launcher").mkdir(parents=True)
    (ws / "Tatu_Whisper" / "launcher" / "Start-TatuWhisper.ps1").write_text("# fake", encoding="utf-8")
    (ws / "Tatu_Whisper" / "backend").mkdir()
    app = ws / "EduTrack" / "backend" / "app"
    (app / "integrations").mkdir(parents=True)
    (app / "main.py").write_text("", encoding="utf-8")
    (app / "integrations" / "tatu_whisper.py").write_text("", encoding="utf-8")
    start = ws / "tatuai-build" / "dist" / "TatuaiOCR"
    start.mkdir(parents=True)
    return ws, start


def test_finds_whisper_by_walking_up_from_the_exe(workspace):
    ws, start = workspace
    assert hm.find_whisper_dir([start]) == ws / "Tatu_Whisper"
    assert hm.find_edutrack_dir(ws / "Tatu_Whisper") == ws / "EduTrack"


def test_env_var_overrides(workspace, monkeypatch, tmp_path):
    ws, start = workspace
    monkeypatch.setenv("TATU_EDUTRACK_DIR", str(tmp_path / "outro"))
    assert hm.find_edutrack_dir(ws / "Tatu_Whisper") == tmp_path / "outro"


def test_missing_whisper_is_a_blocker(tmp_path, monkeypatch):
    monkeypatch.delenv("TATU_WHISPER_DIR", raising=False)
    checks = hm.check_requirements([tmp_path])
    assert checks[0].name == "Pasta Tatu_Whisper" and not checks[0].ok
    assert any(c.name == "Pasta Tatu_Whisper" for c in hm.blockers(checks))


def test_requirements_report_node_python_and_groq(workspace, monkeypatch):
    ws, start = workspace
    monkeypatch.setattr(hm, "find_npm", lambda: None)
    monkeypatch.setattr(hm, "_python_check", lambda edu: hm.Check("Python do EduTrack", True, "Pronto."))
    checks = {c.name: c for c in hm.check_requirements([start])}
    assert checks["Pasta Tatu_Whisper"].ok and checks["Pasta EduTrack"].ok
    assert not checks["Node.js (site do EduTrack)"].ok and "nodejs.org" in checks["Node.js (site do EduTrack)"].detail
    groq = checks["Chave da Groq (transcrição)"]
    assert not groq.ok and not groq.blocker  # aviso: a chave pode ser colocada depois, nas Configurações
    assert [c.name for c in hm.blockers(list(checks.values()))] == ["Node.js (site do EduTrack)"]


def test_groq_key_found_in_whisper_env_file(workspace, monkeypatch):
    ws, start = workspace
    (ws / "Tatu_Whisper" / "backend" / ".env").write_text("OTHER=1\nGROQ_API_KEY=gsk_x\n", encoding="utf-8")
    assert hm._groq_check(ws / "Tatu_Whisper").ok


def test_python_from_another_computer_is_explained(workspace, monkeypatch):
    ws, _ = workspace
    py = ws / "EduTrack" / "backend" / ".venv" / "Scripts"
    py.mkdir(parents=True)
    (py / "python.exe").write_text("", encoding="utf-8")

    class Proc:
        returncode = 103
        stdout = ""
        stderr = "No Python at '\"C:\\Users\\outro\\python.exe'"

    monkeypatch.setattr(hm.subprocess, "run", lambda *a, **k: Proc())
    check = hm._python_check(ws / "EduTrack")
    assert not check.ok and "outro computador" in check.detail


def test_edutrack_without_integration(workspace):
    ws, start = workspace
    (ws / "EduTrack" / "backend" / "app" / "integrations" / "tatu_whisper.py").unlink()
    edu = {c.name: c for c in hm.check_requirements([start])}["Pasta EduTrack"]
    assert not edu.ok and "integração" in edu.detail


def test_last_log_problem_reads_multiline_message(tmp_path):
    log = tmp_path / "launcher.log"
    log.write_text(
        "2026-11-19 10:00:00 start: TW=x\n"
        "2026-11-19 10:00:01 Error: A porta 8000 está ocupada.\n"
        "Libere-a e abra o atalho novamente.\n"
        "2026-11-19 10:00:02 ready\n",
        encoding="utf-8",
    )
    assert hm.last_log_problem(log) == "A porta 8000 está ocupada.\nLibere-a e abra o atalho novamente."
    assert hm.last_log_problem(tmp_path / "nao-existe.log") == ""


def test_launcher_command_is_silent_and_hidden(workspace):
    ws, _ = workspace
    cmd = hm._launcher_cmd(ws / "Tatu_Whisper", "-Stop")
    assert cmd[0] == "powershell.exe" and "-Silent" in cmd and cmd[-1] == "-Stop" and "Hidden" in cmd
    assert cmd[cmd.index("-File") + 1].endswith("Start-TatuWhisper.ps1")
