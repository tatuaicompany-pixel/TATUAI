from __future__ import annotations

from ocr_engine.language.detector import LanguageDetector, detect_language

PT = (
    "Prezado cliente, informamos que a mensalidade referente ao mês de março já está "
    "disponível para pagamento. Não é necessário comparecer à agência."
)
EN = (
    "Dear customer, this document confirms that the invoice for the current month is "
    "available and the amount will be charged to your account."
)
ES = (
    "Estimado cliente, le informamos que los datos del documento están disponibles y "
    "que el importe será cargado en su cuenta muy pronto."
)


def test_detects_portuguese():
    result = detect_language(PT)
    assert result["code"] == "pt"
    assert result["name"] == "Português"
    assert result["confidence"] > 0.35
    assert result["method"] == "heuristic-stopwords"


def test_detects_english():
    assert detect_language(EN)["code"] == "en"


def test_detects_spanish():
    assert detect_language(ES)["code"] == "es"


def test_short_or_garbage_text_is_unknown_not_guessed():
    for text in ("", "   ", "ab", "1234 5678", "@@@ ### %%%"):
        result = detect_language(text)
        assert result["code"] == "unknown"
        assert result["confidence"] == 0.0


def test_detector_never_raises_on_weird_input():
    for value in (None, 12345, b"bytes", {"a": 1}, ["x"]):
        result = detect_language(value)  # type: ignore[arg-type]
        assert result["code"] in {"unknown", "pt", "en", "es"}
        assert "method" in result


def test_candidates_are_reported_for_transparency():
    result = detect_language(PT)
    codes = [item["code"] for item in result["candidates"]]
    assert set(codes) == set(LanguageDetector.supported)
    assert result["candidates"][0]["code"] == "pt"


def test_report_carries_language_without_breaking_ocr_fields():
    from ocr_engine.core.models import DiagnosticsReport

    report = DiagnosticsReport(text=PT, language=detect_language(PT))
    payload = report.to_dict()
    assert payload["language"]["code"] == "pt"
    assert payload["text"] == PT
