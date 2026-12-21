"""Small transparent pictures of figures for the lists, made once and kept in the data folder."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

import numpy as np

from .engine import mesh as meshes, palette as pal, render
from .engine.labels import UNSET
from .errors import NikiasError

if TYPE_CHECKING:
    from .services import Services

_one = threading.Lock()                                    # a long list does not read ten heavy files at once
SIZE = 168


def _draw(P: np.ndarray, F: np.ndarray, rgb: Optional[np.ndarray], path: Path, size: int = SIZE) -> Path:
    from PIL import Image
    big = min(size * 3, 1000)
    frame = render.rasterize(P, F, yaw=-33, pitch=20, size=big, cull=False)     # the side the studio opens on
    picture = render.shade(frame, rgb).convert("RGBA")
    picture.putalpha(Image.fromarray(((frame.face >= 0) * 255).astype(np.uint8)))
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_suffix(".part")
    picture.resize((size, size), Image.LANCZOS).save(staged, "PNG")
    staged.replace(path)
    return path


def _table(palette: list[dict[str, Any]]) -> np.ndarray:
    table = np.full((256, 3), render.UNSET_RGB, np.uint8)
    for k, colour in enumerate(palette[:UNSET]):
        table[k] = pal.from_hex(colour["hex"])
    return table


def project(svc: "Services", pid: str) -> Path:
    row = svc.store.get(pid)
    folder = svc.store.dir(pid)
    try:
        painted = (folder / "labels.npy").stat().st_mtime_ns
    except OSError:
        painted = 0
    stamp = hashlib.sha1(json.dumps([painted, [c["hex"] for c in row["palette"]]]).encode()).hexdigest()[:16]
    path = folder / "thumbs" / f"{stamp}.png"
    if path.is_file():
        return path
    with _one:
        if path.is_file():
            return path
        mesh = meshes.load_npz(folder / "mesh.npz")        # read apart, so a list does not push out the figure being worked on
        labels = np.load(folder / "labels.npy") if painted else np.full(len(mesh.F), UNSET, np.uint8)
        for old in path.parent.glob("*.png") if path.parent.is_dir() else []:
            old.unlink(missing_ok=True)
        return _draw(mesh.P, mesh.F, _table(row["palette"])[labels] if row["palette"] else None, path)


def figure(svc: "Services", figure_id: str, size: int = SIZE) -> Path:
    """A figure of the library that may never have been opened."""
    entry = svc.library_figure(figure_id)
    source = Path(entry["path"])
    try:
        said = source.stat()
    except OSError as exc:
        raise NikiasError("not_found", "Ese archivo ya no está.") from exc
    path = svc.config.data_dir / "thumbs" / f"figure-{figure_id}-{said.st_mtime_ns:x}-{size}.png"
    if path.is_file():
        return path
    with _one:
        if path.is_file():
            return path
        try:
            P, F = meshes.load_soup(source)
        except (OSError, ValueError) as exc:
            raise NikiasError("failed", "No se puede leer ese archivo.") from exc
        for old in path.parent.glob(f"figure-{figure_id}-*-{size}.png") if path.parent.is_dir() else []:
            old.unlink(missing_ok=True)
        return _draw(P, F, None, path, size)
