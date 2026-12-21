"""A figure's colouring on a branch: the same tools run on a copy kept in memory, and what they change comes out as a list
of differences, one per piece and one per palette colour."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import time
import uuid
import zlib
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

import numpy as np

from .engine.labels import UNSET
from .errors import NikiasError
from .hoard_link.atomic import write_json_atomic
from .services import Figure, Services
from .undo import UndoStack

if TYPE_CHECKING:
    from .hoard_link.fam_proposals import Proposals

ID_CHARS = 12            # long enough for a change that names a new colour to be tied to it


class _Overlay:
    """The project store with one project held apart: what is saved for it stays here."""

    def __init__(self, real: Any, project: dict[str, Any]):
        self._real, self._project = real, copy.deepcopy(project)

    def get(self, pid: str) -> dict[str, Any]:
        return copy.deepcopy(self._project) if pid == self._project["id"] else self._real.get(pid)

    def save(self, project: dict[str, Any]) -> dict[str, Any]:
        if project["id"] != self._project["id"]:
            return self._real.save(project)
        project["updated"] = time.time()
        self._project = copy.deepcopy(project)
        return project

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


class Branch(Services):
    """``Services`` over a copy of one project's palette and face colours. The mesh, the regions, the settings and the
    model are the app's own."""

    def __init__(self, svc: Services, pid: str):  # noqa: D107 - shares the app's state on purpose
        self.__dict__.update(svc.__dict__)
        own = svc._figure(pid)
        self.store = _Overlay(svc.store, with_ids(svc, pid))  # type: ignore[assignment]
        self.branch_of = pid
        self._labels_put = {}
        self._copy = Figure(own.mesh, own.regions, own.labels.copy(), own.rgb, UndoStack())

    def _figure(self, pid: str) -> Figure:
        return self._copy if pid == self.branch_of else super()._figure(pid)

    def _save_labels(self, pid: str, fig: Figure) -> None:
        if pid != self.branch_of:
            super()._save_labels(pid, fig)

    def _save_rgb(self, pid: str, rgb: np.ndarray) -> None:
        if pid != self.branch_of:
            super()._save_rgb(pid, rgb)


# ---- the document: palette and pieces --------------------------------------------------------------------------------
def with_ids(svc: Services, pid: str) -> dict[str, Any]:
    """The project with a lasting id on every palette colour. Giving them is not an edit: the date stays."""
    project = svc.store.get(pid)
    seen: set[str] = set()
    missing = False
    for colour in project["palette"]:
        if not colour.get("id") or colour["id"] in seen:
            colour["id"] = uuid.uuid4().hex[:ID_CHARS]
            missing = True
        seen.add(colour["id"])
    if missing:
        if isinstance(svc.store, _Overlay):
            svc.store.save(project)
        else:
            write_json_atomic(svc.store.dir(pid) / "project.json", project)
    return project


def cut_of(fig: Figure) -> str:
    """Names the way the figure is cut into pieces: cutting it again gives other pieces with other names."""
    kept = getattr(fig, "_cut", None)
    if kept is None or kept[0] is not fig.regions:
        order = np.argsort(fig.regions, kind="stable")
        starts = np.concatenate([[0], np.cumsum(np.bincount(fig.regions, minlength=int(fig.regions.max()) + 1))])
        kept = (fig.regions, f"{zlib.crc32(fig.regions.tobytes()):08x}", order, starts)
        fig._cut = kept  # type: ignore[attr-defined]
    return kept[1]


def faces_of(fig: Figure, region: int) -> np.ndarray:
    cut_of(fig)
    _, _, order, starts = fig._cut  # type: ignore[attr-defined]
    return order[starts[region]:starts[region + 1]] if 0 <= region < len(starts) - 1 else order[:0]


def region_of(fig: Figure, ident: str) -> Optional[int]:
    cut, _, number = str(ident).partition("-")
    if cut != cut_of(fig) or not number.isdigit():
        return None
    return int(number) if len(faces_of(fig, int(number))) else None


def paint_of(fig: Figure, ids: list[str], region: int, keep_in: Optional[Path] = None) -> Any:
    """How a piece is painted: the id of its colour, "" when it has none, or a summary of a mix with the fingerprint of
    the exact faces (their colours are written to ``keep_in`` so the mix can be put back)."""
    faces = faces_of(fig, region)
    labels = fig.labels[faces]
    if not len(labels):
        return ""
    first = labels[0]
    if (labels == first).all():
        return "" if first == UNSET else ids[first] if first < len(ids) else ""
    used = np.unique(labels)
    names = ["" if u == UNSET or u >= len(ids) else ids[u] for u in used]
    order = sorted(range(len(used)), key=lambda k: names[k])
    code = np.zeros(256, np.uint8)
    code[used[order]] = np.arange(len(used), dtype=np.uint8)
    codes, names = code[labels], [names[k] for k in order]
    area = np.bincount(codes, fig.mesh.areas[faces], len(names))
    sha = hashlib.sha1(json.dumps(names).encode() + codes.tobytes()).hexdigest()[:24]
    if keep_in is not None:
        path = keep_in / f"{sha}.npz"
        if not path.is_file():
            keep_in.mkdir(parents=True, exist_ok=True)
            staged = keep_in / f"{sha}.{uuid.uuid4().hex[:6]}.part"
            with open(staged, "wb") as fh:
                np.savez_compressed(fh, codes=codes, names=np.array(names))
            os.replace(staged, path)
    main = int(area.argmax())
    return {"mix": sha, "main": names[main], "share": round(float(area[main] / max(area.sum(), 1e-30)), 3), "colors": names}


def put_paint(svc: Services, pid: str, region: int, value: Any) -> None:
    """Paint a piece exactly as :func:`paint_of` said it was."""
    fig = svc._figure(pid)
    ids = [c["id"] for c in with_ids(svc, pid)["palette"]]
    faces = faces_of(fig, region)

    def index(ident: str) -> int:
        if not ident:
            return UNSET
        if ident not in ids:
            raise NikiasError("conflict", "Ese color ya no está en la paleta.")
        return ids.index(ident)

    if isinstance(value, dict):
        path = svc.store.dir(pid) / "paints" / f"{value.get('mix')}.npz"
        if not str(value.get("mix")).isalnum() or not path.is_file():
            raise NikiasError("not_found", "Ya no están las caras de ese cambio.")
        with np.load(path) as kept:
            codes, names = kept["codes"], [str(n) for n in kept["names"]]
        if len(codes) != len(faces):
            raise NikiasError("conflict", "La figura se ha vuelto a cortar.")
        fresh = np.array([index(n) for n in names], np.uint8)[codes]
    else:
        fresh = np.full(len(faces), index(str(value or "")), np.uint8)
    labels = fig.labels.copy()
    labels[faces] = fresh
    svc.set_labels(pid, labels)


def document(svc: Services, pid: str, keep_in: Optional[Path] = None) -> dict[str, Any]:
    project = with_ids(svc, pid)
    fig = svc._figure(pid)
    ids = [c["id"] for c in project["palette"]]
    cut = cut_of(fig)
    return {"name": project["name"], "base": ids[0] if ids else None, "height_mm": (project.get("print") or {}).get("height_mm"),
            "palette": [{"id": c["id"], "hex": c["hex"], "name": c.get("name", "")} for c in project["palette"]],
            "regions": [{"id": f"{cut}-{r}", "paint": paint_of(fig, ids, r, keep_in)} for r in range(int(fig.regions.max()) + 1) if len(faces_of(fig, r))]}


def names_of(project: dict[str, Any]) -> dict[int, str]:
    """What the vision model called each piece, when it has coloured the figure."""
    out: dict[int, str] = {}
    for step in (project.get("director") or {}).get("log", []):
        for key, name in (step.get("parts") or {}).items() if step.get("step") == "assign" else ():
            if str(key).isdigit() and name:
                out[int(key)] = str(name)[:80]
    for number, row in enumerate(project.get("region_keys") or []):
        if isinstance(row, dict) and row.get("name"):
            out[number] = str(row["name"])[:80]
    return out


def differences(svc: Services, branch: Branch, before: dict[str, Any], reason: str = "") -> list[dict[str, Any]]:
    """What the branch changed since ``before``, as changes of a proposal about the real project."""
    pid = branch.branch_of
    project = branch.store.get(pid)
    old = {c["id"]: c for c in before["palette"]}
    kept = {c.get("id") for c in project["palette"]} & set(old)
    for colour in project["palette"]:                     # a colour chosen again keeps the place of the one it repeats
        if colour.get("id") in old:
            continue
        twin = next((i for i, c in old.items() if i not in kept and c["hex"].lower() == colour["hex"].lower()), None)
        colour["id"] = twin or colour.get("id") or uuid.uuid4().hex[:ID_CHARS]
        kept.add(colour["id"])
    branch.store.save(project)
    after = document(branch, pid, branch.store.dir(pid) / "paints")
    parts = names_of(project)
    changes: list[dict[str, Any]] = []
    for field in ("name", "height_mm"):
        if after[field] != before[field]:
            changes.append({"path": field, "after": after[field], "split": False})
    now = {c["id"]: c for c in after["palette"]}
    last = before["palette"][-1]["id"] if before["palette"] else None
    for ident, colour in now.items():
        if ident not in old:
            changes.append({"path": f"palette/{ident}", "op": "insert", "after": {"hex": colour["hex"], "name": colour["name"]}, "position": {"after": last}, "ref": ident})
            last = ident
            continue
        for field in ("hex", "name"):
            if colour[field] != old[ident][field]:
                changes.append({"path": f"palette/{ident}/{field}", "after": colour[field], "split": False})
    was = {r["id"]: r["paint"] for r in before["regions"]}
    painted = []
    for row in after["regions"]:
        if row["id"] in was and was[row["id"]] != row["paint"]:
            number = int(row["id"].rsplit("-", 1)[-1])
            ref = f"pieza {number}"
            painted.append(ref)
            changes.append({"path": f"regions/{row['id']}/paint", "after": row["paint"], "ref": ref, "split": False,
                            **({"reason": parts[number]} if parts.get(number) and not reason else {})})
    if before["base"] and after["base"] != before["base"] and before["base"] in now and after["base"] in old:
        changes.append({"path": "base", "after": after["base"], "split": False})
    for ident in old:
        if ident not in now:
            changes.append({"path": f"palette/{ident}", "op": "delete", "depends_on": painted})
    return [{"reason": reason, **c} if reason else c for c in changes]


def sync_sources(svc: Services, branch: Branch) -> None:
    """References found while working on the branch are of use to the project: they stay in it."""
    pid = branch.branch_of
    seen = {s["id"]: s for s in branch.store.get(pid)["sources"]}
    with svc._lock:
        project = svc.store.get(pid)
        mine = {s["id"] for s in project["sources"]}
        fresh = [s for i, s in seen.items() if i not in mine]
        if fresh:
            project["sources"] += fresh
            svc.store.save(project)


def with_pending(svc: Services, proposals: "Proposals", pid: str, proposal: str = "", *, all_waiting: bool = False) -> Branch:
    """The branch as the open proposal leaves it, so the next change builds on the ones before. With ``all_waiting``, as
    everything still to be decided would leave it: what the page shows."""
    from .family_proposals import URI, apply_change
    branch = Branch(svc, pid)
    if all_waiting:
        rows = [proposals.get(r["id"], check=False) for r in reversed(proposals.list(uri=URI + pid)["proposals"])]
    else:
        rows = [proposals.get(proposal, check=False)] if proposal else \
            [proposals.get(r["id"], check=False) for r in proposals.list(uri=URI + pid, status="open")["proposals"][:1]]
    waiting = [c for row in rows for c in row["changes"] if c["status"] == "pending" and c["uri"] == URI + pid and c["op"] != "call"]
    for change in sorted(waiting, key=lambda c: (c["op"] == "delete", not c["path"].startswith("palette/"), c["n"])):
        try:
            apply_change(branch, pid, change["path"], change["op"], change.get("after"))
        except (NikiasError, KeyError, ValueError):
            continue
    return branch
