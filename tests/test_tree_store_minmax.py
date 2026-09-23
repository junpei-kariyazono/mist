"""
core/tree_store.py の min/max 計算（docs/height_clip_edit_polish_plan.md §3.2, §4.3）の
「正解」を固定するテスト。列ごと `_xyz_minmax` へ差し替える前に、`_bbox_of` が
`pts.min(axis=0)`/`pts.max(axis=0)` と完全一致することをここでロックしておき、
リファクタ後も同じ値が出ることを保証する。
"""

from __future__ import annotations

import numpy as np
import pytest

from core.tree_store import _bbox_of, _xyz_minmax


def _random_cases() -> list[np.ndarray]:
    rng = np.random.default_rng(12345)
    cases = []
    for i in range(10):
        n = int(rng.integers(1, 50))
        dtype = np.float32 if i % 2 == 0 else np.float64
        pts = (rng.random((n, 3)) * 200 - 100).astype(dtype)
        cases.append(pts)
    return cases


@pytest.mark.parametrize("pts", _random_cases())
def test_bbox_of_matches_axis0_minmax(pts):
    lo, hi = _bbox_of(pts)
    expected_lo = tuple(float(v) for v in pts.min(axis=0))
    expected_hi = tuple(float(v) for v in pts.max(axis=0))
    assert lo == expected_lo
    assert hi == expected_hi


def test_bbox_of_single_point():
    pts = np.array([[1.5, -2.5, 3.5]], dtype=np.float64)
    lo, hi = _bbox_of(pts)
    assert lo == (1.5, -2.5, 3.5)
    assert hi == (1.5, -2.5, 3.5)


def test_bbox_of_negative_values():
    pts = np.array([[-5.0, -1.0, -3.0], [-2.0, -4.0, -0.5]], dtype=np.float32)
    lo, hi = _bbox_of(pts)
    assert lo == (-5.0, -4.0, -3.0)
    assert hi == (-2.0, -1.0, -0.5)


def test_bbox_of_empty_array_unchanged():
    pts = np.empty((0, 3), dtype=np.float64)
    assert _bbox_of(pts) == ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))


@pytest.mark.parametrize("pts", _random_cases())
def test_xyz_minmax_matches_axis0_minmax(pts):
    lo, hi = _xyz_minmax(pts)
    expected_lo = tuple(float(v) for v in pts.min(axis=0))
    expected_hi = tuple(float(v) for v in pts.max(axis=0))
    assert lo == expected_lo
    assert hi == expected_hi


def test_xyz_minmax_single_point():
    pts = np.array([[1.5, -2.5, 3.5]], dtype=np.float64)
    lo, hi = _xyz_minmax(pts)
    assert lo == (1.5, -2.5, 3.5)
    assert hi == (1.5, -2.5, 3.5)


def test_xyz_minmax_negative_values():
    pts = np.array([[-5.0, -1.0, -3.0], [-2.0, -4.0, -0.5]], dtype=np.float32)
    lo, hi = _xyz_minmax(pts)
    assert lo == (-5.0, -4.0, -3.0)
    assert hi == (-2.0, -1.0, -0.5)
