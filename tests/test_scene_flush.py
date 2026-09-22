"""MistApp._redraw が commit_layers の後に flush_to_screen を呼ぶことの確認
（docs/load_progress_plan.md §4.5）。

偽シーン・偽ストアで `MistApp._redraw` を単体で呼ぶだけなので、GUI/GLは一切起動しない。
`ui.scene.PointCloudScene` は使わない（呼び出し順序だけが関心事のため）。
"""

from __future__ import annotations

import numpy as np

import main
from core.tree_store import POOL_SOURCE, POOL_TREE


class _FakeScene:
    """呼び出し順序だけを記録する偽シーン。"""

    def __init__(self):
        self.calls = []

    def clear_all_layers(self):
        self.calls.append("clear")

    def set_layer(self, *a, **k):
        self.calls.append("set_layer")

    def commit_layers(self):
        self.calls.append("commit")

    def flush_to_screen(self):
        self.calls.append("flush")


class _FakeStore:
    def __init__(self, visible_indices: dict, xyz_by_key: dict):
        self.view_state = {"visible_indices": visible_indices}
        self._xyz_by_key = xyz_by_key
        self.source_colors = {1: [1.0, 0.0, 0.0]}
        self.tree_colors = {1: [0.0, 1.0, 0.0]}

    def pool_xyz(self, key):
        return self._xyz_by_key[key]


def _make_app(visible_indices: dict, xyz_by_key: dict) -> object:
    """`MistApp` を丸ごと立てずに `_redraw` だけをダミーの self に束ねて呼べるようにする
    （tests/test_camera_fit.py が PointCloudScene を立てずに camera_fit を検証するのと同じ考え方）。
    """
    class _DummyApp:
        pass

    app = _DummyApp()
    app.store = _FakeStore(visible_indices, xyz_by_key)
    app.scene = _FakeScene()
    app._selected = {}
    app._draw_cache = {}
    app._highlighted_source_id = None
    app._highlighted_tree_id = None
    app._height_edit_range = None
    return app


def test_flush_is_last_call():
    key = (POOL_SOURCE, 1)
    xyz = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])
    app = _make_app({key: np.array([0, 1])}, {key: xyz})

    main.MistApp._redraw(app)

    assert app.scene.calls[-1] == "flush"


def test_commit_before_flush():
    key = (POOL_TREE, 1)
    xyz = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]])
    app = _make_app({key: np.array([0, 1])}, {key: xyz})

    main.MistApp._redraw(app)

    assert app.scene.calls.index("commit") < app.scene.calls.index("flush")


def test_flush_called_even_with_no_visible_points():
    """アンロードで最後の1件が消えたときも画面が消えないよう、flushは必ず呼ばれる。"""
    app = _make_app({}, {})

    main.MistApp._redraw(app)

    assert "flush" in app.scene.calls
    assert app.scene.calls[-1] == "flush"
