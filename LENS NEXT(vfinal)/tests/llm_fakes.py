"""Dublês da API Groq para os testes da revisão por LLM (nenhuma requisição real, nenhum crédito gasto)."""

from __future__ import annotations

import json
from typing import Any, Callable

from lens_next.postprocess.llm import GroqConfig, GroqTextPostProcessor, HttpResponse

# Chave FALSA, só para os testes (não é uma chave Groq válida).
TEST_KEY = "test-not-a-real-key-" + "0" * 32


def config(**overrides: Any) -> GroqConfig:
    values: dict[str, Any] = {"api_key": TEST_KEY, "key_source": "env"}
    values.update(overrides)
    return GroqConfig(**values)


def chat_response(content: dict[str, Any] | str, *, model: str = "openai/gpt-oss-120b",
                  usage: dict[str, int] | None = None, status: int = 200) -> HttpResponse:
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    body = {"id": "chatcmpl-test", "model": model, "x_groq": {"id": "req_test"},
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": usage or {"prompt_tokens": 400, "completion_tokens": 60, "total_tokens": 460}}
    return HttpResponse(status, {"content-type": "application/json"}, json.dumps(body).encode("utf-8"))


def error_response(status: int, message: str = "erro", *, code: str | None = None,
                   headers: dict[str, str] | None = None) -> HttpResponse:
    body = {"error": {"message": message, "type": "invalid_request_error", "code": code}}
    return HttpResponse(status, headers or {}, json.dumps(body).encode("utf-8"))


def sent_segments(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Trechos que o processador enviou em uma requisição de chat."""

    content = payload["messages"][1]["content"]
    return json.loads(content.split("Trechos (JSON):\n", 1)[1])


def fixer(corrections: dict[str, str], *, kind: str = "character_confusion",
          extra: list[dict[str, Any]] | None = None) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """LLM simulado: propõe `original → corrigido` em cada trecho enviado que contém o original."""

    def respond(payload: dict[str, Any]) -> dict[str, Any]:
        items = []
        for segment in sent_segments(payload):
            for original, corrected in corrections.items():
                if original in segment["text"]:
                    items.append({"segment_id": segment["segment_id"], "original": original, "corrected": corrected,
                                  "type": kind, "reason": "erro de OCR simulado"})
            for item in extra or []:
                if item["original"] in segment["text"]:
                    items.append({"segment_id": segment["segment_id"], **item})
        return {"corrections": items}

    return respond


class FakeGroq:
    """Transporte simulado: registra as requisições e devolve respostas programadas ou de um `responder`."""

    def __init__(self, responder: Callable[[dict[str, Any]], dict[str, Any] | str] | None = None, *,
                 responses: list[Any] | None = None, models: tuple[str, ...] = ("openai/gpt-oss-120b", "openai/gpt-oss-20b")):
        self.responder = responder
        self.responses = list(responses or [])
        self.models = models
        self.requests: list[dict[str, Any]] = []

    @property
    def chat_requests(self) -> list[dict[str, Any]]:
        return [r for r in self.requests if r["url"].endswith("/chat/completions")]

    def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None,
                 timeout: float) -> HttpResponse:
        payload = json.loads(body) if body else None
        self.requests.append({"method": method, "url": url, "headers": dict(headers), "payload": payload,
                              "timeout": timeout})
        if url.endswith("/models"):
            return HttpResponse(200, {}, json.dumps({"object": "list",
                                                     "data": [{"id": m, "active": True} for m in self.models]}).encode())
        if self.responses:
            item = self.responses.pop(0)
            if isinstance(item, BaseException):
                raise item
            if callable(item):
                item = item(payload)
            if isinstance(item, HttpResponse):
                return item
            return chat_response(item)
        if self.responder is not None:
            return chat_response(self.responder(payload))
        return chat_response({"corrections": []})


def processor(fake: FakeGroq, **overrides: Any) -> GroqTextPostProcessor:
    sleeps: list[float] = []
    proc = GroqTextPostProcessor(config(**overrides), transport=fake, sleep=sleeps.append)
    proc.sleeps = sleeps  # type: ignore[attr-defined]
    return proc
