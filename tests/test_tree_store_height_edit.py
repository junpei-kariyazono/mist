"""
test_tree_store_height_edit.py
===============================
core/tree_store.py: visible_indices_ignoring_height() と visible_pool_z_bounds()（Height Clipの
下部バーでEdit中に範囲外を暗く描き、全内/全外を短絡するための読み取り専用API、
docs/height_clip_bottom_bar_plan.md §4.3/§5.6、docs/height_clip_edit_polish_plan.md §4.4.1）。
"""

from __future__ import annotations

import numpy as np

from core.tree_store import POOL_SOURCE, POOL_TREE, TreeStore


def test_ignoring_height_unaffected_by_height_range(built_project):
    """height_range を適用しても visible_indices_ignoring_height の結果は変わらない。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    before = store.visible_indices_ignoring_height()[key].copy()

    xyz = store.pool_xyz(key)
    z_mid = float(np.median(xyz[:, 2]))
    store.set_height_range((float(xyz[:, 2].min()), z_mid))  # 半分だけを通すフィルタ
    # 通常のvisible_indicesはheight_rangeの影響を受ける
    assert len(store.view_state["visible_indices"][key]) < len(before)

    after = store.visible_indices_ignoring_height()[key]
    assert np.array_equal(after, before)


def test_ignoring_height_excludes_eye_off_pool(built_project):
    """eye OFFのプールは候補から落ちる（_visible_masksと同じ絞り込み）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)
    key_src, key_tree = (POOL_SOURCE, 1), (POOL_TREE, 1)

    store.set_source_visible(1, False)
    result = store.visible_indices_ignoring_height()
    assert key_src not in result
    assert key_tree in result


def test_ignoring_height_excludes_hidden_rows(built_project):
    """clip_mask で Hide した行は候補に含まれない。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    visible = store.view_state["visible_indices"][key]
    hidden_rows = visible[:1]
    store.clip_by_indices_exclude({key: hidden_rows})

    result = store.visible_indices_ignoring_height()[key]
    assert not np.isin(hidden_rows, result).any()
    assert len(result) == len(visible) - 1


def test_ignoring_height_cache_hits_same_array_object(built_project):
    """状態が変わらない限り、2回呼ぶと同じndarrayオブジェクトを返す（`is`判定のキャッシュ）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    first = store.visible_indices_ignoring_height()[key]
    second = store.visible_indices_ignoring_height()[key]
    assert first is second


def test_ignoring_height_no_stale_results_after_unload(built_project):
    """unload_source の後、古い行番号を引きずらない（_novh_cache の pop 漏れがないこと）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)
    store.visible_indices_ignoring_height()  # キャッシュを作らせる
    assert key in store._novh_cache

    store.unload_source(1)
    assert key not in store._novh_cache
    assert key not in store.visible_indices_ignoring_height()

    store.load_source(1)
    # 再ロード後は新しいプール配列に対する正しい結果が返る
    result = store.visible_indices_ignoring_height()[key]
    xyz = store.pool_xyz(key)
    assert len(result) == len(xyz)


# ──────────────────────────────────────
# visible_pool_z_bounds（docs/height_clip_edit_polish_plan.md §4.4.1）
# ──────────────────────────────────────


def test_pool_z_bounds_keys_match_ignoring_height(built_project):
    """visible_indices_ignoring_height() と同じキー集合を返す。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)

    assert set(store.visible_pool_z_bounds().keys()) == set(
        store.visible_indices_ignoring_height().keys()
    )


def test_pool_z_bounds_unaffected_by_height_range(built_project):
    """height_range を適用しても結果は変わらない（height_rangeを無視する）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    before = store.visible_pool_z_bounds()[key]

    xyz = store.pool_xyz(key)
    z_mid = float(np.median(xyz[:, 2]))
    store.set_height_range((float(xyz[:, 2].min()), z_mid))

    after = store.visible_pool_z_bounds()[key]
    assert after == before


def test_pool_z_bounds_excludes_eye_off_pool(built_project):
    """eye OFFのプールは候補から落ちる（_visible_masksと同じ絞り込み）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)
    key_src, key_tree = (POOL_SOURCE, 1), (POOL_TREE, 1)

    store.set_source_visible(1, False)
    result = store.visible_pool_z_bounds()
    assert key_src not in result
    assert key_tree in result


def test_pool_z_bounds_reflects_hidden_rows(built_project):
    """clip_mask で Hide した行は実測範囲から除かれる。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    xyz = store.pool_xyz(key)
    visible = store.view_state["visible_indices"][key]
    z_max_row = visible[np.argmax(xyz[visible, 2])]
    store.clip_by_indices_exclude({key: np.array([z_max_row])})

    z_min, z_max = store.visible_pool_z_bounds()[key]
    remaining_rows = np.setdiff1d(visible, [z_max_row])
    assert z_max == float(xyz[remaining_rows, 2].max())
    assert z_max < float(xyz[z_max_row, 2])


def test_pool_z_bounds_cache_hits_pool_xyz_bounds(built_project):
    """2度呼んでも同じ値を返す（_pool_xyz_boundsの_xyz_cacheが`is`判定で当たる）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    first = store.visible_pool_z_bounds()[key]
    assert key in store._xyz_cache

    second = store.visible_pool_z_bounds()[key]
    assert second == first


# ──────────────────────────────────────
# selectable_indices_ignoring_height
# ──────────────────────────────────────


def test_selectable_ignoring_height_unaffected_by_height_range(built_project):
    """height_range を適用しても結果は変わらない（Invert の母集合は窓の外も含む）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    key = (POOL_SOURCE, 1)

    before = store.selectable_indices_ignoring_height()[key].copy()

    xyz = store.pool_xyz(key)
    z_mid = float(np.median(xyz[:, 2]))
    store.set_height_range((float(xyz[:, 2].min()), z_mid))
    assert len(store.view_state["selectable_indices"][key]) < len(before)

    after = store.selectable_indices_ignoring_height()[key]
    assert np.array_equal(after, before)


def test_selectable_ignoring_height_excludes_locked_pool(built_project):
    """ロック中のプールは候補から落ちる（selectable_indices と同じ）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)
    key_src, key_tree = (POOL_SOURCE, 1), (POOL_TREE, 1)

    store.set_tree_locked(1, True)
    result = store.selectable_indices_ignoring_height()
    assert key_src in result
    assert key_tree not in result
    # 描画用の visible_indices_ignoring_height にはロック中のプールも残る
    assert key_tree in store.visible_indices_ignoring_height()
