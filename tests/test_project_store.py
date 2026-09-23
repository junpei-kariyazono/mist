"""
test_project_store.py
=====================
core/project_store.py（docs/data_structure_v3.md, json_version: 3）のテスト。

永続層だけを対象とし、`TreeStore` には依存しない。`_save()` は
`TreeStore.save()` が行う手順（設計書 §5.2）をテスト用に模したものであり、
project_store の公開APIではない。`TreeStore` 側から見た保存の検証は
tests/test_tree_store.py が行う。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import laspy
import numpy as np
import pytest

from core import project_store as ps


# ──────────────────────────────────────
# テスト用の組み立てヘルパー（TreeStore.save/openの手順を模す、§5.2/§6.1）
# ──────────────────────────────────────

def _bbox(xyz: np.ndarray) -> ps.BBox:
    if len(xyz) == 0:
        return ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    a = np.asarray(xyz)
    return (tuple(float(v) for v in a.min(axis=0)), tuple(float(v) for v in a.max(axis=0)))


def _write_raw_xyz(folder: Path, source_id: int, xyz: np.ndarray):
    """raw/sources/<sid>/xyz.npy を直接書く（import_las_to_npyを経由しない合成データ用）。"""
    path = ps.raw_xyz_path(folder, source_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        np.save(f, np.ascontiguousarray(xyz, dtype=np.float64))


def _build_initial_catalog(folder: Path, source_xyz: dict[int, np.ndarray],
                            source_assign: dict[int, np.ndarray],
                            tree_arrays: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]]
                            ) -> ps.Catalog:
    """最初の世代（インポート直後に相当）を組み立ててコミットする。"""
    rev = ps.new_rev_id(None)

    sources = {}
    for sid, xyz in source_xyz.items():
        assign = source_assign[sid]
        _write_raw_xyz(folder, sid, xyz)
        ps.write_source_assignment(folder, sid, rev, assign)
        sources[sid] = ps.SourceEntry(
            name=f"source_{sid}.las", ref=rev, n_points=len(xyz),
            n_assigned=int(np.count_nonzero(assign > 0)), bbox=_bbox(xyz),
        )

    trees = {}
    for tid, (xyz, sid_arr, lid_arr) in tree_arrays.items():
        ps.write_tree_arrays(folder, tid, rev, xyz, sid_arr, lid_arr)
        sids, counts = np.unique(np.asarray(sid_arr), return_counts=True)
        trees[tid] = ps.TreeEntry(
            name=f"tree_{tid:03d}", ref=rev, n_points=len(xyz),
            sources={int(s): int(c) for s, c in zip(sids, counts)}, bbox=_bbox(xyz),
        )

    cat = ps.Catalog(
        rev=rev, parent=None, created_at="2026-09-07T00:00:00Z",
        next_source_id=max(source_xyz) + 1, next_tree_id=max(tree_arrays) + 1,
        sources=sources, trees=trees,
    )
    ps.commit_catalog(folder, cat, prev_rev=None)
    return cat


def _save(folder: Path, cat: ps.Catalog, *,
          dirty_trees: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] | None = None,
          pending: dict[int, list[tuple[np.ndarray, int]]] | None = None,
          run_gc: bool = True) -> ps.Catalog:
    """§5.2の保存手順を模す。dirty_treesは{tid: (xyz,source_id,local_id)}、
    pendingは{source_id: [(local_id配列, new_tree_id), ...]}。両方空なら何もしない。
    """
    dirty_trees = dirty_trees or {}
    pending = pending or {}
    if not dirty_trees and not pending:
        return cat

    rev = ps.new_rev_id(cat.rev)
    new_sources = dict(cat.sources)
    new_trees = dict(cat.trees)

    for tid, (xyz, sid_arr, lid_arr) in dirty_trees.items():
        ps.write_tree_arrays(folder, tid, rev, xyz, sid_arr, lid_arr)
        sids, counts = np.unique(np.asarray(sid_arr), return_counts=True)
        old = cat.trees[tid]
        new_trees[tid] = ps.TreeEntry(
            name=old.name, ref=rev, n_points=len(xyz),
            sources={int(s): int(c) for s, c in zip(sids, counts)}, bbox=_bbox(xyz),
        )

    for sid, edits in pending.items():
        assignment = np.asarray(ps.load_source_assignment(folder, cat, sid)).copy()
        for local_ids, tid in edits:
            assignment[local_ids] = tid
        ps.write_source_assignment(folder, sid, rev, assignment)
        old = cat.sources[sid]
        new_sources[sid] = ps.SourceEntry(
            name=old.name, ref=rev, n_points=old.n_points,
            n_assigned=int(np.count_nonzero(assignment > 0)), bbox=old.bbox,
        )

    new_cat = ps.Catalog(
        rev=rev, parent=cat.rev, created_at="2026-09-07T00:00:00Z",
        next_source_id=cat.next_source_id, next_tree_id=cat.next_tree_id,
        sources=new_sources, trees=new_trees,
    )
    ps.commit_catalog(folder, new_cat, prev_rev=cat.rev)
    if run_gc:
        ps.collect_garbage(folder, new_cat, cat)
    return new_cat


def _make_synthetic_project(tmp_path: Path):
    """source1(10点)/source2(8点)、tree1/tree2 の合成プロジェクトを組み立てる（tests/conftest.py
    のv2版built_projectと同じ点配置）。"""
    rng = np.random.default_rng(42)
    xyz1 = rng.random((10, 3)) * 100
    assign1 = np.zeros(10, dtype=np.int32)
    assign1[[2, 3]] = 1
    assign1[6] = 2

    xyz2 = rng.random((8, 3)) * 100 + 1000
    assign2 = np.zeros(8, dtype=np.int32)
    assign2[[1, 4]] = 1
    assign2[7] = 2

    tree1_xyz = np.vstack([xyz1[[2, 3]], xyz2[[1, 4]]])
    tree1_sid = np.array([1, 1, 2, 2], dtype=np.uint16)
    tree1_lid = np.array([2, 3, 1, 4], dtype=np.int32)
    tree2_xyz = np.vstack([xyz1[[6]], xyz2[[7]]])
    tree2_sid = np.array([1, 2], dtype=np.uint16)
    tree2_lid = np.array([6, 7], dtype=np.int32)

    folder = tmp_path / "project"
    cat = _build_initial_catalog(
        folder,
        source_xyz={1: xyz1, 2: xyz2},
        source_assign={1: assign1, 2: assign2},
        tree_arrays={1: (tree1_xyz, tree1_sid, tree1_lid), 2: (tree2_xyz, tree2_sid, tree2_lid)},
    )
    return folder, cat, {
        "source_xyz": {1: xyz1, 2: xyz2},
        "source_assign": {1: assign1, 2: assign2},
        "tree_arrays": {1: (tree1_xyz, tree1_sid, tree1_lid), 2: (tree2_xyz, tree2_sid, tree2_lid)},
    }


# ──────────────────────────────────────
# ラウンドトリップ
# ──────────────────────────────────────

def test_round_trip(tmp_path):
    folder, cat, raw = _make_synthetic_project(tmp_path)

    ptr = ps.load_pointer(folder)
    assert ptr.json_version == 3
    assert ptr.rev == cat.rev
    assert ptr.prev_rev is None

    loaded = ps.load_catalog(folder, ptr.rev)
    assert set(loaded.sources) == {1, 2}
    assert set(loaded.trees) == {1, 2}
    assert loaded.next_source_id == 3
    assert loaded.next_tree_id == 3

    for sid, xyz in raw["source_xyz"].items():
        np.testing.assert_array_equal(ps.load_source_xyz(folder, sid), xyz)
        np.testing.assert_array_equal(
            ps.load_source_assignment(folder, loaded, sid), raw["source_assign"][sid])

    for tid, (xyz, sid_arr, lid_arr) in raw["tree_arrays"].items():
        loaded_xyz, loaded_sid, loaded_lid = ps.load_tree_arrays(folder, loaded, tid)
        # write_tree_arraysはsource_id昇順に並べ替えて書くため、集合として比較する
        order = np.argsort(np.asarray(sid_arr), kind="stable")
        np.testing.assert_array_equal(loaded_xyz, np.asarray(xyz)[order])
        np.testing.assert_array_equal(loaded_sid, np.asarray(sid_arr)[order])
        np.testing.assert_array_equal(loaded_lid, np.asarray(lid_arr)[order])


# ──────────────────────────────────────
# dirtyでないオブジェクトは書かれない
# ──────────────────────────────────────

def test_unchanged_objects_not_rewritten(tmp_path):
    folder, cat, raw = _make_synthetic_project(tmp_path)

    src2_versions_before = {p.name for p in (ps._data_sources_dir(folder) / "0002").iterdir()}
    tree2_versions_before = {p.name for p in (ps._data_trees_dir(folder) / "0002").iterdir()}
    assert src2_versions_before == {cat.rev}
    assert tree2_versions_before == {cat.rev}

    xyz1, sid1, lid1 = raw["tree_arrays"][1]
    new_tree1 = (xyz1[:2], sid1[:2], lid1[:2])  # 1個体だけ編集
    cat2 = _save(folder, cat, dirty_trees={1: new_tree1}, run_gc=False)

    assert cat2.rev != cat.rev

    # 変更しなかったsource2/tree2には新しい版のディレクトリが増えていない
    src2_versions_after = {p.name for p in (ps._data_sources_dir(folder) / "0002").iterdir()}
    tree2_versions_after = {p.name for p in (ps._data_trees_dir(folder) / "0002").iterdir()}
    assert src2_versions_after == src2_versions_before
    assert tree2_versions_after == tree2_versions_before

    # 変更したtree1には新しい版が増えている
    tree1_versions = {p.name for p in (ps._data_trees_dir(folder) / "0001").iterdir()}
    assert tree1_versions == {cat.rev, cat2.rev}

    # 目録上もsource2/tree2のrefは変わっていない
    assert cat2.sources[2].ref == cat.sources[2].ref
    assert cat2.trees[2].ref == cat.trees[2].ref
    assert cat2.trees[1].ref == cat2.rev


def test_save_with_no_dirty_objects_creates_no_new_generation(tmp_path):
    folder, cat, _ = _make_synthetic_project(tmp_path)
    revs_before = {p.name for p in (folder / "revs").iterdir()}

    result = _save(folder, cat, dirty_trees={}, pending={})

    assert result is cat
    revs_after = {p.name for p in (folder / "revs").iterdir()}
    assert revs_after == revs_before
    ptr = ps.load_pointer(folder)
    assert ptr.rev == cat.rev


# ──────────────────────────────────────
# コミット点の原子性
# ──────────────────────────────────────

def test_commit_point_atomicity(tmp_path, monkeypatch):
    folder, cat, raw = _make_synthetic_project(tmp_path)

    xyz1, sid1, lid1 = raw["tree_arrays"][1]
    rev = ps.new_rev_id(cat.rev)
    ps.write_tree_arrays(folder, 1, rev, xyz1[:2], sid1[:2], lid1[:2])
    new_trees = dict(cat.trees)
    old = cat.trees[1]
    new_trees[1] = ps.TreeEntry(
        name=old.name, ref=rev, n_points=2,
        sources={1: 2}, bbox=_bbox(xyz1[:2]),
    )
    new_cat = ps.Catalog(
        rev=rev, parent=cat.rev, created_at="2026-09-07T00:00:00Z",
        next_source_id=cat.next_source_id, next_tree_id=cat.next_tree_id,
        sources=dict(cat.sources), trees=new_trees,
    )

    real_replace = os.replace

    def fake_replace(src, dst):
        if Path(dst).name == ps.PROJECT_JSON_NAME:
            raise OSError("simulated failure right before the commit point")
        return real_replace(src, dst)

    monkeypatch.setattr(ps.os, "replace", fake_replace)

    with pytest.raises(OSError):
        ps.commit_catalog(folder, new_cat, prev_rev=cat.rev)

    monkeypatch.undo()

    # project.json はコミット前の世代を指したまま変わっていない
    ptr = ps.load_pointer(folder)
    assert ptr.rev == cat.rev
    assert ptr.prev_rev is None

    # 現在の目録（project.jsonが指す先）の内容も変わっていない
    current = ps.load_catalog(folder, ptr.rev)
    assert current.trees[1].ref == cat.trees[1].ref
    assert current.trees[1].n_points == cat.trees[1].n_points

    # 目録自体（revs/<rev>.json）は書かれてしまっているが、誰からも参照されない
    # （project.jsonのコミット直前の失敗なので、次回の保存/GCで無害なゴミとして扱われる）
    assert (folder / "revs" / f"{rev}.json").exists()


# ──────────────────────────────────────
# ゴミ回収
# ──────────────────────────────────────

def test_garbage_collection_keeps_only_two_generations(tmp_path):
    folder, cat0, raw = _make_synthetic_project(tmp_path)
    xyz1, sid1, lid1 = raw["tree_arrays"][1]

    cat1 = _save(folder, cat0, dirty_trees={1: (xyz1[:3], sid1[:3], lid1[:3])})
    cat2 = _save(folder, cat1, dirty_trees={1: (xyz1[:1], sid1[:1], lid1[:1])})

    tree1_versions = {p.name for p in (ps._data_trees_dir(folder) / "0001").iterdir()}
    assert tree1_versions == {cat1.rev, cat2.rev}
    assert cat0.rev not in tree1_versions

    revs_on_disk = {p.stem for p in (folder / "revs").iterdir()}
    assert revs_on_disk == {cat1.rev, cat2.rev}
    assert cat0.rev not in revs_on_disk

    # tree2/source1/source2は一度も変更していないので、最初の世代の版のまま残っている
    tree2_versions = {p.name for p in (ps._data_trees_dir(folder) / "0002").iterdir()}
    assert tree2_versions == {cat0.rev}
    src1_versions = {p.name for p in (ps._data_sources_dir(folder) / "0001").iterdir()}
    assert src1_versions == {cat0.rev}

    # raw/ は最初から一度も書き換わっていない
    assert ps.raw_xyz_path(folder, 1).exists()
    np.testing.assert_array_equal(ps.load_source_xyz(folder, 1), raw["source_xyz"][1])


def test_garbage_collection_does_not_delete_raw_orphans(tmp_path):
    folder, cat, _ = _make_synthetic_project(tmp_path)

    # 中断したインポートを模す: どちらの目録にも現れないsource_id=99のrawだけを作る
    # （未コミットなのでnext_source_id以上）
    assert 99 >= cat.next_source_id
    orphan_xyz = np.zeros((3, 3), dtype=np.float64)
    _write_raw_xyz(folder, 99, orphan_xyz)

    orphans = ps.collect_garbage(folder, cat, None)

    assert orphans == [99]
    assert ps.raw_xyz_path(folder, 99).exists()


def test_garbage_collection_deletes_raw_of_a_deleted_source(tmp_path):
    """どちらの目録にも無く sid < next_source_id の raw/ は、一度コミットされた後に
    削除されたソースなので回収する（v3 §5.4, §5.8）。"""
    folder, cat, _ = _make_synthetic_project(tmp_path)
    assert 2 < cat.next_source_id
    cat_without_2 = ps.Catalog(
        rev=cat.rev, parent=cat.parent, created_at=cat.created_at,
        next_source_id=cat.next_source_id, next_tree_id=cat.next_tree_id,
        sources={sid: s for sid, s in cat.sources.items() if sid != 2},
        trees=dict(cat.trees),
    )

    # 1つ前の世代がまだ参照している間は残す
    assert ps.collect_garbage(folder, cat_without_2, cat) == []
    assert ps.raw_xyz_path(folder, 2).exists()

    # どちらからも参照されなくなったら回収する（報告の対象にもならない）
    assert ps.collect_garbage(folder, cat_without_2, None) == []
    assert not ps.raw_xyz_path(folder, 2).parent.exists()
    assert ps.raw_xyz_path(folder, 1).exists()


def test_garbage_collection_ignores_deletion_failures(tmp_path, monkeypatch):
    folder, cat0, raw = _make_synthetic_project(tmp_path)
    xyz1, sid1, lid1 = raw["tree_arrays"][1]
    cat1 = _save(folder, cat0, dirty_trees={1: (xyz1[:2], sid1[:2], lid1[:2])}, run_gc=False)

    def raising_rmtree(path, *a, **k):
        raise OSError("simulated permission error")

    monkeypatch.setattr(ps.shutil, "rmtree", raising_rmtree)

    # 例外を外に出さないこと
    orphans = ps.collect_garbage(folder, cat1, cat0)
    assert orphans == []


# ──────────────────────────────────────
# rev ID
# ──────────────────────────────────────

def test_new_rev_id_is_not_reused(tmp_path):
    r1 = ps.new_rev_id(None)
    r2 = ps.new_rev_id(None)
    assert r1 != r2
    assert r1.startswith("000001-")
    assert r2.startswith("000001-")

    r3 = ps.new_rev_id(r1)
    assert r3.startswith("000002-")
    assert r3 != r1


# ──────────────────────────────────────
# json_version
# ──────────────────────────────────────

def _write_pointer_json(folder: Path, data: dict):
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ps.PROJECT_JSON_NAME, "w", encoding="utf-8") as f:
        json.dump(data, f)


def test_load_pointer_rejects_missing_json_version(tmp_path):
    folder = tmp_path / "project"
    _write_pointer_json(folder, {"rev": "000001-aaaa", "prev_rev": None})
    with pytest.raises(ps.UnsupportedProjectVersionError):
        ps.load_pointer(folder)


def test_load_pointer_rejects_v2(tmp_path):
    folder = tmp_path / "project"
    _write_pointer_json(folder, {"json_version": 2, "next_source_id": 1, "next_tree_id": 1,
                                  "sources": {}, "trees": {}})
    with pytest.raises(ps.UnsupportedProjectVersionError):
        ps.load_pointer(folder)


def test_load_pointer_rejects_unknown_version(tmp_path):
    folder = tmp_path / "project"
    _write_pointer_json(folder, {"json_version": 99, "rev": "000001-aaaa", "prev_rev": None})
    with pytest.raises(ps.UnsupportedProjectVersionError):
        ps.load_pointer(folder)


# ──────────────────────────────────────
# check_refs
# ──────────────────────────────────────

def test_check_refs_detects_missing_file(tmp_path):
    folder, cat, _ = _make_synthetic_project(tmp_path)
    assert ps.check_refs(folder, cat) == []

    assignment_file = ps.assignment_path(folder, cat, 1)
    assignment_file.unlink()

    missing = ps.check_refs(folder, cat)
    assert str(assignment_file) in missing


# ──────────────────────────────────────
# LASインポート
# ──────────────────────────────────────

def _write_synthetic_las(path: Path, xyz: np.ndarray):
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.offsets = xyz.min(axis=0)
    header.scales = [0.001, 0.001, 0.001]
    las = laspy.LasData(header)
    las.x = xyz[:, 0]
    las.y = xyz[:, 1]
    las.z = xyz[:, 2]
    las.write(str(path))


def test_import_las_to_npy_writes_raw_and_data(tmp_path):
    rng = np.random.default_rng(7)
    xyz = rng.random((25, 3)) * 50 + 5

    las_path = tmp_path / "import_me.las"
    _write_synthetic_las(las_path, xyz)

    folder = tmp_path / "project"
    rev = ps.new_rev_id(None)
    progress_calls = []
    result = ps.import_las_to_npy(
        las_path, folder, ps.empty_catalog(rev), source_id=1, rev=rev,
        on_progress=lambda done, total: progress_calls.append((done, total)),
    )

    assert result["n_points"] == 25
    lo, hi = result["bbox"]
    assert all(a <= b for a, b in zip(lo, hi))
    assert progress_calls  # 進捗コールバックが呼ばれている
    assert progress_calls[-1] == (25, 25)

    raw_xyz = ps.load_source_xyz(folder, 1)
    assert raw_xyz.shape == (25, 3)
    assert raw_xyz.dtype == np.float64
    # laspyのスケール量子化を通っているため、許容誤差付きで比較する
    np.testing.assert_allclose(np.sort(raw_xyz[:, 0]), np.sort(xyz[:, 0]), atol=1e-2)

    assignment_path = ps._source_data_dir(folder, 1, rev) / "assignment.npy"
    assignment = np.load(assignment_path)
    assert assignment.shape == (25,)
    assert assignment.dtype == np.int32
    assert np.all(assignment == 0)


def test_import_las_to_npy_refuses_to_overwrite_raw_of_a_catalogued_source(tmp_path):
    """目録に載っているソースの raw/ は上書きも削除もしない（§10.1）。"""
    folder, cat, _ = _make_synthetic_project(tmp_path)
    rng = np.random.default_rng(3)
    las_path = tmp_path / "a.las"
    _write_synthetic_las(las_path, rng.random((5, 3)) * 10)

    before = ps.raw_xyz_path(folder, 1).read_bytes()
    with pytest.raises(FileExistsError):
        ps.import_las_to_npy(las_path, folder, cat, source_id=1, rev=ps.new_rev_id(cat.rev))
    assert ps.raw_xyz_path(folder, 1).read_bytes() == before


def test_import_las_to_npy_retries_after_an_interrupted_import(tmp_path):
    """目録をコミットせずにインポートした直後、同じsidで再インポートできる（§10.1）。

    中断したインポートでは目録が変わっていないので next_source_id も同じsidを返す。
    そのsidは現在の目録に存在しないため、残骸を回収してから書き直す。
    """
    rng = np.random.default_rng(11)
    xyz = rng.random((12, 3)) * 10
    las_path = tmp_path / "a.las"
    _write_synthetic_las(las_path, xyz)

    folder = tmp_path / "project"
    cat = ps.empty_catalog(ps.new_rev_id(None))

    # 1回目：ファイルは書かれたが、目録はコミットされていない（＝中断した想定）
    ps.import_las_to_npy(las_path, folder, cat, source_id=1, rev=ps.new_rev_id(cat.rev))
    assert ps.raw_xyz_path(folder, 1).exists()
    assert 1 not in cat.sources  # 目録は変わっていない

    # 2回目：同じsidでやり直せる
    rev2 = ps.new_rev_id(cat.rev)
    result = ps.import_las_to_npy(las_path, folder, cat, source_id=1, rev=rev2)
    assert result["n_points"] == 12
    np.testing.assert_allclose(
        np.sort(ps.load_source_xyz(folder, 1)[:, 0]), np.sort(xyz[:, 0]), atol=1e-2)
    assert np.all(np.load(ps._source_data_dir(folder, 1, rev2) / "assignment.npy") == 0)


# ──────────────────────────────────────
# 目録のオブジェクトキー
# ──────────────────────────────────────

def test_catalog_keys_are_strings_on_disk_and_ints_when_loaded(tmp_path):
    folder, cat, _ = _make_synthetic_project(tmp_path)

    with open(folder / "revs" / f"{cat.rev}.json", "r", encoding="utf-8") as f:
        raw_json = json.load(f)

    assert set(raw_json["sources"].keys()) == {"1", "2"}
    assert set(raw_json["trees"].keys()) == {"1", "2"}
    assert all(isinstance(k, str) for k in raw_json["sources"])
    assert all(isinstance(k, str) for k in raw_json["trees"])

    loaded = ps.load_catalog(folder, cat.rev)
    assert all(isinstance(k, int) for k in loaded.sources)
    assert all(isinstance(k, int) for k in loaded.trees)
    assert all(isinstance(k, int) for k in loaded.trees[1].sources)


# ──────────────────────────────────────
# write_* の上書き禁止
# ──────────────────────────────────────

def test_write_source_assignment_refuses_to_overwrite_existing_version(tmp_path):
    folder, cat, raw = _make_synthetic_project(tmp_path)
    with pytest.raises(FileExistsError):
        ps.write_source_assignment(folder, 1, cat.rev, raw["source_assign"][1])


def test_write_tree_arrays_refuses_to_overwrite_existing_version(tmp_path):
    folder, cat, raw = _make_synthetic_project(tmp_path)
    xyz, sid_arr, lid_arr = raw["tree_arrays"][1]
    with pytest.raises(FileExistsError):
        ps.write_tree_arrays(folder, 1, cat.rev, xyz, sid_arr, lid_arr)


def test_write_tree_arrays_rejects_mismatched_lengths(tmp_path):
    folder = tmp_path / "project"
    xyz = np.zeros((3, 3))
    sid_arr = np.zeros(3, dtype=np.uint16)
    lid_arr = np.zeros(2, dtype=np.int32)  # 長さ不一致
    with pytest.raises(ValueError):
        ps.write_tree_arrays(folder, 1, ps.new_rev_id(None), xyz, sid_arr, lid_arr)


# ──────────────────────────────────────
# find_latest_rev（§6.3: project.json を失った場合の再構成）
# ──────────────────────────────────────

def test_find_latest_rev_returns_highest_sequence_number(tmp_path):
    """連番（rev IDの`-`より前）が最大の目録を返す。ファイル名の辞書順ではない。"""
    folder, cat, _ = _make_synthetic_project(tmp_path)

    # 世代を2つ進める（連番は 000001 → 000002 → 000003）
    cat2 = _save(folder, cat, pending={1: [(np.array([0], dtype=np.int32), 1)]})
    cat3 = _save(folder, cat2, pending={1: [(np.array([1], dtype=np.int32), 1)]})

    assert ps.find_latest_rev(folder) == cat3.rev
    assert cat3.rev.split("-")[0] == "000003"
    # その目録の parent が1つ前の世代になる（§6.3）
    assert ps.load_catalog(folder, cat3.rev).parent == cat2.rev


def test_find_latest_rev_ignores_unparsable_names(tmp_path):
    """連番として解釈できない名前は現在の世代の候補にしない。"""
    folder, cat, _ = _make_synthetic_project(tmp_path)
    (folder / ps.REVS_DIRNAME / "backup.json").write_text("{}", encoding="utf-8")
    (folder / ps.REVS_DIRNAME / "zzzzzz-0000.json").write_text("{}", encoding="utf-8")

    # zzzzzz は int() できないので無視され、実在する世代が返る
    assert ps.find_latest_rev(folder) == cat.rev


def test_find_latest_rev_returns_none_without_revs(tmp_path):
    assert ps.find_latest_rev(tmp_path / "empty") is None
    (tmp_path / "novers").mkdir()
    assert ps.find_latest_rev(tmp_path / "novers") is None


def test_pointer_can_be_regenerated_from_the_latest_catalog(tmp_path):
    """project.json を失っても、連番最大の目録から等価なポインタを作り直せる（§6.3）。"""
    folder, cat, _ = _make_synthetic_project(tmp_path)
    cat2 = _save(folder, cat, pending={1: [(np.array([0], dtype=np.int32), 1)]})
    before = ps.load_pointer(folder)

    (folder / ps.PROJECT_JSON_NAME).unlink()

    latest = ps.find_latest_rev(folder)
    restored_cat = ps.load_catalog(folder, latest)
    ps.write_pointer(folder, restored_cat.rev, restored_cat.parent)

    after = ps.load_pointer(folder)
    assert (after.rev, after.prev_rev) == (before.rev, before.prev_rev)
    assert after.rev == cat2.rev


# ──────────────────────────────────────
# 保存しないもの（§4.2）
# ──────────────────────────────────────

def test_colors_and_view_state_are_not_persisted(tmp_path):
    """色と view_state（表示/非表示・ロック・クリップ）は目録にもポインタにも書かない。"""
    folder, cat, _ = _make_synthetic_project(tmp_path)
    for path in [folder / ps.PROJECT_JSON_NAME, folder / ps.REVS_DIRNAME / f"{cat.rev}.json"]:
        dumped = path.read_text(encoding="utf-8").lower()
        assert "color" not in dumped
        assert "visible" not in dumped
        assert "locked" not in dumped


# ──────────────────────────────────────
# looks_like_project（docs/project_open_close_plan.md §4.1/§7）
# ──────────────────────────────────────

def test_looks_like_project_false_for_nonexistent_path(tmp_path):
    assert ps.looks_like_project(tmp_path / "does_not_exist") is False


def test_looks_like_project_false_for_empty_folder(tmp_path):
    folder = tmp_path / "empty"
    folder.mkdir()
    assert ps.looks_like_project(folder) is False


def test_looks_like_project_true_for_a_real_project(tmp_path):
    folder, _cat, _raw = _make_synthetic_project(tmp_path)
    assert ps.looks_like_project(folder) is True


def test_looks_like_project_true_when_only_project_json_is_missing(tmp_path):
    """project.json だけを消したフォルダ → True（revs/に目録が残っている＝§6.3の復旧対象）。"""
    folder, _cat, _raw = _make_synthetic_project(tmp_path)
    (folder / ps.PROJECT_JSON_NAME).unlink()
    assert ps.looks_like_project(folder) is True


def test_looks_like_project_true_when_only_revs_is_missing(tmp_path):
    """revs/ を消して project.json だけ残したフォルダ → True。"""
    import shutil
    folder, _cat, _raw = _make_synthetic_project(tmp_path)
    shutil.rmtree(folder / ps.REVS_DIRNAME)
    assert ps.looks_like_project(folder) is True


def test_looks_like_project_false_when_revs_dir_is_empty(tmp_path):
    folder = tmp_path / "project"
    (folder / ps.REVS_DIRNAME).mkdir(parents=True)
    assert ps.looks_like_project(folder) is False


def test_looks_like_project_false_for_unparsable_revs_name(tmp_path):
    """revs/ に連番として解釈できない名前のjsonだけ（例 notes.json）→ False。"""
    folder = tmp_path / "project"
    (folder / ps.REVS_DIRNAME).mkdir(parents=True)
    (folder / ps.REVS_DIRNAME / "notes.json").write_text("{}", encoding="utf-8")
    assert ps.looks_like_project(folder) is False


def test_looks_like_project_false_for_folder_with_only_a_las_file(tmp_path):
    """LASだけが入っているフォルダ → False（＝New Projectの対象）。"""
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "scan.las").write_bytes(b"")
    assert ps.looks_like_project(folder) is False


def test_looks_like_project_true_for_old_format_project(tmp_path):
    """json_version: 2 の project.json があるフォルダ → True（形式は見ない、§3.5）。"""
    folder = tmp_path / "project"
    _write_pointer_json(folder, {"json_version": 2, "next_source_id": 1, "next_tree_id": 1,
                                  "sources": {}, "trees": {}})
    assert ps.looks_like_project(folder) is True


# ──────────────────────────────────────
# is_valid_project_name（docs/project_open_close_plan.md §11）
# ──────────────────────────────────────

def test_is_valid_project_name_accepts_an_ordinary_name():
    assert ps.is_valid_project_name("forest_plot_01") is True


def test_is_valid_project_name_rejects_empty_string():
    assert ps.is_valid_project_name("") is False


def test_is_valid_project_name_rejects_whitespace_only():
    assert ps.is_valid_project_name("   ") is False


def test_is_valid_project_name_rejects_dot_and_dotdot():
    assert ps.is_valid_project_name(".") is False
    assert ps.is_valid_project_name("..") is False


def test_is_valid_project_name_rejects_forbidden_characters():
    for ch in '\\/:*?"<>|':
        assert ps.is_valid_project_name(f"name{ch}x") is False


def test_is_valid_project_name_rejects_trailing_space():
    assert ps.is_valid_project_name("name ") is False


def test_is_valid_project_name_rejects_trailing_dot():
    assert ps.is_valid_project_name("name.") is False


def test_is_valid_project_name_rejects_control_characters():
    assert ps.is_valid_project_name("name\tx") is False
    assert ps.is_valid_project_name("name\nx") is False


# ──────────────────────────────────────
# ディレクトリ名の綴りの後方互換（docs/lowercase_pool_dirs_plan.md §7.2）
# ──────────────────────────────────────

def _rename_to_legacy(folder: Path) -> None:
    """小文字で作られたプロジェクトを、大文字で作られた既存プロジェクトの形にする。"""
    for parent, lower, upper in (
        (folder / "raw", "sources", "Sources"),
        (folder / "data", "sources", "Sources"),
        (folder / "data", "trees", "Trees"),
    ):
        src = parent / lower
        if src.is_dir():
            src.rename(parent / upper)


def _case_sensitive(tmp_path: Path) -> bool:
    d = tmp_path / "_cs_probe"
    d.mkdir()
    return not (tmp_path / "_CS_PROBE").exists()


def test_new_project_creates_lowercase_dirs(tmp_path):
    """新規プロジェクトはディスク上に小文字のディレクトリを作る（実名で確かめる、§7.2）。"""
    folder, cat, _ = _make_synthetic_project(tmp_path)
    assert {p.name for p in (folder / "data").iterdir()} == {"sources", "trees"}
    assert {p.name for p in (folder / "raw").iterdir()} == {"sources"}


def test_legacy_uppercase_project_is_readable(tmp_path):
    """大文字で作られた既存プロジェクトを、改名せずそのまま読める。"""
    folder, cat, raw = _make_synthetic_project(tmp_path)
    _rename_to_legacy(folder)

    ptr = ps.load_pointer(folder)
    loaded = ps.load_catalog(folder, ptr.rev)

    for sid, xyz in raw["source_xyz"].items():
        np.testing.assert_array_equal(ps.load_source_xyz(folder, sid), xyz)
        np.testing.assert_array_equal(
            ps.load_source_assignment(folder, loaded, sid), raw["source_assign"][sid])

    for tid, (xyz, sid_arr, lid_arr) in raw["tree_arrays"].items():
        loaded_xyz, loaded_sid, loaded_lid = ps.load_tree_arrays(folder, loaded, tid)
        order = np.argsort(np.asarray(sid_arr), kind="stable")
        np.testing.assert_array_equal(loaded_xyz, np.asarray(xyz)[order])
        np.testing.assert_array_equal(loaded_sid, np.asarray(sid_arr)[order])
        np.testing.assert_array_equal(loaded_lid, np.asarray(lid_arr)[order])

    assert ps.check_refs(folder, loaded) == []


def test_saving_into_legacy_project_stays_uppercase(tmp_path):
    """大文字の既存プロジェクトへ保存しても、小文字のディレクトリは増えない（§3.2）。"""
    folder, cat, raw = _make_synthetic_project(tmp_path)
    _rename_to_legacy(folder)

    xyz1, sid1, lid1 = raw["tree_arrays"][1]
    cat2 = _save(folder, cat, dirty_trees={1: (xyz1[:2], sid1[:2], lid1[:2])}, run_gc=False)

    assert {p.name for p in (folder / "data").iterdir()} == {"Sources", "Trees"}
    tree1_versions = {p.name for p in (ps._data_trees_dir(folder) / "0001").iterdir()}
    assert tree1_versions == {cat.rev, cat2.rev}


def test_garbage_collection_works_on_legacy_project(tmp_path):
    """大文字の既存プロジェクトでもゴミ回収が働く（§2.4の直し忘れを捕まえる）。"""
    folder, cat0, raw = _make_synthetic_project(tmp_path)
    _rename_to_legacy(folder)
    xyz1, sid1, lid1 = raw["tree_arrays"][1]

    cat1 = _save(folder, cat0, dirty_trees={1: (xyz1[:3], sid1[:3], lid1[:3])})
    cat2 = _save(folder, cat1, dirty_trees={1: (xyz1[:1], sid1[:1], lid1[:1])})

    tree1_versions = {p.name for p in (ps._data_trees_dir(folder) / "0001").iterdir()}
    assert tree1_versions == {cat1.rev, cat2.rev}
    assert cat0.rev not in tree1_versions


def test_pool_dir_prefers_lowercase_when_both_exist(tmp_path):
    parent = tmp_path / "parent"
    parent.mkdir()

    # どちらも無ければ小文字（＝これから作る）
    assert ps._pool_dir(parent, "sources", "Sources") == parent / "sources"

    # 大文字だけあれば大文字
    (parent / "Sources").mkdir()
    assert ps._pool_dir(parent, "sources", "Sources") == parent / "Sources"

    # 両方あれば小文字（大小を区別するFSでのみ意味のある分岐）
    if not _case_sensitive(tmp_path):
        pytest.skip("大小を区別しないファイルシステムでは検証できない")
    (parent / "sources").mkdir()
    assert ps._pool_dir(parent, "sources", "Sources") == parent / "sources"

    # 大文字がファイルなら、ディレクトリとして掴まず小文字を返す
    parent2 = tmp_path / "parent2"
    parent2.mkdir()
    (parent2 / "Sources").write_text("not a directory", encoding="utf-8")
    assert ps._pool_dir(parent2, "sources", "Sources") == parent2 / "sources"


def test_check_refs_on_legacy_project_reports_missing(tmp_path):
    """フォールバックが「存在しない」を「綴りが違う」と取り違えないことの確認。"""
    folder, cat, _ = _make_synthetic_project(tmp_path)
    _rename_to_legacy(folder)

    assignment_file = ps.assignment_path(folder, cat, 1)
    assignment_file.unlink()

    missing = ps.check_refs(folder, cat)
    assert str(assignment_file) in missing
