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
        clip_indices    : dict[str, np.ndarray]
            手動で非表示にしていない点のインデックス（未分類/個体所属を問わず全点が対象）。
            ポリゴンクリップのUndo/リセットはこの集合を直接操作する。
        visible_indices : dict[str, np.ndarray]
            実際に表示・選択可能な点のインデックス。clip_indices を
            source_visible / tree_visible / tree_ids でさらに絞り込んだ結果で、
            _update_visible_indices() により書き込み時に再計算・キャッシュされる。
            ビュー側はこれを読むだけでよい。
        clip_history    : deque(maxlen=20)        クリップ前の clip_indices を
                                                    積んだスタック（Undo用）

        例:
            view_state = {
                "clip_indices": {
                    "a.las": np.array([0, 2], dtype=np.int32),  # 1番目の点は非表示
                    "b.las": np.array([0, 1], dtype=np.int32),
                },
                "visible_indices": {
                    "a.las": np.array([0, 2], dtype=np.int32),
                    "b.las": np.array([0], dtype=np.int32),  # b.lasは非表示中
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


関数一覧：

[公開メソッド：データ・表示状態の操作API（main.pyから呼ばれる）]
add_source             ：　ソースを追加（clip_indices/visible_indices/tree_idsを初期化）
set_source_visible     ：　ソースの表示/非表示を切り替え、visible_indicesを再計算
set_tree_visible       ：　個体の表示/非表示を切り替え、visible_indicesを再計算
clip_by_indices_exclude：　指定インデックスを非表示にする（Undo用スナップショットを記録）
undo_clip              ：　直前のクリップ状態に戻す
reset_clip             ：　全点を表示状態に戻す（clip_historyもクリア）
create_tree            ：　選択範囲を新しい個体として登録する（tree_ids/tree_names/tree_visibleを更新）

[内部メソッド（_prefix、クラス内の各操作からのみ呼ばれる）]
_update_visible_indices：　clip_indices を source_visible/tree_visible/tree_ids で絞り込み、visible_indices を再計算する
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
            "clip_indices": {},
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
        self.view_state["clip_indices"][name] = np.arange(len(xyz), dtype=np.int32)
        self._update_visible_indices()

    def set_source_visible(self, name: str, visible: bool):
        self.source_visible[name] = visible
        self._update_visible_indices()

    def set_tree_visible(self, tree_id: int, visible: bool):
        self.tree_visible[tree_id] = visible
        self._update_visible_indices()

    # ──────────────────────────────────────
    # 表示状態の再計算
    # ──────────────────────────────────────

    def _update_visible_indices(self):
        """clip_indices を source_visible / tree_visible / tree_ids で絞り込み、
        visible_indices を再計算する。"""
        result = {}
        for name in self.sources:
            clip = self.view_state["clip_indices"].get(name)
            if clip is None or len(clip) == 0:
                continue
            ids = self.tree_ids[name][clip]
            mask = np.zeros(len(clip), dtype=bool)
            if self.source_visible.get(name, True):
                mask |= (ids == 0)
            for tree_id in self.tree_names:
                if self.tree_visible.get(tree_id, True):
                    mask |= (ids == tree_id)
            if mask.any():
                result[name] = clip[mask].astype(np.int32)
        self.view_state["visible_indices"] = result

    # ──────────────────────────────────────
    # クリップ操作
    # ──────────────────────────────────────

    def clip_by_indices_exclude(self, excluded: dict[str, np.ndarray]):
        """指定インデックスを非表示にする（選択範囲を除外）。"""
        snapshot = {k: v.copy() for k, v in self.view_state["clip_indices"].items()}
        self.view_state["clip_history"].append(snapshot)

        for name, ex_indices in excluded.items():
            if name in self.view_state["clip_indices"]:
                self.view_state["clip_indices"][name] = np.setdiff1d(
                    self.view_state["clip_indices"][name], ex_indices
                ).astype(np.int32)

        self._update_visible_indices()

    def undo_clip(self) -> bool:
        """1つ前の状態に戻す。戻れたらTrue。"""
        if not self.view_state["clip_history"]:
            return False
        self.view_state["clip_indices"] = self.view_state["clip_history"].pop()
        self._update_visible_indices()
        return True

    def reset_clip(self):
        """全点を表示に戻す。"""
        self.view_state["clip_history"].clear()
        for name in self.sources:
            n = len(self.sources[name])
            self.view_state["clip_indices"][name] = np.arange(n, dtype=np.int32)
        self._update_visible_indices()


    # ──────────────────────────────────────
    # 個体（tree）管理
    # ──────────────────────────────────────

    def create_tree(self, name: str, selected: dict[str, np.ndarray]):
        """選択範囲を個体として登録する。

        clip_indices（手動非表示の管理）は変更しない。tree_ids の更新により
        _update_visible_indices が未分類/個体プールを自動的に再分類する。
        個体作成より前のクリップ状態へはUndoできなくなる（シンプルさのため）。
        """
        tree_id = len(self.tree_names) + 1
        self.tree_names[tree_id] = name
        self.tree_visible[tree_id] = True
        for src, idx in selected.items():
            if len(idx) > 0:
                self.tree_ids[src][idx] = tree_id
        self.view_state["clip_history"].clear()
        self._update_visible_indices()
