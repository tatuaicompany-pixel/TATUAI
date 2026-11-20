"""Proteções da API local (ADR-0006).

- Host: somente 127.0.0.1:<porta> e localhost:<porta> (defesa contra DNS rebinding).
- Requisições de outros sites: bloqueadas por Sec-Fetch-Site e Origin.
- Métodos com efeito exigem o cabeçalho X-Lens-Request: 1 (um site externo não consegue enviá-lo sem CORS,
  e a API não habilita CORS).
- Cabeçalhos de segurança e CSP sem scripts/estilos inline.
"""

from __future__ import annotations

from typing import Callable

from fastapi import Request
from fastapi.responses import JSONResponse

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSP = (
    "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob: mediastream:; "
    "style-src 'self'; script-src 'self'; connect-src 'self'; font-src 'self'; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=(), payment=(), usb=()",
}


def _deny(code: str, message: str, status: int = 403) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "details": {}}}, status_code=status)


def make_guard(allowed_hosts: Callable[[], set[str]], max_body_bytes: Callable[[], int]):
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in allowed_hosts():
            return _deny("host_not_allowed", "Host não permitido.")
        path = request.url.path
        is_api = path.startswith("/api/")
        if is_api and request.headers.get("sec-fetch-site") == "cross-site":
            return _deny("cross_site", "Requisição de outro site bloqueada.")
        origin = request.headers.get("origin")
        if origin and origin != f"http://{host}":
            return _deny("origin_not_allowed", "Origem não permitida.")
        if is_api and request.method not in SAFE_METHODS and request.headers.get("x-lens-request") != "1":
            return _deny("missing_client_header", "Requisição sem o cabeçalho do cliente LENS NEXT.")
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > max_body_bytes():
            return _deny("document_too_large", "O arquivo excede o limite de tamanho.", 413)
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        response.headers.setdefault("Cache-Control", "no-store" if is_api else "no-cache")
        return response

    return guard
