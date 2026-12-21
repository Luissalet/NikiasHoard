"""FastAPI application factory: request guard, API routers, static UI (guard, error envelope, PWA and SPA come from
Hoard Link)."""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from . import APP_ID, SERVICE, __version__, family_materials, family_proposals, family_related
from .api import ROUTERS
from .api.agent import route_link_health
from .api.agent import SHELF
from .api.deps import PROPOSALS, Running
from .config import Config
from .errors import NikiasError
from .hoard_link import fam_proposals, family
from .hoard_link.agentkit import format_issues, issues_of
from .hoard_link.guard import install_guard
from .hoard_link.service import health_router, install_error_handlers, install_pwa, install_spa
from .services import Services

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(config: Config | None = None, services: Services | None = None) -> FastAPI:
    config = config or (services.config if services else Config.from_env())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        svc = services or Services(config)
        app.state.services = svc
        family_proposals.create(svc)
        Running.services = svc
        svc.start()
        threading.Thread(target=SHELF.refresh, kwargs={"force": True}, daemon=True, name="nikias-skills").start()
        logging.getLogger("nikias").info("Nikias's Hoard %s - data in %s", __version__, config.data_dir)
        try:
            yield
        finally:
            svc.stop()
            if svc.proposals is not None:
                svc.proposals.close()

    app = FastAPI(title="Nikias's Hoard", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.config = config
    SHELF._data_dir = config.data_dir
    family.configure(APP_ID, str(config.data_dir), token_file=str(config.token_path))
    app.middleware("http")(route_link_health)
    install_guard(app, port_getter=lambda: config.port, allowed_env="NIKIAS_ALLOWED_HOSTS", allowed_hosts=config.allowed_hosts)
    install_error_handlers(app)

    @app.exception_handler(NikiasError)
    async def nikias_error(_: Request, exc: NikiasError):
        return JSONResponse(exc.to_dict(), status_code=exc.status)

    @app.exception_handler(ValidationError)
    async def model_error(_: Request, exc: ValidationError):
        return JSONResponse({"error": format_issues(exc), "code": "invalid_arguments", "issues": issues_of(exc)}, status_code=400)

    @app.exception_handler(ValueError)
    async def value_error(_: Request, exc: ValueError):
        return JSONResponse({"error": str(exc), "code": "invalid"}, status_code=400)

    app.include_router(health_router(SERVICE, __version__, extra=lambda: _health(app)))
    for router in ROUTERS:
        app.include_router(router)
    family_materials.install(app, lambda: app.state.services)
    fam_proposals.install_fastapi(app, PROPOSALS)
    family_related.install(app)         # project addresses: "Related across the family" on the open figure
    install_pwa(app, name="Nikias's Hoard", short_name="Nikias", theme="#1c141a", background="#1c141a", cache="nikias-hoard-assets",
                lang="es", static_dir=STATIC_DIR, version=__version__)
    install_spa(app, STATIC_DIR)
    return app


def _health(app: FastAPI) -> dict:
    svc = getattr(app.state, "services", None)
    return svc.health() if svc else {}
