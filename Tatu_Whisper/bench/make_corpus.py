"""Fixed, reproducible benchmark corpus for Tatu_Whisper (scenarios A–J).

Speech: Windows SAPI "Microsoft Maria" (pt-BR), deterministic. Noise: synthesized with fixed seeds.
Writes bench/audio/<id>.wav (24 kHz mono PCM16, fed to Chromium as the microphone), the aligned clean speech
bench/audio/<id>_clean.wav, references.json (exact reference transcripts) and manifest.json (SHA-256 per file).
Run once; later runs must reproduce the same hashes (checked with --verify).

Limitation (stated in every report): synthetic voice, not recordings of real teachers.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
AUDIO = HERE / "audio"
SR = 24000

BASE = [
    "Bom dia, turma. Hoje vamos estudar a fotossíntese.",
    "A fotossíntese é o processo pelo qual as plantas transformam a energia luminosa em energia química.",
    "Esse processo acontece principalmente nos cloroplastos, que contêm um pigmento chamado clorofila.",
    "A planta absorve gás carbônico do ar e água do solo.",
    "Com a energia da luz, ela produz glicose e libera oxigênio para a atmosfera.",
    "Por isso, as florestas são tão importantes para a vida no planeta.",
]
TERMS = [
    "Na mitose, a célula se divide em duas células filhas geneticamente idênticas.",
    "O teorema de Pitágoras afirma que o quadrado da hipotenusa é igual à soma dos quadrados dos catetos.",
    "A fórmula de Bhaskara resolve equações do segundo grau.",
    "Durante a Revolução Francesa, os jacobinos defendiam reformas radicais.",
    "O ácido desoxirribonucleico armazena a informação genética.",
    "A velocidade média é a razão entre o deslocamento e o intervalo de tempo.",
]
BASE_TERMS = ["fotossíntese", "energia luminosa", "energia química", "cloroplastos", "pigmento", "clorofila",
              "gás carbônico", "glicose", "oxigênio", "atmosfera"]
TERMS_TERMS = ["mitose", "células filhas", "teorema de Pitágoras", "hipotenusa", "catetos", "Bhaskara",
               "equações do segundo grau", "Revolução Francesa", "jacobinos", "ácido desoxirribonucleico",
               "informação genética", "velocidade média", "deslocamento"]
BABBLE_PT = ("Você viu o jogo de ontem? Eu achei que o time jogou muito mal no segundo tempo. Depois da aula a gente "
             "pode passar na cantina e comprar alguma coisa, o que você acha? Minha mãe disse que vai chover hoje.")
BABBLE_EN = ("The meeting room on the second floor is available after lunch. Please bring the reports and we will "
             "discuss the budget for next semester with the whole team.")

SCENARIOS = {
    "A": "Voz limpa",
    "B": "Ventilador (SNR 5 dB)",
    "C": "Ar-condicionado (SNR 5 dB)",
    "D": "Zumbido elétrico 60 Hz + harmônicos (SNR 0 dB)",
    "E": "Conversa paralela em português e inglês",
    "F": "Voz distante (atenuada + reverberação + sala)",
    "G": "Reverberação forte (RT60 ~1,0 s)",
    "H": "Ruído intenso: ventilador + conversa + teclado + trânsito (SNR 0 dB)",
    "I": "Fala rápida",
    "J": "Terminologia acadêmica densa",
}


# ------------------------------------------------------------------------------------------------ audio helpers
def tts(text: str, rate: int = 0, voice: str = "Microsoft Maria Desktop") -> np.ndarray:
    with tempfile.TemporaryDirectory() as td:
        tf, out = Path(td) / "t.txt", Path(td) / "o.wav"
        tf.write_text(text, encoding="utf-8")
        subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "tts.ps1"),
                        str(tf), str(out), voice, str(rate), str(SR)], check=True)
        return read(out)


def ssml(sentences: list[str], pause_ms: int = 800, lead_ms: int = 2000) -> str:
    gap = f'<break time="{pause_ms}ms"/>'
    return f'<break time="{lead_ms}ms"/>' + gap.join(s.replace("&", "e") for s in sentences) + '<break time="1500ms"/>'


def read(p: Path) -> np.ndarray:
    with wave.open(str(p)) as w:
        assert w.getframerate() == SR and w.getnchannels() == 1, p
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768


def write(p: Path, x: np.ndarray) -> None:
    peak = np.max(np.abs(x))
    if peak > 0.99:
        x = x * 0.99 / peak
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(np.round(x * 32767).astype(np.int16).tobytes())


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x ** 2) + 1e-20))


def speech_rms(s: np.ndarray) -> float:
    f = s[: len(s) // 480 * 480].reshape(-1, 480)
    e = np.sqrt(np.mean(f ** 2, axis=1))
    return float(np.sqrt(np.mean(e[e > e.max() * 0.05] ** 2)))


def at_snr(speech: np.ndarray, noise: np.ndarray, snr_db: float) -> np.ndarray:
    return noise / rms(noise) * speech_rms(speech) * 10 ** (-snr_db / 20)


def colored(n: int, rng, exponent: float) -> np.ndarray:
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    f[0] = f[1]
    return np.fft.irfft(spec / f ** (exponent / 2), n)


def lowpass(x: np.ndarray, fc: float) -> np.ndarray:
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(spec / np.sqrt(1 + (f / fc) ** 4), len(x))


def highpass(x: np.ndarray, fc: float) -> np.ndarray:
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(spec / np.sqrt(1 + (fc / np.maximum(f, 1e-3)) ** 4), len(x))


def rir(rt60: float, rng, direct: float = 1.0) -> np.ndarray:
    n = int(rt60 * 1.2 * SR)
    t = np.arange(n) / SR
    h = rng.standard_normal(n) * np.exp(-6.9 * t / rt60) * 0.25
    h[:int(0.003 * SR)] = 0  # first reflections after ~3 ms
    h[0] = direct
    return h / np.sqrt(np.sum(h ** 2))


def convolve(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    n = len(x) + len(h) - 1
    m = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(h, m), m)[: len(x)]


def fit(x: np.ndarray, n: int, offset: int = 0) -> np.ndarray:
    return np.roll(np.resize(x, n), offset)


# ------------------------------------------------------------------------------------------------ noises
def fan(n, rng):
    t = np.arange(n) / SR
    tone = sum(np.sin(2 * np.pi * 118 * k * t) / k for k in (1, 2, 3)) * (1 + 0.15 * np.sin(2 * np.pi * 0.7 * t))
    pink = colored(n, rng, 1.0)
    return pink / rms(pink) + 0.35 * tone / rms(tone)


def air_conditioner(n, rng):
    t = np.arange(n) / SR
    rumble = lowpass(colored(n, rng, 2.0), 300)
    hiss = highpass(colored(n, rng, 0.5), 800)
    comp = np.sin(2 * np.pi * 120 * t) + 0.4 * np.sin(2 * np.pi * 240 * t)
    return rumble / rms(rumble) + 0.6 * hiss / rms(hiss) + 0.3 * comp / rms(comp)


def mains_hum(n, rng):
    t = np.arange(n) / SR
    buzz = sum(np.sin(2 * np.pi * 60 * k * t + k) / k ** 0.8 for k in range(1, 8))
    return buzz / rms(buzz) + 0.05 * rng.standard_normal(n)


def keyboard(n, rng):
    x = np.zeros(n)
    for start in np.cumsum(rng.exponential(SR / 6, size=int(n / SR * 8))).astype(int):
        if start + 240 >= n:
            break
        x[start:start + 240] += rng.standard_normal(240) * np.exp(-np.arange(240) / 30) * rng.uniform(0.5, 1)
    return highpass(x, 1000)


def traffic(n, rng):
    t = np.arange(n) / SR
    base = lowpass(colored(n, rng, 2.0), 200)
    swell = 1 + 1.5 * np.exp(-((t % 9) - 4.5) ** 2 / 2)
    return base / rms(base) * swell


# ------------------------------------------------------------------------------------------------ corpus
def build() -> dict:
    AUDIO.mkdir(parents=True, exist_ok=True)
    base = tts(ssml(BASE))
    terms = tts(ssml(TERMS))
    fast = tts(ssml(BASE, pause_ms=500), rate=5)
    babble_pt = lowpass(tts(BABBLE_PT, rate=1), 3500)
    babble_en = lowpass(tts(BABBLE_EN, voice="Microsoft Zira Desktop"), 3500)
    rng = np.random.default_rng(20261118)
    n = len(base)
    out = {}

    def save(sid, mix, clean, text, terms_list):
        write(AUDIO / f"{sid}.wav", mix)
        write(AUDIO / f"{sid}_clean.wav", clean)
        out[sid] = {"title": SCENARIOS[sid], "reference": " ".join(text), "terms": terms_list,
                    "duration_s": round(len(mix) / SR, 2)}

    room = lambda m, snr: at_snr(base, colored(m, rng, 1.0), snr)  # noqa: E731
    save("A", base + room(n, 45), base, BASE, BASE_TERMS)
    save("B", base + at_snr(base, fan(n, rng), 5), base, BASE, BASE_TERMS)
    save("C", base + at_snr(base, air_conditioner(n, rng), 5), base, BASE, BASE_TERMS)
    save("D", base + at_snr(base, mains_hum(n, rng), 0) + room(n, 30), base, BASE, BASE_TERMS)
    babble = (at_snr(base, fit(babble_pt, n, SR * 3), 8) + at_snr(base, fit(babble_en, n, SR * 11), 12))
    save("E", base + babble + room(n, 30), base, BASE, BASE_TERMS)
    far = convolve(base, rir(0.5, rng, direct=0.6)) * 10 ** (-18 / 20)
    save("F", far + at_snr(far, colored(n, rng, 1.0), 8), base, BASE, BASE_TERMS)
    reverb = convolve(base, rir(1.0, rng, direct=0.5))
    save("G", reverb + room(n, 35), base, BASE, BASE_TERMS)
    kb = keyboard(n, rng)
    noise_h = (fan(n, rng) + 0.8 * fit(babble_pt, n, SR * 5) / rms(babble_pt) + 0.6 * kb / rms(kb)
               + 0.7 * traffic(n, rng))
    save("H", base + at_snr(base, noise_h, 0), base, BASE, BASE_TERMS)
    nf = len(fast)
    save("I", fast + at_snr(fast, colored(nf, rng, 1.0), 20), fast, BASE, BASE_TERMS)
    nt = len(terms)
    save("J", terms + at_snr(terms, colored(nt, rng, 1.0), 15), terms, TERMS, TERMS_TERMS)
    return out


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true", help="only check the stored hashes")
    args = ap.parse_args()
    manifest = HERE / "manifest.json"
    if args.verify:
        m = json.loads(manifest.read_text(encoding="utf-8"))
        bad = [f for f, h in m["sha256"].items() if not (AUDIO / f).exists() or sha(AUDIO / f) != h]
        print("corpus OK" if not bad else f"corpus MISMATCH: {bad}")
        sys.exit(1 if bad else 0)
    refs = build()
    (HERE / "references.json").write_text(json.dumps(refs, ensure_ascii=False, indent=1), encoding="utf-8")
    manifest.write_text(json.dumps({"sample_rate": SR, "sha256": {p.name: sha(p) for p in sorted(AUDIO.glob("*.wav"))}},
                                   indent=1), encoding="utf-8")
    for k, v in refs.items():
        print(k, v["duration_s"], "s", v["title"])
