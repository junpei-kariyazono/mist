"""
test_format_utils.py
=====================
core/format_utils.py（GUI非依存の表示ロジック、docs/data_structure.md §11）のテスト。
"""

from __future__ import annotations

import pytest

from core.format_utils import clamp_height_range, filter_names, format_point_count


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
# filter_names
# ──────────────────────────────────────

def test_filter_names_empty_query_returns_all_in_order():
    names = {3: "tree_003", 1: "tree_001", 2: "tree_002"}
    assert filter_names(names, "") == [3, 1, 2]


def test_filter_names_case_insensitive_substring():
    names = {1: "tree_001", 2: "Noise", 3: "tree_003"}
    assert filter_names(names, "TREE") == [1, 3]


def test_filter_names_no_match_returns_empty():
    names = {1: "tree_001", 2: "tree_002"}
    assert filter_names(names, "xyz") == []
