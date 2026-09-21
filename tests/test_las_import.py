"""LASインポート import_las_to_npy に関するテスト（docs/data_structure_v3.md §10.1）。

インポートの出口は `raw/sources/<sid>/xyz.npy`（不変・版を持たない）と、
ゼロ埋めの `data/sources/<sid>/<rev>/assignment.npy`（全点未分類）の2つ。
目録の更新とコミットはこの関数の責務ではない（`TreeStore.import_las_files` が行う）。
"""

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


@pytest.fixture
def empty_cat():
    """まだソースを1つも持たない目録（インポート先の初期状態）。"""
    return ps.empty_catalog(ps.new_rev_id(None))


def _import(path, folder, cat, source_id=1, rev=None, **kwargs):
    rev = rev or ps.new_rev_id(cat.rev)
    result = ps.import_las_to_npy(path, folder, cat, source_id, rev, **kwargs)
    return result, rev


def test_import_writes_raw_xyz_and_zeroed_assignment(las_file, tmp_path, empty_cat):
    path, xyz = las_file
    folder = tmp_path / "project"

    result, rev = _import(path, folder, empty_cat)

    assert result["n_points"] == len(xyz)
    loaded_xyz = np.load(ps.raw_xyz_path(folder, 1))
    loaded_assign = np.load(folder / ps.DATA_DIRNAME / ps.SOURCES_DIRNAME / "0001" / rev
                            / "assignment.npy")

    assert loaded_xyz.dtype == np.float64
    assert loaded_xyz.shape == (len(xyz), 3)
    assert loaded_assign.dtype == np.int32
    assert loaded_assign.shape == (len(xyz),)
    assert (loaded_assign == 0).all()  # 全点未分類として作成される

    # LASのscale=0.001による量子化誤差の範囲内で元の座標と一致する
    assert np.allclose(loaded_xyz, xyz, atol=1e-3)


def test_import_bbox_matches_data(las_file, tmp_path, empty_cat):
    path, _ = las_file
    folder = tmp_path / "project"
    result, _ = _import(path, folder, empty_cat)

    lo, hi = result["bbox"]
    loaded_xyz = np.load(ps.raw_xyz_path(folder, 1))
    assert np.allclose(lo, loaded_xyz.min(axis=0), atol=1e-3)
    assert np.allclose(hi, loaded_xyz.max(axis=0), atol=1e-3)


def test_import_calls_on_progress_with_final_total(las_file, tmp_path, empty_cat):
    path, xyz = las_file
    calls = []
    _import(path, tmp_path / "project", empty_cat,
            on_progress=lambda done, total: calls.append((done, total)))

    assert calls
    assert calls[-1] == (len(xyz), len(xyz))
    # doneは単調増加
    assert all(a[0] <= b[0] for a, b in zip(calls, calls[1:]))


def test_import_does_not_leave_tmp_files(las_file, tmp_path, empty_cat):
    path, _ = las_file
    folder = tmp_path / "project"
    _import(path, folder, empty_cat)
    assert list(ps.raw_xyz_path(folder, 1).parent.glob("*.tmp*")) == []


def test_import_chunked_matches_single_chunk(tmp_path, monkeypatch, empty_cat):
    """CHUNK_SIZEより多い点数でも、複数チャンクに分けて正しく書き込まれることを確認する。"""
    monkeypatch.setattr(ps, "CHUNK_SIZE", 100)  # 小さくして複数チャンクを強制する
    rng = np.random.default_rng(3)
    xyz = rng.random((357, 3)) * 50
    path = tmp_path / "in.las"
    _write_las(path, xyz)
    folder = tmp_path / "project"

    calls = []
    result, _ = _import(path, folder, empty_cat,
                        on_progress=lambda d, t: calls.append((d, t)))

    assert result["n_points"] == 357
    assert len(calls) == 4  # ceil(357/100)
    assert calls[-1] == (357, 357)
    assert np.allclose(np.load(ps.raw_xyz_path(folder, 1)), xyz, atol=1e-3)


def test_import_missing_file_raises(tmp_path, empty_cat):
    with pytest.raises(FileNotFoundError):
        _import(tmp_path / "nope.las", tmp_path / "project", empty_cat)


def test_import_empty_las(tmp_path, empty_cat):
    xyz = np.empty((0, 3), dtype=np.float64)
    path = tmp_path / "empty.las"
    _write_las(path, xyz)
    folder = tmp_path / "project"

    result, rev = _import(path, folder, empty_cat)
    assert result["n_points"] == 0
    loaded_xyz = np.load(ps.raw_xyz_path(folder, 1))
    loaded_assign = np.load(folder / ps.DATA_DIRNAME / ps.SOURCES_DIRNAME / "0001" / rev
                            / "assignment.npy")
    assert loaded_xyz.shape == (0, 3)
    assert loaded_assign.shape == (0,)


# ──────────────────────────────────────
# 中断したインポートのやり直し（§10.1）
# ──────────────────────────────────────

def test_import_reclaims_raw_of_a_sid_absent_from_the_catalog(las_file, tmp_path, empty_cat):
    """目録に載っていないsidの raw/ は、これから使うIDとして回収してから書き直す。

    中断したインポートでは目録がコミットされておらず next_source_id も進んでいないため、
    やり直すと同じsidが再発行される。既存ファイルへの書き込みは禁止（§5.3）なので、
    回収しないとユーザーが手で消すまでやり直しが必ず失敗する。
    """
    path, xyz = las_file
    folder = tmp_path / "project"

    # 1回目（中断した想定：ファイルは書かれたが目録はコミットされていない）
    _import(path, folder, empty_cat)
    assert ps.raw_xyz_path(folder, 1).exists()

    # 2回目。sid=1 はまだ目録に無いので、やり直せる
    result, rev = _import(path, folder, empty_cat)
    assert result["n_points"] == len(xyz)
    assert np.allclose(np.load(ps.raw_xyz_path(folder, 1)), xyz, atol=1e-3)


def test_import_las_into_legacy_project(las_file, built_project):
    """大文字（`raw/Sources`）で作られた既存プロジェクトへのインポートは大文字側に入る
    （docs/lowercase_pool_dirs_plan.md §7.2 テスト5）。
    """
    path, xyz = las_file
    folder = built_project.folder
    (folder / "raw" / "sources").rename(folder / "raw" / "Sources")

    result, rev = _import(path, folder, built_project.meta, source_id=3)

    assert result["n_points"] == len(xyz)
    assert (folder / "raw" / "Sources" / "0003" / "xyz.npy").exists()
    # `raw/` 直下に新しい綴りのディレクトリが増えていないこと（実名で確認、§7.2）
    assert {p.name for p in (folder / "raw").iterdir()} == {"Sources"}


def test_import_never_deletes_raw_of_a_sid_in_the_catalog(las_file, tmp_path, built_project):
    """目録に載っているsidの raw/ は、いかなる場合も削除しない（§10.1）。"""
    path, _ = las_file
    folder = built_project.folder
    raw_path = ps.raw_xyz_path(folder, 1)  # 目録に載っているソース
    before = raw_path.read_bytes()

    with pytest.raises(FileExistsError):
        ps.import_las_to_npy(path, folder, built_project.meta, 1,
                             ps.new_rev_id(built_project.meta.rev))

    assert raw_path.read_bytes() == before
