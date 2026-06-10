"""
tree_store.py
=============
点群データとクリップ状態の管理。

データ構造:
    ui : dict[str, np.ndarray]
        {"a.las": xyz_array(N,3), ...}

    view_state:
        visible_indices : dict[str, np.ndarray]  現在表示中の点インデックス
        clip_history    : deque(maxlen=20)        クリップ履歴（Undo用）
"""

from __future__ import annotations
from collections import deque
import numpy as np


class TreeStore:

    def __init__(self):
        self.sources: dict[str, np.ndarray] = {}

        self.view_state: dict = {
            "visible_indices": {},
            "clip_history": deque(maxlen=20),
        }

    # ──────────────────────────────────────
    # ソース管理
    # ──────────────────────────────────────

    def add_source(self, name: str, xyz: np.ndarray):
        self.sources[name] = xyz.astype(np.float64)
        self.view_state["visible_indices"][name] = np.arange(len(xyz), dtype=np.int32)

    def get_visible_xyz(self) -> dict[str, np.ndarray]:
        """現在表示中の点座標を返す"""
        result = {}
        for name, indices in self.view_state["visible_indices"].items():
            if len(indices) > 0:
                result[name] = self.sources[name][indices]
        return result

    # ──────────────────────────────────────
    # クリップ操作
    # ──────────────────────────────────────

    def clip_by_polygon(self, polygon_xy: np.ndarray):
        """ポリゴン内の点だけを表示する。現状をHistoryに保存してから適用。"""
        # 現状を保存
        snapshot = {k: v.copy() for k, v in self.view_state["visible_indices"].items()}
        self.view_state["clip_history"].append(snapshot)

        new_visible = {}
        for name, indices in self.view_state["visible_indices"].items():
            if len(indices) == 0:
                new_visible[name] = indices
                continue
            xyz = self.sources[name][indices]
            inside = _points_in_polygon(xyz[:, :2], polygon_xy)
            new_visible[name] = indices[inside].astype(np.int32)

        self.view_state["visible_indices"] = new_visible

    def undo_clip(self) -> bool:
        """1つ前の状態に戻す。戻れたらTrue。"""
        if not self.view_state["clip_history"]:
            return False
        self.view_state["visible_indices"] = self.view_state["clip_history"].pop()
        return True

    def reset_clip(self):
        """全点を表示に戻す。"""
        self.view_state["clip_history"].clear()
        for name in self.sources:
            n = len(self.sources[name])
            self.view_state["visible_indices"][name] = np.arange(n, dtype=np.int32)


# ──────────────────────────────────────
# ユーティリティ
# ──────────────────────────────────────

def _points_in_polygon(points_xy: np.ndarray, polygon_xy: np.ndarray) -> np.ndarray:
    """Ray casting法でポリゴン内の点を判定。戻り値: bool配列 shape (N,)"""
    n = len(points_xy)
    inside = np.zeros(n, dtype=bool)
    px, py = points_xy[:, 0], points_xy[:, 1]

    verts = polygon_xy
    j = len(verts) - 1
    for i in range(len(verts)):
        xi, yi = verts[i]
        xj, yj = verts[j]
        cond1 = (yi > py) != (yj > py)
        x_intersect = (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi
        cond2 = px < x_intersect
        inside ^= cond1 & cond2
        j = i

    return inside