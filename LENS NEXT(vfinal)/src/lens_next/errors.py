"""Erros do domínio com código estável, status HTTP e mensagem compreensível para o usuário."""

from __future__ import annotations

from typing import Any


class LensError(Exception):
    code = "internal_error"
    http_status = 500

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


class InvalidDocument(LensError):
    code = "invalid_document"
    http_status = 422


class UnsupportedFormat(LensError):
    code = "unsupported_format"
    http_status = 415


class DocumentTooLarge(LensError):
    code = "document_too_large"
    http_status = 413


class NotFound(LensError):
    code = "not_found"
    http_status = 404


class Conflict(LensError):
    code = "conflict"
    http_status = 409


class InvalidSettings(LensError):
    code = "invalid_settings"
    http_status = 422


class JobCancelled(LensError):
    code = "cancelled"
    http_status = 409


class StageTimeout(LensError):
    code = "stage_timeout"
    http_status = 504


class EngineFailure(LensError):
    code = "engine_failure"
    http_status = 500


class InvalidOption(LensError):
    code = "invalid_option"
    http_status = 422


class LlmUnavailable(LensError):
    """Revisão por LLM indisponível: desligada nas configurações, desativada no ambiente ou sem chave."""

    code = "llm_unavailable"
    http_status = 409


class QueueFull(LensError):
    code = "queue_full"
    http_status = 429


class ConsentRequired(LensError):
    code = "consent_required"
    http_status = 422
