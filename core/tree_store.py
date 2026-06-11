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
        visible_indices : dict[str, np.ndarray]  現在表示中の点インデックス
        clip_history    : deque(maxlen=20)        クリップ前の visible_indices を
                                                    積んだスタック（Undo用）

        例:
            view_state = {
                "visible_indices": {
                    "a.las": np.array([0, 2], dtype=np.int32),  # 1番目の点は非表示
                    "b.las": np.array([0, 1], dtype=np.int32),
                },
                # clip_history の各要素は「クリップ実行前」の visible_indices の
                # スナップショット（辞書）。undo_clip() は末尾を pop して
                # visible_indices に丸ごと戻す。
                "clip_history": deque([
                    {"a.las": np.array([0, 1, 2], dtype=np.int32),
                     "b.las": np.array([0, 1], dtype=np.int32)},
                     {...},
                     ...
                ], maxlen=20),
            }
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

    def clip_by_indices(self, selected: dict[str, np.ndarray]):
        """選択されたインデックスだけを表示する。現状をHistoryに保存してから適用。"""
        snapshot = {k: v.copy() for k, v in self.view_state["visible_indices"].items()}
        self.view_state["clip_history"].append(snapshot)

        new_visible = {}
        for name, indices in self.view_state["visible_indices"].items():
            if name in selected:
                # 現在表示中のインデックスと選択インデックスの積集合
                new_visible[name] = np.intersect1d(
                    indices, selected[name]
                ).astype(np.int32)
            else:
                new_visible[name] = np.array([], dtype=np.int32)

        self.view_state["visible_indices"] = new_visible

    def clip_by_indices_exclude(self, excluded: dict[str, np.ndarray]):
        """指定インデックスを非表示にする（選択範囲を除外）。"""
        snapshot = {k: v.copy() for k, v in self.view_state["visible_indices"].items()}
        self.view_state["clip_history"].append(snapshot)

        for name, ex_indices in excluded.items():
            if name in self.view_state["visible_indices"]:
                self.view_state["visible_indices"][name] = np.setdiff1d(
                    self.view_state["visible_indices"][name], ex_indices
                ).astype(np.int32)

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