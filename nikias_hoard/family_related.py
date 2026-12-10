"""Family addresses and minimal central-memory queries for the studio."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
from typing import Any, Callable
from urllib.parse import quote

from starlette.responses import JSONResponse

from .errors import NikiasError
from .hoard_link import fam_open, fam_related

APP = "nikias"
SCOPE = {"sphere": "personal"}
URI_PREFIX = "hoard://nikias/project/"
OPEN_PATH = "/#/project/{id}"
TAG_CHARS = 40
FIGURE_PREFIX = "hoard://nikias/figure/"
RELATED_TIMEOUT = 5.0
PROJECT_URI = re.compile(r"hoard://nikias/project/([a-zA-Z0-9]{1,64})(?:#.*)?")


def project_uri(pid: str) -> str:
    return URI_PREFIX + quote(pid, safe="")


def figure_uri(path: os.PathLike) -> str:
    ident = hashlib.sha256(os.fsencode(os.path.normcase(os.path.abspath(path)))).hexdigest()[:24]
    return FIGURE_PREFIX + ident


def reference_uri(pid: str, sid: str) -> str:
    return f"hoard://nikias/reference/{quote(pid, safe='')}/{quote(sid, safe='')}"


def export_uri(pid: str, record: dict[str, Any]) -> str:
    # Old export records predate IDs, but already have a timestamp.
    ident = record.get("id") or hashlib.sha256(str(record["when"]).encode()).hexdigest()[:24]
    return f"hoard://nikias/export/{quote(pid, safe='')}/{quote(ident, safe='')}"


def question_for(lookup: Callable[[str], dict[str, Any]], uri: str | None) -> tuple[str | None, str | None, str | None, bool]:
    match = PROJECT_URI.fullmatch(uri or "")
    if not match:
        return None, None, None, False
    try:
        project = lookup(match[1])
    except NikiasError as exc:
        if exc.code != "not_found":
            raise
        return None, None, None, False
    if project.get("private"):
        return None, None, None, True
    title = " ".join(str(project.get("name") or "").split())[:120].rstrip()
    group = str((project.get("source") or {}).get("group") or "")
    collection = " ".join(group.replace("\\", "/").split("/", 1)[0].split())[:TAG_CHARS]
    return project_uri(project["id"]), title or None, collection or None, False


def install(app: Any) -> None:
    """Expose the shared family controls and build related queries from the stored project."""
    fam_related.install_fastapi(app, scope=SCOPE, exclude_app=APP, timeout_s=RELATED_TIMEOUT)
    # Older shared packages install their own open routes here. The canonical routes also
    # serve the link script and open in the app window when the user requests it.
    if not any(getattr(route, "path", None) == fam_open.OPEN_PATH for route in app.router.routes):
        fam_open.install_fastapi(app)

    async def related_route(request: Any) -> JSONResponse:
        q = request.query_params
        try:
            limit = int(q.get("limit") or fam_related.DEFAULT_LIMIT)
        except ValueError:
            limit = fam_related.DEFAULT_LIMIT
        services = request.app.state.services
        uri, title, collection, private = await asyncio.to_thread(question_for, services.store.get, q.get("uri"))
        if private:
            body = fam_related.declined()
        else:
            body = await asyncio.to_thread(fam_related.related, uri=uri, title=title, text=collection, scope=SCOPE, exclude_app=APP,
                                           limit=limit, timeout_s=RELATED_TIMEOUT)
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    routes = app.router.routes
    app.add_route(fam_related.RELATED_PATH, related_route, methods=["GET"], include_in_schema=False)
    routes.insert(0, routes.pop())
