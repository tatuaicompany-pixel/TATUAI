"""FastAPI application entrypoint."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.integrations.tatu_whisper import mount_tatu_whisper


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After", "X-Active-Session"],
    )
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    mount_tatu_whisper(app, settings.api_v1_prefix)
    return app


app = create_app()
