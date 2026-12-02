"""FastAPI entry point for the localhost dashboard and its JSON API."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.api import router
from backend.config import PROJECT_ROOT, load_config
from backend.models import AppConfig
from backend.state import MonitorState


FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


def create_app(
    config: AppConfig | None = None, *, frontend_dir: Path = FRONTEND_DIST
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        state = MonitorState(config if config is not None else load_config())
        application.state.monitor = state
        stop = asyncio.Event()
        collection = asyncio.create_task(state.run(stop), name="homelab-collectors")
        try:
            yield
        finally:
            stop.set()
            await collection

    application = FastAPI(
        title="Homelab NMS",
        lifespan=lifespan,
        openapi_url="/api/openapi.json",
        docs_url=None,
        redoc_url=None,
    )
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    application.include_router(router)

    @application.get("/", include_in_schema=False)
    async def dashboard() -> FileResponse:
        index = frontend_dir / "index.html"
        if not index.is_file():
            raise HTTPException(
                status_code=503,
                detail="Build the dashboard with npm.cmd --prefix frontend run build.",
            )
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    assets = frontend_dir / "assets"
    if assets.is_dir():
        application.mount("/assets", StaticFiles(directory=assets), name="dashboard-assets")
    return application


app = create_app()
