"""Receive a versioned family mesh while retaining face and region identity."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Literal
from urllib.parse import urljoin

import httpx
import numpy as np
from pydantic import BaseModel

from . import family_actions, family_related
from .engine import labels, mesh, palette
from .errors import NikiasError
from .hoard_link import fam_open, where

if TYPE_CHECKING:
    from .services import Services


class FamilyRef(BaseModel):
    uri: str
    revision: str
    locator: str | None = None


class Asset(BaseModel):
    file: FamilyRef
    mime: str
    sha256: str
    size_bytes: int


class Region(BaseModel):
    id: str
    label: str
    face_indices: list[int]


class MeshPayload(BaseModel):
    mesh: Asset
    unit: Literal["mm", "cm", "m"]
    regions: list[Region]
    palette: list[str]


class MeshDelivery(BaseModel):
    v: Literal[1]
    request_id: str
    flow_id: str
    origin: FamilyRef
    scope: dict
    project: FamilyRef
    payload: MeshPayload


class DeliveryId(BaseModel):
    request_id: str


def _receipt(services: Services, request_id: str) -> dict | None:
    return next((row["mesh_delivery"] for row in services.store.list()
                 if row.get("mesh_delivery", {}).get("request_id") == request_id), None)


def delivery_get(services: Services, request_id: str) -> dict:
    receipt = _receipt(services, request_id)
    return receipt["response"] if receipt else {"status": "missing", "request_id": request_id}


def receive(services: Services, request: MeshDelivery) -> dict:
    payload = request.payload
    request_hash = hashlib.sha256(json.dumps(request.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
    with services._lock:
        earlier = _receipt(services, request.request_id)
        if earlier:
            if earlier["hash"] == request_hash:
                return earlier["response"]
            return _failed(request, "request_mismatch")
        try:
            path = download_asset(services, payload.mesh)
            if path.suffix.lower() == ".stl":
                figure = mesh.load_stl(path, preserve_faces=True)
                painted, colors, split = np.full(len(figure.F), labels.UNSET, np.uint8), [], 0
            else:
                figure, painted, colors, split = services._read_figure(path, path.suffix.lower())
            figure = mesh.Mesh(figure.P * {"mm": 1, "cm": 10, "m": 1000}[payload.unit], figure.F, figure.name)
            region_map, keys = index_regions(payload.regions, len(figure.F))
            requested = [{"hex": palette.to_hex(palette.from_hex(value)), "name": palette.name_of(palette.from_hex(value))}
                         for value in payload.palette]
            colors = requested + colors[len(requested):]
        except NikiasError as error:
            return _failed(request, error.code, error.code in ("unavailable", "not_found"))
        except (OSError, ValueError, httpx.HTTPError):
            return _failed(request, "invalid_mesh")

        def receipt(project_id: str) -> dict:
            response = {"status": "done", "request_id": request.request_id,
                        "result": {"uri": family_related.project_uri(project_id), "locator": "studio", "revision": request_hash},
                        "outputs": [], "details": {"regions": [row["key"] for row in keys]}}
            return {"request_id": request.request_id, "hash": request_hash, "response": response}

        project_id = services.store.new_id()
        project = services._create_project(path, path.stem, figure, painted, colors, split, regions=region_map,
            project_id=project_id, metadata={"region_keys": keys, "original_palette": colors,
                      "mesh_delivery": receipt(project_id), "family_project": request.project.model_dump(exclude_none=True),
                      "family_scope": request.scope, "family_flow": request.flow_id,
                      "origin": request.origin.model_dump(exclude_none=True)})
        return project["mesh_delivery"]["response"]


def _failed(request: MeshDelivery, code: str, retryable: bool = False) -> dict:
    return {"status": "failed", "request_id": request.request_id, "code": code, "retryable": retryable}


def index_regions(incoming: list[Region], count: int) -> tuple[np.ndarray | None, list[dict]]:
    if not incoming:
        return None, []
    result = np.full(count, -1, np.int32)
    rows = []
    for region in incoming:
        faces = np.asarray(region.face_indices, dtype=np.int64)
        if not len(faces):
            continue
        if faces.min() < 0 or faces.max() >= count or (result[faces] != -1).any():
            raise ValueError("the region indices do not identify distinct faces of the asset")
        result[faces] = len(rows)
        rows.append({"key": region.id, "label": region.label})
    if (result == -1).any():
        result[result == -1] = len(rows)
        rows.append({"key": None, "label": ""})
    return result, rows


def download_asset(services: Services, asset: Asset) -> Path:
    item = fam_open.parse(asset.file.uri)
    if not item or (item["app"], item["kind"]) != ("atlas", "file"):
        raise NikiasError("invalid", "Se necesita un archivo de un proyecto compartido.")
    download = family_actions._call("atlas", "atlas_file_download", {
        "file_id": item["id"], "revision": asset.file.revision,
    })
    if download.get("state") == "revision_unavailable":
        raise NikiasError("not_found", "Esa revisión de la malla ya no está disponible.")
    name = Path(download.get("filename") or "").name
    if Path(name).suffix.lower() not in (".stl", ".3mf"):
        raise NikiasError("invalid", "La malla compartida debe ser STL o 3MF.")
    # Use the shared path when this app can read the exact revision locally.
    identity = hashlib.sha256(asset.sha256.encode()).hexdigest()
    target = services.config.data_dir / "imports" / identity / name
    if target.is_file() and _matches(target, asset):
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        staged = Path(temp) / name
        candidate = family_actions.family.call("atlas", "atlas_file_resolve", {"file_id": item["id"]}, timeout=15)
        current = (candidate.get("result") or {}).get("file") or {}
        local = Path(current.get("path") or "")
        if candidate.get("ok") and local.is_file():
            shutil.copyfile(local, staged)
            if _matches(staged, asset):
                return staged.replace(target)
        url = download.get("download_url")
        app = where.app_url("atlas")
        if not app:
            app = fam_open.open_target(asset.file.uri).get("url")
        if not url or not app:
            raise NikiasError("unavailable", "No se puede descargar la revisión de la malla.")
        try:
            with httpx.stream("GET", urljoin(app, url), timeout=30) as response:
                response.raise_for_status()
                with staged.open("wb") as stream:
                    for part in response.iter_bytes():
                        stream.write(part)
        except httpx.HTTPError as error:
            raise NikiasError("unavailable", "No se puede descargar la revisión de la malla.") from error
        if not _matches(staged, asset):
            raise NikiasError("invalid", "La malla recibida no coincide con la revisión anunciada.")
        return staged.replace(target)


def _matches(path: Path, asset: Asset) -> bool:
    if path.stat().st_size != asset.size_bytes:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == asset.sha256.lower()
