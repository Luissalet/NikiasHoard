"""A picture taken from a known camera has to bring back that camera and put each colour on its faces."""

import io

import numpy as np
from PIL import Image

from nikias_hoard.engine import projection, render
from nikias_hoard.engine.mesh import Mesh, from_triangles

from . import shapes
from .test_app import call, client, fails  # noqa: F401 - the app fixture


def statue() -> Mesh:
    """The three-ball figure with an arm and a nose, so no two sides look alike."""
    body = shapes.figure(90, 60)
    arm = body.P * [0.75, 0.2, 0.2] + [15, 0, 27]
    nose = body.P * [0.12, 0.4, 0.12] + [0, -9, 41]
    P = np.vstack([body.P, arm, nose])
    F = np.vstack([body.F, body.F + len(body.P), body.F + 2 * len(body.P)])
    return from_triangles(P[F], "statue")


def paint(mesh: Mesh) -> np.ndarray:
    """Colours no fold marks: a slanted band and a spot on the chest."""
    c = mesh.centroids
    h = c[:, 2] + 0.6 * c[:, 0]
    out = np.where(h < 16, 0, np.where(h < 30, 1, 2))
    out[np.linalg.norm(c - np.array([0, -8.5, 30.0]), axis=1) < 4] = 0
    return out.astype(np.uint8)


def photo(mesh: Mesh, labels: np.ndarray, yaw: float, pitch: float, transparent: bool) -> Image.Image:
    frame = render.rasterize(mesh.P, mesh.F, yaw=yaw, pitch=pitch, size=700)
    img = np.asarray(render.shade(frame, shapes.COLORS[labels], flat=1.0)).copy()
    hit = frame.face >= 0
    img[~hit] = (250, 250, 250)
    shifted = np.full((900, 800, 4 if transparent else 3), 250, np.uint8)
    if transparent:
        shifted[..., 3] = 0
        img = np.dstack([img, hit.astype(np.uint8) * 255])
    shifted[120:820, 60:760] = img
    return Image.fromarray(shifted)


def test_the_camera_is_found_and_hidden_drawings_land_on_their_faces():
    mesh = statue()
    labels = paint(mesh)
    for yaw, pitch, transparent in ((35, 12, True), (-70, 25, False)):
        image = photo(mesh, labels, yaw, pitch, transparent)
        character = projection.mask(image)
        cam = projection.fit(mesh, character)
        assert cam.agreement > 0.95, cam
        off = abs((cam.yaw - yaw + 180) % 360 - 180)
        assert off < 6 and abs(cam.pitch - pitch) < 6 and abs(cam.roll) < 4, cam
        rgb, seen = projection.project(mesh, image, character, cam)
        hit = seen > 0.3
        near = np.argmin(((rgb[hit][:, None].astype(int) - shapes.COLORS[None].astype(int)) ** 2).sum(2), 1)
        right = mesh.areas[hit][near == labels[hit]].sum() / mesh.areas[hit].sum()
        assert hit.mean() > 0.2 and right > 0.94, right
        away = mesh.normals @ render.camera(yaw, pitch)[2] < -0.1
        assert not seen[away].any()


def test_projecting_a_reference_paints_what_it_sees_and_keeps_the_rest(client, tmp_path):  # noqa: F811
    from nikias_hoard.engine import mesh as meshes

    mesh = statue()
    meshes.write_stl(client.lib / "Statue.stl", mesh.P, mesh.F)
    pid = call(client, "project_create", source=str(client.lib / "Statue.stl"))["id"]
    svc = client.app.state.services
    fig = svc._figure(pid)
    truth = paint(fig.mesh)
    colors = [{"hex": "#%02x%02x%02x" % tuple(int(x) for x in c)} for c in shapes.COLORS]
    call(client, "palette_set", project_id=pid, colors=colors)
    call(client, "paint", project_id=pid, color=2, everything=True)
    buf = io.BytesIO()
    photo(fig.mesh, truth, 20, 10, True).save(buf, "PNG")
    sid = client.post(f"/api/projects/{pid}/sources/upload?name=arte", content=buf.getvalue()).json()["id"]
    seen = call(client, "source_project", project_id=pid, source_id=sid, preview=True)
    assert seen["good"] and seen["camera"]["agreement"] > 0.94 and not seen["applied"]
    assert client.get(f"/api/projects/{pid}/sources/{sid}/projection.png").content[:4] == b"\x89PNG"
    out = call(client, "source_project", project_id=pid, source_id=sid)
    assert out["applied"] and 0.2 < out["seen_share"] < 0.6
    now = svc._figure(pid)
    facing = now.mesh.normals @ render.camera(20, 10)[2]
    front, back = facing > 0.45, facing < -0.1
    area = now.mesh.areas
    assert area[front & (now.labels == truth)].sum() / area[front].sum() > 0.9
    assert area[back & (now.labels == 2)].sum() / area[back].sum() > 0.97            # the back was not in the picture
    call(client, "paint_undo", project_id=pid)
    assert (svc._figure(pid).labels == 2).all()
    Image.new("RGB", (300, 200), (200, 10, 10)).save(buf := io.BytesIO(), "PNG")       # a picture with no outline
    flat = client.post(f"/api/projects/{pid}/sources/upload?name=liso", content=buf.getvalue()).json()["id"]
    assert fails(client, "source_project", project_id=pid, source_id=flat)["code"] == "invalid"


def test_undo_survives_closing_the_app(client):  # noqa: F811
    from nikias_hoard.services import Services

    pid = call(client, "project_create", source=str(client.lib / "Big.stl"))["id"]
    call(client, "palette_set", project_id=pid, colors=[{"hex": "#111111"}, {"hex": "#eeeeee"}])
    call(client, "paint", project_id=pid, color=0, everything=True)
    call(client, "paint", project_id=pid, color=1, regions=[0])
    svc = client.app.state.services
    painted = svc._figure(pid).labels.copy()
    call(client, "palette_set", project_id=pid, merge=[0, 1])
    later = Services(svc.config)
    assert later.project(pid)["can_undo"] == 3
    later.undo(pid)
    np.testing.assert_array_equal(later._figure(pid).labels, painted)
    assert len(later.project(pid)["palette"]) == 2                                     # the colour the merge took away is back
    assert Services(svc.config).project(pid)["can_undo"] == 2


def test_the_bench_measures_a_colouring_against_one_made_by_hand(client, monkeypatch):  # noqa: F811
    from nikias_hoard import director

    svc = client.app.state.services
    pid = call(client, "project_create", source=str(client.lib / "Amy.stl"))["id"]
    call(client, "palette_set", project_id=pid, colors=[{"hex": "#c81e23"}, {"hex": "#f5d728"}, {"hex": "#235ac8"}])
    fig = svc._figure(pid)
    truth = shapes.ball_of(fig.mesh).astype(np.uint8)
    fig.labels = truth.copy()
    version = call(client, "version_save", project_id=pid, name="A mano")["id"]
    assert call(client, "version_compare", project_id=pid, version_id=version)["match"] == 1.0
    call(client, "bench_set", project_id=pid, version_id=version)
    monkeypatch.setattr(svc.llm, "status", lambda: {"available": True, "model": "ensayo"})

    def color(service, project_id, say, params):                 # the right colours in another order and shade, but the head in the chest's
        service.set_palette(project_id, colors=[{"hex": "#2b62d0"}, {"hex": "#f0d030"}, {"hex": "#c02020"}])
        copy = service._figure(project_id)
        copy.labels = np.array([2, 1, 1], np.uint8)[truth]
        return {}

    monkeypatch.setattr(director, "run", color)
    out = call(client, "bench_run", name="prueba")
    head = fig.mesh.areas[truth == 2].sum() / fig.mesh.areas.sum()
    assert abs(out["match"] - (1 - head)) < 1e-3 and [c["right"] for c in out["items"][0]["colors"]] == [1.0, 1.0, 0.0]
    assert (svc._figure(pid).labels == truth).all()               # the figure itself is not touched
    assert call(client, "bench_list")["runs"][0]["match"] == out["match"]
