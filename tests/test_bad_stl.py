import struct

import pytest

from nikias_hoard.engine import mesh

TRI = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 10, 0, 0, 0, 10, 0, 0)


def _write(path, declared, body):
    path.write_bytes(b"\0" * 80 + struct.pack("<I", declared) + body)
    return path


def test_a_cut_off_binary_stl_is_refused(tmp_path):
    with pytest.raises(ValueError, match="incompleto"):
        mesh.load_stl(_write(tmp_path / "cut.stl", 12, TRI * 3))


def test_a_count_smaller_than_the_file_is_still_read(tmp_path):
    assert len(mesh.load_stl(_write(tmp_path / "short.stl", 0, TRI)).F) == 1
