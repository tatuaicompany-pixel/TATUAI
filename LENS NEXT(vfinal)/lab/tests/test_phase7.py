"""Testes da Fase 7: ordem de leitura, métricas P/R/F1, bootstrap, catálogo e runner."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "htr"))

import paddle_engines  # noqa: E402
import runtime_support  # noqa: E402
from metrics import (ItemResult, aggregate, bootstrap_mean, bootstrap_ratio,  # noqa: E402
                     percentile)


def _corpus_falso(raiz: Path, pares: int = 2) -> Path:
    (raiz / "images").mkdir(parents=True)
    (raiz / "ground_truth").mkdir(parents=True)
    for indice in range(1, pares + 1):
        imagem = Image.new("RGB", (160, 80), "white")
        ImageDraw.Draw(imagem).text((8, 30), f"linha {indice}", fill="black")
        imagem.save(raiz / "images" / f"IMG_{indice:04d}.JPG.jpeg")
        (raiz / "ground_truth" / f"IMG_{indice:04d}_transcrição.txt").write_text(
            f"linha {indice}\n", encoding="utf-8")
    return raiz


# --------------------------------------------------------------------------- ordem de leitura

class _FakePage:
    def __init__(self, dados: dict):
        self.json = {"res": dados}


class _FakePipeline:
    def __init__(self, dados: dict):
        self._dados = dados

    def predict(self, imagem):  # noqa: ARG002
        return [_FakePage(self._dados)]


def test_paddle_ordenar_textos_pelos_poligonos_e_nao_pela_ordem_bruta():
    motor = paddle_engines.PaddleRecognizer(
        "fake", "fake", det_model=None, rec_model="fake", card=paddle_engines.CARDS["v5_server"])
    motor._pipeline = _FakePipeline({
        "rec_texts": ["Bottom", "Top"],
        "rec_scores": [0.9, 0.9],
        "rec_polys": [
            [[0, 100], [100, 100], [100, 120], [0, 120]],
            [[0, 10], [100, 10], [100, 30], [0, 30]],
        ],
    })
    resultado = motor.recognize(Image.new("RGB", (200, 200), "white"))
    assert resultado.text.splitlines() == ["Top", "Bottom"]
    assert resultado.line_count == 2


def test_first_sequence_nao_usa_ou_em_array_numpy():
    import numpy as np

    dados = {"dt_polys": np.array([[[0, 0], [1, 1]]]), "boxes": np.array([])}
    assert len(paddle_engines._first_sequence(dados, "dt_polys", "boxes")) == 1
    assert paddle_engines._first_sequence(dados, "inexistente") == []


def test_catalogo_cobre_candidatos_e_separa_idioma_de_manuscrito():
    catalogo = paddle_engines.catalog()
    for identificador in ("ppocr-v5-server", "ppocr-v5-mobile", "ppocr-v5-latin-mobile",
                          "ppocr-v6-medium", "ppocr-v6-small",
                          "ppocr-v5-server-rec-only", "ppocr-v5-latin-rec-only",
                          "ppocr-v5-server-det+latin-rec"):
        assert identificador in catalogo, identificador
    for entrada in catalogo.values():
        cartao = entrada["card"]
        assert cartao.documented_languages.strip()
        assert cartao.documented_handwriting.strip()
        assert cartao.documented_languages != cartao.documented_handwriting
    assert "NÃO DOCUMENTADO" in paddle_engines.CARDS["v5_latin"].documented_handwriting
    assert "0,5806" in paddle_engines.CARDS["v5_server"].documented_handwriting


# --------------------------------------------------------------------------- P/R/F1 e bootstrap

def test_precisao_revocacao_f1_em_substituicao():
    item = ItemResult("i", "abcde", "abXde")
    assert item.chars.substitutions == 1
    assert item.matches == 4
    assert item.precision == pytest.approx(0.8)
    assert item.recall == pytest.approx(0.8)
    assert item.f1 == pytest.approx(0.8)


def test_precisao_revocacao_f1_em_insercao():
    item = ItemResult("i", "abc", "abcd")
    assert item.chars.insertions == 1
    assert item.precision == pytest.approx(0.75)
    assert item.recall == pytest.approx(1.0)
    assert item.f1 == pytest.approx(6 / 7)


def test_agregado_micro_de_p_r_f1():
    itens = [ItemResult("a", "abcde", "abXde"), ItemResult("b", "abc", "abcd")]
    total = aggregate(itens)
    assert total.matches == 7
    assert total.ref_chars == 8
    assert total.hyp_chars == 9
    assert total.precision_micro == pytest.approx(7 / 9)
    assert total.recall_micro == pytest.approx(7 / 8)
    assert total.f1_micro == pytest.approx(2 * (7 / 9) * (7 / 8) / ((7 / 9) + (7 / 8)))


def test_bootstrap_e_deterministico_e_respeita_os_limites():
    numeradores = [1, 2, 0, 3]
    denominadores = [10, 10, 10, 10]
    a = bootstrap_ratio(numeradores, denominadores, n_boot=200, seed=11)
    b = bootstrap_ratio(numeradores, denominadores, n_boot=200, seed=11)
    assert a == b
    assert a["point"] == pytest.approx(0.15)
    assert 0.0 <= a["low"] <= a["point"] <= a["high"] <= 1.0


def test_bootstrap_mean_e_percentil():
    assert percentile([1, 2, 3, 4], 0.5) == pytest.approx(2.5)
    resultado = bootstrap_mean([1.0, 0.0, 1.0], n_boot=50, seed=3)
    assert resultado["point"] == pytest.approx(2 / 3)


# --------------------------------------------------------------------------- runtime

def test_runtime_prepara_cache_e_patch_temporario():
    caminhos = runtime_support.prepare_paddle_runtime()
    assert Path(caminhos.cache_home).is_dir()
    assert caminhos.tempfile_patched is True
    assert caminhos.mkldnn_disabled is True
    assert caminhos.cache_home_short.isascii()


# --------------------------------------------------------------------------- runner + merge

def test_runner_e_merge_geram_artefatos_sem_metricas_inventadas(tmp_path, monkeypatch):
    corpus = _corpus_falso(tmp_path / "corpus", pares=2)
    destino = tmp_path / "runs"
    import phase7_cli

    monkeypatch.setattr(sys, "argv", [
        "phase7_cli.py", "--corpus", str(corpus), "--engines", "null",
        "--variants", "original", "--out", str(destino), "--run-id", "teste",
        "--bootstrap", "20"])
    assert phase7_cli.main() == 0
    resultados = json.loads((destino / "teste" / "results.json").read_text(encoding="utf-8"))
    itens = resultados["engines"][0]["items"]
    assert len(itens) == 2
    assert all(item["cer"] == 1.0 for item in itens)
    assert resultados["engines"][0]["status"] == "ok"

    import phase7_merge

    relatorios = tmp_path / "reports"
    monkeypatch.setattr(sys, "argv", [
        "phase7_merge.py", "--runs", str(destino), "--out", str(relatorios),
        "--bootstrap", "20"])
    assert phase7_merge.main() == 0
    for nome in ("phase7_benchmark.json", "phase7_benchmark.csv",
                 "phase7_model_comparison.md", "phase7_language_matrix.md",
                 "phase7_error_analysis.md", "phase7_architecture_recommendation.md",
                 "phase7_per_image.md", "phase7_per_image.csv", "phase7_manual_review.csv"):
        assert (relatorios / nome).is_file(), nome
    benchmark = json.loads((relatorios / "phase7_benchmark.json").read_text(encoding="utf-8"))
    assert benchmark["ranking"]["page_original_strict_cer"] == []
