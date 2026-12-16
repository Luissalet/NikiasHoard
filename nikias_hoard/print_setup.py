"""How a figure is going to be printed: its height, which loose pieces go with it and in which colour, where its colour
borders cut triangles, and what its one-solid-per-colour files measure."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

import numpy as np

from .engine import borders, labels as lab, mesh as meshes, printable
from .engine.loose_parts import Piece
from .errors import NikiasError

if TYPE_CHECKING:
    from .services import Services

COARSE = 0.0035             # faces longer than this share of the figure's size show the saw of their borders


def height(svc: "Services", project: dict[str, Any], asked: Optional[float] = None) -> Optional[float]:
    """The height a figure is printed at: what was asked, the project's own, the setting, or none (the file's size)."""
    return asked or (project.get("print") or {}).get("height_mm") or svc.settings["print_height_mm"] or None


def scale(svc: "Services", project: dict[str, Any], asked: Optional[float] = None) -> float:
    tall = float(project["mesh"]["size_mm"][2])
    wanted = height(svc, project, asked)
    return float(wanted) / tall if wanted and tall else 1.0


def describe(svc: "Services", project: dict[str, Any]) -> dict[str, Any]:
    """The print setup of a project, with every size in millimetres of the printed figure."""
    k = scale(svc, project)
    size = [round(float(x) * k, 2) for x in project["mesh"]["size_mm"]]
    diagonal = float(np.linalg.norm(size))
    chosen = (project.get("print") or {}).get("parts", {})
    return {"height_mm": height(svc, project), "own_height": bool((project.get("print") or {}).get("height_mm")), "scale": round(k, 5), "size_mm": size,
            "diagonal_mm": round(diagonal, 2), "min_patch_mm": round(svc.settings["min_patch"] / 100 * diagonal, 2),
            "parts": [{"name": p["name"], "path": p["path"], "color": chosen.get(p["path"])} for p in project["source"].get("parts", [])]}


def set_up(svc: "Services", pid: str, height_mm: Optional[float], parts: Optional[list[dict[str, Any]]]) -> dict[str, Any]:
    with svc._lock:
        project = svc.store.get(pid)
        setup = dict(project.get("print") or {})
        if height_mm is not None:
            setup["height_mm"] = float(height_mm) or None
        if parts is not None:
            known = project["source"].setdefault("parts", [])
            chosen = dict(setup.get("parts", {}))
            for change in parts:
                wanted = str(change.get("part", "")).strip().strip('"')
                found = next((p for p in known if wanted.lower() in (p["name"].lower(), p["path"].lower())), None)
                if found is None:                           # a piece from anywhere else
                    path = Path(wanted)
                    if path.suffix.lower() != ".stl" or not path.is_file():
                        raise NikiasError("not_found", f"No encuentro la pieza {wanted}.", "Da el nombre de una pieza de la figura o la ruta de un STL.")
                    found = {"name": path.stem, "path": str(path)}
                    known.append(found)
                color = change.get("color")
                if color is None:
                    chosen.pop(found["path"], None)
                elif 0 <= int(color) < len(project["palette"]):
                    chosen[found["path"]] = int(color)
                else:
                    raise NikiasError("invalid", "Ese color no está en la paleta.", "Añádelo antes con palette_set.")
            setup["parts"] = chosen
        project["print"] = setup
        svc.store.save(project)
    return svc.project(pid)


def pieces(project: dict[str, Any], k: float) -> tuple[list[Piece], list[dict[str, str]]]:
    """The loose pieces that were given a colour, at print size, and the ones that could not be read."""
    out, failed = [], []
    chosen = (project.get("print") or {}).get("parts", {})
    for part in project["source"].get("parts", []):
        if part["path"] not in chosen:
            continue
        try:
            mesh = meshes.load_stl(Path(part["path"]))
        except (OSError, ValueError) as exc:
            failed.append({"name": part["name"], "error": str(exc)[:200]})
            continue
        out.append(Piece(part["name"], mesh.P * k, mesh.F, min(chosen[part["path"]], len(project["palette"]) - 1)))
    return out, failed


def cut_borders(svc: "Services", project: dict[str, Any], mesh: meshes.Mesh, labels: np.ndarray, asked: Optional[bool] = None):
    """The surface as it is written: with its colour borders cutting triangles when the mesh is coarse enough to show
    them (setting ``borders``: auto, always, never). Returns ``(mesh, labels, info)``."""
    mode = svc.settings["borders"]
    wanted = asked if asked is not None else mode == "always" or (
        mode == "auto" and project.get("method") != "import" and mesh.mean_edge > COARSE * mesh.diagonal)
    if not wanted:
        return mesh, labels, None
    P, F, L, info = borders.cut(mesh.P, mesh.F, np.where(labels == lab.UNSET, 0, labels), svc.settings["border_rounds"])
    if not info["cut_faces"]:
        return mesh, labels, None
    return meshes.Mesh(P, F, mesh.name), L, info


def measure(figure_volume: float, parts: dict[int, tuple[np.ndarray, np.ndarray]], info: dict[str, Any], thinnest: float) -> dict[str, Any]:
    """What the solids are: closed or not, their volume against the figure's, and how deep each colour goes."""
    rows, total = [], 0.0
    for k, (P, F) in sorted(parts.items()):
        report = printable.inspect(P, F)
        total += report["volume"]
        row = {"color": int(k) + 1, "faces": int(len(F)), "closed": bool(report["watertight"]), "volume_mm3": round(report["volume"], 2),
               "size_mm": [round(float(x), 2) for x in np.ptp(P, axis=0)]}
        depth = info["thickness"].get(k)
        if depth is not None and len(depth[0]):
            deep, area = depth
            order = np.argsort(deep)
            share = np.cumsum(area[order]) / max(float(area.sum()), 1e-30)
            row["thickness_mm"] = {"thinnest": round(float(deep.min()), 3), "typical": round(float(deep[order][min(np.searchsorted(share, 0.5), len(deep) - 1)]), 3)}
            row["thin_share"] = round(float(area[deep < thinnest].sum() / max(float(area.sum()), 1e-30)), 4)
        rows.append(row)
    return {"solids": rows, "volume_mm3": round(total, 2), "figure_mm3": round(figure_volume, 2),
            "volume_error": round(abs(total / figure_volume - 1), 6) if figure_volume else None, "min_thickness_mm": thinnest}


def write_solid_stls(folder: Path, stem: str, parts: list[tuple[int, np.ndarray, np.ndarray]], entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One closed STL per colour, all in the figure's own coordinates so they fit together, each read back and measured."""
    out = []
    for k, P, F in parts:
        safe = "".join(ch if ch.isalnum() else "-" for ch in str(entries[k].get("name") or f"color{k + 1}")).strip("-") or f"color{k + 1}"
        path = folder / f"{stem} sólido {k + 1} {safe}.stl"
        meshes.write_stl(path, P, F)
        back = meshes.load_stl(path, preserve_faces=True)
        report = printable.inspect(back.P, back.F)
        out.append({"file": str(path), "color": k + 1, "closed": bool(report["watertight"]), "volume_mm3": round(report["volume"], 2)})
    return out
