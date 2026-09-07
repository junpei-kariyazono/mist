"""raw/ と data/ の npy 読み書きに関するテスト（docs/data_structure_v3.md §2.4, §4.3, §7.1）。

パス解決は必ず目録（Catalog）経由で行う（§4.3）。ここではその解決結果が
実際に書いたファイルを指していること、dtype が §2.4 の表どおりであること、
書き出し時の並び順の約束（source_id 昇順）を確認する。
"""

from __future__ import annotations

import numpy as np

from core import project_store as ps


def test_source_roundtrip_and_dtype(built_project):
    for source_id, xyz in built_project.source_xyz.items():
        loaded_xyz = ps.load_source_xyz(built_project.folder, source_id)
        loaded_assign = ps.load_source_assignment(built_project.folder, built_project.meta,
                                                  source_id)
        assert loaded_xyz.dtype == np.float64
        assert loaded_assign.dtype == np.int32
        assert np.array_equal(loaded_xyz, xyz)
        assert np.array_equal(loaded_assign, built_project.source_assignment[source_id])


def test_raw_path_uses_zero_padded_4digit_id(built_project):
    p = ps.raw_xyz_path(built_project.folder, 1)
    assert p.name == "xyz.npy"
    assert p.parent.name == "0001"
    assert p.parent.parent.name == ps.SOURCES_DIRNAME
    assert p.parent.parent.parent.name == ps.RAW_DIRNAME


def test_id_dirname_widens_beyond_4_digits(tmp_path):
    # ID が9999を超えても切り捨てられず、桁が自然に増える（§2.3）
    assert ps.raw_xyz_path(tmp_path, 12345).parent.name == "12345"


def test_version_dir_is_the_ref_not_the_current_rev(built_project):
    """パスの <rev> は「その版が書かれた世代」であって、現在の世代ではない（§2.2）。"""
    folder = built_project.folder
    old_rev = built_project.meta.rev

    # 個体1だけを新しい世代で書き直し、ソース1は前の版を参照し続ける
    new_rev = ps.new_rev_id(old_rev)
    xyz, sid_arr, lid_arr = built_project.tree_arrays[1]
    ps.write_tree_arrays(folder, 1, new_rev, xyz, sid_arr, lid_arr)
    cat = ps.Catalog(
        rev=new_rev, parent=old_rev, created_at=ps.utc_now_iso(),
        next_source_id=3, next_tree_id=3,
        sources=dict(built_project.meta.sources),
        trees={1: ps.TreeEntry(**{**built_project.meta.trees[1].__dict__, "ref": new_rev}),
               2: built_project.meta.trees[2]},
    )

    assert ps.tree_dir(folder, cat, 1).name == new_rev
    assert ps.tree_dir(folder, cat, 2).name == old_rev   # 変更のない個体は前の版のまま
    assert ps.assignment_path(folder, cat, 1).parent.name == old_rev


def test_tree_roundtrip_and_dtype(built_project):
    for tree_id, (xyz, sid, lid) in built_project.tree_arrays.items():
        loaded_xyz, loaded_sid, loaded_lid = ps.load_tree_arrays(
            built_project.folder, built_project.meta, tree_id)
        assert loaded_xyz.dtype == np.float64
        assert loaded_sid.dtype == np.uint16
        assert loaded_lid.dtype == np.int32
        # write_tree_arrays はsource_id昇順にソートして書くため、期待側も同じ順に揃えて比較する
        order = np.argsort(sid, kind="stable")
        assert np.array_equal(loaded_xyz, xyz[order])
        assert np.array_equal(loaded_sid, sid[order])
        assert np.array_equal(loaded_lid, lid[order])


def test_tree_arrays_are_sorted_by_source_id_ascending_on_write(tmp_path):
    # source_idが降順(2,1,2,1)で渡されても、書き出し後は昇順にグルーピングされる（§7.1末尾）
    xyz = np.arange(12, dtype=np.float64).reshape(4, 3)
    source_id_arr = np.array([2, 1, 2, 1], dtype=np.uint16)
    local_id_arr = np.array([10, 20, 11, 21], dtype=np.int32)
    rev = ps.new_rev_id(None)
    ps.write_tree_arrays(tmp_path, 1, rev, xyz, source_id_arr, local_id_arr)

    cat = ps.Catalog(rev=rev, parent=None, created_at=ps.utc_now_iso(),
                     next_source_id=1, next_tree_id=2,
                     trees={1: ps.TreeEntry("t", rev, 4, {1: 2, 2: 2},
                                            ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)))})
    _, loaded_sid, loaded_lid = ps.load_tree_arrays(tmp_path, cat, 1)
    assert list(loaded_sid) == sorted(source_id_arr.tolist())
    # 同じsource_idの中では元の相対順（stable）が保たれる: local_id 20 の後に21
    assert list(loaded_lid) == [20, 21, 10, 11]


def test_mmap_read_matches_full_read(built_project):
    full = ps.load_source_xyz(built_project.folder, 1, mmap=False)
    mapped = ps.load_source_xyz(built_project.folder, 1, mmap=True)
    assert np.array_equal(full, mapped)
