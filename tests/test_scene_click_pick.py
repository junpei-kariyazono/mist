"""PointCloudScene の通常時クリックピック判定（押下〜解放の移動量）。

`_on_mouse_press` / `_on_mouse_release` をダミーの self に束ねて直接呼ぶので、GUI/GLは起動しない
（tests/test_scene_flush.py と同じ考え方）。
"""

from __future__ import annotations

from types import SimpleNamespace

from ui.scene import CLICK_SLOP_PX, PointCloudScene


class _DummyScene:
    def __init__(self):
        self._polygon_mode = False
        self._center_pick_mode = False
        self._identify_mode = False
        self._dragging = False
        self._click_press_pos = None
        self.canvas = SimpleNamespace()   # _backend 無し → press_event のリセットは素通り
        self.picks: list = []
        self.on_click_pick = self.picks.append

    @property
    def is_pick_mode_active(self):
        return self._polygon_mode or self._center_pick_mode or self._identify_mode

    def hide_pick_label(self):
        pass

    def _enter_lod(self, holder):
        pass

    def _exit_lod(self, holder):
        pass

    def _show_center_marker(self):
        pass

    def _hide_center_marker(self):
        pass


def _ev(button, x, y):
    return SimpleNamespace(button=button, pos=(x, y))


def _click(scene, button, p0, p1):
    PointCloudScene._on_mouse_press(scene, _ev(button, *p0))
    PointCloudScene._on_mouse_release(scene, _ev(button, *p1))


def test_left_click_without_movement_picks():
    s = _DummyScene()
    _click(s, 1, (100, 100), (100 + CLICK_SLOP_PX, 100))
    assert s.picks == [[100 + CLICK_SLOP_PX, 100]]
    assert s._click_press_pos is None


def test_left_drag_does_not_pick():
    s = _DummyScene()
    _click(s, 1, (100, 100), (100 + CLICK_SLOP_PX + 1, 100))
    assert s.picks == []


def test_right_click_does_not_pick():
    s = _DummyScene()
    _click(s, 2, (100, 100), (100, 100))
    assert s.picks == []


def test_release_without_press_does_not_pick():
    """ダブルクリックの2回目（Qtは押下ではなくdblclickを送る）の解放では走らない。"""
    s = _DummyScene()
    _click(s, 1, (100, 100), (100, 100))
    PointCloudScene._on_mouse_release(s, _ev(1, 100, 100))
    assert len(s.picks) == 1


def test_pick_modes_do_not_click_pick():
    s = _DummyScene()
    s._identify_mode = True
    s.on_identify_pick = lambda pt: None
    s.cancel_identify_mode = lambda: setattr(s, "_identify_mode", False)
    _click(s, 1, (100, 100), (100, 100))
    assert s.picks == []

    s = _DummyScene()
    s._polygon_mode = True
    s._polygon_pts = []
    s._draw_polygon_line = lambda pts: None
    _click(s, 1, (100, 100), (100, 100))
    assert s.picks == []
