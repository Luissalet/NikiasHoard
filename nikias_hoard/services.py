"""Everything the studio does, behind one object: the library of figures, projects, colour sources, colouring jobs,
palette and paint edits, pictures and exports. The web UI and the agent tools call the same methods."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import shutil
import threading
import time
import uuid
from collections import OrderedDict, deque
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile
from typing import Any, Optional

import numpy as np
from scipy.spatial import cKDTree

from . import __version__, bench, director, family_related, print_setup
from .batches import Batches
from .config import FORMATS, Config, Settings
from .engine import material_check
from .engine import blender, export, export_parts, labels as lab, mesh as meshes, modelio, palette as pal, printable, projection, regions as reg, render, solids, source, threemf_read
from .errors import NikiasError
from .hoard_link.tokens import read_or_create_token
from .llm import ModelClient
from .store import Store
from .undo import UndoStack

log = logging.getLogger("nikias")

FIGURE_EXTS = (".stl",)
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tga", ".tif", ".tiff")
MODEL_EXTS = modelio.MODEL_EXTS
OPEN_EXTS = (*FIGURE_EXTS, ".3mf", ".glb", ".gltf", ".obj")
SKIP_DIRS = {"multicolor", "__pycache__", ".git", "node_modules"}
MAX_FACES = 6_000_000
UNSET = lab.UNSET


SPARE_COLORS = ("#f5f5f5", "#161616", "#c12e1f", "#f4ee2a", "#1f5fc4", "#00ae42", "#ff6a13", "#f1c6a5", "#8e9089", "#5e43b7", "#9d432c", "#f55a74")


class _JobCancelled(Exception):
    pass


@dataclass
class Figure:
    """A project's arrays while it is open."""
    mesh: meshes.Mesh
    regions: np.ndarray                       # (m,) int32
    labels: np.ndarray                        # (m,) uint8 palette index, UNSET where nobody coloured yet
    rgb: Optional[np.ndarray] = None          # (m, 3) uint8: colours brought from a textured model, before reducing
    undo: UndoStack = field(default_factory=UndoStack)


def _name_of(c: dict[str, Any]) -> str:
    return str(c.get("name") or pal.name_of(pal.from_hex(c["hex"])))


class Services:
    def __init__(self, config: Config):
        self.config = config
        config.paths.ensure()
        config.projects_dir.mkdir(parents=True, exist_ok=True)
        self.settings = Settings(config.settings_path)
        self.token = read_or_create_token(config.token_path)
        self.store = Store(config.projects_dir)
        self.llm = ModelClient(self.settings)
        self.started = time.time()
        self.jobs: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
        self._queue: deque[str] = deque()
        self._worker: Optional[threading.Thread] = None
        self._worker_enabled = False
        self._lock = threading.RLock()
        self._worker_ready = threading.Condition(self._lock)
        self._figures: "OrderedDict[str, Figure]" = OrderedDict()
        self._library: Optional[dict[str, Any]] = None
        self._reference_index: Optional[list[tuple[str, str]]] = None
        self._labels_put: dict[str, float] = {}
        self.proposals: Any = None                         # set by family_proposals.create
        self.batches = Batches(self, config.data_dir / "batches")

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self.config.background:
            with self._worker_ready:
                self._worker_enabled = True
                if self._worker is None:
                    worker = threading.Thread(target=self._run, name="nikias-worker", daemon=True)
                    worker.start()
                    self._worker = worker
            self.batches.resume()

    def stop(self) -> None:
        with self._worker_ready:
            # Let the worker drain accepted jobs without blocking shutdown or starting a second worker on restart.
            self._worker_enabled = False
            self._worker_ready.notify()

    def health(self) -> dict[str, Any]:
        with self._lock:
            running = sum(1 for j in self.jobs.values() if j["state"] == "running")
            return {"projects": len(self.store.list()), "jobs_running": running, "busy": bool(running or self._queue)}

    def status(self) -> dict[str, Any]:
        found = blender.find_blender(self.settings["blender"])
        return {"version": __version__, "projects": len(self.store.list()), "library_dirs": self.settings["library_dirs"],
                "blender": found or "", "model": self.llm.status(), "formats": list(export.DIALECTS) + ["obj", "stl"],
                "jobs": [self._job_public(j) for j in self.jobs.values() if j["state"] == "running" or (j["state"] == "queued" and not j["kind"].startswith("batch"))],
                "batches": [{k: b[k] for k in ("id", "name", "counts")} for b in self.batches.list()
                            if b["counts"]["queued"] or b["counts"]["running"] or b["counts"]["to_review"]]}

    def forget_listings(self) -> None:
        with self._lock:
            self._library = None
            self._reference_index = None

    # ------------------------------------------------------------------ library
    def library(self, refresh: bool = False) -> dict[str, Any]:
        """The figures in the library folders. "<name> flat.stl" and the like are listed inside their figure."""
        with self._lock:
            if self._library is not None and not refresh:
                return self._library
        s = self.settings.get()
        variants, parts = tuple(s["variant_suffixes"]), tuple(s["part_suffixes"])
        photos = self._photo_index(s["photo_dirs"])
        used = {str(p.get("source", {}).get("path", "")).lower(): p["id"] for p in self.store.list() if not p.get("variant_of") and not p.get("mesh_delivery")}
        entries: list[dict[str, Any]] = []
        missing: list[str] = []
        for root in s["library_dirs"]:
            base = Path(root)
            if not base.is_dir():
                missing.append(root)
                continue
            for dirpath, dirs, files in os.walk(base):
                rel = Path(dirpath).relative_to(base)
                dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith("."))
                if len(rel.parts) >= 7:
                    dirs[:] = []
                stems = {Path(f).stem.lower(): f for f in files if f.lower().endswith(FIGURE_EXTS)}
                extra: dict[str, dict[str, list]] = {}
                mains: list[str] = []
                for low in sorted(stems):
                    owner, kind, label = None, "", ""
                    for suf in variants + parts:
                        if low.endswith(" " + suf) and low[: -len(suf) - 1] in stems:
                            owner, kind, label = low[: -len(suf) - 1], ("variants" if suf in variants else "parts"), suf
                            break
                    if owner is None:                      # "<figure> glass left": a loose piece of the longest figure name it starts with
                        cands = [m for m in stems if m != low and low.startswith(m + " ") and not any(m.endswith(" " + x) for x in variants + parts)]
                        own_family = any((low + " " + x) in stems for x in variants + parts)
                        if cands and not own_family:
                            owner, kind, label = max(cands, key=len), "parts", ""
                            label = low[len(owner) + 1:]
                    if owner is None:
                        mains.append(low)
                    else:
                        extra.setdefault(owner, {"variants": [], "parts": []})[kind].append({"name": label, "path": str(Path(dirpath) / stems[low])})
                group = "/".join(rel.parts) if rel.parts else base.name
                for low in mains:
                    full = Path(dirpath) / stems[low]
                    try:
                        size = full.stat().st_size
                    except OSError:
                        continue
                    e = extra.get(low, {"variants": [], "parts": []})
                    entries.append({"uri": family_related.figure_uri(full), "path": str(full), "name": full.stem, "group": group, "size_mb": round(size / 1e6, 1),
                                    "variants": e["variants"], "parts": e["parts"], "photo": low in photos,
                                    "project_id": used.get(str(full).lower(), "")})
                if len(entries) >= 20000:
                    break
        lib = {"entries": entries, "missing": missing, "scanned": time.time(), "dirs": s["library_dirs"],
               "groups": sorted({e["group"] for e in entries})}
        with self._lock:
            self._library = lib
            self._photos = photos
        return lib

    def library_figure(self, figure_id: str) -> dict[str, Any]:
        uri = family_related.FIGURE_PREFIX + figure_id
        for entry in self.library()["entries"]:
            if entry["uri"] == uri and Path(entry["path"]).is_file():
                return entry
        raise NikiasError("not_found", "No encuentro esa figura en la biblioteca.")

    @staticmethod
    def _photo_index(dirs: list[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for root in dirs:
            if not Path(root).is_dir():
                continue
            for dirpath, dnames, files in os.walk(root):
                dnames[:] = [d for d in dnames if not d.startswith(".")]
                for f in files:
                    if f.lower().endswith(IMAGE_EXTS):
                        out.setdefault(Path(f).stem.lower(), str(Path(dirpath) / f))
        return out

    def photo(self, name: str, size: int = 320) -> bytes:
        """The picture of a figure from the photo folders, small (cached in the data folder)."""
        self.library()
        path = getattr(self, "_photos", {}).get(name.lower())
        if not path:
            raise NikiasError("not_found", "No hay foto de esa figura.")
        cache = self.config.data_dir / "thumbs"
        cache.mkdir(parents=True, exist_ok=True)
        st = Path(path).stat()
        key = cache / f"{uuid.uuid5(uuid.NAMESPACE_URL, path + str(st.st_mtime_ns) + str(size)).hex}.jpg"
        if not key.is_file():
            from PIL import Image
            img = Image.open(path).convert("RGB")
            img.thumbnail((size, size), Image.LANCZOS)
            img.save(key, "JPEG", quality=86)
        return key.read_bytes()

    # ------------------------------------------------------------------ projects
    def _figure(self, pid: str) -> Figure:
        with self._lock:
            fig = self._figures.get(pid)
            if fig is not None:
                self._figures.move_to_end(pid)
                return fig
        d = self.store.dir(pid)
        project = self.store.get(pid)
        if not (d / "mesh.npz").is_file():
            raise NikiasError("failed", "A ese proyecto le falta la malla.", "Bórralo y vuelve a abrir la figura.")
        mesh = meshes.load_npz(d / "mesh.npz", project.get("name", ""))
        m = len(mesh.F)
        regions = np.load(d / "regions.npy") if (d / "regions.npy").is_file() else np.zeros(m, np.int32)
        labels = np.load(d / "labels.npy") if (d / "labels.npy").is_file() else np.full(m, UNSET, np.uint8)
        rgb = np.load(d / "rgb.npy") if (d / "rgb.npy").is_file() else None
        fig = Figure(mesh, regions.astype(np.int32), labels.astype(np.uint8), rgb, self._undo_stack(pid))
        with self._lock:
            self._figures[pid] = fig
            while len(self._figures) > 2:
                self._figures.popitem(last=False)
        return fig

    def _undo_stack(self, pid: str) -> UndoStack:
        def now() -> tuple[list[dict[str, Any]], str]:
            project = self.store.get(pid)
            return project["palette"], project.get("method", "")
        return UndoStack(self.store.dir(pid) / "undo", now)

    def _save_labels(self, pid: str, fig: Figure) -> None:
        np.save(self.store.dir(pid) / "labels.npy", fig.labels)

    def _save_rgb(self, pid: str, rgb: np.ndarray) -> None:
        np.save(self.store.dir(pid) / "rgb.npy", rgb)

    def set_labels(self, pid: str, labels: np.ndarray) -> None:
        """Put every face's colour. Several in a row (a proposal kept whole) are one step back."""
        fig = self._figure(pid)
        now = time.monotonic()
        if now - self._labels_put.get(pid, -10.0) > 2:
            self._push_undo(fig)
        self._labels_put[pid] = now
        fig.labels = labels
        self._save_labels(pid, fig)
        project = self.store.get(pid)
        if not project.get("method"):
            project["method"] = "manual"
            self.store.save(project)

    def create_project(self, source_path: str, name: str = "", copy: bool = False) -> dict[str, Any]:
        path = Path(str(source_path).strip().strip('"'))
        if not path.is_file():
            raise NikiasError("not_found", f"No encuentro {path}.", "Usa library_scan para ver las figuras de la biblioteca.")
        kind = path.suffix.lower()
        if kind not in OPEN_EXTS:
            raise NikiasError("invalid", "La figura tiene que ser un STL, un 3MF o un modelo con color (GLB, OBJ).")
        if copy:                                           # another app's export may be cleaned away: keep our own
            with open(path, "rb") as fh:
                digest = hashlib.file_digest(fh, "sha256").hexdigest()
            stem = " ".join("".join(ch if ch not in '<>:"/\\|?*' else " " for ch in (name or path.stem)).split())[:80] or path.stem
            kept = self.config.data_dir / "imports" / digest
            known = next(iter(sorted(kept.glob("*" + kind))), None) if kept.is_dir() else None
            if known is None:
                kept.mkdir(parents=True, exist_ok=True)
                known = kept / f"{stem}{kind}"
                staged = kept / f"{uuid.uuid4().hex}.part"
                shutil.copyfile(path, staged)
                staged.replace(known)
                for side in path.parent.glob("*.mtl") if kind == ".obj" else []:
                    shutil.copyfile(side, kept / side.name)
            path = known
        with self._lock:
            for project in self.store.list():
                if not project.get("variant_of") and not project.get("mesh_delivery") and os.path.normcase(project.get("source", {}).get("path", "")) == os.path.normcase(str(path)):
                    return self.project(project["id"])
            mesh, labels, palette, split_triangles = self._read_figure(path, kind)
            return self._create_project(path, name, mesh, labels, palette, split_triangles)

    def create_variant(self, source_id: str, name: str) -> dict[str, Any]:
        with self._lock:
            original = self.store.get(source_id)
            source = self.store.dir(source_id)
            pid = self.store.new_id()
            target = self.store.dir(pid)
            target.mkdir()
            for filename in ("mesh.npz", "regions.npy", "labels.npy", "rgb.npy", "figure.bin"):
                if (source / filename).is_file():
                    shutil.copyfile(source / filename, target / filename)
            for reference in original["sources"]:
                for suffix in (".png", ".npz", "_mask.png", "_projection.png"):
                    file = source / f"src_{reference['id']}{suffix}"
                    if file.is_file():
                        shutil.copyfile(file, target / file.name)
            shutil.copyfile(target / "labels.npy", target / "original_labels.npy")
            variant = {**original, "id": pid, "name": name.strip()[:120] or original["name"], "created": time.time(),
                       "variant_of": {"uri": family_related.project_uri(source_id), "revision": str(original["updated"])},
                       "original_palette": original["palette"], "exports": [], "deliveries": []}
            variant.pop("mesh_delivery", None)
            self.store.save(variant)
            return self.project(pid)

    def upload_figure(self, name: str, data: bytes) -> dict[str, Any]:
        filename = Path(name).name
        kind = Path(filename).suffix.lower()
        if kind not in OPEN_EXTS:
            raise NikiasError("invalid", "Selecciona un archivo STL, 3MF, GLB u OBJ.")
        if not data:
            raise NikiasError("invalid", "El archivo está vacío.")
        folder = self.config.data_dir / "imports" / hashlib.sha256(data).hexdigest()
        with self._lock:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / filename
            if not path.is_file():
                with TemporaryDirectory(dir=folder) as temp:
                    staged = Path(temp) / filename
                    staged.write_bytes(data)
                    staged.replace(path)
            return self.create_project(str(path))

    def _read_figure(self, path: Path, kind: str) -> tuple[meshes.Mesh, np.ndarray, list[dict[str, Any]], int]:
        try:
            if kind == ".stl":
                mesh = meshes.load_stl(path)
                return mesh, np.full(len(mesh.F), UNSET, np.uint8), [], 0
            if kind != ".3mf":
                return self._read_coloured(path)
            data = threemf_read.read_3mf(path)
            points, faces = data["P"], data["F"]
            if not len(faces) or faces.min() < 0 or faces.max() >= len(points) or not np.isfinite(points).all():
                raise ValueError("the 3MF does not contain a usable triangle mesh")
            mesh = meshes.Mesh(points, faces, path.stem)
            labels = data["labels"]
            hexes = data["palette"]
            used = int(labels.max()) + 1
            if not hexes and used == 1 and not data.get("painted"):
                return mesh, np.full(len(faces), UNSET, np.uint8), [], 0
            for index in range(len(hexes), used):
                hexes.append(SPARE_COLORS[index % len(SPARE_COLORS)])
            palette = [{"hex": h, "name": pal.name_of(pal.from_hex(h))} for h in hexes]
            return mesh, labels, palette, data["split_triangles"]
        except (ValueError, KeyError, OSError, ParseError, BadZipFile) as exc:
            raise NikiasError("invalid", f"No se puede leer el archivo {kind.upper()[1:]}: {exc}") from None

    def _read_coloured(self, path: Path) -> tuple[meshes.Mesh, np.ndarray, list[dict[str, Any]], int]:
        """A model that already has colour (materials or textures): its surface, with the colour reduced to a print palette."""
        try:
            scene = modelio.load_model(path)
        except Exception as exc:  # noqa: BLE001 - whatever a broken file raises
            raise ValueError(f"el archivo está dañado o no es un modelo de ese tipo ({exc})"[:200]) from None
        points, faces = np.asarray(scene.P, float), np.asarray(scene.F, np.int64)
        if not len(faces):
            raise ValueError("the model has no surface")
        scale = 1.0
        if path.suffix.lower() != ".obj":                  # glTF is in metres; a model of no real size prints at 10 cm
            tall = float((points.max(0) - points.min(0)).max()) or 1.0
            scale = 1000.0 if tall * 1000 <= 600 else 100.0 / tall
        points = points * scale
        mesh = meshes.from_triangles(points[faces], path.stem)
        plain = all(m.albedo is None for m in scene.materials) and len({tuple(np.round(np.asarray(m.color, float).reshape(-1)[:3], 3)) for m in scene.materials}) <= 1
        if plain:
            return mesh, np.full(len(mesh.F), UNSET, np.uint8), [], 0
        samples, rgb = source.sample_scene(scene, self.settings["samples"])
        face_rgb, _ = source.transfer(mesh, samples * scale, rgb)
        s = self.settings.get()
        count = max(s["colors"], pal.suggest_count(face_rgb, mesh.areas, 2, 8, s["accent"])["count"])
        colours = pal.reduce(face_rgb, mesh.areas, count, s["accent"])
        labels = lab.smooth(pal.assign(face_rgb, colours), mesh, 1)
        return mesh, labels.astype(np.uint8), self._palette_entries(colours), 0

    def _create_project(self, path: Path, name: str, mesh: meshes.Mesh, labels: np.ndarray,
                        palette: list[dict[str, Any]], split_triangles: int, *, regions: np.ndarray | None = None,
                        metadata: dict[str, Any] | None = None, project_id: str | None = None) -> dict[str, Any]:
        if not len(mesh.F):
            raise NikiasError("invalid", "La figura no contiene triángulos.")
        if len(mesh.F) > MAX_FACES:
            raise NikiasError("too_big", f"La figura tiene {len(mesh.F):,} triángulos; el máximo es {MAX_FACES:,}.".replace(",", "."))
        s = self.settings.get()
        entry = next((e for e in self.library()["entries"] if e["path"].lower() == str(path).lower()), None)
        pid = project_id or self.store.new_id()
        if regions is None:
            regions = reg.segment(mesh, s["detail"], s["max_regions"])
        d = self.store.dir(pid)
        d.mkdir(parents=True, exist_ok=True)
        meshes.save_npz(mesh, d / "mesh.npz")
        np.save(d / "regions.npy", regions)
        np.save(d / "labels.npy", labels)
        self._write_view(d, mesh)
        project = {"id": pid, "name": (name or path.stem).strip()[:120], "created": time.time(),
                   "source": {"path": str(path), "group": entry["group"] if entry else ("" if self.config.data_dir / "imports" in path.parents else path.parent.name),
                              "variants": entry["variants"] if entry else [], "parts": entry["parts"] if entry else []},
                   "mesh": mesh.stats(), "detail": s["detail"], "regions": int(regions.max()) + 1, "palette": palette, "sources": [],
                   "method": "import" if palette else "", "director": {}, "exports": [], "split_triangles": split_triangles}
        if metadata:
            project.update(metadata)
            if "original_palette" in metadata:
                np.save(d / "original_labels.npy", labels)
        self.store.save(project)
        with self._lock:
            self._figures[pid] = Figure(mesh, regions, labels, undo=self._undo_stack(pid))
            self._library = None
        return self.project(pid)

    @staticmethod
    def _write_view(d: Path, mesh: meshes.Mesh) -> None:
        with open(d / "figure.bin", "wb") as fh:
            fh.write(b"NKS1")
            fh.write(np.array([len(mesh.P), len(mesh.F)], "<u4").tobytes())
            fh.write(mesh.P.astype("<f4").tobytes())
            fh.write(mesh.F.astype("<u4").tobytes())

    def project(self, pid: str) -> dict[str, Any]:
        from .branch import with_ids
        project = with_ids(self, pid)
        fig = self._figure(pid)
        k = len(project["palette"])
        painted = fig.labels != UNSET
        project["colored_share"] = round(float(fig.mesh.areas[painted].sum() / max(fig.mesh.areas.sum(), 1e-30)), 4)
        project["colors"] = lab.stats(fig.labels, fig.mesh, k) if k else []
        project["uri"] = family_related.project_uri(pid)
        for ref in project.get("sources", []):
            ref["uri"] = family_related.reference_uri(pid, ref["id"])
        for record in project.get("exports", []):
            record["uri"] = family_related.export_uri(pid, record)
        project["can_undo"] = len(fig.undo)
        project["print_setup"] = print_setup.describe(self, project)
        project["has_model_colors"] = fig.rgb is not None
        return project

    def projects(self) -> list[dict[str, Any]]:
        return [{"id": p["id"], "uri": family_related.project_uri(p["id"]), "name": p["name"], "group": p.get("source", {}).get("group", ""), "updated": p.get("updated"),
                 "palette": [c["hex"] for c in p.get("palette", [])], "method": p.get("method", ""), "faces": p.get("mesh", {}).get("faces", 0),
                 "received": bool(p.get("mesh_delivery")), "variant": bool(p.get("variant_of"))}
                for p in self.store.list()]

    def rename_project(self, pid: str, name: str) -> dict[str, Any]:
        project = self.store.get(pid)
        project["name"] = name.strip()[:120] or project["name"]
        self.store.save(project)
        return self.project(pid)

    def delete_project(self, pid: str) -> dict[str, Any]:
        for j in self.jobs.values():
            if j["project_id"] == pid and j["state"] in ("queued", "running"):
                raise NikiasError("busy", "Ese proyecto tiene un trabajo en marcha.", "Cancélalo o espera a que acabe.")
        self.store.delete(pid)
        with self._lock:
            self._figures.pop(pid, None)
            self._library = None
        return {"deleted": pid}

    def view_file(self, pid: str) -> Path:
        d = self.store.dir(pid)
        if not (d / "figure.bin").is_file():
            self._write_view(d, self._figure(pid).mesh)
        return d / "figure.bin"

    def original_labels(self, pid: str) -> np.ndarray:
        path = self.store.dir(pid) / "original_labels.npy"
        if not path.is_file():
            raise NikiasError("not_found", "El proyecto no tiene una captura de color de origen.")
        return np.load(path)

    def face_data(self, pid: str, which: str) -> bytes:
        if which == "original":
            return self.original_labels(pid).tobytes()
        fig = self._figure(pid)
        return fig.labels.tobytes() if which == "labels" else np.minimum(fig.regions, 65535).astype("<u2").tobytes()

    # ------------------------------------------------------------------ regions
    def set_regions(self, pid: str, detail: Optional[int] = None, max_regions: Optional[int] = None) -> dict[str, Any]:
        project = self.store.get(pid)
        fig = self._figure(pid)
        detail = int(detail if detail is not None else project.get("detail", self.settings["detail"]))
        fig.regions = reg.segment(fig.mesh, detail, int(max_regions or self.settings["max_regions"]))
        np.save(self.store.dir(pid) / "regions.npy", fig.regions)
        project["detail"], project["regions"] = detail, int(fig.regions.max()) + 1
        project.pop("region_keys", None)
        self.store.save(project)
        return {"detail": detail, "regions": reg.describe(fig.mesh, fig.regions)}

    def regions(self, pid: str) -> dict[str, Any]:
        project = self.store.get(pid)
        fig = self._figure(pid)
        rows = reg.describe(fig.mesh, fig.regions)
        k = len(project["palette"])
        for row in rows:                                    # the colour each region mostly has now
            sel = fig.regions == row["id"]
            vals = fig.labels[sel]
            vals = vals[vals != UNSET]
            row["color"] = int(np.bincount(vals, minlength=max(k, 1)).argmax()) if len(vals) else None
            if row["id"] < len(project.get("region_keys", [])):
                row.update(project["region_keys"][row["id"]])
        return {"detail": project.get("detail"), "regions": rows}

    # ------------------------------------------------------------------ colour sources
    def add_source(self, pid: str, path: str, name: str = "") -> dict[str, Any]:
        """A textured model, a picture or a folder of them as a colour reference for the project."""
        p = Path(str(path).strip().strip('"'))
        if p.is_dir():
            files = sorted(f for f in p.iterdir() if f.is_file())
            models = sorted((f for f in files if f.suffix.lower() in MODEL_EXTS), key=lambda f: modelio.MODEL_RANK.get(f.suffix.lower(), 9))
            images = [f for f in files if f.suffix.lower() in IMAGE_EXTS]
            if models:
                return self.add_source(pid, str(models[0]), name)
            if not images:
                raise NikiasError("invalid", "En esa carpeta no hay modelos ni imágenes.")
            last = None
            for f in images[:8]:
                last = self.add_source(pid, str(f))
            return last
        if not p.is_file():
            raise NikiasError("not_found", f"No encuentro {p}.")
        ext = p.suffix.lower()
        if ext in IMAGE_EXTS:
            return self.add_image(pid, name or p.stem, p.read_bytes(), str(p))
        if ext not in MODEL_EXTS:
            raise NikiasError("invalid", f"No sé leer {ext}.", "Modelos: OBJ, GLB, glTF, DAE, FBX, .blend. Imágenes: PNG, JPG, WebP.")
        project = self.store.get(pid)
        fig = self._figure(pid)
        d = self.store.dir(pid)
        sid = uuid.uuid4().hex[:8]
        with ExitStack() as temporary:
            model_path = p
            if ext in modelio.BLENDER_EXTS:
                exe = blender.find_blender(self.settings["blender"])
                if not exe:
                    raise NikiasError("unavailable", "Hace falta Blender para leer FBX y .blend y no lo encuentro.", "Indica su ruta en Ajustes.")
                folder = temporary.enter_context(TemporaryDirectory(prefix="nikias-model-"))
                model_path = Path(folder) / "model.glb"
                try:
                    blender.to_glb(exe, p, model_path)
                except Exception as exc:  # noqa: BLE001
                    raise NikiasError("failed", f"Blender no pudo abrir el modelo: {exc}"[:400]) from None
            try:
                scene = modelio.load_model(model_path)
            except Exception as exc:  # noqa: BLE001
                raise NikiasError("invalid", f"No se puede leer el modelo: {exc}"[:300]) from None
        pts, rgb = source.sample_scene(scene, self.settings["samples"])
        if len(pts) < 100:
            raise NikiasError("invalid", "El modelo no tiene superficie con color.")
        fit = source.register(pts, fig.mesh, source_bounds=(scene.P.min(0), scene.P.max(0)))
        moved = source.apply(fit["matrix"], pts)
        np.savez(d / f"src_{sid}.npz", points=moved.astype(np.float32), rgb=rgb)
        textures = sum(1 for m in scene.materials if m.albedo is not None)
        good = fit["fit"] <= float(self.settings["fit_good"])
        entry = {"id": sid, "kind": "model", "name": name or p.stem, "path": str(p), "fit": fit["fit"], "fit_p90": fit["fit_p90"], "good": good,
                 "textures": textures, "materials": len(scene.materials), "alignment": fit["alignment"],
                 "note": "" if good else "La forma no coincide con la figura (otra pose u otro modelo): sirve de referencia para la IA, no para pasar el color directamente."}
        render.png_file(render.sheet([render.points_image(moved, rgb, yaw=y, pitch=p_, size=520) for y, p_ in ((0, 10), (90, 10), (180, 10), (-90, 10))]),
                        d / f"src_{sid}.png")
        project["sources"].append(entry)
        self.store.save(project)
        return entry

    def add_image(self, pid: str, name: str, data: bytes, path: str = "") -> dict[str, Any]:
        project = self.store.get(pid)
        if len(data) > 60_000_000:
            raise NikiasError("too_big", "La imagen pesa demasiado.")
        try:
            img = render.fit_image(data, 1400)
        except Exception:  # noqa: BLE001
            raise NikiasError("invalid", "Eso no es una imagen que se pueda leer.") from None
        if sum(1 for s in project["sources"] if s["kind"] == "image") >= 24:
            raise NikiasError("invalid", "Ya hay 24 imágenes de referencia; quita alguna.")
        sid = uuid.uuid4().hex[:8]
        render.png_file(img, self.store.dir(pid) / f"src_{sid}.png")
        outline = projection.alpha(data, img.size)         # a cut-out picture keeps its outline
        if outline is not None:
            render.png_file(outline, self.store.dir(pid) / f"src_{sid}_mask.png")
        entry = {"id": sid, "kind": "image", "name": (name or "referencia").strip()[:120], "path": path, "size": list(img.size)}
        project["sources"].append(entry)
        self.store.save(project)
        return entry

    def fetch_reference(self, pid: str, query: str = "") -> dict[str, Any]:
        """Look the character up by the figure's name and collection and keep the picture found as a reference."""
        from . import references
        project = self.store.get(pid)
        group = str(project["source"].get("group", ""))
        try:
            hit = references.find(query or project["name"], group, self.settings["wikis"])
        except Exception as exc:  # noqa: BLE001
            raise NikiasError("unavailable", f"No se pudo buscar la referencia: {type(exc).__name__}: {exc}"[:300]) from None
        if hit is None:
            raise NikiasError("not_found", f"No encontré ninguna imagen de {references.clean_name(query or project['name'])}.",
                              "Añade tú una imagen del personaje (arrástrala a la figura) o prueba con otro nombre.")
        entry = self.add_image(pid, hit["title"] or project["name"], hit["data"], hit["page"])
        project = self.store.get(pid)
        for s in project["sources"]:
            if s["id"] == entry["id"]:
                s["web"] = True
                entry = s
        self.store.save(project)
        return entry

    def remove_source(self, pid: str, sid: str) -> dict[str, Any]:
        project = self.store.get(pid)
        if not any(s["id"] == sid for s in project["sources"]):
            raise NikiasError("not_found", "Ese proyecto no tiene esa referencia.")
        project["sources"] = [s for s in project["sources"] if s["id"] != sid]
        self.store.save(project)
        d = self.store.dir(pid)
        for f in (d / f"src_{sid}.png", d / f"src_{sid}.npz", d / f"src_{sid}.glb", d / f"src_{sid}_mask.png", d / f"src_{sid}_projection.png"):
            f.unlink(missing_ok=True)
        return {"removed": sid}

    def project_source(self, pid: str, sid: str, *, preview: bool = False, yaw: Optional[float] = None, pitch: Optional[float] = None,
                       colors: int = 0, only_unset: bool = False, force: bool = False) -> dict[str, Any]:
        """Lay a reference picture over the figure from the view whose outline matches and paint what it sees."""
        from PIL import Image
        project = self.store.get(pid)
        entry = next((s for s in project["sources"] if s["id"] == sid), None)
        if entry is None or entry["kind"] != "image":
            raise NikiasError("not_found", "Elige una imagen de referencia del proyecto.")
        fig, d = self._figure(pid), self.store.dir(pid)
        image = Image.open(d / f"src_{sid}.png").convert("RGB")
        cut = d / f"src_{sid}_mask.png"
        character = np.asarray(Image.open(cut).convert("L")) >= 128 if cut.is_file() else projection.mask(image)
        if not 0.01 < character.mean() < 0.97:
            raise NikiasError("invalid", "No distingo al personaje del fondo en esa imagen.", "Usa una imagen con el fondo transparente o liso.")
        kept = entry.get("camera") or {}
        if kept and (yaw, pitch) == (kept.get("asked_yaw"), kept.get("asked_pitch")):
            cam = projection.Camera(**{k: kept[k] for k in ("yaw", "pitch", "roll", "size", "x", "y", "agreement")})
        else:
            cam = projection.fit(fig.mesh, character, yaw=yaw, pitch=pitch)
            render.png_file(projection.overlay(fig.mesh, image, character, cam), d / f"src_{sid}_projection.png")
            project = self.store.get(pid)
            entry = next(s for s in project["sources"] if s["id"] == sid)
            entry["camera"] = {**cam.public(), "asked_yaw": yaw, "asked_pitch": pitch}
            self.store.save(project)
        good = cam.agreement >= projection.GOOD
        out = {"source_id": sid, "camera": cam.public(), "good": good, "applied": False,
               "note": "" if good else "La silueta de la imagen no coincide con ninguna vista de la figura (otra pose u otro encuadre): su color caería fuera de sitio."}
        if preview or not (good or force):
            return out
        rgb, seen = projection.project(fig.mesh, image, character, cam)
        hit = seen > 0.3
        if only_unset:
            hit &= fig.labels == UNSET
        if not hit.any():
            raise NikiasError("invalid", "La imagen no da color a ninguna cara.")
        s = self.settings.get()
        self._push_undo(fig)
        if not project["palette"]:
            project["palette"] = self._palette_entries(pal.reduce(rgb[hit], fig.mesh.areas[hit], colors or s["colors"], s["accent"]))
        table = np.asarray([pal.from_hex(c["hex"]) for c in project["palette"]], np.uint8)
        fresh = fig.labels.copy()
        fresh[hit] = pal.assign(rgb[hit], table)
        fresh = lab.smooth(fresh, fig.mesh, s["smooth"])
        if s["min_patch"] > 0:
            fresh, _ = lab.remove_islands(fresh, fig.mesh, (s["min_patch"] / 100.0 * fig.mesh.diagonal) ** 2 / 4)
        before = fig.labels
        fig.labels = np.where(hit, fresh, before).astype(np.uint8)      # what the picture does not see keeps its colour
        project["method"] = project.get("method") or "projection"
        self.store.save(project)
        self._save_labels(pid, fig)
        area = fig.mesh.areas
        far = np.sqrt(((pal.rgb_to_lab(rgb[hit]) - pal.rgb_to_lab(table)[pal.assign(rgb[hit], table)]) ** 2).sum(1)) > 35
        strange = float(area[hit][far].sum() / area[hit].sum())
        if strange > 0.1:
            out["note"] = "Parte del dibujo tiene colores que no están en la paleta: usa antes los colores de la imagen o añádelos."
        return {**out, "applied": True, "colors_missing_share": round(strange, 4), "seen_share": round(float(area[hit].sum() / area.sum()), 4),
                "changed_share": round(float(area[fig.labels != before].sum() / area.sum()), 4), "can_undo": len(fig.undo)}

    def projection_picture(self, pid: str, sid: str) -> bytes:
        self.store.get(pid)
        f = self.store.dir(pid) / f"src_{sid}_projection.png"
        if not sid.isalnum() or not f.is_file():
            raise NikiasError("not_found", "Esa referencia todavía no se ha encajado con la figura.")
        return f.read_bytes()

    def source_picture(self, pid: str, sid: str) -> bytes:
        self.store.get(pid)
        if not sid.isalnum():
            raise NikiasError("not_found", "No existe esa referencia.")
        f = self.store.dir(pid) / f"src_{sid}.png"
        if not f.is_file():
            raise NikiasError("not_found", "No existe esa referencia.")
        return f.read_bytes()

    def find_sources(self, pid: str, query: str = "", limit: int = 40) -> dict[str, Any]:
        """Files in the reference folders whose name looks like the figure's (or contains ``query``)."""
        project = self.store.get(pid)
        with self._lock:
            index = self._reference_index
        if index is None:
            index = []
            for root in self.settings["reference_dirs"]:
                if not Path(root).is_dir():
                    continue
                for dirpath, dnames, files in os.walk(root):
                    dnames[:] = [x for x in dnames if not x.startswith(".") and x.lower() not in SKIP_DIRS]
                    if len(Path(dirpath).relative_to(root).parts) >= 7:
                        dnames[:] = []
                    for f in files:
                        if f.lower().endswith(MODEL_EXTS + IMAGE_EXTS):
                            index.append((f.lower(), str(Path(dirpath) / f)))
                    if len(index) > 200_000:
                        break
            with self._lock:
                self._reference_index = index
        want = (query or project["name"]).lower().strip()
        words = [w for w in want.replace("-", " ").replace("_", " ").split() if len(w) > 1]
        hits = []
        for low, full in index:
            hay = (low + " " + Path(full).parent.name.lower())
            score = (3 if Path(low).stem == want else 0) + sum(1 for w in words if w in hay)
            if score and (score >= min(len(words), 2) or Path(low).stem == want):
                kind = "model" if low.endswith(MODEL_EXTS) else "image"
                hits.append((-(score + (0.5 if kind == "model" else 0)), full, kind))
        hits.sort()
        return {"query": want, "folders": self.settings["reference_dirs"],
                "candidates": [{"path": full, "kind": kind, "name": Path(full).name} for _, full, kind in hits[:limit]]}

    # ------------------------------------------------------------------ colouring
    def start_color(self, pid: str, mode: str = "auto", colors: int = 0, wish: str = "", source_id: str = "", rounds: int = -1,
                    review: bool = False) -> dict[str, Any]:
        project = self.store.get(pid)
        models = [s for s in project["sources"] if s["kind"] == "model"]
        if mode == "auto":
            mode = "model" if any(s.get("good") for s in models) else "ai"
        if mode == "model" and not models:
            raise NikiasError("invalid", "No hay ningún modelo con texturas en el proyecto.", "Añade uno con source_add o usa mode ai.")
        if mode == "ai":
            st = self.llm.status()
            if not st["available"]:
                raise NikiasError("unavailable", "No hay modelo de visión disponible para colorear con IA.", st.get("reason", ""))
        return self._enqueue("color", pid, {"mode": mode, "colors": int(colors or 0), "wish": wish.strip(), "source_id": source_id,
                                             "rounds": int(rounds), "review": bool(review)})

    def _color_apart(self, pid: str, say, params: dict[str, Any]) -> dict[str, Any]:
        """Colour a copy of the figure and leave what changes as a proposal: a piece, a colour, each to keep or discard."""
        from . import branch
        on = branch.Branch(self, pid)
        before = branch.document(on, pid, self.store.dir(pid) / "paints")
        out = on._color_from_model(pid, say, params) if params["mode"] == "model" else director.run(on, pid, say, params)
        say("comparando con lo que había", 0.98)
        changes = branch.differences(self, on, before)
        branch.sync_sources(self, on)
        if not changes:
            return {**out, "proposal": None, "changes": 0}
        uri = family_related.project_uri(pid)
        waiting = [row for row in self.proposals.list(uri=uri, status="open")["proposals"] if not row["counts"]["total"]]
        row = waiting[0] if waiting else self.proposals.open(uri, params.get("wish") or "Colorear con las referencias", agent="Nikias")
        self.proposals.add(row["id"], changes)
        pieces = sum(1 for c in changes if c["path"].startswith("regions/"))
        self.proposals.ready(row["id"], f"{pieces} {'pieza' if pieces == 1 else 'piezas'} y {len(on.store.get(pid)['palette'])} colores")
        return {**out, "proposal": row["id"], "changes": len(changes)}

    def color_now(self, pid: str, say, *, colors: int = 0, wish: str = "") -> dict[str, Any]:
        """Colour a project inside the job that is running (a figure of a batch)."""
        project = self.store.get(pid)
        if any(s["kind"] == "model" and s.get("good") for s in project["sources"]):
            return self._color_from_model(pid, say, {"colors": int(colors or 0), "source_id": ""})
        st = self.llm.status()
        if not st["available"]:
            raise NikiasError("unavailable", "No hay modelo de visión disponible para colorear con IA.", st.get("reason", ""))
        return director.run(self, pid, say, {"mode": "ai", "colors": int(colors or 0), "wish": wish, "source_id": "", "rounds": -1})

    def enqueue_batch(self, kind: str, params: dict[str, Any], before=None) -> dict[str, Any]:
        """Queue one step of a batch. Its project is not known until the worker opens the figure."""
        with self._worker_ready:
            job = self._new_job(kind, "", params)
            if before is not None:
                before(job)
            if self.config.background and self._worker is not None:
                self._queue.append(job["id"])
                self._worker_ready.notify()
                return job
        self._execute(job)
        return job

    def review_picture(self, pid: str, size: int = 420) -> bytes:
        """Four sides of the coloured figure in one small picture, kept until the colouring changes."""
        d = self.store.dir(pid)
        project = self.store.get(pid)
        stamp = (d / "labels.npy").stat().st_mtime_ns if (d / "labels.npy").is_file() else 0
        key = hashlib.sha256(json.dumps([stamp, [c["hex"] for c in project["palette"]], size]).encode()).hexdigest()[:24]
        cache = d / "review.jpg"
        note = d / "review.key"
        if cache.is_file() and note.is_file() and note.read_text(encoding="utf-8") == key:
            return cache.read_bytes()
        from PIL import Image
        sheet = Image.open(io.BytesIO(self.look(pid, "color", size=size, views=["front", "left", "back", "right"])))
        sheet.convert("RGB").save(cache, "JPEG", quality=88)
        note.write_text(key, encoding="utf-8")
        return cache.read_bytes()

    def model_samples(self, pid: str, sid: str) -> tuple[np.ndarray, np.ndarray]:
        f = self.store.dir(pid) / f"src_{sid}.npz"
        if not f.is_file():
            raise NikiasError("not_found", "Faltan los datos de ese modelo; vuelve a añadirlo.")
        with np.load(f) as z:
            return z["points"].astype(np.float64), z["rgb"]

    def _color_from_model(self, pid: str, say, params: dict[str, Any]) -> dict[str, Any]:
        project = self.store.get(pid)
        fig = self._figure(pid)
        models = [s for s in project["sources"] if s["kind"] == "model"]
        src = next((s for s in models if s["id"] == params.get("source_id")), None) or min(models, key=lambda s: s["fit"])
        say("pasando el color del modelo a la figura", 0.15)
        pts, rgb = self.model_samples(pid, src["id"])
        face_rgb, gap = source.transfer(fig.mesh, pts, rgb)
        fig.rgb = face_rgb
        self._save_rgb(pid, face_rgb)
        say("eligiendo los colores de impresión", 0.6)
        s = self.settings.get()
        suggestion = pal.suggest_count(face_rgb, fig.mesh.areas, 2, 8, s["accent"])
        k = int(params.get("colors") or s["colors"])
        colors = pal.reduce(face_rgb, fig.mesh.areas, k, s["accent"])
        self._push_undo(fig)
        fig.labels = pal.assign(face_rgb, colors)
        say("limpiando bordes e islas", 0.8)
        cleaned = self._clean(fig, s["min_patch"], s["smooth"])
        coverage = pal.reference_coverage(rgb, colors, fig.labels, fig.mesh.areas, s["accent"])
        project = self.store.get(pid)
        project["palette"] = self._palette_entries(colors)
        project["method"] = "model"
        project["transfer"] = {"source": src["id"], "fit": src["fit"], "good": bool(src.get("good")), "suggested_colors": suggestion["count"],
                               "errors": suggestion["errors"], "far_share": round(float((gap > fig.mesh.diagonal * 0.03).mean()), 4),
                               "reference_colors": coverage, **cleaned}
        self.store.save(project)
        self._save_labels(pid, fig)
        return {"method": "model", "source": src["name"], "fit": src["fit"], "trusted": bool(src.get("good")), "colors": len(colors),
                "suggested_colors": suggestion["count"], "reference_colors": coverage, **cleaned}

    def _palette_entries(self, colors) -> list[dict[str, Any]]:
        return [{"hex": pal.to_hex(rgb), "name": pal.name_of(rgb)} for rgb in np.asarray(colors).reshape(-1, 3)]

    def _clean(self, fig: Figure, min_patch: float, smooth: int) -> dict[str, Any]:
        """``min_patch`` is a share of the figure's own size (% of its diagonal): the result is the same at any scale."""
        fig.labels = lab.smooth(fig.labels, fig.mesh, smooth)
        removed = 0
        if min_patch > 0:
            fig.labels, removed = lab.remove_islands(fig.labels, fig.mesh, (float(min_patch) / 100.0 * fig.mesh.diagonal) ** 2)
        return {"islands_removed": removed}

    def clean(self, pid: str, min_patch: Optional[float] = None, smooth: Optional[int] = None, min_detail_mm: Optional[float] = None) -> dict[str, Any]:
        fig = self._figure(pid)
        s = self.settings.get()
        if min_detail_mm is not None:                      # millimetres of the printed figure
            min_patch = 100.0 * float(min_detail_mm) / print_setup.scale(self, self.store.get(pid)) / fig.mesh.diagonal
        self._push_undo(fig)
        out = self._clean(fig, s["min_patch"] if min_patch is None else float(min_patch), s["smooth"] if smooth is None else int(smooth))
        self._save_labels(pid, fig)
        return {**out, "project": self.project(pid)}

    # ------------------------------------------------------------------ palette
    def set_palette(self, pid: str, colors: Optional[list[dict[str, Any]]] = None, count: Optional[int] = None, merge: Optional[list[int]] = None,
                    base: Optional[int] = None) -> dict[str, Any]:
        project = self.store.get(pid)
        fig = self._figure(pid)
        palette = list(project["palette"])
        changed_labels = False
        if colors is not None:
            for k, c in enumerate(colors):
                if c is None:
                    continue
                entry = dict(palette[k]) if k < len(palette) else {"hex": "#808080", "name": ""}
                if c.get("hex"):
                    rgb = pal.from_hex(c["hex"])
                    entry["hex"] = pal.to_hex(rgb)
                    if not c.get("name") and (k >= len(palette) or not palette[k].get("custom_name")):
                        entry["name"] = pal.name_of(rgb)
                if c.get("name"):
                    entry["name"], entry["custom_name"] = str(c["name"]).strip()[:40], True
                if k < len(palette):
                    palette[k] = entry
                else:
                    palette.append(entry)
            if len(palette) > 16:
                raise NikiasError("invalid", "Una figura admite como mucho 16 colores.")
        if merge:
            a, b = int(merge[0]), int(merge[1])
            if a == b or not (0 <= a < len(palette)) or not (0 <= b < len(palette)):
                raise NikiasError("invalid", "merge necesita dos colores distintos de la paleta.")
            self._push_undo(fig)
            fig.labels[fig.labels == b] = a
            above = (fig.labels > b) & (fig.labels != UNSET)
            fig.labels[above] -= 1
            palette.pop(b)
            changed_labels = True
        if base is not None and palette:
            b = int(base)
            if not (0 <= b < len(palette)):
                raise NikiasError("invalid", "Ese color no está en la paleta.")
            if b:
                self._push_undo(fig)
                is0, isb = fig.labels == 0, fig.labels == b
                fig.labels[is0], fig.labels[isb] = b, 0
                palette[0], palette[b] = palette[b], palette[0]
                changed_labels = True
        if count is not None and int(count) != len(palette):
            count = int(count)
            if not (1 <= count <= 16):
                raise NikiasError("invalid", "El número de colores va de 1 a 16.")
            self._push_undo(fig)
            if fig.rgb is not None and project.get("method") == "model":
                cols = pal.reduce(fig.rgb, fig.mesh.areas, count, self.settings["accent"])
                fig.labels = pal.assign(fig.rgb, cols)
                self._clean(fig, self.settings["min_patch"], self.settings["smooth"])
                palette = self._palette_entries(cols)
            else:
                while len(palette) > count:                 # the two colours that look most alike become one
                    labs = pal.rgb_to_lab(np.array([pal.from_hex(c["hex"]) for c in palette]))
                    dist = ((labs[:, None] - labs[None]) ** 2).sum(2) + np.eye(len(palette)) * 1e12
                    a, b = sorted(np.unravel_index(int(dist.argmin()), dist.shape))
                    fig.labels[fig.labels == b] = a
                    above = (fig.labels > b) & (fig.labels != UNSET)
                    fig.labels[above] -= 1
                    palette.pop(int(b))
                spare = [h for h in SPARE_COLORS if all(pal.distance(pal.from_hex(h), pal.from_hex(c["hex"])) > 12 for c in palette)]
                while len(palette) < count:
                    h = spare.pop(0) if spare else "#808080"
                    palette.append({"hex": h, "name": pal.name_of(pal.from_hex(h))})
            changed_labels = True
        project["palette"] = palette
        self.store.save(project)
        if changed_labels:
            self._save_labels(pid, fig)
        return self.project(pid)

    def copy_palette(self, pid: str, source_id: str, match: str = "nearest") -> dict[str, Any]:
        with self._lock:
            project = self.store.get(pid)
            palette = self.store.get(source_id)["palette"]
            if not palette:
                raise NikiasError("invalid", "El proyecto de origen todavía no tiene una paleta.")
            if pid == source_id:
                return self.project(pid)
            return self._apply_palette(project, palette, match)

    def palette_from_image(self, pid: str, sid: str, count: int = 0) -> dict[str, Any]:
        with self._lock:
            project = self.store.get(pid)
            source = next((item for item in project["sources"] if item["id"] == sid), None)
            if source is None or source["kind"] != "image":
                raise NikiasError("not_found", "Elige una imagen de referencia del proyecto.")
            image = render.fit_image(self.source_picture(pid, sid), 360)
            rgb = np.asarray(image).reshape(-1, 3)
            settings = self.settings.get()
            palette = self._palette_entries(pal.reduce(rgb, k=count or settings["colors"], accent=settings["accent"]))
            return self._apply_palette(project, palette, "nearest")

    def apply_colours(self, pid: str, colours: list[dict[str, Any]], match: str = "nearest") -> dict[str, Any]:
        """Use a palette from anywhere (a photo, a brand, another app): what is painted goes to its nearest new colour."""
        palette = []
        for colour in colours:
            hexed = colour.get("value") or colour.get("hex")
            try:
                rgb = pal.from_hex(str(hexed))
            except (ValueError, TypeError):
                raise NikiasError("invalid", f"{hexed!r} no es un color.", "Escríbelo como #rrggbb.") from None
            entry = {"hex": pal.to_hex(rgb), "name": str(colour.get("name") or pal.name_of(rgb)).strip()[:40]}
            if colour.get("name"):
                entry["custom_name"] = True
            if all(entry["hex"] != c["hex"] for c in palette):
                palette.append(entry)
        if not palette:
            raise NikiasError("invalid", "La paleta no trae ningún color.")
        with self._lock:
            return self._apply_palette(self.store.get(pid), palette[:16], match)

    def _apply_palette(self, project: dict[str, Any], palette: list[dict[str, Any]], match: str) -> dict[str, Any]:
        pid, old = project["id"], project["palette"]
        fig = self._figure(pid)
        fig.undo.append((fig.labels.copy(), old, project.get("method", "")))
        if old:
            rgb = np.asarray([pal.from_hex(color["hex"]) for color in old], np.uint8)
            target = np.asarray([pal.from_hex(color["hex"]) for color in palette], np.uint8)
            mapping = pal.assign(rgb, target)
            if match == "position":
                count = min(len(old), len(palette))
                mapping[:count] = np.arange(count, dtype=np.uint8)
            painted = fig.labels != UNSET
            fig.labels[painted] = mapping[fig.labels[painted]]
        project.update(palette=palette, method="manual")
        self._save_labels(pid, fig)
        self.store.save(project)
        return self.project(pid)

    def _version(self, pid: str, version_id: str) -> tuple[dict[str, Any], np.ndarray]:
        if not version_id.isalnum():
            raise NikiasError("not_found", "La versión ya no está disponible.")
        path = self.store.dir(pid) / "versions" / f"{version_id}.npz"
        try:
            with np.load(path) as version:
                return json.loads(version["metadata"].item()), version["labels"]
        except FileNotFoundError:
            raise NikiasError("not_found", "La versión ya no está disponible.") from None

    def versions(self, pid: str) -> list[dict[str, Any]]:
        self.store.get(pid)
        result = []
        for path in (self.store.dir(pid) / "versions").glob("*.npz"):
            with np.load(path) as version:
                result.append(json.loads(version["metadata"].item()))
        return sorted(result, key=lambda version: version["created"], reverse=True)

    def save_version(self, pid: str, name: str) -> dict[str, Any]:
        with self._lock:
            project = self.store.get(pid)
            version_id = self.store.new_id()
            row = {"id": version_id, "name": name.strip() or project["name"], "created": time.time(),
                   "palette": project["palette"]}
            folder = self.store.dir(pid) / "versions"
            folder.mkdir(exist_ok=True)
            with TemporaryDirectory(dir=folder) as temp:
                staged = Path(temp) / f"{version_id}.npz"
                np.savez_compressed(staged, metadata=json.dumps(row), labels=self._figure(pid).labels)
                staged.replace(folder / staged.name)
            return row

    def compare_version(self, pid: str, version_id: str) -> dict[str, Any]:
        row, labels = self._version(pid, version_id)
        project = self.store.get(pid)
        current = self._figure(pid).labels
        palette = project["palette"]
        return {"version": row, "changed_faces": int((current != labels).sum()),
                **bench.score(self._figure(pid).mesh.areas, labels, row["palette"], current, palette),
                "palette_changed": [(c["hex"], c.get("name")) for c in palette] != [(c["hex"], c.get("name")) for c in row["palette"]], "current_palette": palette}

    def restore_version(self, pid: str, version_id: str) -> dict[str, Any]:
        with self._lock:
            row, labels = self._version(pid, version_id)
            project = self.store.get(pid)
            fig = self._figure(pid)
            fig.undo.append((fig.labels.copy(), project["palette"], project.get("method", "")))
            fig.labels = labels
            project.update(palette=row["palette"], method="manual")
            self._save_labels(pid, fig)
            self.store.save(project)
            return self.project(pid)

    # ------------------------------------------------------------------ painting
    @staticmethod
    def _push_undo(fig: Figure) -> None:
        fig.undo.append(fig.labels.copy())

    def paint(self, pid: str, color: int, regions: Optional[list[int]] = None, faces: Optional[list[int]] = None,
              brush: Optional[dict[str, Any]] = None, everything: bool = False, only_unset: bool = False) -> dict[str, Any]:
        project = self.store.get(pid)
        fig = self._figure(pid)
        if not (0 <= int(color) < len(project["palette"])):
            raise NikiasError("invalid", "Ese color no está en la paleta.", "Añádelo antes con palette_set.")
        color = int(color)
        before = fig.labels.copy()
        allowed = (fig.labels == UNSET) if only_unset else None
        if everything:
            fig.labels[:] = np.where(allowed, color, fig.labels) if allowed is not None else color
        if regions:
            sel = np.isin(fig.regions, np.asarray(regions, np.int64))
            if allowed is not None:
                sel &= allowed
            fig.labels[sel] = color
        if faces:
            comp, _ = lab.islands(before, fig.mesh)
            ids = np.asarray([f for f in faces if 0 <= int(f) < len(before)], np.int64)
            sel = np.isin(comp, np.unique(comp[ids])) if len(ids) else np.zeros(len(before), bool)
            fig.labels[sel] = color
        if brush:
            radius = float(brush.get("radius_mm") or 1.0)
            if brush.get("at_print_size"):
                radius /= print_setup.scale(self, project)
            normals = brush.get("normals") or []
            for n, point in enumerate(brush.get("points") or []):
                lab.brush(fig.labels, fig.mesh, point, radius, color, normals[n] if n < len(normals) else brush.get("normal"), allowed)
        changed = int((before != fig.labels).sum())
        if changed:
            fig.undo.append(before)
            self._save_labels(pid, fig)
            if not project.get("method"):
                project["method"] = "manual"
                self.store.save(project)
        return {"changed_faces": changed, "can_undo": len(fig.undo)}

    def undo(self, pid: str) -> dict[str, Any]:
        fig = self._figure(pid)
        if not len(fig.undo):
            raise NikiasError("invalid", "No hay nada que deshacer.")
        fig.labels, palette, method = fig.undo.pop()
        project = self.store.get(pid)
        project.update(palette=palette, method=method)
        self.store.save(project)
        self._save_labels(pid, fig)
        return {"can_undo": len(fig.undo)}

    def pick(self, pid: str, face: int) -> dict[str, Any]:
        fig = self._figure(pid)
        if not (0 <= int(face) < len(fig.labels)):
            raise NikiasError("invalid", "Esa cara no existe.")
        value = int(fig.labels[int(face)])
        return {"region": int(fig.regions[int(face)]), "color": None if value == UNSET else value}

    # ------------------------------------------------------------------ pictures
    def face_colors(self, pid: str, what: str = "color") -> Optional[np.ndarray]:
        project = self.store.get(pid)
        fig = self._figure(pid)
        if what == "clay":
            return None
        if what == "regions":
            return render.region_colors(int(fig.regions.max()) + 1)[fig.regions]
        if what == "model":
            if fig.rgb is None:
                raise NikiasError("invalid", "Todavía no se ha pasado color desde ningún modelo.")
            return fig.rgb
        table = np.full((256, 3), render.UNSET_RGB, np.uint8)
        current = what != "original"
        for k, c in enumerate(project["palette"] if current else project["original_palette"]):
            table[k] = pal.from_hex(c["hex"])
        return table[fig.labels if current else self.original_labels(pid)]

    def look(self, pid: str, what: str = "color", view: str = "iso", yaw: Optional[float] = None, pitch: Optional[float] = None, size: int = 900,
             region: Optional[list[float]] = None, numbers: Optional[bool] = None, views: Optional[list[str]] = None) -> bytes:
        fig = self._figure(pid)
        size = int(np.clip(size, 200, 1600))
        if what == "sources":
            return render.png(self.reference_sheet(pid, size))
        if what not in ("color", "regions", "clay", "model", "compare", "original", "print"):
            raise NikiasError("invalid", "what: color, print, regions, clay, model, compare, original o sources.")
        names = views or [view]
        before = None
        if what in ("compare", "original"):
            project = self.store.get(pid)
            if "original_palette" in project:
                before = self.face_colors(pid, "original")
            elif what == "original":
                raise NikiasError("not_found", "El proyecto no tiene una captura de color de origen.")
        for v in names:
            if v not in render.VIEWS and (yaw is None):
                raise NikiasError("invalid", f"Vista desconocida: {v}.", "Vistas: " + ", ".join(render.VIEWS))
        cull = fig.mesh.stats()["open_edges"] < 0.02 * len(fig.mesh.F)
        if what == "print":                                # the surface as it is exported, with its borders cut
            project = self.store.get(pid)
            surface, labels, _ = print_setup.cut_borders(self, project, fig.mesh, fig.labels)
            table = np.full((256, 3), render.UNSET_RGB, np.uint8)
            for k, c in enumerate(project["palette"]):
                table[k] = pal.from_hex(c["hex"])
            fig = Figure(surface, fig.regions, labels)
        pictures = []
        for v in names:
            y, p = render.VIEWS.get(v, (35, 25))
            y, p = (yaw if yaw is not None else y), (pitch if pitch is not None else p)
            frame = render.rasterize(fig.mesh.P, fig.mesh.F, yaw=y, pitch=p, size=size, region=region, cull=cull)
            if what == "print":
                pictures.append(render.shade(frame, table[fig.labels]))
                continue
            if what == "compare":
                pictures += [render.shade(frame, before), render.shade(frame, self.face_colors(pid, "color"))]
                continue
            img = render.shade(frame, self.face_colors(pid, what), flat=0.35 if what == "regions" else 0.0)
            if what == "regions" and numbers is not False:
                img, _ = render.number_regions(img, frame, fig.regions)
            pictures.append(img)
        return render.png(pictures[0] if len(pictures) == 1 else render.sheet(pictures, columns=2 if len(pictures) > 3 else 0))

    def reference_pictures(self, pid: str, limit: int = 3, size: int = 1100) -> list[bytes]:
        """The references as the vision model gets them: each its own picture, large enough to read small parts, the
        user's own first (they chose them; often the very pose of the figure) and what was looked up on the web last."""
        project = self.store.get(pid)
        d = self.store.dir(pid)
        from PIL import Image
        ranked = sorted(enumerate(project["sources"]), key=lambda t: (bool(t[1].get("web")), t[1]["kind"] != "image", -t[0]))
        out = []
        for _, s in ranked[:limit]:
            f = d / f"src_{s['id']}.png"
            if f.is_file():
                im = Image.open(f).convert("RGB")
                im.thumbnail((size, size), Image.LANCZOS)
                out.append(render.png(im))
        return out

    def reference_sheet(self, pid: str, size: int = 900, limit: int = 6):
        project = self.store.get(pid)
        d = self.store.dir(pid)
        from PIL import Image
        imgs, names = [], []
        for s in project["sources"][:limit]:
            f = d / f"src_{s['id']}.png"
            if f.is_file():
                im = Image.open(f).convert("RGB")
                im.thumbnail((size, size), Image.LANCZOS)
                imgs.append(im)
                names.append(s["name"])
        if not imgs:
            raise NikiasError("invalid", "El proyecto no tiene referencias de color.", "Añade un modelo con texturas o imágenes con source_add.")
        return render.sheet(imgs, names, columns=min(len(imgs), 3))

    # ------------------------------------------------------------------ export
    @staticmethod
    def _brief(report: dict[str, Any], pieces: int = 12) -> dict[str, Any]:
        """The numbers of ``printable.inspect`` without a line for every loose piece (the largest ones only)."""
        out = {k: v for k, v in report.items() if k != "pieces"}
        out["piece_count"] = len(report["pieces"])
        out["pieces"] = report["pieces"][:pieces]
        return out

    @staticmethod
    def _advice(report: dict[str, Any]) -> list[str]:
        """What the check means for printing, in the words of the page."""
        out = []
        if report["open_edges"]:
            out.append(f"La superficie tiene {report['open_edges']} aristas abiertas: hay agujeros y el laminador puede rellenarlos mal.")
        if report["non_manifold_edges"]:
            out.append(f"{report['non_manifold_edges']} aristas unen más de dos caras: no es un sólido limpio.")
        if report["flipped_edges"]:
            out.append(f"{report['flipped_edges']} aristas tienen caras vecinas con la normal al revés.")
        if report["inside_out_pieces"]:
            n = report["inside_out_pieces"]
            out.append("Una pieza tiene las normales hacia dentro." if n == 1 else f"{n} piezas tienen las normales hacia dentro.")
        if report["degenerate_faces"] or report["duplicate_faces"]:
            out.append(f"Hay {report['degenerate_faces']} caras sin área y {report['duplicate_faces']} repetidas.")
        if report["specks"]:
            n = len(report["specks"])
            out.append("Una mota suelta, demasiado pequeña para imprimirse." if n == 1 else f"{n} motas sueltas, demasiado pequeñas para imprimirse.")
        if report["floating_pieces"]:
            n = len(report["floating_pieces"])
            out.append("Una pieza suelta no toca la plataforma: se imprimiría en el aire." if n == 1
                       else f"{n} piezas sueltas no tocan la plataforma: se imprimirían en el aire.")
        return out or ["La superficie es un sólido cerrado y consistente."]

    def print_check(self, pid: str, repair: bool = False) -> dict[str, Any]:
        """Is the figure printable as it is? With ``repair`` also what the automatic repair would leave (nothing is written)."""
        fig = self._figure(pid)
        mesh = fig.mesh
        before = printable.inspect(mesh.P, mesh.F)
        out: dict[str, Any] = {"project_id": pid, "check": self._brief(before), "advice": self._advice(before)}
        if repair:
            P, F, L, actions = printable.repair(mesh.P, mesh.F, np.where(fig.labels == UNSET, 0, fig.labels))
            after = printable.inspect(P, F)
            out.update({"repair": actions, "after": self._brief(after), "advice_after": self._advice(after)})
        return out

    def _solids(self, mesh: meshes.Mesh, labels: np.ndarray, repair: bool, depth: float) -> tuple[list[tuple[int, np.ndarray, np.ndarray]], dict[str, Any]]:
        """The figure as one closed solid per colour, repaired first when asked, and what was found, done and measured."""
        before = printable.inspect(mesh.P, mesh.F)
        P, F, L, actions = (printable.repair(mesh.P, mesh.F, labels) if repair else (mesh.P, mesh.F, labels, {}))
        parts, info = solids.split(P, F, L, depth)
        whole = printable.inspect(P, F)["volume"] if repair else before["volume"]
        check = {"before": self._brief(before, 0), "repair": actions, "core": info["core"] + 1, "depth": round(info["depth"], 4),
                 **print_setup.measure(whole, parts, info, self.settings["min_solid_mm"])}
        return [(int(k), p, f) for k, (p, f) in sorted(parts.items())], check

    def export(self, pid: str, formats: Optional[list[str]] = None, folder: str = "", variants: bool = True, repair: Optional[bool] = None,
               split: bool = False, skin_depth: Optional[float] = None, height_mm: Optional[float] = None,
               smooth_borders: Optional[bool] = None) -> dict[str, Any]:
        project = self.store.get(pid)
        fig = self._figure(pid)
        if not project["palette"]:
            raise NikiasError("invalid", "La figura todavía no tiene colores.", "Colorea con color_start o pinta con paint.")
        original_height = float(fig.mesh.extents[2])
        height_mm = print_setup.height(self, project, height_mm)
        if height_mm is not None and not original_height:
            raise NikiasError("invalid", "La figura no tiene altura sobre el eje Z.")
        scale = height_mm / original_height if height_mm is not None else 1.0
        size_suffix = f" ({height_mm:g} mm)" if height_mm is not None else ""
        formats = [f.lower() for f in (formats or self.settings["export_formats"])]
        bad = [f for f in formats if f not in FORMATS]
        if bad:
            raise NikiasError("invalid", f"Formato desconocido: {bad[0]}.", "Formatos: " + ", ".join(FORMATS) + ".")
        repair = self.settings["repair"] if repair is None else bool(repair)
        depth = float(self.settings["skin_depth"] if skin_depth is None else skin_depth) / 100.0
        src = Path(project["source"]["path"])
        out_dir = Path(folder) if folder else (Path(self.settings["export_dir"]) / project["source"].get("group", "") if self.settings["export_dir"]
                                               else src.parent / "Multicolor")
        if project.get("variant_of") and not folder:
            out_dir = out_dir / "Variants" / pid
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise NikiasError("failed", f"No puedo crear {out_dir}: {exc}") from None
        entries = [{"hex": c["hex"], "name": _name_of(c), "material": "PLA"} for c in project["palette"]]
        unset = int((fig.labels == UNSET).sum())
        files: list[str] = []
        printability: list[dict[str, Any]] = []
        piece_files: list[str] = []
        material_checks: list[dict[str, Any]] = []
        wanted_parts = [f for f in formats if f in (*export_parts.PART_DIALECTS, "parts-stl")]
        loose, loose_failed = print_setup.pieces(project, scale)
        cuts: list[dict[str, Any]] = []
        solid_files: list[dict[str, Any]] = []

        def write(stem: str, mesh: meshes.Mesh, labels: np.ndarray, main: bool = False) -> None:
            stem += size_suffix
            if height_mm is not None:
                mesh = meshes.Mesh(mesh.P * scale, mesh.F, mesh.name)
            unpainted = int((labels == UNSET).sum())
            mesh, labels, info = print_setup.cut_borders(self, project, mesh, labels, smooth_borders)
            if info:
                cuts.append({"name": stem, **info})
                unpainted = 0                              # the cut surface has no unpainted faces left to tell apart
            labels = np.where(labels == UNSET, 0, labels)
            beside = loose if main else []
            for f in formats:
                if f in export.DIALECTS:
                    suffix = {"bambu": "Bambu-Orca", "orca": "OrcaSlicer", "prusa": "Prusa", "color": "color"}[f]
                    path = export.write_3mf(out_dir / f"{stem} {suffix}.3mf", mesh.P, mesh.F, labels, entries, stem, f, pieces=beside)
                    files.append(str(path))
                    material_checks.append(material_check.check(path, f, entries, unpainted, faces=mesh.F, labels=labels, pieces=beside))
                elif f == "obj":
                    files.extend(str(x) for x in export.write_obj(out_dir / f"{stem} color.obj", mesh.P, mesh.F, labels, entries, stem))
                elif f == "stl":
                    files.extend(str(x) for x in export.write_color_stls(out_dir, stem, mesh.P, mesh.F, labels, entries))
            if wanted_parts:
                try:
                    parts, check = self._solids(mesh, labels, repair, depth)
                    suffix = {"parts": "partes", "parts-bambu": "partes Bambu-Orca", "parts-prusa": "partes Prusa"}
                    for f in wanted_parts:
                        if f == "parts-stl":
                            written = print_setup.write_solid_stls(out_dir, stem, parts, entries)
                            solid_files.extend(written)
                            files.extend(w["file"] for w in written)
                            continue
                        path = export_parts.write_parts_3mf(out_dir / f"{stem} {suffix[f]}.3mf", parts, entries, stem, f, pieces=beside)
                        files.append(str(path))
                        material_checks.append(material_check.check(path, f, entries, unpainted, parts=parts, pieces=beside))
                    printability.append({"name": stem, **check})
                except Exception as exc:                      # one figure's solids failing must not lose the other files
                    log.exception("solids of %s", stem)
                    printability.append({"name": stem, "error": str(exc)[:300]})
            if split and main:
                P, F = (printable.repair(mesh.P, mesh.F, labels)[:2] if repair else (mesh.P, mesh.F))
                shell = printable.shells(F.astype(np.int64), len(P))
                big = [s for s in np.unique(shell) if int((shell == s).sum()) >= printable.SPECK_FACES]
                for s in (big if len(big) > 1 else []):
                    piece, pf = printable.compact(P, F[shell == s].astype(np.int64))
                    path = out_dir / f"{stem} pieza {len(piece_files) + 1}.stl"
                    meshes.write_stl(path, piece - np.array([0.0, 0.0, piece[:, 2].min()]), pf)
                    piece_files.append(str(path))

        write(src.stem, fig.mesh, fig.labels, main=True)
        files.extend(piece_files)
        done_variants, failed = [], []
        if variants:
            tree = None
            for v in project["source"].get("variants", []):
                vp = Path(v["path"])
                try:
                    vm = meshes.load_stl(vp)
                except (OSError, ValueError) as exc:
                    failed.append({"name": v["name"], "error": str(exc)[:200]})
                    continue
                tree = tree or cKDTree(fig.mesh.centroids)
                placed = source.register(vm.centroids, fig.mesh)       # a variant is saved turned or moved: lay it over the figure first
                if placed["fit"] > 0.02:
                    failed.append({"name": v["name"], "error": "no coincide con la figura (encaje %.1f %%)" % (100 * placed["fit"])})
                    continue
                dist, idx = tree.query(source.apply(placed["matrix"], vm.centroids), workers=-1)
                vl = fig.labels[idx]
                far = dist > max(fig.mesh.diagonal * 0.01, fig.mesh.mean_edge * 4)      # the cut that makes the variant: new faces
                if far.any():
                    vl = lab.smooth(np.where(far, UNSET, vl).astype(np.uint8), vm, 0)
                    vl = self._fill_unset(vl, vm)
                write(vp.stem, vm, vl)
                done_variants.append({"name": v["name"], "fit": placed["fit"], "new_faces_share": round(float(far.mean()), 4)})
        legend = out_dir / f"{src.stem}{size_suffix} colores.txt"
        lines = [f"{project['name']}", ""]
        for k, c in enumerate(project["palette"]):
            lines.append(f"Color {k + 1}: {_name_of(c)} {c['hex']}")
        legend.write_text("\n".join(lines) + "\n", encoding="utf-8")
        files.append(str(legend))
        record = {"id": uuid.uuid4().hex, "when": time.time(), "folder": str(out_dir), "files": [Path(f).name for f in files],
                  "height_mm": original_height * scale}
        project["exports"] = [record, *project.get("exports", [])[:4]]
        self.store.save(project)
        return {"uri": family_related.export_uri(pid, record), "folder": str(out_dir), "files": files, "variants": done_variants, "variants_failed": failed, "uncolored_faces": unset,
                "printability": printability, "pieces": [Path(f).name for f in piece_files], "material_checks": material_checks,
                "borders": cuts, "solid_stls": solid_files, "loose_parts": [{"name": p.name, "color": p.color + 1, "faces": len(p.F)} for p in loose],
                "loose_parts_failed": loose_failed,
                "size_mm": [round(float(value * scale), 3) for value in fig.mesh.extents],
                "note": "Las caras sin colorear salen con el color 1." if unset else ""}

    def painted_3mf(self, project: dict[str, Any], path: Path, dialect: str = "orca") -> Path:
        """The figure as it would be printed, in one painted 3MF, without leaving a record among the exports."""
        fig = self._figure(project["id"])
        k = print_setup.scale(self, project)
        mesh = meshes.Mesh(fig.mesh.P * k, fig.mesh.F, fig.mesh.name) if k != 1 else fig.mesh
        mesh, labels, _ = print_setup.cut_borders(self, project, mesh, fig.labels)
        loose, _ = print_setup.pieces(project, k)
        entries = [{"hex": c["hex"], "name": _name_of(c), "material": "PLA"} for c in project["palette"]]
        return Path(export.write_3mf(path, mesh.P, mesh.F, np.where(labels == UNSET, 0, labels), entries, project["name"], dialect, pieces=loose))

    @staticmethod
    def _fill_unset(labels: np.ndarray, mesh: meshes.Mesh) -> np.ndarray:
        """Faces without a colour take the one around them, ring by ring."""
        labels = labels.copy()
        N = mesh.neighbours
        for _ in range(2000):
            todo = np.flatnonzero(labels == UNSET)
            if not len(todo):
                break
            nb = N[todo]
            vals = np.where(nb >= 0, labels[np.where(nb >= 0, nb, 0)], UNSET).astype(np.int64)
            vals[vals == UNSET] = -1
            best = vals.max(1)
            got = best >= 0
            if not got.any():
                break
            labels[todo[got]] = best[got].astype(np.uint8)
        labels[labels == UNSET] = 0
        return labels

    # ------------------------------------------------------------------ jobs
    def _job_public(self, job: dict[str, Any]) -> dict[str, Any]:
        return {k: job[k] for k in ("id", "kind", "project_id", "state", "stage", "progress", "error", "created", "finished", "result",
                                    "cancellable", "cancel_requested")}

    def job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise NikiasError("not_found", "No hay ningún trabajo con ese id.")
            return self._job_public(job)

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise NikiasError("not_found", "No hay ningún trabajo con ese id.")
            if job["state"] == "cancelled" or job["cancel_requested"]:
                return self._job_public(job)
            if job["state"] not in ("queued", "running"):
                raise NikiasError("conflict", "Ese trabajo ya ha terminado.")
            job.update(cancel_requested=True, cancellable=False, stage="cancelando")
            if job["state"] == "queued":
                job.update(state="cancelled", stage="cancelado", finished=time.time())
            return self._job_public(job)

    def _new_job(self, kind: str, pid: str, params: Optional[dict[str, Any]]) -> dict[str, Any]:
        job = {"id": uuid.uuid4().hex[:10], "kind": kind, "project_id": pid, "state": "queued", "stage": "en cola", "progress": 0.0,
               "error": "", "created": time.time(), "finished": None, "result": None, "params": params or {}, "cancellable": True,
               "cancel_requested": False}
        self.jobs[job["id"]] = job
        while len(self.jobs) > 60:
            expired = next((k for k, v in self.jobs.items() if v["state"] not in ("queued", "running")), None)
            if expired is None:
                break
            self.jobs.pop(expired)
        return job

    def _enqueue(self, kind: str, pid: str, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        self.store.get(pid)
        with self._worker_ready:
            for j in self.jobs.values():
                if j["project_id"] == pid and j["state"] in ("queued", "running"):
                    raise NikiasError("busy", "Ese proyecto ya tiene un trabajo en marcha.", "Consulta job_status y espera a que acabe.")
            job = self._new_job(kind, pid, params)
            if self.config.background and self._worker is not None:
                self._queue.append(job["id"])
                self._worker_ready.notify()
                return self._job_public(job)
        self._execute(job)
        return self._job_public(job)

    def _run(self) -> None:
        while True:
            with self._worker_ready:
                self._worker_ready.wait_for(lambda: self._queue or not self._worker_enabled)
                if not self._queue:
                    self._worker = None
                    return
                job = self.jobs.get(self._queue.popleft())
            if job is not None:
                self._execute(job)

    def _execute(self, job: dict[str, Any]) -> None:
        with self._lock:
            if job["state"] != "queued":
                return
            job["state"] = "running"

        def say(stage: str, frac: float) -> None:
            with self._lock:
                if job["cancel_requested"]:
                    raise _JobCancelled()
                job["stage"], job["progress"] = stage, round(float(frac), 3)

        try:
            params = job["params"]
            if job["kind"] == "batch_color":
                job["result"] = self.batches.run_item(job, say)
            elif job["kind"] == "batch_export":
                job["result"] = self.batches.run_export(job, say)
            elif params.get("review") and self.proposals is not None:
                job["result"] = self._color_apart(job["project_id"], say, params)
            elif params["mode"] == "model":
                job["result"] = self._color_from_model(job["project_id"], say, params)
            else:
                job["result"] = director.run(self, job["project_id"], say, params)
            job["state"], job["stage"], job["progress"] = "done", "hecho", 1.0
        except _JobCancelled:
            job.update(state="cancelled", stage="cancelado", finished=time.time())
        except NikiasError as exc:
            job["state"], job["error"] = "error", str(exc) + (f" {exc.hint}" if getattr(exc, "hint", "") else "")
        except MemoryError:
            job["state"], job["error"] = "error", "No hay memoria para una figura tan grande."
        except Exception as exc:  # noqa: BLE001
            log.exception("job %s", job["id"])
            job["state"], job["error"] = "error", f"{type(exc).__name__}: {exc}"
        with self._lock:
            job.update(cancellable=False, finished=job["finished"] or time.time())
        if job["kind"].startswith("batch"):
            self.batches.finished(job)
