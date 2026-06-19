"""
tree_store.py
=============
点群データとクリップ状態の管理。

データ構造:
──────────────────────────────────────
sources : dict[int, np.ndarray]
    {1: xyz_array(N,3), ...}  source_id -> xyzデータ

source_names : dict[int, str]
    source_id -> ファイル名（例: "a.las"）。

tree_names : dict[int, str]
    tree_id -> 個体名。

tree_assignments : dict[int, np.ndarray]
    source_id -> sources と同じ長さのint32配列。各点がどの個体に属するかを示す（0=未分類）。

source_colors : dict[int, list[float]]
    source_id -> RGB色（add_source時にPALETTE_COLORSから順番に割り当て）。
    プロジェクト保存時にproject.jsonへ書き出され、apply_saved_colorsで復元される。

tree_colors : dict[int, list[float]]
    tree_id -> RGB色（create_tree時にPALETTE_COLORSから順番に割り当て）。
    プロジェクト保存時にproject.jsonへ書き出され、apply_saved_colorsで復元される。

view_state:
    表示状態一式。パイプライン順（一次出力 → その入力群 → 二次出力 → その追加入力）で定義する。

    visible_indices : dict[int, np.ndarray]          ★ 一次アウトプット
        実際に表示される点のインデックス。clip_indices を
        source_visible / tree_visible / height_range でさらに絞り込んだ結果で、
        _update_visible_indices() により書き込み時に再計算・キャッシュされる。
        ビュー側はこれを読むだけでよい。
    clip_indices    : dict[int, np.ndarray]            └─ feeds visible_indices
        手動で非表示にしていない点のインデックス（未分類/個体所属を問わず全点が対象）。
        source_id -> インデックス配列。
        ポリゴンクリップのUndo/リセットはこの集合を直接操作する。
    clip_history    : deque(maxlen=20)                 └─ feeds visible_indices (Undo用)
        クリップ前の clip_indices を積んだスタック（Undo用）。
    source_visible  : dict[int, bool]                  └─ feeds visible_indices
        source_id -> 表示/非表示。ソースファイルごとの表示トグル用
        （未分類プールのみに影響し、個体の表示には連動しない）。
    tree_visible    : dict[int, bool]                  └─ feeds visible_indices
        tree_id -> 表示/非表示。個体ごとの表示トグル用。
    height_range    : tuple[float, float] | None       └─ feeds visible_indices
        表示するZ座標の区間 [z_min, z_max]（両端含む）。Noneなら高さによる絞り込み無し。
        clip_indices/tree_visible/source_visibleとは独立した追加フィルタとして
        visible_indices にAND条件で適用される。
    selectable_indices : dict[int, np.ndarray]         ★ 二次アウトプット
        ポリゴン選択の対象にできる点のインデックス。visible_indices を
        source_locked / tree_locked でさらに絞り込んだ結果で、
        _update_visible_indices() により同時に再計算・キャッシュされる。
    source_locked   : dict[int, bool]                  └─ feeds selectable_indices
        source_id -> ロック中か。ロック中のソースの未分類点はselectable_indicesから
        除外される（source_visibleと同様、未分類プールのみに影響）。
    tree_locked     : dict[int, bool]                  └─ feeds selectable_indices
        tree_id -> ロック中か。ロック中の個体の点はselectable_indicesから除外される
        （表示は変わらず、ポリゴン選択の対象外になるだけ）。


データ構造例:
──────────────────────────────────────
sources = {
    1: np.array([[0.0, 0.0, 1.2],
                  [0.1, 0.0, 1.3],
                  [0.2, 0.1, 1.5]]),  # shape (3, 3)
    2: np.array([[5.0, 5.0, 2.0],
                  [5.1, 5.0, 2.1]]),  # shape (2, 3)
}

source_names = {1: "a.las", 2: "b.las"}

tree_names = {1: "tree_001"}

tree_assignments = {
    1: np.array([0, 1, 1], dtype=np.int32),  # 2,3番目がtree_id=1の個体
    2: np.array([0, 0], dtype=np.int32),
}

source_colors = {1: [0.31, 0.76, 0.97], 2: [0.65, 0.84, 0.23]}

tree_colors = {1: [1.00, 0.55, 0.26]}

view_state = {
    "visible_indices": {                          # ★ 一次アウトプット
        1: np.array([0, 2], dtype=np.int32),
        2: np.array([0], dtype=np.int32),  # source 2は非表示中
    },
    "clip_indices": {                             # └─ feeds visible
        1: np.array([0, 2], dtype=np.int32),  # 1番目の点は非表示
        2: np.array([0, 1], dtype=np.int32),
    },
    "clip_history": deque([                       # └─ feeds visible (Undo)
        {1: np.array([0, 1, 2], dtype=np.int32),
         2: np.array([0, 1], dtype=np.int32)},
        {...},
         ...
    ], maxlen=20),
    "source_visible": {1: True},                  # └─ feeds visible
    "tree_visible": {1: True},                    # └─ feeds visible
    "height_range": None,                         # └─ feeds visible
    "selectable_indices": {                       # ★ 二次アウトプット
        1: np.array([2], dtype=np.int32),  # 個体1がロック中のため0番目は選択不可
        2: np.array([0], dtype=np.int32),
    },
    "source_locked": {1: False, 2: False},        # └─ feeds selectable
    "tree_locked": {1: False},                    # └─ feeds selectable
}


関数一覧：
──────────────────────────────────────
[公開メソッド：データ・表示状態の操作API（main.pyから呼ばれる）]
add_source             ：　ソースを追加（source_id発行、clip_indices/visible_indices/tree_assignmentsを初期化）
set_source_visible     ：　ソースの表示/非表示を切り替え、visible_indicesを再計算
set_tree_visible       ：　個体の表示/非表示を切り替え、visible_indicesを再計算
set_source_locked      ：　ソースのロック状態を切り替え、selectable_indicesを再計算
set_tree_locked        ：　個体のロック状態を切り替え、selectable_indicesを再計算
set_height_range       ：　表示するZ座標の区間を設定（Noneで解除）し、visible_indicesを再計算
clip_by_indices_exclude：　指定インデックスを非表示にする（Undo用スナップショットを記録）
clip_by_indices_include：　指定インデックスのみを表示状態にする（Undo用スナップショットを記録）
undo_clip              ：　直前のクリップ状態に戻す
reset_clip             ：　全点を表示状態に戻す（clip_historyもクリア）
create_tree            ：　選択範囲を新しい個体として登録する（tree_assignments/tree_names/view_state["tree_visible"]を更新）
load_segmentation      ：　保存済みのtree_names/tree_assignmentsを復元する（プロジェクト読込用）
apply_saved_colors     ：　保存済みのsource_colors/tree_colorsで初期割り当てを上書きする（プロジェクト読込用）
set_source_color       ：　source_colors[source_id]を手動で変更する
set_tree_color         ：　tree_colors[tree_id]を手動で変更する
unclassified_percent   ：　各ソースの未分類点(tree_assignments==0)が占める割合(%)を返す

[内部メソッド（_prefix、クラス内の各操作からのみ呼ばれる）]
_set_view_flag         ：　view_state["tree_visible"/"source_visible"/"tree_locked"/"source_locked"]の1エントリを設定し、visible_indices/selectable_indicesを再計算する
_set_clip_indices      ：　view_state["clip_indices"]を置き換え、visible_indicesを再計算する
_update_visible_indices：　clip_indices を view_state["source_visible"]/view_state["tree_visible"]/tree_assignments/view_state["height_range"] で絞り込み visible_indices を再計算し、さらに view_state["source_locked"]/view_state["tree_locked"] で絞り込み selectable_indices を再計算する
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
        self.sources: dict[int, np.ndarray] = {}
        self.source_names: dict[int, str] = {}       # source_id -> ファイル名
        self.tree_assignments: dict[int, np.ndarray] = {}    # source_id -> 各点の所属個体ID（0=未分類）
        self.tree_names: dict[int, str] = {}         # tree_id -> 個体名
        self.source_colors: dict[int, list[float]] = {}  # source_id -> RGB色
        self.tree_colors: dict[int, list[float]] = {}    # tree_id -> RGB色

        self.view_state: dict = {
            "visible_indices": {},     # ★一次アウトプット: clip+visible flags+height から導出（都度更新）
            "clip_indices": {},        #   └─ feeds visible: 手動非表示でない点のインデックス
            "clip_history": deque(maxlen=20),  #   └─ clip_indices の Undo 履歴
            "source_visible": {},     #   └─ feeds visible: source_id -> 表示/非表示
            "tree_visible": {},       #   └─ feeds visible: tree_id -> 表示/非表示
            "height_range": None,     #   └─ feeds visible: (z_min, z_max) | None
            "selectable_indices": {},  # ★二次アウトプット: visible_indices + lock flags から導出（都度更新）
            "source_locked": {},      #   └─ feeds selectable: source_id -> ロック中か
            "tree_locked": {},        #   └─ feeds selectable: tree_id -> ロック中か
        }

    # ──────────────────────────────────────
    # ソース管理
    # ──────────────────────────────────────

    def add_source(self, name: str, xyz: np.ndarray) -> int:
        source_id = len(self.source_names) + 1
        self.source_names[source_id] = name
        self.sources[source_id] = xyz.astype(np.float64)
        self.tree_assignments[source_id] = np.zeros(len(xyz), dtype=np.int32)
        self.source_colors[source_id] = list(PALETTE_COLORS[(source_id - 1) % len(PALETTE_COLORS)])
        self.view_state["source_visible"][source_id] = True
        self.view_state["source_locked"][source_id] = False
        self.view_state["clip_indices"][source_id] = np.arange(len(xyz), dtype=np.int32)
        self._update_visible_indices()
        return source_id

    def set_source_visible(self, source_id: int, visible: bool):
        self._set_view_flag("source_visible", source_id, visible)

    def set_tree_visible(self, tree_id: int, visible: bool):
        self._set_view_flag("tree_visible", tree_id, visible)

    def set_source_locked(self, source_id: int, locked: bool):
        self._set_view_flag("source_locked", source_id, locked)

    def set_tree_locked(self, tree_id: int, locked: bool):
        self._set_view_flag("tree_locked", tree_id, locked)

    def set_height_range(self, height_range: tuple[float, float] | None):
        """表示するZ座標の区間 [z_min, z_max] を設定する。Noneで解除。"""
        self.view_state["height_range"] = height_range
        self._update_visible_indices()

    # ──────────────────────────────────────
    # 表示状態の再計算
    # ──────────────────────────────────────

    def _set_view_flag(self, category: str, key, value: bool):
        """view_state[category][key] = value を設定し、visible_indices/selectable_indices を再計算する。
        category は "tree_visible"/"source_visible"/"tree_locked"/"source_locked" のいずれか。
        この関数を経由しない直接書き込みは禁止（visible_indices/selectable_indicesとの不整合を防ぐ）。"""
        self.view_state[category][key] = value
        self._update_visible_indices()

    def _set_clip_indices(self, new_clip_indices: dict[int, np.ndarray]):
        """view_state["clip_indices"] を新しい辞書で置き換え、visible_indices を再計算する。
        この関数を経由しない直接書き込みは禁止（visible_indicesとの不整合を防ぐ）。"""
        self.view_state["clip_indices"] = new_clip_indices
        self._update_visible_indices()

    def _update_visible_indices(self):
        """clip_indices を view_state["source_visible"] / view_state["tree_visible"] / tree_assignments /
        view_state["height_range"] で絞り込み、visible_indices を再計算する。さらに
        view_state["source_locked"] / view_state["tree_locked"] で絞り込み、selectable_indices を再計算する。"""
        height_range = self.view_state.get("height_range")
        result = {}
        selectable = {}
        for source_id in self.sources:
            clip = self.view_state["clip_indices"].get(source_id)
            if clip is None or len(clip) == 0:
                continue
            ids = self.tree_assignments[source_id][clip]
            mask = np.zeros(len(clip), dtype=bool)
            if self.view_state["source_visible"].get(source_id, True):
                mask |= (ids == 0)
            for tree_id in self.tree_names:
                if self.view_state["tree_visible"].get(tree_id, True):
                    mask |= (ids == tree_id)
            if height_range is not None:
                z = self.sources[source_id][clip, 2]
                mask &= (z >= height_range[0]) & (z <= height_range[1])
            if mask.any():
                result[source_id] = clip[mask].astype(np.int32)

                lock_mask = mask.copy()
                if self.view_state["source_locked"].get(source_id, False):
                    lock_mask &= (ids != 0)
                for tree_id in self.tree_names:
                    if self.view_state["tree_locked"].get(tree_id, False):
                        lock_mask &= (ids != tree_id)
                if lock_mask.any():
                    selectable[source_id] = clip[lock_mask].astype(np.int32)
        self.view_state["visible_indices"] = result
        self.view_state["selectable_indices"] = selectable

    # ──────────────────────────────────────
    # クリップ操作
    # ──────────────────────────────────────

    def clip_by_indices_exclude(self, excluded: dict[int, np.ndarray]):
        """指定インデックスを非表示にする（選択範囲を除外）。"""
        snapshot = {k: v.copy() for k, v in self.view_state["clip_indices"].items()}
        self.view_state["clip_history"].append(snapshot)

        new_clip = dict(self.view_state["clip_indices"])
        for source_id, ex_indices in excluded.items():
            if source_id in new_clip:
                new_clip[source_id] = np.setdiff1d(new_clip[source_id], ex_indices).astype(np.int32)
        self._set_clip_indices(new_clip)

    def clip_by_indices_include(self, included: dict[int, np.ndarray]):
        """指定インデックスのみを表示状態にする（選択範囲外を非表示）。"""
        snapshot = {k: v.copy() for k, v in self.view_state["clip_indices"].items()}
        self.view_state["clip_history"].append(snapshot)

        new_clip = {source_id: np.array([], dtype=np.int32) for source_id in self.sources}
        for source_id, in_indices in included.items():
            if source_id in new_clip:
                new_clip[source_id] = np.asarray(in_indices, dtype=np.int32)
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
        new_clip = {source_id: np.arange(len(self.sources[source_id]), dtype=np.int32) for source_id in self.sources}
        self._set_clip_indices(new_clip)


    # ──────────────────────────────────────
    # 個体（tree）管理
    # ──────────────────────────────────────

    def create_tree(self, name: str, selected: dict[int, np.ndarray]):
        """選択範囲を個体として登録する。

        clip_indices（手動非表示の管理）は変更しない。tree_assignments の更新により
        _update_visible_indices が未分類/個体プールを自動的に再分類する。
        個体作成より前のクリップ状態へはUndoできなくなる（シンプルさのため）。
        """
        tree_id = len(self.tree_names) + 1
        self.tree_names[tree_id] = name
        self.tree_colors[tree_id] = list(PALETTE_COLORS[(tree_id - 1) % len(PALETTE_COLORS)])
        self.view_state["tree_visible"][tree_id] = True
        self.view_state["tree_locked"][tree_id] = False
        for source_id, idx in selected.items():
            if len(idx) > 0:
                self.tree_assignments[source_id][idx] = tree_id
        self.view_state["clip_history"].clear()
        self._update_visible_indices()

    def rename_tree(self, tree_id: int, new_name: str):
        self.tree_names[tree_id] = new_name

    # ──────────────────────────────────────
    # プロジェクト読込
    # ──────────────────────────────────────

    def load_segmentation(self, tree_names: dict[int, str], tree_assignments: dict[int, np.ndarray]):
        """保存済みのtree_names/tree_assignmentsを復元する。

        tree_colors/view_state["tree_visible"]はtree_idから初期割り当てを行う
        （保存済みの色を復元する場合はapply_saved_colorsを別途呼ぶ）。
        """
        self.tree_names = dict(tree_names)
        self.tree_colors = {
            tree_id: list(PALETTE_COLORS[(tree_id - 1) % len(PALETTE_COLORS)])
            for tree_id in tree_names
        }
        for tree_id in tree_names:
            self.view_state["tree_visible"][tree_id] = True
            self.view_state["tree_locked"][tree_id] = False

        for source_id, assignments in tree_assignments.items():
            if source_id in self.tree_assignments:
                self.tree_assignments[source_id] = assignments

        self._update_visible_indices()

    def apply_saved_colors(self, source_colors: dict[int, list[float]], tree_colors: dict[int, list[float]]):
        """保存済みのsource_colors/tree_colorsで初期割り当て（PALETTE_COLORSベース）を上書きする。

        渡された辞書のうち、実在するsource_id/tree_idのものだけを反映する。
        """
        for source_id, color in source_colors.items():
            if source_id in self.source_colors:
                self.source_colors[source_id] = list(color)
        for tree_id, color in tree_colors.items():
            if tree_id in self.tree_colors:
                self.tree_colors[tree_id] = list(color)

    def set_source_color(self, source_id: int, color: list[float]):
        """source_colors[source_id]を手動で変更する。"""
        self.source_colors[source_id] = list(color)

    def set_tree_color(self, tree_id: int, color: list[float]):
        """tree_colors[tree_id]を手動で変更する。"""
        self.tree_colors[tree_id] = list(color)

    def unclassified_percent(self) -> dict[int, float]:
        """各ソースについて、未分類点(tree_assignments==0)が全体に占める割合(%)を返す。"""
        result = {}
        for source_id, assignments in self.tree_assignments.items():
            total = len(assignments)
            if total == 0:
                result[source_id] = 0.0
            else:
                result[source_id] = float(np.count_nonzero(assignments == 0)) / total * 100
        return result
