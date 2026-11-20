"""Cliente HTTP mínimo da API Groq (compatível com OpenAI), somente biblioteca padrão.

- Endpoint: `{GROQ_BASE_URL}/chat/completions` e `{GROQ_BASE_URL}/models`.
- Tempo limite por requisição, novas tentativas com espera exponencial (respeita `Retry-After`) e um prazo
  total por operação; erros classificados (autenticação, limite, indisponibilidade, requisição inválida).
- A chave só vai no cabeçalho `Authorization`. Nunca aparece em exceções, `repr` ou logs; mensagens de erro do
  servidor são truncadas e higienizadas.
- O transporte é injetável: os testes usam um transporte simulado (nenhuma requisição real, nenhum crédito gasto).
"""

from __future__ import annotations

import http.client
import json
import socket
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from ... import __version__
from .config import GroqConfig

USER_AGENT = f"tatuai-lens-next/{__version__} (llm-postprocess)"
_RETRYABLE_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}
_MAX_RETRY_AFTER = 20.0


class GroqError(Exception):
    code = "error"
    retryable = False

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.message = message
        self.status = status
        if code:
            self.code = code


class GroqNotConfiguredError(GroqError):
    code = "not_configured"


class GroqAuthError(GroqError):
    code = "auth"


class GroqRateLimitError(GroqError):
    code = "rate_limit"
    retryable = True


class GroqUnavailableError(GroqError):
    code = "unavailable"
    retryable = True


class GroqTimeoutError(GroqUnavailableError):
    code = "timeout"


class GroqBadRequestError(GroqError):
    code = "bad_request"


class GroqModelNotFoundError(GroqBadRequestError):
    code = "model_not_found"


class GroqResponseError(GroqError):
    code = "invalid_response"


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


class Transport(Protocol):
    def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None,
                 timeout: float) -> HttpResponse: ...


def urllib_transport(method: str, url: str, headers: dict[str, str], body: bytes | None,
                     timeout: float) -> HttpResponse:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    context = ssl.create_default_context()  # no Windows usa o repositório de certificados do sistema
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:  # noqa: S310 - https validado
            return HttpResponse(response.status, {k.lower(): v for k, v in response.headers.items()}, response.read())
    except urllib.error.HTTPError as exc:
        try:
            payload = exc.read()
        except OSError:
            payload = b""
        return HttpResponse(exc.code, {k.lower(): v for k, v in (exc.headers or {}).items()}, payload)
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise GroqTimeoutError("Tempo limite excedido ao contatar a API Groq.") from None
        raise GroqUnavailableError("Sem conexão com a API Groq (rede indisponível ou bloqueada).") from None
    except (socket.timeout, TimeoutError):
        raise GroqTimeoutError("Tempo limite excedido ao contatar a API Groq.") from None
    except (ConnectionError, http.client.HTTPException, OSError):
        raise GroqUnavailableError("Falha de comunicação com a API Groq.") from None


@dataclass
class ChatResult:
    content: str
    model: str
    usage: dict[str, Any]
    latency_ms: float
    attempts: int
    request_id: str | None
    finish_reason: str | None


class GroqClient:
    def __init__(self, config: GroqConfig, *, transport: Transport | None = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self._config = config
        self._transport = transport or urllib_transport
        self._sleep = sleep
        self._clock = clock
        self.last_attempts = 0

    def __repr__(self) -> str:  # nunca exibe a chave
        return f"GroqClient(base_url={self._config.base_url!r}, model={self._config.model!r}, key_configured={self._config.key_configured})"

    @property
    def config(self) -> GroqConfig:
        return self._config

    # ------------------------------------------------------------------------------------------
    def _scrub(self, text: str) -> str:
        key = self._config.api_key
        if key:
            text = text.replace(key, "[chave omitida]")
        return " ".join(text.split())[:300]

    def _headers(self) -> dict[str, str]:
        if not self._config.api_key:
            raise GroqNotConfiguredError("Chave da API Groq não configurada.")
        return {"Authorization": f"Bearer {self._config.api_key}", "Content-Type": "application/json",
                "Accept": "application/json", "User-Agent": USER_AGENT}

    def _error_for(self, response: HttpResponse) -> GroqError:
        detail, code = "", None
        try:
            data = json.loads(response.body.decode("utf-8", "replace"))
            error = data.get("error", {}) if isinstance(data, dict) else {}
            if isinstance(error, dict):
                detail = self._scrub(str(error.get("message") or ""))
                code = error.get("code") or error.get("type")
        except (ValueError, AttributeError):
            detail = ""
        status = response.status
        suffix = f" ({detail})" if detail else ""
        if status in (401, 403):
            return GroqAuthError(f"A API Groq recusou a autenticação (HTTP {status}). Verifique a chave.", status=status)
        if status == 429:
            return GroqRateLimitError(f"Limite de requisições da API Groq atingido (HTTP 429){suffix}.", status=status)
        lowered = f"{code or ''} {detail}".lower()
        if status in (400, 404) and ("model_not_found" in lowered or "decommissioned" in lowered
                                     or ("model" in lowered and ("not exist" in lowered or "not found" in lowered))):
            return GroqModelNotFoundError(f"Modelo indisponível na API Groq (HTTP {status}){suffix}.", status=status)
        if status in _RETRYABLE_STATUS or status >= 500:
            return GroqUnavailableError(f"API Groq indisponível (HTTP {status}){suffix}.", status=status)
        if status == 413:
            return GroqBadRequestError(f"Requisição grande demais para a API Groq (HTTP 413){suffix}.", status=status,
                                       code="too_large")
        return GroqBadRequestError(f"A API Groq rejeitou a requisição (HTTP {status}){suffix}.", status=status,
                                   code=str(code) if code else None)

    def _retry_wait(self, response: HttpResponse | None, attempt: int) -> float:
        if response is not None:
            raw = response.headers.get("retry-after")
            if raw:
                try:
                    return min(_MAX_RETRY_AFTER, max(0.0, float(raw)))
                except ValueError:
                    pass
        return min(_MAX_RETRY_AFTER, 0.5 * (2 ** (attempt - 1)))

    def _send(self, method: str, path: str, payload: dict[str, Any] | None, *,
              deadline: float | None) -> tuple[dict[str, Any], int, float]:
        url = f"{self._config.base_url}{path}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        attempts = 0
        started = self._clock()
        last_error: GroqError | None = None
        while True:
            attempts += 1
            timeout = self._config.timeout_s
            if deadline is not None:
                remaining = deadline - self._clock()
                if remaining <= 0.5:
                    raise last_error or GroqTimeoutError("Prazo total da revisão esgotado antes da requisição.")
                timeout = min(timeout, remaining)
            response: HttpResponse | None = None
            try:
                response = self._transport(method, url, self._headers(), body, timeout)
            except GroqError as exc:
                last_error = exc
            else:
                if 200 <= response.status < 300:
                    try:
                        data = json.loads(response.body.decode("utf-8"))
                    except (UnicodeDecodeError, ValueError):
                        raise GroqResponseError("Resposta da API Groq não é JSON válido.", status=response.status) from None
                    if not isinstance(data, dict):
                        raise GroqResponseError("Resposta da API Groq em formato inesperado.", status=response.status)
                    self.last_attempts = attempts
                    return data, attempts, (self._clock() - started) * 1000
                last_error = self._error_for(response)
            if not last_error.retryable or attempts > self._config.max_retries:
                self.last_attempts = attempts
                raise last_error
            wait = self._retry_wait(response, attempts)
            if deadline is not None and self._clock() + wait >= deadline - 0.5:
                self.last_attempts = attempts
                raise last_error
            self._sleep(wait)

    # ------------------------------------------------------------------------------------------
    def chat(self, messages: list[dict[str, str]], *, model: str | None = None,
             response_format: dict[str, Any] | None = None, max_completion_tokens: int | None = None,
             deadline: float | None = None) -> ChatResult:
        model = model or self._config.model
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": self._config.temperature,
            "max_completion_tokens": max_completion_tokens or self._config.max_completion_tokens,
            "stream": False,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        if self._config.reasoning_effort and model.startswith("openai/gpt-oss"):
            payload["reasoning_effort"] = self._config.reasoning_effort
        data, attempts, latency = self._send("POST", "/chat/completions", payload, deadline=deadline)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise GroqResponseError("Resposta da API Groq sem 'choices'.")
        message = choices[0].get("message") or {}
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise GroqResponseError("Resposta da API Groq sem conteúdo (possível corte por limite de tokens).")
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        x_groq = data.get("x_groq") if isinstance(data.get("x_groq"), dict) else {}
        return ChatResult(content=content, model=str(data.get("model") or model), usage=usage, latency_ms=latency,
                          attempts=attempts, request_id=x_groq.get("id") or data.get("id"),
                          finish_reason=choices[0].get("finish_reason"))

    def list_models(self, *, deadline: float | None = None) -> list[str]:
        data, _, _ = self._send("GET", "/models", None, deadline=deadline)
        items = data.get("data")
        if not isinstance(items, list):
            raise GroqResponseError("Lista de modelos em formato inesperado.")
        return sorted(str(item["id"]) for item in items if isinstance(item, dict) and item.get("id")
                      and item.get("active", True) is not False)


__all__ = ["ChatResult", "GroqAuthError", "GroqBadRequestError", "GroqClient", "GroqError",
           "GroqModelNotFoundError", "GroqNotConfiguredError", "GroqRateLimitError", "GroqResponseError",
           "GroqTimeoutError", "GroqUnavailableError", "HttpResponse", "Transport", "USER_AGENT", "urllib_transport"]
