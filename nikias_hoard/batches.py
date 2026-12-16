"""Colouring a whole collection: a queue of library figures kept on disk, so it goes on after a restart, and the review
of what comes out, figure by figure (accept, repeat with another instruction, export the accepted ones together).

A batch is ``<data>/batches/<id>.json``. Each figure in it is opened and coloured by the same worker that runs the other
jobs; its line keeps its state, its project, the instruction used and what the person said about the result."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Optional

from .errors import NikiasError
from .hoard_link.atomic import read_json, write_json_atomic

log = logging.getLogger("nikias")
OPEN = ("queued", "running")
REVIEWS = ("", "accepted", "rejected")


class Batches:
    def __init__(self, svc: Any, folder: Path):
        self.svc = svc
        self.folder = Path(folder)
        self._lock = svc._lock                              # one lock for both: a batch asks the queue and the queue tells the batch
        self._rows: dict[str, dict[str, Any]] = {}
        self._jobs: dict[tuple[str, str], dict[str, Any]] = {}
        for path in self.folder.glob("*.json") if self.folder.is_dir() else []:
            row = read_json(path, default=None)
            if isinstance(row, dict) and row.get("id"):
                self._rows[row["id"]] = row

    # ------------------------------------------------------------------ disk
    def _save(self, batch: dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        batch["updated"] = time.time()
        write_json_atomic(self.folder / f"{batch['id']}.json", batch)

    def _get(self, batch_id: str) -> dict[str, Any]:
        batch = self._rows.get(batch_id)
        if batch is None:
            raise NikiasError("not_found", "El lote ya no está disponible.", "Usa batch_list para ver los que hay.")
        return batch

    def _item(self, batch_id: str, figure_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        batch = self._get(batch_id)
        item = batch["items"].get(figure_id)
        if item is None:
            raise NikiasError("not_found", "La figura ya no está en el lote.")
        return batch, item

    # ------------------------------------------------------------------ queue
    def start(self, figure_ids: Optional[list[str]], group: str = "", query: str = "", colors: int = 0, wish: str = "", name: str = "",
              skip_colored: Optional[bool] = None) -> dict[str, Any]:
        """A batch from a list of figures, or from a collection (a folder of the library and everything under it)."""
        entries = {e["uri"].rsplit("/", 1)[-1]: e for e in self.svc.library()["entries"]}
        skipped: list[str] = []
        if figure_ids:
            chosen = list(dict.fromkeys(figure_ids))
        else:
            g, q = group.lower().strip().strip("/"), query.lower().strip()
            if not g and not q:
                raise NikiasError("invalid", "Indica las figuras, una colección o un texto que buscar.")
            chosen = [fid for fid, e in entries.items()
                      if (not g or e["group"].lower() == g or e["group"].lower().startswith(g + "/"))
                      and (not q or q in e["name"].lower() or q in e["group"].lower())]
            if skip_colored is None:
                skip_colored = True
            if not chosen:
                raise NikiasError("not_found", "No hay figuras en esa colección.", "Usa library_scan para ver los grupos.")
        if skip_colored:                                    # what somebody already coloured is not coloured again
            done = {p["id"] for p in self.svc.store.list() if p.get("method")}
            skipped = [fid for fid in chosen if entries.get(fid, {}).get("project_id") in done]
            chosen = [fid for fid in chosen if fid not in set(skipped)]
            if not chosen:
                raise NikiasError("invalid", "Todas esas figuras ya tienen color.", "Pide skip_colored=false para colorearlas otra vez.")
        batch = {"id": self.svc.store.new_id(), "name": name.strip()[:120] or group.strip() or query.strip() or "Lote", "group": group, "colors": int(colors or 0),
                 "wish": wish.strip()[:500], "created": time.time(), "skipped": len(skipped), "export": None,
                 "items": {fid: {"figure_id": fid, "name": entries.get(fid, {}).get("name", ""), "group": entries.get(fid, {}).get("group", ""), "project_id": None,
                                 "state": "queued", "error": "", "wish": "", "colors": 0, "review": "", "note": "", "attempts": 0, "finished": None,
                                 "exported": None} for fid in chosen}}
        with self._lock:
            self._rows[batch["id"]] = batch
            self._save(batch)
        for item in list(batch["items"].values()):
            self._queue(batch, item, save=False)
        return self.read(batch["id"])

    def _queue(self, batch: dict[str, Any], item: dict[str, Any], save: bool = True) -> None:
        with self._lock:
            item.update(state="queued", error="", finished=None)
            if save:
                self._save(batch)
        job = self.svc.enqueue_batch("batch_color", {"batch_id": batch["id"], "figure_id": item["figure_id"]}, before=self._remember)
        self._settle(batch, item, job)

    def _remember(self, job: dict[str, Any]) -> None:
        p = job["params"]
        with self._lock:
            self._jobs[(p["batch_id"], p.get("figure_id", ""))] = job

    def _settle(self, batch: dict[str, Any], item: dict[str, Any], job: dict[str, Any]) -> None:
        """Copy the end of a job into its line."""
        if job["state"] in OPEN:
            return
        with self._lock:
            if self._jobs.get((batch["id"], item["figure_id"]), job) is not job:
                return
            item.update(state=job["state"], error=job["error"], finished=job["finished"] or time.time())
            self._save(batch)

    def resume(self) -> int:
        """Queue again whatever was waiting or half done when the app stopped."""
        pending = [(b, i) for b in sorted(self._rows.values(), key=lambda b: b["created"]) for i in b["items"].values() if i["state"] in OPEN]
        for batch, item in pending:
            self._queue(batch, item, save=False)
        for batch in self._rows.values():
            if (batch.get("export") or {}).get("state") in OPEN:
                batch["export"].update(state="cancelled")
                self._save(batch)
        return len(pending)

    def run_item(self, job: dict[str, Any], say) -> dict[str, Any]:
        """What the worker does with one figure: open it, colour it, leave its picture ready for the review."""
        batch, item = self._item(job["params"]["batch_id"], job["params"]["figure_id"])
        with self._lock:
            item.update(state="running", attempts=item["attempts"] + 1)
            self._save(batch)
        try:
            say("abriendo la figura", 0.01)
            entry = self.svc.library_figure(item["figure_id"])
            item["name"], item["group"] = entry["name"], entry["group"]
            project = self.svc.create_project(entry["path"])
            item["project_id"] = job["project_id"] = project["id"]
            if item["attempts"] > 1 and project.get("method"):
                self.svc.save_version(project["id"], f"Antes de repetir ({item['attempts'] - 1})")
            wish = " ".join(w for w in (batch.get("wish", ""), item.get("wish", "")) if w)
            result = self.svc.color_now(project["id"], say, colors=item.get("colors") or batch["colors"], wish=wish)
            item["review"] = ""
            try:
                self.svc.review_picture(project["id"])
            except Exception:  # noqa: BLE001 - the picture is made again when somebody asks for it
                log.warning("review picture of %s", project["id"], exc_info=True)
            return result
        finally:
            with self._lock:
                self._save(batch)

    def finished(self, job: dict[str, Any]) -> None:
        p = job["params"]
        batch = self._rows.get(p.get("batch_id", ""))
        if batch is None:
            return
        if job["kind"] == "batch_export":
            with self._lock:
                batch["export"] = {"state": job["state"], "error": job["error"], "finished": job["finished"], **(job["result"] or {})}
                self._save(batch)
            return
        item = batch["items"].get(p.get("figure_id", ""))
        if item is not None:
            self._settle(batch, item, job)

    # ------------------------------------------------------------------ what it looks like
    def read(self, batch_id: str) -> dict[str, Any]:
        with self._lock:
            batch = self._get(batch_id)
            items = []
            for fid, item in batch["items"].items():
                job = self._jobs.get((batch_id, fid))
                live = job if job is not None else {"id": "", "kind": "batch_color", "project_id": item["project_id"], "state": item["state"], "stage": "", "error": item["error"],
                                                    "progress": 1.0 if item["state"] == "done" else 0.0, "created": batch["created"], "finished": item["finished"],
                                                    "result": None, "cancellable": False, "cancel_requested": False}
                items.append({**item, "state": live["state"], "job": self.svc._job_public(live)})
            export = dict(batch.get("export") or {}) or None
            job = self._jobs.get((batch_id, ""))
            if job is not None and job["state"] in OPEN:
                export = {"state": job["state"], "progress": job["progress"], "stage": job["stage"], "job_id": job["id"]}
            return {"id": batch_id, "name": batch.get("name", ""), "group": batch.get("group", ""), "wish": batch.get("wish", ""), "colors": batch["colors"],
                    "created": batch["created"], "skipped": batch.get("skipped", 0), "counts": self._counts(items), "export": export, "items": items}

    @staticmethod
    def _counts(items: list[dict[str, Any]]) -> dict[str, int]:
        out = {"total": len(items), "queued": 0, "running": 0, "done": 0, "error": 0, "cancelled": 0, "to_review": 0, "accepted": 0, "rejected": 0}
        for i in items:
            out[i["state"]] = out.get(i["state"], 0) + 1
            if i["state"] == "done":
                out[i["review"] or "to_review"] += 1
        return out

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = sorted(self._rows.values(), key=lambda b: -b["created"])
            return [{k: v for k, v in self.read(b["id"]).items() if k != "items"} for b in rows]

    # ------------------------------------------------------------------ the person's side
    def retry(self, batch_id: str, figure_id: str = "", wish: Optional[str] = None, colors: int = 0) -> dict[str, Any]:
        """One figure again, or every one that failed or was stopped."""
        batch = self._get(batch_id)
        if figure_id:
            _, item = self._item(batch_id, figure_id)
            job = self._jobs.get((batch_id, figure_id))
            if (job["state"] if job else item["state"]) in OPEN:
                return self.read(batch_id)
            if wish is not None:
                item["wish"] = wish.strip()[:500]
            if colors:
                item["colors"] = int(colors)
            item.update(review="", exported=None)
            self._queue(batch, item)
        else:
            for item in [i for i in batch["items"].values() if i["state"] in ("error", "cancelled")]:
                self._queue(batch, item)
        return self.read(batch_id)

    def review(self, batch_id: str, figure_id: str, verdict: str, note: str = "") -> dict[str, Any]:
        batch, item = self._item(batch_id, figure_id)
        if verdict not in REVIEWS:
            raise NikiasError("invalid", "verdict: accepted, rejected o vacío para dejarla sin revisar.")
        if item["state"] != "done":
            raise NikiasError("conflict", "Esa figura todavía no tiene un coloreado que revisar.")
        with self._lock:
            item.update(review=verdict, note=note.strip()[:500])
            self._save(batch)
        return self.read(batch_id)

    def cancel(self, batch_id: str) -> dict[str, Any]:
        batch = self._get(batch_id)
        with self._lock:
            jobs = [j for (b, _), j in self._jobs.items() if b == batch_id and j["state"] in OPEN]
            for job in jobs:
                self.svc.cancel_job(job["id"])
            for item in batch["items"].values():
                job = self._jobs.get((batch_id, item["figure_id"]))
                if item["state"] == "queued" and (job is None or job["state"] == "cancelled"):
                    item["state"] = "cancelled"
            self._save(batch)
        return self.read(batch_id)

    def delete(self, batch_id: str) -> dict[str, Any]:
        self.cancel(batch_id)
        with self._lock:
            self._rows.pop(batch_id, None)
            for key in [k for k in self._jobs if k[0] == batch_id]:
                self._jobs.pop(key)
            (self.folder / f"{batch_id}.json").unlink(missing_ok=True)
        return {"deleted": batch_id}

    def export(self, batch_id: str, formats: Optional[list[str]] = None, folder: str = "", again: bool = False) -> dict[str, Any]:
        """Write the files of every accepted figure in the background."""
        batch = self._get(batch_id)
        ready = [i["figure_id"] for i in batch["items"].values() if i["state"] == "done" and i["review"] == "accepted" and (again or not i["exported"])]
        if not ready:
            raise NikiasError("invalid", "No hay figuras aceptadas por exportar.", "Acepta figuras con batch_review, o pide again=true para volver a escribirlas.")
        job = self._jobs.get((batch_id, ""))
        if job is not None and job["state"] in OPEN:
            raise NikiasError("busy", "Ese lote ya se está exportando.")
        self.svc.enqueue_batch("batch_export", {"batch_id": batch_id, "figure_id": "", "formats": formats, "folder": folder, "figures": ready}, before=self._remember)
        return self.read(batch_id)

    def run_export(self, job: dict[str, Any], say) -> dict[str, Any]:
        p = job["params"]
        batch = self._get(p["batch_id"])
        done, failed = 0, []
        for n, fid in enumerate(p["figures"]):
            item = batch["items"][fid]
            say(f"exportando {item['name']}", n / len(p["figures"]))
            target = ""
            if p["folder"]:                                # one folder for the batch keeps a subfolder per collection
                target = str(Path(p["folder"]) / item.get("group", ""))
            try:
                out = self.svc.export(item["project_id"], p["formats"], target)
            except NikiasError as exc:
                failed.append({"figure_id": fid, "name": item["name"], "error": exc.message})
                continue
            checks = out["material_checks"]
            with self._lock:
                item["exported"] = {"uri": out["uri"], "folder": out["folder"], "files": len(out["files"]), "when": time.time(),
                                    "verified": all(c["verified"] for c in checks)}
                self._save(batch)
            done += 1
        return {"figures": done, "failed": failed}
