"""Integração da revisão por LLM com a API do LENS NEXT (sob demanda, consentimento, auditoria) — API Groq simulada."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from lens_next.api import create_app
from lens_next.contracts import DocumentResult
from lens_next.postprocess.llm import GroqTextPostProcessor
from lens_next.postprocess.llm.groq_client import GroqUnavailableError
from lens_next.recognition import EngineRegistry
from lens_next.services import build_services

from .conftest import CLIENT_HEADERS, HARDWARE, ScriptedEngine, encode, text_image, upload, wait_terminal
from .llm_fakes import TEST_KEY, FakeGroq, config, fixer

LINES = [[
    ("Relatório anual de atividades", 0.98, (20, 20, 400, 50)),
    ("O reconhecimenlo da educaçao foi concluído em 2024.", 0.95, (20, 60, 600, 90)),
    ("O resultado foi apresentado à comunidade.", 0.62, (20, 150, 520, 180)),
]]


@pytest.fixture
def llm_env(paths):
    fake = FakeGroq(fixer({"reconhecimenlo": "reconhecimento", "educaçao": "educação", "2024": "2025"}))
    state = {"config": config(), "fake": fake}
    services = build_services(
        paths, registry=EngineRegistry([ScriptedEngine(LINES)]), hardware=HARDWARE,
        llm_config_loader=lambda: state["config"],
        llm_processor_factory=lambda cfg: GroqTextPostProcessor(cfg, transport=state["fake"], sleep=lambda s: None),
    )
    app = create_app(services, allowed_hosts={"testserver"})
    with TestClient(app, headers=CLIENT_HEADERS) as client:
        job = upload(client, encode(text_image(["documento"]), "PNG")).json()
        assert wait_terminal(client, job["id"])["state"] == "completed"
        state.update(client=client, job_id=job["id"], services=services)
        yield state


def enable(client):
    assert client.put("/api/v1/settings", json={"llm": {"enabled": True}}).status_code == 200


def test_status_padrao_desligado_e_sem_vazar_a_chave(llm_env):
    response = llm_env["client"].get("/api/v1/llm/status")
    body = response.json()
    assert body["setting_enabled"] is False and body["available"] is False and "Configurações" in body["reason"]
    assert body["key_configured"] is True and TEST_KEY not in response.text
    enable(llm_env["client"])
    body = llm_env["client"].get("/api/v1/llm/status").json()
    assert body["available"] is True and body["reason"] is None and body["model"] == "openai/gpt-oss-120b"


def test_revisao_desligada_recusa_e_nada_e_enviado(llm_env):
    client = llm_env["client"]
    response = client.post(f"/api/v1/jobs/{llm_env['job_id']}/llm-review", json={"consent": True})
    assert response.status_code == 409 and response.json()["error"]["code"] == "llm_disabled"
    assert not llm_env["fake"].requests
    assert client.get("/api/v1/diagnostics").json()["remote_transmissions"] == []


def test_sem_consentimento_recusa(llm_env):
    client = llm_env["client"]
    enable(client)
    response = client.post(f"/api/v1/jobs/{llm_env['job_id']}/llm-review", json={})
    assert response.status_code == 422 and response.json()["error"]["code"] == "consent_required"
    assert not llm_env["fake"].requests


def test_sem_chave_recusa(llm_env):
    client = llm_env["client"]
    enable(client)
    llm_env["config"] = config(api_key=None, key_source=None)
    response = client.post(f"/api/v1/jobs/{llm_env['job_id']}/llm-review", json={"consent": True})
    assert response.status_code == 409 and response.json()["error"]["code"] == "llm_not_configured"


def test_revisao_preenche_llm_corrected_sem_tocar_o_ocr(llm_env):
    client, job_id = llm_env["client"], llm_env["job_id"]
    before = client.get(f"/api/v1/jobs/{job_id}/result").json()
    enable(client)
    response = client.post(f"/api/v1/jobs/{job_id}/llm-review", json={"consent": True, "mode": "selective"})
    assert response.status_code == 200
    after = response.json()
    DocumentResult.model_validate(after)  # contrato lens.result/1 continua válido
    # OCR intacto: texto bruto, processado, páginas e linhas
    assert after["text"]["raw"] == before["text"]["raw"] and after["text"]["processed"] == before["text"]["processed"]
    assert after["pages"] == before["pages"]
    corrected = after["text"]["llm_corrected"]
    assert "reconhecimento da educação" in corrected and "2024" in corrected and "2025" not in corrected
    audit = after["llm_correction"]
    assert audit["correction_status"] == "applied" and audit["accepted"] == 2 and audit["rejected"] == 1
    assert "raw_text" not in audit and audit["model"] == "openai/gpt-oss-120b"
    step = [t for t in after["transformations"] if t["applied_to"] == "llm_corrected"]
    assert len(step) == 1 and step[0]["deterministic"] is False and step[0]["changes"] == 2
    assert "Revisado pela Groq" in after["text"]["llm_status"]
    # persistido
    assert client.get(f"/api/v1/jobs/{job_id}/result").json()["text"]["llm_corrected"] == corrected
    # a linha de baixa confiança do OCR foi sinalizada como indício
    sent = llm_env["fake"].chat_requests[0]["payload"]["messages"][1]["content"]
    assert "low_confidence" in sent and "reconhecimenlo" in sent


def test_transmissao_registrada_sem_conteudo_documental(llm_env):
    client, job_id = llm_env["client"], llm_env["job_id"]
    enable(client)
    client.post(f"/api/v1/jobs/{job_id}/llm-review", json={"consent": True})
    log = client.get("/api/v1/diagnostics").json()["remote_transmissions"]
    assert len(log) == 1 and log[0]["provider"] == "groq" and log[0]["job_id"] == job_id
    assert "consentimento" in log[0]["consent_reference"]
    assert "reconhecimenlo" not in str(log) and TEST_KEY not in str(log)


def test_exportacao_txt_do_texto_revisado(llm_env):
    client, job_id = llm_env["client"], llm_env["job_id"]
    missing = client.get(f"/api/v1/jobs/{job_id}/export/txt?variant=llm")
    assert missing.status_code == 422
    enable(client)
    client.post(f"/api/v1/jobs/{job_id}/llm-review", json={"consent": True})
    response = client.get(f"/api/v1/jobs/{job_id}/export/txt?variant=llm")
    assert response.status_code == 200 and "revisado-llm" in response.headers["content-disposition"]
    assert "reconhecimento da educação" in response.content.decode("utf-8-sig")
    raw = client.get(f"/api/v1/jobs/{job_id}/export/txt?variant=raw").content.decode("utf-8-sig")
    assert "reconhecimenlo" in raw  # o bruto continua o do OCR


def test_api_indisponivel_mantem_o_texto_e_registra_a_tentativa(llm_env):
    client, job_id = llm_env["client"], llm_env["job_id"]
    enable(client)
    llm_env["fake"] = FakeGroq(responses=[GroqUnavailableError("sem rede")] * 10)
    response = client.post(f"/api/v1/jobs/{job_id}/llm-review", json={"consent": True})
    assert response.status_code == 200
    body = response.json()
    assert body["text"]["llm_corrected"] is None and "mantido" in body["text"]["llm_status"]
    assert body["llm_correction"]["correction_status"] == "unavailable"
    assert len(client.get("/api/v1/diagnostics").json()["remote_transmissions"]) == 1  # tentativa registrada


def test_texto_sem_indicios_nao_envia_nada(paths):
    clean = [[("Relatório anual de atividades", 0.98, (20, 20, 400, 50)),
              ("A instituição concluiu o projeto em março.", 0.95, (20, 60, 500, 90))]]
    fake = FakeGroq()
    services = build_services(paths, registry=EngineRegistry([ScriptedEngine(clean)]), hardware=HARDWARE,
                              llm_config_loader=config,
                              llm_processor_factory=lambda cfg: GroqTextPostProcessor(cfg, transport=fake))
    with TestClient(create_app(services, allowed_hosts={"testserver"}), headers=CLIENT_HEADERS) as client:
        job = upload(client, encode(text_image(["x"]), "PNG")).json()
        wait_terminal(client, job["id"])
        enable(client)
        body = client.post(f"/api/v1/jobs/{job['id']}/llm-review", json={"consent": True}).json()
        assert body["llm_correction"]["correction_status"] == "not_needed" and body["text"]["llm_corrected"] is None
        assert not fake.requests and client.get("/api/v1/diagnostics").json()["remote_transmissions"] == []


def test_resultado_em_cache_nao_herda_a_revisao(llm_env):
    client, job_id = llm_env["client"], llm_env["job_id"]
    enable(client)
    client.post(f"/api/v1/jobs/{job_id}/llm-review", json={"consent": True})
    again = upload(client, encode(text_image(["documento"]), "PNG")).json()
    wait_terminal(client, again["id"])
    result = client.get(f"/api/v1/jobs/{again['id']}/result").json()
    assert result["metrics"]["cache"]["result"] == "hit"
    assert result["text"]["llm_corrected"] is None and result["llm_correction"] is None
    assert not [t for t in result["transformations"] if t["applied_to"] == "llm_corrected"]


def test_modo_invalido_e_tarefa_inexistente(llm_env):
    client = llm_env["client"]
    enable(client)
    assert client.post(f"/api/v1/jobs/{llm_env['job_id']}/llm-review",
                       json={"consent": True, "mode": "livre"}).status_code == 422
    assert client.post("/api/v1/jobs/" + "0" * 32 + "/llm-review", json={"consent": True}).status_code == 404


def test_rota_exige_cabecalho_do_cliente(llm_env):
    client = llm_env["client"]
    enable(client)
    response = client.post(f"/api/v1/jobs/{llm_env['job_id']}/llm-review", json={"consent": True},
                           headers={"X-Lens-Request": ""})
    assert response.status_code == 403
