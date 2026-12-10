"""A project's family address: the manifest patterns checked by the Hub's own resolver, the page route that opens a
project by id, and "Related across the family" asking a minimal, scoped question. The memory is a fake (no hub)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from nikias_hoard import family_related
from nikias_hoard.hoard_link import fam_related

from .test_app import call, client  # noqa: F401 - the app fixture

ROOT = Path(__file__).resolve().parent.parent
HUB = Path(os.environ.get("HOARD_HUB_DIR") or ROOT.parent / "Hoard Hub")
STATIC = ROOT / "nikias_hoard" / "static"

# (uri, locator, path expected under the app's address)
CASES = [
    ("hoard://nikias/project/ab12cd34ef", None, "/#/project/ab12cd34ef"),
    ("hoard://nikias/export/ab12cd34ef", None, "/#/project/ab12cd34ef/export"),
    ("hoard://nikias/figure/abcd", None, "/#/figure/abcd"),
    ("hoard://nikias/reference/ab12cd34ef/ref1", None, "/#/project/ab12cd34ef/reference/ref1"),
    ("hoard://nikias/export/ab12cd34ef/ex1", None, "/#/project/ab12cd34ef/export/ex1"),
    ("hoard://nikias/part/ab12cd34ef/shell0", None, "/#/project/ab12cd34ef/part/shell0"),
    ("hoard://nikias/project/ab12cd34ef#anything", None, "/#/project/ab12cd34ef"),
]
NOT_LINKED = ["hoard://nikias/palette/p1", "hoard://nikias/project/a/b"]

RESOLVER = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from hoard_link.hub.open_uri import declared_patterns, resolve
data = json.loads(sys.stdin.read())
family = data["manifest"].get("x-family") or {}
patterns, errors = declared_patterns(family)
apps = [{"id": data["manifest"]["id"], "name": data["manifest"]["name"], "url": "http://app.test", "state": "running",
         "launchable": True, "family": family}]
print(json.dumps({"patterns": len(patterns), "errors": errors,
                  "results": [resolve(c[0], c[1], apps) for c in data["cases"]]}))
"""


def _manifest() -> dict:
    return json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))


def _hub_resolve(tmp_path: Path, cases: list) -> dict:
    python = next((HUB / rel for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe",
                                         "venv/bin/python") if (HUB / rel).is_file()), None)
    if python is None or not (HUB / "hoard_link" / "hub" / "open_uri.py").is_file():
        pytest.skip("the Hub repository (with its venv) is not next to this one; set HOARD_HUB_DIR")
    script = tmp_path / "resolve_with_hub.py"
    script.write_text(RESOLVER, encoding="utf-8")
    out = subprocess.run([str(python), str(script), str(HUB)], input=json.dumps({"manifest": _manifest(), "cases": cases}),
                         capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def hit(uri, title, scope=None):
    return {"uri": uri, "title": title, "kind": uri.split("/")[3], "by_app": uri.split("/")[2], "snippet": "An invented passage",
            "scope": scope or {"sphere": "personal", "project": None, "world": None}, "score": 0.5, "source": {}}


@pytest.fixture
def memory(monkeypatch):
    """Replaces the central memory: records each recall and answers invented hits."""
    calls = []
    hits = [hit("hoard://links/link/l1", "Painting guide for an invented figure"),
            hit("hoard://nikias/project/other", "Another project of this app"),
            hit("hoard://talos/minutes/m1", "Work meeting", scope={"sphere": "work"})]

    def recall(query, scope=None, **kw):
        calls.append({"query": query, "scope": scope, **kw})
        return {"ok": True, "result": {"hits": hits}}

    monkeypatch.setattr(fam_related._know, "recall", recall)
    monkeypatch.setattr(fam_related, "_apps", lambda timeout: {"links": {"name": "Links Hoard", "url": "http://127.0.0.1:9"}})
    fam_related.forget()
    yield calls
    fam_related.forget()


def test_open_patterns_are_valid_for_the_hub(tmp_path):
    declared = _manifest()["x-family"]["open"]
    answer = _hub_resolve(tmp_path, [])
    assert answer["errors"] == [] and answer["patterns"] == len(declared) == 6
    assert declared[0] == {"uri": family_related.URI_PREFIX + "{id}", "path": family_related.OPEN_PATH}


def test_each_uri_opens_the_exact_page(tmp_path):
    answer = _hub_resolve(tmp_path, [[u, loc] for u, loc, _ in CASES] + [[u, None] for u in NOT_LINKED])
    results = answer["results"]
    for (uri, locator, path), res in zip(CASES, results):
        assert res["ok"] and res["exact"], (uri, res)
        assert res["url"] == "http://app.test" + path, (uri, locator, res["url"])
    for uri, res in zip(NOT_LINKED, results[len(CASES):]):
        assert res["exact"] is False and res["url"] == "http://app.test/", uri


def test_the_route_exists_in_the_interface(client):
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "projectRoute.exec(location.hash)" in app and "figureRoute.exec(location.hash)" in app
    assert "addEventListener('hashchange', routeAddress)" in app
    assert "data-hoard-arrived" in app
    page = client.get("/")
    assert page.status_code == 200 and '<hoard-related id="related"' in page.text
    assert '<script type="module" src="/api/family/related.js"></script>' in page.text
    script = client.get("/api/family/related.js")
    assert script.status_code == 200 and "customElements.define" in script.text
    assert client.get("/api/family/uri-links.js").status_code == 200
    project = call(client, "project_create", source=str(client.lib / "Big.stl"))
    assert project["id"].isalnum()                                                  # what the route's pattern accepts
    assert call(client, "project_get", project_id=project["id"])["name"] == project["name"]


def test_related_asks_name_and_collection_in_the_personal_scope(client, memory):
    project = call(client, "project_create", source=str(client.lib / "Big.stl"))
    uri = family_related.project_uri(project["id"])
    r = client.get("/api/family/related", params={"uri": uri, "title": "Page title ignored", "scope": "work",
                                                  "text": "secret words from the page " + str(client.lib / "Big.stl")})
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True and r.headers["cache-control"] == "no-store"
    [asked] = memory
    assert asked["query"].startswith(project["name"]) and "sonic" in asked["query"].lower()
    assert len(asked["query"]) <= len(project["name"]) + 1 + family_related.TAG_CHARS
    for leaked in ("ignored", "secret", "stl", str(client.lib.parent).lower()):
        assert leaked not in asked["query"].lower()
    assert asked["scope"] == {"sphere": "personal"}
    assert [item["uri"] for item in body["items"]] == ["hoard://links/link/l1"]     # no own items, no other sphere


def test_an_unknown_project_asks_nothing(client, memory):
    for uri in ("hoard://nikias/project/nope", "hoard://nikias/project/..%2Fx", "hoard://links/link/l1", ""):
        body = client.get("/api/family/related", params={"uri": uri, "title": "A page title", "text": "page text"}).json()
        assert body["reason"] == "no_query" and body["items"] == []
    assert memory == []
def test_import_shared_file_keeps_source_address_and_avoids_duplicate_references(client, monkeypatch, tmp_path):
    from PIL import Image
    from nikias_hoard import family_actions

    image = tmp_path / "Lamp.png"
    Image.new("RGB", (20, 20), (20, 70, 120)).save(image)
    files = {"mesh": client.lib / "Big.stl", "image": image}

    def resolve(app, tool, args, **_):
        ident = args["file_id"]
        assert (app, tool) == ("atlas", "atlas_file_resolve")
        return {"ok": True, "result": {"file": {"path": str(files[ident]), "uri": f"hoard://atlas/file/{ident}",
                                                "exists": True, "revision": "sample"}}}

    monkeypatch.setattr(family_actions.family, "call", resolve)
    opened = call(client, "family_import", uri="hoard://atlas/file/mesh")
    pid = opened["project_id"]
    assert call(client, "project_get", project_id=pid)["source"]["origin"] == opened["origin"]
    first = call(client, "family_import", uri="hoard://atlas/file/image", project_id=pid)
    assert call(client, "family_import", uri="hoard://atlas/file/image", project_id=pid) == first
    [source] = call(client, "project_get", project_id=pid)["sources"]
    assert source["origin"]["uri"] == "hoard://atlas/file/image"

def test_publish_project_and_export_to_memory_by_stable_address(client, monkeypatch):
    from nikias_hoard import family_actions

    published = []
    def remember(item, idempotency_key, **_):
        published.append((item, idempotency_key))
        return {"ok": True}

    monkeypatch.setattr(family_actions.fam_know, "remember", remember)
    project = call(client, "project_create", source=str(client.lib / "Big.stl"))
    pid = project["id"]
    call(client, "palette_set", project_id=pid, colors=[{"hex": "#123456"}])
    export = call(client, "result_export", project_id=pid, formats=["color"], variants=False)
    assert call(client, "publish_to_memory", project_id=pid)["uri"] == project["uri"]
    call(client, "publish_to_memory", project_id=pid)
    assert published[0] == published[1]
    result = call(client, "publish_to_memory", project_id=pid, export_id=export["uri"].rsplit("/", 1)[-1])
    assert result == {"uri": export["uri"], "state": "published"}
    for item, _ in published:
        assert str(client.lib) not in json.dumps(item)
        assert item["meta"]["palette"][0]["hex"] == "#123456"

def test_send_export_streams_file_and_records_returned_family_address(client, monkeypatch):
    import base64
    from pathlib import Path
    from nikias_hoard import family_actions

    parts = []
    def receive(app, tool, args, **_):
        assert (app, tool) == ("atlas", "atlas_file_upload")
        parts.append(args)
        length = len(base64.b64decode(args["data"]))
        if args["offset"] + length == args["size"]:
            return {"ok": True, "result": {"file": {"uri": "hoard://atlas/file/received"}}}
        return {"ok": True, "result": {"written": args["offset"] + length}}

    monkeypatch.setattr(family_actions.family, "call", receive)
    pid = call(client, "project_create", source=str(client.lib / "Big.stl"))["id"]
    call(client, "palette_set", project_id=pid, colors=[{"hex": "#123456"}])
    export = call(client, "result_export", project_id=pid, formats=["color"], variants=False)
    path = Path(export["files"][0])
    args = {"project_id": pid, "filename": path.name, "export_id": export["uri"].rsplit("/", 1)[-1],
            "destination": "hoard://atlas/project/shared"}
    result = call(client, "family_send_export", **args)
    assert b"".join(base64.b64decode(part["data"]) for part in parts) == path.read_bytes()
    first_id = parts[0]["upload_id"]
    assert call(client, "family_send_export", **args) == result
    assert parts[-1]["upload_id"] == first_id
    assert call(client, "project_get", project_id=pid)["exports"][0]["deliveries"] == [result]

def test_download_saved_export_without_rewriting_it(client):
    from pathlib import Path

    pid = call(client, "project_create", source=str(client.lib / "Big.stl"))["id"]
    call(client, "palette_set", project_id=pid, colors=[{"hex": "#123456"}])
    export = call(client, "result_export", project_id=pid, formats=["color"], variants=False)
    export_id = export["uri"].rsplit("/", 1)[-1]
    file = Path(export["files"][0])
    response = client.get(f"/api/projects/{pid}/exports/{export_id}/{file.name}")
    assert response.status_code == 200 and response.content == file.read_bytes()
    assert len(call(client, "project_get", project_id=pid)["exports"]) == 1

def test_mesh_handoff_persists_three_region_keys_and_reuses_the_receipt(client, monkeypatch, tmp_path):
    import hashlib
    import numpy as np
    from nikias_hoard import family_actions
    from nikias_hoard.engine.mesh import write_stl
    from .shapes import ball_of, figure

    original = figure(24, 16)
    groups = ball_of(original)
    path = tmp_path / "Lamp.stl"
    write_stl(path, original.P, original.F)
    mesh_data = path.read_bytes()
    uri = "hoard://atlas/file/lamp"
    revision = hashlib.sha256(mesh_data).hexdigest()

    def atlas(app, tool, args, **_):
        assert app == "atlas"
        if tool == "atlas_file_download":
            assert args == {"file_id": "lamp", "revision": revision}
            result = {"filename": path.name, "state": "available"}
        else:
            assert tool == "atlas_file_resolve"
            result = {"file": {"uri": uri, "revision": revision, "path": str(path)}}
        return {"ok": True, "result": result}

    monkeypatch.setattr(family_actions.family, "call", atlas)
    envelope = {"v": 1, "request_id": "paint-sample", "flow_id": "sample",
                "origin": {"uri": "hoard://vulcan/model/lamp", "revision": "sculpt"},
                "project": {"uri": "hoard://atlas/project/example", "revision": "project"},
                "scope": {"sphere": "personal"},
                "payload": {"mesh": {"file": {"uri": uri, "revision": revision}, "mime": "model/stl",
                                    "sha256": revision, "size_bytes": len(mesh_data)}, "unit": "cm",
                            "regions": [{"id": name, "label": name.title(), "face_indices": np.flatnonzero(groups == i).tolist()}
                                        for i, name in enumerate(("base", "body", "top"))],
                            "palette": ["#112233", "#7799AA"]}}
    response = client.post("/api/family/colour_mesh", json=envelope).json()
    assert response["status"] == "done"
    assert call(client, "colour_mesh", **envelope) == response
    assert client.get("/api/family/deliveries/paint-sample").json() == response
    pid = response["result"]["uri"].rsplit("/", 1)[-1]
    assert response["result"]["locator"] == "studio"
    assert call(client, "project_get", project_id=pid)["mesh"]["size_mm"][2] == 490.0
    before = client.get(f"/api/projects/{pid}/figure.bin").content
    call(client, "paint", project_id=pid, color=1, regions=[1])
    assert client.get(f"/api/projects/{pid}/figure.bin").content == before
    rows = call(client, "regions_set", project_id=pid)["regions"]
    assert [(row["key"], row["color"]) for row in rows] == [("base", None), ("body", 1), ("top", None)]

def test_catalogue_variant_uploads_geometry_and_preview_and_keeps_destination(client, monkeypatch):
    from nikias_hoard import family_actions

    calls = []

    def remote(app, tool, args, **_):
        if tool == "atlas_project":
            result = {"project": {"id": "sample", "revision": "space-r1"}}
        elif tool == "atlas_file_upload":
            result = {"file": {"uri": "hoard://atlas/file/" + args["name"], "revision": args["upload_id"]}}
        else:
            assert (app, tool) == ("vulcan", "catalogue_variant")
            calls.append(args)
            assert args["payload"]["geometry"]["mime"] == "model/3mf"
            assert args["payload"]["preview"]["mime"] == "image/png"
            assert args["payload"]["unit"] == "mm"
            result = {"status": "done", "result": {"uri": "hoard://vulcan/model/example", "revision": "asset-r1"}}
        return {"ok": True, "result": result}

    monkeypatch.setattr(family_actions.family, "call", remote)
    original = call(client, "project_create", source=str(client.lib / "Big.stl"))
    copy = call(client, "variant_create", project_id=original["id"], name="Colour trial")
    args = {"project_id": copy["id"], "atlas_uri": "hoard://atlas/project/sample"}
    receipt = call(client, "variant_catalogue", **args)
    assert call(client, "variant_catalogue", **args) == receipt
    assert calls[0] == calls[1] and calls[0]["payload"]["variant_of"]["uri"] == original["uri"]
    [destination] = call(client, "project_get", project_id=copy["id"])["deliveries"]
    assert destination["ref"] == receipt["result"]

def test_plan_printing_uses_each_part_and_reuses_the_request(client, monkeypatch):
    from nikias_hoard import family_actions

    sent = []
    def remote(app, tool, args, **_):
        if tool == "atlas_project":
            result = {"project": {"id": "sample", "revision": "space-r1"}}
        else:
            assert (app, tool) == ("dantzig", "plan_from_parts")
            sent.append(args)
            result = {"status": "done", "result": {"uri": "hoard://dantzig/plan/sample", "revision": "plan-r1"}}
        return {"ok": True, "result": result}

    monkeypatch.setattr(family_actions.family, "call", remote)
    project = call(client, "project_create", source=str(client.lib / "Amy.stl"))
    args = {"project_id": project["id"], "atlas_uri": "hoard://atlas/project/sample",
            "quantity": 4, "requested_by": "2027-01-20"}
    result = call(client, "variant_plan", **args)
    assert call(client, "variant_plan", **args) == result and sent[0] == sent[1]
    assert sent[0]["payload"]["quantity"] == 4 and sent[0]["payload"]["requested_by"] == "2027-01-20"
    parts = sent[0]["payload"]["parts"]
    assert {row["line_id"] for row in parts} == {"shell0", "file0", "file1"}
    assert all(row["part_ref"]["uri"].startswith("hoard://nikias/part/") for row in parts)
    assert call(client, "project_get", project_id=project["id"])["deliveries"][0]["ref"] == result["result"]

def test_family_picker_lists_compatible_files_by_project_without_local_paths(client, monkeypatch):
    from nikias_hoard import family_actions

    def remote(app, tool, args, **_):
        assert app == "atlas"
        if tool == "atlas_projects":
            assert args["state"] == "active"
            result = {"projects": [{"id": "sample", "name": "Examples"}]}
        else:
            assert tool == "atlas_files_search" and args["project_id"] == "sample" and args["query"] == "lamp"
            result = {"has_more": True, "files": [
                {"uri": "hoard://atlas/file/mesh", "relative_path": "shared/Lamp.3mf", "title": "Lamp"},
                {"uri": "hoard://atlas/file/chart", "relative_path": "shared/Chart.png", "title": "Lamp chart"},
            ]}
        return {"ok": True, "result": result}

    monkeypatch.setattr(family_actions.family, "call", remote)
    assert call(client, "family_find")["projects"] == [{"uri": "hoard://atlas/project/sample", "name": "Examples"}]
    args = {"project_uri": "hoard://atlas/project/sample", "query": "lamp"}
    assert call(client, "family_find", **args) == {
        "files": [{"uri": "hoard://atlas/file/mesh", "name": "Lamp.3mf", "title": "Lamp"}], "next_offset": 100}
    assert call(client, "family_find", **args, kind="reference") == {
        "files": [{"uri": "hoard://atlas/file/chart", "name": "Chart.png", "title": "Lamp chart"}], "next_offset": 100}
