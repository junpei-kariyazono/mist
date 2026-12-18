"""モードボタン（Start / Set Center / Identify）の再押下でモードを抜けることの確認。

自分のモード中にもう一度押すと、開始シグナルではなく `sig_pick_mode_cancel` だけが出る
（`LeftPanel._cancel_if_active`）。main.py 側は `MistApp._cancel_pick_modes` で scene の
モードを畳んでボタンを戻す。

ダミーのselfに unbound メソッドを束ねて呼ぶだけなので、QApplication/GLは起動しない
（tests/test_height_apply_order.py と同じ手口）。
"""

from __future__ import annotations

import types

import pytest

import main
from ui.left_panel import LeftPanel


class _Sig:
    def __init__(self, log: list, name: str):
        self._log = log
        self._name = name

    def emit(self, *args):
        self._log.append(self._name)


class _FakeButton:
    def setStyleSheet(self, *_a): pass
    def setText(self, *_a): pass
    def setToolTip(self, *_a): pass
    def setEnabled(self, *_a): pass


def _make_panel() -> tuple[object, list]:
    log: list = []

    class _DummyPanel:
        pass

    p = _DummyPanel()
    p._active_mode = None
    p._btn_polygon = _FakeButton()
    p._btn_center_pick = _FakeButton()
    p._btn_identify = _FakeButton()
    p.sig_polygon_select = _Sig(log, "polygon")
    p.sig_center_pick = _Sig(log, "center")
    p.sig_identify_pick = _Sig(log, "identify")
    p.sig_pick_mode_cancel = _Sig(log, "cancel")
    for name in ("_set_mode_buttons", "_cancel_if_active",
                 "_on_polygon_clicked", "_on_center_pick_clicked", "_on_identify_clicked",
                 "reset_polygon_button", "reset_center_pick_button", "reset_identify_button"):
        setattr(p, name, types.MethodType(getattr(LeftPanel, name), p))
    return p, log


_CASES = [
    ("_on_polygon_clicked", "polygon", "reset_polygon_button"),
    ("_on_center_pick_clicked", "center", "reset_center_pick_button"),
    ("_on_identify_clicked", "identify", "reset_identify_button"),
]


@pytest.mark.parametrize("click, mode, _reset", _CASES)
def test_second_click_emits_cancel_only(click, mode, _reset):
    p, log = _make_panel()
    getattr(p, click)()
    assert log == [mode]
    assert p._active_mode == mode

    getattr(p, click)()                  # 再押下
    assert log == [mode, "cancel"]       # 開始シグナルは出し直さない
    assert p._active_mode == mode        # ボタンを戻すのは main 側（reset_*_button）


@pytest.mark.parametrize("click, mode, reset", _CASES)
def test_click_after_reset_starts_again(click, mode, reset):
    p, log = _make_panel()
    getattr(p, click)()
    getattr(p, reset)()                  # ピック完了・Esc・再押下のキャンセル後
    assert p._active_mode is None
    getattr(p, click)()
    assert log == [mode, mode]


def test_cancel_pick_modes_cancels_scene_and_resets_buttons():
    calls: list = []

    class _Rec:
        def __init__(self, prefix):
            self._prefix = prefix

        def __getattr__(self, name):
            return lambda *a, **k: calls.append(f"{self._prefix}.{name}")

    app = types.SimpleNamespace(scene=_Rec("scene"), panel=_Rec("panel"))
    main.MistApp._cancel_pick_modes(app)
    assert set(calls) == {
        "scene.cancel_polygon_selection",
        "scene.cancel_center_pick_mode",
        "scene.cancel_identify_mode",
        "panel.reset_center_pick_button",
        "panel.reset_identify_button",
    }
    # Identifyハイライト・pick label・Height Clip Edit には触れない（Esc固有）
    assert not any("label" in c or "height" in c or "highlight" in c for c in calls)
