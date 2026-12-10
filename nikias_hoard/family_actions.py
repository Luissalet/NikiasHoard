"""Transfer figures and references through the family catalogue."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import family_related
from .errors import NikiasError
from .hoard_link import fam_know, fam_open, family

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

def find_export(project: dict[str, Any], export_id: str) -> dict[str, Any]:
    for record in project.get("exports", []):
        if family_related.export_uri(project["id"], record).rsplit("/", 1)[-1] == export_id:
            return record
    raise NikiasError("not_found", "La exportaci?n ya no est? disponible.")


def publish(services: Services, project_id: str, export_id: str | None = None) -> dict[str, Any]:
    project = services.store.get(project_id)
    if project.get("private"):
        raise NikiasError("invalid", "El proyecto es privado.")
    uri = family_related.project_uri(project_id)
    title = project["name"]
    palette = [{"name": color.get("name") or color["hex"], "hex": color["hex"]} for color in project["palette"]]
    kind = "project"
    meta = {"palette": palette, "size_mm": project["mesh"]["size_mm"]}
    if export_id:
        record = find_export(project, export_id)
        uri = family_related.export_uri(project_id, record)
        title += " ? 3MF"
        kind = "export"
        meta.update(height_mm=record.get("height_mm"), project_uri=family_related.project_uri(project_id))
    text = ", ".join(f"{color['name']} {color['hex']}" for color in palette)
    item = {"uri": uri, "kind": kind, "title": title, "text": text, "scope": family_related.SCOPE,
            "by_app": family_related.APP, "meta": meta}
    key = hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()
    result = fam_know.remember(item, idempotency_key=key, timeout_s=10)
    if result.get("ok"):
        return {"uri": uri, "state": "published"}
    if result.get("queued"):
        return {"uri": uri, "state": "queued"}
    raise NikiasError("unavailable", "La memoria central no ha podido guardar el elemento.")
