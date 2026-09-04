"""Sources/Trees の npy 読み書きに関するテスト（docs/data_structure.md §2.1〜2.3, §5末尾, §7.1〜7.2）。"""

from __future__ import annotations

import numpy as np

from core import project_store as ps


def test_source_roundtrip_and_dtype(built_project):
    for source_id, xyz in built_project.source_xyz.items():
        loaded_xyz = ps.load_source_xyz(built_project.folder, source_id)
        loaded_assign = ps.load_source_assignment(built_project.folder, source_id)
        assert loaded_xyz.dtype == np.float64
        assert loaded_assign.dtype == np.int32
        assert np.array_equal(loaded_xyz, xyz)
        assert np.array_equal(loaded_assign, built_project.source_assignment[source_id])


def test_source_dir_uses_zero_padded_4digit_id(built_project):
    d = ps.source_dir(built_project.folder, 1)
    assert d.name == "0001"
    assert d.parent.name == ps.SOURCES_DIRNAME


def test_source_dir_widens_beyond_4_digits(tmp_path):
    # ID が9999を超えても切り捨てられず、桁が自然に増える（§2.1）
    d = ps.source_dir(tmp_path, 12345)
    assert d.name == "12345"


def test_tree_roundtrip_and_dtype(built_project):
    for tree_id, (xyz, sid, lid) in built_project.tree_arrays.items():
        loaded_xyz, loaded_sid, loaded_lid = ps.load_tree_arrays(built_project.folder, tree_id)
        assert loaded_xyz.dtype == np.float64
        assert loaded_sid.dtype == np.uint16
        assert loaded_lid.dtype == np.int32
        # save_tree_arrays はsource_id昇順にソートして書くため、期待側も同じ順に揃えて比較する
        order = np.argsort(sid, kind="stable")
        assert np.array_equal(loaded_xyz, xyz[order])
        assert np.array_equal(loaded_sid, sid[order])
        assert np.array_equal(loaded_lid, lid[order])


def test_tree_arrays_are_sorted_by_source_id_ascending_on_write(tmp_path):
    # source_idが降順(2,1,2,1)で渡されても、書き出し後は昇順にグルーピングされる（§5末尾）
    xyz = np.arange(12, dtype=np.float64).reshape(4, 3)
    source_id_arr = np.array([2, 1, 2, 1], dtype=np.uint16)
    local_id_arr = np.array([10, 20, 11, 21], dtype=np.int32)
    ps.save_tree_arrays(tmp_path, 1, xyz, source_id_arr, local_id_arr)

    loaded_xyz, loaded_sid, loaded_lid = ps.load_tree_arrays(tmp_path, 1)
    assert list(loaded_sid) == sorted(source_id_arr.tolist())
    # 同じsource_idの中では元の相対順（stable）が保たれる: local_id 20 の後に21
    assert list(loaded_lid) == [20, 21, 10, 11]


def test_save_source_assignment_does_not_touch_xyz(built_project):
    xyz_path = ps.source_dir(built_project.folder, 1) / "xyz.npy"
    mtime_before = xyz_path.stat().st_mtime_ns

    new_assignment = built_project.source_assignment[1].copy()
    new_assignment[0] = 99
    ps.save_source_assignment(built_project.folder, 1, new_assignment)

    mtime_after = xyz_path.stat().st_mtime_ns
    assert mtime_after == mtime_before

    loaded_xyz = ps.load_source_xyz(built_project.folder, 1)
    assert np.array_equal(loaded_xyz, built_project.source_xyz[1])
    loaded_assign = ps.load_source_assignment(built_project.folder, 1)
    assert loaded_assign[0] == 99


def test_mmap_read_matches_full_read(built_project):
    full = ps.load_source_xyz(built_project.folder, 1, mmap=False)
    mapped = ps.load_source_xyz(built_project.folder, 1, mmap=True)
    assert np.array_equal(full, mapped)
