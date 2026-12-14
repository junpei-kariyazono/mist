"""Eキー（選択中の行のeyeを反転）の確認。

`MistApp._on_toggle_selected_visible` と `LoadedTreeView.toggle_selected_visible` /
`keyPressEvent` を偽 self に束ねて呼ぶだけなので、QApplication は立てない
（tests/test_loaded_panel_args.py と同じ考え方）。
"""

from __future__ import annotations

from types import SimpleNamespace

from PyQt5.QtCore import Qt

import main
from ui.loaded_tree import COL_EYE, LoadedTreeView


# ──────────────────────────────────────
# MistApp._on_toggle_selected_visible
# ──────────────────────────────────────

class _FakeRightPanel:
    def __init__(self, result):
        self._result = result
        self.calls = 0

    def toggle_selected_visible(self):
        self.calls += 1
        return self._result


def _make_app(result):
    app = SimpleNamespace()
    app.right_panel = _FakeRightPanel(result)
    app.status = []
    app.panel = SimpleNamespace(set_status=app.status.append)
    app.store = SimpleNamespace(meta=SimpleNamespace(
        sources={3: SimpleNamespace(name="plot_a")},
        trees={7: SimpleNamespace(name="tree_007")},
    ))
    return app


def test_no_selection_only_reports():
    app = _make_app(None)
    main.MistApp._on_toggle_selected_visible(app)
    assert app.right_panel.calls == 1
    assert "select" in app.status[-1]


def test_tree_hidden_status():
    app = _make_app(("tree", 7, False))
    main.MistApp._on_toggle_selected_visible(app)
    assert app.status[-1].startswith("Hidden: tree / tree_007")


def test_source_shown_status_uses_panel_kind():
    """パネルのkindは"source"（PoolKeyの"src"ではない）。"""
    app = _make_app(("source", 3, True))
    main.MistApp._on_toggle_selected_visible(app)
    assert app.status[-1].startswith("Shown: source / plot_a")


# ──────────────────────────────────────
# LoadedTreeView.toggle_selected_visible / keyPressEvent
# ──────────────────────────────────────

class _Index:
    def __init__(self, ident, col):
        self.ident = ident
        self.col = col

    def siblingAtColumn(self, col):
        return _Index(self.ident, col)


class _NameItem:
    def __init__(self, ident):
        self._ident = ident

    def index(self):
        return _Index(self._ident, 3)


class _EyeItem:
    def __init__(self):
        self.visible = True

    def data(self, role):
        return self.visible


class _DummyView:
    def __init__(self, selected):
        self._selected = selected
        self._source_name_items = {3: _NameItem(3)}
        self._tree_name_items = {7: _NameItem(7)}
        self.eyes = {3: _EyeItem(), 7: _EyeItem()}
        self.toggled: list = []

    def selected(self):
        return self._selected

    def model(self):
        return SimpleNamespace(itemFromIndex=lambda idx: self.eyes[idx.ident])

    def _handle_toggle_click(self, index):
        self.toggled.append((index.ident, index.col))
        self.eyes[index.ident].visible = not self.eyes[index.ident].visible


def test_view_toggles_selected_row_eye_via_click_path():
    v = _DummyView(("tree", 7))
    assert LoadedTreeView.toggle_selected_visible(v) == ("tree", 7, False)
    assert v.toggled == [(7, COL_EYE)]
    assert LoadedTreeView.toggle_selected_visible(v) == ("tree", 7, True)


def test_view_without_selection_returns_none():
    v = _DummyView(None)
    assert LoadedTreeView.toggle_selected_visible(v) is None
    assert v.toggled == []


class _KeyEvent:
    def __init__(self, key, modifiers=Qt.NoModifier):
        self._key = key
        self._mod = modifiers
        self.ignored = False

    def key(self):
        return self._key

    def modifiers(self):
        return self._mod

    def ignore(self):
        self.ignored = True


def test_view_lets_e_through_to_main_window():
    ev = _KeyEvent(Qt.Key_E)
    LoadedTreeView.keyPressEvent(object(), ev)   # super() まで行かずに戻る
    assert ev.ignored is True
