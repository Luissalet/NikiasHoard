"""A picture of the character laid over the figure as a slide projector would: find the view of the figure whose outline
is the picture's, then give every face seen from there the colour of the picture at that spot.

``mask`` cuts the character out of its background, ``fit`` looks for the camera (turn, tilt, roll, size and place) that
makes the two outlines agree and ``project`` carries the colours. The agreement is the share both outlines have in
common (1 = the same outline): a picture in another pose agrees badly and says so."""

from __future__ import annotations

import io
from dataclasses import asdict, dataclass
from typing import Optional

import numpy as np
from PIL import Image
from scipy import ndimage

from . import render
from .mesh import Mesh

GRID = 128                  # the outlines are compared at this size
GOOD = 0.86                 # outlines that agree at least this much are the same view of the same pose


@dataclass
class Camera:
    yaw: float
    pitch: float
    roll: float
    size: float             # figure units per picture height
    x: float                # where the middle of the picture falls, in the camera's plane
    y: float
    agreement: float = 0.0

    def public(self) -> dict[str, float]:
        return {k: round(float(v), 4) for k, v in asdict(self).items()}


def mask(image: Image.Image) -> np.ndarray:
    """Where the character is: its transparency, or everything that the colour of the edges does not reach."""
    if image.mode in ("RGBA", "LA", "P"):
        alpha = np.asarray(image.convert("RGBA"))[..., 3]
        if (alpha < 128).mean() > 0.02:
            return _biggest(alpha >= 128)
    rgb = np.asarray(image.convert("RGB")).astype(np.int32)
    edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    ground = np.median(edge, axis=0)
    like = np.abs(rgb - ground).sum(2) < 48
    zones, _ = ndimage.label(like)
    border = np.unique(np.concatenate([zones[0], zones[-1], zones[:, 0], zones[:, -1]]))
    out = ~np.isin(zones, border[border > 0])
    return _biggest(ndimage.binary_opening(out, iterations=1))


def alpha(data: bytes, size: tuple[int, int]) -> Optional[Image.Image]:
    """The outline a cut-out picture carries in its transparency, at ``size``; None when it has none."""
    image = Image.open(io.BytesIO(data))
    if image.mode not in ("RGBA", "LA", "P"):
        return None
    band = image.convert("RGBA").getchannel("A")
    return band.resize(size, Image.BILINEAR) if (np.asarray(band) < 128).mean() > 0.02 else None


def _biggest(m: np.ndarray) -> np.ndarray:
    zones, n = ndimage.label(m, np.ones((3, 3)))
    if n == 0:
        return m
    size = np.bincount(zones.reshape(-1))
    size[0] = 0
    keep = np.flatnonzero(size >= 0.02 * size.max())
    return ndimage.binary_fill_holes(np.isin(zones, keep))


def _axes(yaw: float, pitch: float, roll: float) -> np.ndarray:
    R = render.camera(yaw, pitch)
    a = np.radians(roll)
    return np.stack([np.cos(a) * R[0] + np.sin(a) * R[1], -np.sin(a) * R[0] + np.cos(a) * R[1], R[2]])


def _box(m: np.ndarray) -> tuple[float, float, float, float]:
    rows, cols = np.flatnonzero(m.any(1)), np.flatnonzero(m.any(0))
    return cols[0], cols[-1] + 1, rows[0], rows[-1] + 1


class _Outline:
    """The figure's outline from any camera, from points spread over its surface."""

    def __init__(self, mesh: Mesh, count: int = 60_000):
        rng = np.random.default_rng(5)
        face = rng.choice(len(mesh.F), size=count, p=mesh.areas / mesh.areas.sum())
        r1, r2 = np.sqrt(rng.random(count)), rng.random(count)
        a, b, c = (mesh.P[mesh.F[face, k]] for k in range(3))
        self.points = a * (1 - r1)[:, None] + b * (r1 * (1 - r2))[:, None] + c * (r1 * r2)[:, None]

    def draw(self, cam: Camera, aspect: float, grid: int = GRID) -> np.ndarray:
        q = self.points @ _axes(cam.yaw, cam.pitch, cam.roll)[:2].T
        step = cam.size / grid
        w = max(int(round(grid * aspect)), 1)
        ix = np.floor((q[:, 0] - cam.x) / step + w / 2).astype(np.int64)
        iy = np.floor(grid / 2 - (q[:, 1] - cam.y) / step).astype(np.int64)
        ok = (ix >= 0) & (ix < w) & (iy >= 0) & (iy < grid)
        out = np.zeros((grid, w), bool)
        out[iy[ok], ix[ok]] = True
        outside = 1.0 - float(ok.mean())                    # what falls out of the picture counts against the view
        out = ndimage.binary_fill_holes(ndimage.binary_closing(np.pad(out, 3), np.ones((3, 3), bool), iterations=2))[3:-3, 3:-3]
        self.lost = outside
        return out

    def start(self, yaw: float, pitch: float, roll: float, target: np.ndarray) -> Camera:
        """The camera from that side whose outline has the height and the middle of the picture's."""
        q = self.points @ _axes(yaw, pitch, roll)[:2].T
        lo, hi = q.min(0), q.max(0)
        x0, x1, y0, y1 = _box(target)
        h, w = target.shape
        step = float(np.sqrt(max((hi[0] - lo[0]) * (hi[1] - lo[1]), 1e-12) / max((x1 - x0) * (y1 - y0), 1)))
        mid = 0.5 * (lo + hi)
        return Camera(yaw, pitch, roll, step * h, mid[0] - (0.5 * (x0 + x1) - w / 2) * step, mid[1] + (0.5 * (y0 + y1) - h / 2) * step)


def _agreement(outline: _Outline, cam: Camera, target: np.ndarray) -> float:
    got = outline.draw(cam, target.shape[1] / target.shape[0], target.shape[0])
    both, either = (got & target).sum(), (got | target).sum()
    return float(both / max(either, 1)) * (1.0 - outline.lost)


def fit(mesh: Mesh, character: np.ndarray, *, yaw=None, pitch=None) -> Camera:
    """The camera whose view of the figure has the outline of ``character`` (a mask). With ``yaw`` the search stays
    near that side (a round figure looks the same from everywhere: say where the picture was taken from)."""
    h, w = character.shape
    flat = Image.fromarray((character * 255).astype(np.uint8)).resize((max(int(round(GRID * w / h)), 8), GRID), Image.BILINEAR)
    small = np.asarray(flat) >= 128
    if not small.any():
        raise ValueError("the picture has no outline to follow")
    outline = _Outline(mesh)
    yaws = [float(yaw)] if yaw is not None else [float(y) for y in range(-180, 180, 15)]
    pitches = [float(pitch)] if pitch is not None else [-5.0, 10.0, 25.0, 45.0]
    tries = []
    for y in yaws:
        for p in pitches:
            cam = outline.start(y, p, 0.0, small)
            cam.agreement = _agreement(outline, cam, small)
            tries.append(cam)
    tries.sort(key=lambda c: -c.agreement)
    best = None
    for cam in tries[:4]:
        steps = {"yaw": 8.0, "pitch": 8.0, "roll": 6.0, "size": 0.04 * cam.size, "x": 0.03 * cam.size, "y": 0.03 * cam.size}
        for _ in range(7):                                  # one number at a time, each time with half the step
            for _ in range(2):
                moved = False
                for name, step in steps.items():
                    if name == "yaw" and yaw is not None and abs(cam.yaw + step - yaw) > 20:
                        continue
                    for sign in (1, -1):
                        other = Camera(**{**asdict(cam), name: getattr(cam, name) + sign * step})
                        other.agreement = _agreement(outline, other, small)
                        if other.agreement > cam.agreement + 1e-5:
                            cam, moved = other, True
                            break
                if not moved:
                    break
            steps = {k: v / 2 for k, v in steps.items()}
        if best is None or cam.agreement > best.agreement:
            best = cam
    return best


def project(mesh: Mesh, image: Image.Image, character: np.ndarray, cam: Camera, size: int = 1100) -> tuple[np.ndarray, np.ndarray]:
    """``(rgb, seen)``: the colour the picture gives each face and how squarely it sees it (0 = not seen). Faces hidden
    behind others, turned away or on the very edge of the outline get nothing."""
    h, w = character.shape
    axes = _axes(cam.yaw, cam.pitch, cam.roll)
    Q = mesh.P @ axes.T
    frame = _frame(Q, mesh.F, cam, w / h, size)
    facing = mesh.normals @ axes[2]
    visible = np.zeros(len(mesh.F), bool)
    c = Q[mesh.F].mean(1)
    step = cam.size / size
    ix = np.floor((c[:, 0] - cam.x) / step + frame.shape[1] / 2).astype(np.int64)
    iy = np.floor(size / 2 - (c[:, 1] - cam.y) / step).astype(np.int64)
    ok = (ix >= 0) & (ix < frame.shape[1]) & (iy >= 0) & (iy < size) & (facing > 0.12)
    idx = np.flatnonzero(ok)
    depth = frame[iy[idx], ix[idx]]
    visible[idx] = c[idx, 2] >= depth - 4.0 * step / np.maximum(facing[idx], 0.12) - 1e-9
    inside = ndimage.binary_erosion(character, iterations=max(int(round(h / 250)), 1))
    px = np.clip(((c[:, 0] - cam.x) / cam.size * h + w / 2).astype(np.int64), 0, w - 1)
    py = np.clip((h / 2 - (c[:, 1] - cam.y) / cam.size * h).astype(np.int64), 0, h - 1)
    seen = np.where(visible & inside[py, px], facing, 0.0)
    soft = np.asarray(image.convert("RGB"))
    return soft[py, px], seen


def _frame(Q: np.ndarray, F: np.ndarray, cam: Camera, aspect: float, size: int) -> np.ndarray:
    """The nearest depth at each pixel of the camera's picture."""
    step = cam.size / size
    w = max(int(round(size * aspect)), 1)
    a, b, c = Q[F[:, 0]], Q[F[:, 1]], Q[F[:, 2]]
    area = 0.5 * np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]))
    count = np.clip(np.ceil(area / (step * step) * 3).astype(np.int64), 1, 400_000)
    if count.sum() > 20_000_000:
        count = np.maximum((count * (20_000_000 / count.sum())).astype(np.int64), 1)
    owner = np.repeat(np.arange(len(F)), count)
    rng = np.random.default_rng(3)
    r1, r2 = np.sqrt(rng.random(len(owner), dtype=np.float32)), rng.random(len(owner), dtype=np.float32)
    q = a[owner] * (1 - r1)[:, None] + b[owner] * (r1 * (1 - r2))[:, None] + c[owner] * (r1 * r2)[:, None]
    ix = np.floor((q[:, 0] - cam.x) / step + w / 2).astype(np.int64)
    iy = np.floor(size / 2 - (q[:, 1] - cam.y) / step).astype(np.int64)
    ok = (ix >= 0) & (ix < w) & (iy >= 0) & (iy < size)
    depth = np.full(size * w, -np.inf)
    np.maximum.at(depth, iy[ok] * w + ix[ok], q[ok, 2])
    return depth.reshape(size, w)


def overlay(mesh: Mesh, image: Image.Image, character: np.ndarray, cam: Camera, size: int = 620) -> Image.Image:
    """The picture with the figure's outline drawn on it, to see whether the camera is the right one."""
    h, w = character.shape
    shown = image.convert("RGB").resize((max(int(round(size * w / h)), 1), size), Image.LANCZOS)
    got = _Outline(mesh).draw(cam, w / h, 256)
    big = np.asarray(Image.fromarray((got * 255).astype(np.uint8)).resize(shown.size, Image.BILINEAR)) >= 128
    line = ndimage.binary_dilation(big, iterations=2) & ~ndimage.binary_erosion(big, iterations=1)
    px = np.asarray(shown).copy()
    px[~big] = (px[~big] * 0.55).astype(np.uint8)
    px[line] = (255, 90, 200)
    return Image.fromarray(px)
