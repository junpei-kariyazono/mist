"""
test_tree_store.py
==================
core/tree_store.py（2プール構成のメモリモデル）のテスト。

メモリモデルは v2 から変更されておらず、永続層だけが `docs/developer_guide.md`
（世代つきの参照方式）に置き換わっている。

GUIには一切依存しない。tests/conftest.py の `built_project` フィクスチャが用意する
合成プロジェクト（2ソース・2個体）をディスクから開いて検証する。

検証の柱:
- 未分類プールから個体を作る … 両プールの点数と pending / dirty_trees の内容
- 個体の点を別個体へ移す     … 由来ソースが一度もロードされていなくても成立すること
- 保存 → 読み直し            … project_store と結合したラウンドトリップ（v3 §4.1）
- 世代                       … 保存が1世代を作り、dirtyでないオブジェクトを書かないこと
- 不変条件11                 … 2つのプールが点として交わらない
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import laspy

from core import project_store as ps
from core.tree_store import (
    POOL_SOURCE, POOL_TREE, TreeStore, layer_id,
    ProjectPointerMissingError, ProjectRefsMissingError,
    DuplicateSource, DuplicateSourceNameError,
    source_name_key, source_display_name, default_source_name, find_duplicate_sources,
)


def _data_file_set(folder) -> set[tuple[str, ...]]:
    """data/ 配下のファイルを (Sources|Trees, id, rev, filename) の集合として返す。

    「dirtyでないオブジェクトのファイルが書かれていない」ことを、増えたファイルの
    差分として確認するために使う。
    """
    data_dir = folder / ps.DATA_DIRNAME
    if not data_dir.is_dir():
        return set()
    return {p.relative_to(data_dir).parts for p in data_dir.rglob("*") if p.is_file()}


def _write_las_file(path, xyz: np.ndarray):
    """テスト用の小さなLASファイルを書く。"""
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.offsets = xyz.min(axis=0)
    header.scales = [0.001, 0.001, 0.001]
    las = laspy.LasData(header)
    las.x, las.y, las.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    las.write(str(path))
    return path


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
    """不変条件11: メモリ上で未分類プールと個体プールは点として交わらない。"""
    unclassified, classified = _pool_point_ids(store)
    assert unclassified & classified == set()


def test_layer_id():
    assert layer_id((POOL_SOURCE, 3)) == "src:3"
    assert layer_id((POOL_TREE, 12)) == "tree:12"


def test_open_rejects_legacy_project(tmp_path):
    """json_versionキーが無い旧形式は例外で開けない（後方互換は持たない）。"""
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
    pointer = ps.load_pointer(folder)
    assert pointer.json_version == ps.PROJECT_JSON_VERSION
    # 最初の世代が作られ、ポインタがそれを指している（1つ前は無い）
    assert pointer.rev == store.meta.rev
    assert pointer.prev_rev is None
    assert (folder / ps.REVS_DIRNAME / f"{store.meta.rev}.json").exists()


def test_open_loads_nothing(built_project):
    """遅延ロード: 開いた直後はどのプールもメモリに無いが、一覧は出せる。"""
    store = TreeStore.open(built_project.folder)
    assert store.loaded_sources == {} and store.loaded_trees == {}
    assert store.source_names == {1: "a.las", 2: "b.las"}
    assert store.tree_names == {1: "tree_001", 2: "tree_002"}
    # 未分類%はproject.jsonのキャッシュから算出するので未ロードでも答えられる
    assert store.unclassified_percent()[1] == pytest.approx(70.0)   # 10点中3点が分類済み
    assert store.unclassified_percent()[2] == pytest.approx(62.5)   # 8点中3点が分類済み
    assert store.view_state["visible_indices"] == {}


def test_load_source_keeps_only_unclassified(built_project):
    """ソースのロードは assignment==0 の点だけをメモリに載せる。"""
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
    assert 1 not in store.view_state["source_visible"]
    assert 1 not in store.view_state["source_locked"]
    store.unload_tree(1)
    assert store.loaded_trees == {}
    assert store.view_state["visible_indices"] == {}


def test_unload_forgets_visibility_and_lock(built_project):
    """アンロードでeye/lockを捨てる。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)
    store.set_source_visible(1, False)
    store.set_tree_locked(1, True)

    store.unload_source(1)
    store.unload_tree(1)
    assert 1 not in store.view_state["source_visible"]
    assert 1 not in store.view_state["source_locked"]
    assert 1 not in store.view_state["tree_visible"]
    assert 1 not in store.view_state["tree_locked"]


def test_reload_after_unload_is_visible_again(built_project):
    """報告された症状そのもの: 非表示のままアンロード→再ロードで表示に戻る。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.set_source_visible(1, False)
    assert (POOL_SOURCE, 1) not in store.view_state["visible_indices"]

    store.unload_source(1)
    store.load_source(1)
    assert store.view_state["source_visible"][1] is True
    assert (POOL_SOURCE, 1) in store.view_state["visible_indices"]


def test_reload_resets_lock_too(built_project):
    """lockも同じ寿命。"""
    store = TreeStore.open(built_project.folder)
    store.load_tree(1)
    store.set_tree_locked(1, True)
    assert (POOL_TREE, 1) not in store.view_state["selectable_indices"]

    store.unload_tree(1)
    store.load_tree(1)
    assert store.view_state["tree_locked"][1] is False
    assert (POOL_TREE, 1) in store.view_state["selectable_indices"]


def test_view_flags_exist_only_for_loaded_pools(built_project):
    """不変条件: フラグ辞書のキー集合＝ロード済みプール。

    ロードしていないソース・個体の行は作られない（`add_source` は色だけ配る）。
    """
    store = TreeStore.open(built_project.folder)
    assert store.view_state["source_visible"] == {}
    assert store.view_state["tree_visible"] == {}
    assert store.source_colors                      # 色は目録の全件ぶん配られている

    store.load_source(1)
    assert set(store.view_state["source_visible"]) == {1}
    assert set(store.view_state["source_locked"]) == {1}

    store.unload_source(1)
    assert store.view_state["source_visible"] == {}


# ──────────────────────────────────────
# 未分類プール → 個体
# ──────────────────────────────────────

def test_create_tree_from_unclassified(built_project):
    """未分類プールから個体を作ると、点がプール間を移動し pending に記録される。"""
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
    """Create Tree の後も手動のHide状態（clip）が保たれる（行番号を写像する）。"""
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
    """0点の個体も作れて、エントリはリストに残る（空個体の自動削除はしない）。"""
    store = TreeStore.open(built_project.folder)
    tree_id = store.create_tree("empty", {})
    assert store.meta.trees[tree_id].n_points == 0
    assert store.meta.trees[tree_id].sources == {}
    assert store.pending == {}


# ──────────────────────────────────────
# 個体 → 個体（ソース未ロード）
# ──────────────────────────────────────

def test_move_points_between_trees_without_source_loaded(built_project):
    """個体の点を別個体へ移す操作は、由来ソースをロードしなくても成立する。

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
    """保存後に読み直すと、個体・assignment・project.json が一致する（〜7.3）。"""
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

    # ディスク側: data/Trees/<tid>/<ref>/ の3ファイル
    xyz, sid_arr, lid_arr = ps.load_tree_arrays(folder, store.meta, tree_id)
    assert len(xyz) == 3
    assert {(int(s), int(l)) for s, l in zip(sid_arr, lid_arr)} == expected
    # 並びはsource_id昇順に整えられるので、集合として一致することを確認する
    assert sorted(map(tuple, xyz.tolist())) == sorted(map(tuple, xyz_before.tolist()))

    # ディスク側: 新しい版の assignment.npy が新しい個体IDになっている
    for sid, local_id in expected:
        assert ps.load_source_assignment(folder, store.meta, sid)[local_id] == tree_id
    # raw/ の xyz.npy は不変（v3 §1.1）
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
    # 目録が参照するファイルはすべて実在する（不変条件12、v3 §5.2）
    assert ps.check_refs(folder, reopened.meta) == []


def test_save_roundtrip_tree_to_tree(built_project):
    """個体間の移動もソースをロードせずに保存でき、assignment.npyへ正しく反映される。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_tree(1)
    rows = np.array([0, 1])
    moved = {(int(s), int(l)) for s, l in
             zip(store.loaded_trees[1].source_id[rows], store.loaded_trees[1].local_id[rows])}

    tree_id = store.create_tree("stolen", {(POOL_TREE, 1): rows})
    store.save()

    for sid, local_id in moved:
        assert ps.load_source_assignment(folder, store.meta, sid)[local_id] == tree_id
    # 奪われた側も書き直されている
    _, sid_arr, lid_arr = ps.load_tree_arrays(folder, store.meta, 1)
    assert {(int(s), int(l)) for s, l in zip(sid_arr, lid_arr)} & moved == set()
    assert ps.check_refs(folder, TreeStore.open(folder).meta) == []


def test_save_interrupted_before_commit_point_changes_nothing(built_project, monkeypatch):
    """コミット点（project.jsonの置換）より前で中断すると、ディスクの状態は変わらない
    （v3 §4.1）。

    v3の保存は既存のファイルに一切触れないので、中断しても中間状態は生まれない。
    書きかけの版はどちらの目録にも載らない孤児として残るだけで、次のゴミ回収で消える。
    ロールフォワード / ロールバックの復旧処理は不要になった。
    """
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    local_id = int(store.loaded_sources[1].local_id[0])
    tree_id = store.create_tree("t", {(POOL_SOURCE, 1): np.array([0])})

    pointer_before = (folder / ps.PROJECT_JSON_NAME).read_bytes()
    original_replace = ps.os.replace

    def flaky_replace(src, dst, *a, **k):
        if str(dst).endswith(ps.PROJECT_JSON_NAME):
            raise RuntimeError("simulated crash at the commit point")
        return original_replace(src, dst, *a, **k)

    monkeypatch.setattr(ps.os, "replace", flaky_replace)
    with pytest.raises(RuntimeError):
        store.save()
    monkeypatch.undo()

    # ポインタは元のまま。未保存の変更も残っている（保存は完了していない）
    assert (folder / ps.PROJECT_JSON_NAME).read_bytes() == pointer_before
    assert store.has_unsaved_changes()

    # 開き直すと保存前と同じ状態。書きかけの版はゴミ回収で消える
    reopened = TreeStore.open(folder)
    assert reopened.meta.rev == built_project.meta.rev
    assert tree_id not in reopened.meta.trees
    assert ps.load_source_assignment(folder, reopened.meta, 1)[local_id] == 0
    assert not (folder / ps.DATA_DIRNAME / ps.TREES_DIRNAME / f"{tree_id:04d}").exists()


def test_save_creates_one_generation_and_writes_only_dirty_objects(built_project):
    """保存は1つの世代を作り、dirtyでないオブジェクトのファイルは1バイトも書かない
    （v3 §4.1）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    old_rev = store.meta.rev
    store.load_source(1)
    # ソース1と、そこから作る新しい個体だけがdirtyになる。個体1・2とソース2は触らない
    tree_id = store.create_tree("t", {(POOL_SOURCE, 1): np.array([0])})
    assert store.dirty_trees == {tree_id}
    assert set(store.pending) == {1}

    files_before = _data_file_set(folder)
    assert store.save() is True

    # 1世代だけ増え、ポインタが指す先も1つ進んでいる
    assert store.meta.rev != old_rev
    assert store.meta.parent == old_rev
    pointer = ps.load_pointer(folder)
    assert (pointer.rev, pointer.prev_rev) == (store.meta.rev, old_rev)

    # 書かれたのは dirty なオブジェクトの版だけ
    new_files = _data_file_set(folder) - files_before
    assert new_files == {
        (ps.SOURCES_DIRNAME, "0001", store.meta.rev, "assignment.npy"),
        (ps.TREES_DIRNAME, f"{tree_id:04d}", store.meta.rev, "xyz.npy"),
        (ps.TREES_DIRNAME, f"{tree_id:04d}", store.meta.rev, "source_id.npy"),
        (ps.TREES_DIRNAME, f"{tree_id:04d}", store.meta.rev, "local_id.npy"),
    }
    # 触れなかったオブジェクトは前の世代のrefをそのまま参照し続ける
    assert store.meta.sources[2].ref == old_rev
    assert store.meta.trees[1].ref == old_rev
    assert store.meta.trees[2].ref == old_rev
    assert store.meta.sources[1].ref == store.meta.rev


def test_save_without_changes_creates_no_generation(built_project):
    """pendingもdirty_treesも空なら、保存は何も書かない（v3 §4.1）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    rev_before = store.meta.rev
    pointer_before = (folder / ps.PROJECT_JSON_NAME).read_bytes()
    revs_before = {p.name for p in (folder / ps.REVS_DIRNAME).iterdir()}

    assert store.save() is False

    assert store.meta.rev == rev_before
    assert (folder / ps.PROJECT_JSON_NAME).read_bytes() == pointer_before
    assert {p.name for p in (folder / ps.REVS_DIRNAME).iterdir()} == revs_before


def test_repeated_saves_keep_only_two_generations(built_project):
    """3回保存しても、各オブジェクトのディレクトリに版は2つまでしか残らない（v3 §4.3）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    revs = []
    for i in range(3):
        store.create_tree(f"t{i}", {(POOL_SOURCE, 1): np.array([0])})
        store.save()
        revs.append(store.meta.rev)

    # 目録は現在と1つ前の2つだけ
    kept = {p.stem for p in (folder / ps.REVS_DIRNAME).iterdir()}
    assert kept == {revs[-1], revs[-2]}

    # ソース1のassignmentも2版だけ（毎回pendingに載るので毎回新しい版が増える）
    source_versions = {d.name for d in
                       (folder / ps.DATA_DIRNAME / ps.SOURCES_DIRNAME / "0001").iterdir()}
    assert source_versions == {revs[-1], revs[-2]}

    # 参照が壊れていないこと
    assert ps.check_refs(folder, TreeStore.open(folder).meta) == []


def test_edit_tree_of_an_unloaded_source_survives_a_reopen(built_project):
    """未ロードのソースに属する個体を編集 → 保存 → 読み直し → そのソースをロードしても、
    移した点は未分類プールに現れない（v3 §4.1 手順3）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_tree(1)          # ソースは一度もロードしない
    assert store.loaded_sources == {}

    rows = np.array([0, 1])
    pool = store.loaded_trees[1]
    moved = {(int(s), int(l)) for s, l in zip(pool.source_id[rows], pool.local_id[rows])}
    tree_id = store.create_tree("moved", {(POOL_TREE, 1): rows})
    store.save()

    reopened = TreeStore.open(folder)
    for sid in {sid for sid, _ in moved}:
        reopened.load_source(sid)
    reopened.load_tree(tree_id)

    unclassified, classified = _pool_point_ids(reopened)
    assert moved & unclassified == set()   # 未分類プールに再出現していない
    assert moved <= classified             # 新しい個体側にいる
    assert_pools_disjoint(reopened)


def test_open_with_prev_rev_after_a_broken_reference(built_project):
    """目録の参照先が欠けていると開けないが、1つ前の世代でなら開ける（v3 §5.1 手順4）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    prev_rev = store.meta.rev
    store.load_source(1)
    tree_id = store.create_tree("t", {(POOL_SOURCE, 1): np.array([0])})
    store.save()
    current_rev = store.meta.rev

    # 現在の世代が参照する個体のファイルを1つ失う
    broken = ps.tree_dir(folder, store.meta, tree_id) / "local_id.npy"
    broken.unlink()

    with pytest.raises(ProjectRefsMissingError) as e:
        TreeStore.open(folder)
    assert e.value.rev == current_rev
    assert e.value.prev_rev == prev_rev
    assert str(broken) in e.value.missing

    # 1つ前の世代でなら開ける（保存前の状態）
    recovered = TreeStore.open(folder, prev_rev)
    assert recovered.meta.rev == prev_rev
    assert tree_id not in recovered.meta.trees
    assert ps.check_refs(folder, recovered.meta) == []


def test_open_without_pointer_reports_the_latest_rev(built_project):
    """project.jsonを失うと、再構成に使うrev IDを添えて例外になる（v3 §5.3）。

    自動では書き込まない。再生成の可否は呼び出し側（GUI）がユーザーに確認する。
    """
    folder = built_project.folder
    (folder / ps.PROJECT_JSON_NAME).unlink()

    with pytest.raises(ProjectPointerMissingError) as e:
        TreeStore.open(folder)
    assert e.value.latest_rev == built_project.meta.rev
    assert not (folder / ps.PROJECT_JSON_NAME).exists()  # 勝手に書かない

    # 指定して開けば復旧できる
    assert TreeStore.open(folder, e.value.latest_rev).meta.rev == built_project.meta.rev


def test_open_with_a_corrupt_pointer_reports_the_latest_rev(built_project):
    """project.jsonが壊れている場合も、無い場合と同じ再構成の経路に乗る（v3 §5.1 手順1）。"""
    folder = built_project.folder
    (folder / ps.PROJECT_JSON_NAME).write_text("{ this is not json", encoding="utf-8")

    with pytest.raises(ProjectPointerMissingError) as e:
        TreeStore.open(folder)
    assert e.value.latest_rev == built_project.meta.rev


def test_open_with_a_pointer_to_a_missing_catalog_reports_the_latest_rev(built_project):
    """ポインタが指す目録が失われていても、残っている目録から再構成できる（v3 §5.3）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    store.create_tree("t", {(POOL_SOURCE, 1): np.array([0])})
    store.save()
    prev_rev = store.meta.parent

    (folder / ps.REVS_DIRNAME / f"{store.meta.rev}.json").unlink()

    with pytest.raises(ProjectPointerMissingError) as e:
        TreeStore.open(folder)
    assert e.value.latest_rev == prev_rev  # 残っている中で連番が最大のもの


def test_open_still_rejects_a_legacy_pointer_even_with_revs_present(built_project):
    """旧形式は再生成の対象にしない。必ずUnsupportedProjectVersionErrorで中止する。"""
    folder = built_project.folder
    (folder / ps.PROJECT_JSON_NAME).write_text(
        '{"json_version": 2, "sources": {}, "trees": {}}', encoding="utf-8")

    with pytest.raises(ps.UnsupportedProjectVersionError):
        TreeStore.open(folder)


def test_import_las_files_makes_one_generation(built_project, tmp_path):
    """複数ファイルの一括インポートは、まとめて1つの世代になる（v3 §8.1）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    old_rev = store.meta.rev

    paths = [_write_las_file(tmp_path / f"in{i}.las", np.full((4, 3), float(i + 1)))
             for i in range(2)]
    added = store.import_las_files(paths)

    assert added == [3, 4]
    assert store.meta.next_source_id == 5
    # 世代は1つしか増えない
    assert store.meta.parent == old_rev
    imported_refs = {e.ref for sid, e in store.meta.sources.items() if sid in added}
    assert imported_refs == {store.meta.rev}
    # インポートは常にアンロード状態で完了する
    assert store.loaded_sources == {}

    reopened = TreeStore.open(folder)
    assert set(reopened.meta.sources) == {1, 2, 3, 4}
    assert ps.check_refs(folder, reopened.meta) == []


def test_import_las_files_rolls_back_memory_on_failure(built_project, tmp_path):
    """途中で失敗したインポートは、ディスクにもメモリにも残らない（v3 §8.1）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    old_rev = store.meta.rev

    good = _write_las_file(tmp_path / "good.las", np.full((4, 3), 1.0))
    missing = tmp_path / "nope.las"

    with pytest.raises(FileNotFoundError):
        store.import_las_files([good, missing])

    assert set(store.meta.sources) == {1, 2}
    assert store.meta.next_source_id == 3
    assert store.meta.rev == old_rev
    assert ps.load_pointer(folder).rev == old_rev

    # やり直せる（1本目のsidは同じ3が再発行され、残骸は回収される）
    added = store.import_las_files([good])
    assert added == [3]


# ──────────────────────────────────────
# 同名インポート拒否
# ──────────────────────────────────────

def test_source_name_key_ignores_extension_and_case():
    """a.las / A.LAZ / a はすべて同じキーになる。"""
    assert source_name_key("a.las") == source_name_key("A.LAZ") == source_name_key("a")


def test_source_name_key_keeps_other_dots():
    """落とすのは .las/.laz だけ。古い名前 plot.v1.las と plot.v2.las は別物。"""
    assert source_name_key("plot.v1.las") != source_name_key("plot.v2.las")
    assert source_name_key("plot.v2.las") == source_name_key("plot.v2")


def test_source_display_name_drops_only_las_laz():
    assert source_display_name("a.las") == "a"
    assert source_display_name("b.LAZ") == "b"
    assert source_display_name("plot.v2") == "plot.v2"
    assert source_display_name("plot.v2.las") == "plot.v2"
    assert source_display_name("x.ply") == "x.ply"
    assert source_display_name("plot_a") == "plot_a"
    assert source_display_name(".las") == ".las"      # 名前が拡張子だけなら落とさない


def test_default_source_name_has_no_extension_and_no_dot():
    assert default_source_name("dir/plot_a.las") == "plot_a"
    assert default_source_name(Path("plot_1.2.laz")) == "plot_1_2"
    assert default_source_name("x.ply") == "x"


def test_find_duplicate_sources_returns_empty_for_all_new_names():
    dups = find_duplicate_sources(["c.las", "d.las"], {1: "a.las", 2: "b.las"})
    assert dups == []


def test_find_duplicate_sources_detects_a_name_in_the_catalog():
    dups = find_duplicate_sources(["a.las"], {1: "a.las", 2: "b.las"})
    assert len(dups) == 1
    assert dups[0] == DuplicateSource(path=Path("a.las"), conflict="a.las", in_catalog=True)


def test_find_duplicate_sources_detects_duplicates_within_the_batch():
    """別フォルダの同名2件 → 2件目だけが報告され、in_catalogは偽。"""
    p1 = Path("dir1/p.las")
    p2 = Path("dir2/p.las")
    dups = find_duplicate_sources([p1, p2], {1: "a.las", 2: "b.las"})
    assert len(dups) == 1
    assert dups[0] == DuplicateSource(path=p2, conflict="p", in_catalog=False)


def test_find_duplicate_sources_reports_every_occurrence_after_the_first():
    """同名3件 → 2件報告され、どちらも1件目を指す。"""
    p1, p2, p3 = Path("p.las"), Path("dir2/p.las"), Path("dir3/P.LAS")
    dups = find_duplicate_sources([p1, p2, p3], {})
    assert len(dups) == 2
    assert dups[0] == DuplicateSource(path=p2, conflict="p", in_catalog=False)
    assert dups[1] == DuplicateSource(path=p3, conflict="p", in_catalog=False)


def test_find_duplicate_sources_keeps_input_order():
    paths = [Path("z.las"), Path("a.las"), Path("dir2/z.las")]
    dups = find_duplicate_sources(paths, {})
    assert [d.path for d in dups] == [Path("dir2/z.las")]


def test_find_duplicate_sources_tolerates_a_catalog_that_already_has_duplicates():
    """目録側に同名2行があっても例外にならず、新しい名前はちゃんと通る。"""
    catalog = {1: "a.las", 2: "a.LAS", 3: "b.las"}
    dups = find_duplicate_sources(["c.las"], catalog)
    assert dups == []
    dups = find_duplicate_sources(["A.las"], catalog)
    assert len(dups) == 1
    assert dups[0].in_catalog is True
    assert dups[0].conflict == "a.las"  # 最初に見つかった名前


def test_import_rejects_a_name_already_in_the_catalog(built_project, tmp_path):
    store = TreeStore.open(built_project.folder)
    dup = _write_las_file(tmp_path / "a.las", np.full((4, 3), 1.0))

    with pytest.raises(DuplicateSourceNameError) as e:
        store.import_las_files([dup])
    assert len(e.value.duplicates) == 1
    assert e.value.duplicates[0].in_catalog is True
    assert e.value.duplicates[0].conflict == "a.las"


def test_import_rejects_a_different_extension_or_case(built_project, tmp_path):
    """拡張子・大小が違っても弾かれる。判定は名前だけで完結し、ファイルの
    中身（LAZ圧縮など）には一切触れないため、実在しないパスでも検査できる。"""
    store = TreeStore.open(built_project.folder)
    dup = tmp_path / "A.laz"

    with pytest.raises(DuplicateSourceNameError) as e:
        store.import_las_files([dup])
    assert e.value.duplicates[0].in_catalog is True


def test_import_rejects_duplicates_within_one_batch(built_project, tmp_path):
    """フォルダ違いの p.las 2本 → 拒否。"""
    store = TreeStore.open(built_project.folder)
    dir1, dir2 = tmp_path / "dir1", tmp_path / "dir2"
    dir1.mkdir()
    dir2.mkdir()
    p1 = _write_las_file(dir1 / "p.las", np.full((4, 3), 1.0))
    p2 = _write_las_file(dir2 / "p.las", np.full((4, 3), 2.0))

    with pytest.raises(DuplicateSourceNameError) as e:
        store.import_las_files([p1, p2])
    assert len(e.value.duplicates) == 1
    assert e.value.duplicates[0].in_catalog is False


def test_import_writes_nothing_when_rejected(built_project, tmp_path):
    """1ファイルも書かず世代も作らないことを確認する（重要）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    old_rev = store.meta.rev
    old_sources = dict(store.meta.sources)
    old_next_source_id = store.meta.next_source_id
    revs_before = set((folder / ps.REVS_DIRNAME).glob("*.json"))

    dup = _write_las_file(tmp_path / "a.las", np.full((4, 3), 1.0))
    with pytest.raises(DuplicateSourceNameError):
        store.import_las_files([dup])

    assert store.meta.sources == old_sources
    assert store.meta.next_source_id == old_next_source_id
    assert store.meta.rev == old_rev
    assert ps.load_pointer(folder).rev == old_rev
    assert set((folder / ps.REVS_DIRNAME).glob("*.json")) == revs_before
    assert not ps.raw_xyz_path(folder, old_next_source_id).parent.exists()


def test_import_rejects_the_whole_batch(built_project, tmp_path):
    """新しい名前1本＋重複1本 → 新しい方も入らない（全件中止）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    old_next_source_id = store.meta.next_source_id

    new_one = _write_las_file(tmp_path / "plot_c.las", np.full((4, 3), 1.0))
    dup = _write_las_file(tmp_path / "a.las", np.full((4, 3), 2.0))

    with pytest.raises(DuplicateSourceNameError):
        store.import_las_files([new_one, dup])

    assert store.meta.next_source_id == old_next_source_id
    assert "plot_c" not in {Path(s.name).stem for s in store.meta.sources.values()}


def test_import_after_a_rolled_back_import_still_works(built_project, tmp_path):
    """失敗したインポートの直後に同じファイルを入れ直せる。"""
    folder = built_project.folder
    store = TreeStore.open(folder)

    dup = _write_las_file(tmp_path / "a.las", np.full((4, 3), 1.0))
    with pytest.raises(DuplicateSourceNameError):
        store.import_las_files([dup])

    new_one = _write_las_file(tmp_path / "plot_c.las", np.full((4, 3), 1.0))
    added = store.import_las_files([new_one])
    assert added == [3]
    assert store.meta.sources[3].name == "plot_c"     # 拡張子なし


# ──────────────────────────────────────
# Importダイアログで付けた名前（names）
# ──────────────────────────────────────

def test_find_duplicate_sources_uses_given_names():
    """names を渡すと、ファイル名ではなくその名前で判定する。"""
    paths = [Path("dir1/a.las"), Path("dir2/x.las")]
    assert find_duplicate_sources(paths, {1: "a.las"}, ["a_new", "y"]) == []
    dups = find_duplicate_sources(paths, {1: "a.las"}, ["q", "Q"])
    assert dups == [DuplicateSource(path=Path("dir2/x.las"), conflict="q", in_catalog=False)]


def test_import_las_files_registers_given_names(built_project, tmp_path):
    """同名のファイルでも、別名を付ければ入る。目録には付けた名前（前後空白なし）が載る。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    f = _write_las_file(tmp_path / "a.las", np.full((4, 3), 1.0))

    [sid] = store.import_las_files([f], names=["  a_2026 "])

    assert store.meta.sources[sid].name == "a_2026"
    assert TreeStore.open(folder).meta.sources[sid].name == "a_2026"


def test_import_las_files_new_name_conflicts_with_legacy_extension_name(built_project, tmp_path):
    """目録の古い名前（拡張子付き a.las 等）と、拡張子なしの新しい名前 a は同名扱い。"""
    store = TreeStore.open(built_project.folder)
    legacy = next(iter(store.meta.sources.values())).name
    f = _write_las_file(tmp_path / "x.las", np.full((4, 3), 1.0))
    with pytest.raises(DuplicateSourceNameError):
        store.import_las_files([f], names=[source_display_name(legacy)])


def test_import_las_files_rejects_duplicates_among_given_names(built_project, tmp_path):
    store = TreeStore.open(built_project.folder)
    p1 = _write_las_file(tmp_path / "p1.las", np.full((4, 3), 1.0))
    p2 = _write_las_file(tmp_path / "p2.las", np.full((4, 3), 2.0))

    with pytest.raises(DuplicateSourceNameError) as e:
        store.import_las_files([p1, p2], names=["same", "SAME"])
    assert e.value.duplicates[0].in_catalog is False
    assert store.meta.next_source_id == 3


def _wide_las(path):
    """3×1 の格子（10 m）で、中央のタイルだけが空になるLAS。"""
    xyz = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0], [25.0, 5.0, 2.0], [29.0, 9.0, 3.0]])
    return _write_las_file(path, xyz)


def test_import_las_files_splits_into_tiles(built_project, tmp_path):
    """格子のあるファイルは空でないタイルごとに1ソース。名前は格子位置の番号（欠番あり）。"""
    from core.tiling import TileGrid
    folder = built_project.folder
    store = TreeStore.open(folder)
    old_rev = store.meta.rev
    wide = _wide_las(tmp_path / "wide.las")
    small = _write_las_file(tmp_path / "small.las", np.full((4, 3), 1.0))
    phases = []

    added = store.import_las_files([wide, small], names=["plot", "small"],
                                   grids=[TileGrid(0.0, 0.0, 10.0, 3, 1), None],
                                   on_phase=phases.append)

    assert added == [3, 4, 5]
    assert [store.meta.sources[s].name for s in added] == ["plot_1", "plot_3", "small"]
    assert [store.meta.sources[s].n_points for s in added] == [2, 2, 4]
    assert store.meta.parent == old_rev          # まとめて1世代
    assert phases == ["Scanning", "Splitting", "Reading"]
    reopened = TreeStore.open(folder)
    assert ps.check_refs(folder, reopened.meta) == []


def test_import_las_files_checks_every_tile_name(built_project, tmp_path):
    """空になるタイル（plot_2）の名前も同名検査に入る。1ファイルも書かない。"""
    from dataclasses import replace
    from core.tiling import TileGrid
    store = TreeStore.open(built_project.folder)
    wide = _wide_las(tmp_path / "wide.las")
    store.meta.sources[1] = replace(store.meta.sources[1], name="PLOT_2.laz")

    with pytest.raises(DuplicateSourceNameError) as e:
        store.import_las_files([wide], names=["plot"],
                               grids=[TileGrid(0.0, 0.0, 10.0, 3, 1)])
    assert e.value.duplicates[0].conflict == "PLOT_2.laz"
    assert not ps.raw_xyz_path(built_project.folder, 3).parent.exists()


def test_import_las_files_rolls_back_a_failed_tiled_import(built_project, tmp_path):
    from core.tiling import TileGrid
    folder = built_project.folder
    store = TreeStore.open(folder)
    old_rev = store.meta.rev
    wide = _wide_las(tmp_path / "wide.las")

    with pytest.raises(FileNotFoundError):
        store.import_las_files([wide, tmp_path / "nope.las"], names=["plot", "nope"],
                               grids=[TileGrid(0.0, 0.0, 10.0, 3, 1), None])
    assert set(store.meta.sources) == {1, 2}
    assert store.meta.next_source_id == 3
    assert ps.load_pointer(folder).rev == old_rev

    # やり直せる（残骸は目録に無いsidなので回収される）
    added = store.import_las_files([wide], names=["plot"],
                                   grids=[TileGrid(0.0, 0.0, 10.0, 3, 1)])
    assert added == [3, 4]


@pytest.mark.parametrize("names", [["only_one"], ["ok", "  "], ["ok", "dot.las"]])
def test_import_las_files_rejects_bad_names(built_project, tmp_path, names):
    """長さ不一致・空名・「.」を含む名前は ValueError で、1ファイルも書かない。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    old_rev = store.meta.rev
    p1 = _write_las_file(tmp_path / "p1.las", np.full((4, 3), 1.0))
    p2 = _write_las_file(tmp_path / "p2.las", np.full((4, 3), 2.0))

    with pytest.raises(ValueError):
        store.import_las_files([p1, p2], names=names)
    assert store.meta.rev == old_rev
    assert not ps.raw_xyz_path(folder, 3).parent.exists()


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
    """未保存の変更がある個体はアンロードできない（メモリが唯一の真値のため）。"""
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
    assert ps.load_source_assignment(folder, store.meta, 1)[local_id] == tree_id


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
    """clip_maskはプールと同じ長さのboolマスク。Hide→Undo→Hide→Resetの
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
    非表示のまま維持される（旧_remap_clipのcumsum写像に相当する挙動。で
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
    """高さクリップのスライダー範囲はロード済みプールのbboxの合成にする。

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


def test_visible_bbox_shrinks_when_eye_off(built_project):
    """visible_bbox()はロード済み＋eye ONのプールだけを合成する（Zoom to Fit用）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(2)  # tree2はsource1・source2の両方に由来する点を持つ

    combined = store.visible_bbox()
    assert combined is not None
    assert np.array_equal(combined[0], store.loaded_bbox()[0])
    assert np.array_equal(combined[1], store.loaded_bbox()[1])

    store.set_source_visible(1, False)
    only_tree2 = store.visible_bbox()
    assert np.array_equal(only_tree2[0], built_project.meta.trees[2].bbox[0])
    assert np.array_equal(only_tree2[1], built_project.meta.trees[2].bbox[1])

    store.set_tree_visible(2, False)
    assert store.visible_bbox() is None  # 全部eye OFFならNone


def test_visible_bbox_excludes_unloaded_sources(built_project):
    """ロードしていないソース・個体はvisible_bbox()に含まれない（npyは読まないので、
    未ロードでもeyeフラグ自体はTrueになっている可能性がある）。"""
    store = TreeStore.open(built_project.folder)
    assert store.visible_bbox() is None  # 何もロードしていなければNone

    store.load_source(1)
    combined = store.visible_bbox()
    assert np.array_equal(combined[0], store.meta.sources[1].bbox[0])
    assert np.array_equal(combined[1], store.meta.sources[1].bbox[1])


def test_add_source_registers_without_loading(built_project):
    """インポートは常にアンロード状態で完了する。"""
    store = TreeStore.open(built_project.folder)
    source_id = store.add_source("c.las", 100, ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)),
                                ref=store.meta.rev)
    assert source_id == 3 and store.meta.next_source_id == 4
    assert store.meta.sources[source_id].n_assigned == 0
    assert store.loaded_sources == {}
    assert store.unclassified_percent()[source_id] == pytest.approx(100.0)


def test_rename_tree_commits_a_catalog_only_generation(built_project):
    """未保存の変更が無いリネームは、その場で目録だけの新しい世代を作る（v3 §4.4）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    old_rev = store.meta.rev
    data_before = _data_file_set(folder)

    assert store.rename_tree(1, "renamed") is True
    assert store.tree_names[1] == "renamed"
    assert not store.has_unsaved_changes()  # npyは書き直さない

    # 新しい世代になっているが、データファイルは1バイトも増えていない
    assert store.meta.rev != old_rev
    assert store.meta.parent == old_rev
    assert _data_file_set(folder) == data_before
    # すべてのオブジェクトのrefは前の世代から引き継がれている
    assert {e.ref for e in store.meta.sources.values()} == {old_rev}
    assert {e.ref for e in store.meta.trees.values()} == {old_rev}

    assert TreeStore.open(folder).tree_names[1] == "renamed"


def test_rename_tree_rides_along_with_the_next_save_when_dirty(built_project):
    """未保存の変更があるリネームは世代を作らず、次の保存に相乗りする（v3 §4.4）。

    目録のサマリがnpyより先に進むのを防ぐため。
    """
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    store.create_tree("t", {(POOL_SOURCE, 1): np.array([0])})
    rev_before = store.meta.rev

    assert store.rename_tree(1, "renamed") is False
    assert store.meta.rev == rev_before  # 世代は増えていない
    assert TreeStore.open(folder).tree_names[1] == "tree_001"  # ディスクはまだ旧名

    store.save()
    assert TreeStore.open(folder).tree_names[1] == "renamed"


# ──────────────────────────────────────
# 未分類に戻す（unassign）
# ──────────────────────────────────────

def test_unassign_tree_returns_points_to_a_loaded_source(built_project):
    """由来ソースがロード済みなら、戻した点は即座に未分類プールへ現れる。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_source(2)
    n1_before = len(store.loaded_sources[1].xyz)
    n2_before = len(store.loaded_sources[2].xyz)

    assert store.unassign_tree(1) is False  # pendingが残るので次のsaveに乗る

    assert len(store.loaded_sources[1].xyz) == n1_before + 2
    assert len(store.loaded_sources[2].xyz) == n2_before + 2
    assert {2, 3} <= set(store.loaded_sources[1].local_id.tolist())
    assert {1, 4} <= set(store.loaded_sources[2].local_id.tolist())
    assert 1 not in store.meta.trees
    assert store.meta.sources[1].n_assigned == built_project.meta.sources[1].n_assigned - 2
    assert store.meta.sources[2].n_assigned == built_project.meta.sources[2].n_assigned - 2

    lids1, tid1 = store.pending[1][-1]
    assert tid1 == 0 and set(lids1.tolist()) == {2, 3}
    lids2, tid2 = store.pending[2][-1]
    assert tid2 == 0 and set(lids2.tolist()) == {1, 4}

    # clip_maskは追加後のプール長と一致していないと_update_visible_indicesで落ちる
    assert len(store.view_state["clip_mask"][(POOL_SOURCE, 1)]) == len(store.loaded_sources[1].xyz)
    assert_pools_disjoint(store)


def test_unassign_tree_works_with_no_source_loaded(built_project):
    """由来ソースを1つもロードしなくても戻せる（pendingだけで足りる）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    assert store.loaded_sources == {}

    assert store.unassign_tree(1) is False
    assert store.loaded_sources == {}  # ソースは一切ロードしない
    assert set(store.pending) == {1, 2}

    store.save()
    assert ps.load_source_assignment(folder, store.meta, 1)[[2, 3]].tolist() == [0, 0]
    assert ps.load_source_assignment(folder, store.meta, 2)[[1, 4]].tolist() == [0, 0]

    reopened = TreeStore.open(folder)
    assert 1 not in reopened.meta.trees
    assert reopened.unclassified_percent()[1] == pytest.approx(90.0)   # 10点中1点だけ分類済み
    assert reopened.unclassified_percent()[2] == pytest.approx(87.5)   # 8点中1点だけ分類済み
    assert ps.check_refs(folder, reopened.meta) == []


def test_unassign_tree_loads_the_tree_if_needed(built_project):
    """load_treeを呼んでいなくても、unassign_treeが自分でロードして完了する（冪等）。"""
    store = TreeStore.open(built_project.folder)
    assert store.loaded_trees == {}

    store.unassign_tree(2)

    assert 2 not in store.loaded_trees
    assert 2 not in store.meta.trees


def test_unassign_a_freshly_created_tree_lets_save_succeed(built_project):
    """作成直後（自動保存前）に戻しても dirty_trees から外れているため save() は落ちない。
    打ち消し合う2件のpending（tid, 0）は適用順に効くので最終値は0になる。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    local_id = int(store.loaded_sources[1].local_id[0])
    tree_id = store.create_tree("fresh", {(POOL_SOURCE, 1): np.array([0])})
    assert tree_id in store.dirty_trees

    files_before = _data_file_set(folder)
    assert store.unassign_tree(tree_id) is False
    assert tree_id not in store.dirty_trees
    assert tree_id not in store.meta.trees

    store.save()  # dirty_treesに残っていればRuntimeErrorになる箇所

    new_tree_files = {p for p in _data_file_set(folder) - files_before
                       if p[0] == ps.TREES_DIRNAME and p[1] == f"{tree_id:04d}"}
    assert new_tree_files == set()
    assert ps.load_source_assignment(folder, store.meta, 1)[local_id] == 0


def test_unassign_an_empty_tree_commits_a_catalog_only_generation(built_project):
    """全点を奪われて0点になった個体を戻すと、pendingが空のままその場で
    目録だけの世代を作る（rename_treeと同じ経路 手順5）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_tree(2)
    store.create_tree("stole_all", {(POOL_TREE, 2): np.array([0, 1])})
    assert store.meta.trees[2].n_points == 0
    store.save()
    old_rev = store.meta.rev
    files_before = _data_file_set(folder)

    assert store.unassign_tree(2) is True  # pendingが空 → その場で世代を作る
    assert store.meta.rev != old_rev
    assert 2 not in store.meta.trees
    # 目録だけの世代なので新しく書かれるファイルは無い（2世代までの保持が1つ進むことで
    # 最も古い版が外れて減ることはあるが、それは既存のGC規則どおりで増加ではない）
    assert _data_file_set(folder) - files_before == set()

    assert 2 not in TreeStore.open(folder).meta.trees


def test_unassign_tree_keeps_next_tree_id(built_project):
    """削除したtree_idを再利用しない（v3 §4.5）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    next_before = store.meta.next_tree_id

    store.unassign_tree(1)
    assert store.meta.next_tree_id == next_before

    store.save()
    assert store.meta.next_tree_id == next_before
    assert TreeStore.open(folder).meta.next_tree_id == next_before


def test_unassign_tree_does_not_return_points_to_the_previous_tree(built_project):
    """個体Bが個体Aから奪った点を含む場合、Bを戻すとその点は未分類になりAには戻らない
    （'un-assign'は undo ではない 却下案）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_tree(1)
    rows = np.array([0, 1])  # tree1のsource1由来の2点(local_id 2,3)
    pool = store.loaded_trees[1]
    moved_sid = int(pool.source_id[rows[0]])
    moved_lid = pool.local_id[rows].copy()
    n_tree1_before = store.meta.trees[1].n_points

    tree_id = store.create_tree("stolen", {(POOL_TREE, 1): rows})
    store.save()
    assert store.meta.trees[1].n_points == n_tree1_before - 2

    store.unassign_tree(tree_id)
    store.save()

    assert ps.load_source_assignment(folder, store.meta, moved_sid)[moved_lid].tolist() == [0, 0]
    assert store.meta.trees[1].n_points == n_tree1_before - 2  # tree1には戻らない


def test_unassign_tree_keeps_data_for_one_generation_then_collects_it(built_project):
    """戻した直後の1世代だけはdata/Trees/<tid>/が残り、手動の切り戻しが効く。
    次の保存で参照されなくなり回収される（v3 §4.5のゴミ回収境界）。"""
    folder = built_project.folder
    original_ref = built_project.meta.trees[1].ref
    tree_data_dir = folder / ps.DATA_DIRNAME / ps.TREES_DIRNAME / "0001" / original_ref

    store = TreeStore.open(folder)
    assert store.unassign_tree(1) is False  # pendingが残るので次のsaveに乗る
    store.save()
    assert 1 not in store.meta.trees
    assert tree_data_dir.exists()  # 1つ前の世代がまだ参照しているので残る

    store.create_tree("after", {})
    store.save()
    assert not tree_data_dir.exists()  # 参照されなくなり回収された


# ──────────────────────────────────────
# ソースの削除（v3 §4.6）
# ──────────────────────────────────────

def _import_unassigned_source(store: TreeStore, tmp_path, name: str = "extra.las") -> int:
    """全点が未分類のソースを1本インポートしてsource_idを返す（built_projectの2本は分類済み）。"""
    path = _write_las_file(tmp_path / name, np.array(
        [[10.0, 10.0, 1.0], [11.0, 10.0, 2.0], [10.0, 11.0, 3.0]]))
    [source_id] = store.import_las_files([path])
    return source_id


def test_delete_source_commits_a_catalog_only_generation(built_project, tmp_path):
    folder = built_project.folder
    store = TreeStore.open(folder)
    sid = _import_unassigned_source(store, tmp_path)
    old_rev = store.meta.rev
    next_before = store.meta.next_source_id
    files_before = _data_file_set(folder)

    store.delete_source(sid)

    assert sid not in store.meta.sources
    assert store.meta.parent == old_rev
    assert store.meta.next_source_id == next_before  # 削除したsidは再利用しない
    assert sid not in store.source_colors
    assert _data_file_set(folder) - files_before == set()  # 目録だけの世代

    reopened = TreeStore.open(folder)
    assert set(reopened.meta.sources) == {1, 2}
    assert reopened.meta.next_source_id == next_before


def test_delete_source_keeps_data_for_one_generation_then_collects_it(built_project, tmp_path):
    """削除直後は1つ前の世代がまだ参照しているのでdata/・raw/が残り、その世代で開ける。
    次の世代で両方とも回収される（raw/はsid < next_source_idの規則、v3 §4.3）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    sid = _import_unassigned_source(store, tmp_path)
    data_dir = ps.assignment_path(folder, store.meta, sid).parent.parent
    raw_dir = ps.raw_xyz_path(folder, sid).parent

    store.delete_source(sid)
    assert data_dir.exists()
    assert raw_dir.exists()
    assert store.orphan_raw_source_ids == []

    prev = TreeStore.open(folder, rev=store.meta.parent)  # 手動の切り戻しが効く
    assert sid in prev.meta.sources

    store.rename_tree(1, "renamed")  # 目録だけの世代を1つ進める
    assert not data_dir.exists()
    assert not raw_dir.exists()
    assert store.orphan_raw_source_ids == []


def test_delete_source_unloads_a_loaded_source(built_project, tmp_path):
    folder = built_project.folder
    store = TreeStore.open(folder)
    sid = _import_unassigned_source(store, tmp_path)
    store.load_source(sid)
    key = (POOL_SOURCE, sid)
    assert key in store.view_state["visible_indices"]

    store.delete_source(sid)

    assert not store.is_source_loaded(sid)
    assert key not in store.view_state["visible_indices"]
    assert key not in store.view_state["clip_mask"]
    assert sid not in store.view_state["source_visible"]


def test_delete_source_refuses_a_source_with_assigned_points(built_project):
    folder = built_project.folder
    store = TreeStore.open(folder)
    assert store.meta.sources[1].n_assigned > 0
    old_rev = store.meta.rev

    with pytest.raises(ValueError):
        store.delete_source(1)

    assert 1 in store.meta.sources
    assert store.meta.rev == old_rev
    assert ps.load_pointer(folder).rev == old_rev


def test_delete_source_refuses_when_there_are_unsaved_changes(built_project, tmp_path):
    folder = built_project.folder
    store = TreeStore.open(folder)
    sid = _import_unassigned_source(store, tmp_path)
    store.load_source(1)
    store.create_tree("unsaved", {(POOL_SOURCE, 1): np.array([0])})
    old_rev = store.meta.rev

    with pytest.raises(ValueError):
        store.delete_source(sid)

    assert sid in store.meta.sources
    assert store.meta.rev == old_rev


def test_delete_source_leaves_everything_unchanged_when_the_commit_fails(
        built_project, tmp_path, monkeypatch):
    folder = built_project.folder
    store = TreeStore.open(folder)
    sid = _import_unassigned_source(store, tmp_path)
    store.load_source(sid)
    old_rev = store.meta.rev

    def failing_commit(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(ps, "commit_catalog", failing_commit)
    with pytest.raises(OSError):
        store.delete_source(sid)

    assert sid in store.meta.sources
    assert store.meta.rev == old_rev
    assert store.is_source_loaded(sid)


def test_deleted_source_name_can_be_imported_again(built_project, tmp_path):
    """名前の重複検査は現在の目録しか見ないので、削除したソースと同名のLASを
    再インポートでき、新しいsidが振られる（v3 §4.6）。"""
    folder = built_project.folder
    store = TreeStore.open(folder)
    sid = _import_unassigned_source(store, tmp_path)
    store.delete_source(sid)

    new_sid = _import_unassigned_source(store, tmp_path)
    assert new_sid == sid + 1
    assert ps.check_refs(folder, store.meta) == []


# ──────────────────────────────────────
# 表示トグルの高速化
# ──────────────────────────────────────

def test_visible_indices_object_is_reused_across_visibility_toggle(built_project):
    """目を消して戻しても、触っていないプールのvisible_indicesは同じndarrayオブジェクトの
    まま（不変条件V、`_vis_cache`が`is`で当たる）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_source(2)

    key2 = (POOL_SOURCE, 2)
    before = store.view_state["visible_indices"][key2]

    store.set_source_visible(1, False)
    store.set_source_visible(1, True)

    after = store.view_state["visible_indices"][key2]
    assert after is before


def test_clip_replaces_mask_object(built_project):
    """clip_by_indices_exclude / undo_clip は clip_mask[key] を毎回別オブジェクトへ
    差し替える（不変条件V、in-place書き換え禁止）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    mask_before = store.view_state["clip_mask"][key]

    visible_before = store.view_state["visible_indices"][key]
    store.clip_by_indices_exclude({key: visible_before[:1]})
    mask_after_clip = store.view_state["clip_mask"][key]
    assert mask_after_clip is not mask_before

    store.undo_clip()
    mask_after_undo = store.view_state["clip_mask"][key]
    assert mask_after_undo is not mask_after_clip


def test_vis_cache_dropped_on_unload(built_project):
    """unload_sourceの後、_vis_cacheにそのプールのキーが残っていない
    （アンロードしたプール配列への参照を持ち続けない）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    assert key in store._vis_cache

    store.unload_source(1)
    assert key not in store._vis_cache


# ──────────────────────────────────────
# Height Clip プレビュー平面の実測XY範囲
# ──────────────────────────────────────
# NOTE: 以下は visible_xy_bounds()（visible_xyz_bounds()[:4] の薄いラッパ）を直接
# テストしている。XYZ版の追加ケースは  節（本ファイル末尾）を参照。


def test_visible_xy_bounds_matches_pool_extent_when_unclipped(built_project):
    """クリップ無しなら、目録bboxではなく実際のxyzのmin/maxと一致する。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)

    xyz = store.pool_xyz((POOL_SOURCE, 1))
    expected = (float(xyz[:, 0].min()), float(xyz[:, 0].max()),
                float(xyz[:, 1].min()), float(xyz[:, 1].max()))
    assert store.visible_xy_bounds() == expected


def test_visible_xy_bounds_excludes_eye_off_pool(built_project):
    """eye OFFにしたプールは、ロード済みのままでも実測に含まれない。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(2)
    store.set_source_visible(1, False)

    tree_xyz = store.pool_xyz((POOL_TREE, 2))
    expected = (float(tree_xyz[:, 0].min()), float(tree_xyz[:, 0].max()),
                float(tree_xyz[:, 1].min()), float(tree_xyz[:, 1].max()))
    assert store.visible_xy_bounds() == expected


def test_visible_xy_bounds_reflects_clip_mask(built_project):
    """Hideした点は実測から外れ、目録bboxより狭くなりうる。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    visible_before = store.view_state["visible_indices"][key]
    half = len(visible_before) // 2
    assert half >= 1
    store.clip_by_indices_exclude({key: visible_before[:half]})

    mask = store.view_state["clip_mask"][key]
    xyz = store.pool_xyz(key)
    remaining = xyz[mask]
    expected = (float(remaining[:, 0].min()), float(remaining[:, 0].max()),
                float(remaining[:, 1].min()), float(remaining[:, 1].max()))
    assert store.visible_xy_bounds() == expected


def test_visible_xy_bounds_ignores_height_range(built_project):
    """height_rangeを適用しても戻り値は変わらない（最重要の不変条件）。

    含めてしまうとApplyのたびに残った帯だけでXYを測り直すことになり、板が
    Applyのたびに縮んでいく自己参照になる。
    """
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    before = store.visible_xy_bounds()
    assert before is not None

    z = store.pool_xyz(key)[:, 2]
    z_lo, z_hi = float(z.min()), float(z.max())
    z_mid = (z_lo + z_hi) / 2
    n_before = len(store.view_state["visible_indices"][key])

    store.set_height_range((z_lo, z_mid))
    n_after = len(store.view_state["visible_indices"][key])
    assert n_after < n_before  # 高さクリップが実際に効いていることの確認

    assert store.visible_xy_bounds() == before  # 板の大きさは変わらない

    store.set_height_range(None)
    assert store.visible_xy_bounds() == before


def test_visible_xy_bounds_none_when_all_eye_off(built_project):
    """全プールがeye OFFならNone。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(2)
    store.set_source_visible(1, False)
    store.set_tree_visible(2, False)
    assert store.visible_xy_bounds() is None


def test_visible_xy_bounds_none_when_pool_fully_clipped(built_project):
    """唯一のプールを全点Hideすると、infが混ざらずNoneになる。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    visible = store.view_state["visible_indices"][key]
    store.clip_by_indices_exclude({key: visible})
    assert store.visible_xy_bounds() is None


def test_visible_xy_bounds_none_when_nothing_loaded(built_project):
    """何もロードしていなければNone。"""
    store = TreeStore.open(built_project.folder)
    assert store.visible_xy_bounds() is None


def test_visible_xy_bounds_cache_hit_and_invalidates_on_clip(built_project):
    """2回連続で同じ値を返し（キャッシュヒット）、Hideを挟むと更新される。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    first = store.visible_xy_bounds()
    assert key in store._xyz_cache
    second = store.visible_xy_bounds()
    assert second == first

    visible = store.view_state["visible_indices"][key]
    store.clip_by_indices_exclude({key: visible})  # 全点Hide、確実に前回と違う結果になる
    third = store.visible_xy_bounds()
    assert third is None
    assert third != first


def test_visible_xy_bounds_xy_cache_dropped_on_unload(built_project):
    """unload_sourceの後、_xyz_cacheにそのプールのキーが残っていない。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    store.visible_xy_bounds()
    assert key in store._xyz_cache

    store.unload_source(1)
    assert key not in store._xyz_cache


def test_visible_xy_bounds_correct_after_unload_and_reload(built_project):
    """アンロード→再ロード後、古いキャッシュを引きずらず現在の状態を正しく反映する。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    store.visible_xy_bounds()

    store.unload_source(1)
    store.load_source(1)

    visible = store.view_state["visible_indices"][key]
    store.clip_by_indices_exclude({key: visible[:1]})

    mask = store.view_state["clip_mask"][key]
    xyz = store.pool_xyz(key)
    remaining = xyz[mask]
    expected = (float(remaining[:, 0].min()), float(remaining[:, 0].max()),
                float(remaining[:, 1].min()), float(remaining[:, 1].max()))
    assert store.visible_xy_bounds() == expected


# ──────────────────────────────────────
# Height Clip Zスライダーの実測XYZ範囲
# ──────────────────────────────────────


def _xyz_bounds_of(xyz: np.ndarray) -> tuple:
    return (float(xyz[:, 0].min()), float(xyz[:, 0].max()),
            float(xyz[:, 1].min()), float(xyz[:, 1].max()),
            float(xyz[:, 2].min()), float(xyz[:, 2].max()))


def test_visible_xyz_bounds_matches_pool_extent_when_unclipped(built_project):
    """クリップ無しなら、目録bboxではなく実際のxyzのmin/maxと一致する（6要素）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)

    xyz = store.pool_xyz((POOL_SOURCE, 1))
    assert store.visible_xyz_bounds() == _xyz_bounds_of(xyz)


def test_visible_xyz_bounds_xy_wrapper_equivalence(built_project):
    """visible_xy_bounds() は visible_xyz_bounds() の先頭4要素と一致する。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(2)

    assert store.visible_xy_bounds() == store.visible_xyz_bounds()[:4]


def test_visible_xyz_bounds_excludes_eye_off_pool(built_project):
    """eye OFFにしたプールは、ロード済みのままでも実測に含まれない。特にZが縮む。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(2)
    store.set_source_visible(1, False)

    tree_xyz = store.pool_xyz((POOL_TREE, 2))
    assert store.visible_xyz_bounds() == _xyz_bounds_of(tree_xyz)


def test_visible_xyz_bounds_reflects_clip_mask_on_z(built_project):
    """Z方向の上半分をHideすると、z_maxが目録bboxより小さくなる。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    xyz = store.pool_xyz(key)
    z_median = float(np.median(xyz[:, 2]))
    upper = np.flatnonzero(xyz[:, 2] > z_median)
    assert len(upper) >= 1
    store.clip_by_indices_exclude({key: upper})

    mask = store.view_state["clip_mask"][key]
    remaining = xyz[mask]
    expected = _xyz_bounds_of(remaining)
    assert store.visible_xyz_bounds() == expected
    assert expected[5] < float(xyz[:, 2].max())  # z_maxが縮んでいる


def test_visible_xyz_bounds_ignores_height_range(built_project):
    """height_rangeを適用してもすべての6要素が変わらない（最重要の不変条件）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    before = store.visible_xyz_bounds()
    assert before is not None

    z = store.pool_xyz(key)[:, 2]
    z_lo, z_hi = float(z.min()), float(z.max())
    z_mid = (z_lo + z_hi) / 2
    n_before = len(store.view_state["visible_indices"][key])

    store.set_height_range((z_lo, z_mid))
    n_after = len(store.view_state["visible_indices"][key])
    assert n_after < n_before  # 高さクリップが実際に効いていることの確認

    assert store.visible_xyz_bounds() == before

    store.set_height_range(None)
    assert store.visible_xyz_bounds() == before


def test_visible_xyz_bounds_stable_across_repeated_apply(built_project):
    """height_rangeを3回狭めながら適用しても、毎回同じ値を返す（自己参照が無いこと）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    before = store.visible_xyz_bounds()
    z = store.pool_xyz(key)[:, 2]
    z_lo, z_hi = float(z.min()), float(z.max())
    span = z_hi - z_lo

    for i in range(1, 4):
        store.set_height_range((z_lo, z_hi - span * i / 5))
        assert store.visible_xyz_bounds() == before


def test_visible_xyz_bounds_none_when_all_eye_off(built_project):
    """全プールがeye OFFならNone。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(2)
    store.set_source_visible(1, False)
    store.set_tree_visible(2, False)
    assert store.visible_xyz_bounds() is None


def test_visible_xyz_bounds_none_when_pool_fully_clipped(built_project):
    """唯一のプールを全点Hideすると、infが混ざらずNoneになる。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    visible = store.view_state["visible_indices"][key]
    store.clip_by_indices_exclude({key: visible})
    assert store.visible_xyz_bounds() is None


def test_visible_xyz_bounds_none_when_nothing_loaded(built_project):
    """何もロードしていなければNone。"""
    store = TreeStore.open(built_project.folder)
    assert store.visible_xyz_bounds() is None


def test_visible_xyz_bounds_combines_multiple_pools(built_project):
    """Z範囲が重ならない2プールを両方表示すると、z_min/z_maxはそれぞれ別のプールから来る。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_source(2)

    xyz1 = store.pool_xyz((POOL_SOURCE, 1))
    xyz2 = store.pool_xyz((POOL_SOURCE, 2))
    z1_lo, z1_hi = float(xyz1[:, 2].min()), float(xyz1[:, 2].max())
    z2_lo, z2_hi = float(xyz2[:, 2].min()), float(xyz2[:, 2].max())
    assert z1_hi < z2_lo  # フィクスチャの構成上、source2はsource1よりZが高い側にある

    b = store.visible_xyz_bounds()
    assert b[4] == z1_lo
    assert b[5] == z2_hi


def test_visible_xyz_bounds_cache_hit_and_invalidates_on_clip(built_project):
    """2回連続で同じ値を返し（キャッシュヒット）、Hideを挟むと更新される。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    first = store.visible_xyz_bounds()
    assert key in store._xyz_cache
    second = store.visible_xyz_bounds()
    assert second == first

    visible = store.view_state["visible_indices"][key]
    store.clip_by_indices_exclude({key: visible})  # 全点Hide、確実に前回と違う結果になる
    third = store.visible_xyz_bounds()
    assert third is None
    assert third != first


def test_visible_xyz_bounds_correct_after_unload_and_reload(built_project):
    """アンロード→再ロード後、古いキャッシュを引きずらず現在の状態を正しく反映する
    （_xyz_cacheのpop漏れ検出、3か所ぶん）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    store.visible_xyz_bounds()

    store.unload_source(1)
    store.load_source(1)

    visible = store.view_state["visible_indices"][key]
    store.clip_by_indices_exclude({key: visible[:1]})

    mask = store.view_state["clip_mask"][key]
    xyz = store.pool_xyz(key)
    remaining = xyz[mask]
    assert store.visible_xyz_bounds() == _xyz_bounds_of(remaining)


# ──────────────────────────────────────
# Propertiesの記録（origin_path / imported_at / created_at / modified_at）
# ──────────────────────────────────────

@pytest.fixture
def fake_clock(monkeypatch):
    """ps.utc_now_iso を呼ぶたびに1秒進む決まった時刻にする。"""
    ticks = iter(range(10_000))
    monkeypatch.setattr(ps, "utc_now_iso",
                        lambda: f"2026-12-10T00:00:{next(ticks):02d}Z"[:20])
    return ticks


def test_import_records_origin_path_and_time(built_project, tmp_path, fake_clock):
    from core.tiling import TileGrid
    folder = built_project.folder
    store = TreeStore.open(folder)
    wide = _wide_las(tmp_path / "wide.las")
    small = _write_las_file(tmp_path / "small.las", np.full((4, 3), 1.0))

    added = store.import_las_files([wide, small], names=["plot", "small"],
                                   grids=[TileGrid(0.0, 0.0, 10.0, 3, 1), None])

    reopened = TreeStore.open(folder)
    origins = [reopened.meta.sources[s].origin_path for s in added]
    assert origins == [str(wide.resolve()), str(wide.resolve()), str(small.resolve())]
    assert all(reopened.meta.sources[s].imported_at for s in added)
    # フィクスチャの既存ソースは記録を持たないまま
    assert reopened.meta.sources[1].origin_path is None


def test_create_tree_records_created_and_modified(built_project, fake_clock):
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    tid = store.create_tree("new_tree", {(POOL_SOURCE, 1): np.array([0, 1])})
    created = store.meta.trees[tid].created_at
    assert created is not None
    store.save()

    entry = TreeStore.open(folder).meta.trees[tid]
    assert entry.created_at == created
    assert entry.modified_at is not None and entry.modified_at > created


def test_editing_or_renaming_a_tree_advances_modified_but_not_created(built_project, fake_clock):
    folder = built_project.folder
    store = TreeStore.open(folder)
    store.load_source(1)
    tid = store.create_tree("new_tree", {(POOL_SOURCE, 1): np.array([0])})
    store.save()
    first = store.meta.trees[tid]

    # 別の個体に点を奪われる → 奪われた側もdirtyとして保存され modified が進む
    store.create_tree("thief", {(POOL_TREE, tid): np.array([0])})
    store.save()
    after_edit = store.meta.trees[tid]
    assert after_edit.created_at == first.created_at
    assert after_edit.modified_at > first.modified_at
    edited_at = after_edit.modified_at   # rename_treeはエントリをその場で書き換えるので値で取る

    store.rename_tree(tid, "renamed")
    after_rename = TreeStore.open(folder).meta.trees[tid]
    assert after_rename.name == "renamed"
    assert after_rename.created_at == first.created_at
    assert after_rename.modified_at > edited_at
