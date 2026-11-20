"""Contrato da API para escolha de escrita, catálogo de escritas, reprocessamento e imagem sem texto.

Usa um dublê determinístico que declara `script_options` (como o motor PP-OCRv5) para testar o fluxo
frontend→API→pipeline→motor sem pesos. O motor real é exercitado em test_ppocrv5_engine.py.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from lens_next.api import create_app
from lens_next.recognition import EngineInfo, EngineRegistry, RawLine, RecognitionEngine
from lens_next.recognition.base import PageScriptAnalysis, RecognitionOutput, ScriptCandidateScore
from lens_next.services import build_services

from .conftest import CLIENT_HEADERS, HARDWARE, encode, text_image, upload, wait_terminal


class ScriptAwareEngine(RecognitionEngine):
    def __init__(self, *, empty: bool = False):
        self.info = EngineInfo(
            id="script-aware-test", name="Dublê multiescrita", version="test/1", capability="printed_ocr",
            maturity="provisional", license="n/a", model_ids=("det", "rec"), languages=("pt",), devices=("cpu",),
            memory_estimate_mb=1, script_options=("latin", "cyrillic", "greek"),
        )
        self.hints: list[str | None] = []
        self.empty = empty
        self._loaded = False

    def available_scripts(self):
        return ["latin", "cyrillic"]  # "greek" declarado mas não instalado

    def installed(self):
        return True, "dublê"

    @property
    def loaded(self):
        return self._loaded

    def load(self, device):
        self._loaded = True

    def unload(self):
        self._loaded = False

    def recognize(self, image):
        return self.recognize_page(image).lines

    def recognize_page(self, image, *, script_hint=None):
        self.hints.append(script_hint)
        if self.empty:
            analysis = PageScriptAnalysis("probe-ctc/1", "auto", "no_text", "latin", (), (), None, 0, 0,
                                          "Nenhuma linha de texto detectada.")
            return RecognitionOutput(lines=[], script=analysis, model_ids=("det",))
        key = script_hint or "cyrillic"
        text = "Москва" if key == "cyrillic" else "Moskva"
        line = RawLine(text, 0.95, ((10, 10), (200, 10), (200, 40), (10, 40)), script=key,
                       recognizer_id=f"{key}_rec", direction="ltr")
        mode = "manual" if script_hint else "auto"
        status = "manual" if script_hint else "identified"
        analysis = PageScriptAnalysis("probe-ctc/1", mode, status, key, (),
                                      (ScriptCandidateScore(key, 0.95, 1),), 0.8, 1, 1, f"escrita {key}")
        return RecognitionOutput(lines=[line], script=analysis, model_ids=("det", f"{key}_rec"))


def _client(paths, engine):
    services = build_services(paths, registry=EngineRegistry([engine]), hardware=HARDWARE)
    return TestClient(create_app(services, allowed_hosts={"testserver"}), headers=CLIENT_HEADERS)


PNG = encode(text_image(["Москва"]), "PNG")


def test_scripts_catalog_lists_available_and_unsupported(paths):
    engine = ScriptAwareEngine()
    with _client(paths, engine) as client:
        catalog = client.get("/api/v1/ocr/scripts").json()
    assert catalog["engine_id"] == "script-aware-test" and catalog["manual_selection"] is True
    options = {option["key"]: option for option in catalog["options"]}
    assert options["auto"]["available"] is True
    assert options["latin"]["available"] and options["cyrillic"]["available"]
    assert options["greek"]["available"] is False
    assert {"Hebrew", "Bengali", "Khmer", "Lao"} <= {item["script"] for item in catalog["unsupported"]}


def test_scripts_catalog_without_script_engine(client):
    catalog = client.get("/api/v1/ocr/scripts").json()
    assert catalog["manual_selection"] is False
    assert [option["key"] for option in catalog["options"]] == ["auto"]


def test_auto_job_reports_visual_script_and_line_provenance(paths):
    engine = ScriptAwareEngine()
    with _client(paths, engine) as client:
        job = upload(client, PNG).json()
        assert job["script_hint"] == "auto"
        final = wait_terminal(client, job["id"])
        assert final["state"] == "completed", final
        result = client.get(f"/api/v1/jobs/{final['id']}/result").json()
    assert engine.hints == [None]
    page = result["pages"][0]
    assert page["script_detection"]["status"] == "identified"
    assert page["script_detection"]["script"] == "cyrillic"
    assert page["script_detection"]["script_label"] == "Cirílica"
    line = page["engine_runs"][0]["lines"][0]
    assert line["script"] == "cyrillic" and line["recognizer_id"] == "cyrillic_rec" and line["direction"] == "ltr"
    assert page["engine_runs"][0]["model_ids"] == ["det", "cyrillic_rec"]
    assert result["scripts"]["visual_identification"] == "identified"
    assert result["scripts"]["visual_scripts"] == ["cyrillic"]
    assert result["provenance"]["script_hint"] == "auto"


def test_manual_script_is_passed_to_engine_and_changes_cache_key(paths):
    engine = ScriptAwareEngine()
    with _client(paths, engine) as client:
        first = wait_terminal(client, upload(client, PNG).json()["id"])
        response = client.post("/api/v1/jobs", files={"file": ("doc.png", PNG, "application/octet-stream")},
                                data={"source": "upload", "script": "latin"})
        assert response.status_code == 202 and response.json()["script_hint"] == "latin"
        second = wait_terminal(client, response.json()["id"])
        result = client.get(f"/api/v1/jobs/{second['id']}/result").json()
    assert first["state"] == second["state"] == "completed"
    assert engine.hints == [None, "latin"]  # mesmo arquivo, outra escrita: o cache NÃO foi reutilizado
    assert result["metrics"]["cache"]["result"] == "miss"
    assert result["pages"][0]["script_detection"]["mode"] == "manual"
    assert result["scripts"]["visual_identification"] == "manual"
    assert result["text"]["raw"] == "Moskva"


def test_invalid_or_unavailable_script_is_rejected(paths):
    engine = ScriptAwareEngine()
    with _client(paths, engine) as client:
        for script in ("klingon", "greek"):
            response = client.post("/api/v1/jobs", files={"file": ("doc.png", PNG, "application/octet-stream")},
                                   data={"source": "upload", "script": script})
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "invalid_option"
    assert engine.hints == []


def test_reprocess_reuses_original_with_other_script(paths):
    engine = ScriptAwareEngine()
    with _client(paths, engine) as client:
        first = wait_terminal(client, upload(client, PNG, name="cartaz.png").json()["id"])
        response = client.post(f"/api/v1/jobs/{first['id']}/reprocess", json={"script": "latin"})
        assert response.status_code == 202
        second = response.json()
        assert second["id"] != first["id"] and second["script_hint"] == "latin"
        assert second["document"]["name"] == "cartaz.png"
        final = wait_terminal(client, second["id"])
        assert final["state"] == "completed"
        bad = client.post(f"/api/v1/jobs/{first['id']}/reprocess", json={"script": "klingon"})
        assert bad.status_code == 422
        missing = client.post("/api/v1/jobs/" + "0" * 32 + "/reprocess", json={"script": "latin"})
        assert missing.status_code == 404
    assert engine.hints == [None, "latin"]


def test_reprocess_after_retention_removed_original(paths):
    engine = ScriptAwareEngine()
    with _client(paths, engine) as client:
        first = wait_terminal(client, upload(client, PNG).json()["id"])
        for original in paths.job_documents(first["id"]).glob("original.*"):
            original.unlink()
        response = client.post(f"/api/v1/jobs/{first['id']}/reprocess", json={"script": "latin"})
    assert response.status_code == 404
    assert "não está mais disponível" in response.json()["error"]["message"]


def test_image_without_text_completes_with_explicit_warning(paths):
    engine = ScriptAwareEngine(empty=True)
    with _client(paths, engine) as client:
        final = wait_terminal(client, upload(client, encode(text_image([]), "PNG")).json()["id"])
        result = client.get(f"/api/v1/jobs/{final['id']}/result").json()
        txt = client.get(f"/api/v1/jobs/{final['id']}/export/txt").text
    assert final["state"] == "completed"
    assert result["text"]["raw"] == "" and result["metrics"]["line_count"] == 0
    assert any("Nenhum texto foi detectado" in warning for warning in result["warnings"])
    assert result["pages"][0]["script_detection"]["status"] == "no_text"
    assert result["scripts"]["visual_identification"] == "no_text"
    assert txt.lstrip("\ufeff").strip() == ""  # a exportação TXT grava BOM UTF-8 (compatibilidade com o Bloco de Notas)


def test_manual_script_ignored_with_warning_when_engine_has_no_script_options(client):
    # o dublê padrão (ScriptedEngine) não declara script_options: a API recusa a escolha manual
    response = client.post("/api/v1/jobs", files={"file": ("doc.png", PNG, "application/octet-stream")},
                           data={"source": "upload", "script": "latin"})
    assert response.status_code == 422
