"""Borders that cut triangles: the surface stays the same, the line stops being a saw and only faces next to it change."""

import numpy as np

from nikias_hoard.engine import borders, export, printable, threemf_read
from nikias_hoard.engine.mesh import Mesh

from . import shapes


def slanted(mesh):
    """A band that crosses the figure at a slant plus a third colour: borders that follow no line of the mesh."""
    c = mesh.centroids
    h = c[:, 2] + 0.6 * c[:, 0]
    return np.where(h < 14, 0, np.where(h < 31, 1, 2)).astype(np.uint8)


def test_the_line_is_evened_and_the_surface_does_not_move(tmp_path):
    mesh = shapes.figure(90, 60)
    labels = slanted(mesh)
    P, F, L, info = borders.cut(mesh.P, mesh.F, labels, 3)
    out = Mesh(P, F)
    assert info["cut_faces"] > 100 and info["faces_after"] == len(F) == len(L)
    assert abs(out.areas.sum() / mesh.areas.sum() - 1) < 1e-9                         # same surface
    before, after = printable.inspect(mesh.P, mesh.F), printable.inspect(P, F)
    assert before["watertight"] and after["watertight"] and after["degenerate_faces"] == 0
    assert abs(after["volume"] / before["volume"] - 1) < 1e-6
    assert borders.roughness(P, F, L) < 0.45 * borders.roughness(mesh.P, mesh.F, labels)
    for k in range(3):                                                                # no colour wins or loses ground
        assert abs(out.areas[L == k].sum() / mesh.areas[labels == k].sum() - 1) < 0.02
    far = np.abs(mesh.centroids[:, 2] + 0.6 * mesh.centroids[:, 0] - 22.5) < 4         # the middle of the band is as it was
    kept = {tuple(f): int(k) for f, k in zip(F.tolist(), L.tolist())}
    assert all(kept.get(tuple(f)) == 1 for f in mesh.F[far].tolist())
    palette = [{"hex": h, "name": h} for h in ("#c12e1f", "#f4ee2a", "#1f5fc4")]
    path = export.write_3mf(tmp_path / "x.3mf", P, F, L, palette, "x", "bambu")
    back = threemf_read.read_3mf(path)
    np.testing.assert_array_equal(back["labels"], L)
    np.testing.assert_array_equal(back["F"], F)


def test_a_small_patch_survives_and_a_plain_figure_is_untouched():
    mesh = shapes.figure(90, 60)
    labels = np.zeros(len(mesh.F), np.uint8)
    eye = np.linalg.norm(mesh.centroids - np.array([0, -9.0, 30.0]), axis=1) < 1.6
    labels[eye] = 1
    P, F, L, _ = borders.cut(mesh.P, mesh.F, labels, 4)
    area = Mesh(P, F).areas[L == 1].sum()
    assert 0.7 < area / mesh.areas[eye].sum() < 1.3
    P, F, L, info = borders.cut(mesh.P, mesh.F, np.zeros(len(mesh.F), np.uint8), 4)
    assert info["cut_faces"] == 0 and len(F) == len(mesh.F)


def test_three_colours_that_meet_at_a_point_stay_closed():
    mesh = shapes.figure(60, 48)
    c = mesh.centroids
    labels = np.where(c[:, 2] > 12, np.where(c[:, 0] > 0, 1, 2), 0).astype(np.uint8)
    P, F, L, _ = borders.cut(mesh.P, mesh.F, labels, 3)
    assert printable.inspect(P, F)["watertight"]
    assert set(np.unique(L)) == {0, 1, 2}
