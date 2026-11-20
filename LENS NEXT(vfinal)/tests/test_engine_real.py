"""Teste de integração com o motor real (RapidOCR · PP-OCRv6 small).

É um teste de FUMAÇA com texto sintético: prova que o motor está instalado, integrado e preserva
acentos. NÃO é benchmark e não autoriza promoção do motor (ver lab/PROTOCOLO_BENCHMARK.md).
"""

import pytest
from fastapi.testclient import TestClient

from lens_next.api import create_app
from lens_next.recognition import EngineRegistry
from lens_next.recognition.engines.rapidocr_engine import RapidOcrEngine
from lens_next.services import build_services

from .conftest import HARDWARE, encode, text_image, upload, wait_terminal

pytestmark = pytest.mark.engine

LINES = ["Ação, coração e informação são três palavras.", "Você também está à disposição: R$ 1.234,56."]


def test_real_engine_end_to_end(paths):
    # Registro explícito: o RapidOCR continua instalado como alternativa ao PP-OCRv5 e precisa seguir funcional.
    registry = EngineRegistry([RapidOcrEngine()], max_loaded=1)
    engine = registry.all()[0]
    installed, detail = engine.installed()
    assert installed, detail
    svc = build_services(paths, registry=registry, hardware=HARDWARE)
    with TestClient(create_app(svc, allowed_hosts={"testserver"}), headers={"X-Lens-Request": "1"}) as client:
        png = encode(text_image(LINES, size=(1400, 300), font_size=40), "PNG")
        final = wait_terminal(client, upload(client, png, "fumaca.png").json()["id"], timeout=120)
        assert final["state"] == "completed", final
        result = client.get(f"/api/v1/jobs/{final['id']}/result").json()
    assert result["text"]["raw"].splitlines() == LINES
    assert result["engines_run"][0]["engine_id"] == "rapidocr-ppocrv6-small"
    assert result["engines_run"][0]["maturity"] == "provisional"
    assert result["language"]["language"] in ("pt", None)
    assert result["scripts"]["scripts"][0]["script"] == "Latin"
    registry.unload_all()
