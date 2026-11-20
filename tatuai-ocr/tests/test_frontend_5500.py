from __future__ import annotations

"""Testes da origem :5500 -> :8000.

Sobem um servidor estático real na porta 5500 servindo a raiz do projeto (igual
ao Live Server) e um uvicorn real na 8000, e então repetem exatamente as
requisições que o navegador faria. Não há Node/Playwright neste ambiente, então
o JavaScript é validado por contrato (imports, base da API) e o tráfego é
reproduzido via HTTP com o header `Origin` correto.
"""

import http.server
import re
import socket
import threading
import time
from functools import partial
from pathlib import Path
from urllib.parse import urljoin

import pytest

requests = pytest.importorskip("requests")
uvicorn = pytest.importorskip("uvicorn")

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "web" / "static"
FRONTEND_PORT = 5500
BACKEND_PORT = 8000
FRONTEND_ORIGIN = f"http://127.0.0.1:{FRONTEND_PORT}"
BACKEND_ORIGIN = f"http://127.0.0.1:{BACKEND_PORT}"
INDEX_URL = f"{FRONTEND_ORIGIN}/web/static/index.html"


def _port_busy(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.4)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def _serves_project(origin: str) -> bool:
    try:
        response = requests.get(f"{origin}/web/static/index.html", timeout=3)
    except requests.RequestException:
        return False
    return response.status_code == 200 and 'id="extract-btn"' in response.text


@pytest.fixture(scope="module")
def static_server():
    """Servidor estático na 5500, a mesma URL que o usuário abre no navegador.

    Se o Live Server já estiver servindo a raiz do projeto, usamos ele — é
    exatamente o cenário que precisa ser validado.
    """
    if _port_busy(FRONTEND_PORT):
        if _serves_project(FRONTEND_ORIGIN):
            yield FRONTEND_ORIGIN
            return
        pytest.skip(
            "porta 5500 ocupada por outro serviço que não serve a raiz do projeto "
            "(abra o Live Server na raiz de tatuai-ocr ou libere a porta)."
        )
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", FRONTEND_PORT), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield FRONTEND_ORIGIN
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def backend_server():
    """Usa o uvicorn já rodando na 8000; se não houver, sobe um."""
    if _port_busy(BACKEND_PORT):
        health = requests.get(f"{BACKEND_ORIGIN}/api/health", timeout=10).json()
        if "allowed_origins" not in health:
            pytest.fail(
                "há um uvicorn antigo na porta 8000 (sem CORS). Reinicie o backend "
                "para carregar o código atual."
            )
        yield BACKEND_ORIGIN
        return
    from web.api import app

    config = uvicorn.Config(app, host="127.0.0.1", port=BACKEND_PORT, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not server.started and time.time() < deadline:
        time.sleep(0.2)
    if not server.started:
        pytest.fail("uvicorn não subiu na porta 8000")
    try:
        yield BACKEND_ORIGIN
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def test_index_html_opens_on_5500(static_server):
    response = requests.get(INDEX_URL, timeout=10)
    assert response.status_code == 200
    assert "text/html" in response.headers["Content-Type"]
    assert 'id="extract-btn"' in response.text
    assert 'id="section-nova"' in response.text


def test_every_relative_asset_of_index_loads_from_5500(static_server):
    html = requests.get(INDEX_URL, timeout=10).text
    refs = set(re.findall(r'(?:href|src)="([^"#:]+?\.(?:css|js|svg|png))"', html))
    assert {"css/app.css", "js/app.js", "assets/logo.svg"} <= refs
    for ref in refs:
        url = urljoin(INDEX_URL, ref)
        response = requests.get(url, timeout=10)
        assert response.status_code == 200, f"{ref} não carregou em :5500"
        assert response.content, f"{ref} veio vazio"


def test_js_module_graph_resolves_from_5500(static_server):
    """Cada `import ... from './x.js'` precisa existir na origem estática."""
    pending = ["js/app.js"]
    seen = set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        response = requests.get(urljoin(INDEX_URL, current), timeout=10)
        assert response.status_code == 200, f"módulo ausente: {current}"
        for imported in re.findall(r"from\s+'(\./[^']+)'", response.text):
            pending.append(f"js/{imported[2:]}")
    assert {"js/app.js", "js/api.js", "js/ui.js", "js/ocr.js", "js/history.js",
            "js/theme.js", "js/router.js"} <= seen


def test_api_base_is_not_the_page_origin(static_server):
    """Regressão do bug raiz: usar window.location.origin quebra o frontend em :5500."""
    api_js = requests.get(urljoin(INDEX_URL, "js/api.js"), timeout=10).text
    assert "const DEFAULT_PORT = '8000'" in api_js
    assert "window.__TATUAI_API_BASE__" in api_js
    # origin só pode ser usado quando a página já está na porta do backend.
    for match in re.finditer(r"normalize\(origin\)", api_js):
        window = api_js[max(0, match.start() - 220): match.start()]
        assert "DEFAULT_PORT" in window, "origin usado sem checar a porta do backend"
    assert "js/app.js" not in api_js  # sem import circular


def test_health_from_5500_origin_passes_cors(static_server, backend_server):
    response = requests.get(
        f"{backend_server}/api/health",
        headers={"Origin": FRONTEND_ORIGIN},
        timeout=30,
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == FRONTEND_ORIGIN
    body = response.json()
    assert body["status"] == "online"
    assert FRONTEND_ORIGIN in body["allowed_origins"]


def test_preflight_for_ocr_and_history_from_5500(static_server, backend_server):
    for path, method in (("/api/ocr", "POST"), ("/api/history/1", "DELETE"), ("/api/export/docx", "POST")):
        response = requests.options(
            f"{backend_server}{path}",
            headers={
                "Origin": FRONTEND_ORIGIN,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "content-type",
            },
            timeout=15,
        )
        assert response.status_code in (200, 204), path
        assert response.headers.get("access-control-allow-origin") == FRONTEND_ORIGIN, path
        assert method in response.headers.get("access-control-allow-methods", ""), path


def test_history_roundtrip_from_5500_origin(static_server, backend_server):
    headers = {"Origin": FRONTEND_ORIGIN}
    listing = requests.get(f"{backend_server}/api/history?limit=5", headers=headers, timeout=15)
    assert listing.status_code == 200
    assert listing.headers.get("access-control-allow-origin") == FRONTEND_ORIGIN
    assert isinstance(listing.json()["items"], list)

    missing = requests.get(f"{backend_server}/api/history/000", headers=headers, timeout=15)
    assert missing.status_code == 404
    assert missing.json()["code"] == "NOT_FOUND"


def test_invalid_upload_from_5500_returns_structured_error(static_server, backend_server):
    response = requests.post(
        f"{backend_server}/api/ocr",
        headers={"Origin": FRONTEND_ORIGIN},
        files={"file": ("fake.png", b"MZ-not-an-image", "image/png")},
        data={"strategy": "fast"},
        timeout=30,
    )
    assert response.status_code == 400
    body = response.json()
    assert body == {
        "error": True,
        "code": "INVALID_FILE",
        "message": body["message"],
        "status": 400,
    }
    assert "Traceback" not in body["message"]
