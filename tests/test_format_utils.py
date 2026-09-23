"""
test_format_utils.py
=====================
core/format_utils.py（GUI非依存の表示ロジック、docs/data_structure.md §11）のテスト。
"""

from __future__ import annotations

import pytest

from core.format_utils import (
    SCENE_BG_RGB,
    clamp_handles,
    clamp_height_range,
    dim_color,
    format_height_range,
    format_point_count,
    height_slider_bounds,
    nearest_handle,
    overlay_bottom_rect,
    overlay_corner_rect,
    slider_value_at,
    slider_x_at,
    square_xy_extent,
)


# ──────────────────────────────────────
# format_point_count
# ──────────────────────────────────────

@pytest.mark.parametrize("n, expected", [
    (0, "0 pt"),
    (523, "523 pt"),
    (999, "999 pt"),
    (1_000, "1.0K pt"),
    (1_234, "1.2K pt"),
    (128_000, "128.0K pt"),
    (999_999, "1000.0K pt"),
    (1_000_000, "1.0M pt"),
    (5_234_109, "5.2M pt"),
    (12_345_678, "12.3M pt"),
])
def test_format_point_count(n, expected):
    assert format_point_count(n) == expected


# ──────────────────────────────────────
# clamp_height_range
# ──────────────────────────────────────

def test_clamp_height_range_none_stays_none():
    assert clamp_height_range(None, (0.0, 10.0)) is None


def test_clamp_height_range_within_bounds_unchanged():
    assert clamp_height_range((2.0, 8.0), (0.0, 10.0)) == (2.0, 8.0)


def test_clamp_height_range_clamps_into_new_bounds():
    # 新しい範囲が狭くなった場合、現在のフィルタをその範囲内へ切り詰める
    assert clamp_height_range((-5.0, 20.0), (0.0, 10.0)) == (0.0, 10.0)


def test_clamp_height_range_partial_overlap():
    assert clamp_height_range((5.0, 20.0), (0.0, 10.0)) == (5.0, 10.0)


def test_clamp_height_range_collapses_to_none_when_disjoint():
    # クランプ後 z_min >= z_max になったら全表示(None)に戻す
    assert clamp_height_range((20.0, 30.0), (0.0, 10.0)) is None


def test_clamp_height_range_collapses_to_none_when_touching():
    assert clamp_height_range((10.0, 15.0), (0.0, 10.0)) is None


# ──────────────────────────────────────
# square_xy_extent
# ──────────────────────────────────────

def test_square_xy_extent_wide():
    cx, cy, side = square_xy_extent((0.0, 10.0, 0.0, 4.0), margin=1.2)
    assert side == 12.0
    assert (cx, cy) == (5.0, 2.0)


def test_square_xy_extent_tall():
    cx, cy, side = square_xy_extent((0.0, 4.0, 0.0, 10.0), margin=1.2)
    assert side == 12.0
    assert (cx, cy) == (2.0, 5.0)


def test_square_xy_extent_square():
    cx, cy, side = square_xy_extent((-5.0, 5.0, -5.0, 5.0), margin=1.0)
    assert side == 10.0
    assert (cx, cy) == (0.0, 0.0)


def test_square_xy_extent_degenerate_point():
    cx, cy, side = square_xy_extent((3.0, 3.0, 7.0, 7.0))
    assert side > 0
    assert (cx, cy) == (3.0, 7.0)


def test_square_xy_extent_negative_coords():
    cx, cy, side = square_xy_extent((-20.0, -10.0, -8.0, -4.0), margin=1.2)
    assert (cx, cy) == (-15.0, -6.0)
    assert side == 12.0


# ──────────────────────────────────────
# height_slider_bounds
# ──────────────────────────────────────

def test_height_slider_bounds_unapplied_stays_measured():
    assert height_slider_bounds((2.0, 30.0), None) == (2.0, 30.0)


def test_height_slider_bounds_applied_inside_measured():
    assert height_slider_bounds((2.0, 30.0), (10.0, 20.0)) == (2.0, 30.0)


def test_height_slider_bounds_applied_overhangs_top():
    # §1.3のHideシナリオ: Z 5〜25を適用済みのままクラウンをHideし実測Zが5〜12になった場合
    assert height_slider_bounds((5.0, 12.0), (5.0, 25.0)) == (5.0, 25.0)


def test_height_slider_bounds_applied_overhangs_bottom():
    assert height_slider_bounds((5.0, 12.0), (1.0, 10.0)) == (1.0, 12.0)


def test_height_slider_bounds_applied_overhangs_both_sides():
    assert height_slider_bounds((5.0, 12.0), (0.0, 40.0)) == (0.0, 40.0)


def test_height_slider_bounds_degenerate_measured_gets_min_span():
    z_lo, z_hi = height_slider_bounds((7.5, 7.5), None)
    assert z_lo == 7.5
    assert z_hi > z_lo


def test_height_slider_bounds_degenerate_measured_and_applied():
    z_lo, z_hi = height_slider_bounds((7.5, 7.5), (7.5, 7.5))
    assert z_hi > z_lo


def test_height_slider_bounds_negative_elevation():
    assert height_slider_bounds((-3.0, -1.0), None) == (-3.0, -1.0)


# ──────────────────────────────────────
# slider_x_at / slider_value_at
# ──────────────────────────────────────

@pytest.mark.parametrize("value", [0.0, 2.5, 5.0, 7.5, 10.0])
def test_slider_x_at_value_round_trip(value):
    x0, width = 20.0, 200.0
    x = slider_x_at(value, 0.0, 10.0, x0, width)
    back = slider_value_at(x, 0.0, 10.0, x0, width)
    assert back == pytest.approx(value, abs=1e-9)


def test_slider_x_at_clamps_out_of_range_value():
    x0, width = 20.0, 200.0
    assert slider_x_at(-5.0, 0.0, 10.0, x0, width) == x0
    assert slider_x_at(15.0, 0.0, 10.0, x0, width) == x0 + width


def test_slider_value_at_clamps_out_of_range_x():
    x0, width = 20.0, 200.0
    assert slider_value_at(x0 - 50, 0.0, 10.0, x0, width) == 0.0
    assert slider_value_at(x0 + width + 50, 0.0, 10.0, x0, width) == 10.0


def test_slider_x_at_zero_width_no_exception():
    assert slider_x_at(5.0, 0.0, 10.0, 20.0, 0) == 20.0


def test_slider_value_at_zero_width_no_exception():
    assert slider_value_at(50.0, 0.0, 10.0, 20.0, 0) == 0.0


def test_slider_x_at_degenerate_bounds_no_exception():
    assert slider_x_at(5.0, 10.0, 10.0, 20.0, 200.0) == 20.0


def test_slider_value_at_degenerate_bounds_no_exception():
    assert slider_value_at(120.0, 10.0, 10.0, 20.0, 200.0) == 10.0


# ──────────────────────────────────────
# nearest_handle
# ──────────────────────────────────────

def test_nearest_handle_closer_to_lo():
    assert nearest_handle(10.0, 0.0, 100.0) == "lo"


def test_nearest_handle_closer_to_hi():
    assert nearest_handle(90.0, 0.0, 100.0) == "hi"


def test_nearest_handle_equidistant_picks_lo():
    assert nearest_handle(50.0, 0.0, 100.0) == "lo"


def test_nearest_handle_overlap_left_click_picks_lo():
    assert nearest_handle(40.0, 50.0, 50.0) == "lo"


def test_nearest_handle_overlap_right_click_picks_hi():
    assert nearest_handle(60.0, 50.0, 50.0) == "hi"


# ──────────────────────────────────────
# clamp_handles
# ──────────────────────────────────────

def test_clamp_handles_within_bounds_unchanged():
    assert clamp_handles(2.0, 8.0, (0.0, 10.0)) == (2.0, 8.0)


def test_clamp_handles_clips_to_bounds():
    assert clamp_handles(-5.0, 20.0, (0.0, 10.0)) == (0.0, 10.0)


def test_clamp_handles_fixes_inverted_order():
    assert clamp_handles(8.0, 3.0, (0.0, 10.0)) == (3.0, 8.0)


# ──────────────────────────────────────
# dim_color
# ──────────────────────────────────────

def test_dim_color_moves_each_channel_toward_background():
    rgb = [1.0, 0.5, 0.0]
    dimmed = dim_color(rgb, factor=0.3, bg=SCENE_BG_RGB)
    for c, d, b in zip(rgb, dimmed, SCENE_BG_RGB):
        lo, hi = (b, c) if b <= c else (c, b)
        assert lo <= d <= hi


def test_dim_color_default_bg_is_scene_bg_rgb():
    assert dim_color([1.0, 1.0, 1.0]) == dim_color([1.0, 1.0, 1.0], bg=SCENE_BG_RGB)


# ──────────────────────────────────────
# overlay_bottom_rect
# ──────────────────────────────────────

def test_overlay_bottom_rect_centers_horizontally():
    x, y, w, h = overlay_bottom_rect(1000, 800, 40)
    assert x == pytest.approx((1000 - w) / 2, abs=1)


def test_overlay_bottom_rect_sits_above_bottom_margin():
    x, y, w, h = overlay_bottom_rect(1000, 800, 40, margin=16)
    assert y == pytest.approx(800 - 40 - 16, abs=1)


def test_overlay_bottom_rect_clamps_to_min_width():
    x, y, w, h = overlay_bottom_rect(200, 800, 40, min_w=360, max_w=880)
    assert w == 360


def test_overlay_bottom_rect_clamps_to_max_width():
    x, y, w, h = overlay_bottom_rect(4000, 800, 40, min_w=360, max_w=880)
    assert w == 880


# ──────────────────────────────────────
# overlay_corner_rect
# ──────────────────────────────────────

def test_overlay_corner_rect_sits_in_bottom_right():
    x, y, w, h = overlay_corner_rect(1000, 800, 90, margin=16)
    assert (x, y, w, h) == (1000 - 90 - 16, 800 - 90 - 16, 90, 90)


def test_overlay_corner_rect_clear_of_bottom_bar():
    """ホスト幅600pxでも中央下バー（最小幅360）と横に重ならない。"""
    bx, _, bw, _ = overlay_bottom_rect(600, 800, 40)
    cx, _, _, _ = overlay_corner_rect(600, 800, 90)
    assert bx + bw <= cx


# ──────────────────────────────────────
# format_height_range
# ──────────────────────────────────────

def test_format_height_range_none_is_off():
    assert format_height_range(None) == "Range: off"


def test_format_height_range_applied():
    assert format_height_range((12.3, 18.4)) == "Range: 12.30 – 18.40"
