"""LASインポート import_las_to_npy に関するテスト（docs/data_structure.md §11.3）。"""

from __future__ import annotations

import numpy as np
import laspy
import pytest

from core import project_store as ps


def _write_las(path, xyz: np.ndarray, scale: float = 0.001):
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.offsets = xyz.min(axis=0) if len(xyz) else [0.0, 0.0, 0.0]
    header.scales = [scale, scale, scale]
    las = laspy.LasData(header)
    las.x, las.y, las.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    las.write(str(path))


@pytest.fixture
def las_file(tmp_path):
    rng = np.random.default_rng(7)
    xyz = rng.random((1234, 3)) * 100
    path = tmp_path / "in.las"
    _write_las(path, xyz)
    return path, xyz


def test_import_writes_xyz_and_assignment(las_file, tmp_path):
    path, xyz = las_file
    dst = tmp_path / "Sources" / "0001"

    result = ps.import_las_to_npy(path, dst)

    assert result["n_points"] == len(xyz)
    loaded_xyz = np.load(dst / "xyz.npy")
    loaded_assign = np.load(dst / "assignment.npy")

    assert loaded_xyz.dtype == np.float64
    assert loaded_xyz.shape == (len(xyz), 3)
    assert loaded_assign.dtype == np.int32
    assert loaded_assign.shape == (len(xyz),)
    assert (loaded_assign == 0).all()  # 全点未分類として作成される

    # LASのscale=0.001による量子化誤差の範囲内で元の座標と一致する
    assert np.allclose(loaded_xyz, xyz, atol=1e-3)


def test_import_bbox_matches_data(las_file, tmp_path):
    path, xyz = las_file
    dst = tmp_path / "Sources" / "0001"
    result = ps.import_las_to_npy(path, dst)

    lo, hi = result["bbox"]
    loaded_xyz = np.load(dst / "xyz.npy")
    assert np.allclose(lo, loaded_xyz.min(axis=0), atol=1e-3)
    assert np.allclose(hi, loaded_xyz.max(axis=0), atol=1e-3)


def test_import_calls_on_progress_with_final_total(las_file, tmp_path):
    path, xyz = las_file
    dst = tmp_path / "Sources" / "0001"
    calls = []
    ps.import_las_to_npy(path, dst, on_progress=lambda done, total: calls.append((done, total)))

    assert calls
    assert calls[-1] == (len(xyz), len(xyz))
    # doneは単調増加
    assert all(a[0] <= b[0] for a, b in zip(calls, calls[1:]))


def test_import_does_not_leave_tmp_files(las_file, tmp_path):
    path, _ = las_file
    dst = tmp_path / "Sources" / "0001"
    ps.import_las_to_npy(path, dst)
    assert list(dst.glob("*.tmp*")) == []


def test_import_chunked_matches_single_chunk(tmp_path, monkeypatch):
    """CHUNK_SIZEより多い点数でも、複数チャンクに分けて正しく書き込まれることを確認する。"""
    monkeypatch.setattr(ps, "CHUNK_SIZE", 100)  # 小さくして複数チャンクを強制する
    rng = np.random.default_rng(3)
    xyz = rng.random((357, 3)) * 50
    path = tmp_path / "in.las"
    _write_las(path, xyz)
    dst = tmp_path / "Sources" / "0001"

    calls = []
    result = ps.import_las_to_npy(path, dst, on_progress=lambda d, t: calls.append((d, t)))

    assert result["n_points"] == 357
    assert len(calls) == 4  # ceil(357/100)
    assert calls[-1] == (357, 357)
    loaded_xyz = np.load(dst / "xyz.npy")
    assert np.allclose(loaded_xyz, xyz, atol=1e-3)


def test_import_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        ps.import_las_to_npy(tmp_path / "nope.las", tmp_path / "Sources" / "0001")


def test_import_empty_las(tmp_path):
    xyz = np.empty((0, 3), dtype=np.float64)
    path = tmp_path / "empty.las"
    _write_las(path, xyz)
    dst = tmp_path / "Sources" / "0001"

    result = ps.import_las_to_npy(path, dst)
    assert result["n_points"] == 0
    loaded_xyz = np.load(dst / "xyz.npy")
    loaded_assign = np.load(dst / "assignment.npy")
    assert loaded_xyz.shape == (0, 3)
    assert loaded_assign.shape == (0,)
