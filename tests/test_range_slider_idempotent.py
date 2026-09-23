"""
test_range_slider_idempotent.py
==================================
`core/format_utils.py` の `slider_value_at`/`clamp_handles` を使い、
`RangeSlider._apply_drag`/`_nudge_to` の短絡（§4.3: 同じxから同じ式で出た値を
比べているだけなので、同じ入力なら2回目は値が動かない）が成り立つ前提を検証する
（docs/height_clip_slider_perf_plan.md §4.3/§5.5）。

`RangeSlider`自体はQWidget（Qt依存）なので、ここでは`core.format_utils`の
純粋関数だけを直接呼び、`_apply_drag`と同じ式（`min`/`max`によるクランプ→比較）を
このファイル内で再現して検証する。
"""

from __future__ import annotations

from core.format_utils import slider_value_at, clamp_handles


_LO, _HI = 0.0, 100.0     # RangeSlider._bounds 相当
_X0, _WIDTH = 4.0, 200.0  # RangeSlider._track_geom() 相当


def _apply_drag(x: float, lo: float, hi: float, active: str) -> tuple[float, float]:
    """`RangeSlider._apply_drag`のクランプ式そのもの（§4.3の短絡の前段）。"""
    value = slider_value_at(x, _LO, _HI, _X0, _WIDTH)
    if active == "lo":
        return min(value, hi), hi
    return lo, max(value, lo)


def test_same_x_gives_identical_value_twice():
    """同じxを2回渡すと、2回目も同じ値になる（浮動小数点の再現性の前提）。"""
    x = 123.4
    v1 = slider_value_at(x, _LO, _HI, _X0, _WIDTH)
    v2 = slider_value_at(x, _LO, _HI, _X0, _WIDTH)
    assert v1 == v2


def test_x_beyond_track_end_clamps_to_same_value_repeatedly():
    """溝の外側までxが振れても、クランプ後の値は動かない
    （端に張り付けたままマウスを揺らし続けても再描画が起きない、§4.3/§7-4）。"""
    x_far_right = _X0 + _WIDTH + 500.0
    v1 = slider_value_at(x_far_right, _LO, _HI, _X0, _WIDTH)
    v2 = slider_value_at(x_far_right + 37.0, _LO, _HI, _X0, _WIDTH)  # 端の外でさらに揺れても
    assert v1 == _HI
    assert v2 == _HI

    x_far_left = _X0 - 500.0
    v3 = slider_value_at(x_far_left, _LO, _HI, _X0, _WIDTH)
    v4 = slider_value_at(x_far_left - 37.0, _LO, _HI, _X0, _WIDTH)
    assert v3 == _LO
    assert v4 == _LO


def test_apply_drag_short_circuit_at_upper_edge():
    """hiハンドルが上限に張り付いている状態で、上限より外までxが振れ続けても
    new_lo/new_hiは現在値のまま（＝RangeSlider._apply_dragの短絡条件が成り立つ）。"""
    lo, hi = 10.0, _HI  # hiハンドルは既に上限
    x_far_right = _X0 + _WIDTH + 999.0

    new_lo, new_hi = _apply_drag(x_far_right, lo, hi, "hi")
    assert (new_lo, new_hi) == (lo, hi)

    # もう一度、さらに外側のxで揺らしても変わらない
    new_lo2, new_hi2 = _apply_drag(x_far_right + 123.0, lo, hi, "hi")
    assert (new_lo2, new_hi2) == (lo, hi)


def test_apply_drag_short_circuit_at_lower_edge():
    """loハンドルが下限に張り付いている状態でも同様に短絡する。"""
    lo, hi = _LO, 90.0
    x_far_left = _X0 - 999.0

    new_lo, new_hi = _apply_drag(x_far_left, lo, hi, "lo")
    assert (new_lo, new_hi) == (lo, hi)

    new_lo2, new_hi2 = _apply_drag(x_far_left - 123.0, lo, hi, "lo")
    assert (new_lo2, new_hi2) == (lo, hi)


def test_clamp_handles_keeps_values_within_bounds_idempotently():
    """clamp_handlesも、範囲外の値を2回通しても同じ結果になる（冪等）。"""
    once = clamp_handles(-5.0, 500.0, (_LO, _HI))
    twice = clamp_handles(*once, (_LO, _HI))
    assert once == twice == (_LO, _HI)
