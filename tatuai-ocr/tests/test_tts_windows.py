"""Fala com as vozes do Windows (Maria/Daniel): fila, escolha da voz, erros e a ligação com a câmera.

Dois testes geram fala de verdade pelo SAPI e são pulados fora do Windows ou sem a voz instalada.
"""

from __future__ import annotations

import json
import os
import sys
import time
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ocr_engine.tts import windows_voice as wv


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("TATUAI_VOICE_DIR", str(tmp_path / "voz"))
    return tmp_path / "voz"


def wait_for(predicate, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def fake_synth(calls):
    def synth(text, voice, out_wav, rate=0):
        calls.append((text, voice, Path(out_wav), rate))
        Path(out_wav).write_bytes(b"RIFF" + b"\0" * 60)
        return Path(out_wav)
    return synth


def test_voice_status_matches_portuguese_voices():
    descs = ["Microsoft Daniel - Portuguese (Brazil)", "Microsoft Zira Desktop - English (United States)"]
    assert wv.voice_status(descs) == {"Maria": False, "Daniel": True}


def test_speaker_speaks_with_selected_voice_and_remembers_it(tmp_path):
    calls, played = [], []
    speaker = wv.Speaker(synthesizer=fake_synth(calls), player=played.append,
                         lister=lambda: ["Microsoft Maria - Portuguese (Brazil)", "Microsoft Daniel - Portuguese (Brazil)"])
    try:
        assert speaker.voice == "Maria"
        assert wait_for(lambda: speaker.installed is not None) and speaker.available()
        speaker.speak("Texto   da\ncâmera", tmp_path / "a.wav")
        assert wait_for(lambda: played)
        assert calls[0][:2] == ("Texto da câmera", "Maria") and speaker.status == "Falando (Maria)"

        speaker.voice = "Daniel"
        speaker.speak("Outro texto", tmp_path / "b.wav")
        assert wait_for(lambda: len(played) == 2) and calls[1][1] == "Daniel"
        assert json.loads(wv.settings_file().read_text(encoding="utf-8"))["selected"] == "Daniel"
    finally:
        speaker.close()
    # Reabrir o programa mantém a escolha.
    again = wv.Speaker(synthesizer=fake_synth([]), player=lambda p: None, lister=lambda: [])
    try:
        assert again.voice == "Daniel"
    finally:
        again.close()


def test_missing_voice_explains_where_to_install(tmp_path):
    calls, played = [], []
    speaker = wv.Speaker(synthesizer=fake_synth(calls), player=played.append,
                         lister=lambda: ["Microsoft Maria - Portuguese (Brazil)"])
    try:
        speaker.voice = "Daniel"
        assert wait_for(lambda: speaker.installed is not None)
        assert not speaker.available() and "Adicionar vozes" in speaker.status
        speaker.speak("Texto", tmp_path / "a.wav")
        time.sleep(0.2)
        assert not calls and not played
    finally:
        speaker.close()


def test_synthesis_error_is_shown_not_raised(tmp_path):
    def broken(*a, **k):
        raise wv.VoiceError("Falha na voz do Windows: teste")

    played = []
    speaker = wv.Speaker(synthesizer=broken, player=played.append,
                         lister=lambda: ["Microsoft Maria - Portuguese (Brazil)"])
    try:
        assert wait_for(lambda: speaker.installed is not None)
        speaker.speak("Texto", tmp_path / "a.wav")
        assert wait_for(lambda: speaker.status.startswith("Falha na voz"))
        assert not played
    finally:
        speaker.close()


def test_long_text_is_cut_at_a_sentence():
    out = wv.prepare_text(("Frase completa aqui. " * 300).strip())
    assert len(out) <= wv.MAX_CHARS and out.endswith(".")


def test_text_never_goes_inside_the_script():
    # O texto vai por arquivo e as opções por variáveis de ambiente: aspas ou $() no texto não executam nada.
    assert "TATUAI_TTS_TEXT" in wv.PS_SCRIPT and "ReadAllText" in wv.PS_SCRIPT
    assert "16)" in wv.PS_SCRIPT  # SVSFIsNotXML: '<' no texto lido não vira marcação


# ---------- câmera ----------

def test_camera_text_goes_to_speech_in_subject_folder_but_repeats_do_not(tmp_path, monkeypatch):
    import camera.camera_ocr as cam

    monkeypatch.setattr(cam, "evaluate_report", lambda report, pre, forced: {
        "verdict": "LEGIVEL", "score": 90.0, "interruptions": [], "reasons": [], "forced_capture": forced,
        "image": {k: 0 for k in ("image_quality_score", "blur", "contrast", "brightness", "skew_angle")},
        "text": {k: 0 for k in ("engine_confidence", "variant_consensus", "variant_stability", "variants_run")},
    })
    texts = iter(["A célula tem núcleo e DNA; a mitose divide a célula.",
                  "A célula tem núcleo e DNA; a mitose divide a célula.",
                  "Texto novo sem matéria."])

    def report(text):
        return SimpleNamespace(
            text=text, to_dict=lambda: {"text": text}, character_count=len(text), word_count=len(text.split()),
            final_quality_score=80.0, quality_score=80.0, engine_confidence=0.9, confidence_type="heuristic",
            actual_latency_ms=10.0, preprocessing_variant="lens_page", motors_used=["lens_next"],
            variants_used=["lens_page"], language={"code": "pt"}, cache_status="disabled",
        )

    spoken = []
    worker = cam.CameraOCR(SimpleNamespace(process=lambda path: report(next(texts))), tmp_path, save_history=False,
                           speaker=SimpleNamespace(speak=lambda t, wav: spoken.append((t, Path(wav)))))
    for _ in range(3):
        worker._run(np.zeros((20, 20, 3), dtype=np.uint8), None, False, [], None)

    assert [t for t, _ in spoken] == ["A célula tem núcleo e DNA; a mitose divide a célula.", "Texto novo sem matéria."]
    assert spoken[0][1].parent.name == "Biologia" and spoken[1][1].parent.name == "Outros"
    for text, wav in spoken:
        assert wav.with_suffix(".txt").read_text(encoding="utf-8") == text


# ---------- SAPI de verdade ----------

def _installed():
    if sys.platform != "win32":
        return {}
    try:
        return wv.voice_status(wv.installed_voices())
    except Exception:
        return {}


INSTALLED = _installed()


@pytest.mark.parametrize("voice", ["Maria", "Daniel"])
def test_real_windows_voice_writes_a_wav(voice, tmp_path):
    if not INSTALLED.get(voice):
        pytest.skip(f"voz {voice} não instalada neste Windows")
    out = wv.synthesize('Olá! A fórmula é "x < 3" e custa $10.', voice, tmp_path / f"{voice}.wav")
    with wave.open(str(out)) as wav:
        assert wav.getframerate() == 22050 and wav.getnchannels() == 1
        assert wav.getnframes() / wav.getframerate() > 1.0  # mais de 1 s de fala
