"""
distance.py
===========
ターゲットSourceと他のSourceとの最近傍点間距離（2点群の最も近い接近距離）を計算する。

関数一覧：
──────────────────────────────────────
nearest_neighbor_min_distances：　ターゲットの生データ全点と、他の各Sourceの生データ全点との
                                   最小距離を計算する
classify_by_distance：　ターゲット点群からのしきい値以内/以外で、他の各点群の点を分類する
"""

from __future__ import annotations

from typing import Callable

import numpy as np
from scipy.spatial import cKDTree


def nearest_neighbor_min_distances(
    target_xyz: np.ndarray,
    others: dict[int, np.ndarray],
    on_progress: Callable[[int, int, int], None] | None = None,
) -> dict[int, float]:
    """target_xyz と others[source_id] の各点群との最近傍点間の最小距離を計算する。

    target_xyz からKD木を一度だけ構築し、others の各Sourceの全点を問い合わせて
    最小距離を求める。点数が0のSourceは結果から除外する。on_progress が渡された場合、
    各Sourceの処理を開始する前に on_progress(done, total, source_id) を呼ぶ（進捗ダイアログ
    の更新は呼び出し側の責務とし、本モジュールはPyQtに依存しない）。
    """
    if len(target_xyz) == 0:
        return {}
    tree = cKDTree(target_xyz)
    result: dict[int, float] = {}
    total = len(others)
    for i, (source_id, xyz) in enumerate(others.items()):
        if on_progress is not None:
            on_progress(i, total, source_id)
        if len(xyz) == 0:
            continue
        dists, _ = tree.query(xyz, k=1)
        result[source_id] = float(dists.min())
    return result


def classify_by_distance(
    target_xyz: np.ndarray,
    points: dict[int, np.ndarray],
    threshold: float,
) -> dict[int, np.ndarray]:
    """target_xyz からKD木を構築し、points[source_id] の各点との最近傍距離を求め、
    threshold以下かどうかの真偽値配列（points[source_id]と同じ長さ）を返す。
    target_xyzが空の場合は全てFalseを返す。
    """
    tree = cKDTree(target_xyz) if len(target_xyz) > 0 else None
    result: dict[int, np.ndarray] = {}
    for source_id, xyz in points.items():
        if len(xyz) == 0:
            result[source_id] = np.zeros(0, dtype=bool)
        elif tree is None:
            result[source_id] = np.zeros(len(xyz), dtype=bool)
        else:
            dists, _ = tree.query(xyz, k=1)
            result[source_id] = dists <= threshold
    return result
