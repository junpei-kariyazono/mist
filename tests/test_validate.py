"""検証関数 validate_light / validate_deep / validate_project に関するテスト
（docs/data_structure.md §5 不変条件, §7.6）。"""

from __future__ import annotations

import numpy as np

from core import project_store as ps


def _invariants(result: ps.ValidationResult) -> set:
    return {issue.invariant for issue in result.issues}


def test_valid_project_has_no_issues(built_project):
    light = ps.validate_light(built_project.folder, built_project.meta)
    assert light.ok
    assert light.issues == []

    full = ps.validate_project(built_project.folder, built_project.meta, deep=True)
    assert full.ok
    assert full.issues == []


def test_validate_project_default_is_light_only(built_project, monkeypatch):
    calls = []
    monkeypatch.setattr(ps, "validate_deep", lambda *a, **k: calls.append(1) or ps.ValidationResult(True))
    ps.validate_project(built_project.folder, built_project.meta)
    assert calls == []  # deep=Falseならvalidate_deepは呼ばれない


def test_invariant1_length_mismatch_source(built_project):
    """不変条件1: xyz/assignmentの長さとproject.json.n_pointsが食い違う。"""
    bad_assignment = np.zeros(9, dtype=np.int32)  # 本来は10点のところ9点にする
    ps.save_source_assignment(built_project.folder, 1, bad_assignment)

    result = ps.validate_light(built_project.folder, built_project.meta)
    assert not result.ok
    assert 1 in _invariants(result)


def test_invariant2_length_mismatch_tree(built_project):
    """不変条件2: Treesの3ファイルの長さとproject.json.n_pointsが食い違う。"""
    xyz, sid, lid = built_project.tree_arrays[1]
    ps.save_tree_arrays(built_project.folder, 1, xyz[:-1], sid[:-1], lid[:-1])  # 4点→3点

    result = ps.validate_light(built_project.folder, built_project.meta)
    assert not result.ok
    assert 2 in _invariants(result)


def test_invariant3_json_summary_mismatch(built_project):
    """不変条件3: sum(trees[tid].sources.values()) と trees[tid].n_points がjson内で食い違う。"""
    meta = built_project.meta
    meta.trees[1].n_points = 999  # sources={1:2, 2:2} の合計(4)と食い違わせる
    ps.save_project_json(built_project.folder, meta)

    result = ps.validate_light(built_project.folder, meta)
    assert not result.ok
    assert 3 in _invariants(result)


def test_invariant4_source_id_set_mismatch(built_project):
    """不変条件4: np.unique(source_id)の集合とtrees[tid].sourcesのキー集合が食い違う。"""
    xyz, sid, lid = built_project.tree_arrays[1]
    bad_sid = sid.copy()
    bad_sid[:] = 1  # 本来 {1,2} のところ全部1にしてしまう
    ps.save_tree_arrays(built_project.folder, 1, xyz, bad_sid, lid)

    result = ps.validate_light(built_project.folder, built_project.meta)
    assert not result.ok
    assert 4 in _invariants(result)


def test_invariant6_local_id_out_of_range(built_project):
    """不変条件6: local_id[i] がそのソースの点数を超えている。"""
    xyz, sid, lid = built_project.tree_arrays[1]
    bad_lid = lid.copy()
    bad_lid[0] = 9999  # source 1 は10点しかない
    ps.save_tree_arrays(built_project.folder, 1, xyz, sid, bad_lid)

    result = ps.validate_light(built_project.folder, built_project.meta)
    assert not result.ok
    assert 6 in _invariants(result)


def test_invariant9_negative_assignment(built_project):
    """不変条件9: assignment.npyに負の値が含まれる（Remain廃止後は負値は存在しないはず）。"""
    bad_assignment = built_project.source_assignment[1].copy()
    bad_assignment[0] = -1
    ps.save_source_assignment(built_project.folder, 1, bad_assignment)

    result = ps.validate_light(built_project.folder, built_project.meta)
    assert not result.ok
    assert 9 in _invariants(result)


def test_invariant10_source_id_zero(built_project):
    """不変条件10: source_id.npyに0（無効値センチネル）が含まれる。"""
    xyz, sid, lid = built_project.tree_arrays[1]
    bad_sid = sid.copy()
    bad_sid[0] = 0
    ps.save_tree_arrays(built_project.folder, 1, xyz, bad_sid, lid)

    result = ps.validate_light(built_project.folder, built_project.meta)
    assert not result.ok
    assert 10 in _invariants(result)


def test_missing_files_reported_as_structural_issue(built_project):
    (ps.source_dir(built_project.folder, 2) / "xyz.npy").unlink()

    result = ps.validate_light(built_project.folder, built_project.meta)
    assert not result.ok
    assert None in _invariants(result)
    assert any(issue.source_id == 2 for issue in result.issues)


def test_invariant5_assignment_mismatch_deep_only(built_project):
    """不変条件5: Sources側assignment.npy[local_id] != tree_id。validate_lightでは検出できない。"""
    bad_assignment = built_project.source_assignment[1].copy()
    bad_assignment[2] = 5  # tree1に属するはずの点をよそのtree_idに書き換える
    ps.save_source_assignment(built_project.folder, 1, bad_assignment)

    light = ps.validate_light(built_project.folder, built_project.meta)
    assert light.ok  # light側の対象外（軽量チェックのみ）

    deep = ps.validate_deep(built_project.folder, built_project.meta)
    assert not deep.ok
    assert 5 in _invariants(deep)


def test_invariant8_xyz_mismatch_deep_only(built_project):
    """不変条件8: Trees側xyzとSources側xyzが一致しない。validate_lightでは検出できない。"""
    xyz, sid, lid = built_project.tree_arrays[1]
    bad_xyz = xyz.copy()
    bad_xyz[0, 0] += 12345.0
    ps.save_tree_arrays(built_project.folder, 1, bad_xyz, sid, lid)

    light = ps.validate_light(built_project.folder, built_project.meta)
    assert light.ok

    deep = ps.validate_deep(built_project.folder, built_project.meta)
    assert not deep.ok
    assert 8 in _invariants(deep)


def test_validate_project_deep_true_combines_both(built_project):
    bad_assignment = built_project.source_assignment[1].copy()
    bad_assignment[2] = 5
    ps.save_source_assignment(built_project.folder, 1, bad_assignment)

    result = ps.validate_project(built_project.folder, built_project.meta, deep=True)
    assert not result.ok
    assert 5 in _invariants(result)
