"""Backend da captura automática: fila limitada, ordem preservada, consentimento por sessão e modo compilado."""

from __future__ import annotations

import sys
import time

import pytest
from fastapi.testclient import TestClient

from lens_next.api import create_app
from lens_next.postprocess.llm import GroqTextPostProcessor
from lens_next.recognition import EngineRegistry
from lens_next.services import build_services
from lens_next.system import interpreter

from .conftest import CLIENT_HEADERS, HARDWARE, ScriptedEngine, encode, text_image, upload, wait_terminal
from .llm_fakes import FakeGroq, config, fixer


def capture_png(n: int) -> bytes:
    return encode(text_image([f"Página capturada número {n}", "O reconhecimenlo da educaçao."]), "PNG")


@pytest.fixture
def slow_client(paths):
    engine = ScriptedEngine(delay=0.6)
    services = build_services(paths, registry=EngineRegistry([engine]), hardware=HARDWARE)
    with TestClient(create_app(services, allowed_hosts={"testserver"}), headers=CLIENT_HEADERS) as client:
        client.services = services  # type: ignore[attr-defined]
        yield client


def test_fila_limitada_recusa_com_429_sem_gravar_o_arquivo(slow_client):
    slow_client.services.settings.current.processing.max_queued_jobs = 1
    first = upload(slow_client, capture_png(1), name="captura-1.png", source="camera").json()
    time.sleep(0.2)  # a primeira entra em processamento; a segunda fica na fila
    second = upload(slow_client, capture_png(2), name="captura-2.png", source="camera").json()
    third = upload(slow_client, capture_png(3), name="captura-3.png", source="camera")
    assert third.status_code == 429 and third.json()["error"]["code"] == "queue_full"
    assert third.json()["error"]["details"]["limit"] == 1
    documents = slow_client.services.paths.documents
    assert len([d for d in documents.iterdir() if d.is_dir()]) == 2  # nada gravado para a recusada
    for job in (first, second):
        assert wait_terminal(slow_client, job["id"])["state"] == "completed"


def test_capturas_sao_processadas_na_ordem_de_envio(slow_client):
    ids = [upload(slow_client, capture_png(n), name=f"captura-{n}.png", source="camera").json()["id"] for n in range(4)]
    finished = [wait_terminal(slow_client, job_id, timeout=60) for job_id in ids]
    assert all(job["state"] == "completed" for job in finished)
    done_at = [slow_client.get(f"/api/v1/jobs/{job_id}/result").json()["completed_at"] for job_id in ids]
    assert done_at == sorted(done_at)  # um worker FIFO: a ordem de conclusão é a ordem de captura
    assert all(slow_client.get(f"/api/v1/jobs/{job_id}").json()["source"] == "camera" for job_id in ids)


def test_cancelar_captura_na_fila_nao_trava_as_seguintes(slow_client):
    ids = [upload(slow_client, capture_png(n), source="camera").json()["id"] for n in range(3)]
    assert slow_client.post(f"/api/v1/jobs/{ids[1]}/cancel").json()["state"] == "cancelled"
    assert wait_terminal(slow_client, ids[0])["state"] == "completed"
    assert wait_terminal(slow_client, ids[2])["state"] == "completed"


def test_consentimento_por_sessao_e_registrado_em_cada_envio(paths):
    fake = FakeGroq(fixer({"reconhecimenlo": "reconhecimento", "educaçao": "educação"}))
    services = build_services(paths, registry=EngineRegistry([ScriptedEngine([[
        ("O reconhecimenlo da educaçao.", 0.9, (20, 20, 500, 50))]])]), hardware=HARDWARE,
        llm_config_loader=config, llm_processor_factory=lambda cfg: GroqTextPostProcessor(cfg, transport=fake))
    with TestClient(create_app(services, allowed_hosts={"testserver"}), headers=CLIENT_HEADERS) as client:
        client.put("/api/v1/settings", json={"llm": {"enabled": True}})
        job = upload(client, capture_png(1), source="camera").json()
        wait_terminal(client, job["id"])
        session = "cap-20261112-abcdef12"
        body = client.post(f"/api/v1/jobs/{job['id']}/llm-review",
                           json={"consent": True, "capture_session": session}).json()
        assert body["text"]["llm_corrected"] and "reconhecimento da educação" in body["text"]["llm_corrected"], (
            body["text"]["llm_status"], body["llm_correction"] and body["llm_correction"]["errors"])
        log = client.get("/api/v1/diagnostics").json()["remote_transmissions"]
        assert len(log) == 1 and session in log[0]["consent_reference"]
        bad = client.post(f"/api/v1/jobs/{job['id']}/llm-review", json={"consent": True, "capture_session": "x y"})
        assert bad.status_code == 422


def test_modo_compilado_dispensa_venv_mas_exige_a_versao(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert interpreter.interpreter_problems() == []
    monkeypatch.setattr(interpreter, "OFFICIAL_VERSION", (3, 99, 0))
    assert interpreter.interpreter_problems()  # versão errada continua bloqueada
