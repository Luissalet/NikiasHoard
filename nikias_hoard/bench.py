"""How good is the colouring by the vision model: figures coloured by hand as the truth, coloured again by the model on
copies, and the share of their surface that came out in the right colour. ``data/bench.json`` keeps the figures of the
bench and its runs, so two models or two ways of asking can be compared with one number."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import numpy as np

from .engine import labels as lab, palette as pal
from .errors import NikiasError
from .hoard_link.atomic import read_json, write_json_atomic

if TYPE_CHECKING:
    from .services import Services

SAME = 45.0                 # two palette colours further apart than this (delta E) are not the same colour


def score(areas: np.ndarray, truth: np.ndarray, truth_palette: list[dict[str, Any]], got: np.ndarray, got_palette: list[dict[str, Any]]) -> dict[str, Any]:
    """The share of the surface with the colour of the truth. Palettes may differ in order and in shade."""
    a = [pal.from_hex(c["hex"]) for c in truth_palette]
    b = [pal.from_hex(c["hex"]) for c in got_palette]
    pair = np.full(256, 254, np.int64)
    for k, rgb in enumerate(b):
        far = [pal.distance(rgb, other) for other in a]
        if far and min(far) <= SAME:
            pair[k] = int(np.argmin(far))
    known = truth != lab.UNSET
    right = known & (pair[got] == truth)
    total = float(areas[known].sum()) or 1.0
    rows = [{"color": k + 1, "hex": c["hex"], "right": round(float(areas[right & (truth == k)].sum() / max(float(areas[truth == k].sum()), 1e-30)), 4)}
            for k, c in enumerate(truth_palette) if (truth == k).any()]
    return {"match": round(float(areas[right].sum()) / total, 4), "colors": rows}


def _read(svc: "Services") -> dict[str, Any]:
    data = read_json(svc.config.data_dir / "bench.json", default=None)
    return data if isinstance(data, dict) else {"figures": [], "runs": []}


def _write(svc: "Services", data: dict[str, Any]) -> None:
    write_json_atomic(svc.config.data_dir / "bench.json", data)


def listing(svc: "Services") -> dict[str, Any]:
    data = _read(svc)
    return {"figures": data["figures"], "runs": [result(svc, r["id"], brief=True) for r in data["runs"]]}


def keep(svc: "Services", pid: str, version_id: str, remove: bool = False) -> dict[str, Any]:
    """Put a saved version of a project in the bench as the truth of that figure, or take the figure out."""
    with svc._lock:
        project = svc.store.get(pid)
        data = _read(svc)
        data["figures"] = [f for f in data["figures"] if f["project_id"] != pid]
        if not remove:
            row, _ = svc._version(pid, version_id)
            data["figures"].append({"project_id": pid, "name": project["name"], "version_id": version_id, "version": row["name"], "colors": len(row["palette"])})
        _write(svc, data)
    return listing(svc)


def run(svc: "Services", name: str, wish: str, rounds: int) -> dict[str, Any]:
    """Colour a copy of every figure of the bench with the vision model, in the background."""
    data = _read(svc)
    if not data["figures"]:
        raise NikiasError("invalid", "El banco no tiene figuras.", "Guarda una versión coloreada a mano y añádela con bench_set.")
    model = svc.llm.status()
    if not model["available"]:
        raise NikiasError("unavailable", "No hay modelo de visión disponible para evaluar.", model.get("reason", ""))
    entry = {"id": svc.store.new_id(), "name": name.strip() or model.get("model") or "Evaluación", "model": model.get("model", ""), "wish": wish, "when": time.time(), "items": []}
    for figure in data["figures"]:
        copy = svc.create_variant(figure["project_id"], f"Banco · {figure['name']}")
        svc._figure(copy["id"]).labels[:] = lab.UNSET
        job = svc.start_color(copy["id"], "ai", figure["colors"], wish, "", rounds)
        entry["items"].append({"project_id": figure["project_id"], "version_id": figure["version_id"], "name": figure["name"], "copy_id": copy["id"], "job_id": job["id"]})
    with svc._lock:
        data = _read(svc)
        data["runs"] = [entry, *data["runs"]][:30]
        _write(svc, data)
    return result(svc, entry["id"])


def result(svc: "Services", run_id: str, brief: bool = False) -> dict[str, Any]:
    """The score of each figure of a run. Once a copy is measured its number is kept and the copy can go."""
    with svc._lock:
        data = _read(svc)
        entry = next((r for r in data["runs"] if r["id"] == run_id), None)
        if entry is None:
            raise NikiasError("not_found", "No encuentro esa evaluación.")
        changed = False
        for item in entry["items"]:
            job = svc.jobs.get(item["job_id"])
            if "match" in item or (job is not None and job["state"] in ("queued", "running")):
                continue
            if job is not None and job["state"] != "done":
                item["error"] = job["error"] or job["stage"]
                continue
            try:
                row, truth = svc._version(item["project_id"], item["version_id"])
                figure, copy = svc._figure(item["copy_id"]), svc.store.get(item["copy_id"])
            except NikiasError as exc:
                item["error"] = exc.message
                continue
            item.update(score(figure.mesh.areas, truth, row["palette"], figure.labels, copy["palette"]))
            changed = True
        if changed:
            _write(svc, data)
    done = [i["match"] for i in entry["items"] if "match" in i]
    out = {k: entry[k] for k in ("id", "name", "model", "wish", "when")}
    out.update(figures=len(entry["items"]), measured=len(done), match=round(float(np.mean(done)), 4) if done else None)
    return out if brief else {**out, "items": entry["items"]}
