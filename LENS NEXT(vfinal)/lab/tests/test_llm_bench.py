"""Benchmark da revisão pós-OCR: corpus coerente e métricas por palavra corretas (sem rede)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for entry in (str(ROOT / "src"), str(ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from lab.llm_postprocess.bench_cli import run, word_scores  # noqa: E402
from lab.llm_postprocess.corpus_pt import ITEMS, check_corpus  # noqa: E402


def test_corpus_preserva_numero_de_palavras_e_tem_itens_limpos():
    check_corpus()
    assert sum(1 for item in ITEMS if item["kind"] == "clean") >= 5


def test_metricas_por_palavra():
    scores = word_scores("o gatu e a casu", "o gato e a casa", "o gato é a casu")
    assert scores == {"tp": 1, "fp": 1, "fn": 1, "over": 1, "errors": 2, "changed": 2}
    assert word_scores("a b", "a b c", "a b") is None


def test_linha_de_base_nao_altera_nada_e_mede_o_ocr():
    baseline = run("none", "-", None)
    assert baseline["cer_before"] == baseline["cer_after"] > 0 and baseline["words_changed"] == 0


def test_simulacao_adversarial_melhora_sem_alterar_itens_limpos():
    result = run("sim-adversarial", "contextual", None)
    assert result["cer_after"] < result["cer_before"] and result["wer_after"] < result["wer_before"]
    assert result["clean_items_changed"] == 0 and result["over_corrections_of_correct_words"] == 0
