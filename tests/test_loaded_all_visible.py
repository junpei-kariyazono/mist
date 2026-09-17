"""MistApp._on_all_visible がパネルを作り直さないことの確認
（docs/loaded_all_eye_refresh_plan.md §6）。

偽ストア・偽パネルで `MistApp._on_all_visible` を単体で呼ぶだけなので、GUI/GLは一切起動しない
（tests/test_scene_flush.py と同じ考え方）。
"""

from __future__ import annotations

import main


class _FakeStore:
    def __init__(self):
        self.loaded_sources = {1: object(), 2: object()}
        self.loaded_trees = {10: object()}
        self.source_visible = {}
        self.tree_visible = {}

    def set_source_visible(self, sid, visible):
        self.source_visible[sid] = visible

    def set_tree_visible(self, tid, visible):
        self.tree_visible[tid] = visible


class _FakeLeftPanel:
    def set_hide_button_enabled(self, enabled):
        self.enabled = enabled


def _make_app():
    class _DummyApp:
        calls = []

        def _redraw(self):
            type(self).calls.append("redraw")

        def _refresh_source_panel(self):
            type(self).calls.append("refresh_source_panel")

        def _refresh_tree_panel(self):
            type(self).calls.append("refresh_tree_panel")

    app = _DummyApp()
    _DummyApp.calls = []
    app.store = _FakeStore()
    app.panel = _FakeLeftPanel()
    app._selected = {"dummy": 1}
    return app


def test_all_visible_writes_every_loaded_pool():
    app = _make_app()
    main.MistApp._on_all_visible(app, False)
    assert app.store.source_visible == {1: False, 2: False}
    assert app.store.tree_visible == {10: False}


def test_all_visible_does_not_rebuild_panels():
    """作り直すと列幅が一瞬変わる（§2.2）。行のeyeはビュー側が直すので再構築は不要。"""
    app = _make_app()
    main.MistApp._on_all_visible(app, True)
    assert "refresh_source_panel" not in type(app).calls
    assert "refresh_tree_panel" not in type(app).calls


def test_all_visible_redraws_once():
    app = _make_app()
    main.MistApp._on_all_visible(app, True)
    assert type(app).calls.count("redraw") == 1


def test_all_visible_clears_selection():
    app = _make_app()
    main.MistApp._on_all_visible(app, True)
    assert app._selected == {}
    assert app.panel.enabled is False
