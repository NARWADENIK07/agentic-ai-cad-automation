"""Header checks and import pre-checks that need no FreeCAD (F22)."""

import struct

from cad_engine.executor.primitives import (
    MAX_IMPORT_BYTES,
    PrimitiveExecutor,
    _header_ok,
)
from common.errors import ErrorCode


def test_step_header(tmp_path):
    good, bad = tmp_path / "a.step", tmp_path / "b.step"
    good.write_bytes(b"\n ISO-10303-21;\nHEADER;")
    bad.write_bytes(b"not step")
    assert _header_ok("STEP", good) and not _header_ok("STEP", bad)


def test_iges_header_needs_start_record_in_column_73(tmp_path):
    good, bad = tmp_path / "a.iges", tmp_path / "b.iges"
    good.write_text(" " * 72 + "S0000001\n")
    bad.write_text("hello\n")
    assert _header_ok("IGES", good) and not _header_ok("IGES", bad)


def test_stl_ascii_and_binary(tmp_path):
    ascii_, binary, wrong = tmp_path / "a.stl", tmp_path / "b.stl", tmp_path / "c.stl"
    ascii_.write_bytes(b"solid x\n facet normal 0 0 1\n")
    binary.write_bytes(b"\0" * 80 + struct.pack("<I", 2) + b"\0" * 100)
    wrong.write_bytes(b"\0" * 80 + struct.pack("<I", 5) + b"\0" * 100)
    assert (
        _header_ok("STL", ascii_)
        and _header_ok("STL", binary)
        and not _header_ok("STL", wrong)
    )


def test_missing_file_is_not_ok(tmp_path):
    assert not _header_ok("STEP", tmp_path / "nope.step")


def test_import_prechecks_run_before_freecad(tmp_path):
    ex = PrimitiveExecutor(tmp_path / "ws", freecad_cmd=tmp_path / "no-freecad")
    empty = tmp_path / "e.step"
    empty.write_bytes(b"")
    junk = tmp_path / "j.step"
    junk.write_bytes(b"junk")
    missing = ex.import_geometry(tmp_path / "x.step", "d", "STEP")
    assert (
        missing.error.code == ErrorCode.IMPORT_FAILED
        and missing.error.details["reason"] == "unreadable"
    )
    assert ex.import_geometry(empty, "d", "STEP").error.details["reason"] == "empty"
    assert ex.import_geometry(junk, "d", "STEP").error.details["reason"] == "unreadable"
    assert (
        ex.import_geometry(junk, "d", "OBJ").error.details["reason"]
        == "unsupported_format"
    )
    assert MAX_IMPORT_BYTES == 50 * 1024 * 1024
