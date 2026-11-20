from PIL import Image, ImageFilter

from lens_next.contracts import Block
from lens_next.language import identify_language, identify_scripts
from lens_next.layout import order_page
from lens_next.postprocess import compose_processed_text
from lens_next.quality import analyze_quality
from lens_next.recognition import RawLine

from .conftest import text_image

CANDIDATES = ["pt", "en", "es", "fr", "de", "it"]


def test_quality_blur_lowers_sharpness():
    sharp = text_image(["Texto nítido para medir bordas"] * 4, size=(1400, 600))
    blurred = sharp.filter(ImageFilter.GaussianBlur(6))
    q_sharp, q_blur = analyze_quality(sharp), analyze_quality(blurred)
    assert q_sharp.sharpness_laplacian_var > 5 * q_blur.sharpness_laplacian_var
    assert q_blur.level in ("fair", "poor")
    assert "não calibrados" in q_sharp.level_method


def test_quality_tiny_image_is_poor():
    assert analyze_quality(Image.new("RGB", (200, 100), "white")).level == "poor"


def test_scripts_latin_cyrillic_and_mixed_tokens_preserved():
    text = "Olá mundo Привет мир pаpа"  # 'pаpа' mistura latim e cirílico
    report = identify_scripts(text)
    scripts = {s.script for s in report.scripts}
    assert {"Latin", "Cyrillic"} <= scripts
    assert report.mixed_script_tokens == 1
    assert report.visual_identification == "unavailable"


def test_scripts_ignore_digits_and_punctuation():
    report = identify_scripts("123 — 4.567,89 !!")
    assert report.scripts == []


def test_language_portuguese_english_spanish():
    pt = "O relatório foi entregue à comissão e não houve mudanças, mas ainda há dúvidas sobre o prazo para a obra."
    en = "The report was delivered to the committee and there were no changes, but the deadline is still not clear."
    es = "El informe fue entregado a la comisión y no hubo cambios, pero todavía hay dudas sobre el plazo de la obra."
    for text, expected in ((pt, "pt"), (en, "en"), (es, "es")):
        report = identify_language(text, CANDIDATES, identify_scripts(text))
        assert report.status == "identified", (expected, report)
        assert report.language == expected


def test_language_short_text_undetermined():
    report = identify_language("Nota fiscal 123", CANDIDATES, identify_scripts("Nota fiscal 123"))
    assert report.status == "undetermined" and report.language is None


def test_language_not_applicable_for_non_latin():
    text = "Привет мир это тест текста на русском языке"
    report = identify_language(text, CANDIDATES, identify_scripts(text))
    assert report.status == "not_applicable"


def box(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def test_reading_order_rows_and_paragraphs():
    raw = [
        RawLine("segunda coluna", 0.9, box(400, 10, 600, 40)),
        RawLine("primeira", 0.9, box(10, 12, 200, 42)),
        RawLine("linha dois", 0.5, box(10, 50, 300, 80)),
        RawLine("novo parágrafo", 0.9, box(10, 160, 300, 190)),
    ]
    page = order_page(raw, 0, uncertainty_threshold=0.8)
    assert [line.text for line in page.lines] == ["primeira", "segunda coluna", "linha dois", "novo parágrafo"]
    assert [len(b.line_ids) for b in page.blocks] == [3, 1]
    assert page.blocks[0].text == "primeira segunda coluna\nlinha dois"
    assert page.lines[2].uncertain is True and page.lines[0].uncertain is False


def test_processed_text_preserves_raw_and_records_provenance():
    raw = "Ação  do   projeto  \nﬁm"
    blocks = [[Block(id="p1-b1", kind="paragraph", line_ids=["a", "b"], bbox=(0, 0, 1, 1), text=raw)]]
    processed, steps = compose_processed_text(raw, blocks)
    assert processed == "Ação do projeto\nﬁm"  # NFC compõe acentos; ligadura ﬁ preservada (sem NFKC)
    assert [s.step for s in steps] == ["reading-layout", "unicode-nfc", "whitespace"]
    assert steps[1].changes > 0 and steps[2].changes == 1
    assert all(s.deterministic for s in steps)
    assert raw == "Ação  do   projeto  \nﬁm"
