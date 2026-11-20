from __future__ import annotations

from fastapi.testclient import TestClient

from web.api import ALLOWED_ORIGINS, app

client = TestClient(app)

ORIGIN_5500 = "http://127.0.0.1:5500"


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "online"
    assert "backends" in body
    assert body["backends"]["easyocr"]["production"] is True
    assert body["primary_engine"] == "easyocr"
    assert body["language_detection"]["offline"] is True
    assert ORIGIN_5500 in body["allowed_origins"]


def test_index_has_extract_button():
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert 'id="extract-btn"' in html
    assert 'id="camera-btn"' in html
    # Caminhos relativos: precisam funcionar em :8000 e em :5500/web/static/.
    assert 'href="css/app.css"' in html
    assert 'src="js/app.js"' in html
    assert "cdn.tailwindcss.com" not in html
    assert "googleusercontent" not in html


def test_static_js_posts_to_ocr_api():
    js = client.get("/static/js/api.js")
    assert js.status_code == 200
    assert "/api/ocr" in js.text
    assert "API_BASE" in js.text or "apiBase" in js.text


def test_relative_asset_paths_are_served_from_root():
    # É assim que o navegador resolve os caminhos relativos do index.html em :8000.
    for path in ("/css/app.css", "/js/app.js", "/js/api.js", "/assets/logo.svg"):
        response = client.get(path)
        assert response.status_code == 200, path


def test_static_css_has_primary_button_and_dark_theme():
    css = client.get("/static/css/app.css")
    assert css.status_code == 200
    assert ".btn-primary" in css.text
    assert '[data-theme="dark"]' in css.text


def test_cors_allows_5500_and_not_wildcard():
    assert "*" not in ALLOWED_ORIGINS
    preflight = client.options(
        "/api/ocr",
        headers={
            "Origin": ORIGIN_5500,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert preflight.status_code in (200, 204)
    assert preflight.headers["access-control-allow-origin"] == ORIGIN_5500

    response = client.get("/api/health", headers={"Origin": ORIGIN_5500})
    assert response.headers["access-control-allow-origin"] == ORIGIN_5500


def test_cors_blocks_unknown_origin():
    response = client.get("/api/health", headers={"Origin": "http://evil.example.com"})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_rejects_empty_file():
    response = client.post(
        "/api/ocr",
        files={"file": ("vazio.png", b"", "image/png")},
        data={"strategy": "fast"},
    )
    assert response.status_code == 400
    body = response.json()
    assert body["error"] is True
    assert body["code"] == "INVALID_FILE"
    assert "Traceback" not in body["message"]


def test_rejects_extension_mismatch():
    response = client.post(
        "/api/ocr",
        files={"file": ("malware.png", b"MZ\x90this-is-not-png", "image/png")},
        data={"strategy": "fast"},
    )
    assert response.status_code == 400
    assert response.json()["error"] is True


def test_rejects_unknown_strategy():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
    response = client.post(
        "/api/ocr",
        files={"file": ("ok.png", png, "image/png")},
        data={"strategy": "turbo"},
    )
    assert response.status_code == 400


def test_export_without_ocr_is_404():
    assert client.get("/api/export/json").status_code == 404
    response = client.post("/api/export/docx")
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_history_endpoints_exist():
    listing = client.get("/api/history?limit=5")
    assert listing.status_code == 200
    assert isinstance(listing.json()["items"], list)

    missing = client.get("/api/history/nao-existe")
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND"

    assert client.delete("/api/history/nao-existe").status_code == 404
