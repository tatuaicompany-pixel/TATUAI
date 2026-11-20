"""Testes unitários do motor PP-OCRv5 que NÃO exigem pesos: roteamento por escrita, ordem RTL, decodificação CTC,
armazenamento/integridade dos modelos, manifesto, layout RTL e preparo de página."""

from __future__ import annotations

import hashlib
import io

import numpy as np
import pytest
from PIL import Image

from lens_next.contracts import QualityReport
from lens_next.layout import order_page
from lens_next.preprocessing import PagePreparer, recognition_input, upright
from lens_next.preprocessing.page import PagePlan
from lens_next.recognition import RawLine
from lens_next.recognition.ppocrv5 import manifest
from lens_next.recognition.ppocrv5.bidi import visual_to_logical
from lens_next.recognition.ppocrv5.onnx_ops import RecognizedText, TextRecognizer
from lens_next.recognition.ppocrv5.script_router import (
    LineEvidence,
    best_reading,
    decide,
    line_score,
    manual_decision,
)
from lens_next.recognition.ppocrv5.store import ModelIntegrityError, ModelStore

R = RecognizedText


# --- roteamento por escrita ----------------------------------------------------------------

def test_line_score_counts_only_native_letters():
    assert line_score("latin", R("Ação", 0.9)) == pytest.approx(0.9)
    # reconhecedor cirílico emitindo latim (todos os dicionários têm A–Z) não ganha evidência
    assert line_score("cyrillic", R("Moscow", 0.95)) == pytest.approx(0.0)
    assert line_score("cyrillic", R("Москва", 0.95)) == pytest.approx(0.95)
    # metade das letras na escrita nativa → metade do escore
    assert line_score("greek", R("ΑΒab", 0.8)) == pytest.approx(0.4)
    # sem letras (só dígitos/pontuação) → sem evidência
    assert line_score("latin", R("12/03, 2024", 0.99)) is None


def test_decide_identifies_dominant_script_with_margin():
    keys = ("latin", "cyrillic", "greek")
    evidence = [
        LineEvidence(300, {"latin": R("Mockba", 0.40), "cyrillic": R("Москва", 0.97), "greek": R("Μοσκβα", 0.30)}),
        LineEvidence(200, {"latin": R("cTonnua", 0.35), "cyrillic": R("столица", 0.95), "greek": R("x", 0.1)}),
    ]
    decision = decide(evidence, keys)
    assert decision.status == "identified"
    assert decision.primary == "cyrillic"
    assert decision.candidates[0].key == "cyrillic" and decision.margin > 0.3


def test_decide_flags_ambiguity_and_weak_evidence():
    keys = ("latin", "cyrillic")
    close = [LineEvidence(100, {"latin": R("TAXI", 0.90), "cyrillic": R("ТАХІ", 0.88)})]
    assert decide(close, keys).status == "ambiguous"
    weak = [LineEvidence(100, {"latin": R("xq", 0.30), "cyrillic": R("жщ", 0.20)})]
    assert decide(weak, keys).status == "undetermined"
    digits = [LineEvidence(100, {"latin": R("2024", 0.99), "cyrillic": R("2024", 0.99)})]
    undetermined = decide(digits, keys)
    assert undetermined.status == "undetermined" and undetermined.primary == "latin"
    assert decide([], keys).status == "no_text"


def test_unsupported_script_read_by_latin_is_undetermined():
    # medido na calibração: armênio lido pelo reconhecedor latino → letras latinas com confiança ~0,6
    keys = ("latin", "greek")
    evidence = [LineEvidence(300, {"latin": R("nnq unh dunu u wquun", 0.62), "greek": R("ηη", 0.3)}),
                LineEvidence(200, {"latin": R("Eruuunp huuuunuuh", 0.58), "greek": R("x", 0.1)})]
    decision = decide(evidence, keys)
    assert decision.primary == "latin" and decision.status == "undetermined"
    assert "Evidência insuficiente" in decision.detail


def test_decide_detects_strong_secondary_script_on_mixed_page():
    keys = ("latin", "cyrillic")
    evidence = [
        LineEvidence(400, {"latin": R("Relatório de viagem", 0.97), "cyrillic": R("Relatório", 0.2)}),
        LineEvidence(400, {"latin": R("O hotel ficava perto", 0.96), "cyrillic": R("x", 0.1)}),
        LineEvidence(300, {"latin": R("Mockba", 0.30), "cyrillic": R("Москва — столица", 0.98)}),
    ]
    decision = decide(evidence, keys)
    assert decision.primary == "latin"
    assert decision.secondary == ("cyrillic",)
    assert decision.route == ("latin", "cyrillic")
    # a cobertura considera o melhor reconhecedor da rota em cada linha: a página mista não vira "indeterminada"
    assert decision.status == "identified"


def test_best_reading_per_line_and_manual_decision():
    readings = {"latin": R("Mockba", 0.4), "cyrillic": R("Москва", 0.97)}
    assert best_reading(("latin", "cyrillic"), readings)[0] == "cyrillic"
    # sem letras em nenhuma leitura: fica a de maior confiança
    assert best_reading(("latin", "cyrillic"), {"latin": R("12", 0.9), "cyrillic": R("12", 0.5)})[0] == "latin"
    manual = manual_decision("greek", 7)
    assert manual.status == "manual" and manual.route == ("greek",)


# --- ordem RTL ------------------------------------------------------------------------------

@pytest.mark.parametrize("visual, logical", [
    ("سلام"[::-1], "سلام"),                            # palavra árabe em ordem visual → lógica
    ("ملاعلا ابحرم", "مرحبا العالم"),                   # ordem das palavras também invertida
    ("2024 ماع", "عام 2024"),                          # números mantêm a ordem interna
    ("3.14 ةميق", "قيمة 3.14"),                        # separador decimal fica dentro do trecho LTR
    ("(ABC) صن", "نص (ABC)"),                          # parênteses: trecho latino preservado, pares espelhados
    ("١٢٣ مقر", "رقم ١٢٣"),                            # algarismos arábico-índicos (classe AN) não são invertidos
])
def test_visual_to_logical(visual, logical):
    assert visual_to_logical(visual) == logical


# --- decodificação CTC ------------------------------------------------------------------------

def _decoder(chars: list[str]) -> TextRecognizer:
    rec = TextRecognizer.__new__(TextRecognizer)
    rec.characters = ["blank", *chars, " "]
    return rec


def test_ctc_decode_collapses_repeats_and_blanks():
    rec = _decoder(["a", "b"])
    sequence = [1, 1, 0, 1, 2, 2, 0, 3, 2]  # a a _ a b b _ ␠ b  →  "aab b"
    probs = np.full((len(sequence), 4), 0.01, dtype=np.float32)
    for t, index in enumerate(sequence):
        probs[t, index] = 0.9
    decoded = rec.decode(probs)
    assert decoded.text == "aab b"
    assert decoded.confidence == pytest.approx(0.9)
    assert rec.decode(np.eye(4, dtype=np.float32)[[0, 0, 0]]).text == ""


# --- manifesto e armazenamento de modelos ---------------------------------------------------------

def test_manifest_is_consistent():
    for spec in manifest.RECOGNIZERS.values():
        assert spec.model_id in manifest.MODELS
        assert manifest.MODELS[spec.model_id].role == "rec"
    for model in manifest.MODELS.values():
        assert model.repo.startswith("PaddlePaddle/") and model.repo.endswith("_onnx")
        assert len(model.revision) == 40
        assert set(model.files) == {"inference.onnx", "inference.yml"}
        assert all(len(f.sha256) == 64 and f.size > 0 for f in model.files.values())
        assert model.url("inference.onnx").startswith(f"https://huggingface.co/{model.repo}/resolve/{model.revision}/")
    assert "en" not in manifest.AUTO_RECOGNIZERS and "eslav" not in manifest.AUTO_RECOGNIZERS
    assert manifest.RECOGNIZERS["arabic"].direction == "rtl"
    assert not set(manifest.UNSUPPORTED_SCRIPTS) & {s for r in manifest.RECOGNIZERS.values() for s in r.native_scripts}


def test_validation_states_are_complete_and_never_claim_unmeasured_support():
    assert set(manifest.VALIDATION) == set(manifest.RECOGNIZERS)
    for key, (state, detail) in manifest.VALIDATION.items():
        assert state in {"validated", "limited", "not_validated"} and detail
        if not manifest.RECOGNIZERS[key].auto:  # fora da medição automática: nunca "validada"
            assert state == "not_validated"
    limits = {item["language"]: item for item in manifest.LANGUAGE_LIMITS}
    assert limits["vi"]["recognizer"] == "latin" and limits["vi"]["status"] == "unsupported"
    assert {limits["bn"]["status"], limits["lo"]["status"]} == {"misidentified"}
    assert all(item["recognizer"] in manifest.RECOGNIZERS for item in manifest.LANGUAGE_LIMITS)


class _FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def _fake_model(monkeypatch, payloads: dict[str, bytes]) -> str:
    model_id = "FAKE_model"
    spec = manifest.ModelSpec(
        id=model_id, role="rec", repo="PaddlePaddle/FAKE_model_onnx", revision="0" * 40,
        files={name: manifest.FileSpec(hashlib.sha256(data).hexdigest(), len(data)) for name, data in payloads.items()},
    )
    monkeypatch.setitem(manifest.MODELS, model_id, spec)
    import lens_next.recognition.ppocrv5.store as store_module
    monkeypatch.setitem(store_module.MODELS, model_id, spec)
    return model_id


def test_store_install_verifies_hash_and_is_atomic(tmp_path, monkeypatch):
    payloads = {"inference.onnx": b"onnx-bytes", "inference.yml": b"yml: 1\n"}
    model_id = _fake_model(monkeypatch, payloads)
    store = ModelStore(tmp_path)
    assert store.quick_status(model_id).present is False
    requested = []

    def opener(url):
        requested.append(url)
        return _FakeResponse(payloads[url.rsplit("/", 1)[-1]])

    assert store.install([model_id], opener=opener) == [model_id]
    assert all(url.startswith("https://huggingface.co/PaddlePaddle/FAKE_model_onnx/resolve/") for url in requested)
    assert store.verify(model_id).verified is True
    assert store.install([model_id], opener=opener) == []  # íntegro: nada a baixar

    (tmp_path / model_id / "inference.yml").write_bytes(b"yml: 2\n")  # mesmo tamanho, conteúdo adulterado
    status = store.verify(model_id)
    assert status.present and status.verified is False


def test_store_rejects_corrupted_download_without_leaving_files(tmp_path, monkeypatch):
    model_id = _fake_model(monkeypatch, {"inference.onnx": b"expected", "inference.yml": b"y"})
    store = ModelStore(tmp_path)
    with pytest.raises(ModelIntegrityError):
        store.install([model_id], opener=lambda url: _FakeResponse(b"tampered" if url.endswith(".onnx") else b"y"))
    leftovers = [p.name for p in (tmp_path / model_id).iterdir()] if (tmp_path / model_id).exists() else []
    assert "inference.onnx" not in leftovers and not any(name.endswith(".part") for name in leftovers)


# --- layout RTL e proveniência por linha --------------------------------------------------------

def _box(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def test_layout_orders_rtl_rows_right_to_left_and_keeps_provenance():
    raws = [
        RawLine("أول", 0.9, _box(600, 10, 900, 40), script="arabic", recognizer_id="arabic_PP-OCRv5_mobile_rec",
                direction="rtl"),
        RawLine("ثاني", 0.9, _box(100, 12, 400, 42), script="arabic", recognizer_id="arabic_PP-OCRv5_mobile_rec",
                direction="rtl"),
        RawLine("Latin", 0.9, _box(10, 100, 300, 130), script="latin", recognizer_id="latin_PP-OCRv5_mobile_rec"),
    ]
    page = order_page(raws, 0, 0.8)
    assert [line.text for line in page.lines] == ["أول", "ثاني", "Latin"]
    assert page.lines[0].direction == "rtl" and page.lines[2].direction == "ltr"
    assert page.lines[0].recognizer_id == "arabic_PP-OCRv5_mobile_rec" and page.lines[2].script == "latin"


# --- preparo de página ----------------------------------------------------------------------------

def _quality(contrast: float) -> QualityReport:
    return QualityReport(width_px=10, height_px=10, megapixels=0.0, brightness_mean=200, contrast_std=contrast,
                         sharpness_laplacian_var=500, level="good", level_method="t")


def test_preparer_without_models_only_reports_unavailable_and_low_contrast():
    preparer = PagePreparer(None)
    plan = preparer.plan(Image.new("RGB", (40, 20), "white"), _quality(10.0))
    assert plan.rotation == 0 and plan.autocontrast is True
    assert plan.report.orientation_status == "unavailable"
    assert preparer.plan(Image.new("RGB", (40, 20), "white"), _quality(60.0)).autocontrast is False


def test_rotation_correction_matches_classifier_label_semantics():
    # rótulo = rotação HORÁRIA presente; a correção devolve a página original
    page = Image.new("RGB", (30, 10), "white")
    page.putpixel((0, 0), (255, 0, 0))
    rotated_cw = page.transpose(Image.Transpose.ROTATE_270)  # 90° no sentido horário
    from lens_next.contracts import PagePreprocessing

    report = PagePreprocessing(method="t", orientation_status="applied", detail="")
    fixed = upright(rotated_cw, PagePlan(rotation=90, autocontrast=False, report=report))
    assert fixed.size == page.size and fixed.getpixel((0, 0)) == (255, 0, 0)
    dim = Image.new("RGB", (20, 20), (120, 120, 120))
    dim.paste((140, 140, 140), (0, 0, 10, 20))
    stretched = recognition_input(dim, PagePlan(rotation=0, autocontrast=True, report=report))
    assert stretched.getextrema()[0] == (0, 255)


# --- orientação de linha como sinal (regressão de 2026-11-04) --------------------------------

class _FakeDetector:
    """Duas linhas horizontais de 240×40 px."""

    def __call__(self, bgr):
        from lens_next.recognition.ppocrv5.onnx_ops import DetectedBox

        boxes = []
        for top in (20, 100):
            points = np.array([[20, top], [260, top], [260, top + 40], [20, top + 40]], dtype=np.float32)
            boxes.append(DetectedBox(points=points, score=0.9))
        return boxes


class _FlagEverything:
    """Classificador de linha que marca TODA linha como 180° (o erro medido em devanágari, p(180°) ≈ 1,0)."""

    def is_upside_down(self, crops):
        return [True] * len(crops)


class _FakeRecognizer:
    """Lê corretamente só na escrita certa e só com a linha em pé (gradiente claro→escuro da esquerda p/ direita)."""

    def __init__(self, key: str, correct: str, text: str):
        self.key, self.correct, self.text = key, correct, text
        self.calls = 0

    def __call__(self, crop):
        self.calls += 1
        gray = crop.mean(axis=2)
        upright = gray[:, : gray.shape[1] // 2].mean() > gray[:, gray.shape[1] // 2:].mean()
        if self.key == self.correct:
            return R(self.text, 0.98) if upright else R("", 0.0)
        return R("xx", 0.30)  # leitura sem sentido: letras latinas, confiança baixa


def _page(reversed_rows: tuple[int, ...] = ()) -> Image.Image:
    ramp = np.tile(np.linspace(250, 30, 300, dtype=np.float32), (160, 1))
    for top in reversed_rows:  # linha realmente de cabeça para baixo: gradiente invertido
        ramp[top: top + 40, 20:260] = ramp[top: top + 40, 20:260][:, ::-1]
    return Image.fromarray(np.repeat(ramp[:, :, None], 3, axis=2).astype(np.uint8))


def _fake_engine(tmp_path, monkeypatch, correct: str, text: str):
    from lens_next.recognition.engines.ppocrv5_engine import PpOcrV5Engine

    engine = PpOcrV5Engine(ModelStore(tmp_path / "models"))
    keys = list(manifest.AUTO_RECOGNIZERS)
    monkeypatch.setattr(engine, "available_scripts", lambda: keys)
    engine._detector = _FakeDetector()
    engine._textline = _FlagEverything()
    fakes = {key: _FakeRecognizer(key, correct, text) for key in keys}
    engine._recognizers.update(fakes)
    return engine, fakes


def test_upright_lines_falsely_flagged_as_180_still_route_to_correct_script(tmp_path, monkeypatch):
    engine, fakes = _fake_engine(tmp_path, monkeypatch, "devanagari", "नमस्ते दुनिया")
    output = engine.recognize_page(_page())
    assert output.script.status == "identified" and output.script.script == "devanagari"
    assert [line.text for line in output.lines] == ["नमस्ते दुनिया", "नमस्ते दुनिया"]
    assert output.script.lines_flipped == 0
    # linha confirmada em pé não é relida girada pelos 10 reconhecedores (custo da correção limitado)
    assert sum(fake.calls for fake in fakes.values()) <= 2 * len(fakes) + 4


def test_truly_upside_down_line_is_still_recovered(tmp_path, monkeypatch):
    engine, _ = _fake_engine(tmp_path, monkeypatch, "thai", "ภาษาไทย")
    output = engine.recognize_page(_page(reversed_rows=(100,)))
    assert output.script.script == "thai"
    assert [line.text for line in output.lines] == ["ภาษาไทย", "ภาษาไทย"]
    assert output.script.lines_flipped == 1


def test_latin_early_accept_skips_other_recognizers(tmp_path, monkeypatch):
    """Página latina nítida: o reconhecedor latino decide sozinho (caso mais comum; custo mínimo)."""

    engine, fakes = _fake_engine(tmp_path, monkeypatch, "latin", "Relatorio anual de atividades")
    engine._textline = type("NoFlags", (), {"is_upside_down": lambda self, crops: [False] * len(crops)})()
    output = engine.recognize_page(_page())
    assert output.script.status == "identified" and output.script.script == "latin"
    assert "demais escritas não sondadas" in output.script.detail
    assert all(fake.calls == 0 for key, fake in fakes.items() if key != "latin")
