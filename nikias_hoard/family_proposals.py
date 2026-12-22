"""What an agent proposes for a figure: each piece with its colour, each colour of the palette, to keep or discard one by
one (docs/commons/proposals.md of the hub)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from . import branch as on_branch
from . import family_related, print_setup
from .errors import NikiasError
from .hoard_link import fam_proposals
from .hoard_link.agentkit import AppError
from .hoard_link.fam_proposals import MISSING

if TYPE_CHECKING:
    from .services import Services

URI = family_related.URI_PREFIX
#: Tools whose whole effect is on the colours, the palette or the print height: they run on a branch.
ON_BRANCH = {"paint", "clean", "palette_set", "palette_copy", "palette_from_image", "palette_apply", "version_restore", "source_project", "print_setup",
             "project_rename"}


def apply_change(svc: "Services", pid: str, path: str, op: str, value: Any, after: Any = MISSING) -> Any:
    """``after`` is the id of the colour a new one goes behind (None: the first, which is the colour of the base); without it, the end."""
    parts = fam_proposals.split_path(path)
    missing = value is MISSING or op == "delete"
    if parts[0] == "name":
        svc.rename_project(pid, str(value))
    elif parts[0] == "height_mm":
        print_setup.set_up(svc, pid, float(0 if missing or value is None else value), None)
    elif parts[0] == "base":
        ids = [c["id"] for c in on_branch.with_ids(svc, pid)["palette"]]
        if value not in ids:
            raise NikiasError("conflict", "Ese color ya no está en la paleta.")
        svc.set_palette(pid, base=ids.index(value))
    elif parts[0] == "palette" and len(parts) > 1:
        project = on_branch.with_ids(svc, pid)
        ids = [c["id"] for c in project["palette"]]
        ident = parts[1]
        if op == "insert":
            if ident not in ids:
                if len(ids) >= 16:
                    raise NikiasError("invalid", "Una figura admite como mucho 16 colores.")
                at = 0 if after is None else ids.index(after) + 1 if after in ids else len(ids)
                project["palette"].insert(at, {"id": ident, "hex": value["hex"], "name": value.get("name", ""), "custom_name": bool(value.get("name"))})
                labels = svc._figure(pid).labels.copy()
                behind = (labels >= at) & (labels != on_branch.UNSET)
                labels[behind] += 1
                svc.store.save(project)
                if behind.any():
                    svc.set_labels(pid, labels)
            return f"palette/{ident}"
        if ident not in ids:
            raise NikiasError("not_found", "Ese color ya no está en la paleta.")
        at = ids.index(ident)
        if missing and len(parts) == 2:
            fig = svc._figure(pid)
            if (fig.labels == at).any():
                raise NikiasError("conflict", "Todavía hay piezas pintadas con ese color.")
            labels = fig.labels.copy()
            labels[(labels > at) & (labels != on_branch.UNSET)] -= 1
            project["palette"].pop(at)
            svc.store.save(project)
            svc.set_labels(pid, labels)
            return None
        colours: list[Any] = [None] * len(ids)
        colours[at] = {parts[2]: value}
        svc.set_palette(pid, colours)
    elif parts[0] == "regions" and len(parts) == 3 and parts[2] == "paint":
        region = on_branch.region_of(svc._figure(pid), parts[1])
        if region is None:
            raise NikiasError("not_found", "Esa pieza ya no existe: la figura se ha vuelto a cortar.")
        on_branch.put_paint(svc, pid, region, "" if missing else value)
    else:
        raise NikiasError("invalid", f"Una figura no tiene {path}.")
    return None


def _known(error: NikiasError) -> AppError:
    code = {"invalid": "invalid_arguments", "not_found": "not_found", "conflict": "conflict"}.get(error.code, error.code)
    return AppError(code, error.message, hint=getattr(error, "hint", "") or "")


def load(svc: "Services", pid: str) -> dict[str, Any]:
    try:
        return on_branch.document(svc, pid)
    except NikiasError as error:
        raise _known(error) from None


def read(svc: "Services", ref: fam_proposals.Ref) -> Any:
    """One place, without reading the whole figure."""
    parts = ref.parts
    if parts[0] == "regions" and len(parts) == 3:
        fig = svc._figure(ref.id)
        region = on_branch.region_of(fig, parts[1])
        if region is None:
            return MISSING
        return on_branch.paint_of(fig, [c["id"] for c in on_branch.with_ids(svc, ref.id)["palette"]], region)
    if parts[0] == "palette":
        palette = [{"id": c["id"], "hex": c["hex"], "name": c.get("name", "")} for c in on_branch.with_ids(svc, ref.id)["palette"]]
        return fam_proposals.walk({"palette": palette}, parts)
    return fam_proposals.walk(load(svc, ref.id), parts)


def apply(svc: "Services", ref: fam_proposals.Ref, value: Any) -> Any:
    try:
        return apply_change(svc, ref.id, ref.path, ref.op, value, ref.after)
    except NikiasError as error:
        raise _known(error) from None


def label(doc: Any, path: str) -> str:
    parts = fam_proposals.split_path(path)
    if parts[0] == "regions" and len(parts) > 1:
        return f"Pieza {parts[1].rsplit('-', 1)[-1]}"
    if parts[0] == "palette" and len(parts) > 1:
        found = next((c for c in (doc or {}).get("palette", []) if c["id"] == parts[1]), None) if isinstance(doc, dict) else None
        return f"Color {found['name'] or found['hex']}" if found else "Color nuevo"
    return {"name": "Nombre", "base": "Color de la pieza", "height_mm": "Altura impresa"}.get(parts[0], path)


def create(svc: "Services") -> fam_proposals.Proposals:
    from .agent_tools import TOOLS, TOOLS_BY_NAME, call_tool

    proposals = fam_proposals.Proposals(svc.config.data_dir, app="nikias", ctx=lambda: svc)

    def translate(_svc: "Services", name: str, arguments: dict[str, Any]) -> Any:
        pid = str(arguments.get("project_id") or "")
        if name == "color_start":
            validated = TOOLS_BY_NAME[name].input_model.model_validate(arguments)
            svc.start_color(pid, validated.mode, validated.colors, validated.wish, validated.source_id, validated.rounds, review=True)
            return {"uri": URI + pid, "changes": []}                # they arrive when the job ends
        if name not in ON_BRANCH or not pid or arguments.get("preview") or (name == "print_setup" and arguments.get("parts")):
            return None
        try:
            on = on_branch.with_pending(svc, proposals, pid)
            before = on_branch.document(on, pid, svc.store.dir(pid) / "paints")
            TOOLS_BY_NAME[name].run(on, TOOLS_BY_NAME[name].input_model.model_validate(arguments))
            return {"uri": URI + pid, "changes": on_branch.differences(svc, on, before)}
        except NikiasError as error:
            raise _known(error) from None

    proposals.kind("project", load=load, apply=apply, read=read, label=label, url=lambda i, _p: f"/#/project/{i}",
                   title=lambda s, i: s.store.get(i)["name"])
    proposals.tools(TOOLS, call=lambda s, name, arguments: call_tool(s, name, arguments, caller="proposal"), propose=translate)
    svc.proposals = proposals
    return proposals
