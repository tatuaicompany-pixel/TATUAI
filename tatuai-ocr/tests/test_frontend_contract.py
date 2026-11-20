from __future__ import annotations

"""Contrato anti-fachada do frontend.

Analisa index.html e os módulos JS para garantir que todo controle visível está
ligado a um handler real, que não existe CDN essencial e que o tema cobre mais
do que o fundo da página.
"""

import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "web" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
JS_FILES = sorted((STATIC / "js").glob("*.js"))
JS = "\n".join(path.read_text(encoding="utf-8") for path in JS_FILES)
CSS = (STATIC / "css" / "app.css").read_text(encoding="utf-8")

BUTTON_IDS = re.findall(r"<button[^>]*\bid=\"([^\"]+)\"", HTML)
SELECT_IDS = re.findall(r"<select[^>]*\bid=\"([^\"]+)\"", HTML)
INPUT_IDS = re.findall(r"<input[^>]*\bid=\"([^\"]+)\"", HTML)


def test_html_declares_buttons_and_they_are_all_wired_in_js():
    assert len(BUTTON_IDS) >= 15, "esperado um conjunto real de controles"
    unwired = [name for name in BUTTON_IDS if f"'{name}'" not in JS]
    assert unwired == [], f"botões sem handler no JS: {unwired}"


@pytest.mark.parametrize("element_id", sorted(set(SELECT_IDS + INPUT_IDS)))
def test_every_select_and_input_is_read_by_js(element_id):
    assert f"'{element_id}'" in JS, f"{element_id} existe no HTML mas o JS nunca o lê"


def test_no_inline_handlers_or_empty_listeners():
    assert "onclick=" not in HTML
    assert "onchange=" not in HTML
    # Handler vazio é fachada explícita.
    assert not re.search(r"addEventListener\([^)]*,\s*\(\s*\)\s*=>\s*\{\s*\}\s*\)", JS)
    assert not re.search(r"function\s*\w*\s*\(\s*\)\s*\{\s*\}", JS)


def test_no_external_cdn_for_essential_assets():
    for needle in ("cdn.tailwindcss.com", "googleusercontent", "fonts.googleapis", "unpkg.com", "cdnjs"):
        assert needle not in HTML, f"dependência externa encontrada: {needle}"
        assert needle not in CSS, f"dependência externa no CSS: {needle}"
    assert "http" not in re.sub(r"https?://(127\.0\.0\.1|localhost)", "", "".join(
        re.findall(r'(?:href|src)="([^"]+)"', HTML)
    ))


def test_local_assets_exist_on_disk():
    for ref in set(re.findall(r'(?:href|src)="([^":#?]+\.(?:css|js|svg|png))"', HTML)):
        assert (STATIC / ref).exists(), f"asset referenciado e ausente: {ref}"


def test_sections_match_router():
    router = (STATIC / "js" / "router.js").read_text(encoding="utf-8")
    for section in ("nova", "historico", "configuracoes"):
        assert f'id="section-{section}"' in HTML
        assert f'href="#{section}"' in HTML
        assert section in router


def test_api_client_is_the_only_place_that_builds_backend_urls():
    for path in JS_FILES:
        if path.name == "api.js":
            continue
        source = path.read_text(encoding="utf-8")
        assert "fetch(" not in source, f"{path.name} chama fetch direto em vez de usar api.js"
        assert "127.0.0.1:8000" not in source, f"{path.name} tem URL de backend hardcoded"


def test_clipboard_feedback_depends_on_the_real_result():
    ui = (STATIC / "js" / "ui.js").read_text(encoding="utf-8")
    assert "navigator.clipboard" in ui
    assert "execCommand" in ui  # fallback quando o contexto não é seguro
    ocr = (STATIC / "js" / "ocr.js").read_text(encoding="utf-8")
    # O toast de sucesso só pode sair do retorno booleano de copyText.
    assert re.search(r"const ok = await copyText\(", ocr)
    assert re.search(r"ok \? 'Copiado", ocr)


def test_theme_covers_more_than_background():
    dark = CSS.split('[data-theme="dark"]')[1].split("}")[0]
    for token in ("--surface", "--border", "--text", "--primary", "--danger", "--success"):
        assert token in dark, f"tema escuro não redefine {token}"
    theme_js = (STATIC / "js" / "theme.js").read_text(encoding="utf-8")
    assert "localStorage" in theme_js
    assert "data-theme" in theme_js


def test_export_buttons_download_backend_bytes():
    api = (STATIC / "js" / "api.js").read_text(encoding="utf-8")
    assert "/api/export/" in api
    assert "response.blob()" in api
    assert "blob.size" in api  # arquivo vazio é tratado como erro
    ocr = (STATIC / "js" / "ocr.js").read_text(encoding="utf-8")
    assert "downloadExport(fmt" in ocr
    assert "handleExport('docx')" in ocr
    assert "handleExport('json')" in ocr


def test_history_ui_uses_backend_endpoints():
    history = (STATIC / "js" / "history.js").read_text(encoding="utf-8")
    for call in ("api.history(", "api.historyItem(", "api.deleteHistoryItem(", "api.clearHistory("):
        assert call in history, f"histórico não usa {call}"
    assert "innerHTML = ''" in history  # limpa antes de re-renderizar, sem dados estáticos
    assert "Cafe" not in history and "anotacoes.png" not in history  # sem mock


def test_no_fake_data_in_html():
    for fake in ("Copiado!", "tabela_dados.pdf", "anotacoes.png", "98,7%", "Lorem ipsum"):
        assert fake not in HTML, f"dado fictício no HTML: {fake}"
