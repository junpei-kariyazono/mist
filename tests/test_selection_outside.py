"""
test_selection_outside.py
=========================
main._count_selected_outside（高さクリップの範囲外に残った選択点の数。Hide / Create Tree の前に
警告するかどうかの判定）。
"""

from __future__ import annotations

import numpy as np

import main

SRC = ("src", 1)
TREE = ("tree", 2)


def _mask(n: int, rows: list[int]) -> np.ndarray:
    m = np.zeros(n, dtype=bool)
    m[rows] = True
    return m


def test_all_selected_visible_is_zero():
    selected = {SRC: _mask(10, [1, 2, 3])}
    visible = {SRC: np.arange(10)}
    assert main._count_selected_outside(selected, visible) == 0


def test_counts_selected_rows_missing_from_visible():
    selected = {SRC: _mask(10, [1, 2, 8, 9])}
    visible = {SRC: np.arange(5)}  # 行5以降は高さクリップの範囲外
    assert main._count_selected_outside(selected, visible) == 2


def test_pool_absent_from_visible_counts_all_selected():
    """プールの可視点が0（visible にキーが無い）なら、そのプールの選択は全部範囲外。"""
    selected = {SRC: _mask(10, [0]), TREE: _mask(6, [1, 3, 5])}
    visible = {SRC: np.arange(10)}
    assert main._count_selected_outside(selected, visible) == 3


def test_empty_selection_is_zero():
    assert main._count_selected_outside({}, {SRC: np.arange(3)}) == 0
