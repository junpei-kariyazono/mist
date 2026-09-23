"""
camera_fit.py
=============
カメラのビュー切替プリセットと Zoom to Fit の純粋計算（docs/view_preset_plan.md §2-4）。
vispy・PyQt には依存しない（numpy のみ）。GUI無しで pytest から直接叩けるようにするため。

関数一覧：
──────────────────────────────────────
VIEW_PRESETS ：　プリセット名 -> (azimuth, elevation) の辞書（§3）
FIT_MARGIN   ：　Zoom to Fit の既定マージン（視錐台に対する余白、1.1倍）
camera_basis ：　azimuth/elevation から画面の基底ベクトル (right, up, forward) を返す（§2.3）
compass_axes ：　右下XYZコンパス用に、各ワールド軸の画面上の向き (axis, sx, sy, depth) を
               奥→手前の順で返す（正射影。sx/syはQt座標で右+・下+）
fit_camera   ：　bbox を画角内に収めるカメラの (center, distance) を返す（§4）。
               bbox が None なら None。bbox が点1つ（全辺0）なら distance は None を返し、
               呼び出し側が現在のカメラ距離を維持する（§4 退化ケースの表）
"""

from __future__ import annotations

import numpy as np

VIEW_PRESETS: dict[str, tuple[float, float]] = {
    "top":    (0.0, 90.0),
    "bottom": (0.0, -90.0),
    "front":  (0.0, 0.0),
    "back":   (180.0, 0.0),
    "right":  (90.0, 0.0),
    "left":   (-90.0, 0.0),
    "iso":    (45.0, 30.0),
}

FIT_MARGIN = 1.1


def camera_basis(azimuth: float, elevation: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(right, up, forward) を返す（§2.3 の式。up='+z' 固定、roll=0 前提）。"""
    az = np.radians(azimuth)
    el = np.radians(elevation)
    right = np.array([np.cos(az), np.sin(az), 0.0])
    up = np.array([
        -np.sin(az) * np.sin(el),
        np.cos(az) * np.sin(el),
        np.cos(el),
    ])
    forward = np.cross(up, right)
    return right, up, forward


def compass_axes(azimuth: float, elevation: float) -> list[tuple[str, float, float, float]]:
    """各ワールド軸の画面上の向き (axis, sx, sy, depth) を奥→手前（depth降順）で返す。

    sx/sy はQt座標（右が+、下が+）での軸の射影で、長さは1以下（画面に垂直な軸ほど短い）。
    depth>0 は画面の奥へ向かう軸。コンパスは軸の「向き」だけを見せるので正射影でよい。
    """
    right, up, forward = camera_basis(azimuth, elevation)
    axes = []
    for name, e in (('x', (1.0, 0.0, 0.0)), ('y', (0.0, 1.0, 0.0)), ('z', (0.0, 0.0, 1.0))):
        e = np.asarray(e)
        axes.append((name, float(e @ right), float(-(e @ up)), float(e @ forward)))
    axes.sort(key=lambda a: a[3], reverse=True)
    return axes


def _bbox_corners(lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    """bbox (lo, hi) の8隅を (8,3) で返す。"""
    corners = np.empty((8, 3), dtype=np.float64)
    for i in range(8):
        corners[i, 0] = hi[0] if i & 1 else lo[0]
        corners[i, 1] = hi[1] if i & 2 else lo[1]
        corners[i, 2] = hi[2] if i & 4 else lo[2]
    return corners


def fit_camera(
    bbox: tuple[np.ndarray, np.ndarray] | None,
    azimuth: float,
    elevation: float,
    fov: float,
    aspect: float,
    margin: float = FIT_MARGIN,
) -> tuple[np.ndarray, float | None] | None:
    """bbox を現在の向き(azimuth/elevation)のまま画角内に収める (center, distance) を返す。

    bbox が None なら None（何も表示されていない＝no-op）。
    bbox の全辺が0（点1つ）なら distance は None（呼び出し側が現在のカメラ距離を維持する）。
    aspect <= 0（view.size 初期化直前など）は 1.0 として扱う。
    """
    if bbox is None:
        return None

    lo = np.asarray(bbox[0], dtype=np.float64)
    hi = np.asarray(bbox[1], dtype=np.float64)
    center = (lo + hi) / 2.0

    extent = hi - lo
    if not np.any(extent > 0):
        return center, None  # 点1つ: 中心だけ合わせ、距離は呼び出し側が現在値を維持する

    if aspect <= 0:
        aspect = 1.0

    right, up, forward = camera_basis(azimuth, elevation)
    rel = _bbox_corners(lo, hi) - center

    h_up = float(np.max(np.abs(rel @ up)))
    h_right = float(np.max(np.abs(rel @ right)))
    h_fwd = float(np.max(np.abs(rel @ forward)))

    t = np.tan(np.radians(fov) / 2.0)
    d = margin * max(h_up / t, h_right / (t * aspect)) + h_fwd
    if d <= 0:
        return center, None

    return center, float(d)
