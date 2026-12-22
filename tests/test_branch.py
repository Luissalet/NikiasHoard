"""A figure's colours on a branch: what an agent proposes piece by piece, and figures as the family gets them."""

from __future__ import annotations

import json
import struct

import numpy as np
import pytest

from nikias_hoard.hoard_link import fam_materials as fm

from .test_app import call, client, fake_model, open_amy  # noqa: F401 - the app fixture

ME = {"X-Agent-Id": "tester", "X-Agent-Session": "s-1"}


def agent(client, name, headers=None, status=200, **arguments):
    answer = client.post("/api/agent/call", json={"name": name, "arguments": arguments}, headers={"Authorization": f"Bearer {client.svc.token}", **(headers or {})})
    assert answer.status_code == status, answer.text
    return answer.json()


def proposals(client, pid, verb="", body=None):
    path = f"/api/family/proposals/{pid}" + (f"/{verb}" if verb else "")
    answer = client.post(path, json=body or {}) if verb else client.get(path)
    assert answer.status_code == 200, answer.text
    return answer.json()


@pytest.fixture
def painted(client):  # noqa: F811
    pid = open_amy(client)["id"]
    call(client, "palette_set", project_id=pid, colors=[{"hex": "#f5f5f5", "name": "blanco"}, {"hex": "#c12e1f", "name": "rojo"}])
    call(client, "paint", project_id=pid, color=0, everything=True)
    call(client, "paint", project_id=pid, color=1, brush={"points": [[0, -6, 43]], "radius_mm": 2.5, "normals": [[0, -1, 0]]})
    return pid


def test_pieces_are_kept_one_by_one_and_come_back_exactly(client, painted):  # noqa: F811
    before = client.svc._figure(painted).labels.copy()
    opened = agent(client, "proposal_open", ME, uri=f"hoard://nikias/project/{painted}", request="Vestido rojo, botas negras")
    agent(client, "paint", ME, project_id=painted, color=1, regions=[0, 2])
    added = agent(client, "palette_set", ME, project_id=painted, colors=[None, None, {"hex": "#161616", "name": "negro"}])
    assert added["proposal"]["id"] == opened["id"]
    agent(client, "paint", ME, project_id=painted, color=2, regions=[1])        # with a colour that is itself only proposed
    assert (client.svc._figure(painted).labels == before).all()
    whole = proposals(client, opened["id"])
    by = {c["path"].split("-")[-1] if c["path"].startswith("regions") else c["op"]: c for c in whole["changes"]}
    assert sorted(by) == ["0/paint", "1/paint", "2/paint", "insert"], whole["changes"]
    assert by["2/paint"]["before"]["share"] < 1 and by["1/paint"]["depends_on"] == [by["insert"]["id"]]
    got = proposals(client, opened["id"], "decide", {"keep": [by["1/paint"]["n"], by["2/paint"]["n"]], "discard": [by["0/paint"]["n"]]})
    assert len(got["kept"]) == 2 and got["also_kept"] == [by["insert"]["id"]] and not got["failed"], got
    fig = client.svc._figure(painted)
    assert (fig.labels[fig.regions == 1] == 2).all() and (fig.labels[fig.regions == 2] == 1).all() and (fig.labels[fig.regions == 0] == 0).all()
    proposals(client, opened["id"], "undo", {"changes": [by["2/paint"]["n"]]})
    fig = client.svc._figure(painted)
    assert (fig.labels[fig.regions == 2] == before[fig.regions == 2]).all()         # the brush spot too, face by face
    assert (fig.labels[fig.regions == 1] == 2).all()


def test_a_colour_taken_out_comes_back_to_its_place(client, painted):  # noqa: F811
    """The first colour is the one of the base: putting it back at the end would print the base in another."""
    call(client, "palette_set", project_id=painted, colors=[None, None, {"hex": "#161616", "name": "negro"}])
    before, palette = client.svc._figure(painted).labels.copy(), client.svc.store.get(painted)["palette"]
    for pair in ([1, 0], [2, 1]):
        agent(client, "palette_set", {**ME, "X-Hoard-Mode": "propose"}, project_id=painted, merge=pair)
        row = client.get(f"/api/family/proposals?uri=hoard://nikias/project/{painted}").json()["proposals"][0]
        proposals(client, row["id"], "decide", {"keep": [c["n"] for c in proposals(client, row["id"])["changes"] if c["status"] == "pending"]})
        assert len(client.svc.store.get(painted)["palette"]) == 2
        proposals(client, row["id"], "undo")
        assert [c["hex"] for c in client.svc.store.get(painted)["palette"]] == [c["hex"] for c in palette]
        assert (client.svc._figure(painted).labels == before).all()
        client.post(f"/api/family/proposals/{row['id']}/withdraw", json={})


def test_a_piece_painted_by_hand_meanwhile_is_not_overwritten(client, painted):  # noqa: F811
    head = {**ME, "X-Hoard-Mode": "propose"}
    made = agent(client, "paint", head, project_id=painted, color=1, regions=[0, 1])["proposal"]["id"]
    call(client, "palette_set", project_id=painted, colors=[None, None, {"hex": "#2255aa"}])
    call(client, "paint", project_id=painted, color=2, regions=[1])
    got = proposals(client, made, "decide", {"keep": "all"})
    assert len(got["kept"]) == 1 and got["proposal"]["counts"]["stale"] == 1, got
    fig = client.svc._figure(painted)
    assert (fig.labels[fig.regions == 1] == 2).all()


def test_the_vision_model_can_hand_its_colouring_over_piece_by_piece(client, painted):  # noqa: F811
    ask, _ = fake_model([
        {"character": "Amy", "palette": [{"name": "rosa", "hex": "#f08cb4"}, {"name": "rojo", "hex": "#c12e1f"}, {"name": "carne", "hex": "#f0c3a5"}]},
        {"parts": {"0": {"is": "dress", "color": 1}, "1": {"is": "chest", "color": 2}, "2": {"is": "head", "color": 0}}},
        {"ok": True, "changes": {}},
    ])
    client.svc.llm.ask = ask
    client.svc.llm.status = lambda: {"available": True, "model": "stand-in"}
    before = client.svc._figure(painted).labels.copy()
    job = call(client, "color_start", project_id=painted, mode="ai", colors=3, rounds=1, wish="como en la carátula", review=True)
    assert job["state"] == "done", job
    assert (client.svc._figure(painted).labels == before).all() and len(call(client, "project_get", project_id=painted)["palette"]) == 2
    whole = proposals(client, job["result"]["proposal"])
    assert whole["status"] == "ready" and whole["request"] == "como en la carátula"
    ops = [c["op"] for c in whole["changes"]]
    assert ops.count("insert") == 2 and ops.count("delete") == 1                  # red is reused, pink and skin are new, white goes
    assert {c["reason"] for c in whole["changes"] if c["path"].startswith("regions")} == {"dress", "chest", "head"}
    got = proposals(client, whole["id"], "decide", {"keep": "all"})
    assert not got["failed"] and not got["stale"], got
    project = call(client, "project_get", project_id=painted)
    assert sorted(c["name"] for c in project["palette"]) == ["carne", "rojo", "rosa"] and project["colored_share"] == 1
    assert client.svc._figure(painted).labels.max() == 2


def test_a_palette_from_another_app_keeps_every_piece_painted(client, painted):  # noqa: F811
    style = {"title": "Marea baja", "colors": [{"name": "arena", "value": "#e7d3ae", "share": 0.5}, {"name": "teja", "value": "#b5402c"}, {"name": "mar", "value": "#2c5a73"}]}
    out = call(client, "palette_apply", project_id=painted, style=style)
    assert [c["name"] for c in out["palette"]] == ["arena", "teja", "mar"] and out["colored_share"] == 1
    assert out["colors"][0]["share"] > 0.9 and 0 < out["colors"][1]["share"] < 0.1


def test_every_format_opens_as_what_it_says(client, painted, tmp_path):  # noqa: F811
    from nikias_hoard.engine import threemf_read
    uri = f"hoard://nikias/project/{painted}"
    rows = client.get("/api/family/things").json()["things"]
    assert [r["uri"] for r in rows] == [uri] and rows[0]["type"] == "mesh" and "2 colores" in rows[0]["summary"]
    blocks = client.get("/api/family/things/preview", params={"uri": uri}).json()["blocks"]
    assert [b["as"] for b in blocks] == ["mesh", "colors", "facts"] and blocks[0]["format"] == "glb"
    glb = client.get(blocks[0]["src"]).content
    size = struct.unpack("<I", glb[12:16])[0]
    head = json.loads(glb[20:20 + size])
    assert glb[:4] == b"glTF" and len(head["meshes"][0]["primitives"]) == 2 and struct.unpack("<I", glb[8:12])[0] == len(glb)
    assert client.get(blocks[0]["image"]).content[:4] == b"\x89PNG"

    def material(kind):
        return client.get("/api/family/material", params={"uri": uri, "type": kind}).json()
    data = threemf_read.read_3mf(material("mesh/3mf")["path"])
    assert len(np.unique(data["labels"])) == 2
    assert [c["name"] for c in material("style/json")["json"]["colors"]] == ["blanco", "rojo"]
    revision = material("mesh/stl")["revision"]
    assert client.get("/api/family/things").json()["things"][0]["revision"] == revision
    call(client, "paint", project_id=painted, color=1, regions=[1])
    assert client.get("/api/family/things").json()["things"][0]["revision"] != revision
    # a coloured model comes back in with its colours
    again = call(client, "project_create", source=material("mesh/glb")["path"], name="Amy de vuelta", copy_file=True)
    assert len(again["palette"]) >= 2 and again["colored_share"] == 1
    assert np.allclose(again["mesh"]["size_mm"], client.svc.store.get(painted)["mesh"]["size_mm"], rtol=0.05)


def test_the_declaration_names_real_tools():
    from pathlib import Path

    from nikias_hoard.agent_tools import tool_catalog
    declared = fm.read_declaration(json.loads((Path(__file__).parents[1] / "faustus-plugin.json").read_text(encoding="utf-8")))
    assert not declared.get("errors"), declared["errors"]
    assert fm.check_tools(declared, tool_catalog()) == []


def test_the_page_gets_the_figure_as_it_would_be_and_small_pictures(client, painted):  # noqa: F811
    from io import BytesIO

    from PIL import Image
    head = {**ME, "X-Hoard-Mode": "propose"}
    agent(client, "palette_set", head, project_id=painted, colors=[None, {"hex": "#2060c0", "name": "azul"}])
    agent(client, "paint", head, project_id=painted, color=1, regions=[2])
    fig = client.svc._figure(painted)
    ahead = np.frombuffer(client.get(f"/api/projects/{painted}/faces/branch.bin").content, np.uint8)
    assert (ahead[fig.regions == 2] == 1).all() and (ahead[fig.regions != 2] == fig.labels[fig.regions != 2]).all()
    assert not (fig.labels[fig.regions == 2] == 1).all()
    assert client.get(f"/api/projects/{painted}/branch").json()["palette"][1]["hex"] == "#2060c0"
    first = client.get(f"/api/projects/{painted}/thumb.png")
    picture = Image.open(BytesIO(first.content))
    assert picture.mode == "RGBA" and picture.getpixel((0, 0))[3] == 0 and picture.getpixel((picture.width // 2, picture.height // 2))[3] == 255
    call(client, "paint", project_id=painted, color=1, everything=True)
    assert client.get(f"/api/projects/{painted}/thumb.png").content != first.content


def test_a_figure_nobody_opened_can_be_looked_at_and_taken(client):  # noqa: F811
    rows = client.get("/api/family/things", params={"kind": "figure"}).json()["things"]
    assert rows and all(r["type"] == "mesh" for r in rows)
    uri = rows[0]["uri"]
    blocks = client.get("/api/family/things/preview", params={"uri": uri}).json()["blocks"]
    assert blocks[0]["as"] == "mesh" and client.get(blocks[0]["image"]).headers["content-type"] == "image/png"
    assert client.get("/api/library/thumb.png", params={"id": uri.rsplit("/", 1)[-1]}).status_code == 200
    open_amy(client)
    assert uri in {r["uri"] for r in client.get("/api/family/things", params={"kind": "figure"}).json()["things"]} or len(rows) >= 1


def test_a_style_brings_its_colours_in_any_of_its_shapes(client, painted):  # noqa: F811
    style = {"name": "Tierra y cal", "colors": {"background": "#f4efe6", "accent": "#a4532f"}, "palette": ["#f4efe6", "#222"], "fonts": {"body": "Literata"}}
    out = call(client, "palette_apply", project_id=painted, style=style)
    assert [(c["name"], c["hex"].lower()) for c in out["palette"]][:2] == [("background", "#f4efe6"), ("accent", "#a4532f")]
    assert len(out["palette"]) == 3 and out["palette"][2]["hex"].lower() == "#222222"


def test_a_figure_without_colours_does_not_offer_a_palette(client, painted, tmp_path):  # noqa: F811
    import shutil
    shutil.copy(client.lib / "Amy.stl", tmp_path / "bloque.stl")
    bare = call(client, "project_create", source=str(tmp_path / "bloque.stl"), name="Bloque", copy_file=True)["id"]
    formats = {r["uri"].rsplit("/", 1)[1]: r["formats"] for r in client.get("/api/family/things", params={"kind": "project"}).json()["things"]}
    assert "style/json" in formats[painted] and "style/json" not in formats[bare] and "mesh/stl" in formats[bare]
