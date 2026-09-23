"""
test_height_edit_split.py
==========================
`MistApp._redraw_height_edit`（Height ClipのEdit中の暗色分割描画、
docs/height_clip_bottom_bar_plan.md §4.1/§4.4）の、全内/全外の短絡
（docs/height_clip_edit_polish_plan.md §4.4.2）を検証する。

`tests/test_scene_flush.py` と同じ手口で、偽のstore/sceneを `MistApp._redraw_height_edit`
に束ねて呼ぶだけなので、GUI/GL/vispy は一切起動しない。
"""

from __future__ import annotations

import numpy as np

import main
from core.tree_store import POOL_SOURCE


class _FakeScene:
    """set_layerで渡されたレイヤーIDとptsを記録する偽シーン。"""

    def __init__(self):
        self.calls: list[str] = []
        self.layers: dict[str, np.ndarray] = {}

    def clear_all_layers(self):
        self.calls.append("clear")

    def set_layer(self, layer_id, pts, color, point_size=None):
        self.calls.append(f"set_layer:{layer_id}")
        self.layers[layer_id] = pts

    def commit_layers(self):
        self.calls.append("commit")

    def request_update(self):
        self.calls.append("request_update")


class _FakeStore:
    def __init__(self, candidates: dict, xyz_by_key: dict, pool_z: dict):
        self._candidates = candidates
        self._xyz_by_key = xyz_by_key
        self._pool_z = pool_z
        self.source_colors = {1: [1.0, 0.0, 0.0]}
        self.tree_colors = {1: [0.0, 1.0, 0.0]}

    def visible_indices_ignoring_height(self):
        return self._candidates

    def visible_pool_z_bounds(self):
        return self._pool_z

    def pool_xyz(self, key):
        return self._xyz_by_key[key]


def _make_app(candidates: dict, xyz_by_key: dict, pool_z: dict, height_edit_range) -> object:
    """`_redraw_height_edit` だけをダミーの self に束ねて呼べるようにする
    （tests/test_scene_flush.py の `_make_app` と同じ考え方）。
    """
    class _DummyApp:
        pass

    app = _DummyApp()
    app.store = _FakeStore(candidates, xyz_by_key, pool_z)
    app.scene = _FakeScene()
    app._selected = {}
    app._highlighted_source_id = None
    app._highlighted_tree_id = None
    app._height_edit_range = height_edit_range
    return app


def test_fully_inside_pool_skips_dim_layer_and_zero_copies():
    """帯がプールを丸ごと含むとき、`<lid>:dim` は set_layer されず、本体は xyz そのまま渡す。"""
    key = (POOL_SOURCE, 1)
    xyz = np.array([[0.0, 0.0, 10.0], [0.0, 0.0, 15.0], [0.0, 0.0, 20.0]], dtype=np.float32)
    idx = np.arange(len(xyz))
    pool_z = {key: (10.0, 20.0)}
    app = _make_app({key: idx}, {key: xyz}, pool_z, height_edit_range=(0.0, 100.0))

    main.MistApp._redraw_height_edit(app)

    assert "src:1" in app.scene.layers
    assert app.scene.layers["src:1"] is xyz
    assert "src:1:dim" not in app.scene.layers


def test_fully_outside_pool_skips_body_layer_and_zero_copies():
    """帯がプールに全く重ならないとき、`<lid>` は set_layer されず、`:dim` は xyz そのまま渡す。"""
    key = (POOL_SOURCE, 1)
    xyz = np.array([[0.0, 0.0, 10.0], [0.0, 0.0, 15.0], [0.0, 0.0, 20.0]], dtype=np.float32)
    idx = np.arange(len(xyz))
    pool_z = {key: (10.0, 20.0)}
    app = _make_app({key: idx}, {key: xyz}, pool_z, height_edit_range=(0.0, 5.0))

    main.MistApp._redraw_height_edit(app)

    assert "src:1" not in app.scene.layers
    assert "src:1:dim" in app.scene.layers
    assert app.scene.layers["src:1:dim"] is xyz


def test_band_straddling_pool_splits_inside_and_outside_counts():
    """帯がプールを跨ぐとき、内外の点数が正しく分かれる。"""
    key = (POOL_SOURCE, 1)
    z = np.array([1.0, 2.0, 3.0, 4.0, 5.0], dtype=np.float32)
    xyz = np.stack([np.zeros_like(z), np.zeros_like(z), z], axis=1)
    idx = np.arange(len(xyz))
    pool_z = {key: (1.0, 5.0)}
    app = _make_app({key: idx}, {key: xyz}, pool_z, height_edit_range=(2.0, 4.0))

    main.MistApp._redraw_height_edit(app)

    assert len(app.scene.layers["src:1"]) == 3       # z in {2,3,4}
    assert len(app.scene.layers["src:1:dim"]) == 2   # z in {1,5}


def test_boundary_equal_to_pool_min_matches_forced_normal_path():
    """z_minがプールの実測z最小と厳密に等しいとき、短絡経路（実測poolZ）と通常経路
    （poolZを空dictにして短絡を封じる）が同じ結果になる。"""
    key = (POOL_SOURCE, 1)
    z = np.array([1.0, 2.0, 3.0, 4.0, 5.0], dtype=np.float32)
    xyz = np.stack([np.zeros_like(z), np.zeros_like(z), z], axis=1)
    idx = np.arange(len(xyz))
    height_edit_range = (1.0, 10.0)  # z_min == プールの実測z最小(1.0)、全内になる帯

    shortcut_app = _make_app({key: idx}, {key: xyz}, {key: (1.0, 5.0)}, height_edit_range)
    forced_app = _make_app({key: idx}, {key: xyz}, {}, height_edit_range)  # pool_z空 → 短絡不発

    main.MistApp._redraw_height_edit(shortcut_app)
    main.MistApp._redraw_height_edit(forced_app)

    assert set(shortcut_app.scene.layers.keys()) == set(forced_app.scene.layers.keys())
    for layer_id in shortcut_app.scene.layers:
        assert np.array_equal(shortcut_app.scene.layers[layer_id], forced_app.scene.layers[layer_id])
