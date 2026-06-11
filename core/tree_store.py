"""
tree_store.py
=============
点群データとクリップ状態の管理。

データ構造:
    sources : dict[str, np.ndarray]
        {"a.las": xyz_array(N,3), ...}

        例:
            sources = {
                "a.las": np.array([[0.0, 0.0, 1.2],
                                    [0.1, 0.0, 1.3],
                                    [0.2, 0.1, 1.5]]),  # shape (3, 3)
                "b.las": np.array([[5.0, 5.0, 2.0],
                                    [5.1, 5.0, 2.1]]),  # shape (2, 3)
            }

    view_state:
        visible_indices : dict[str, np.ndarray]
            手動で非表示にしていない点のインデックス（未分類/個体所属を問わず全点が対象）。
            実際に選択・表示される点は get_selectable_indices() で
            source_visible / tree_visible / tree_ids によってさらに絞り込まれる。
        clip_history    : deque(maxlen=20)        クリップ前の visible_indices を
                                                    積んだスタック（Undo用）

        例:
            view_state = {
                "visible_indices": {
                    "a.las": np.array([0, 2], dtype=np.int32),  # 1番目の点は非表示
                    "b.las": np.array([0, 1], dtype=np.int32),
                },

                "clip_history": deque([
                    {"a.las": np.array([0, 1, 2], dtype=np.int32),
                     "b.las": np.array([0, 1], dtype=np.int32)},
                    {...},
                     ...
                ], maxlen=20),
            }

    tree_ids : dict[str, np.ndarray]
        sources と同じ長さのint32配列。各点がどの個体に属するかを示す（0=未分類）。

        例:
            tree_ids = {
                "a.las": np.array([0, 1, 1], dtype=np.int32),  # 2,3番目がtree_id=1の個体
                "b.las": np.array([0, 0], dtype=np.int32),
            }

    tree_names : dict[int, str]
        tree_id -> 個体名。

        例:
            tree_names = {1: "tree_001"}

    tree_visible : dict[int, bool]
        tree_id -> 表示/非表示。個体ごとの表示トグル用。

        例:
            tree_visible = {1: True}

    source_visible : dict[str, bool]
        source名 -> 表示/非表示。ソースファイルごとの表示トグル用
        （未分類プールのみに影響し、個体の表示には連動しない）。

        例:
            source_visible = {"a.las": True}
"""

from __future__ import annotations
from collections import deque
import numpy as np


class TreeStore:

    def __init__(self):
        self.sources: dict[str, np.ndarray] = {}
        self.tree_ids: dict[str, np.ndarray] = {}    # 各点の所属個体ID（0=未分類）
        self.tree_names: dict[int, str] = {}         # tree_id -> 個体名
        self.tree_visible: dict[int, bool] = {}      # tree_id -> 表示/非表示
        self.source_visible: dict[str, bool] = {}    # source名 -> 表示/非表示

        self.view_state: dict = {
            "visible_indices": {},
            "clip_history": deque(maxlen=20),
        }

    # ──────────────────────────────────────
    # ソース管理
    # ──────────────────────────────────────

    def add_source(self, name: str, xyz: np.ndarray):
        self.sources[name] = xyz.astype(np.float64)
        self.tree_ids[name] = np.zeros(len(xyz), dtype=np.int32)
        self.source_visible[name] = True
        self.view_state["visible_indices"][name] = np.arange(len(xyz), dtype=np.int32)

    def get_selectable_indices(self) -> dict[str, np.ndarray]:
        """現在選択可能（=表示中）な点のインデックスをソースごとに返す。

        visible_indices（手動非表示でない点）のうち、未分類なら source_visible、
        個体所属なら tree_visible を満たすものだけを残す。
        """
        result = {}
        for name in self.sources:
            vis = self.view_state["visible_indices"].get(name)
            if vis is None or len(vis) == 0:
                continue
            ids = self.tree_ids[name][vis]
            mask = np.zeros(len(vis), dtype=bool)
            if self.source_visible.get(name, True):
                mask |= (ids == 0)
            for tree_id in self.tree_names:
                if self.tree_visible.get(tree_id, True):
                    mask |= (ids == tree_id)
            if mask.any():
                result[name] = vis[mask].astype(np.int32)
        return result

    def count_unclassified(self) -> int:
        """非表示にしていない未分類点の総数を返す。"""
        total = 0
        for name, vis in self.view_state["visible_indices"].items():
            if len(vis) == 0:
                continue
            total += int(np.sum(self.tree_ids[name][vis] == 0))
        return total

    # ──────────────────────────────────────
    # クリップ操作
    # ──────────────────────────────────────

    def clip_by_indices_exclude(self, excluded: dict[str, np.ndarray]):
        """指定インデックスを非表示にする（選択範囲を除外）。"""
        snapshot = {k: v.copy() for k, v in self.view_state["visible_indices"].items()}
        self.view_state["clip_history"].append(snapshot)

        for name, ex_indices in excluded.items():
            if name in self.view_state["visible_indices"]:
                self.view_state["visible_indices"][name] = np.setdiff1d(
                    self.view_state["visible_indices"][name], ex_indices
                ).astype(np.int32)

    # ──────────────────────────────────────
    # 個体（tree）管理
    # ──────────────────────────────────────

    def create_tree(self, name: str, selected: dict[str, np.ndarray]):
        """選択範囲を個体として登録する。

        visible_indices（手動非表示の管理）は変更しない。tree_ids の更新により
        get_selectable_indices が未分類/個体プールを自動的に再分類する。
        個体作成より前のクリップ状態へはUndoできなくなる（シンプルさのため）。
        """
        tree_id = len(self.tree_names) + 1
        self.tree_names[tree_id] = name
        self.tree_visible[tree_id] = True
        for src, idx in selected.items():
            if len(idx) > 0:
                self.tree_ids[src][idx] = tree_id
        self.view_state["clip_history"].clear()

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