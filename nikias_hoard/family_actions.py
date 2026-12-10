"""Transfer figures and references through the family catalogue."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from .errors import NikiasError
from .hoard_link import fam_open, family

if TYPE_CHECKING:
    from .services import Services


def resolve_file(uri: str) -> dict[str, Any]:
    ref = fam_open.parse(uri)
    if not ref or (ref["app"], ref["kind"]) != ("atlas", "file"):
        raise NikiasError("invalid", "Selecciona la direcci?n de un archivo compartido.")
    answer = family.call("atlas", "atlas_file_resolve", {"file_id": ref["id"]}, timeout=15)
    result = answer.get("result") or {}
    file = result.get("file") or {}
    if not answer.get("ok") or not file:
        raise NikiasError("unavailable", "No se pudo resolver el archivo compartido.")
    if not file.get("exists") or not file.get("path") or not Path(file["path"]).is_file():
        raise NikiasError("not_found", "El archivo compartido no est? disponible en este equipo.")
    return file


def import_file(services: Services, uri: str, project_id: str | None = None) -> dict[str, Any]:
    file = resolve_file(uri)
    origin = {"uri": file["uri"], "revision": file.get("revision")}
    name = file.get("title") or Path(file["path"]).stem
    with services._lock:
        if project_id:
            project = services.store.get(project_id)
            source = next((row for row in project["sources"] if row.get("origin") == origin), None)
            if source is None:
                source = services.add_source(project_id, file["path"], name)
                project = services.store.get(project_id)
                next(row for row in project["sources"] if row["id"] == source["id"])["origin"] = origin
                services.store.save(project)
            return {"project_id": project_id, "source_id": source["id"], "origin": origin}
        project = services.create_project(file["path"], name)
        saved = services.store.get(project["id"])
        saved["source"]["origin"] = origin
        services.store.save(saved)
        return {"project_id": project["id"], "uri": project["uri"], "origin": origin}
