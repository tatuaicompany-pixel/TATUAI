"""Minimal async Groq client (OpenAI-compatible REST) over httpx, already a dependency of EduTrack.

Mirrors the TATU'AI Groq layer conventions: only parameters each model accepts, bounded retries for transient
failures with Retry-After, and errors translated into a small set of user-facing kinds.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time

import httpx

from tatu_whisper.config import LOG, redact

BASE_URL = os.environ.get("TATU_WHISPER_GROQ_BASE_URL", "https://api.groq.com/openai/v1")
# reasoning_effort accepted per model (TATU'AI capability table): "none" turns qwen3 thinking off (latency, tokens).
REASONING = {"qwen/qwen3.8-27b": "none", "openai/gpt-oss-120b": "low", "openai/gpt-oss-20b": "low"}
_THINK_RX = re.compile(r"<think>.*?</think>", re.S)

# kind -> user-facing state of the connection
KINDS = ("not_configured", "invalid_key", "unavailable", "model_unavailable", "rate_limited", "bad_request")


class GroqError(Exception):
    def __init__(self, kind: str, message: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(message)
        self.kind, self.message, self.status, self.retry_after = kind, message, status, retry_after


def _retry_after(r: httpx.Response) -> float | None:
    for name, scale in (("retry-after-ms", 0.001), ("retry-after", 1.0)):
        try:
            return float(r.headers[name]) * scale
        except (KeyError, ValueError):
            continue
    return None


def error_from_response(r: httpx.Response) -> GroqError:
    try:
        msg = str(r.json().get("error", {}).get("message", ""))
    except ValueError:
        msg = r.text[:200]
    msg = redact(msg)
    s = r.status_code
    low = msg.lower()
    if s == 403 and "network" in low:
        return GroqError("unavailable", "A Groq recusou o acesso a partir desta rede (HTTP 403). "
                                        "Verifique VPN/proxy ou use outra conexão.", s)
    if s in (401, 403):
        return GroqError("invalid_key", "Chave da Groq inválida ou sem permissão.", s)
    if s == 404 or "model_not_found" in low or "decommissioned" in low or "does not exist" in low:
        return GroqError("model_unavailable", f"Modelo indisponível na conta da Groq: {msg}", s)
    if s == 429:
        return GroqError("rate_limited", "Limite de uso da Groq atingido; tentando novamente em instantes.", s,
                         _retry_after(r))
    if s >= 500:
        return GroqError("unavailable", f"Serviço da Groq indisponível (HTTP {s}).", s, _retry_after(r))
    return GroqError("bad_request", f"A Groq recusou o pedido (HTTP {s}): {msg}", s)


class GroqClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        # One pooled client: keeps TLS connections warm, which matters for caption latency.
        # shortcut: never closed explicitly; it lives as long as the server process.
        self._http = httpx.AsyncClient(base_url=BASE_URL, transport=transport,
                                       timeout=httpx.Timeout(60.0, connect=10.0))
        self._json_mode: dict[str, str] = {}  # model -> "json_schema" | "json_object" (learned on first call)
        # Last state confirmed by a real Groq response (never "connected" without one).
        self.connection: dict = {"state": "unknown", "message": None, "checked_at": None}
        self.limits: dict = {}  # last x-ratelimit-* headers per API (stt / llm): sizes chunking against quotas

    def _mark(self, state: str, message: str | None = None) -> None:
        self.connection = {"state": state, "message": message, "checked_at": time.time()}

    async def _send(self, key: str, method: str, url: str, retries: int = 1, **kw) -> httpx.Response:
        if not key:
            self._mark("not_configured", "Chave da Groq não configurada.")
            raise GroqError("not_configured", "Chave da Groq não configurada.")
        headers = {"Authorization": f"Bearer {key}"}
        for attempt in range(retries + 1):
            try:
                r = await self._http.request(method, url, headers=headers, **kw)
            except httpx.TimeoutException:
                err = GroqError("unavailable", "A Groq não respondeu a tempo.")
            except httpx.HTTPError as exc:
                err = GroqError("unavailable", f"Falha de rede ao falar com a Groq ({type(exc).__name__}).")
            else:
                if r.status_code < 400:
                    self._mark("connected")
                    return r
                err = error_from_response(r)
                if err.kind not in ("rate_limited", "unavailable") or (err.status == 403):
                    self._record(err)
                    raise err
            wait = err.retry_after if err.retry_after is not None else 0.8 * 2 ** attempt
            if attempt == retries or wait > 20:
                self._record(err)
                raise err
            await asyncio.sleep(wait)
        raise AssertionError("unreachable")

    def _record(self, err: GroqError) -> None:
        if err.kind in ("invalid_key", "unavailable", "model_unavailable"):
            self._mark(err.kind, err.message)
        elif err.kind == "rate_limited":
            self._mark("connected", err.message)  # key and service are fine; only throttled

    async def list_models(self, key: str) -> set[str]:
        r = await self._send(key, "GET", "/models", retries=0, timeout=15.0)
        return {m["id"] for m in r.json().get("data", [])}

    async def transcribe(self, key: str, wav: bytes, model: str, language: str | None, prompt: str | None) -> dict:
        data = {"model": model, "response_format": "verbose_json", "temperature": "0",
                "timestamp_granularities[]": "segment"}
        if language:
            data["language"] = language
        if prompt:
            data["prompt"] = prompt
        t0 = time.perf_counter()
        r = await self._send(key, "POST", "/audio/transcriptions", retries=1,
                             files={"file": ("chunk.wav", wav, "audio/wav")}, data=data)
        self.limits["stt"] = {k: v for k, v in r.headers.items() if k.startswith("x-ratelimit")}
        out = r.json()
        out["_latency_s"] = round(time.perf_counter() - t0, 3)
        return out

    async def chat_json(self, key: str, model: str, messages: list[dict], schema: dict, name: str,
                        max_tokens: int, retries: int = 2) -> dict:
        """Structured output: json_schema when the model supports it, else json_object + local validation."""
        body = {"model": model, "messages": messages, "temperature": 0.1, "max_completion_tokens": max_tokens}
        if model in REASONING:
            body["reasoning_effort"] = REASONING[model]
        mode = self._json_mode.get(model, "json_schema")
        if mode == "json_schema":
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": name, "schema": schema, "strict": False}}
        else:
            body["response_format"] = {"type": "json_object"}
        try:
            r = await self._send(key, "POST", "/chat/completions", retries=retries, json=body)
        except GroqError as exc:
            if mode == "json_schema" and exc.kind == "bad_request" and re.search(
                    r"response_format|json_schema|schema", exc.message, re.I):
                LOG.info("model %s does not accept json_schema; falling back to json_object", model)
                self._json_mode[model] = "json_object"
                return await self.chat_json(key, model, messages, schema, name, max_tokens, retries)
            raise
        self._json_mode.setdefault(model, mode)
        self.limits["llm"] = {k: v for k, v in r.headers.items() if k.startswith("x-ratelimit")}
        content = r.json()["choices"][0]["message"].get("content") or ""
        content = _THINK_RX.sub("", content).strip()
        if content.startswith("```"):
            content = content.strip("`").removeprefix("json").strip()
        try:
            data = json.loads(content)
        except ValueError as exc:
            raise GroqError("bad_request", "A LLM devolveu JSON inválido.") from exc
        missing = [k for k in schema.get("required", []) if k not in data]
        if missing:
            raise GroqError("bad_request", f"Resposta da LLM sem os campos {missing}.")
        return data
