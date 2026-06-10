"""
tree_store.py
=============
MISTのコアデータ管理モジュール。

データ構造:
    sources : dict[str, np.ndarray]
        {"a.las": xyz_array(N,3), "b.las": xyz_array(M,3), ...}
        元点群。インポート後は変更しない。

    trees : dict[str, dict[str, np.ndarray]]
        {"tree_001": {"a.las": indices, "b.las": indices}, ...}
        個体ごとに、ソースファイル名→インデックス配列。

    view_state : dict
        表示状態。メモリのみ・保存不要。
        - visible_indices : dict[str, np.ndarray]  現在表示中の点
        - z_filter        : [float, float]         高さフィルター
        - clip_history    : deque(maxlen=10)        クリップ履歴
        - locked_trees    : set[str]                ロック済み個体
"""

from __future__ import annotations
from collections import deque
from typing import Optional
import numpy as np


class TreeStore:

    def __init__(self):
        # 素材（元点群・不変）
        self.sources: dict[str, np.ndarray] = {}

        # 個体定義（手動で作る）
        self.trees: dict[str, dict[str, np.ndarray]] = {}

        # 表示状態（メモリのみ）
        self.view_state: dict = {
            "visible_indices": {},      # {source_name: np.ndarray}
            "z_filter": None,           # [z_lo, z_hi] or None
            "clip_history": deque(maxlen=10),
            "locked_trees": set(),
        }

    # ══════════════════════════════════════════
    # ソース管理
    # ══════════════════════════════════════════

    def add_source(self, name: str, xyz: np.ndarray):
        """ソースファイルを追加する。xyz: shape (N, 3)"""
        self.sources[name] = xyz.astype(np.float64)
        # 初期表示：全点を表示
        self.view_state["visible_indices"][name] = np.arange(len(xyz), dtype=np.int32)

    def get_source_xyz(self, name: str) -> np.ndarray:
        """ソースの全点座標を返す"""
        return self.sources[name]

    # ══════════════════════════════════════════
    # 個体管理
    # ══════════════════════════════════════════

    def create_tree(self, tree_id: str):
        """新規個体を作成（空っぽ）"""
        if tree_id in self.trees:
            raise ValueError(f"tree_id '{tree_id}' already exists")
        self.trees[tree_id] = {}

    def add_points(self, tree_id: str, source_name: str, indices: np.ndarray):
        """点を個体に追加する"""
        if tree_id not in self.trees:
            raise KeyError(f"tree '{tree_id}' not found")
        if source_name not in self.sources:
            raise KeyError(f"source '{source_name}' not found")

        indices = np.asarray(indices, dtype=np.int32)

        if source_name not in self.trees[tree_id]:
            self.trees[tree_id][source_name] = indices
        else:
            # 重複を除いて追加
            existing = self.trees[tree_id][source_name]
            merged = np.union1d(existing, indices).astype(np.int32)
            self.trees[tree_id][source_name] = merged

    def remove_points(self, tree_id: str, source_name: str, indices: np.ndarray):
        """点を個体から削除する"""
        if tree_id not in self.trees:
            raise KeyError(f"tree '{tree_id}' not found")
        if source_name not in self.trees[tree_id]:
            return  # そもそもなければ何もしない

        indices = np.asarray(indices, dtype=np.int32)
        existing = self.trees[tree_id][source_name]
        remaining = np.setdiff1d(existing, indices).astype(np.int32)

        if len(remaining) == 0:
            del self.trees[tree_id][source_name]
        else:
            self.trees[tree_id][source_name] = remaining

    def move_points(self, from_tree: str, to_tree: str,
                    source_name: str, indices: np.ndarray):
        """点をfrom_treeからto_treeに移動する"""
        if from_tree in self.view_state["locked_trees"]:
            raise PermissionError(f"tree '{from_tree}' is locked")
        if to_tree in self.view_state["locked_trees"]:
            raise PermissionError(f"tree '{to_tree}' is locked")

        self.remove_points(from_tree, source_name, indices)
        self.add_points(to_tree, source_name, indices)

    def get_tree_xyz(self, tree_id: str) -> np.ndarray:
        """個体の全点座標を返す（表示・エクスポート用）"""
        if tree_id not in self.trees:
            raise KeyError(f"tree '{tree_id}' not found")

        parts = []
        for source_name, indices in self.trees[tree_id].items():
            if len(indices) == 0:
                continue
            xyz = self.sources[source_name][indices]
            parts.append(xyz)

        if not parts:
            return np.empty((0, 3), dtype=np.float64)
        return np.vstack(parts)

    def list_trees(self) -> list[str]:
        """個体IDの一覧を返す"""
        return list(self.trees.keys())

    def get_tree_point_count(self, tree_id: str) -> int:
        """個体の総点数を返す"""
        if tree_id not in self.trees:
            return 0
        return sum(len(v) for v in self.trees[tree_id].values())

    # ══════════════════════════════════════════
    # 表示状態管理
    # ══════════════════════════════════════════

    def get_visible_xyz(self) -> dict[str, np.ndarray]:
        """現在表示中の点座標を返す {source_name: xyz}"""
        result = {}
        for name, indices in self.view_state["visible_indices"].items():
            if len(indices) == 0:
                continue
            xyz = self.sources[name][indices]
            # 高さフィルター適用
            zf = self.view_state["z_filter"]
            if zf is not None:
                mask = (xyz[:, 2] >= zf[0]) & (xyz[:, 2] <= zf[1])
                xyz = xyz[mask]
            result[name] = xyz
        return result

    def clip_by_polygon(self, polygon_xy: np.ndarray):
        """
        XY平面上のポリゴンで表示点をクリップする。
        ポリゴン外の点を非表示にする（履歴に保存）。
        polygon_xy: shape (K, 2)
        """
        # 現在のvisible_indicesを履歴に保存
        snapshot = {k: v.copy() for k, v in
                    self.view_state["visible_indices"].items()}
        self.view_state["clip_history"].append(snapshot)

        # ポリゴン内判定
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
        """1つ前のクリップ状態に戻す。戻れた場合True"""
        if not self.view_state["clip_history"]:
            return False
        self.view_state["visible_indices"] = self.view_state["clip_history"].pop()
        return True

    def reset_clip(self):
        """クリップをリセット、全点を表示に戻す"""
        self.view_state["clip_history"].clear()
        for name in self.sources:
            n = len(self.sources[name])
            self.view_state["visible_indices"][name] = np.arange(n, dtype=np.int32)

    def set_z_filter(self, z_lo: float, z_hi: float):
        """高さフィルターを設定する"""
        self.view_state["z_filter"] = [z_lo, z_hi]

    def clear_z_filter(self):
        """高さフィルターを解除する"""
        self.view_state["z_filter"] = None

    # ══════════════════════════════════════════
    # ロック管理
    # ══════════════════════════════════════════

    def lock_tree(self, tree_id: str):
        self.view_state["locked_trees"].add(tree_id)

    def unlock_tree(self, tree_id: str):
        self.view_state["locked_trees"].discard(tree_id)

    def is_locked(self, tree_id: str) -> bool:
        return tree_id in self.view_state["locked_trees"]


# ══════════════════════════════════════════
# ユーティリティ
# ══════════════════════════════════════════

def _points_in_polygon(points_xy: np.ndarray, polygon_xy: np.ndarray) -> np.ndarray:
    """
    Ray casting法でポリゴン内の点を判定する。
    points_xy : shape (N, 2)
    polygon_xy: shape (K, 2)
    戻り値: bool配列 shape (N,)
    """
    n = len(points_xy)
    inside = np.zeros(n, dtype=bool)
    px, py = points_xy[:, 0], points_xy[:, 1]

    verts = polygon_xy
    j = len(verts) - 1
    for i in range(len(verts)):
        xi, yi = verts[i]
        xj, yj = verts[j]
        # エッジが点のY範囲と交差するか
        cond1 = (yi > py) != (yj > py)
        # 交差X座標が点のXより右か
        x_intersect = (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi
        cond2 = px < x_intersect
        inside ^= cond1 & cond2
        j = i

    return inside