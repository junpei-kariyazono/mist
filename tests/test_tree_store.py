"""
test_tree_store.py
==================
core/tree_store.py（2プール構成のメモリモデル、docs/data_structure.md §6）のテスト。

GUIには一切依存しない。tests/conftest.py の `built_project` フィクスチャが用意する
合成プロジェクト（2ソース・2個体）をディスクから開いて検証する。

検証の柱:
- 未分類プールから個体を作る … 両プールの点数と pending / dirty_trees の内容
- 個体の点を別個体へ移す     … 由来ソースが一度もロードされていなくても成立すること
- 保存 → 読み直し            … project_store と結合したラウンドトリップ
- 不変条件11                 … 2つのプールが点として交わらない（§5）
"""

from __future__ import annotations

import numpy as np
import pytest

from core import project_store as ps
from core.tree_store import POOL_SOURCE, POOL_TREE, TreeStore, layer_id


def _pool_point_ids(store: TreeStore) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """未分類プールと個体プールが持つ点を (source_id, local_id) の集合として返す。"""
    unclassified = {
        (sid, int(lid))
        for sid, pool in store.loaded_sources.items()
        for lid in pool.local_id
    }
    classified = {
        (int(s), int(l))
        for pool in store.loaded_trees.values()
        for s, l in zip(pool.source_id, pool.local_id)
    }
    return unclassified, classified


def assert_pools_disjoint(store: TreeStore):
    """不変条件11: メモリ上で未分類プールと個体プールは点として交わらない（§6.1）。"""
    unclassified, classified = _pool_point_ids(store)
    assert unclassified & classified == set()


def test_layer_id():
    assert layer_id((POOL_SOURCE, 3)) == "src:3"
    assert layer_id((POOL_TREE, 12)) == "tree:12"


def test_open_rejects_legacy_project(tmp_path):
    """json_versionキーが無い旧形式は例外で開けない（§9、後方互換は持たない）。"""
    folder = tmp_path / "legacy"
    folder.mkdir()
    (folder / "project.json").write_text('{"sources": {"1": "a.las"}}', encoding="utf-8")
    with pytest.raises(ps.UnsupportedProjectVersionError):
        TreeStore.open(folder)


def test_open_creates_new_project(tmp_path):
    """project.jsonが無いフォルダは空の新規プロジェクトとして開ける。"""
    folder = tmp_path / "fresh"
    folder.mkdir()
    store = TreeStore.open(folder)
    assert store.meta.sources == {} and store.meta.trees == {}
    assert (folder / "project.json").exists()
    assert ps.load_project_json(folder).json_version == ps.PROJECT_JSON_VERSION


def test_open_loads_nothing(built_project):
    """遅延ロード: 開いた直後はどのプールもメモリに無いが、一覧は出せる（§6, §11.2）。"""
    store = TreeStore.open(built_project.folder)
    assert store.loaded_sources == {} and store.loaded_trees == {}
    assert store.source_names == {1: "a.las", 2: "b.las"}
    assert store.tree_names == {1: "tree_001", 2: "tree_002"}
    # 未分類%はproject.jsonのキャッシュから算出するので未ロードでも答えられる
    assert store.unclassified_percent()[1] == pytest.approx(70.0)   # 10点中3点が分類済み
    assert store.unclassified_percent()[2] == pytest.approx(62.5)   # 8点中3点が分類済み
    assert store.view_state["visible_indices"] == {}


def test_load_source_keeps_only_unclassified(built_project):
    """ソースのロードは assignment==0 の点だけをメモリに載せる（§6.2）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)

    pool = store.loaded_sources[1]
    expected = np.flatnonzero(built_project.source_assignment[1] == 0)
    assert np.array_equal(pool.local_id, expected)
    assert np.array_equal(pool.xyz, built_project.source_xyz[1][expected])
    assert pool.xyz.dtype == np.float64 and pool.local_id.dtype == np.int32
    # 一次アウトプットはプールキーで引ける
    assert set(store.view_state["visible_indices"]) == {(POOL_SOURCE, 1)}
    assert_pools_disjoint(store)


def test_load_tree_reads_three_arrays(built_project):
    store = TreeStore.open(built_project.folder)
    store.load_tree(1)
    pool = store.loaded_trees[1]
    assert len(pool.xyz) == len(pool.source_id) == len(pool.local_id) == 4
    assert pool.source_id.dtype == np.uint16 and pool.local_id.dtype == np.int32
    assert set(zip(pool.source_id.tolist(), pool.local_id.tolist())) == {(1, 2), (1, 3), (2, 1), (2, 4)}


def test_unload_discards_pool(built_project):
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)
    store.unload_source(1)
    assert store.loaded_sources == {}
    assert (POOL_SOURCE, 1) not in store.view_state["clip_mask"]
    store.unload_tree(1)
    assert store.loaded_trees == {}
    assert store.view_state["visible_indices"] == {}


# ──────────────────────────────────────
# 未分類プール → 個体
# ──────────────────────────────────────

def test_create_tree_from_unclassified(built_project):
    """未分類プールから個体を作ると、点がプール間を移動し pending に記録される（§6.4, §6.5）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    n_before = len(store.loaded_sources[1].xyz)
    moved_local_ids = store.loaded_sources[1].local_id[[0, 1]].copy()

    tree_id = store.create_tree("new_tree", {(POOL_SOURCE, 1): np.array([0, 1])})

    assert tree_id == 3  # next_tree_id が 3 のフィクスチャ
    assert store.meta.next_tree_id == 4
    # 未分類プールは2点減り、個体プールに2点入る（合計は保存される）
    assert len(store.loaded_sources[1].xyz) == n_before - 2
    assert len(store.loaded_trees[tree_id].xyz) == 2
    assert np.array_equal(store.loaded_trees[tree_id].source_id, np.array([1, 1], dtype=np.uint16))
    assert np.array_equal(store.loaded_trees[tree_id].local_id, moved_local_ids)

    # pending: source 1 に対して (移動した local_id, 新しい個体ID) が1件
    assert list(store.pending) == [1]
    assert len(store.pending[1]) == 1
    lids, tid = store.pending[1][0]
    assert np.array_equal(lids, moved_local_ids) and tid == tree_id
    assert store.dirty_trees == {tree_id}
    assert store.has_unsaved_changes()

    # metaのサマリも即座に更新される（右パネルの未分類%が追随するため）
    assert store.meta.sources[1].n_assigned == built_project.meta.sources[1].n_assigned + 2
    assert store.meta.trees[tree_id].n_points == 2
    assert store.meta.trees[tree_id].sources == {1: 2}
    assert_pools_disjoint(store)


def test_create_tree_across_source_and_tree(built_project):
    """未分類点と既存個体の点を混ぜて1つの個体にできる。奪われた側もdirtyになる。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)

    tree_id = store.create_tree("mixed", {
        (POOL_SOURCE, 1): np.array([0]),
        (POOL_TREE, 1): np.array([0, 1]),
    })

    assert len(store.loaded_trees[tree_id].xyz) == 3
    assert len(store.loaded_trees[1].xyz) == 2      # 4点から2点奪われた
    assert store.dirty_trees == {1, tree_id}        # 奪われた側もdirty_treesに入る
    assert store.meta.trees[1].n_points == 2
    assert_pools_disjoint(store)


def test_create_tree_preserves_clip(built_project):
    """Create Tree の後も手動のHide状態（clip）が保たれる（行番号を写像する、§6.4）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    hidden_local_id = int(store.loaded_sources[1].local_id[6])

    store.clip_by_indices_exclude({key: np.array([6])})
    assert len(store.view_state["visible_indices"][key]) == 6  # 7点中1点を隠した

    store.create_tree("t", {key: np.array([0, 1])})

    # 残り5点のうち、隠した点だけが依然として非表示
    visible_local_ids = store.loaded_sources[1].local_id[store.view_state["visible_indices"][key]]
    assert hidden_local_id not in visible_local_ids.tolist()
    assert len(visible_local_ids) == 4
    assert len(store.view_state["clip_history"]) == 0  # 履歴はクリアされる


def test_create_tree_from_empty_selection(built_project):
    """0点の個体も作れて、エントリはリストに残る（§13: 空個体の自動削除はしない）。"""
    store = TreeStore.open(built_project.folder)
    tree_id = store.create_tree("empty", {})
    assert store.meta.trees[tree_id].n_points == 0
    assert store.meta.trees[tree_id].sources == {}
    assert store.pending == {}


# ──────────────────────────────────────
# 個体 → 個体（ソース未ロード）
# ──────────────────────────────────────

def test_move_points_between_trees_without_source_loaded(built_project):
    """個体の点を別個体へ移す操作は、由来ソースをロードしなくても成立する（§6.4）。

    個体プールが source_id / local_id を自分で持っているため、assignment.npy への
    書き戻し情報（pending）をソースを開かずに作れる。
    """
    store = TreeStore.open(built_project.folder)
    store.load_tree(1)
    assert store.loaded_sources == {}  # ソースは一度もロードしない

    src_pool = store.loaded_trees[1]
    rows = np.array([0, 2])
    moved = {(int(s), int(l)) for s, l in
             zip(src_pool.source_id[rows], src_pool.local_id[rows])}

    tree_id = store.create_tree("moved", {(POOL_TREE, 1): rows})

    assert store.loaded_sources == {}
    new_pool = store.loaded_trees[tree_id]
    assert {(int(s), int(l)) for s, l in zip(new_pool.source_id, new_pool.local_id)} == moved
    assert len(store.loaded_trees[1].xyz) == 2

    # 由来ソースごとに pending が積まれている（保存時にassignment.npyへ書き戻される）
    pending_pairs = {
        (sid, int(l))
        for sid, edits in store.pending.items()
        for lids, _ in edits for l in lids
    }
    assert pending_pairs == moved
    for edits in store.pending.values():
        for _, tid in edits:
            assert tid == tree_id
    assert_pools_disjoint(store)


# ──────────────────────────────────────
# 保存 → 読み直し（project_store と結合）
# ──────────────────────────────────────

def test_save_roundtrip(built_project):
    """保存後に読み直すと、個体・assignment・project.json が一致する（§7.1〜7.3）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    store.load_source(2)
    rows1 = np.array([0, 1])
    rows2 = np.array([2])
    expected = {(1, int(l)) for l in store.loaded_sources[1].local_id[rows1]}
    expected |= {(2, int(l)) for l in store.loaded_sources[2].local_id[rows2]}

    tree_id = store.create_tree("saved_tree", {
        (POOL_SOURCE, 1): rows1, (POOL_SOURCE, 2): rows2,
    })
    xyz_before = store.loaded_trees[tree_id].xyz.copy()
    store.save()
    assert not store.has_unsaved_changes()

    # ディスク側: Trees/<tid>/ の3ファイル
    xyz, sid_arr, lid_arr = ps.load_tree_arrays(folder, tree_id)
    assert len(xyz) == 3
    assert {(int(s), int(l)) for s, l in zip(sid_arr, lid_arr)} == expected
    # 並びはsource_id昇順に整えられるので、集合として一致することを確認する
    assert sorted(map(tuple, xyz.tolist())) == sorted(map(tuple, xyz_before.tolist()))

    # ディスク側: Sources/<sid>/assignment.npy が新しい個体IDになっている
    for sid, local_id in expected:
        assert ps.load_source_assignment(folder, sid)[local_id] == tree_id
    # xyz.npy は不変（§4）
    assert np.array_equal(ps.load_source_xyz(folder, 1), built_project.source_xyz[1])

    # 読み直し: 名前・点数・未分類%が一致する
    reopened = TreeStore.open(folder)
    assert reopened.tree_names[tree_id] == "saved_tree"
    assert reopened.meta.trees[tree_id].n_points == 3
    assert reopened.meta.trees[tree_id].sources == {1: 2, 2: 1}
    assert reopened.meta.sources[1].n_assigned == 5   # 元の3点 + 2点
    assert reopened.meta.next_tree_id == store.meta.next_tree_id

    # 読み直したプールが保存前と同じ点を持つ
    reopened.load_tree(tree_id)
    pool = reopened.loaded_trees[tree_id]
    assert {(int(s), int(l)) for s, l in zip(pool.source_id, pool.local_id)} == expected

    # 移動済みの点は未分類プールに再出現しない（不変条件11）
    reopened.load_source(1)
    reopened.load_source(2)
    assert_pools_disjoint(reopened)
    assert ps.validate_project(folder, reopened.meta, deep=True).ok


def test_save_roundtrip_tree_to_tree(built_project):
    """個体間の移動もソースをロードせずに保存でき、assignment.npyへ正しく反映される（§7.2）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_tree(1)
    rows = np.array([0, 1])
    moved = {(int(s), int(l)) for s, l in
             zip(store.loaded_trees[1].source_id[rows], store.loaded_trees[1].local_id[rows])}

    tree_id = store.create_tree("stolen", {(POOL_TREE, 1): rows})
    store.save()

    for sid, local_id in moved:
        assert ps.load_source_assignment(folder, sid)[local_id] == tree_id
    # 奪われた側も書き直されている
    _, sid_arr, lid_arr = ps.load_tree_arrays(folder, 1)
    assert {(int(s), int(l)) for s, l in zip(sid_arr, lid_arr)} & moved == set()
    assert ps.validate_project(folder, TreeStore.open(folder).meta, deep=True).ok


def test_save_interrupted_before_commit_point_reverts_everything(built_project, monkeypatch):
    """§7.4: save()がコミット点(manifest.jsonの置換)より前で中断すると、保存は
    一切反映されない（全部戻る）。TreeStore.saveの全書き込みが1つのCommitContextに
    まとまっていることの確認でもある。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    local_id = int(store.loaded_sources[1].local_id[0])
    tree_id = store.create_tree("t", {(POOL_SOURCE, 1): np.array([0])})

    original_replace = ps.os.replace

    def flaky_replace(src, dst, *a, **k):
        if str(dst).endswith(ps.MANIFEST_NAME):
            raise RuntimeError("simulated crash before commit point")
        return original_replace(src, dst, *a, **k)

    monkeypatch.setattr(ps.os, "replace", flaky_replace)
    with pytest.raises(RuntimeError):
        store.save()
    monkeypatch.undo()

    assert (folder / ps.COMMIT_DIRNAME).exists()
    assert not (folder / ps.COMMIT_DIRNAME / ps.MANIFEST_NAME).exists()

    # 開き直すとrecover_commitがロールバックし、保存前と同じ状態のまま
    reopened = TreeStore.open(folder)
    assert not (folder / ps.COMMIT_DIRNAME).exists()
    assert tree_id not in reopened.meta.trees
    assert ps.load_source_assignment(folder, 1)[local_id] == 0


def test_save_interrupted_after_commit_point_completes_on_reopen(built_project, monkeypatch):
    """§7.4: コミット点(manifest.json置換)の後で中断しても、次に開いたときに
    ロールフォワードで完了する（全部進む）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    local_id = int(store.loaded_sources[1].local_id[0])
    tree_id = store.create_tree("t", {(POOL_SOURCE, 1): np.array([0])})

    original_replace = ps.os.replace
    pair_replace_calls = {"n": 0}

    def flaky_replace(src, dst, *a, **k):
        if str(dst).endswith(ps.MANIFEST_NAME):
            return original_replace(src, dst, *a, **k)  # コミット点自体は成功させる
        pair_replace_calls["n"] += 1
        if pair_replace_calls["n"] == 1:
            raise RuntimeError("simulated crash mid roll-forward")
        return original_replace(src, dst, *a, **k)

    monkeypatch.setattr(ps.os, "replace", flaky_replace)
    with pytest.raises(RuntimeError):
        store.save()
    monkeypatch.undo()

    # コミット点は通過済み: manifest.jsonが残っている
    assert (folder / ps.COMMIT_DIRNAME / ps.MANIFEST_NAME).exists()

    reopened = TreeStore.open(folder)  # 内部のrecover_commitがロールフォワードする
    assert not (folder / ps.COMMIT_DIRNAME).exists()
    assert tree_id in reopened.meta.trees
    assert ps.load_source_assignment(folder, 1)[local_id] == tree_id


def test_load_source_applies_pending(built_project):
    """未保存のpendingがあるソースを後からロードしても、移動済みの点は復活しない。

    ディスクのassignment.npyはまだ古いため、pendingを適用せずに ==0 を取ると
    個体へ移した点が未分類プールに再出現し、不変条件11を破ってしまう。
    """
    store = TreeStore.open(built_project.folder)
    store.load_tree(1)
    rows = np.array([0, 1])
    moved = {(int(s), int(l)) for s, l in
             zip(store.loaded_trees[1].source_id[rows], store.loaded_trees[1].local_id[rows])}
    store.create_tree("pending_tree", {(POOL_TREE, 1): rows})

    store.load_source(1)
    store.load_source(2)

    loaded_points = {(sid, int(l)) for sid, pool in store.loaded_sources.items()
                     for l in pool.local_id}
    assert loaded_points & moved == set()
    assert_pools_disjoint(store)


def test_unload_dirty_tree_is_refused(built_project):
    """未保存の変更がある個体はアンロードできない（メモリが唯一の真値のため、§11.5）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    tree_id = store.create_tree("t", {(POOL_SOURCE, 1): np.array([0])})
    with pytest.raises(ValueError):
        store.unload_tree(tree_id)
    assert tree_id in store.loaded_trees

    store.save()
    store.unload_tree(tree_id)  # 保存後は破棄できる
    assert tree_id not in store.loaded_trees


def test_unloaded_source_keeps_pending(built_project):
    """pendingを持つソースをアンロードしても、その変更は保存時に書き戻される。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    local_id = int(store.loaded_sources[1].local_id[0])
    tree_id = store.create_tree("t", {(POOL_SOURCE, 1): np.array([0])})

    store.unload_source(1)
    assert store.pending  # pendingはプールと独立に残る
    store.save()
    assert ps.load_source_assignment(folder, 1)[local_id] == tree_id


# ──────────────────────────────────────
# 表示状態（プール単位）
# ──────────────────────────────────────

def test_visibility_and_lock_are_per_pool(built_project):
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)
    src_key, tree_key = (POOL_SOURCE, 1), (POOL_TREE, 1)
    assert set(store.view_state["visible_indices"]) == {src_key, tree_key}

    store.set_source_visible(1, False)
    assert set(store.view_state["visible_indices"]) == {tree_key}

    store.set_source_visible(1, True)
    store.set_tree_locked(1, True)
    # ロックは表示に影響せず、選択対象からだけ外れる
    assert set(store.view_state["visible_indices"]) == {src_key, tree_key}
    assert set(store.view_state["selectable_indices"]) == {src_key}


def test_height_range_filters_both_pools(built_project):
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)
    store.set_height_range((-1.0, -0.5))  # どの点も入らない範囲
    assert store.view_state["visible_indices"] == {}
    store.set_height_range(None)
    assert len(store.view_state["visible_indices"]) == 2


def test_hide_undo_reset(built_project):
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    n = len(store.loaded_sources[1].xyz)

    store.clip_by_indices_exclude({key: np.array([0, 1])})
    assert len(store.view_state["visible_indices"][key]) == n - 2

    assert store.undo_clip() is True
    assert len(store.view_state["visible_indices"][key]) == n
    assert store.undo_clip() is False

    store.clip_by_indices_exclude({key: np.array([0])})
    store.reset_clip()
    assert len(store.view_state["visible_indices"][key]) == n
    assert len(store.view_state["clip_history"]) == 0


def test_clip_mask_is_bool_and_hide_undo_hide_reset_roundtrip(built_project):
    """clip_maskはプールと同じ長さのboolマスク（§12.2）。Hide→Undo→Hide→Resetの
    往復で、隠した行・戻した行がマスクの値として正しく行き来する。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    n = len(store.loaded_sources[1].xyz)

    mask = store.view_state["clip_mask"][key]
    assert mask.dtype == bool and len(mask) == n and mask.all()

    store.clip_by_indices_exclude({key: np.array([0, 1])})
    mask = store.view_state["clip_mask"][key]
    assert mask.tolist() == [False, False] + [True] * (n - 2)
    assert len(store.view_state["visible_indices"][key]) == n - 2

    assert store.undo_clip() is True
    assert store.view_state["clip_mask"][key].all()

    store.clip_by_indices_exclude({key: np.array([3])})
    mask = store.view_state["clip_mask"][key]
    assert not mask[3] and mask.sum() == n - 1

    store.reset_clip()
    assert store.view_state["clip_mask"][key].all()
    assert len(store.view_state["visible_indices"][key]) == n
    assert len(store.view_state["clip_history"]) == 0


def test_create_tree_shrinks_clip_mask_by_position(built_project):
    """Create Treeでプールから行が抜けた後も、Hideしていた行が正しい新しい行番号で
    非表示のまま維持される（旧_remap_clipのcumsum写像に相当する挙動。§12.2で
    最も壊れやすい箇所）。移動する行がHide行の前後にまたがるケースを検証する。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    pool = store.loaded_sources[1]
    n = len(pool.xyz)
    hidden_local_ids = {int(pool.local_id[2]), int(pool.local_id[5])}

    store.clip_by_indices_exclude({key: np.array([2, 5])})

    # 隠した行(2,5)の前後にまたがる行(0,1,3)を個体へ移す
    store.create_tree("t2", {key: np.array([0, 1, 3])})

    remaining_pool = store.loaded_sources[1]
    mask = store.view_state["clip_mask"][key]
    assert len(remaining_pool.xyz) == n - 3
    assert len(mask) == n - 3

    hidden_positions = [i for i, lid in enumerate(remaining_pool.local_id)
                        if int(lid) in hidden_local_ids]
    assert len(hidden_positions) == 2
    assert not mask[hidden_positions].any()
    assert mask.sum() == len(mask) - 2
    assert_pools_disjoint(store)


def test_loaded_bbox_combines_only_loaded_pools(built_project):
    """高さクリップのスライダー範囲はロード済みプールのbboxの合成にする（§11.4）。

    project.jsonのキャッシュ済みbboxを合成するだけで、npyは読まない。
    """
    store = TreeStore.open(built_project.folder)
    assert store.loaded_bbox() is None  # 何もロードしていなければNone

    store.load_source(1)
    only_source1 = store.loaded_bbox()
    assert np.array_equal(only_source1[0], built_project.meta.sources[1].bbox[0])
    assert np.array_equal(only_source1[1], built_project.meta.sources[1].bbox[1])

    store.load_tree(2)  # tree2はsource1・source2の両方に由来する点を持つ
    combined = store.loaded_bbox()
    expected_lo = np.minimum(
        np.array(built_project.meta.sources[1].bbox[0]),
        np.array(built_project.meta.trees[2].bbox[0]),
    )
    expected_hi = np.maximum(
        np.array(built_project.meta.sources[1].bbox[1]),
        np.array(built_project.meta.trees[2].bbox[1]),
    )
    assert np.array_equal(combined[0], expected_lo)
    assert np.array_equal(combined[1], expected_hi)

    store.unload_source(1)
    store.unload_tree(2)
    assert store.loaded_bbox() is None  # 全てアンロードすればNoneに戻る


def test_add_source_registers_without_loading(built_project):
    """インポートは常にアンロード状態で完了する（§11.3）。"""
    store = TreeStore.open(built_project.folder)
    source_id = store.add_source("c.las", 100, ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)))
    assert source_id == 3 and store.meta.next_source_id == 4
    assert store.meta.sources[source_id].n_assigned == 0
    assert store.loaded_sources == {}
    assert store.unclassified_percent()[source_id] == pytest.approx(100.0)


def test_rename_tree_touches_only_meta(built_project):
    store = TreeStore.open(built_project.folder)
    store.rename_tree(1, "renamed")
    assert store.tree_names[1] == "renamed"
    assert not store.has_unsaved_changes()  # npyは書き直さない（§7.5）
    ps.save_project_json(built_project.folder, store.meta)
    assert TreeStore.open(built_project.folder).tree_names[1] == "renamed"
