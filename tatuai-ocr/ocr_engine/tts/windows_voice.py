"""Texto -> fala com as vozes do próprio Windows, offline e sem custo: Maria (feminina) e Daniel (masculino).

As duas são vozes pt-BR da Microsoft. A Maria aparece no SAPI clássico; o Daniel só existe no catálogo
"OneCore" (o das vozes novas do Windows 10/11). O SAPI consegue usar as vozes OneCore apontando a categoria
de tokens para HKLM\\SOFTWARE\\Microsoft\\Speech_OneCore\\Voices, então um script PowerShell pequeno (COM do
SAPI, sem biblioteca Python nenhuma) grava a fala em WAV 22 kHz e o winsound toca.

Sem rede, sem chave, sem cota. Se a voz não estiver instalada (outro PC), a mensagem diz onde instalar:
Configurações > Hora e idioma > Fala > Adicionar vozes > Português (Brasil).

A escolha da voz fica em %USERPROFILE%\\.tatuai\\voz\\settings.json.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

from ocr_engine.core.logging_setup import get_logger

logger = get_logger("tts")

# Nome -> gênero. A ordem é a do seletor (feminina, masculina).
VOICES: Dict[str, str] = {"Maria": "female", "Daniel": "male"}
DEFAULT_VOICE = "Maria"
# Limite por leitura: uma captura enorme não prende a fala por minutos.
MAX_CHARS = 2500
TIMEOUT_S = 180
CREATE_NO_WINDOW = 0x08000000
INSTALL_HINT = "Configurações › Hora e idioma › Fala › Adicionar vozes › Português (Brasil)"

# Variáveis de ambiente levam os parâmetros: nada de texto do usuário dentro do código do script.
PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$tokens = @()
foreach ($id in @('HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices',
                  'HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices')) {
  try {
    $cat = New-Object -ComObject SAPI.SpObjectTokenCategory
    $cat.SetId($id, $false)
    $list = $cat.EnumerateTokens()
    for ($i = 0; $i -lt $list.Count; $i++) { $tokens += $list.Item($i) }
  } catch { }
}
if ($env:TATUAI_TTS_LIST) { $tokens | ForEach-Object { $_.GetDescription(0) }; exit 0 }
$want = $env:TATUAI_TTS_VOICE
$token = $tokens | Where-Object {
  $d = $_.GetDescription(0); $d -match ('\b' + [regex]::Escape($want) + '\b') -and $d -match 'Portug'
} | Select-Object -First 1
if (-not $token) { [Console]::Error.WriteLine('VOICE_NOT_FOUND'); exit 3 }
$text = [IO.File]::ReadAllText($env:TATUAI_TTS_TEXT, [Text.Encoding]::UTF8)
$voice = New-Object -ComObject SAPI.SpVoice
$voice.Voice = $token
$voice.Rate = [int]$env:TATUAI_TTS_RATE
$fmt = New-Object -ComObject SAPI.SpAudioFormat
$fmt.Type = 22   # 22 kHz, 16 bits, mono
$stream = New-Object -ComObject SAPI.SpFileStream
$stream.Format = $fmt
$stream.Open($env:TATUAI_TTS_OUT, 3, $false)
$voice.AudioOutputStream = $stream
[void]$voice.Speak($text, 16)   # 16 = SVSFIsNotXML: '<' do texto lido não vira marcação
$stream.Close()
"""
_ENCODED = base64.b64encode(PS_SCRIPT.encode("utf-16-le")).decode("ascii")


class VoiceError(RuntimeError):
    """Erro já em português, para mostrar na tela."""


def settings_dir() -> Path:
    custom = os.environ.get("TATUAI_VOICE_DIR")
    return Path(custom) if custom else Path.home() / ".tatuai" / "voz"


def settings_file() -> Path:
    return settings_dir() / "settings.json"


def load_settings() -> Dict[str, object]:
    try:
        data = json.loads(settings_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    selected = data.get("selected")
    rate = data.get("rate", 0)
    return {
        "selected": selected if selected in VOICES else DEFAULT_VOICE,
        "rate": rate if isinstance(rate, int) and -10 <= rate <= 10 else 0,
    }


def save_settings(settings: Dict[str, object]) -> None:
    path = settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")


def _powershell(extra_env: Dict[str, str], timeout: float) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update(extra_env)
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", _ENCODED],
        env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
    )


def installed_voices(timeout: float = 60) -> List[str]:
    """Descrições de todas as vozes que o SAPI enxerga (clássicas + OneCore)."""
    proc = _powershell({"TATUAI_TTS_LIST": "1"}, timeout)
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def voice_status(descriptions: List[str]) -> Dict[str, bool]:
    """Maria/Daniel instaladas? Procura o nome numa voz em português."""
    return {
        name: any(name.lower() in d.lower() and "portug" in d.lower() for d in descriptions) for name in VOICES
    }


def prepare_text(text: str) -> str:
    text = " ".join((text or "").split())
    if len(text) <= MAX_CHARS:
        return text
    cut = text[:MAX_CHARS]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[: end + 1] if end > MAX_CHARS // 2 else cut


def synthesize(text: str, voice: str, out_wav: Path, rate: int = 0, timeout: float = TIMEOUT_S) -> Path:
    """Grava a fala em out_wav (WAV). Levanta VoiceError com a explicação se não der."""
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    fd, text_file = tempfile.mkstemp(prefix="tatuai_tts_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        try:
            proc = _powershell({"TATUAI_TTS_VOICE": voice, "TATUAI_TTS_TEXT": text_file,
                                "TATUAI_TTS_OUT": str(out_wav), "TATUAI_TTS_RATE": str(int(rate))}, timeout)
        except subprocess.TimeoutExpired:
            raise VoiceError(f"A voz do Windows não terminou em {int(timeout)} s.") from None
        except OSError as exc:
            raise VoiceError(f"Não foi possível usar as vozes do Windows ({exc}).") from None
    finally:
        try:
            os.remove(text_file)
        except OSError:
            pass
    if "VOICE_NOT_FOUND" in (proc.stderr or ""):
        raise VoiceError(f"A voz {voice} não está instalada neste Windows. Instale em: {INSTALL_HINT}.")
    if proc.returncode != 0 or not out_wav.is_file() or out_wav.stat().st_size <= 44:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise VoiceError(f"Falha na voz do Windows: {detail[-1] if detail else 'sem detalhes'}")
    return out_wav


def play_wav(path: Path) -> None:
    import winsound

    winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)


def stop_playback() -> None:
    try:
        import winsound

        winsound.PlaySound(None, winsound.SND_PURGE)
    except Exception:
        pass


class Speaker:
    """Fila de fala numa thread própria: a câmera não espera a síntese.

    Só a leitura mais recente importa: texto novo antes de a anterior começar descarta a anterior.
    Ao abrir, confere em segundo plano se Maria e Daniel estão instaladas (installed fica None até lá).
    """

    def __init__(
        self,
        synthesizer: Callable[..., Path] = synthesize,
        player: Callable[[Path], None] = play_wav,
        lister: Callable[[], List[str]] = installed_voices,
    ) -> None:
        self._synthesizer, self._player, self._lister = synthesizer, player, lister
        self._settings = load_settings()
        self._queue: "queue.Queue[Optional[tuple]]" = queue.Queue(maxsize=1)
        self._stop = threading.Event()
        self.installed: Optional[Dict[str, bool]] = None
        self.status = "Verificando as vozes do Windows..."
        self.last_audio: Optional[Path] = None
        self._thread = threading.Thread(target=self._loop, daemon=True, name="tts-windows")
        self._thread.start()

    # ---------- configuração ----------

    @property
    def voice(self) -> str:
        return str(self._settings["selected"])

    @voice.setter
    def voice(self, name: str) -> None:
        if name not in VOICES or name == self._settings["selected"]:
            return
        self._settings["selected"] = name
        try:
            save_settings(self._settings)
        except OSError as exc:
            logger.warning("Não foi possível salvar a voz escolhida: %s", exc)
        if self.installed is not None:
            self.status = "" if self.installed.get(name) else self._missing(name)

    def available(self) -> bool:
        return bool(self.installed and self.installed.get(self.voice))

    @staticmethod
    def _missing(name: str) -> str:
        return f"A voz {name} não está instalada neste Windows. Instale em: {INSTALL_HINT}."

    # ---------- fala ----------

    def speak(self, text: str, out_wav: Path) -> bool:
        text = prepare_text(text)
        if not text:
            return False
        item = (text, Path(out_wav), self.voice)
        while True:
            try:
                self._queue.put_nowait(item)
                return True
            except queue.Full:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass

    def close(self) -> None:
        self._stop.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        stop_playback()

    def _check_voices(self) -> None:
        try:
            self.installed = voice_status(self._lister())
        except Exception as exc:  # sem PowerShell/SAPI: a câmera segue sem voz
            logger.warning("Não foi possível listar as vozes do Windows: %s", exc)
            self.installed = {name: False for name in VOICES}
            self.status = f"Não foi possível usar as vozes do Windows ({exc})."
            return
        self.status = "" if self.installed.get(self.voice) else self._missing(self.voice)

    def _loop(self) -> None:
        self._check_voices()
        while not self._stop.is_set():
            item = self._queue.get()
            if item is None:
                break
            text, out_wav, voice = item
            try:
                if self.installed is not None and not self.installed.get(voice):
                    self.status = self._missing(voice)
                    continue
                self.status = f"Gerando a fala ({voice})..."
                self._synthesizer(text, voice, out_wav, rate=int(self._settings.get("rate", 0)))
                self.last_audio = out_wav
                self._player(out_wav)
                self.status = f"Falando ({voice})"
            except VoiceError as exc:
                self.status = str(exc)
                logger.warning("Fala falhou: %s", exc)
            except Exception as exc:  # a câmera continua mesmo se a fala quebrar
                self.status = f"Falha na fala: {exc}"
                logger.exception("Falha inesperada na fala")
