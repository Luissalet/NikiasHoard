"""Print height, loose pieces in the same file, borders that cut triangles and solids that are measured."""

import numpy as np

from nikias_hoard.engine import mesh as meshes, printable, threemf_read

from .test_app import call, client, fails  # noqa: F401 - the app fixture


def coloured(c):
    pid = call(c, "project_create", source=str(c.lib / "Amy.stl"))["id"]
    call(c, "palette_set", project_id=pid, colors=[{"hex": "#c12e1f", "name": "Rojo"}, {"hex": "#f4ee2a", "name": "Amarillo"}, {"hex": "#1f5fc4", "name": "Azul"}])
    svc = c.app.state.services
    fig = svc._figure(pid)
    h = fig.mesh.centroids[:, 2] + 0.5 * fig.mesh.centroids[:, 0]
    fig.labels = np.where(h < 18, 0, np.where(h < 34, 1, 2)).astype(np.uint8)
    svc._save_labels(pid, fig)
    return pid


def test_loose_pieces_and_height_go_into_every_3mf(client):  # noqa: F811
    pid = coloured(client)
    p = call(client, "print_setup", project_id=pid, height_mm=98, parts=[{"part": "base", "color": 2}])
    assert p["print_setup"]["scale"] == 2.0 and p["print_setup"]["parts"][0]["color"] == 2
    out = call(client, "result_export", project_id=pid, formats=["bambu", "orca", "prusa", "color", "parts", "parts-bambu", "parts-prusa"], variants=False)
    assert [c["problems"] for c in out["material_checks"]] == [[]] * 7
    assert all(c["loose_parts"] == [{"name": "base", "faces": c["loose_parts"][0]["faces"], "expected": 3, "actual": 3}] for c in out["material_checks"])
    assert abs(out["size_mm"][2] - 98) < 0.01
    for path in out["files"][:4]:
        back = threemf_read.read_3mf(path)
        shell = printable.shells(back["F"].astype(np.int64), len(back["P"]))
        assert len(np.unique(shell)) == 2                                             # the figure and its base, apart
        boxes = [back["P"][np.unique(back["F"][shell == s])] for s in range(2)]
        left, right = sorted(boxes, key=lambda b: b[:, 0].min())
        assert left[:, 0].max() < right[:, 0].min() and abs(left[:, 2].min() - right[:, 2].min()) < 1e-3
        assert abs(np.ptp(right[:, 2]) - 98) < 0.05                                   # the piece is scaled with the figure
        assert set(np.unique(back["labels"][shell == shell[-1]])) == {2}
    call(client, "print_setup", project_id=pid, height_mm=0, parts=[{"part": "base", "color": None}])
    assert call(client, "result_export", project_id=pid, formats=["color"], variants=False)["loose_parts"] == []
    assert fails(client, "print_setup", project_id=pid, parts=[{"part": "nose", "color": 0}])["code"] == "not_found"


def test_millimetres_of_the_printed_figure(client):  # noqa: F811
    pid = coloured(client)
    call(client, "print_setup", project_id=pid, height_mm=490)                         # ten times the file
    svc = client.app.state.services
    fig = svc._figure(pid)
    spot = np.linalg.norm(fig.mesh.centroids - np.array([0, -12.0, 12.0]), axis=1) < 1.5
    fig.labels[spot] = 2
    call(client, "clean", project_id=pid, min_detail_mm=5, smooth=0)
    assert (svc._figure(pid).labels[spot] == 2).all()                                  # about 26 mm wide once printed
    call(client, "clean", project_id=pid, min_detail_mm=40, smooth=0)
    assert not (svc._figure(pid).labels[spot] == 2).any()
    small = call(client, "paint", project_id=pid, color=1, brush={"points": [[0, -12.0, 12.0]], "radius_mm": 15, "at_print_size": True})["changed_faces"]
    call(client, "paint_undo", project_id=pid)
    assert small == call(client, "paint", project_id=pid, color=1, brush={"points": [[0, -12.0, 12.0]], "radius_mm": 1.5})["changed_faces"] > 0


def test_solids_are_closed_fill_the_figure_and_say_how_thin_they_are(client):  # noqa: F811
    pid = coloured(client)
    out = call(client, "result_export", project_id=pid, formats=["parts", "parts-stl"], variants=False, skin_depth=3, height_mm=98)
    report = out["printability"][0]
    assert out["borders"][0]["cut_faces"] > 0                                          # the solids take the cut borders
    assert all(s["closed"] for s in report["solids"]) and report["volume_error"] < 1e-4
    skins = [s for s in report["solids"] if s["color"] != report["core"]]
    assert len(skins) == 2 and all(s["thickness_mm"]["typical"] > 3 and 0 <= s["thin_share"] < 0.05 for s in skins)      # thin only at the folds
    assert len(out["solid_stls"]) == 3 and all(s["closed"] for s in out["solid_stls"])
    assert abs(sum(s["volume_mm3"] for s in out["solid_stls"]) / report["figure_mm3"] - 1) < 1e-4
    P = np.vstack([meshes.load_stl(s["file"], preserve_faces=True).P for s in out["solid_stls"]])
    assert abs(np.ptp(P[:, 2]) - 98) < 0.01                                            # they keep their place: together they are the figure


def test_border_cut_can_be_seen_and_switched_off(client):  # noqa: F811
    pid = coloured(client)
    assert client.get(f"/api/projects/{pid}/look.png?what=print&size=300").content[:4] == b"\x89PNG"
    cut = call(client, "result_export", project_id=pid, formats=["bambu"], variants=False)
    plain = call(client, "result_export", project_id=pid, formats=["bambu"], variants=False, smooth_borders=False)
    assert cut["borders"] and not plain["borders"]
    call(client, "settings_set", changes={"borders": "never"})
    assert not call(client, "result_export", project_id=pid, formats=["bambu"], variants=False)["borders"]
    assert fails(client, "settings_set", changes={"borders": "sometimes"})
