"""サマリ再計算・リペア（docs/data_structure.md §4, §7.6）に関するテスト。

- recompute_summaryが npy の実データから正しい値を再生成すること
- repair_trees_from_assignment / repair_assignment_from_trees がそれぞれ正しく再構築できること
- 検証(validate_light)が、サマリのキャッシュ不整合(fixable_by_summary=True)と
  npy自体の矛盾(fixable_by_summary=False)を正しく区別できること
"""

from __future__ import annotations

import numpy as np
import pytest

from core import project_store as ps


# ──────────────────────────────────────
# recompute_summary
# ──────────────────────────────────────

def test_recompute_summary_fixes_stale_cache(built_project):
    meta = built_project.meta
    meta.sources[1].n_points = 999
    meta.sources[1].n_assigned = 111
    meta.trees[1].n_points = 999
    meta.trees[1].sources = {1: 999}

    new_meta = ps.recompute_summary(built_project.folder, meta)

    assert new_meta.sources[1].n_points == 10
    assert new_meta.sources[1].n_assigned == 3  # assign1: index 2,3,6 が分類済み
    assert new_meta.trees[1].n_points == 4
    assert new_meta.trees[1].sources == {1: 2, 2: 2}
    # 真値（名前・ID採番）はそのまま引き継がれる（§4）
    assert new_meta.sources[1].name == "a.las"
    assert new_meta.next_source_id == meta.next_source_id
    assert new_meta.next_tree_id == meta.next_tree_id


def test_recompute_summary_computes_correct_bbox(built_project):
    new_meta = ps.recompute_summary(built_project.folder, built_project.meta)
    xyz1 = built_project.source_xyz[1]
    expected = (tuple(float(v) for v in xyz1.min(axis=0)),
                tuple(float(v) for v in xyz1.max(axis=0)))
    assert new_meta.sources[1].bbox == expected


def test_recompute_summary_does_not_save_to_disk(built_project):
    """recompute_summaryは呼び出し側がsave_project_jsonするまでproject.jsonを書き換えない。"""
    before = ps.load_project_json(built_project.folder)
    meta = built_project.meta
    meta.sources[1].n_points = 999
    ps.recompute_summary(built_project.folder, meta)

    after = ps.load_project_json(built_project.folder)
    assert after.sources[1].n_points == before.sources[1].n_points


# ──────────────────────────────────────
# validate_light: fixable_by_summary の分類
# ──────────────────────────────────────

def test_stale_json_n_points_is_fixable_by_summary(built_project):
    """npy同士は矛盾なく、json側のn_pointsキャッシュだけがずれている場合はTrue。"""
    meta = built_project.meta
    meta.sources[1].n_points = 999

    result = ps.validate_light(built_project.folder, meta)
    issue = next(i for i in result.issues if i.invariant == 1 and i.source_id == 1)
    assert issue.fixable_by_summary is True


def test_xyz_assignment_length_mismatch_is_not_fixable_by_summary(built_project):
    """xyz.npyとassignment.npy自体の長さが食い違うのはnpyの実データ破損であり、
    サマリの再計算では直せない。"""
    bad_assignment = np.zeros(9, dtype=np.int32)  # 本来10点
    ps.save_source_assignment(built_project.folder, 1, bad_assignment)

    result = ps.validate_light(built_project.folder, built_project.meta)
    issue = next(i for i in result.issues if i.invariant == 1 and i.source_id == 1)
    assert issue.fixable_by_summary is False


def test_stale_tree_sources_map_is_fixable_by_summary(built_project):
    meta = built_project.meta
    meta.trees[1].sources = {1: 4}  # 本来{1: 2, 2: 2}（sum=4なので不変条件3は満たす）

    result = ps.validate_light(built_project.folder, meta)
    issue = next(i for i in result.issues if i.invariant == 4)
    assert issue.fixable_by_summary is True


def test_local_id_out_of_range_is_not_fixable_by_summary(built_project):
    xyz, sid, lid = built_project.tree_arrays[1]
    bad_lid = lid.copy()
    bad_lid[0] = 9999
    ps.save_tree_arrays(built_project.folder, 1, xyz, sid, bad_lid)

    result = ps.validate_light(built_project.folder, built_project.meta)
    issue = next(i for i in result.issues if i.invariant == 6)
    assert issue.fixable_by_summary is False


def test_negative_assignment_is_not_fixable_by_summary(built_project):
    bad_assignment = built_project.source_assignment[1].copy()
    bad_assignment[0] = -1
    ps.save_source_assignment(built_project.folder, 1, bad_assignment)

    result = ps.validate_light(built_project.folder, built_project.meta)
    issue = next(i for i in result.issues if i.invariant == 9)
    assert issue.fixable_by_summary is False


# ──────────────────────────────────────
# repair_trees_from_assignment: assignment.npyを真とする
# ──────────────────────────────────────

def test_repair_trees_from_assignment_rebuilds_corrupted_tree(built_project):
    folder = built_project.folder
    xyz, sid, lid = built_project.tree_arrays[1]
    bad_sid = sid.copy()
    bad_sid[:] = 1  # source_id.npyを壊す(本来{1,2}なのに全部1にする)
    ps.save_tree_arrays(folder, 1, xyz, bad_sid, lid)
    assert not ps.validate_light(folder, built_project.meta).ok

    new_meta = ps.repair_trees_from_assignment(folder, built_project.meta)

    assert ps.validate_project(folder, new_meta, deep=True).ok
    assert new_meta.trees[1].sources == {1: 2, 2: 2}
    assert new_meta.trees[2].sources == {1: 1, 2: 1}
    # 名前は保持される
    assert new_meta.trees[1].name == "tree_001"


def test_repair_trees_from_assignment_registers_unknown_tree_id(built_project):
    """project.jsonに存在しないtree_idがassignment.npyにだけ現れる場合はrecovered_名で登録する。"""
    folder = built_project.folder
    assignment = ps.load_source_assignment(folder, 1).copy()
    assignment[8] = 99  # 元は未分類だった点(source1のindex8)をtree 99にする
    ps.save_source_assignment(folder, 1, assignment)

    new_meta = ps.repair_trees_from_assignment(folder, built_project.meta)

    assert 99 in new_meta.trees
    assert new_meta.trees[99].name == "recovered_0099"
    assert new_meta.trees[99].n_points == 1
    assert new_meta.trees[99].sources == {1: 1}
    assert new_meta.next_tree_id > 99
    assert ps.validate_project(folder, new_meta, deep=True).ok


def test_repair_trees_from_assignment_keeps_empty_tree_entries(built_project):
    """assignment.npyのどこにも現れなくなったtree_idも0点のエントリとして残す（§13）。"""
    folder = built_project.folder
    # tree2に属する点をすべて未分類(0)へ戻す
    for sid in (1, 2):
        assignment = ps.load_source_assignment(folder, sid).copy()
        assignment[assignment == 2] = 0
        ps.save_source_assignment(folder, sid, assignment)

    new_meta = ps.repair_trees_from_assignment(folder, built_project.meta)

    assert 2 in new_meta.trees
    assert new_meta.trees[2].n_points == 0
    assert new_meta.trees[2].sources == {}
    xyz, sid_arr, lid_arr = ps.load_tree_arrays(folder, 2)
    assert len(xyz) == 0 and len(sid_arr) == 0 and len(lid_arr) == 0


# ──────────────────────────────────────
# repair_assignment_from_trees: Trees/*/を真とする
# ──────────────────────────────────────

def test_repair_assignment_from_trees_rebuilds_corrupted_assignment(built_project):
    folder = built_project.folder
    bad_assignment = built_project.source_assignment[1].copy()
    bad_assignment[2] = 0  # 本来tree1に属する点を未分類に戻してしまう
    ps.save_source_assignment(folder, 1, bad_assignment)
    assert not ps.validate_deep(folder, built_project.meta).ok

    new_meta = ps.repair_assignment_from_trees(folder, built_project.meta)

    assert ps.validate_project(folder, new_meta, deep=True).ok
    assert ps.load_source_assignment(folder, 1)[2] == 1


def test_repair_assignment_from_trees_resets_unclaimed_points_to_zero(built_project):
    """Treesのどの個体からも参照されなくなった点はassignment=0(未分類)に戻る。"""
    folder = built_project.folder
    bad_assignment = built_project.source_assignment[1].copy()
    bad_assignment[6] = 0  # 本来tree2に属する点(index6)を未分類に書き換えて壊す
    ps.save_source_assignment(folder, 1, bad_assignment)

    new_meta = ps.repair_assignment_from_trees(folder, built_project.meta)

    assert ps.load_source_assignment(folder, 1)[6] == 2  # Trees側の記録どおりtree2に戻る
    assert ps.validate_project(folder, new_meta, deep=True).ok


def test_repair_assignment_from_trees_detects_conflict_and_writes_nothing(built_project):
    """同じ点を2つの個体が主張している場合は書き込まずにRepairConflictErrorを送出する。"""
    folder = built_project.folder
    xyz2, sid2, lid2 = built_project.tree_arrays[2]
    # tree2に、tree1が既に主張しているsource1のlocal_id=2を混入させて重複主張を作る
    conflicting_sid = np.append(sid2, np.uint16(1))
    conflicting_lid = np.append(lid2, np.int32(2))
    conflicting_xyz = np.vstack([xyz2, built_project.source_xyz[1][[2]]])
    ps.save_tree_arrays(folder, 2, conflicting_xyz, conflicting_sid, conflicting_lid)

    original_assignment = ps.load_source_assignment(folder, 1).copy()
    with pytest.raises(ps.RepairConflictError):
        ps.repair_assignment_from_trees(folder, built_project.meta)

    assert np.array_equal(ps.load_source_assignment(folder, 1), original_assignment)
    # project.jsonも書き換わっていない
    assert ps.load_project_json(folder).trees[1].name == "tree_001"
