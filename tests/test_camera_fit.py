"""ui/camera_fit.py のテスト（numpyのみ、GUI無し）。docs/view_preset_plan.md §5.6。"""

from __future__ import annotations

import numpy as np
import pytest

from ui.camera_fit import VIEW_PRESETS, camera_basis, compass_axes, fit_camera

FOV = 45.0


def _axes_by_name(azimuth, elevation):
    return {name: (sx, sy, depth) for name, sx, sy, depth in compass_axes(azimuth, elevation)}


def test_compass_axes_top_view():
    """Top: X→画面右、Y→画面上（Qtのyは下が+なのでsy=-1）、Zは手前向き。"""
    axes = _axes_by_name(*VIEW_PRESETS["top"])
    assert np.allclose(axes["x"], (1.0, 0.0, 0.0), atol=1e-9)
    assert np.allclose(axes["y"], (0.0, -1.0, 0.0), atol=1e-9)
    assert np.allclose(axes["z"], (0.0, 0.0, -1.0), atol=1e-9)


def test_compass_axes_front_view():
    """Front: X→画面右、Z→画面上、Yは画面奥。"""
    axes = _axes_by_name(*VIEW_PRESETS["front"])
    assert np.allclose(axes["x"], (1.0, 0.0, 0.0), atol=1e-9)
    assert np.allclose(axes["z"], (0.0, -1.0, 0.0), atol=1e-9)
    assert np.allclose(axes["y"], (0.0, 0.0, 1.0), atol=1e-9)


@pytest.mark.parametrize("azimuth, elevation", [(45.0, 30.0), (-120.0, 10.0), (200.0, -60.0)])
def test_compass_axes_unit_length_and_back_to_front(azimuth, elevation):
    axes = compass_axes(azimuth, elevation)
    assert [a[0] for a in sorted(axes)] == ["x", "y", "z"]
    for _, sx, sy, depth in axes:
        assert np.isclose(sx * sx + sy * sy + depth * depth, 1.0)
    depths = [a[3] for a in axes]
    assert depths == sorted(depths, reverse=True)


def test_camera_basis_is_orthonormal():
    for azimuth, elevation in VIEW_PRESETS.values():
        right, up, forward = camera_basis(azimuth, elevation)
        for v in (right, up, forward):
            assert np.isclose(np.linalg.norm(v), 1.0)
        assert np.isclose(np.dot(right, up), 0.0, atol=1e-9)
        assert np.isclose(np.dot(right, forward), 0.0, atol=1e-9)
        assert np.isclose(np.dot(up, forward), 0.0, atol=1e-9)


def test_camera_basis_front_looks_along_plus_y():
    """az=0, el=0 のとき forward == (0,1,0)（vispyのdocstringと一致、§2.3検算）。"""
    right, up, forward = camera_basis(0.0, 0.0)
    assert np.allclose(right, [1.0, 0.0, 0.0])
    assert np.allclose(up, [0.0, 0.0, 1.0])
    assert np.allclose(forward, [0.0, 1.0, 0.0])


@pytest.mark.parametrize("name", list(VIEW_PRESETS.keys()))
def test_fit_camera_cube_fits_all_corners_in_frustum(name):
    """立方体bboxを各プリセットでfitしたとき、8隅すべてが視錐台に収まること（§5.6）。"""
    azimuth, elevation = VIEW_PRESETS[name]
    bbox = (np.array([-1.0, -2.0, -3.0]), np.array([4.0, 5.0, 6.0]))
    aspect = 1.3

    result = fit_camera(bbox, azimuth, elevation, FOV, aspect)
    assert result is not None
    center, distance = result
    assert distance is not None and distance > 0

    right, up, forward = camera_basis(azimuth, elevation)
    t = np.tan(np.radians(FOV) / 2.0)

    lo, hi = bbox
    corners = np.array([
        [lo[0] if i & 1 else hi[0],
         lo[1] if i & 2 else hi[1],
         lo[2] if i & 4 else hi[2]]
        for i in range(8)
    ])
    rel = corners - center

    up_ratio = np.abs(rel @ up) / (distance * t)
    right_ratio = np.abs(rel @ right) / (distance * t * aspect)
    assert np.all(up_ratio <= 1.0 + 1e-9)
    assert np.all(right_ratio <= 1.0 + 1e-9)


def test_fit_camera_distance_scales_with_aspect():
    bbox = (np.array([-1.0, -1.0, -1.0]), np.array([1.0, 1.0, 1.0]))
    azimuth, elevation = VIEW_PRESETS["front"]

    _, d_square = fit_camera(bbox, azimuth, elevation, FOV, aspect=1.0)
    _, d_wide = fit_camera(bbox, azimuth, elevation, FOV, aspect=3.0)
    _, d_tall = fit_camera(bbox, azimuth, elevation, FOV, aspect=0.3)

    # 横長(aspect>1)ならhorizontal方向に余裕が出るのでdistanceは縮まるか変わらない
    assert d_wide <= d_square + 1e-9
    # 縦長(aspect<1)ならverticalがネックになりやすく、distanceは伸びるか変わらない
    assert d_tall >= d_square - 1e-9


def test_fit_camera_none_bbox_is_noop():
    assert fit_camera(None, 0.0, 0.0, FOV, 1.0) is None


def test_fit_camera_single_point_keeps_distance_none():
    """bboxの全辺が0（点1つ）のときはdistanceがNone（呼び出し側が現在値を維持、§4）。"""
    bbox = (np.array([2.0, 3.0, 4.0]), np.array([2.0, 3.0, 4.0]))
    center, distance = fit_camera(bbox, 0.0, 0.0, FOV, 1.0)
    assert np.allclose(center, [2.0, 3.0, 4.0])
    assert distance is None


def test_fit_camera_planar_bbox_no_nan():
    """平面状（片方の辺が0）でNaN・ZeroDivisionが出ないこと（§4）。"""
    bbox = (np.array([-1.0, -1.0, 0.0]), np.array([1.0, 1.0, 0.0]))
    center, distance = fit_camera(bbox, 0.0, 90.0, FOV, 1.0)  # Topから見た平面（真正面）
    assert np.all(np.isfinite(center))
    assert distance is not None and np.isfinite(distance) and distance > 0


def test_fit_camera_zero_aspect_falls_back_to_one():
    """view.sizeのw/hが0（初期化直後）に相当するaspect<=0はaspect=1.0として計算する（§4）。"""
    bbox = (np.array([-1.0, -1.0, -1.0]), np.array([1.0, 1.0, 1.0]))
    result_zero = fit_camera(bbox, 0.0, 0.0, FOV, aspect=0.0)
    result_one = fit_camera(bbox, 0.0, 0.0, FOV, aspect=1.0)
    assert result_zero is not None and result_one is not None
    assert np.isclose(result_zero[1], result_one[1])
