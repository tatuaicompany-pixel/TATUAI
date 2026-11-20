"""Matéria escolar: classificador, histórico (novo e antigo) e pastas da câmera."""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

import ocr_engine.history as history
from ocr_engine.subjects import OTHER, SUBJECTS, classify

SAMPLES = {
    "Biologia": "A célula é a unidade básica dos seres vivos. O núcleo guarda o DNA e as mitocôndrias fazem a respiração celular.",
    "Química": "Na tabela periódica, o número atômico indica a quantidade de prótons. Uma ligação covalente compartilha elétrons.",
    "Física": "Segundo as leis de Newton, a força resultante é igual à massa vezes a aceleração. A velocidade média é 20 m/s.",
    "Matemática": "Resolva a equação 2x + 3 = 11. Depois calcule a área do triângulo retângulo com catetos 3 e 4.",
    "História": "A Independência do Brasil foi proclamada por Dom Pedro I em 1822, encerrando o período colonial.",
    "Geografia": "O relevo brasileiro tem planaltos e planícies. O clima tropical predomina no cerrado e na caatinga.",
    "Português": "O sujeito da oração é o termo sobre o qual se declara algo; o predicado contém o verbo.",
    "Filosofia": "Para Platão, o mito da caverna mostra a passagem da opinião para o conhecimento verdadeiro pela razão.",
    "Sociologia": "Para Durkheim, o fato social é exterior ao indivíduo. A desigualdade entre classes sociais marca o capitalismo.",
    "Artes": "Tarsila do Amaral participou da Semana de Arte Moderna; sua pintura Abaporu é um marco do modernismo.",
    "Educação Física": "Antes do jogo de vôlei, faça aquecimento e alongamento para evitar lesões na atividade física.",
    "Inglês": "The cell is the basic unit of life and it is found in all living things on the planet.",
    OTHER: "Reunião de pais na sexta-feira às 19h. Tragam o boleto assinado.",
}


@pytest.mark.parametrize("subject, text", SAMPLES.items())
def test_classifies_each_subject(subject, text):
    result = classify(text)
    assert result["subject"] == subject
    assert result["method"] == "keywords/1"
    assert subject in SUBJECTS


def test_ocr_noise_without_accents_still_classifies():
    # OCR costuma perder acentos e juntar maiúsculas.
    assert classify("A CELULA EUCARIONTE TEM NUCLEO E MITOCONDRIAS; A MEMBRANA PLASMATICA")["subject"] == "Biologia"


def test_single_loose_word_is_not_enough():
    assert classify("Comprei uma planta ontem na feira do bairro")["subject"] == OTHER
    assert classify("")["subject"] == OTHER


def test_repetition_is_capped():
    text = "força " * 30 + "A célula, o DNA, a mitose e a meiose; cromossomos e genes."
    assert classify(text)["subject"] == "Biologia"


@pytest.fixture
def history_file(tmp_path, monkeypatch):
    path = tmp_path / "history.jsonl"
    monkeypatch.setattr(history, "HISTORY_PATH", path)
    return path


def test_history_records_subject_and_lists_it(history_file):
    record = history.append_history({"file_name": "bio.png", "text": SAMPLES["Biologia"]})
    assert record["subject"]["subject"] == "Biologia"
    listed = history.list_history()
    assert listed[0]["subject"]["subject"] == "Biologia"
    assert history.get_history(record["id"])["subject"]["subject"] == "Biologia"


def test_old_records_without_subject_are_classified_on_read(history_file):
    old = {"id": "1", "timestamp": "2026-11-14T21:22:51", "file_name": "antigo.png", "text": SAMPLES["História"]}
    history_file.write_text(json.dumps(old, ensure_ascii=False) + "\n", encoding="utf-8")
    assert history.list_history()[0]["subject"]["subject"] == "História"
    assert history.get_history("1")["subject"]["subject"] == "História"


def test_camera_saves_capture_in_subject_folder_before_speaking(tmp_path, monkeypatch):
    import camera.camera_ocr as cam

    monkeypatch.setattr(history, "HISTORY_PATH", tmp_path / "history.jsonl")
    monkeypatch.setattr(cam, "evaluate_report", lambda report, pre, forced: {
        "verdict": "LEGIVEL", "score": 90.0, "interruptions": [], "reasons": [], "forced_capture": forced,
        "image": {k: 0 for k in ("image_quality_score", "blur", "contrast", "brightness", "skew_angle")},
        "text": {k: 0 for k in ("engine_confidence", "variant_consensus", "variant_stability", "variants_run")},
    })
    text = SAMPLES["Química"]
    report = SimpleNamespace(
        text=text, to_dict=lambda: {"text": text}, character_count=len(text), word_count=len(text.split()),
        final_quality_score=80.0, quality_score=80.0, engine_confidence=0.9, confidence_type="heuristic",
        actual_latency_ms=10.0, preprocessing_variant="lens_page", motors_used=["lens_next"],
        variants_used=["lens_page"], language={"code": "pt"}, cache_status="disabled",
    )
    spoken = []
    speaker = SimpleNamespace(speak=lambda t, wav: spoken.append(wav))
    worker = cam.CameraOCR(SimpleNamespace(process=lambda path: report), tmp_path / "captures", True, speaker=speaker)
    worker._run(np.zeros((20, 20, 3), dtype=np.uint8), None, False, [], None)

    folder = tmp_path / "captures" / "Química"
    assert sorted(p.suffix for p in folder.iterdir()) == [".json", ".png", ".txt"]
    assert not list((tmp_path / "captures").glob("*.png"))  # nada solto na raiz
    assert spoken and spoken[0].parent == folder and spoken[0].suffix == ".wav"
    saved = json.loads(next(folder.glob("*.json")).read_text(encoding="utf-8"))
    assert saved["subject"]["subject"] == "Química"
    assert worker.last_evaluation["subject"]["subject"] == "Química"
    assert history.list_history()[0]["subject"]["subject"] == "Química"
