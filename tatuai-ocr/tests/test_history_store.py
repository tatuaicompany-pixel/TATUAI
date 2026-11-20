from __future__ import annotations

import importlib
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ocr_engine import history as history_module
from web.api import app

client = TestClient(app)

SAMPLE = {
    "file_name": "recibo.png",
    "text": "MERCADO TATUAI\nSUBTOTAL $ 42,90\nTOTAL $ 45,00",
    "character_count": 45,
    "quality_score": 88.5,
    "engine_confidence": 91.2,
    "latency_ms": 1723.4,
    "variant": "raw",
    "motors_used": ["easyocr"],
    "variants_used": ["raw", "clahe"],
    "language": {"code": "pt", "name": "Português", "confidence": 0.82},
    "page_count": 1,
}


@pytest.fixture()
def temp_history(tmp_path, monkeypatch):
    path = tmp_path / "history.jsonl"
    monkeypatch.setattr(history_module, "HISTORY_PATH", path)
    return path


def test_append_stores_full_text_and_metadata(temp_history: Path):
    record = history_module.append_history(SAMPLE)
    assert record["id"]
    assert record["text"] == SAMPLE["text"]
    assert record["language"]["code"] == "pt"
    assert record["motors_used"] == ["easyocr"]

    line = json.loads(temp_history.read_text(encoding="utf-8").splitlines()[0])
    assert line["text"] == SAMPLE["text"]


def test_listing_omits_full_text_but_flags_it(temp_history: Path):
    history_module.append_history(SAMPLE)
    items = history_module.list_history(limit=10)
    assert len(items) == 1
    assert "text" not in items[0]
    assert items[0]["has_text"] is True
    assert items[0]["text_preview"].startswith("MERCADO")


def test_history_survives_process_restart(temp_history: Path, monkeypatch):
    created = history_module.append_history(SAMPLE)

    # Simula reinício: módulo recarregado, estado em memória perdido, arquivo intacto.
    reloaded = importlib.reload(history_module)
    monkeypatch.setattr(reloaded, "HISTORY_PATH", temp_history)

    items = reloaded.list_history(limit=10)
    assert [item["id"] for item in items] == [created["id"]]
    assert reloaded.get_history(created["id"])["text"] == SAMPLE["text"]
    importlib.reload(history_module)


def test_get_delete_and_clear(temp_history: Path):
    first = history_module.append_history(SAMPLE)
    second = history_module.append_history({**SAMPLE, "file_name": "nota.pdf"})

    assert history_module.get_history(first["id"])["file_name"] == "recibo.png"
    assert history_module.get_history("inexistente") is None

    assert history_module.delete_history(first["id"]) is True
    assert history_module.delete_history(first["id"]) is False
    remaining = history_module.list_history(limit=10)
    assert [item["id"] for item in remaining] == [second["id"]]
    # A exclusão é no arquivo, não só na memória.
    assert first["id"] not in temp_history.read_text(encoding="utf-8")

    assert history_module.clear_history() == 1
    assert history_module.list_history() == []
    assert temp_history.read_text(encoding="utf-8") == ""


def test_export_of_legacy_record_without_text_is_refused(temp_history: Path):
    record = history_module.append_history({**SAMPLE, "text": ""})
    response = client.post("/api/export/docx", json={"history_id": record["id"]})
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_CONTENT"
    assert "versão antiga" in response.json()["message"]


def test_newest_first_ordering(temp_history: Path):
    history_module.append_history({**SAMPLE, "file_name": "a.png"})
    history_module.append_history({**SAMPLE, "file_name": "b.png"})
    names = [item["file_name"] for item in history_module.list_history(limit=5)]
    assert names == ["b.png", "a.png"]


def test_api_serves_and_exports_a_stored_record(temp_history: Path):
    record = history_module.append_history(SAMPLE)

    listing = client.get("/api/history?limit=5").json()["items"]
    assert record["id"] in [item["id"] for item in listing]

    detail = client.get(f"/api/history/{record['id']}")
    assert detail.status_code == 200
    assert detail.json()["text"] == SAMPLE["text"]

    docx = client.post("/api/export/docx", json={"history_id": record["id"]})
    assert docx.status_code == 200
    assert docx.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument"
    )
    assert "recibo.docx" in docx.headers["content-disposition"]
    assert len(docx.content) > 200
    with zipfile.ZipFile(__import__("io").BytesIO(docx.content)) as archive:
        document = archive.read("word/document.xml").decode("utf-8")
    assert "MERCADO TATUAI" in document

    exported = client.post("/api/export/json", json={"history_id": record["id"]})
    assert exported.status_code == 200
    payload = exported.json()
    assert payload["text"] == SAMPLE["text"]
    assert payload["language"]["code"] == "pt"

    deleted = client.delete(f"/api/history/{record['id']}")
    assert deleted.status_code == 200
    assert client.get(f"/api/history/{record['id']}").status_code == 404
