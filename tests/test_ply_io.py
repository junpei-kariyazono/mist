"""PLY読み取り（core/ply_io.py）と、PLYのインポート経路（core/point_reader.py・
project_store・import_plan）のテスト。"""

from __future__ import annotations

import numpy as np
import pytest

from core import project_store as ps
from core.import_plan import grid_for, needs_bbox_scan, read_point_summary, with_scanned_bbox
from core.ply_io import PlyFormatError, iter_ply_xyz, read_ply_header
from core.point_reader import iter_xyz_chunks, read_point_header, scan_bbox_xy
from core.tiling import TileGrid

_NP = {"float": "f4", "double": "f8", "uchar": "u1", "int": "i4", "short": "i2"}


def _write_ply(path, xyz, fmt="binary_little_endian", *, coord="double",
               extra=(("uchar", "red"), ("uchar", "green"), ("uchar", "blue")),
               xyz_last=False, before=0, faces=0, newline="\n"):
    """テスト用のPLYを書く。`extra`は追加の頂点プロパティ、`xyz_last`ならx/y/zを後ろに置く、
    `before`はvertexより前に置く要素の数、`faces`はvertexの後ろのface要素の数。"""
    n = len(xyz)
    coords = [(coord, c) for c in "xyz"]
    props = list(extra) + coords if xyz_last else coords + list(extra)
    head = ["ply", f"format {fmt} 1.0", "comment made by tests"]
    if before:
        head += [f"element camera {before}", "property float focal", "property int id"]
    head += [f"element vertex {n}"] + [f"property {t} {name}" for t, name in props]
    if faces:
        head += [f"element face {faces}", "property list uchar int vertex_indices"]
    head += ["end_header"]
    header = newline.join(head) + newline

    rng = np.random.default_rng(0)
    extra_vals = {name: rng.integers(0, 200, n) for _, name in extra}
    cols = {"x": xyz[:, 0], "y": xyz[:, 1], "z": xyz[:, 2], **extra_vals}

    with open(path, "wb") as f:
        f.write(header.encode("ascii"))
        if fmt == "ascii":
            lines = [f"{1.5 * i} {i}" for i in range(before)]
            for r in range(n):
                lines.append(" ".join(repr(float(cols[name][r])) if t in ("float", "double")
                                      else str(int(cols[name][r])) for t, name in props))
            lines += ["3 0 1 2"] * faces
            f.write((newline.join(lines) + newline).encode("ascii"))
            return path
        endian = "<" if fmt == "binary_little_endian" else ">"
        if before:
            cam = np.zeros(before, dtype=[("focal", endian + "f4"), ("id", endian + "i4")])
            cam["focal"] = 35.0
            f.write(cam.tobytes())
        rec = np.zeros(n, dtype=[(name, endian + _NP[t]) for t, name in props])
        for _, name in props:
            rec[name] = cols[name]
        f.write(rec.tobytes())
        for _ in range(faces):
            f.write(np.array([3], dtype="u1").tobytes() + np.array([0, 1, 2], endian + "i4").tobytes())
    return path


@pytest.fixture
def xyz():
    rng = np.random.default_rng(42)
    return rng.random((257, 3)) * [100, 60, 20] + [500_000.0, 4_000_000.0, 10.0]


def _read_all(path, chunk=50):
    chunks = list(iter_ply_xyz(path, chunk))
    return np.vstack(chunks) if chunks else np.empty((0, 3))


# ── 形式ごとの読み取り ──────────────────────────

@pytest.mark.parametrize("fmt", ["binary_little_endian", "binary_big_endian", "ascii"])
def test_reads_xyz_in_chunks_for_every_format(tmp_path, xyz, fmt):
    path = _write_ply(tmp_path / "a.ply", xyz, fmt, faces=2)
    chunks = list(iter_ply_xyz(path, 50))
    assert [len(c) for c in chunks] == [50, 50, 50, 50, 50, 7]
    assert all(c.dtype == np.float64 and c.shape[1] == 3 for c in chunks)
    np.testing.assert_allclose(np.vstack(chunks), xyz, rtol=0, atol=1e-9)


def test_float32_coordinates(tmp_path, xyz):
    path = _write_ply(tmp_path / "f.ply", xyz, coord="float")
    np.testing.assert_allclose(_read_all(path), xyz.astype(np.float32).astype(np.float64))


@pytest.mark.parametrize("fmt", ["binary_little_endian", "ascii"])
def test_xyz_after_other_properties_and_elements_before_vertex(tmp_path, xyz, fmt):
    path = _write_ply(tmp_path / "b.ply", xyz, fmt, xyz_last=True, before=3,
                      extra=(("float", "nx"), ("float", "ny"), ("short", "label")))
    np.testing.assert_allclose(_read_all(path), xyz, atol=1e-6)


def test_ascii_with_crlf_line_endings(tmp_path, xyz):
    path = _write_ply(tmp_path / "c.ply", xyz, "ascii", newline="\r\n", faces=1)
    np.testing.assert_allclose(_read_all(path), xyz, atol=1e-9)


def test_empty_vertex_element(tmp_path):
    path = _write_ply(tmp_path / "e.ply", np.empty((0, 3)))
    assert read_ply_header(path).vertex.count == 0
    assert list(iter_ply_xyz(path, 10)) == []


# ── 読めないPLY ──────────────────────────

def test_not_a_ply(tmp_path):
    p = tmp_path / "x.ply"
    p.write_bytes(b"hello\n")
    with pytest.raises(PlyFormatError, match="Not a PLY"):
        read_ply_header(p)


def test_missing_end_header(tmp_path):
    p = tmp_path / "x.ply"
    p.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 1\nproperty float x\n")
    with pytest.raises(PlyFormatError, match="end_header"):
        read_ply_header(p)


def test_missing_coordinate(tmp_path):
    p = tmp_path / "x.ply"
    p.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 1\nproperty float x\n"
                  b"property float y\nend_header\n1 2\n")
    with pytest.raises(PlyFormatError, match="no z"):
        read_ply_header(p)


def test_list_property_in_vertex_is_rejected(tmp_path):
    p = tmp_path / "x.ply"
    p.write_bytes(b"ply\nformat binary_little_endian 1.0\nelement vertex 1\nproperty float x\n"
                  b"property float y\nproperty float z\nproperty list uchar int idx\nend_header\n")
    with pytest.raises(PlyFormatError, match="list"):
        read_ply_header(p)


@pytest.mark.parametrize("fmt", ["binary_little_endian", "ascii"])
def test_truncated_file(tmp_path, xyz, fmt):
    path = _write_ply(tmp_path / "t.ply", xyz, fmt)
    data = path.read_bytes()
    path.write_bytes(data[:len(data) - 200])
    with pytest.raises(PlyFormatError):
        _read_all(path)


# ── point_reader / import_plan ──────────────────────────

def test_point_reader_dispatches_ply(tmp_path, xyz):
    path = _write_ply(tmp_path / "a.PLY", xyz)
    h = read_point_header(path)
    assert h.n_points == len(xyz) and h.bbox_xy is None
    np.testing.assert_allclose(np.vstack(list(iter_xyz_chunks(path, 100))), xyz)
    xmin, ymin, xmax, ymax = scan_bbox_xy(path, chunk_size=64)
    assert (xmin, ymin) == (xyz[:, 0].min(), xyz[:, 1].min())
    assert (xmax, ymax) == (xyz[:, 0].max(), xyz[:, 1].max())


def test_summary_and_tile_grid_for_ply(tmp_path, xyz):
    path = _write_ply(tmp_path / "a.ply", xyz)
    s = read_point_summary(path)
    assert s.error is None and s.n_points == len(xyz) and s.bbox_xy is None
    assert needs_bbox_scan(s)
    assert grid_for(s, 20.0) is None          # 範囲が分かるまでは分割しない
    s2 = with_scanned_bbox(path, s)
    assert not needs_bbox_scan(s2)
    g = grid_for(s2, 20.0)
    assert (g.nx, g.ny) == (5, 3)


def test_summary_reports_broken_ply(tmp_path):
    p = tmp_path / "x.ply"
    p.write_bytes(b"ply\nformat weird 1.0\n")
    s = read_point_summary(p)
    assert s.n_points is None and s.error.startswith("Cannot read header")


# ── project_store 経由のインポート ──────────────────────────

def test_import_ply_to_npy(tmp_path, xyz, monkeypatch):
    monkeypatch.setattr(ps, "CHUNK_SIZE", 64)
    path = _write_ply(tmp_path / "a.ply", xyz, "ascii")
    cat = ps.empty_catalog(ps.new_rev_id(None))
    folder = tmp_path / "project"
    info = ps.import_las_to_npy(path, folder, cat, 1, ps.new_rev_id(cat.rev))
    assert info["n_points"] == len(xyz)
    np.testing.assert_allclose(np.load(ps.raw_xyz_path(folder, 1)), xyz, atol=1e-9)
    lo, hi = info["bbox"]
    np.testing.assert_allclose(lo, xyz.min(axis=0)) and np.testing.assert_allclose(hi, xyz.max(axis=0))


def test_import_ply_tiled(tmp_path, xyz):
    path = _write_ply(tmp_path / "a.ply", xyz)
    cat = ps.empty_catalog(ps.new_rev_id(None))
    folder = tmp_path / "project"
    grid = TileGrid(float(xyz[:, 0].min()), float(xyz[:, 1].min()), 50.0, 2, 2)
    tiles = ps.import_las_tiled_to_npy(path, folder, cat, 1, ps.new_rev_id(cat.rev), grid)
    parts = [np.load(ps.raw_xyz_path(folder, t["source_id"])) for t in tiles]
    assert sum(len(p) for p in parts) == len(xyz)
    got = np.vstack(parts)
    np.testing.assert_allclose(np.sort(got, axis=0), np.sort(xyz, axis=0))
