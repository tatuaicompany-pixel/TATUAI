import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from docx import Document
from fastapi.testclient import TestClient

from lens_next.api import create_app
from lens_next.detection import handwriting as handwriting_detection
from lens_next.recognition import EngineRegistry
from lens_next.services import build_services

from .conftest import HARDWARE, ScriptedEngine, encode, pdf_bytes, text_image, upload, wait_terminal

PNG = encode(text_image(["documento de teste"]), "PNG")


def _all_keys(value) -> set[str]:
    if isinstance(value, dict):
        return {k.lower() for k in value} | set().union(*(_all_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_all_keys(v) for v in value)) if value else set()
    return set()


def test_health_and_limits(client):
    health = client.get("/api/v1/health").json()
    assert health["status"] == "ok" and health["app"] == "lens-next"
    assert health["checks"] == {"storage": "ok", "worker": "ok", "printed_ocr_engine": "ok"}
    limits = client.get("/api/v1/acquisition/limits").json()
    assert [f["label"] for f in limits["formats"]] == ["PNG", "JPG", "BMP", "TIFF", "WEBP", "PDF"]
    assert limits["max_upload_mb"] == 50 and limits["max_pages"] == 20


def test_full_flow_contract_and_text(client):
    response = upload(client, PNG, "relatório final.png")
    assert response.status_code == 202
    job = response.json()
    assert job["schema_version"] == "lens.job/1" and job["state"] in ("queued", "running", "completed")
    final = wait_terminal(client, job["id"])
    assert final["state"] == "completed", final
    labels = [s["stage"] for s in final["stages"]]
    assert labels == ["received", "validating", "analyzing_quality", "identifying_script",
                      "selecting_engines", "recognizing", "reconstructing", "finalizing"]
    assert next(s for s in final["stages"] if s["stage"] == "identifying_script")["status"] == "skipped"

    result = client.get(f"/api/v1/jobs/{job['id']}/result").json()
    assert result["schema_version"] == "lens.result/1"
    assert result["document"]["name"] == "relatório final.png"
    assert result["text"]["raw"].splitlines() == [
        "Relatório anual de atividades", "A instituição concluiu o projeto em março.",
        "O resultado foi apresentado à comunidade."]
    assert result["text"]["processed"].split("\n\n")[0].startswith("Relatório anual")
    assert result["text"]["llm_corrected"] is None and result["text"]["translated"] is None
    assert result["metrics"]["uncertain_lines"] == 1
    assert result["metrics"]["cache"] == {"result": "miss", "result_source_job": None, "model": "cold"}
    assert 0 < result["metrics"]["engine_confidence"] < 1
    assert "Não calibrada" in result["metrics"]["confidence_kind"]
    assert result["language"]["status"] in ("identified", "undetermined")
    assert result["routing"]["decisions"][0]["engine_id"] == "scripted-test-engine"
    # Detectores sem implementação (fórmulas, partituras, marcas) aparecem como "não verificado"; o detector de
    # manuscrito instalado declara as próprias limitações (antes: 4 itens, com o manuscrito "não instalado").
    limitations = result["routing"]["limitations"]
    assert sum(item.startswith("Não verificado — ") for item in limitations) == 3
    assert all(f"Texto manuscrito: {item}" in limitations for item in handwriting_detection.LIMITATIONS)
    assert len(limitations) == 3 + len(handwriting_detection.LIMITATIONS)
    assert not {"cer", "wer", "exact_match", "accuracy"} & _all_keys(result)  # sem métricas sem ground truth

    image = client.get(f"/api/v1/jobs/{job['id']}/pages/1/image")
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    assert client.get(f"/api/v1/jobs/{job['id']}/pages/2/image").status_code == 404


def test_exports(client):
    job = upload(client, PNG).json()
    wait_terminal(client, job["id"])
    txt = client.get(f"/api/v1/jobs/{job['id']}/export/txt")
    assert txt.status_code == 200 and txt.content.startswith(b"\xef\xbb\xbf")
    assert "Relatório anual" in txt.content.decode("utf-8-sig")
    raw = client.get(f"/api/v1/jobs/{job['id']}/export/txt?variant=raw").content.decode("utf-8-sig")
    assert raw == client.get(f"/api/v1/jobs/{job['id']}/result").json()["text"]["raw"]
    exported = client.get(f"/api/v1/jobs/{job['id']}/export/json").json()
    assert exported == client.get(f"/api/v1/jobs/{job['id']}/result").json()
    docx = client.get(f"/api/v1/jobs/{job['id']}/export/docx")
    assert zipfile.is_zipfile(io.BytesIO(docx.content))
    paragraphs = [p.text for p in Document(io.BytesIO(docx.content)).paragraphs]
    assert any("Relatório anual" in p for p in paragraphs)
    assert "attachment" in docx.headers["content-disposition"]
    assert client.get(f"/api/v1/jobs/{job['id']}/export/exe").status_code == 422


def test_pdf_multipage_progress(services, paths):
    engine = ScriptedEngine()
    svc = build_services(paths, registry=EngineRegistry([engine]), hardware=HARDWARE)
    with TestClient(create_app(svc, allowed_hosts={"testserver"}), headers={"X-Lens-Request": "1"}) as client:
        job = upload(client, pdf_bytes(3), "apostila.pdf").json()
        final = wait_terminal(client, job["id"])
        assert final["state"] == "completed" and final["document"]["page_count"] == 3
        result = client.get(f"/api/v1/jobs/{job['id']}/result").json()
        assert result["metrics"]["page_count"] == 3 and result["metrics"]["pages_ok"] == 3
        assert engine.calls == 3


def test_partial_and_failed(paths):
    svc = build_services(paths, registry=EngineRegistry([ScriptedEngine(fail_pages={1})]), hardware=HARDWARE)
    with TestClient(create_app(svc, allowed_hosts={"testserver"}), headers={"X-Lens-Request": "1"}) as client:
        final = wait_terminal(client, upload(client, pdf_bytes(3), "a.pdf").json()["id"])
        assert final["state"] == "partial"
        result = client.get(f"/api/v1/jobs/{final['id']}/result").json()
        assert [p["status"] for p in result["pages"]] == ["ok", "failed", "ok"]
    svc2 = build_services(paths, registry=EngineRegistry([ScriptedEngine(fail_pages={0})]), hardware=HARDWARE)
    with TestClient(create_app(svc2, allowed_hosts={"testserver"}), headers={"X-Lens-Request": "1"}) as client:
        final = wait_terminal(client, upload(client, PNG, "b.png").json()["id"])
        assert final["state"] == "failed" and final["error"]["code"] == "engine_failure"
        assert client.get(f"/api/v1/jobs/{final['id']}/result").status_code == 404


def test_cache_hit_on_identical_document(client):
    first = wait_terminal(client, upload(client, PNG, "a.png").json()["id"])
    second = wait_terminal(client, upload(client, PNG, "b.png").json()["id"])
    result = client.get(f"/api/v1/jobs/{second['id']}/result").json()
    assert result["metrics"]["cache"]["result"] == "hit"
    assert result["metrics"]["cache"]["result_source_job"] == first["id"]
    assert result["document"]["name"] == "b.png" and result["job_id"] == second["id"]
    assert client.get(f"/api/v1/jobs/{second['id']}/pages/1/image").status_code == 200


def test_idempotency_key(client):
    headers = {"Idempotency-Key": "abc-123"}
    a = upload(client, PNG, headers=headers).json()
    b = upload(client, PNG, headers=headers).json()
    assert a["id"] == b["id"]
    assert client.get("/api/v1/history").json()["total"] == 1


def test_rejections_create_no_job(client):
    response = upload(client, b"isto nao e um documento", "x.txt")
    assert response.status_code == 415 and response.json()["error"]["code"] == "unsupported_format"
    response = upload(client, b"", "vazio.png")
    assert response.status_code == 422
    client.services.settings.update({})  # sem efeito
    assert client.get("/api/v1/history").json()["total"] == 0
    documents = client.services.paths.documents
    assert list(documents.iterdir()) == []


def test_upload_size_limit(paths):
    svc = build_services(paths, registry=EngineRegistry([ScriptedEngine()]), hardware=HARDWARE)
    svc.settings._settings.limits.max_upload_mb = 1  # limite reduzido só para o teste
    with TestClient(create_app(svc, allowed_hosts={"testserver"}), headers={"X-Lens-Request": "1"}) as client:
        big = b"\x89PNG\r\n\x1a\n" + b"0" * (3 * 1024 * 1024)
        response = upload(client, big, "grande.png")
        assert response.status_code == 413


def test_invalid_document_fails_job_with_message(client):
    truncated = PNG[:300]
    final = wait_terminal(client, upload(client, truncated, "quebrado.png").json()["id"])
    assert final["state"] == "failed" and final["error"]["code"] == "invalid_document"
    assert "corrompida" in final["error"]["message"] or "truncada" in final["error"]["message"]


def test_cancel_queued_job(paths):
    svc = build_services(paths, registry=EngineRegistry([ScriptedEngine(delay=0.6)]), hardware=HARDWARE)
    with TestClient(create_app(svc, allowed_hosts={"testserver"}), headers={"X-Lens-Request": "1"}) as client:
        first = upload(client, PNG, "a.png").json()
        second = upload(client, encode(text_image(["outro"]), "PNG"), "b.png").json()
        cancelled = client.post(f"/api/v1/jobs/{second['id']}/cancel").json()
        assert cancelled["state"] == "cancelled"
        assert wait_terminal(client, first["id"])["state"] == "completed"
        running = upload(client, encode(text_image(["terceiro"]), "PNG"), "c.png").json()
        client.post(f"/api/v1/jobs/{running['id']}/cancel")
        assert wait_terminal(client, running["id"])["state"] == "cancelled"


def test_history_and_delete(client):
    job = wait_terminal(client, upload(client, PNG, "a.png").json()["id"])
    history = client.get("/api/v1/history").json()
    assert history["total"] == 1
    item = history["items"][0]
    assert item["document"]["name"] == "a.png" and item["engines"] == ["scripted-test-engine"]
    assert item["result_available"] is True
    summary = client.get("/api/v1/system/summary").json()
    assert summary["history_count"] == 1 and summary["last"]["id"] == job["id"]
    assert client.delete(f"/api/v1/history/{job['id']}").status_code == 204
    assert client.get("/api/v1/history").json()["total"] == 0
    assert client.get(f"/api/v1/jobs/{job['id']}/result").status_code == 404
    assert not client.services.paths.job_documents(job["id"]).exists()


@pytest.mark.parametrize("bad", ["../../etc", "..%2F..%2Fx", "A" * 32, "123"])
def test_job_id_validation(client, bad):
    assert client.get(f"/api/v1/jobs/{bad}").status_code == 404
    assert client.get(f"/api/v1/jobs/{bad}/result").status_code == 404


def test_security_guards(services):
    app = create_app(services, allowed_hosts={"testserver"})
    with TestClient(app) as plain:
        assert plain.post("/api/v1/system/heartbeat").status_code == 403  # sem cabeçalho do cliente
        assert plain.get("/api/v1/health", headers={"host": "evil.example"}).status_code == 403
        assert plain.get("/api/v1/history", headers={"sec-fetch-site": "cross-site"}).status_code == 403
        assert plain.post("/api/v1/system/heartbeat",
                          headers={"X-Lens-Request": "1", "origin": "http://evil.example"}).status_code == 403
        ok = plain.post("/api/v1/system/heartbeat", headers={"X-Lens-Request": "1"})
        assert ok.status_code == 204
        page = plain.get("/")
        assert "script-src 'self'" in page.headers["content-security-policy"]
        assert page.headers["x-frame-options"] == "DENY"


def test_settings_api(client):
    data = client.get("/api/v1/settings").json()
    assert data["settings"]["server"]["host"] == "127.0.0.1"
    response = client.put("/api/v1/settings", json={"retention": {"documents_days": 3}})
    assert response.status_code == 200 and response.json()["settings"]["retention"]["documents_days"] == 3
    assert client.put("/api/v1/settings", json={"server": {"port": 80}}).status_code == 422


def test_capabilities_and_diagnostics(client):
    caps = client.get("/api/v1/capabilities").json()
    assert caps["schema_version"] == "lens.capabilities/1" and len(caps["capabilities"]) == 17
    diag = client.get("/api/v1/diagnostics").json()
    assert diag["remote_transmissions"] == [] and diag["benchmarks"]["approved"] == []
    assert diag["memory"]["process_rss_mb"] > 0


def test_retention_policy(client):
    services = client.services
    job = wait_terminal(client, upload(client, PNG, "a.png").json()["id"])
    services.settings.update({"retention": {"documents_days": 0}})
    services.jobs.purge_retention(session_end=True)
    assert client.get(f"/api/v1/jobs/{job['id']}").json()["documents_available"] is False
    assert client.get(f"/api/v1/jobs/{job['id']}/pages/1/image").status_code == 404
    assert client.get(f"/api/v1/jobs/{job['id']}/result").status_code == 200
    future = datetime.now(timezone.utc) + timedelta(days=91)
    services.jobs.purge_retention(now=future)
    assert client.get("/api/v1/history").json()["total"] == 0
    assert not services.paths.job_result(job["id"]).exists()


def test_logs_never_contain_document_content_or_name(paths):
    from lens_next.logging_setup import configure_logging

    configure_logging(paths.logs, console=False)
    secret_line = "SEGREDO-CONTEUDO-XYZ"
    engine = ScriptedEngine([[(secret_line, 0.9, (0, 0, 100, 20))] * 2])
    svc = build_services(paths, registry=EngineRegistry([engine]), hardware=HARDWARE)
    with TestClient(create_app(svc, allowed_hosts={"testserver"}), headers={"X-Lens-Request": "1"}) as client:
        wait_terminal(client, upload(client, PNG, "NOME-SIGILOSO.png").json()["id"])
    log_text = "".join(p.read_text(encoding="utf-8") for p in paths.logs.glob("*.log"))
    assert "tarefa" in log_text
    assert secret_line not in log_text and "NOME-SIGILOSO" not in log_text


def test_interrupted_jobs_recovered_as_failed(paths):
    svc = build_services(paths, registry=EngineRegistry([ScriptedEngine()]), hardware=HARDWARE)
    svc.store.upsert_job({"id": "f" * 32, "created_at": "2026-01-01T00:00:00+00:00",
                          "updated_at": "2026-01-01T00:00:00+00:00", "state": "running", "stage": "recognizing",
                          "source": "upload", "doc_name": "x.png", "doc_size": 1})
    with TestClient(create_app(svc, allowed_hosts={"testserver"}), headers={"X-Lens-Request": "1"}) as client:
        job = client.get(f"/api/v1/jobs/{'f' * 32}").json()
        assert job["state"] == "failed" and job["error"]["code"] == "interrupted"
