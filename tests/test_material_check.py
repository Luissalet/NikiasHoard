from zipfile import ZipFile

import numpy as np
import pytest

from nikias_hoard.engine import export, export_parts, material_check
from .test_app import call, client, two_pieces_with_a_hole


PALETTE = [{"hex": "#ae513f"}, {"hex": "#00a69e"}, {"hex": "#b3cc36"}]
POINTS = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 0, 1]], dtype=float)
FACES = np.array([[0, 1, 2], [1, 2, 3]], dtype=np.int32)


def rewrite(path, member, before, after):
    with ZipFile(path) as archive:
        content = {name: archive.read(name) for name in archive.namelist()}
    assert before in content[member]
    content[member] = content[member].replace(before, after, 1)
    with ZipFile(path, "w") as archive:
        for name, data in content.items():
            archive.writestr(name, data)


@pytest.mark.parametrize("fmt", ["bambu", "orca", "prusa", "color"])
def test_swap_face_materials_preserves_counts_but_fails(tmp_path, fmt):
    original = np.array([0, 1])
    path = export.write_3mf(tmp_path / "figure.3mf", POINTS, FACES, original[::-1], PALETTE, "Toy", fmt)
    result = material_check.check(path, fmt, PALETTE, 1, faces=FACES, labels=original)
    assert not result["verified"] and result["problems"] == ["assignment"]
    assert result["differences"] == 2 and result["examples"][0] == {"number": 1, "expected": 1, "actual": 2}
    assert [c["expected"] for c in result["colors"]] == [c["actual"] for c in result["colors"]] == [1, 1, 0]


@pytest.mark.parametrize("fmt", ["parts", "parts-bambu", "parts-prusa"])
def test_exchange_solid_assignments_with_unused_middle_slot(tmp_path, fmt):
    parts = [(0, POINTS, FACES), (2, POINTS + 2, FACES)]
    path = export_parts.write_parts_3mf(tmp_path / "parts.3mf", parts, PALETTE, "Toy", fmt)
    result = material_check.check(path, fmt, PALETTE, 0, parts=parts)
    assert result["verified"] and result["unit"] == "solids"
    assert [c["actual"] for c in result["colors"]] == [1, 0, 1]
    swapped = [(2, POINTS, FACES), (0, POINTS + 2, FACES)]
    export_parts.write_parts_3mf(path, swapped, PALETTE, "Toy", fmt)
    result = material_check.check(path, fmt, PALETTE, 0, parts=parts)
    assert result["differences"] == 2 and not result["verified"]


def test_reject_broken_palette_link_unreadable_file_and_altered_faces(tmp_path):
    labels = np.array([0, 1])
    path = export.write_3mf(tmp_path / "figure.3mf", POINTS, FACES, labels, PALETTE, "Toy", "color")

    def problems():
        return material_check.check(path, "color", PALETTE, 1, faces=FACES, labels=labels)["problems"]

    assert not problems()
    member = "3D/3dmodel.model"
    rewrite(path, member, b'pid="1" p1="1"', b'pid="9" p1="1"')
    assert "color_group" in problems()
    rewrite(path, member, b'#AE513F', b'#CAFEB0')
    assert "palette" in problems()
    rewrite(path, member, b'v2="1"', b'v2="3"')
    assert "triangles" in problems()
    path.write_bytes(b"not a zip")
    assert problems() == ["unreadable"]


def test_identical_meshes_cannot_silently_change_components(tmp_path):
    parts = [(0, POINTS, FACES), (1, POINTS + 2, FACES)]
    path = export_parts.write_parts_3mf(tmp_path / "parts.3mf", parts, PALETTE, "Toy", "parts")
    rewrite(path, "3D/3dmodel.model", b'<component objectid="2"/>', b'<component objectid="3"/>')
    result = material_check.check(path, "parts", PALETTE, 0, parts=parts)
    assert not result["verified"] and "components" in result["problems"]


def test_hex_colour_in_filament_name_is_not_an_extra_material(tmp_path):
    palette = [dict(PALETTE[0], name="Clay #fefefe"), PALETTE[1]]
    labels = np.array([0, 1])
    path = export.write_3mf(tmp_path / "figure.3mf", POINTS, FACES, labels, palette, "Toy", "prusa")
    assert material_check.check(path, "prusa", palette, 0, faces=FACES, labels=labels)["verified"]


def test_reject_wrong_volume_bounds(tmp_path):
    parts = [(0, POINTS, FACES), (1, POINTS + 2, FACES)]
    path = export_parts.write_parts_3mf(tmp_path / "parts.3mf", parts, PALETTE, "Toy", "parts-prusa")
    rewrite(path, material_check.PRUSA_CONFIG, b'lastid="1"', b'lastid="2"')
    result = material_check.check(path, "parts-prusa", PALETTE, 0, parts=parts)
    assert not result["verified"] and result["problems"] == ["volume_ranges"]


def test_seven_formats_and_default_faces_from_ui_api(client):
    pid = two_pieces_with_a_hole(client)
    call(client, "palette_set", project_id=pid, colors=PALETTE[:2])
    regions = call(client, "regions_set", project_id=pid)["regions"]
    call(client, "paint", project_id=pid, color=1, regions=[regions[-1]["id"]])
    formats = ["bambu", "orca", "prusa", "color", "parts", "parts-bambu", "parts-prusa"]
    result = call(client, "result_export", project_id=pid, formats=formats, variants=False, smooth_borders=False)
    assert result["uncolored_faces"] > 0
    checks = result["material_checks"]
    assert [c["format"] for c in checks] == formats
    for report in checks:
        assert report["verified"] and report["unpainted_faces"] == result["uncolored_faces"]
        assert all(color["expected"] == color["actual"] > 0 for color in report["colors"])
    assert checks[0]["colors"][0]["expected"] == result["uncolored_faces"]
    assert checks[0]["colors"][0]["painted"] == 0


def test_variants_keep_separate_checks_after_scaling(client):
    pid = call(client, "project_create", source=str(client.lib / "Amy.stl"))["id"]
    call(client, "palette_set", project_id=pid, colors=PALETTE[:2])
    call(client, "paint", project_id=pid, color=0, everything=True)
    result = call(client, "result_export", project_id=pid, formats=["color"], variants=True, height_mm=76)
    assert len(result["variants"]) == 2
    checks = result["material_checks"]
    assert len({c["file"] for c in checks}) == 3
    for report in checks:
        assert report["verified"] and report["unpainted_faces"] == 0
        assert report["colors"][0]["painted"] == report["colors"][0]["actual"] > 0
        assert "76 mm" in report["file"]
