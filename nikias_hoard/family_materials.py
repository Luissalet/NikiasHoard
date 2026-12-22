"""Coloured figures for the rest of the family (docs/commons/materials.md in the hub)."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from . import print_setup, thumbs
from .config import REPO_ROOT
from .engine import light, mesh as meshes
from .errors import NikiasError
from .hoard_link import fam_materials as fm

if TYPE_CHECKING:
    from .services import Services

_made = threading.Lock()


def revision(svc: "Services", project: dict[str, Any]) -> str:
    """Changes when the colours, the palette or the printed size do; not when a reference is added."""
    try:
        painted = (svc.store.dir(project["id"]) / "labels.npy").stat().st_mtime_ns
    except OSError:
        painted = 0
    said = [painted, project["name"], [[c["hex"], c.get("name")] for c in project["palette"]], project.get("print")]
    return "f-" + hashlib.sha1(json.dumps(said).encode()).hexdigest()[:16]


def _facts(project: dict[str, Any]) -> str:
    colours = len(project["palette"])
    size = " × ".join(f"{v:.0f}" for v in project["mesh"]["size_mm"])
    return f"{colours} colores, {size} mm" if colours else f"Sin colorear, {size} mm"


class Shelf:
    def __init__(self, services: Callable[[], "Services"]):
        self.services = services
        self._rows: dict[str, tuple[int, dict[str, Any]]] = {}

    def _project(self, folder: Path) -> dict[str, Any] | None:
        """What a project says of itself, read again only when its file changes."""
        file = folder / "project.json"
        try:
            when = file.stat().st_mtime_ns
            kept = self._rows.get(folder.name)
            if kept is None or kept[0] != when:
                data = json.loads(file.read_text(encoding="utf-8"))
                kept = (when, {k: data.get(k) for k in ("id", "name", "created", "updated", "palette", "mesh", "print", "source", "private")})
                self._rows[folder.name] = kept
            return kept[1]
        except (OSError, ValueError, AttributeError):
            return None

    def things(self, query: fm.Query) -> list[dict[str, Any]]:
        svc = self.services()
        figures = self._figures(svc, query) if query.wants("figure") and (query.kinds or query.text) else []
        if not query.wants("project"):
            return figures
        root = svc.store.root
        if query.id:
            folders = [root / query.id] if query.id.isalnum() else []
        else:
            folders = [d for d in root.iterdir() if d.is_dir()] if root.is_dir() else []
        out = []
        for folder in folders:
            p = self._project(folder)
            if not p or not p.get("id") or not p.get("mesh"):
                continue
            p = {**p, "palette": p.get("palette") or []}
            group = str((p.get("source") or {}).get("group") or "")
            out.append(fm.thing("project", p["id"], p["name"], updated=p.get("updated"), created=p.get("created"), revision=revision(svc, p),
                                summary=", ".join(filter(None, [group.replace("/", ", "), _facts(p)])), **({} if p["palette"] else {"formats": ["mesh/3mf", "mesh/glb", "mesh/stl", "image/png"]})))
        return out + figures

    @staticmethod
    def _figures(svc: "Services", query: fm.Query) -> list[dict[str, Any]]:
        """The files of the library that nobody has opened yet; the others are already here as projects."""
        words = query.text.lower().split()
        rows = []
        for entry in svc.library()["entries"]:
            ident = entry["uri"].rsplit("/", 1)[-1]
            if ident != query.id if query.id else entry["project_id"]:
                continue
            if words and not all(w in f"{entry['name']} {entry['group']}".lower() for w in words):
                continue
            rows.append(fm.thing("figure", ident, entry["name"], summary=entry["group"].replace("/", ", "), revision=f"{entry['size_mb']}"))
            if len(rows) >= 500:
                break
        return rows

    def _folder(self, svc: "Services", project: dict[str, Any]) -> Path:
        """Where the copies of this revision are kept; those of earlier ones go."""
        import shutil
        root = svc.store.dir(project["id"]) / "material"
        folder = root / revision(svc, project)
        if not folder.is_dir():
            for old in root.iterdir() if root.is_dir() else []:
                shutil.rmtree(old, ignore_errors=True)
            folder.mkdir(parents=True, exist_ok=True)
        return folder

    def _glb(self, svc: "Services", project: dict[str, Any], faces: int = 140_000) -> Path:
        with _made:
            path = self._folder(svc, project) / f"figure-{faces}.glb"
            if not path.is_file():
                fig = svc._figure(project["id"])
                light.write_glb(path, fig.mesh.P * print_setup.scale(svc, project), fig.mesh.F, fig.labels, project["palette"], faces=faces, name=project["name"])
            return path

    def _picture(self, svc: "Services", project: dict[str, Any], size: int) -> Path:
        with _made:
            path = self._folder(svc, project) / f"figure-{size}.png"
            if not path.is_file():
                path.write_bytes(svc.look(project["id"], "color" if project["palette"] else "clay", "iso", size=size))
            return path

    def preview(self, ref: fm.Ref) -> Any:
        svc = self.services()
        if ref.kind == "figure":
            try:
                entry = svc.library_figure(ref.id)
                picture = thumbs.figure(svc, ref.id, 700)
            except NikiasError:
                return None
            return [fm.mesh(entry["path"], image=picture), fm.facts([(("Colección", "Collection"), entry["group"].replace("/", ", ")), (("Archivo", "File"), Path(entry["path"]).name),
                                                 (("Tamaño", "Size"), f"{entry['size_mb']} MB")])]
        try:
            project = svc.project(ref.id)
        except NikiasError:
            return None
        setup = project["print_setup"]
        shares = {c["index"]: c["share"] for c in project["colors"]}
        exports = project.get("exports") or []
        return [
            fm.mesh(self._glb(svc, project), size_mm=setup["size_mm"], image=self._picture(svc, project, 700)),
            *([fm.colors([{"name": f"{c.get('name') or c['hex']}, {shares.get(k, 0) * 100:.0f} %", "value": c["hex"]} for k, c in enumerate(project["palette"])])] if project["palette"] else []),
            fm.facts([(("Medidas", "Size"), " × ".join(f"{v:g}" for v in setup["size_mm"]) + " mm"),
                      (("Pintado", "Painted"), f"{project['colored_share'] * 100:.0f} %"),
                      (("Piezas", "Pieces"), project["regions"]), (("Triángulos", "Triangles"), f"{project['mesh']['faces']:,}".replace(",", ".")),
                      (("Referencias", "References"), len(project["sources"]) or ""), (("Colección", "Collection"), (project["source"].get("group") or "").replace("/", ", ")),
                      (("Exportada en", "Exported to"), exports[0]["folder"] if exports else "")]),
        ]

    def material(self, ref: fm.Ref, type: str) -> Any:
        svc = self.services()
        if ref.kind == "figure":
            try:
                entry = svc.library_figure(ref.id)
                path = thumbs.figure(svc, ref.id, 700) if type == "image/png" else Path(entry["path"])
            except NikiasError:
                return None
            return fm.file(path, type, name=entry["name"] + path.suffix, title=entry["name"])
        try:
            project = svc.store.get(ref.id)
        except NikiasError:
            return None
        name = project["name"]
        if type == "style/json":
            fig = svc._figure(ref.id)
            total = float(fig.mesh.areas.sum()) or 1.0
            colours = [{"name": c.get("name") or c["hex"], "value": c["hex"], "share": round(float(fig.mesh.areas[fig.labels == k].sum()) / total, 4)}
                       for k, c in enumerate(project["palette"])]
            return fm.data({"title": name, "colors": colours}, title=name) if colours else None
        if type == "image/png":
            return fm.file(self._picture(svc, project, 1400), type, name=f"{name}.png", title=name)
        if type == "mesh/glb":
            return fm.file(self._glb(svc, project, 600_000), type, name=f"{name}.glb", title=name)
        folder = self._folder(svc, project)
        if type == "mesh/stl":
            path = folder / "figure.stl"
            with _made:
                if not path.is_file():
                    fig = svc._figure(ref.id)
                    meshes.write_stl(path, fig.mesh.P * print_setup.scale(svc, project), fig.mesh.F)
            return fm.file(path, type, name=f"{name}.stl", title=name)
        if not project["palette"]:                         # nothing to paint yet: the bare surface
            project["palette"] = [{"hex": light.CLAY, "name": "sin pintar"}]
        with _made:
            path = next(iter(folder.glob("*.3mf")), None)
            if path is None:
                path = svc.painted_3mf(project, folder / "figure.3mf")
        return fm.file(path, type, name=f"{name}.3mf", title=name)


def install(app: Any, services: Callable[[], "Services"]) -> fm.Provider:
    shelf = Shelf(services)
    return fm.install_fastapi(app, "nikias", things=shelf.things, preview=shelf.preview, material=shelf.material, manifest=str(REPO_ROOT / "faustus-plugin.json"))

