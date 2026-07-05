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
    """target_xyz からKD木を構築し、points[source_id] の各点がターゲットから threshold 以内か
    どうかの真偽値配列（points[source_id]と同じ長さ）を返す。target_xyzが空の場合は全てFalse。

    「threshold以下か」だけを返すため、厳密な最近傍距離は求めず以下で高速化している:
      1. Bounds事前枝刈り：ターゲットのbboxを threshold 分広げた箱の外にある点は、どのターゲット点
         からも threshold 以内になり得ないので問い合わせ前に False 確定（偽陰性なし）。
      2. distance_upper_bound=threshold：KD木が threshold 超の枝を刈って早期終了し、近傍なしの点には
         inf を返す（`dists <= threshold` が inf を自然に False にする）。
      3. workers=-1：クエリを全CPUコアで並列化。
    """
    result: dict[int, np.ndarray] = {}
    if len(target_xyz) == 0:
        for source_id, xyz in points.items():
            result[source_id] = np.zeros(len(xyz), dtype=bool)
        return result

    tree = cKDTree(target_xyz)
    lo = target_xyz.min(axis=0) - threshold  # Boundsを threshold 分拡張
    hi = target_xyz.max(axis=0) + threshold
    for source_id, xyz in points.items():
        if len(xyz) == 0:
            result[source_id] = np.zeros(0, dtype=bool)
            continue
        mask = np.zeros(len(xyz), dtype=bool)
        inbox = np.all((xyz >= lo) & (xyz <= hi), axis=1)  # (1) Bounds事前フィルタ
        cand = xyz[inbox]
        if len(cand) > 0:
            dists, _ = tree.query(
                cand, k=1, distance_upper_bound=threshold, workers=-1  # (2)(3)
            )
            mask[inbox] = dists <= threshold
        result[source_id] = mask
    return result
