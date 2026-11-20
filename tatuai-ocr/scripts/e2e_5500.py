from __future__ import annotations

"""Fluxo ponta a ponta com a origem :5500 falando com o backend :8000.

Reproduz, com o mesmo header `Origin` e os mesmos endpoints, o que o app.js faz
no navegador: health -> OCR -> histórico -> abrir registro -> exportar DOCX/JSON
-> excluir. Mede latência de cold start, warm e cache hit.

Uso:
    python scripts/e2e_5500.py [--image datasets/input/digital_pt.png] [--pdf datasets/input/contrato_3p.pdf]

Requer o uvicorn em 127.0.0.1:8000 e um servidor estático em 127.0.0.1:5500.
"""

import argparse
import io
import json
import mimetypes
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import requests

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_ORIGIN = "http://127.0.0.1:5500"
BACKEND = "http://127.0.0.1:8000"
INDEX_URL = f"{FRONTEND_ORIGIN}/web/static/index.html"
HEADERS = {"Origin": FRONTEND_ORIGIN}

steps: List[Dict[str, Any]] = []


def record(name: str, ok: bool, detail: Any = "", ms: float | None = None) -> None:
    steps.append({"step": name, "ok": bool(ok), "detail": detail, "ms": round(ms, 1) if ms else None})
    status = "OK " if ok else "FAIL"
    timing = f" [{ms:.0f} ms]" if ms else ""
    print(f"{status} {name}{timing} :: {detail}")


def post_ocr(path: Path, strategy: str = "balanced") -> tuple[Dict[str, Any], float]:
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    start = time.time()
    response = requests.post(
        f"{BACKEND}/api/ocr",
        headers=HEADERS,
        files={"file": (path.name, path.read_bytes(), mime)},
        data={"strategy": strategy, "languages": "pt,en", "gpu": "false"},
        timeout=900,
    )
    elapsed = (time.time() - start) * 1000
    response.raise_for_status()
    return response.json(), elapsed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="datasets/input/digital_pt.png")
    parser.add_argument("--pdf", default="datasets/input/contrato_3p.pdf")
    parser.add_argument("--skip-pdf", action="store_true")
    args = parser.parse_args()

    image = ROOT / args.image
    pdf = ROOT / args.pdf

    # 1. Frontend estático em :5500 (a URL que o usuário abre).
    page = requests.get(INDEX_URL, timeout=10)
    record("frontend :5500 serve index.html", page.status_code == 200 and "extract-btn" in page.text,
           f"HTTP {page.status_code}, {len(page.content)} bytes")

    for asset in ("css/app.css", "js/app.js", "js/api.js", "assets/logo.svg"):
        response = requests.get(f"{FRONTEND_ORIGIN}/web/static/{asset}", timeout=10)
        record(f"asset {asset}", response.status_code == 200 and bool(response.content),
               f"HTTP {response.status_code}, {len(response.content)} bytes")

    # 2. Health cross-origin.
    start = time.time()
    health = requests.get(f"{BACKEND}/api/health", headers=HEADERS, timeout=30)
    health_ms = (time.time() - start) * 1000
    allow = health.headers.get("access-control-allow-origin")
    body = health.json()
    record("GET /api/health com Origin :5500", allow == FRONTEND_ORIGIN,
           f"allow-origin={allow}, easyocr={body['backends']['easyocr']['available']}", health_ms)

    # 3. OCR real (cold start do EasyOCR incluído).
    cold, cold_ms = post_ocr(image)
    record("POST /api/ocr (cold)", bool(cold.get("text")),
           f"{cold.get('character_count')} caracteres, idioma={cold.get('language', {}).get('code')}, "
           f"motores={cold.get('motors_used')}, cache={cold.get('cache_status')}", cold_ms)

    # 4. Mesmo arquivo: cache por SHA-256.
    cached, cached_ms = post_ocr(image)
    record("POST /api/ocr (mesmo arquivo => cache)", cached.get("cache_status") == "HIT",
           f"cache_status={cached.get('cache_status')}", cached_ms)

    # 5. Outro arquivo com modelo já carregado (warm).
    other = ROOT / "datasets/input/digital_en.png"
    warm, warm_ms = post_ocr(other)
    record("POST /api/ocr (warm, outro arquivo)", bool(warm.get("text")),
           f"idioma={warm.get('language', {}).get('code')}, cache={warm.get('cache_status')}", warm_ms)

    # 6. Histórico persistido.
    listing = requests.get(f"{BACKEND}/api/history?limit=10", headers=HEADERS, timeout=30).json()
    items = listing["items"]
    record("GET /api/history", any(i["id"] == cold.get("history_id") for i in items),
           f"{len(items)} itens, topo={items[0]['file_name'] if items else '—'}")

    detail = requests.get(f"{BACKEND}/api/history/{cold['history_id']}", headers=HEADERS, timeout=30).json()
    record("GET /api/history/{id} devolve texto completo", detail.get("text") == cold.get("text"),
           f"{len(detail.get('text') or '')} caracteres")

    # 7. Exportações reais.
    docx = requests.post(f"{BACKEND}/api/export/docx", headers=HEADERS,
                         json={"history_id": cold["history_id"]}, timeout=60)
    docx_ok = False
    docx_detail = f"HTTP {docx.status_code}"
    if docx.status_code == 200:
        with zipfile.ZipFile(io.BytesIO(docx.content)) as archive:
            document = archive.read("word/document.xml").decode("utf-8")
        first_word = (cold.get("text") or "").split()[0] if cold.get("text") else ""
        docx_ok = first_word in document and len(docx.content) > 300
        docx_detail = (f"{len(docx.content)} bytes, content-type={docx.headers.get('content-type')}, "
                       f"disposition={docx.headers.get('content-disposition')}, texto_no_docx={first_word in document}")
    record("POST /api/export/docx", docx_ok, docx_detail)

    exported = requests.post(f"{BACKEND}/api/export/json", headers=HEADERS,
                             json={"history_id": cold["history_id"]}, timeout=60)
    json_ok = exported.status_code == 200 and exported.json().get("text") == cold.get("text")
    record("POST /api/export/json", json_ok,
           f"{len(exported.content)} bytes, texto idêntico ao OCR={json_ok}")

    # 8. PDF multipágina.
    if not args.skip_pdf and pdf.exists():
        multipage, pdf_ms = post_ocr(pdf, strategy="fast")
        pages = multipage.get("pages") or []
        record("POST /api/ocr (PDF multipágina)",
               multipage.get("page_count", 0) >= 2 and len(pages) == multipage.get("page_count"),
               f"page_count={multipage.get('page_count')}, pages_total={multipage.get('pages_total')}, "
               f"blocos_por_pagina={len(pages)}, truncado={multipage.get('pdf_truncated')}", pdf_ms)

    # 9. Erros estruturados.
    bad = requests.post(f"{BACKEND}/api/ocr", headers=HEADERS,
                        files={"file": ("fake.png", b"MZ-nao-e-imagem", "image/png")},
                        data={"strategy": "fast"}, timeout=60)
    payload = bad.json()
    record("POST /api/ocr com arquivo falso", bad.status_code == 400 and payload.get("code") == "INVALID_FILE",
           f"HTTP {bad.status_code} {payload}")

    # 10. Exclusão real do histórico.
    deleted = requests.delete(f"{BACKEND}/api/history/{cold['history_id']}", headers=HEADERS, timeout=30)
    gone = requests.get(f"{BACKEND}/api/history/{cold['history_id']}", headers=HEADERS, timeout=30)
    record("DELETE /api/history/{id}", deleted.status_code == 200 and gone.status_code == 404,
           f"delete={deleted.status_code}, releitura={gone.status_code}")

    summary = {
        "frontend": INDEX_URL,
        "backend": BACKEND,
        "latency_ms": {
            "health": round(health_ms, 1),
            "ocr_cold": round(cold_ms, 1),
            "ocr_cache_hit": round(cached_ms, 1),
            "ocr_warm_other_file": round(warm_ms, 1),
        },
        "language_detected": {
            "digital_pt": cold.get("language"),
            "digital_en": warm.get("language"),
        },
        "steps": steps,
        "ok": all(step["ok"] for step in steps),
    }
    out = ROOT / "results" / "e2e_5500.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{'TODOS OS PASSOS OK' if summary['ok'] else 'HOUVE FALHA'} -> {out}")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
