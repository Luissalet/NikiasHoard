"""Reopen the 3MF files written by this studio and check digital material assignments."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

import numpy as np

from . import export, loose_parts, threemf_read as reader

BAMBU_CONFIG = "Metadata/model_settings.config"
PRUSA_CONFIG = "Metadata/Slic3r_PE_model.config"


def _extruder(node):
    return int(node.find("metadata[@key='extruder']").attrib["value"]) - 1


def _faces(obj):
    return np.frombuffer(obj["F"], dtype=np.int32).reshape(-1, 3)


def _volumes(archive, oid, lengths, problems):
    """Prusa volume ranges are inclusive and refer to a single concatenated mesh."""
    root = ET.fromstring(archive.read(PRUSA_CONFIG))
    volumes = root.find(f"object[@id='{oid}']").findall("volume")
    first = 0
    slots = []
    for volume, length in zip(volumes, lengths, strict=True):
        if (int(volume.get("firstid")), int(volume.get("lastid"))) != (first, first + length - 1):
            problems.add("volume_ranges")
        slots.append(_extruder(volume))
        first += length
    return slots


def _bambu(archive, top, oid, problems):
    root = ET.fromstring(archive.read(BAMBU_CONFIG))
    owner = root.find(f"object[@id='{oid}']")
    default = _extruder(owner)
    parts = {part.get("id"): part for part in owner.findall("part")}
    objects = reader._model(archive, "3D/Objects/object_1.model")["objects"]
    order = []
    for path, ref, _ in top["objects"][oid]["components"]:
        if path != "/3D/Objects/object_1.model":
            problems.add("components")
        order.append(ref)
    if order != [str(i + 1) for i in range(len(order))] or set(order) != set(objects) or set(order) != set(parts):
        problems.add("components")
    return [(objects[ref], parts[ref]) for ref in order], default


def _paint(archive, top, oid, fmt, faces, palette, problems):
    obj = top["objects"][oid]
    if fmt in ("bambu", "orca"):
        [(obj, part)], default = _bambu(archive, top, oid, problems)
        if part.find("metadata[@key='extruder']") is not None:
            default = _extruder(part)
    elif fmt == "prusa":
        [default] = _volumes(archive, oid, [len(faces)], problems)
    if not np.array_equal(_faces(obj), faces):
        problems.add("triangles")
    if fmt == "color":
        if (obj["triangle_groups"] != {top["groups"]["color"]} or obj["pid"] != top["groups"]["color"]
                or obj["kinds"] or obj.get("vertex_colors")):
            problems.add("color_group")
        slots = np.asarray(obj["pids"], dtype=np.int32)
    else:
        expected_kind = "mmu" if fmt == "prusa" else "paint"
        if obj["kinds"] - {expected_kind} or obj["triangle_groups"] or obj.get("vertex_colors"):
            problems.add("paint_encoding")
        codes = {export.paint_code(k + 1): k for k in range(1, len(palette))}
        codes[None] = default
        slots = np.fromiter((codes.get(c, -1) for c in obj["codes"]), dtype=np.int32)
    return slots


def _solids(archive, top, oid, fmt, parts, palette, problems, pieces=()):
    owner = top["objects"][oid]
    if fmt == "parts-prusa":
        slots = _volumes(archive, oid, [len(f) for _, _, f in parts], problems)
        faces = _faces(owner)
        start = offset = 0
        for _, vertices, triangles in parts:
            if not np.array_equal(faces[start:start + len(triangles)], triangles + offset):
                problems.add("triangles")
            start += len(triangles)
            offset += len(vertices)
        if start != len(faces):
            problems.add("triangles")
        objects = [owner]
    else:
        if fmt == "parts-bambu":
            bindings, _ = _bambu(archive, top, oid, problems)
            objects = [obj for obj, _ in bindings]
            slots = [_extruder(part) for _, part in bindings]
        else:
            used = sorted({k for k, _, _ in parts} | {piece.color for piece in pieces})
            colors = [value.lower() for value in top["materials"]]
            if colors != [palette[k] + "ff" for k in used]:
                problems.add("palette")
            if [ref for _, ref, _ in owner["components"]] != [str(i + 2) for i in range(len(parts))]:
                problems.add("components")
            objects = [top["objects"][ref] for _, ref, _ in owner["components"]]
            slots = []
            for obj in objects:
                if obj["pid"] != top["groups"]["base"]:
                    problems.add("base_material")
                index = int(obj["pindex"])
                slots.append(used[index] if 0 <= index < len(used) else -1)
        for obj, (_, _, triangles) in zip(objects, parts, strict=True):
            if not np.array_equal(_faces(obj), triangles):
                problems.add("triangles")
    if any(obj["triangle_groups"] or obj["kinds"] or any(p is not None for p in obj["pids"]) for obj in objects):
        problems.add("overrides")
    return np.asarray(slots, dtype=np.int32)

def check(path: Path, fmt: str, entries: list[dict], unpainted: int, *, faces=None, labels=None, parts=None, pieces=()) -> dict:
    """Compare face/solid order as well as counts. No slicer or external preset is involved."""
    palette = [entry["hex"].lower() for entry in entries]
    expected = np.asarray([k for k, _, _ in parts] if parts is not None else labels, dtype=np.int32)
    result = {"file": path.name, "format": fmt, "unit": "solids" if parts is not None else "faces",
              "unpainted_faces": unpainted, "verified": False}
    problems = set()
    try:
        with ZipFile(path) as archive:
            top = reader._model(archive, reader.MAIN)
            oid, _ = top["items"][0]
            if pieces or len(top["items"]) > 1:
                result["loose_parts"] = loose_parts.check(archive, top, list(pieces), fmt, palette, problems)
            if fmt == "color":
                if [color.lower() for color in top["colors"]] != [c + "ff" for c in palette]:
                    problems.add("palette")
            elif fmt != "parts" and reader._palette(archive, set(archive.namelist()), top, fmt) != palette:
                problems.add("palette")
            if parts is None:
                actual = _paint(archive, top, oid, fmt, faces, palette, problems)
            else:
                actual = _solids(archive, top, oid, fmt, parts, palette, problems, pieces)
    except (OSError, BadZipFile, ET.ParseError, KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
        return {**result, "problems": ["unreadable"]}
    if len(actual) != len(expected):
        problems.add("count")
    if np.any((actual < 0) | (actual >= len(palette))):
        problems.add("invalid_material")
    common = min(len(actual), len(expected))
    changed = np.flatnonzero(actual[:common] != expected[:common])
    if len(changed):
        problems.add("assignment")
    result["differences"] = int(len(changed) + abs(len(actual) - len(expected)))
    result["examples"] = [{"number": int(i) + 1, "expected": int(expected[i]) + 1, "actual": int(actual[i]) + 1}
                          for i in changed[:5]]
    result["colors"] = [{"slot": i + 1, "hex": color, "expected": int((expected == i).sum()), "actual": int((actual == i).sum())}
                        for i, color in enumerate(palette)]
    if parts is None:
        for color in result["colors"]:
            color["painted"] = color["expected"] - (unpainted if color["slot"] == 1 else 0)
    return {**result, "verified": not problems, "problems": sorted(problems)}
