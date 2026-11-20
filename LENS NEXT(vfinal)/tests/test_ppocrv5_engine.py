"""Integração com o motor REAL PP-OCRv5 mobile (pesos oficiais instalados) e com a API.

São testes de FUMAÇA com texto renderizado (ground truth exato por construção): provam carregamento dos modelos,
detecção, roteamento por escrita, reconhecimento latino e não latino, orientação e o fluxo completo da API.
NÃO são benchmark: as métricas por escrita ficam em lab/ppocrv5 e docs/ai/language-coverage.md.
Pulados (skip) quando os pesos não estão instalados ou as fontes do Windows não existem.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from lens_next.api import create_app
from lens_next.paths import default_models_dir
from lens_next.recognition import build_default_registry
from lens_next.recognition.engines.ppocrv5_engine import ENGINE_ID, PpOcrV5Engine
from lens_next.recognition.ppocrv5.store import ModelStore
from lens_next.services import build_services

from .conftest import CLIENT_HEADERS, HARDWARE, encode, upload, wait_terminal

pytestmark = pytest.mark.engine
FONTS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
STORE = ModelStore(default_models_dir())
_ENGINE = PpOcrV5Engine(STORE)
if not _ENGINE.installed()[0]:
    pytest.skip(f"pesos PP-OCRv5 não instalados em {STORE.root}", allow_module_level=True)


def _font(name: str, size: int = 40):
    path = FONTS / name
    if not path.is_file():
        pytest.skip(f"fonte {name} indisponível")
    return ImageFont.truetype(str(path), size)


def render(lines: list[str], font: str = "arial.ttf", size: int = 40, width: int = 1500) -> Image.Image:
    face = _font(font, size)
    image = Image.new("RGB", (width, 60 + len(lines) * (size + 40)), "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        draw.text((40, 30 + index * (size + 40)), line, fill="black", font=face)
    return image


def texts(output) -> list[str]:
    return [line.text for line in sorted(output.lines, key=lambda line: line.polygon[0][1])]


@pytest.fixture(scope="module")
def engine():
    _ENGINE.load("cpu")
    yield _ENGINE
    _ENGINE.unload()


def test_models_and_engine_initialize(engine):
    installed, detail = engine.installed()
    assert installed and "12 reconhecedor(es)" in detail
    assert engine.loaded and engine.info.id == ENGINE_ID and engine.info.priority < 100
    assert set(engine.available_scripts()) >= {"latin", "cyrillic", "greek", "arabic", "korean", "cjk"}


def test_latin_multiline_with_diacritics(engine):
    lines = ["Ação, coração e informação são três palavras.", "Você também está à disposição: R$ 1.234,56."]
    output = engine.recognize_page(render(lines))
    assert texts(output) == lines
    assert output.script.status == "identified" and output.script.script == "latin"
    assert {line.recognizer_id for line in output.lines} == {"latin_PP-OCRv5_mobile_rec"}
    assert all(len(line.polygon) == 4 and 0.0 <= line.confidence <= 1.0 for line in output.lines)


@pytest.mark.parametrize("key, font, lines", [
    ("cyrillic", "arial.ttf", ["Съешь же ещё этих мягких французских булок.", "Москва — столица России, 2024 год."]),
    ("greek", "arial.ttf", ["Η γρήγορη καφέ αλεπού πηδάει πάνω από το σκυλί.", "Αθήνα είναι η πρωτεύουσα της Ελλάδας."]),
    ("cjk", "msyh.ttc", ["我们今天去北京大学参观。", "東京は日本の首都です。"]),
])
def test_non_latin_scripts_are_routed_and_recognized(engine, key, font, lines):
    output = engine.recognize_page(render(lines, font))
    assert output.script.status == "identified" and output.script.script == key
    assert texts(output) == lines


def test_korean_is_routed_to_hangul_recognizer(engine):
    lines = ["대한민국의 수도는 서울입니다.", "오늘은 날씨가 좋습니다."]
    output = engine.recognize_page(render(lines, "malgun.ttf"))
    assert output.script.script == "korean"
    assert {line.recognizer_id for line in output.lines} == {"korean_PP-OCRv5_mobile_rec"}
    # tolerância de 1 caractere por linha: smoke test, não benchmark
    for got, expected in zip(texts(output), lines):
        assert sum(a != b for a, b in zip(got, expected)) + abs(len(got) - len(expected)) <= 1, got


def test_mixed_page_routes_each_line(engine):
    lines = ["Relatório de viagem a Moscou em março.", "Москва — столица России, 2024 год.",
             "O hotel ficava perto da praça principal."]
    output = engine.recognize_page(render(lines))
    assert texts(output) == lines
    by_text = {line.text: line.script for line in output.lines}
    assert by_text[lines[1]] == "cyrillic" and by_text[lines[0]] == "latin"
    assert "cyrillic" in output.script.secondary


def test_manual_script_hint_forces_recognizer(engine):
    output = engine.recognize_page(render(["Москва — столица России."]), script_hint="cyrillic")
    assert output.script.mode == "manual" and output.script.status == "manual"
    assert output.lines[0].recognizer_id == "cyrillic_PP-OCRv5_mobile_rec"
    with pytest.raises(ValueError):
        engine.recognize_page(render(["x"]), script_hint="klingon")


def test_blank_image_has_no_text(engine):
    output = engine.recognize_page(Image.new("RGB", (800, 400), "white"))
    assert output.lines == [] and output.script.status == "no_text"


def test_upside_down_line_is_recovered(engine):
    image = render(["Universidade Federal — Departamento de Física"]).transpose(Image.Transpose.ROTATE_180)
    output = engine.recognize_page(image)
    assert texts(output) == ["Universidade Federal — Departamento de Física"]


def test_rapidocr_fallback_remains_registered():
    registry = build_default_registry(default_models_dir())
    ids = [engine.info.id for engine in registry.all()]
    assert ids == [ENGINE_ID, "rapidocr-ppocrv6-small"]
    assert registry.installed_for("printed_ocr")[0].info.id == ENGINE_ID


def test_api_end_to_end_with_real_engine_and_rotated_page(paths):
    services = build_services(paths, hardware=HARDWARE, models_dir=default_models_dir())
    lines = ["Relatório anual de atividades da instituição.", "O projeto foi concluído em março de 2025."]
    page = render(lines, size=36, width=1240)
    canvas = Image.new("RGB", (1240, 1754), "white")
    canvas.paste(page, (0, 200))
    rotated = canvas.transpose(Image.Transpose.ROTATE_270)  # página girada 90° no sentido horário
    with TestClient(create_app(services, allowed_hosts={"testserver"}), headers=CLIENT_HEADERS) as client:
        final = wait_terminal(client, upload(client, encode(rotated, "PNG"), "girada.png").json()["id"], timeout=180)
        assert final["state"] == "completed", final
        result = client.get(f"/api/v1/jobs/{final['id']}/result").json()
        txt = client.get(f"/api/v1/jobs/{final['id']}/export/txt").content.decode("utf-8")
    services.registry.unload_all()
    page_result = result["pages"][0]
    assert page_result["preprocessing"]["orientation_status"] == "applied"
    assert page_result["preprocessing"]["rotation_degrees"] == 90
    assert (page_result["width_px"], page_result["height_px"]) == (1240, 1754)  # prévia e coordenadas em pé
    assert result["text"]["raw"].splitlines() == lines
    assert result["engines_run"][0]["engine_id"] == ENGINE_ID
    assert page_result["script_detection"]["script"] == "latin"
    assert all(line["recognizer_id"] == "latin_PP-OCRv5_mobile_rec" for line in page_result["engine_runs"][0]["lines"])
    assert lines[0] in txt and lines[1] in txt
