"""Health and integration status."""
from fastapi import APIRouter

from app.core.config import settings

router = APIRouter()


@router.get("/health")
def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "environment": settings.environment,
        "integrations": {
            "qwen": "configured" if settings.qwen_api_key else "not_configured",
            "asr": settings.asr_provider,
        },
    }
