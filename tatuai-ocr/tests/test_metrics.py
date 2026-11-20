from __future__ import annotations

from ocr_engine.metrics.string_metrics import EditAlign, StringMetrics
from ocr_engine.postprocessing.normalization import TextNormalizer
from ocr_engine.core.config import EngineConfig


def run_self_test() -> bool:
    passed = 0
    total = 0

    def assert_equal(name, actual, expected):
        nonlocal passed, total
        total += 1
        if actual == expected:
            passed += 1
            print(f"[PASS] {name}")
        else:
            print(f"[FAIL] {name}: esperado {expected}, obtido {actual}")

    def assert_approx(name, actual, expected, tol=1e-6):
        nonlocal passed, total
        total += 1
        if abs(actual - expected) <= tol:
            passed += 1
            print(f"[PASS] {name}")
        else:
            print(f"[FAIL] {name}: esperado {expected}, obtido {actual}")

    assert_equal("Levenshtein distância", EditAlign.levenshtein_row("gato", "gatos"), 1)
    assert_approx("Similaridade", StringMetrics.similarity("gato", "gatos"), 0.8)
    cer = StringMetrics.calculate_cer("computação", "computacao")
    assert_approx("CER", cer["cer"], 2 / 10, 1e-4)
    wer = StringMetrics.calculate_wer("casa grande", "casa pequena")
    assert_approx("WER", wer["wer"], 0.5, 1e-4)
    assert_equal("WER insertions unpack", wer["insertions"] + wer["deletions"] + wer["substitutions"], 1)
    token_prf = StringMetrics.token_prf("casa casa casa", "casa casa")
    assert_approx("Token precision", token_prf["precision"], 1.0, 1e-4)
    assert_approx("Token recall", token_prf["recall"], 2 / 3, 1e-4)
    diac = StringMetrics.diacritic_metrics("ação", "acao")
    assert_approx("Diacritic recall", diac["recall"], 0.0, 1e-4)
    punct = StringMetrics.punctuation_metrics("Olá, mundo.", "Olá, mundo!")
    assert_approx("Punctuation recall", punct["recall"], 0.5, 1e-4)
    norm = TextNormalizer(EngineConfig()).normalize("  Cão   de   guarda  ")
    assert_equal("Normalização espaços", norm, "Cão de guarda")
    print(f"\nResultado: {passed}/{total} testes passaram.")
    return passed == total


def test_levenshtein():
    assert EditAlign.levenshtein_row("gato", "gatos") == 1


def test_cer_wer():
    assert abs(StringMetrics.calculate_cer("computação", "computacao")["cer"] - 0.2) < 1e-4
    wer = StringMetrics.calculate_wer("casa grande", "casa pequena")
    assert abs(wer["wer"] - 0.5) < 1e-4
    assert wer["substitutions"] == 1


def test_self_test_bundle():
    assert run_self_test()
