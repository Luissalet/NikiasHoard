"""A light, coloured copy of a figure as a GLB: what a preview or another app needs to show it, one material per colour."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from .palette import from_hex

CLAY = "#b9b4ab"


def simplify(P: np.ndarray, F: np.ndarray, labels: np.ndarray, faces: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vertex clustering: close vertices become one until about ``faces`` triangles are left. Fast, and enough to look at."""
    P, F = np.asarray(P, np.float64), np.asarray(F, np.int64)
    if len(F) <= faces:
        return P, F, labels
    lo, size = P.min(0), float((P.max(0) - P.min(0)).max()) or 1.0
    area = np.linalg.norm(np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]), axis=1).sum() / 2
    cells = float(np.clip(size / max((area / faces) ** 0.5 * 1.4, 1e-12), 24, 1800))
    for _ in range(4):
        grid = np.floor((P - lo) / size * cells).astype(np.int64)
        key = grid[:, 0] + (int(cells) + 2) * (grid[:, 1] + (int(cells) + 2) * grid[:, 2])
        _, group = np.unique(key, return_inverse=True)
        G = group[F]
        keep = (G[:, 0] != G[:, 1]) & (G[:, 1] != G[:, 2]) & (G[:, 0] != G[:, 2])
        if keep.sum() <= faces * 1.25:
            break
        cells *= (faces / keep.sum()) ** 0.5
    G, L = G[keep], labels[keep]
    _, first = np.unique(np.sort(G, axis=1), axis=0, return_index=True)
    G, L = G[first], L[first]
    count = int(group.max()) + 1
    weight = np.bincount(group, minlength=count)
    mean = np.stack([np.bincount(group, P[:, k], count) for k in range(3)], 1) / weight[:, None]
    used, F2 = np.unique(G, return_inverse=True)
    return mean[used], F2.reshape(-1, 3), L


def _linear(hexed: str) -> list[float]:
    c = np.array(from_hex(hexed), float) / 255
    return [round(float(v), 5) for v in np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)] + [1.0]


def write_glb(path: Path, P: np.ndarray, F: np.ndarray, labels: np.ndarray, palette: Sequence[dict[str, Any]], *, faces: int = 140_000, name: str = "") -> Path:
    """``P`` in millimetres with Z up; the file is in metres with Y up, as the format says."""
    P, F, labels = simplify(P, F, np.asarray(labels), faces)
    V = np.stack([P[:, 0], P[:, 2], -P[:, 1]], 1).astype(np.float32) / 1000
    cross = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    N = np.zeros_like(V)
    for k in range(3):
        for axis in range(3):
            N[:, axis] += np.bincount(F[:, k], cross[:, axis], len(V)).astype(np.float32)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-20)
    chunks: list[bytes] = [V.tobytes(), N.astype(np.float32).tobytes()]
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(chunks[0]), "target": 34962},
             {"buffer": 0, "byteOffset": len(chunks[0]), "byteLength": len(chunks[1]), "target": 34962}]
    access: list[dict[str, Any]] = [{"bufferView": 0, "componentType": 5126, "count": len(V), "type": "VEC3", "min": V.min(0).tolist(), "max": V.max(0).tolist()},
                                    {"bufferView": 1, "componentType": 5126, "count": len(V), "type": "VEC3"}]
    materials, primitives = [], []
    at = len(chunks[0]) + len(chunks[1])
    for k in np.unique(labels):
        index = F[labels == k].astype("<u4").reshape(-1).tobytes()
        colour = palette[k] if k < len(palette) else {"hex": CLAY, "name": "sin pintar"}
        views.append({"buffer": 0, "byteOffset": at, "byteLength": len(index), "target": 34963})
        access.append({"bufferView": len(views) - 1, "componentType": 5125, "count": len(index) // 4, "type": "SCALAR"})
        materials.append({"name": str(colour.get("name") or colour["hex"]), "doubleSided": True,
                          "pbrMetallicRoughness": {"baseColorFactor": _linear(colour["hex"]), "metallicFactor": 0, "roughnessFactor": 0.72}})
        primitives.append({"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": len(access) - 1, "material": len(materials) - 1})
        chunks.append(index)
        at += len(index)
    body = b"".join(chunks)
    head = json.dumps({"asset": {"version": "2.0", "generator": "Nikias"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": name}],
                       "meshes": [{"name": name, "primitives": primitives}], "materials": materials, "accessors": access, "bufferViews": views,
                       "buffers": [{"byteLength": len(body)}]}, ensure_ascii=False, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_suffix(".part")
    staged.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(head) + len(body)) + struct.pack("<I4s", len(head), b"JSON") + head
                       + struct.pack("<I4s", len(body), b"BIN\0") + body)
    staged.replace(path)
    return path
