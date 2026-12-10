"""Transfer figures and references through the family catalogue."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import family_related
from .errors import NikiasError
from .hoard_link import fam_know, fam_open, family

if TYPE_CHECKING:
    from .services import Services


def find_shared(project_uri: str = "", query: str = "", kind: str = "figure", offset: int = 0) -> dict[str, Any]:
    from .services import FIGURE_EXTS, IMAGE_EXTS, MODEL_EXTS

    if not project_uri:
        result = _call("atlas", "atlas_projects", {"state": "active", "query": query})
        return {"projects": [{"uri": f"hoard://atlas/project/{row['id']}", "name": row["name"]}
                             for row in result.get("projects", [])]}
    project = fam_open.parse(project_uri)
    if not project or (project["app"], project["kind"]) != ("atlas", "project"):
        raise NikiasError("invalid", "Elige un proyecto compartido.")
    result = _call("atlas", "atlas_files_search", {
        "project_id": project["id"], "query": query, "availability": "present", "limit": 100, "offset": offset,
    })
    formats = (*IMAGE_EXTS, *MODEL_EXTS) if kind == "reference" else (*FIGURE_EXTS, ".3mf")
    files = []
    for row in result.get("files", []):
        name = Path(row.get("path") or row.get("relative_path") or row.get("name") or "").name
        if Path(name).suffix.lower() in formats:
            files.append({"uri": row["uri"], "name": name, "title": row.get("title") or name})
    return {"files": files, "next_offset": offset + 100 if result.get("has_more") else None}


def resolve_file(uri: str) -> dict[str, Any]:
    ref = fam_open.parse(uri)
    if not ref or (ref["app"], ref["kind"]) != ("atlas", "file"):
        raise NikiasError("invalid", "Selecciona la dirección de un archivo compartido.")
    answer = family.call("atlas", "atlas_file_resolve", {"file_id": ref["id"]}, timeout=15)
    result = answer.get("result") or {}
    file = result.get("file") or {}
    if not answer.get("ok") or not file:
        raise NikiasError("unavailable", "No se pudo resolver el archivo compartido.")
    if not file.get("exists") or not file.get("path") or not Path(file["path"]).is_file():
        raise NikiasError("not_found", "El archivo compartido no está disponible en este equipo.")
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
    raise NikiasError("not_found", "La exportación ya no está disponible.")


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
        title += " · 3MF"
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

def export_file(project: dict[str, Any], export_id: str, filename: str) -> Path:
    record = find_export(project, export_id)
    if filename not in record["files"]:
        raise NikiasError("not_found", "El archivo no pertenece a esta exportación.")
    for newer in project["exports"]:
        if newer is record:
            break
        if newer["folder"] == record["folder"] and filename in newer["files"]:
            raise NikiasError("not_found", "Ese archivo se regeneró. Usa la exportación más reciente.")
    path = Path(record["folder"]) / filename
    if not path.is_file():
        raise NikiasError("not_found", "El archivo exportado ya no está disponible.")
    return path


def send_export(services: Services, project_id: str, export_id: str, filename: str, destination: str) -> dict[str, Any]:
    project = services.store.get(project_id)
    record = find_export(project, export_id)
    path = export_file(project, export_id, filename)
    if path.suffix.lower() != ".3mf":
        raise NikiasError("invalid", "Elige un archivo 3MF de esta exportación.")
    source_uri = family_related.export_uri(project_id, record)
    if destination == "model-library":
        result = _call("vulcan", "model_import_file", {"path": str(path.resolve()), "source_ref": source_uri})
        uri = result.get("ref")
    else:
        target = fam_open.parse(destination)
        if not target or (target["app"], target["kind"]) != ("atlas", "project"):
            raise NikiasError("invalid", "Indica la dirección de un proyecto compartido.")
        uri = _upload_shared_export(path, target["id"])
    if not uri:
        raise NikiasError("unavailable", "El destino no devolvió una dirección para el archivo.")
    delivery = {"filename": filename, "uri": uri, "destination": destination}
    with services._lock:
        project = services.store.get(project_id)
        record = find_export(project, export_id)
        previous = record.setdefault("deliveries", [])
        if delivery not in previous:
            previous.append(delivery)
            services.store.save(project)
    return delivery


def _call(app: str, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    answer = family.call(app, tool, arguments, timeout=30)
    result = answer.get("result")
    if not answer.get("ok") or not isinstance(result, dict) or result.get("ok") is False:
        raise NikiasError("unavailable", "La aplicación de destino no ha podido recibir el archivo.")
    return result


def _upload_shared_export(path: Path, project_id: str) -> str | None:
    return _upload_shared_asset(path, project_id).get("uri")


def _upload_shared_asset(path: Path, project_id: str) -> dict[str, Any]:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        upload_id = hashlib.sha256(f"{project_id}/{path.name}/{digest}".encode()).hexdigest()
        size = stream.seek(0, 2)
        stream.seek(0)
        while chunk := stream.read(512 * 1024):
            offset = stream.tell() - len(chunk)
            result = _call("atlas", "atlas_file_upload", {
                "project_id": project_id, "upload_id": upload_id, "name": path.name, "size": size,
                "offset": offset, "data": base64.b64encode(chunk).decode("ascii"),
            })
            if result.get("file"):
                return result["file"]
    return {}
