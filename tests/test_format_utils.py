"""
test_format_utils.py
=====================
core/format_utils.py（GUI非依存の表示ロジック、docs/data_structure.md §11）のテスト。
"""

from __future__ import annotations

import pytest

from core.format_utils import (
    clamp_height_range,
    format_point_count,
    height_slider_bounds,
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
