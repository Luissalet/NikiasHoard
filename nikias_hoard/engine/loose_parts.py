"""Loose pieces of a figure (its base, its glasses) in the same 3MF, each as an object of one palette colour.

The writers of ``export`` and ``export_parts`` make the files of the figure; ``add`` puts the pieces beside it on the
plate, in the words of each program: an object whose filament is its colour (Bambu Studio / OrcaSlicer and PrusaSlicer)
or a standard object of that colour."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import quoteattr

import numpy as np

FIRST_ID = 5001             # far from the ids the figure and its solids use
SLOT_NS = "urn:nikias-hoard:print-colour:1"


@dataclass
class Piece:
    """One loose piece: name, mesh (own coordinates, already at print size) and palette index."""
    name: str
    P: np.ndarray
    F: np.ndarray
    color: int


def standing(P: np.ndarray) -> np.ndarray:
    lo, hi = P.min(0), P.max(0)
    return P - np.array([0.5 * (lo[0] + hi[0]), 0.5 * (lo[1] + hi[1]), lo[2]])


def arrange(figure: np.ndarray, pieces: list[Piece]) -> list[tuple[float, float]]:
    """Where each piece goes: in a row to the right of the figure (which is centred on the plate), not touching."""
    ext = figure.max(0) - figure.min(0)
    gap = max(0.06 * float(np.linalg.norm(ext)), 2.0)
    x = 0.5 * float(ext[0]) + gap
    out = []
    for piece in pieces:
        w = float(piece.P[:, 0].max() - piece.P[:, 0].min())
        out.append((x + 0.5 * w, 0.0))
        x += w + gap
    return out


def _into(text: str, before: str, extra: str, last: bool = False) -> str:
    at = text.rindex(before) if last else text.index(before)
    return text[:at] + extra + text[at:]


def add(files: dict[str, str], pieces: list[Piece], places: list[tuple[float, float]], dialect: str) -> dict[str, str]:
    """The files of a 3MF with the pieces in it. ``dialect``: any of ``export.DIALECTS`` or ``export_parts.PART_DIALECTS``."""
    from .export import PLATE_CENTRE, _triangles, _uuid, _vertices, paint_code

    if not pieces:
        return files
    files = dict(files)
    main = files["3D/3dmodel.model"]
    bambu = dialect in ("bambu", "orca", "parts-bambu")
    prusa = dialect in ("prusa", "parts-prusa")
    objects, items = "", ""
    for n, (piece, (x, y)) in enumerate(zip(pieces, places)):
        oid = FIRST_ID + 2 * n
        P = standing(piece.P)
        title = quoteattr(piece.name)
        code = paint_code(piece.color + 1)
        if bambu:
            half = 0.5 * float(P[:, 2].max())
            member = f"3D/Objects/object_{n + 2}.model"
            head = files["3D/Objects/object_1.model"].split("<resources>", 1)[0]
            extra = [f' paint_color="{code}"' if code and dialect != "parts-bambu" else ""] * len(piece.F)
            files[member] = (head + f'<resources>\n<object id="{oid}" p:UUID="{_uuid(oid, 1)}" type="model">\n<mesh>\n<vertices>\n'
                             + _vertices(P - np.array([0.0, 0.0, half])) + "</vertices>\n<triangles>\n" + _triangles(piece.F, extra)
                             + "</triangles>\n</mesh>\n</object>\n</resources>\n<build/>\n</model>\n")
            place = f"1 0 0 0 1 0 0 0 1 {PLATE_CENTRE[0] + x:.6g} {PLATE_CENTRE[1] + y:.6g} {half:.6g}"
            objects += (f'<object id="{oid + 1}" p:UUID="{_uuid(oid + 1, 0)}" type="model">\n<components>\n'
                        f'<component p:path="/{member}" objectid="{oid}" p:UUID="{_uuid(oid, 3)}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n</components>\n</object>\n')
            items += f'<item objectid="{oid + 1}" p:UUID="{_uuid(oid, 2)}" transform="{place}" printable="1"/>\n'
            rels = "3D/_rels/3dmodel.model.rels"
            files[rels] = _into(files[rels], "</Relationships>", f' <Relationship Target="/{member}" Id="rel-{n + 2}" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n')
            config = files["Metadata/model_settings.config"]
            config = _into(config, "  <plate>", f'  <object id="{oid + 1}">\n    <metadata key="name" value={title}/>\n    <metadata key="extruder" value="{piece.color + 1}"/>\n'
                           f'    <part id="{oid}" subtype="normal_part">\n      <metadata key="name" value={title}/>\n'
                           '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
                           f'      <metadata key="extruder" value="{piece.color + 1}"/>\n'
                           '      <mesh_stat edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n    </part>\n  </object>\n')
            config = _into(config, "  </plate>", f'    <model_instance>\n      <metadata key="object_id" value="{oid + 1}"/>\n      <metadata key="instance_id" value="0"/>\n    </model_instance>\n')
            files["Metadata/model_settings.config"] = _into(config, "  </assemble>", f'   <assemble_item object_id="{oid + 1}" instance_id="0" transform="{place}" offset="0 0 0" />\n')
            continue
        place = f"1 0 0 0 1 0 0 0 1 {x:.6g} {y:.6g} 0"
        owner, extra = "", ""
        if dialect == "color":
            owner, extra = f' pid="1" pindex="{piece.color}"', f' pid="1" p1="{piece.color}"'
        elif dialect == "parts":
            owner = f' pid="1" pindex="{_base_slot(main, piece.color)}"'
        elif dialect == "prusa" and code:
            extra = f' slic3rpe:mmu_segmentation="{code}"'
        objects += (f'<object id="{oid}" name={title} type="model"{owner}>\n<mesh>\n<vertices>\n' + _vertices(P) + "</vertices>\n<triangles>\n"
                    + _triangles(piece.F, [extra] * len(piece.F)) + "</triangles>\n</mesh>\n</object>\n")
        items += f'<item objectid="{oid}" transform="{place}" printable="1"/>\n'
        if prusa:
            config = "Metadata/Slic3r_PE_model.config"
            files[config] = _into(files[config], "</config>", f' <object id="{oid}" instances_count="1">\n  <metadata type="object" key="name" value={title}/>\n'
                                  f'  <metadata type="object" key="extruder" value="{piece.color + 1}"/>\n  <volume firstid="0" lastid="{len(piece.F) - 1}">\n'
                                  f'   <metadata type="volume" key="name" value={title}/>\n   <metadata type="volume" key="volume_type" value="ModelPart"/>\n'
                                  f'   <metadata type="volume" key="extruder" value="{piece.color + 1}"/>\n  </volume>\n </object>\n')
    main = _into(main, "</resources>", objects, last=True)
    files["3D/3dmodel.model"] = _into(main, "</build>", items, last=True)
    return files


def _base_slot(main: str, color: int) -> int:
    """The entry of the base materials that stands for a palette colour (the writer lists only the colours in use)."""
    block = main[main.index("<basematerials"):main.index("</basematerials>")]
    return [int(b.split('"', 1)[0]) for b in block.split('nikias:slot="')[1:]].index(color + 1)


def check(archive, top: dict[str, Any], pieces: list[Piece], fmt: str, palette: list[str], problems: set) -> list[dict[str, Any]]:
    """Open the pieces of a written 3MF again: each with its triangles, standing where it was put and in its colour."""
    from . import threemf_read as reader

    rows = []
    items = top["items"][1:]
    if len(items) != len(pieces):
        problems.add("loose_parts")
    settings = None
    for (oid, transform), piece in zip(items, pieces):
        obj, part = top["objects"][oid], oid
        if obj["components"]:
            path, part, _ = obj["components"][0]
            obj = reader._model(archive, reader._member(path))["objects"][part]
        faces = np.frombuffer(obj["F"], np.int32).reshape(-1, 3)
        P = np.frombuffer(obj["P"], np.float64).reshape(-1, 3)
        z = float(P[:, 2].min()) + float((transform or "0 0 0 0 0 0 0 0 0 0 0 0").split()[11])
        if fmt == "color":
            slot = int(obj["pindex"])
        elif fmt == "parts":
            slot = palette.index(top["materials"][int(obj["pindex"])].lower()[:7])
            slot = piece.color if palette[slot] == palette[piece.color] else slot
        else:
            member = "Metadata/model_settings.config" if fmt in ("bambu", "orca", "parts-bambu") else "Metadata/Slic3r_PE_model.config"
            settings = settings if settings is not None else ET.fromstring(archive.read(member))
            slot = int(settings.find(f"object[@id='{oid}']/metadata[@key='extruder']").get("value")) - 1
        if slot != piece.color or not np.array_equal(faces, piece.F) or abs(z) > 1e-3 * max(float(np.ptp(piece.P[:, 2])), 1.0):
            problems.add("loose_parts")
        rows.append({"name": piece.name, "faces": int(len(faces)), "expected": piece.color + 1, "actual": slot + 1})
    return rows
