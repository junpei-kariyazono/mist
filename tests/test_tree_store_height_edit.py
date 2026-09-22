"""
test_tree_store_height_edit.py
===============================
core/tree_store.py: visible_indices_ignoring_height()（Height Clipの下部バーで
Edit中に範囲外を暗く描くための読み取り専用API、docs/height_clip_bottom_bar_plan.md §4.3/§5.6）。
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
