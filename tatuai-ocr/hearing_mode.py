"""Modo "deficiente auditivo": controla o Tatu_Whisper (legendas ao vivo) dentro do EduTrack.

O TATUAI não reimplementa nada do Tatu_Whisper: usa o lançador dele
(Tatu_Whisper\\launcher\\Start-TatuWhisper.ps1), que sobe o backend do EduTrack
(127.0.0.1:8000, com /api/v1/whisper) e o frontend (localhost:5173) e abre o
navegador com a barra de legendas. Aqui ficam só: localizar as pastas, conferir o
que falta neste computador, iniciar, encerrar e ler a mensagem de erro do log.

Atenção: o EduTrack usa a mesma porta 8000 do modo visual do TATUAI. A janela
nunca deixa os dois modos ligados ao mesmo tempo.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

WHISPER_HEALTH = "http://127.0.0.1:8000/api/v1/whisper/health"
API_HEALTH = "http://127.0.0.1:8000/api/v1/health"
WEB_URL = "http://localhost:5173"
CAPTIONS_URL = f"{WEB_URL}/?whisper=open"
LAUNCHER_REL = Path("launcher") / "Start-TatuWhisper.ps1"
NODE_URL = "https://nodejs.org/pt (versão LTS)"
CREATE_NO_WINDOW = 0x08000000


def log_file() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "TatuWhisper" / "launcher.log"


def _url_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def whisper_running() -> bool:
    return _url_ok(WHISPER_HEALTH)


def edutrack_running() -> bool:
    return _url_ok(API_HEALTH)


def default_starts() -> List[Path]:
    """Pastas a partir das quais procurar Tatu_Whisper (sobe pelos pais de cada uma)."""
    starts = [Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        starts.insert(0, Path(sys.executable).resolve().parent)
    return starts


def find_whisper_dir(starts: Optional[Iterable[Path]] = None) -> Optional[Path]:
    env = os.environ.get("TATU_WHISPER_DIR")
    candidates = [Path(env)] if env else []
    for start in starts or default_starts():
        start = Path(start)
        for parent in [start, *start.parents]:
            candidates.append(parent / "Tatu_Whisper")
    return next((c for c in candidates if (c / LAUNCHER_REL).is_file()), None)


def find_edutrack_dir(whisper_dir: Optional[Path]) -> Optional[Path]:
    env = os.environ.get("TATU_EDUTRACK_DIR")
    if env:
        return Path(env)
    return whisper_dir.parent / "EduTrack" if whisper_dir else None


def find_npm() -> Optional[Path]:
    found = shutil.which("npm.cmd") or shutil.which("npm")
    if found:
        return Path(found)
    # Node instalado depois de o TATUAI abrir: o PATH deste processo ainda não tem a pasta.
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                 str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs")):
        if base and (Path(base) / "nodejs" / "npm.cmd").is_file():
            return Path(base) / "nodejs" / "npm.cmd"
    return None


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    blocker: bool = True  # False = aviso: dá para iniciar mesmo assim


def _python_check(edutrack: Path) -> Check:
    name = "Python do EduTrack"
    py = edutrack / "backend" / ".venv" / "Scripts" / "python.exe"
    if not py.is_file():
        if shutil.which("py"):
            return Check(name, True, "Será criado na primeira vez (python 3.12).")
        return Check(name, False, "Falta o ambiente Python do EduTrack e o Python 3.12 (comando 'py').")
    try:
        proc = subprocess.run([str(py), "-c", "import fastapi, uvicorn, sqlalchemy"], capture_output=True, text=True,
                              timeout=60, creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Check(name, False, f"O Python do EduTrack não respondeu ({exc}).")
    if proc.returncode == 0:
        return Check(name, True, "Pronto.")
    err = (proc.stderr or proc.stdout or "").strip()
    if "No Python at" in err:
        return Check(name, False, "O ambiente backend\\.venv do EduTrack foi criado em outro computador e não funciona "
                                  "aqui. Ele precisa ser recriado neste PC.")
    return Check(name, False, f"Faltam bibliotecas no ambiente do EduTrack: {err.splitlines()[-1] if err else '?'}")


def _groq_check(whisper: Path) -> Check:
    name = "Chave da Groq (transcrição)"
    if os.environ.get("GROQ_API_KEY"):
        return Check(name, True, "Definida na variável GROQ_API_KEY.", blocker=False)
    env_file = whisper / "backend" / ".env"
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "GROQ_API_KEY" and value.strip().strip('"'):
                return Check(name, True, "Salva nas configurações do Tatu_Whisper.", blocker=False)
    except OSError:
        pass
    return Check(name, False, "Ainda não configurada. Depois de abrir as legendas: Configurações → "
                              "Configurações de Inteligência Artificial.", blocker=False)


def check_requirements(starts: Optional[Iterable[Path]] = None) -> List[Check]:
    whisper = find_whisper_dir(starts)
    checks = [Check("Pasta Tatu_Whisper", whisper is not None,
                    str(whisper) if whisper else "Não encontrada perto do TATUAI (ou defina TATU_WHISPER_DIR).")]
    edutrack = find_edutrack_dir(whisper)
    has_edu = bool(edutrack and (edutrack / "backend" / "app" / "main.py").is_file())
    has_integration = bool(has_edu and (edutrack / "backend" / "app" / "integrations" / "tatu_whisper.py").is_file())
    checks.append(Check(
        "Pasta EduTrack", has_integration,
        str(edutrack) if has_integration else
        ("O EduTrack ainda não tem a integração do Tatu_Whisper." if has_edu
         else "Não encontrada ao lado do Tatu_Whisper (ou defina TATU_EDUTRACK_DIR)."),
    ))
    if has_integration:
        checks.append(_python_check(edutrack))
    npm = find_npm()
    checks.append(Check("Node.js (site do EduTrack)", npm is not None,
                        str(npm.parent) if npm else f"Não instalado. Instale o Node.js: {NODE_URL}."))
    if whisper:
        checks.append(_groq_check(whisper))
    return checks


def blockers(checks: List[Check]) -> List[Check]:
    return [c for c in checks if c.blocker and not c.ok]


def _child_env() -> dict:
    env = dict(os.environ)
    npm = find_npm()
    if npm and str(npm.parent).lower() not in env.get("PATH", "").lower():
        env["PATH"] = f"{npm.parent};{env.get('PATH', '')}"
    return env


def _launcher_cmd(whisper: Path, *extra: str) -> List[str]:
    return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-File", str(whisper / LAUNCHER_REL), "-Silent", *extra]


def start(whisper: Path, timeout: float = 600) -> tuple[bool, str]:
    """Roda o lançador do Tatu_Whisper e espera ele terminar (ele abre o navegador quando fica pronto).

    Devolve (ok, mensagem). Na primeira vez pode instalar dependências (vários minutos).
    """
    try:
        # Sem capturar a saída: o backend e o site que o lançador inicia herdariam o "cano" e o deixariam aberto,
        # e o run() só voltaria quando eles fechassem (nunca). O que importa é o código de saída e o log.
        proc = subprocess.run(_launcher_cmd(whisper), env=_child_env(), timeout=timeout,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
    except subprocess.TimeoutExpired:
        return False, f"O Tatu_Whisper não terminou de iniciar em {int(timeout // 60)} min. Logs: {log_file().parent}"
    except OSError as exc:
        return False, f"Não foi possível rodar o lançador do Tatu_Whisper: {exc}"
    if proc.returncode == 0:
        return True, "Legendas abertas no navegador."
    return False, last_log_problem() or f"O lançador do Tatu_Whisper falhou (código {proc.returncode})."


def stop(whisper: Path, timeout: float = 60) -> bool:
    """Encerra só os processos que o lançador do Tatu_Whisper iniciou."""
    try:
        subprocess.run(_launcher_cmd(whisper, "-Stop"), env=_child_env(), timeout=timeout,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return True


def last_log_problem(path: Optional[Path] = None, max_lines: int = 60) -> str:
    """Última mensagem 'Error:'/'Warning:' do log do lançador (pode ter várias linhas)."""
    try:
        lines = (path or log_file()).read_text(encoding="utf-8-sig", errors="replace").splitlines()[-max_lines:]
    except OSError:
        return ""
    for index in range(len(lines) - 1, -1, -1):
        for kind in (" Error: ", " Warning: "):
            if kind in lines[index]:
                first = lines[index].split(kind, 1)[1]
                rest = []
                for line in lines[index + 1:]:
                    if line[:4].isdigit() and line[4:5] == "-":  # próxima entrada com data: acabou a mensagem
                        break
                    rest.append(line)
                return "\n".join([first, *rest]).strip()
    return ""
