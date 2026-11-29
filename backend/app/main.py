"""FastAPI uygulaması.

Açılışta: ayarlar ve config okunur, veritabanı açılır, araçlar keşfedilir,
MCP sunucularına bağlanılır. Kapanışta MCP alt süreçleri düzgünce kapatılır.
"""

from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.container import build_container
from app.llm.ollama_client import ChatModel
from app.logging_setup import setup_logging
from app.settings import Settings, get_settings

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, *, llm: ChatModel | None = None, enable_mcp: bool = True,
               tool_router=None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        setup_logging(settings.log_dir, settings.log_level)
        container = await build_container(settings, llm=llm, enable_mcp=enable_mcp, router=tool_router)
        app.state.container = container
        if not container.auth.is_password_set():
            log.warning("Erişim şifresi ayarlanmamış! 'python -m scripts.set_password' çalıştırın.")
        try:
            yield
        finally:
            await container.aclose()

    app = FastAPI(
        title="Yerel Yapay Zekâ Ajanı",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url=None,
    )
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": "İstek biçimi hatalı."})

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        error_id = secrets.token_hex(3).upper()
        log.exception("İşlenmeyen hata #%s", error_id)
        return JSONResponse(status_code=500, content={"detail": f"Sunucu hatası (#{error_id})."})

    return app
