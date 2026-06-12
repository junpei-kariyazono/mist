"""
tree_store.py
=============
点群データとクリップ状態の管理。

データ構造:
──────────────────────────────────────
sources : dict[str, np.ndarray]
    {"a.las": xyz_array(N,3), ...}

view_state:
    表示状態一式。clip_indices/tree_visible/source_visible を入力として
    visible_indices を導出する、という依存関係をひとまとめにしている。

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
    tree_visible    : dict[int, bool]
        tree_id -> 表示/非表示。個体ごとの表示トグル用。
    source_visible  : dict[str, bool]
        source名 -> 表示/非表示。ソースファイルごとの表示トグル用
        （未分類プールのみに影響し、個体の表示には連動しない）。

tree_ids : dict[str, np.ndarray]
    sources と同じ長さのint32配列。各点がどの個体に属するかを示す（0=未分類）。

tree_names : dict[int, str]
    tree_id -> 個体名。

source_colors : dict[str, list[float]]
    source名 -> RGB色（add_source時にPALETTE_COLORSから順番に割り当て）。
tree_colors : dict[int, list[float]]
    tree_id -> RGB色（create_tree時にPALETTE_COLORSから順番に割り当て）。


データ構造例:
──────────────────────────────────────
sources = {
    "a.las": np.array([[0.0, 0.0, 1.2],
                        [0.1, 0.0, 1.3],
                        [0.2, 0.1, 1.5]]),  # shape (3, 3)
    "b.las": np.array([[5.0, 5.0, 2.0],
                        [5.1, 5.0, 2.1]]),  # shape (2, 3)
}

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

    "tree_visible": {1: True},

    "source_visible": {"a.las": True},
}

tree_ids = {
    "a.las": np.array([0, 1, 1], dtype=np.int32),  # 2,3番目がtree_id=1の個体
    "b.las": np.array([0, 0], dtype=np.int32),
}

tree_names = {1: "tree_001"}


関数一覧：
──────────────────────────────────────
[公開メソッド：データ・表示状態の操作API（main.pyから呼ばれる）]
add_source             ：　ソースを追加（clip_indices/visible_indices/tree_idsを初期化）
set_source_visible     ：　ソースの表示/非表示を切り替え、visible_indicesを再計算
set_tree_visible       ：　個体の表示/非表示を切り替え、visible_indicesを再計算
clip_by_indices_exclude：　指定インデックスを非表示にする（Undo用スナップショットを記録）
undo_clip              ：　直前のクリップ状態に戻す
reset_clip             ：　全点を表示状態に戻す（clip_historyもクリア）
create_tree            ：　選択範囲を新しい個体として登録する（tree_ids/tree_names/view_state["tree_visible"]を更新）

[内部メソッド（_prefix、クラス内の各操作からのみ呼ばれる）]
_set_visibility_flag   ：　view_state["tree_visible"/"source_visible"]の1エントリを設定し、visible_indicesを再計算する
_set_clip_indices      ：　view_state["clip_indices"]を置き換え、visible_indicesを再計算する
_update_visible_indices：　clip_indices を view_state["source_visible"]/view_state["tree_visible"]/tree_ids で絞り込み、visible_indices を再計算する
"""

from __future__ import annotations
from collections import deque
import numpy as np


PALETTE_COLORS: list[list[float]] = [
    [0.31, 0.76, 0.97],  # 1 cyan-blue   #4fc3f7
    [0.65, 0.84, 0.23],  # 2 lime        #a5d63b
    [1.00, 0.55, 0.26],  # 3 orange      #ff8c42
    [0.96, 0.45, 0.71],  # 4 hot pink    #f472b6
    [0.99, 0.88, 0.28],  # 5 yellow      #fde047
    [0.65, 0.55, 0.98],  # 6 violet      #a78bfa
    [0.18, 0.83, 0.75],  # 7 teal        #2dd4bf
    [0.97, 0.44, 0.44],  # 8 red         #f87171
    [0.20, 0.83, 0.60],  # 9 spring      #34d399
    [0.98, 0.57, 0.24],  # 10 amber      #fb923c
]


class TreeStore:

    def __init__(self):
        self.sources: dict[str, np.ndarray] = {}
        self.tree_ids: dict[str, np.ndarray] = {}    # 各点の所属個体ID（0=未分類）
        self.tree_names: dict[int, str] = {}         # tree_id -> 個体名
        self.source_colors: dict[str, list[float]] = {}  # source名 -> RGB色
        self.tree_colors: dict[int, list[float]] = {}    # tree_id -> RGB色

        self.view_state: dict = {
            "visible_indices": {},  # clip_indices, tree_visible, source_visibleの統合結果（都度更新される）
            "clip_indices": {},
            "clip_history": deque(maxlen=20),
            "tree_visible": {},      # tree_id -> 表示/非表示
            "source_visible": {},    # source名 -> 表示/非表示
        }

    # ──────────────────────────────────────
    # ソース管理
    # ──────────────────────────────────────

    def add_source(self, name: str, xyz: np.ndarray):
        self.sources[name] = xyz.astype(np.float64)
        self.tree_ids[name] = np.zeros(len(xyz), dtype=np.int32)
        self.source_colors[name] = list(PALETTE_COLORS[len(self.source_colors) % len(PALETTE_COLORS)])
        self.view_state["source_visible"][name] = True
        self.view_state["clip_indices"][name] = np.arange(len(xyz), dtype=np.int32)
        self._update_visible_indices()

    def set_source_visible(self, name: str, visible: bool):
        self._set_visibility_flag("source_visible", name, visible)

    def set_tree_visible(self, tree_id: int, visible: bool):
        self._set_visibility_flag("tree_visible", tree_id, visible)

    # ──────────────────────────────────────
    # 表示状態の再計算
    # ──────────────────────────────────────

    def _set_visibility_flag(self, category: str, key, visible: bool):
        """view_state[category][key] = visible を設定し、visible_indices を再計算する。
        category は "tree_visible" または "source_visible"。
        この関数を経由しない直接書き込みは禁止（visible_indicesとの不整合を防ぐ）。"""
        self.view_state[category][key] = visible
        self._update_visible_indices()

    def _set_clip_indices(self, new_clip_indices: dict[str, np.ndarray]):
        """view_state["clip_indices"] を新しい辞書で置き換え、visible_indices を再計算する。
        この関数を経由しない直接書き込みは禁止（visible_indicesとの不整合を防ぐ）。"""
        self.view_state["clip_indices"] = new_clip_indices
        self._update_visible_indices()

    def _update_visible_indices(self):
        """clip_indices を view_state["source_visible"] / view_state["tree_visible"] / tree_ids で
        絞り込み、visible_indices を再計算する。"""
        result = {}
        for name in self.sources:
            clip = self.view_state["clip_indices"].get(name)
            if clip is None or len(clip) == 0:
                continue
            ids = self.tree_ids[name][clip]
            mask = np.zeros(len(clip), dtype=bool)
            if self.view_state["source_visible"].get(name, True):
                mask |= (ids == 0)
            for tree_id in self.tree_names:
                if self.view_state["tree_visible"].get(tree_id, True):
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

        new_clip = dict(self.view_state["clip_indices"])
        for name, ex_indices in excluded.items():
            if name in new_clip:
                new_clip[name] = np.setdiff1d(new_clip[name], ex_indices).astype(np.int32)
        self._set_clip_indices(new_clip)

    def undo_clip(self) -> bool:
        """1つ前の状態に戻す。戻れたらTrue。"""
        if not self.view_state["clip_history"]:
            return False
        self._set_clip_indices(self.view_state["clip_history"].pop())
        return True

    def reset_clip(self):
        """全点を表示に戻す。"""
        self.view_state["clip_history"].clear()
        new_clip = {name: np.arange(len(self.sources[name]), dtype=np.int32) for name in self.sources}
        self._set_clip_indices(new_clip)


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
        self.tree_colors[tree_id] = list(PALETTE_COLORS[(tree_id - 1) % len(PALETTE_COLORS)])
        self.view_state["tree_visible"][tree_id] = True
        for src, idx in selected.items():
            if len(idx) > 0:
                self.tree_ids[src][idx] = tree_id
        self.view_state["clip_history"].clear()
        self._update_visible_indices()
