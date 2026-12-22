"""Tools for assistants. One catalogue drives ``/api/agent/*`` (the MCP bridge), the web UI (``/api/ui/call``) and
``mcp_server.py``. ``figure_look`` and ``source_look`` return pictures (MCP images) so an assistant sees the figure, its
regions and its colouring before and after each change."""

from __future__ import annotations

import base64
import re
from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from . import bench, family_actions, mesh_delivery, print_setup, variant_handoffs
from .config import DEFAULT_SETTINGS
from .engine.render import VIEWS
from . import APP_ID, __version__
from .hoard_link.agentkit import Empty, Tool, ann
from .hoard_link.agentkit import call_tool as _call_tool
from .hoard_link.agentkit import tool_catalog as _catalog
from .hoard_link.agentkit import uncapped  # noqa: F401 - re-exported for the UI routes
from .services import Services

AGENT_INSTRUCTIONS = """Nikias's Hoard colours finished 3D-print figures (single-colour STL sculpts) for multi-colour printing: every triangle gets one of a few flat colours (3-4 by default) and the figure is written as files slicers open already painted. It makes the digital file; which material prints each colour is the buyer's business.
Flow: library_scan lists the figures in the user's folders; project_create opens one (welds it and cuts it into regions along its folds: where parts meet and engraved outlines, closing the gaps an outline leaves). Colour comes from references: source_add takes a textured model of the same figure (OBJ, GLB, DAE, FBX, .blend), pictures, or a folder; source_find looks for candidates by the figure's name in the user's folders; source_fetch looks the character up on the web and keeps its picture. A model in the same pose as the figure passes its colours directly (its fit says how well the shapes agree: under about 0.012 it is trusted). Otherwise the vision model colours: with no reference in the project it first fetches a picture of the character, then reads the references, chooses the palette, writes which colour each part of the character takes, assigns a colour to each numbered region, cuts finer the regions it finds mixed, and finally looks at its own result and corrects it. color_start runs either in the background (job_status).
See before deciding: figure_look shows the figure as clay, by regions (numbered), by colour, or clay next to colour, from any view or zoomed on a spot; source_look shows a reference.
Correct by hand: palette_set changes colours and their names, how many there are, merges two or makes one the base (colour 1); paint fills whole regions, the patch around given faces, or brush spots; regions_set cuts the figure coarser or finer (detail 1-5); clean straightens borders and absorbs patches too small to matter; paint_undo takes back the last change.
result_export writes, next to the figure in a Multicolor folder: a painted 3MF for Bambu Studio / OrcaSlicer, one for PrusaSlicer, a standard-colour 3MF, an OBJ with one material per colour, a text file listing the colours, and the same for the figure's variants (its "flat" and "pivot" cuts take the colours from the figure). The formats parts, parts-bambu and parts-prusa write one closed solid per colour (each colour is a skin of a set depth on a core of the colour with most surface; together they fill the figure exactly) as the parts of one object, each with its filament. print_check says whether the figure is a closed, outward-facing solid, lists its loose pieces and which would hang in the air; result_export repairs the surface before writing the parts files (repair) and can write each separate piece as its own STL (split).
Palette index 0 is colour 1, the object's own; indexes are 0-based everywhere. Coordinates are in the figure's own units and Z is up; sizes that decide the result (regions, smallest patch) are shares of the figure's size, so it colours the same at any scale."""


def _d(first: str, detail: str = "", synonyms: str = "") -> str:
    parts = [first]
    if detail:
        parts.append(detail)
    if synonyms:
        parts.append("Sinónimos: " + synonyms)
    return "\n".join(parts)


def _img(data: bytes) -> dict[str, str]:
    return {"data": base64.b64encode(data).decode(), "mime": "image/png"}


class ProjectId(BaseModel):
    project_id: str = Field(..., min_length=1, max_length=64)


class FamilySendArgs(ProjectId):
    export_id: str
    filename: str
    destination: str = Field(..., description="A shared project family address, or model-library.")


class MemoryPublishArgs(ProjectId):
    export_id: str | None = None


class FamilyFindArgs(BaseModel):
    project_uri: str = Field("", description="Shared project address. Omit to find projects.")
    query: str = ""
    kind: Literal["figure", "reference"] = "figure"
    offset: int = 0


class FamilyImportArgs(BaseModel):
    uri: str
    project_id: str | None = Field(None, description="Attach as a reference to this project. Omit to open a figure.")


class BatchStartArgs(BaseModel):
    figure_ids: Optional[list[str]] = Field(None, description="Opaque figure IDs from library_scan. Omit to take a whole collection with group or query.")
    group: str = Field("", max_length=300, description="Every figure of this collection and its subfolders, e.g. Sonic or Pokemon/Regional.")
    query: str = Field("", max_length=120, description="Every figure whose name or collection contains this text (narrows group when both are given).")
    colors: int = Field(0, ge=0, le=16, description="Shared palette size. Zero uses the setting.")
    wish: str = Field("", max_length=500, description="An instruction for every figure of the batch, in words.")
    name: str = Field("", max_length=120)
    skip_colored: Optional[bool] = Field(None, description="Leave out figures that already have colours (default: yes for a collection, no for a list of ids).")


class BatchId(BaseModel):
    batch_id: str


class BatchRetryArgs(BatchId):
    figure_id: str = Field("", description="Omit to queue every failed or stopped figure again.")
    wish: Optional[str] = Field(None, max_length=500, description='What to do differently this time, in words ("boots in red").')
    colors: int = Field(0, ge=0, le=16, description="Another palette size for this figure. Zero keeps the batch's.")


class BatchReviewArgs(BatchId):
    figure_id: str
    verdict: Literal["accepted", "rejected", ""] = Field(..., description="accepted figures are the ones batch_export writes. Empty puts it back to review.")
    note: str = Field("", max_length=500)


class BatchExportArgs(BatchId):
    formats: Optional[list[str]] = Field(None, description="As in result_export. Default: the setting export_formats.")
    folder: str = Field("", max_length=1000, description="One folder for the batch, with a subfolder per collection (default: a Multicolor folder next to each figure).")
    again: bool = Field(False, description="Also write the figures this batch already exported.")


class JobId(BaseModel):
    job_id: str = Field(..., min_length=1, max_length=64)


class ScanArgs(BaseModel):
    refresh: bool = Field(False, description="Walk the folders again instead of using the last listing.")
    query: str = Field("", max_length=120, description="Only figures whose name or group contains this text.")
    group: str = Field("", max_length=300, description="Only figures of this group (the folder inside a library folder, e.g. Sonic or Pokemon/Regional).")
    limit: int = Field(80, ge=1, le=500)
    offset: int = Field(0, ge=0)


class FigureId(BaseModel):
    figure_id: str = Field(..., pattern=r"^[a-f0-9]{24}$")


class CreateArgs(BaseModel):
    source: str = Field(..., min_length=1, max_length=1000, description="Path to the figure: an STL, a painted 3MF or a model with colour (GLB, OBJ).")
    name: str = Field("", max_length=120)
    copy_file: bool = Field(False, description="Keep a copy of the file with the project, for one that may be deleted where it is.")


class CatalogueArgs(ProjectId):
    atlas_uri: str = Field("", description="Shared project address. Omit to use the project's linked destination.")


class ProductionPlanArgs(CatalogueArgs):
    quantity: int = 1
    requested_by: date


class VariantArgs(ProjectId):
    name: str = Field("", description="Name of the new colouring variant.")


class RenameArgs(ProjectId):
    name: str = Field(..., min_length=1, max_length=120)


class SourceAddArgs(ProjectId):
    path: str = Field(..., min_length=1, max_length=1000, description="A textured model (.obj, .glb, .gltf, .dae, .fbx, .blend), a picture (.png, .jpg, .webp) or a folder holding them.")
    name: str = Field("", max_length=120)


class SourceId(ProjectId):
    source_id: str = Field(..., min_length=1, max_length=32)


class ImagePaletteArgs(SourceId):
    count: int = Field(0, ge=0, le=16, description="Number of colours. Zero uses the project setting.")


class ProjectionArgs(SourceId):
    preview: bool = Field(False, description="Only look for the view and say how well the outlines agree; nothing is painted.")
    yaw: Optional[float] = Field(None, ge=-360, le=360, description="Side the picture was taken from in degrees (0 = front, 90 = left), when the figure looks alike from several.")
    pitch: Optional[float] = Field(None, ge=-89, le=89)
    colors: int = Field(0, ge=0, le=16, description="Palette size when the project has none yet. Zero uses the setting.")
    only_unset: bool = Field(False, description="Only paint faces nobody has coloured yet.")
    force: bool = Field(False, description="Paint even when the outlines do not agree (another pose).")


class FindArgs(ProjectId):
    query: str = Field("", max_length=120, description="Text to look for instead of the figure's name.")
    limit: int = Field(40, ge=1, le=200)


class FetchArgs(ProjectId):
    query: str = Field("", max_length=120, description="The character's name, when the figure's own name would not find it.")


class RegionsArgs(ProjectId):
    detail: Optional[int] = Field(None, ge=1, le=5, description="1 = big parts only, 5 = every engraved line. Omit to just list the current regions.")
    max_regions: Optional[int] = Field(None, ge=4, le=250)


class ColorArgs(ProjectId):
    mode: Literal["auto", "model", "ai"] = Field("auto", description="model: colours passed from a textured model source. ai: the vision model reads the references and "
                                                 "assigns colours to regions. auto: model when a source fits the figure, else ai.")
    colors: int = Field(0, ge=0, le=16, description="How many print colours (0 = the setting colors, 4 by default).")
    wish: str = Field("", max_length=500, description='With ai: what the user wants, in words ("shoes in red", "no white, I do not have it").')
    source_id: str = Field("", max_length=32, description="With model: which model source to take the colours from (default: the best fitting).")
    rounds: int = Field(-1, ge=-1, le=6, description="With ai: times the model may review and correct its colouring (-1 = the setting director_rounds).")
    review: bool = Field(False, description="Leave the figure as it is and hand the result over as a proposal: one change per piece and per colour, to keep or discard.")


class PaletteCopyArgs(ProjectId):
    source_project_id: str
    match: Literal["nearest", "position"] = "nearest"


def colours_in(style: Any) -> list[dict[str, str]]:
    """The colours of a style from another app: a list of them, or a name for each one, wherever the style keeps them."""
    found: list[dict[str, str]] = []

    def look(node: Any, name: str = "") -> None:
        if isinstance(node, str):
            if re.fullmatch(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", node.strip()):
                digits = node.strip()[1:]
                full = "".join(c * 2 for c in digits) if len(digits) == 3 else digits[:6]
                if all(c["value"].lower() != f"#{full}".lower() for c in found):
                    found.append({"value": f"#{full}", **({"name": name} if name else {})})
        elif isinstance(node, list):
            for part in node:
                look(part)
        elif isinstance(node, dict):
            own = next((node[k] for k in ("value", "hex", "$value", "color") if isinstance(node.get(k), str)), None)
            if own is not None:
                return look(own, str(node.get("name") or name))
            for key, part in node.items():
                look(part, "" if isinstance(part, (dict, list)) else str(key).replace("_", " ").replace("-", " "))
    look(style)
    return found


class PaletteApplyArgs(ProjectId):
    style: Optional[dict[str, Any]] = Field(None, description='A style/json palette, in any of its shapes: {"colors": [{"name", "value": "#rrggbb"}]}, {"colors": {"accent": "#rrggbb"}} or {"palette": ["#rrggbb"]}.')
    colors: Optional[list[dict[str, Any]]] = Field(None, max_length=64, description='The colours themselves: [{"name", "value": "#rrggbb"}]. At most 16 are used.')
    match: Literal["nearest", "position"] = Field("nearest", description="nearest: what is painted takes the most alike new colour. position: colour 1 becomes colour 1.")


class VersionSaveArgs(ProjectId):
    name: str = Field("", max_length=120)


class VersionArgs(ProjectId):
    version_id: str


class BenchSetArgs(ProjectId):
    version_id: str = Field("", description="Saved version that is the truth of this figure, coloured by hand.")
    remove: bool = Field(False, description="Take the figure out of the bench.")


class BenchRunArgs(BaseModel):
    name: str = Field("", max_length=120)
    wish: str = Field("", max_length=500)
    rounds: int = Field(-1, ge=-1, le=6)


class BenchResultArgs(BaseModel):
    run_id: str


class PaletteColor(BaseModel):
    hex: Optional[str] = Field(None, max_length=9, description="#rrggbb")
    name: Optional[str] = Field(None, max_length=40)


class PaletteArgs(ProjectId):
    colors: Optional[list[Optional[PaletteColor]]] = Field(None, max_length=16, description="Changes by position (null leaves a colour as it is); positions past the end add colours.")
    count: Optional[int] = Field(None, ge=1, le=16, description="Bring the palette to this many colours: fewer merges the most alike; more adds spare ones. "
                                 "When the colours came from a model, they are chosen again from it.")
    merge: Optional[list[int]] = Field(None, min_length=2, max_length=2, description="[keep, remove]: everything painted with the second becomes the first.")
    base: Optional[int] = Field(None, ge=0, le=15, description="Make this colour number 1 (the object's own, the one unpainted triangles take).")


class Brush(BaseModel):
    points: list[list[float]] = Field(..., min_length=1, max_length=400, description="Spots on the surface, [x, y, z] in the figure's units.")
    radius_mm: float = Field(1.0, gt=0, le=200, description="In the units of the figure's file, or of the printed figure with at_print_size.")
    at_print_size: bool = Field(False, description="radius_mm is in millimetres of the printed figure (its print height).")
    normals: Optional[list[list[float]]] = Field(None, max_length=400, description="Surface direction at each spot, so the back of a thin part is not painted.")


class PaintArgs(ProjectId):
    color: int = Field(..., ge=0, le=15, description="Palette index.")
    regions: Optional[list[int]] = Field(None, max_length=250, description="Fill these whole regions (numbers as figure_look what=regions shows them).")
    faces: Optional[list[int]] = Field(None, max_length=200, description="Fill the single-colour patch around each of these faces (a bucket fill).")
    brush: Optional[Brush] = None
    everything: bool = Field(False, description="Paint the whole figure.")
    only_unset: bool = Field(False, description="Only touch faces nobody has coloured yet.")


class CleanArgs(ProjectId):
    min_patch: Optional[float] = Field(None, ge=0, le=20, description="Patches narrower than this share of the figure's size (% of its diagonal) join their surroundings (default: the setting; 0 keeps everything).")
    smooth: Optional[int] = Field(None, ge=0, le=12, description="Passes that straighten colour borders.")
    min_detail_mm: Optional[float] = Field(None, ge=0, le=100, description="Instead of min_patch: the narrowest patch kept, in millimetres of the printed figure.")


class LoosePart(BaseModel):
    part: str = Field(..., min_length=1, max_length=1000, description="Name of one of the figure's loose pieces (project_get print_setup.parts) or the path of another STL.")
    color: Optional[int] = Field(None, ge=0, le=15, description="Palette index it is printed in. Null leaves it out of the files.")


class PrintSetupArgs(ProjectId):
    height_mm: Optional[float] = Field(None, ge=0, le=5000, allow_inf_nan=False, description="Height this figure is printed at. Zero goes back to the setting print_height_mm.")
    parts: Optional[list[LoosePart]] = Field(None, max_length=40, description="Loose pieces that go in the same 3MF as objects of one colour. Pieces not named stay as they were.")


class LookArgs(ProjectId):
    what: Literal["color", "print", "regions", "clay", "model", "compare", "sources", "original"] = Field(
        "color", description="color: the palette colours. print: the surface as it is exported, with smooth colour borders. regions: numbered regions. clay: the bare sculpt. "
        "model: the colours as they came from the textured model, before reducing. compare: original next to current colour. original: the saved origin of a variant or received mesh. sources: reference pictures.")
    view: str = Field("iso", description="One of: " + ", ".join(VIEWS))
    views: Optional[list[str]] = Field(None, max_length=6, description="Several views in one picture (e.g. front, left, back, right).")
    yaw: Optional[float] = Field(None, ge=-360, le=360, description="Degrees around the figure instead of a named view (0 = front).")
    pitch: Optional[float] = Field(None, ge=-89, le=89)
    size: int = Field(900, ge=200, le=1600)
    region: Optional[list[float]] = Field(None, min_length=4, max_length=4, description="[x, y, z, radius] in the figure's units: zoom on that spot.")
    numbers: Optional[bool] = Field(None, description="With regions: write each region's number (default true).")


class ExportArgs(ProjectId):
    formats: Optional[list[Literal["bambu", "orca", "prusa", "color", "obj", "stl", "parts", "parts-bambu", "parts-prusa", "parts-stl"]]] = Field(
        None, description="bambu: painted project 3MF. orca: painted 3MF for Hub slicing with external presets. "
        "prusa: painted 3MF for PrusaSlicer. color: standard-colour 3MF. obj: OBJ + MTL. "
        "stl: one STL per colour (open surfaces, for painting guides). parts: multicolour 3MF with one closed solid per colour as its own mesh object "
        "(standard 3MF). parts-bambu / parts-prusa: the same solids as the parts of one object in Bambu Studio / OrcaSlicer or PrusaSlicer, each with the "
        "filament of its colour. parts-stl: each of those solids as its own closed STL, in place, to print by pieces and assemble. Default: the setting export_formats.")
    folder: str = Field("", max_length=1000, description="Where to write (default: a Multicolor folder next to the figure).")
    variants: bool = Field(True, description="Also write the figure's variants (flat, pivot) with the same colours.")
    repair: Optional[bool] = Field(None, description="Before writing the parts files, drop repeated and empty faces and dust, make every piece face outwards "
                                   "and close open rims (default: the setting repair, on).")
    split: bool = Field(False, description="Also write each separate piece of the figure (a base, glasses, a loose part) as its own STL standing on the plate.")
    skin_depth: Optional[float] = Field(None, ge=0.2, le=20, description="How deep each colour goes in the parts files, in % of the figure's size "
                                        "(default: the setting skin_depth, 2); thinner wherever the figure is thin.")

    height_mm: Optional[float] = Field(None, gt=0, allow_inf_nan=False, description="Export height in millimetres for this time (default: the project's print height, then the setting). Scales every printed piece proportionally.")
    smooth_borders: Optional[bool] = Field(None, description="Cut the triangles on the colour borders so the line runs smooth; the surface does not move "
                                           "(default: the setting borders, which does it on coarse meshes).")


class PrintCheckArgs(ProjectId):
    repair: bool = Field(False, description="Also say what the automatic repair would leave (nothing is written).")


class SettingsArgs(BaseModel):
    changes: dict[str, Any] = Field(..., description="Any of: " + ", ".join(DEFAULT_SETTINGS))


def _scan(s: Services, a: ScanArgs) -> dict[str, Any]:
    lib = s.library(a.refresh)
    entries = lib["entries"]
    q, g = a.query.lower().strip(), a.group.lower().strip()
    if q:
        entries = [e for e in entries if q in e["name"].lower() or q in e["group"].lower()]
    if g:
        entries = [e for e in entries if e["group"].lower() == g or e["group"].lower().startswith(g + "/")]
    groups: dict[str, int] = {}
    for e in lib["entries"]:
        groups[e["group"]] = groups.get(e["group"], 0) + 1
    return {"count": len(entries), "entries": entries[a.offset:a.offset + a.limit], "groups": groups, "dirs": lib["dirs"], "missing": lib["missing"],
            "hint": "" if lib["dirs"] else "No hay carpetas de biblioteca: añade una con settings_set {\"library_dirs\": [...]}."}


def _look(s: Services, a: LookArgs) -> dict[str, Any]:
    data = s.look(a.project_id, a.what, a.view, a.yaw, a.pitch, a.size, a.region, a.numbers, a.views)
    return {"what": a.what, "view": a.views or a.view, "_image": _img(data)}


def _source_look(s: Services, a: SourceId) -> dict[str, Any]:
    return {"source_id": a.source_id, "_image": _img(s.source_picture(a.project_id, a.source_id))}


def _settings_set(s: Services, a: SettingsArgs) -> dict[str, Any]:
    out = s.settings.update(a.changes)
    s.forget_listings()
    return out


LINK_HEALTH = "nikias_link_health"


TOOLS = [
    Tool(LINK_HEALTH, _d("Check the HTTP tool connection. Comprobar la conexión HTTP de herramientas."),
         Empty, ann(read_only=True), lambda svc, args: {"ok": True, "app": APP_ID, "version": __version__}),
    Tool("status", _d("Version, whether the vision model and Blender are reachable, the library folders and the jobs in progress."), Empty,
         ann(read_only=True), lambda s, a: s.status()),
    Tool("library_scan", _d("The print figures (STL) in the user's library folders, with their variants and loose pieces.",
                            "A figure's 'flat' and 'pivot' cuts and its base are listed inside it, not as figures.", "biblioteca, figuras, listar"),
         ScanArgs, ann(read_only=True), _scan),
    Tool("library_get", _d("Find a library figure by the opaque ID in its family address."), FigureId,
         ann(read_only=True), lambda s, a: s.library_figure(a.figure_id)),
    Tool("project_create", _d("Open an STL or 3MF as a project and cut it into regions. A painted 3MF keeps its face colours and palette. Opening the same file again returns its project.",
                              synonyms="abrir figura, nuevo proyecto"), CreateArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: s.create_project(a.source, a.name, a.copy_file), timeout_s=600),
    Tool("family_send_export", _d("Send a 3MF export to a shared project or catalogue it in the model library."),
         FamilySendArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: family_actions.send_export(s, a.project_id, a.export_id, a.filename, a.destination), timeout_s=900),
    Tool("publish_to_memory", _d("Publish a project or export with its family address, palette and dimensions."),
         MemoryPublishArgs, ann(draft_safe=True, idempotent=True), lambda s, a: family_actions.publish(s, a.project_id, a.export_id)),
    Tool("family_find", _d("Find shared projects or their files that can be opened as figures or references."),
         FamilyFindArgs, ann(read_only=True), lambda s, a: family_actions.find_shared(a.project_uri, a.query, a.kind, a.offset)),
    Tool("family_import", _d("Open a shared family file as a figure, or attach a shared file to an existing project as a reference."),
         FamilyImportArgs, ann(draft_safe=True, idempotent=True), lambda s, a: family_actions.import_file(s, a.uri, a.project_id),
         timeout_s=900),
    Tool("colour_mesh", _d("Receive a versioned family mesh with ordered face regions, units and a starting palette."),
         mesh_delivery.MeshDelivery, ann(draft_safe=True, idempotent=True), mesh_delivery.receive, timeout_s=900),
    Tool("family_delivery_get", _d("Read the confirmed result of a family mesh delivery by request ID."),
         mesh_delivery.DeliveryId, ann(read_only=True), lambda s, a: mesh_delivery.delivery_get(s, a.request_id)),
    Tool("variant_catalogue", _d("Catalogue this colour variant with its geometry, preview and family source."),
         CatalogueArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: variant_handoffs.catalogue(s, a.project_id, a.atlas_uri), timeout_s=900),
    Tool("production_parts", _d("List the printable pieces of a figure with their stable part IDs."),
         ProjectId, ann(read_only=True), lambda s, a: {"parts": variant_handoffs.production_parts(s, a.project_id)}),
    Tool("variant_plan", _d("Send the figure's pieces, lot quantity and requested date to the production planner."),
         ProductionPlanArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: variant_handoffs.plan(s, a.project_id, a.atlas_uri, a.quantity, a.requested_by.isoformat())),
    Tool("variant_create", _d("Create an independently editable colour variant with the same geometry, regions and reference files."),
         VariantArgs, ann(draft_safe=True), lambda s, a: s.create_variant(a.project_id, a.name)),
    Tool("project_list", _d("The projects, newest first."), Empty, ann(read_only=True), lambda s, a: {"projects": s.projects()}),
    Tool("project_get", _d("A project: its figure, references, palette (with area, share and patches per colour) and what the vision model decided."),
         ProjectId, ann(read_only=True), lambda s, a: s.project(a.project_id)),
    Tool("project_rename", _d("Rename a project."), RenameArgs, ann(draft_safe=True, idempotent=True), lambda s, a: s.rename_project(a.project_id, a.name)),
    Tool("project_delete", _d("Delete a project and its colouring (the figure and anything exported are not touched)."), ProjectId, ann(destructive=True),
         lambda s, a: s.delete_project(a.project_id)),
    Tool("source_find", _d("Look in the reference folders for textured models and pictures named like the figure.", synonyms="buscar referencias, texturas"),
         FindArgs, ann(read_only=True), lambda s, a: s.find_sources(a.project_id, a.query, a.limit)),
    Tool("source_add", _d("Add a colour reference to the project: a textured model, a picture or a folder.",
                          "A model is laid over the figure by itself; the result says how well it fits (fit, good). FBX and .blend go through Blender, "
                          "with the saved pose applied.", "añadir referencia, textura, modelo, imagen"),
         SourceAddArgs, ann(draft_safe=True), lambda s, a: s.add_source(a.project_id, a.path, a.name), timeout_s=900),
    Tool("source_fetch", _d("Look the character up on the web by the figure's name and collection and keep the picture found as a reference.",
                            "Pokémon take their official artwork; other collections their wiki (setting wikis), else the encyclopedia. The result "
                            "says which page it came from; remove it with source_remove if it is not the character.", "buscar imagen, referencia de internet, arte oficial"),
         FetchArgs, ann(draft_safe=True, open_world=True), lambda s, a: s.fetch_reference(a.project_id, a.query), timeout_s=120),
    Tool("source_remove", _d("Take a reference out of the project (the file it came from is not touched)."), SourceId, ann(draft_safe=True, idempotent=True),
         lambda s, a: s.remove_source(a.project_id, a.source_id)),
    Tool("source_look", _d("See a reference: the picture, or the textured model from four sides once laid over the figure."), SourceId, ann(read_only=True),
         _source_look, capped=False),
    Tool("regions_set", _d("The regions of the figure with their size and current colour; with detail, cut the figure again coarser or finer.",
                           "Colours already painted stay where they are.", "regiones, segmentar, detalle"), RegionsArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: s.set_regions(a.project_id, a.detail, a.max_regions) if (a.detail or a.max_regions) else s.regions(a.project_id), timeout_s=600),
    Tool("color_start", _d("Colour the figure in the background from its references. Returns a job id for job_status.",
                           "Replaces the current colouring (paint_undo brings it back).", "colorear, pintar con IA, pasar texturas"),
         ColorArgs, ann(draft_safe=True), lambda s, a: s.start_color(a.project_id, a.mode, a.colors, a.wish, a.source_id, a.rounds, a.review)),
    Tool("batch_start", _d("Queue figures for colouring: a list of ids, or a whole collection of the library (group) in one call.",
                           "The queue is kept on disk and goes on after a restart. Review the results with batch_review and write the accepted ones with batch_export.",
                           "lote, colección entera, cola"),
         BatchStartArgs, ann(draft_safe=True), lambda s, a: s.batches.start(a.figure_ids, a.group, a.query, a.colors, a.wish, a.name, a.skip_colored), timeout_s=900),
    Tool("batch_list", _d("The colouring batches, newest first, with how many figures are waiting, done, to review and accepted."),
         Empty, ann(read_only=True), lambda s, a: {"batches": s.batches.list()}),
    Tool("batch_status", _d("Read a colouring batch, with progress, errors, review and export for each figure."),
         BatchId, ann(read_only=True), lambda s, a: s.batches.read(a.batch_id)),
    Tool("batch_review", _d("Accept or reject the colouring of one figure of a batch. See it first with figure_look.", synonyms="aceptar, revisar lote"),
         BatchReviewArgs, ann(draft_safe=True, idempotent=True), lambda s, a: s.batches.review(a.batch_id, a.figure_id, a.verdict, a.note)),
    Tool("batch_retry", _d("Colour a figure of a batch again, with another instruction if given, or every failed one when no figure is named.",
                           "The colouring it had is kept as a version of its project."),
         BatchRetryArgs, ann(draft_safe=True), lambda s, a: s.batches.retry(a.batch_id, a.figure_id, a.wish, a.colors), timeout_s=600),
    Tool("batch_cancel", _d("Stop a batch: the figures still waiting are left as cancelled and batch_retry can queue them again."),
         BatchId, ann(draft_safe=True, idempotent=True), lambda s, a: s.batches.cancel(a.batch_id)),
    Tool("batch_export", _d("Write the files of every accepted figure of a batch in the background.", synonyms="exportar aceptadas"),
         BatchExportArgs, ann(draft_safe=True), lambda s, a: s.batches.export(a.batch_id, a.formats, a.folder, a.again), timeout_s=900),
    Tool("batch_delete", _d("Forget a batch. Its projects, colours and exported files stay."), BatchId, ann(destructive=True),
         lambda s, a: s.batches.delete(a.batch_id)),
    Tool("job_status", _d("State of a job: queued, running (stage and progress), done (with result), cancelled or error."), JobId, ann(read_only=True),
         lambda s, a: s.job(a.job_id)),
    Tool("job_cancel", _d("Cancel a queued or running job; it stops at its next step and the previous colouring stays."), JobId, ann(draft_safe=True),
         lambda s, a: s.cancel_job(a.job_id)),
    Tool("palette_set", _d("Change the palette: colours, names, how many, merge two or choose the base.",
                           synonyms="paleta, colores"), PaletteArgs, ann(draft_safe=True),
         lambda s, a: s.set_palette(a.project_id, [c.model_dump(exclude_none=True) if c else None for c in a.colors] if a.colors is not None else None,
                                    a.count, a.merge, a.base)),
    Tool("palette_from_image", _d("Extract a palette from a project reference and remap painted faces to the nearest new colour."),
         ImagePaletteArgs, ann(draft_safe=True), lambda s, a: s.palette_from_image(a.project_id, a.source_id, a.count)),
    Tool("source_project", _d("Project a reference picture onto the figure: finds the view whose outline matches the character's and paints the faces seen from there.",
                              "Brings drawings no fold marks (spots, logos, eyes). Needs the same pose: camera.agreement says how well the outlines agree (good from 0.86). "
                              "Faces out of sight keep their colour. paint_undo takes it back.", "proyectar imagen, silueta, cámara"),
         ProjectionArgs, ann(draft_safe=True), lambda s, a: s.project_source(a.project_id, a.source_id, preview=a.preview, yaw=a.yaw, pitch=a.pitch, colors=a.colors,
                                                                             only_unset=a.only_unset, force=a.force), timeout_s=600),
    Tool("palette_copy", _d("Copy a named palette from another project and remap painted faces by nearest colour or matching slot."),
         PaletteCopyArgs, ann(draft_safe=True), lambda s, a: s.copy_palette(a.project_id, a.source_project_id, a.match)),
    Tool("palette_apply", _d("Use a palette that comes from a photo, a brand or another app: painted faces take their nearest new colour.",
                             "Give style (style/json) or colors.", "usar paleta, colores de una foto"),
         PaletteApplyArgs, ann(draft_safe=True), lambda s, a: s.apply_colours(a.project_id, a.colors or colours_in(a.style), a.match)),
    Tool("version_list", _d("List the saved colouring versions of a project."), ProjectId, ann(read_only=True),
         lambda s, a: {"versions": s.versions(a.project_id)}),
    Tool("version_save", _d("Save the current face colours and palette as a named version."), VersionSaveArgs,
         ann(draft_safe=True), lambda s, a: s.save_version(a.project_id, a.name)),
    Tool("version_compare", _d("Compare a saved version with the current face colours and palette."), VersionArgs,
         ann(read_only=True), lambda s, a: s.compare_version(a.project_id, a.version_id)),
    Tool("bench_list", _d("The figures coloured by hand that the colouring is measured against, and the runs with their score."), Empty, ann(read_only=True),
         lambda s, a: bench.listing(s)),
    Tool("bench_set", _d("Use a saved version of a project as the truth of that figure in the bench, or take it out."), BenchSetArgs,
         ann(draft_safe=True, idempotent=True), lambda s, a: bench.keep(s, a.project_id, a.version_id, a.remove)),
    Tool("bench_run", _d("Colour a copy of every figure of the bench with the vision model in the background, to measure it.", synonyms="evaluar coloreado"), BenchRunArgs,
         ann(draft_safe=True), lambda s, a: bench.run(s, a.name, a.wish, a.rounds), timeout_s=900),
    Tool("bench_result", _d("The share of the surface that came out in the right colour, per figure and per colour."), BenchResultArgs, ann(read_only=True),
         lambda s, a: bench.result(s, a.run_id)),
    Tool("version_restore", _d("Restore the face colours and palette from a saved version."), VersionArgs,
         ann(draft_safe=True), lambda s, a: s.restore_version(a.project_id, a.version_id)),
    Tool("paint", _d("Paint with a palette colour: whole regions, the patch around some faces, brush spots, or everything.", synonyms="pintar, rellenar, pincel"),
         PaintArgs, ann(draft_safe=True), lambda s, a: s.paint(a.project_id, a.color, a.regions, a.faces, a.brush.model_dump() if a.brush else None,
                                                                a.everything, a.only_unset)),
    Tool("paint_undo", _d("Take back the last change to the colouring and its palette (up to 20 steps, also after a restart)."), ProjectId, ann(draft_safe=True), lambda s, a: s.undo(a.project_id)),
    Tool("clean", _d("Straighten colour borders and absorb patches too small to print.", synonyms="limpiar islas, suavizar bordes"), CleanArgs,
         ann(draft_safe=True), lambda s, a: s.clean(a.project_id, a.min_patch, a.smooth, a.min_detail_mm), timeout_s=300),
    Tool("figure_look", _d("See the figure: clay, numbered regions, colours, or clay next to colour; any view or a close-up.",
                           synonyms="ver figura, render, comparar"), LookArgs, ann(read_only=True), _look, timeout_s=300, capped=False),
    Tool("result_export", _d("Write painted 3MF, standard-colour 3MF, OBJ, solid colour parts and the palette. Check material_checks for face and solid assignments read back from each 3MF. Use formats=['orca'] for Hub slicing with filament presets in palette order.",
                             synonyms="exportar, 3MF, multicolor, guardar"), ExportArgs, ann(draft_safe=True),
         lambda s, a: s.export(a.project_id, a.formats, a.folder, a.variants, a.repair, a.split, a.skin_depth, a.height_mm, a.smooth_borders), timeout_s=900, capped=False),
    Tool("print_setup", _d("Set the height a figure is printed at and which loose pieces (base, glasses) go in its 3MF, each in a palette colour.",
                           "With a print height, min_detail_mm and brushes at_print_size work in millimetres of the printed figure.", "altura de impresión, peana, piezas sueltas"),
         PrintSetupArgs, ann(draft_safe=True, idempotent=True),
         lambda s, a: print_setup.set_up(s, a.project_id, a.height_mm, [p.model_dump() for p in a.parts] if a.parts is not None else None)),
    Tool("print_check", _d("Is the figure printable as it is: open edges, edges shared by more than two faces, faces turned the wrong way, shells pointing inwards, "
                           "repeated and empty faces, dust, and the loose pieces with which of them would hang in the air. With repair, also what the automatic "
                           "repair leaves.", synonyms="imprimible, estanco, normales, piezas flotantes, reparar malla"), PrintCheckArgs, ann(read_only=True),
         lambda s, a: s.print_check(a.project_id, a.repair), timeout_s=300),
    Tool("settings_get", _d("Settings: library, reference and photo folders, colours per figure, region detail, smallest patch, web references, export formats."),
         Empty, ann(read_only=True), lambda s, a: s.settings.get()),
    Tool("settings_set", _d("Change settings (library_dirs: folders with the figures; reference_dirs: where textured models and pictures are looked for; "
                            "min_patch: smallest patch of colour kept, in % of the figure's size; web_references: fetch a picture of the character when a figure has none)."), SettingsArgs, ann(draft_safe=True, idempotent=True), _settings_set),
]

TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def tool_catalog() -> list[dict[str, Any]]:
    return _catalog(TOOLS)


def call_tool(svc: Services, name: str, arguments: Optional[dict[str, Any]], caller: str = "agent") -> Any:
    return _call_tool(TOOLS_BY_NAME, svc, name, arguments)
