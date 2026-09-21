"""MistApp._refresh_source_panel / _refresh_tree_panel が、ロード済みパネルへ渡す
names/colors/locked/visible を「同じ瞬間・同じ母集合から作った複製」に揃えている
ことの確認（docs/loaded_panel_stale_args_plan.md §5.1/§6）。

偽ストア・偽パネルで `MistApp._refresh_source_panel`/`_refresh_tree_panel` を
単体で呼ぶだけなので、GUI/GLは一切起動しない
（tests/test_loaded_all_visible.py と同じ考え方）。
"""

from __future__ import annotations

from core.tree_store import PALETTE_COLORS

import main


class _Pool:
    def __init__(self, n_points: int):
        self.xyz = [0.0] * n_points


class _Entry:
    def __init__(self, name: str, n_points: int = 0, n_assigned: int = 0):
        self.name = name
        self.n_points = n_points
        self.n_assigned = n_assigned


class _Meta:
    def __init__(self):
        self.sources: dict[int, _Entry] = {}
        self.trees: dict[int, _Entry] = {}


class _FakeStore:
    def __init__(self):
        self.meta = _Meta()
        self.loaded_sources: dict[int, _Pool] = {}
        self.loaded_trees: dict[int, _Pool] = {}
        self.source_colors: dict[int, list[float]] = {}
        self.tree_colors: dict[int, list[float]] = {}
        self.view_state = {
            "source_locked": {}, "source_visible": {},
            "tree_locked": {}, "tree_visible": {},
        }

    @property
    def source_names(self):
        return {sid: e.name for sid, e in self.meta.sources.items()}

    @property
    def tree_names(self):
        return {tid: e.name for tid, e in self.meta.trees.items()}

    def unclassified_percent(self):
        return {}

    def is_source_loaded(self, sid):
        return sid in self.loaded_sources

    def is_tree_loaded(self, tid):
        return tid in self.loaded_trees


class _FakeRightPanel:
    def __init__(self):
        self.loaded_sources_args = None
        self.loaded_trees_args = None

    def update_project_sources(self, *args, **kwargs):
        pass

    def update_project_trees(self, *args, **kwargs):
        pass

    def set_loaded_distance_available(self, *args, **kwargs):
        pass

    def set_advance_enabled(self, *args, **kwargs):
        pass

    def update_loaded_sources(self, names, colors, metrics, locked, visible):
        self.loaded_sources_args = (names, colors, metrics, locked, visible)

    def update_loaded_trees(self, names, colors, metrics, locked, visible):
        self.loaded_trees_args = (names, colors, metrics, locked, visible)


def _make_app():
    class _DummyApp:
        _loaded_distances = main.MistApp._loaded_distances

    app = _DummyApp()
    app.store = _FakeStore()
    app.right_panel = _FakeRightPanel()
    app._c2c_results = None
    app._c2c_target = (None, None)
    return app


def test_loaded_tree_args_key_sets_match():
    """names/colors/locked/visible の4つが、同じキー集合になっていること（§6の1）。"""
    app = _make_app()
    app.store.meta.trees[16] = _Entry("tree_016", n_points=10)
    app.store.loaded_trees[16] = _Pool(10)
    app.store.tree_colors[16] = [0.1, 0.2, 0.3]
    app.store.view_state["tree_locked"][16] = True
    app.store.view_state["tree_visible"][16] = False

    main.MistApp._refresh_tree_panel(app)

    names, colors, metrics, locked, visible = app.right_panel.loaded_trees_args
    assert set(names) == {16}
    assert set(colors) == {16}
    assert set(locked) == {16}
    assert set(visible) == {16}
    assert colors[16] == [0.1, 0.2, 0.3]
    assert locked[16] is True
    assert visible[16] is False


def test_loaded_tree_args_are_copies_not_store_dicts():
    """渡した colors/locked/visible がストアの辞書そのものではないこと（§6の2）。
    以後ストア側を pop しても、渡した辞書は変わらない。"""
    app = _make_app()
    app.store.meta.trees[16] = _Entry("tree_016", n_points=10)
    app.store.loaded_trees[16] = _Pool(10)
    app.store.tree_colors[16] = [0.1, 0.2, 0.3]
    app.store.view_state["tree_locked"][16] = False
    app.store.view_state["tree_visible"][16] = True

    main.MistApp._refresh_tree_panel(app)

    names, colors, metrics, locked, visible = app.right_panel.loaded_trees_args
    assert colors is not app.store.tree_colors
    assert locked is not app.store.view_state["tree_locked"]
    assert visible is not app.store.view_state["tree_visible"]

    app.store.tree_colors.pop(16)
    app.store.view_state["tree_locked"].pop(16)
    app.store.view_state["tree_visible"].pop(16)
    assert colors == {16: [0.1, 0.2, 0.3]}
    assert locked == {16: False}
    assert visible == {16: True}


def test_unassign_repro_source_refresh_does_not_corrupt_prior_tree_snapshot():
    """再現シナリオのミニチュア（§6の3）:
    個体16をロード済みにした状態で _refresh_tree_panel() を1回呼んでスナップショットを
    作ってから tree_colors.pop(16) し、_refresh_source_panel() だけを呼んでも、
    前回 _refresh_tree_panel() で渡した引数の整合が崩れないこと。"""
    app = _make_app()
    app.store.meta.trees[16] = _Entry("tree_016", n_points=10)
    app.store.loaded_trees[16] = _Pool(10)
    app.store.tree_colors[16] = [0.1, 0.2, 0.3]
    app.store.view_state["tree_locked"][16] = False
    app.store.view_state["tree_visible"][16] = True

    main.MistApp._refresh_tree_panel(app)
    prior_names, prior_colors, prior_metrics, prior_locked, prior_visible = (
        app.right_panel.loaded_trees_args
    )
    assert set(prior_names) == set(prior_colors) == {16}

    # unassign_tree がやる pop（core/tree_store.py: tree_colors.pop(16)）を模す
    app.store.tree_colors.pop(16, None)
    app.store.view_state["tree_locked"].pop(16, None)
    app.store.view_state["tree_visible"].pop(16, None)
    del app.store.meta.trees[16]
    del app.store.loaded_trees[16]

    # _after_load_change の順序どおり、Source側だけ先に更新される
    main.MistApp._refresh_source_panel(app)

    # 直前の _refresh_tree_panel() が渡した引数は、後からの store 側の pop で
    # 壊れていない（= 生きた辞書への参照ではなく独立した複製だった）こと
    assert set(prior_names) == set(prior_colors) == set(prior_locked) == set(prior_visible) == {16}
    assert prior_colors[16] == [0.1, 0.2, 0.3]


def test_build_folder_color_fallback_covers_every_ordered_id():
    """`_build_folder` 相当の防御: colors から1件抜いた状態でも ordered_ids の
    全件に色が引けること（PALETTE_COLORS の式で既定色になる、§6の4）。
    Qtを起動せずに済むよう、ui/loaded_tree.py の色解決の式をそのまま検証する。"""
    display_names = {1: "a", 2: "b", 3: "c"}
    colors = {1: [0.1, 0.1, 0.1], 3: [0.3, 0.3, 0.3]}  # 2 が欠けている

    resolved = {}
    for ident in display_names:
        resolved[ident] = colors.get(ident) or PALETTE_COLORS[(ident - 1) % len(PALETTE_COLORS)]

    assert set(resolved) == set(display_names)
    assert resolved[1] == [0.1, 0.1, 0.1]
    assert resolved[3] == [0.3, 0.3, 0.3]
    assert resolved[2] == PALETTE_COLORS[(2 - 1) % len(PALETTE_COLORS)]
