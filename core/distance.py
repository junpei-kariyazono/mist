"""
distance.py
===========
ターゲットSourceと他のSourceとの最近傍点間距離（2点群の最も近い接近距離）を計算する。

関数一覧：
──────────────────────────────────────
unclassified_downsampled：　未分類点(assignments==0)のみを抽出し、間引きして返す
                             （距離計算対象を絞り込み高速化するための前処理）
nearest_neighbor_min_distances：　target_xyz と others[source_id] の各点群との最近傍点間の
                                   最小距離を計算する（渡された点群をそのまま使う）
"""

from __future__ import annotations

from typing import Callable

import numpy as np
from scipy.spatial import cKDTree

DOWNSAMPLE_STEP = 10  # 間引きストライド（10 ≒ 約10%を計算対象にする）


def unclassified_downsampled(xyz: np.ndarray, assignments: np.ndarray,
                              step: int = DOWNSAMPLE_STEP) -> np.ndarray:
    """未分類点(assignments==0)のみを抽出し、step間引きして返す（距離計算の高速化用）。"""
    filtered = xyz[assignments == 0]
    return filtered[::step] if step > 1 else filtered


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
