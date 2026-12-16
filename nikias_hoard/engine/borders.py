"""Colour borders that cut triangles.

One colour per face makes every border a saw that follows the mesh. Here each point near a border gets a weight per
colour (how much of the surface around it has that colour, evened out over a few rings), the weights run linearly over
each triangle and the border is the line where two of them are equal. Triangles whose corners belong to different
colours are cut along that line: two or three pieces, the new points on the old edges, so both sides of an edge agree
and the surface keeps its shape, its area and its closed edges. Faces away from a border keep their place and colour."""

from __future__ import annotations

import numpy as np
from scipy import sparse
from scipy.sparse import csgraph

KEEP = 0.12                 # a cut never comes nearer than this share of the edge to one of its ends (no needles)
SMALL_PATCH = 80            # patches with fewer faces hold on to their inner points so the evening out does not eat them


def _vertex_weights(F: np.ndarray, areas: np.ndarray, labels: np.ndarray, n: int, k: int) -> np.ndarray:
    W = np.zeros((n, k))
    for c in range(3):
        np.add.at(W, (F[:, c], labels), areas)
    total = W.sum(1, keepdims=True)
    return W / np.maximum(total, 1e-30)


def _patches(F: np.ndarray, labels: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    m = len(F)
    a, b = F.reshape(-1), F[:, [1, 2, 0]].reshape(-1)
    key = np.minimum(a, b) * n + np.maximum(a, b)
    face = np.repeat(np.arange(m), 3)
    order = np.argsort(key, kind="stable")
    same = key[order][1:] == key[order][:-1]
    i, j = face[order][:-1][same], face[order][1:][same]
    ok = labels[i] == labels[j]
    g = sparse.coo_matrix((np.ones(int(ok.sum()), np.int8), (i[ok], j[ok])), shape=(m, m))
    patch = csgraph.connected_components(g, directed=False)[1]
    return patch, np.bincount(patch)


def cut(P: np.ndarray, F: np.ndarray, labels: np.ndarray, rounds: int = 3) -> tuple[np.ndarray, np.ndarray, np.ndarray, dict]:
    """``(P, F, labels, info)`` with the faces on a border split along the evened line. ``rounds``: rings the line is
    evened over. The points of the figure keep their index; the new ones go after them."""
    P = np.asarray(P, np.float64)
    F = np.asarray(F, np.int64)
    lab = np.asarray(labels).astype(np.int64)
    info = {"faces_before": int(len(F)), "faces_after": int(len(F)), "cut_faces": 0}
    present = np.unique(lab)
    if len(F) == 0 or len(present) < 2 or rounds <= 0:
        return P, F.astype(np.int32), lab.astype(np.uint8), info
    n, k = len(P), len(present)
    local = np.searchsorted(present, lab)
    areas = 0.5 * np.linalg.norm(np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]), axis=1)

    # only the points within reach of a border take part
    lo = np.full(n, k, np.int64)
    hi = np.full(n, -1, np.int64)
    for c in range(3):
        np.minimum.at(lo, F[:, c], local)
        np.maximum.at(hi, F[:, c], local)
    near = lo < hi
    for _ in range(rounds + 1):
        near[np.unique(F[near[F].any(1)])] = True
    band = np.flatnonzero(near[F].any(1))
    pts = np.unique(F[band])
    index = np.full(n, -1, np.int64)
    index[pts] = np.arange(len(pts))
    f = index[F[band]]
    W = _vertex_weights(f, np.maximum(areas[band], 1e-30), local[band], len(pts), k)
    outer = np.zeros(len(pts), bool)                        # points that also touch faces outside the band: one plain colour
    out_faces = np.ones(len(F), bool)
    out_faces[band] = False
    touched = np.zeros(n, bool)
    touched[F[out_faces].reshape(-1)] = True
    outer[touched[pts]] = True

    patch, size = _patches(F, local, n)
    single = np.full(n, -1, np.int64)                       # the patch of a point when all its faces are of one
    pmin, pmax = np.full(n, len(size), np.int64), np.full(n, -1, np.int64)
    for c in range(3):
        np.minimum.at(pmin, F[:, c], patch)
        np.maximum.at(pmax, F[:, c], patch)
    inner = pmin == pmax
    single[inner] = pmin[inner]
    pinned = outer | ((single[pts] >= 0) & (size[np.maximum(single[pts], 0)] < SMALL_PATCH))

    a = np.concatenate([f[:, 0], f[:, 1], f[:, 2]])
    b = np.concatenate([f[:, 1], f[:, 2], f[:, 0]])
    A = sparse.coo_matrix((np.ones(2 * len(a)), (np.concatenate([a, b]), np.concatenate([b, a]))), shape=(len(pts), len(pts))).tocsr()
    A.data[:] = 1.0
    degree = np.maximum(np.asarray(A.sum(1)).reshape(-1), 1.0)
    start = W.copy()
    for _ in range(rounds):
        W = 0.5 * W + 0.5 * (A @ W) / degree[:, None]
        W[pinned] = start[pinned]

    top = np.argmax(W + start * 1e-9, axis=1)               # a tie goes to the colour the point had more of
    corner = top[f]
    mixed = (corner[:, 0] != corner[:, 1]) | (corner[:, 1] != corner[:, 2]) | (corner[:, 2] != corner[:, 0])
    new_local = local.copy()
    new_local[band] = np.where(mixed, local[band], corner[:, 0])
    if not mixed.any():
        return P, F.astype(np.int32), present[new_local].astype(np.uint8), info

    g, gc = f[mixed], corner[mixed]
    u = np.concatenate([g[:, 0], g[:, 1], g[:, 2]])
    v = np.concatenate([g[:, 1], g[:, 2], g[:, 0]])
    swap = u > v
    u, v = np.where(swap, v, u), np.where(swap, u, v)
    crossing = top[u] != top[v]
    key = u * len(pts) + v
    uniq, where = np.unique(key[crossing], return_inverse=True)
    eu, ev = uniq // len(pts), uniq % len(pts)
    cu, cv = top[eu], top[ev]
    row = np.arange(len(eu))
    du = W[eu, cu] - W[eu, cv]                              # how far the first colour leads at each end
    dv = W[ev, cu] - W[ev, cv]
    t = np.clip(du / np.maximum(du - dv, 1e-12), KEEP, 1.0 - KEEP)
    del row
    Q = P[pts[eu]] * (1 - t)[:, None] + P[pts[ev]] * t[:, None]
    mid = np.full(3 * len(g), -1, np.int64)
    mid[crossing] = n + where
    mid = mid.reshape(3, -1).T                              # point on the edge 01, 12, 20 of each cut face
    corners = pts[g]
    faces, colours = [], []
    cut_points = [P, Q]
    extra = n + len(Q)

    distinct = (gc[:, 0] != gc[:, 1]) & (gc[:, 1] != gc[:, 2]) & (gc[:, 2] != gc[:, 0])
    two = ~distinct
    if two.any():                                           # one corner against the other two: a triangle and a quadrilateral
        cc, vv, mm = gc[two], corners[two], mid[two]
        odd = np.where(cc[:, 1] == cc[:, 2], 0, np.where(cc[:, 0] == cc[:, 2], 1, 2))
        r = np.arange(len(odd))
        v0, v1, v2 = vv[r, odd], vv[r, (odd + 1) % 3], vv[r, (odd + 2) % 3]
        e0, e2 = mm[r, odd], mm[r, (odd + 2) % 3]            # on v0-v1 and on v2-v0
        c0, c1 = cc[r, odd], cc[r, (odd + 1) % 3]
        faces += [np.stack([v0, e0, e2], 1), np.stack([e0, v1, v2], 1), np.stack([e0, v2, e2], 1)]
        colours += [c0, c1, c1]
    if distinct.any():                                      # three colours meet: a point inside joins the three cuts
        cc, vv, mm = gc[distinct], corners[distinct], mid[distinct]
        pool = np.vstack(cut_points)
        centre = pool[mm].mean(1)
        cid = extra + np.arange(len(centre))
        cut_points.append(centre)
        for s in range(3):
            faces += [np.stack([vv[:, s], mm[:, s], cid], 1), np.stack([vv[:, s], cid, mm[:, (s + 2) % 3]], 1)]
            colours += [cc[:, s], cc[:, s]]
    whole = np.ones(len(F), bool)
    whole[band[mixed]] = False
    newF = np.concatenate([F[whole], *faces])
    newL = np.concatenate([new_local[whole], *colours])
    info.update(faces_after=int(len(newF)), cut_faces=int(mixed.sum()))
    return np.vstack(cut_points), newF.astype(np.int32), present[newL].astype(np.uint8), info


def roughness(P: np.ndarray, F: np.ndarray, labels: np.ndarray) -> float:
    """How much the borders zigzag: the mean turn, in degrees, between one piece of border and the next."""
    F = np.asarray(F, np.int64)
    n = len(P)
    a, b = F.reshape(-1), F[:, [1, 2, 0]].reshape(-1)
    key = np.minimum(a, b) * n + np.maximum(a, b)
    face = np.repeat(np.arange(len(F)), 3)
    order = np.argsort(key, kind="stable")
    ks, fs = key[order], face[order]
    same = ks[1:] == ks[:-1]
    i, j, e = fs[:-1][same], fs[1:][same], ks[:-1][same]
    line = np.asarray(labels)[i] != np.asarray(labels)[j]
    u, v = e[line] // n, e[line] % n
    ends = np.concatenate([u, v])
    other = np.concatenate([v, u])
    order = np.argsort(ends, kind="stable")
    ends, other = ends[order], other[order]
    first = np.flatnonzero(np.concatenate([[True], ends[1:] != ends[:-1]]))
    count = np.diff(np.append(first, len(ends)))
    first = first[count == 2]
    if not len(first):
        return 0.0
    here = P[ends[first]]
    x, y = P[other[first]] - here, P[other[first + 1]] - here
    cos = np.einsum("ij,ij->i", x, y) / np.maximum(np.linalg.norm(x, axis=1) * np.linalg.norm(y, axis=1), 1e-30)
    return float(180.0 - np.degrees(np.arccos(np.clip(cos, -1, 1))).mean())
