"""Send colour variants and retain the family destinations."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from . import family_actions, family_related
from .engine import export, labels
from .errors import NikiasError
from .hoard_link import fam_open, family

if TYPE_CHECKING:
    from .services import Services


def shared_project(project: dict, uri: str) -> dict:
    linked = project.get("family_project")
    if linked and (not uri or uri == linked["uri"]):
        return linked
    parsed = fam_open.parse(uri)
    if not parsed or (parsed["app"], parsed["kind"]) != ("atlas", "project"):
        raise NikiasError("invalid", "Indica la dirección de un proyecto compartido.")
    result = family_actions._call("atlas", "atlas_project", {"project_id": parsed["id"]}).get("project") or {}
    if not result.get("id"):
        raise NikiasError("not_found", "El proyecto compartido ya no está disponible.")
    revision = result.get("revision") or result.get("updated") or result.get("updated_at") or result["id"]
    return {"uri": parsed["uri"], "revision": str(revision)}


def envelope(project: dict, target: dict, operation: str, revision: str, payload: dict) -> dict:
    origin = {"uri": family_related.project_uri(project["id"]), "revision": revision, "locator": "studio"}
    body = {"v": 1, "flow_id": project.get("family_flow") or project["id"], "origin": origin,
            "scope": project.get("family_scope") or family_related.SCOPE, "project": target, "payload": payload}
    body["request_id"] = hashlib.sha256(json.dumps([operation, body], sort_keys=True).encode()).hexdigest()
    return body


def save_destination(services: Services, project_id: str, target: dict, operation: str, body: dict, received: dict) -> dict:
    ref = received.get("result")
    if received.get("status") != "done" or not isinstance(ref, dict) or not ref.get("uri"):
        if received.get("status") == "pending":
            return received
        raise NikiasError("unavailable", "La aplicación de destino no ha confirmado la entrega.")
    with services._lock:
        project = services.store.get(project_id)
        entry = {"kind": operation, "ref": ref, "request_id": body["request_id"]}
        deliveries = project.setdefault("deliveries", [])
        if entry not in deliveries:
            deliveries.append(entry)
            project["family_project"] = target
            services.store.save(project)
    return received


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _artifact(services: Services, project: dict) -> tuple[Path, Path, str]:
    pid = project["id"]
    figure = services._figure(pid)
    colors = project["palette"] or [{"hex": "#bcb3a8", "name": "Base"}]
    digest = hashlib.sha256()
    digest.update(_digest(services.store.dir(pid) / "mesh.npz").encode())
    digest.update(figure.labels.tobytes())
    digest.update(json.dumps([project["name"], colors]).encode())
    revision = digest.hexdigest()
    folder = services.config.data_dir / "handoffs" / pid / revision
    folder.mkdir(parents=True, exist_ok=True)
    geometry, preview = folder / f"{pid}-variant.3mf", folder / f"{pid}-preview.png"
    if not geometry.is_file():
        paint = np.where(figure.labels == labels.UNSET, 0, figure.labels)
        export.write_3mf(geometry, figure.mesh.P, figure.mesh.F, paint, colors, project["name"], "color")
    if not preview.is_file():
        preview.write_bytes(services.look(pid, size=640))
    return geometry, preview, revision


def _asset(path: Path, project_id: str, mime: str) -> dict:
    file = family_actions._upload_shared_asset(path, project_id)
    if not file.get("uri") or not file.get("revision"):
        raise NikiasError("unavailable", "El proyecto compartido no ha confirmado el archivo.")
    return {"file": {"uri": file["uri"], "revision": str(file["revision"])}, "mime": mime,
            "sha256": _digest(path), "size_bytes": path.stat().st_size}


def catalogue(services: Services, project_id: str, atlas_uri: str = "") -> dict:
    with services._lock:
        project = services.store.get(project_id)
        geometry, preview, revision = _artifact(services, project)
    target = shared_project(project, atlas_uri)
    target_id = target["uri"].rsplit("/", 1)[-1]
    payload = {"geometry": _asset(geometry, target_id, "model/3mf"),
               "preview": _asset(preview, target_id, "image/png"), "unit": "mm"}
    parent = project.get("variant_of") or project.get("origin")
    if parent:
        payload["variant_of"] = parent
    body = envelope(project, target, "catalogue_variant", revision, payload)
    answer = family.call("vulcan", "catalogue_variant", body, timeout=30)
    failure = json.dumps(answer, ensure_ascii=False).lower()
    if not answer.get("ok") and any(text in failure for text in ("unknown tool", "no such tool", "tool_not_found")):
        legacy = family_actions._call("vulcan", "model_import_file", {"path": str(geometry.resolve()),
                                                                      "source_ref": body["origin"]["uri"]})
        uri = legacy.get("ref")
        result = {"status": "done", "request_id": body["request_id"],
                  "result": {"uri": uri, "revision": legacy.get("sha256") or revision},
                  "outputs": [], "details": {"catalogue": "file"}}
    elif answer.get("ok"):
        result = answer.get("result") or {}
    else:
        raise NikiasError("unavailable", "La biblioteca de modelos no ha podido recibir la variante.")
    return save_destination(services, project_id, target, "catalogue_variant", body, result)
