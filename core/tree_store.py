"""
tree_store.py
=============
メモリ上の点群と表示状態の管理（docs/data_structure.md §6 のメモリモデル）。

**2プール構成**。旧実装（ソース -> 全点xyz ＋ 同じ長さのassignment配列）は流用していない。
点は「未分類プール」か「個体プール」のどちらか一方にだけ存在し、両者は交わらない（§5 不変条件11）。

    未分類プール（ソース単位）              個体プール（個体単位）
    loaded_sources[sid] = SourcePool(       loaded_trees[tid] = TreePool(
        xyz      (M,3) float64                 xyz       (K,3) float64
        local_id (M,)  int32                   source_id (K,)  uint16
    )                                          local_id  (K,)  int32
      ↑ assignment == 0 の点のみ           )

- assignment配列そのものはメモリに持たない。未分類プールの点は定義上すべて0であり、
  個体プールの点は定義上すべてそのtree_idだからである。代わりに保存時の書き戻しに使う
  local_id（元ソース内での位置）を各プールが持つ（§6.1、§7.2）。
- ロードされていないソース・個体の情報（名前・点数・未分類%・bbox）は
  `meta`（project.jsonのキャッシュ）から答えられる。ロード状態と無関係に一覧表示できる。

プールキー（PoolKey）:
──────────────────────────────────────
選択・clip・visible は両プールをまたぐため、`("src", source_id)` / `("tree", tree_id)` の
タプルを共通キーとして使う。`layer_id()` でシーンのレイヤ名（"src:1" / "tree:12"）に1対1で写る。

編集（§6.4, §6.5）:
──────────────────────────────────────
すべての編集は「点をプール間で移動し、`pending` に記録する」形に統一されている。

    pending: dict[source_id, list[(local_id配列, 新しい個体ID)]]   書き戻すべきassignmentの変更
    dirty_trees: set[tree_id]                                      書き直すべき個体

個体プールが `source_id` / `local_id` を自分で持っているため、**由来ソースをロードしていなくても
個体の分類をやり直せる**（個体間の点の移動が、ソース側のファイルに触れずに成立する）。

view_state:
──────────────────────────────────────
    visible_indices    : dict[PoolKey, np.ndarray]   ★一次アウトプット（描画が読む）
        clip_mask を source_visible/tree_visible/height_range で絞った結果。
        値は「そのプール内の行番号」であり、ソース内のインデックス(local_id)ではない。
        flatnonzeroはここを組み立てる最後の1回だけで行う（§12.2）。
    clip_mask          : dict[PoolKey, np.ndarray[bool]]  └─ feeds visible: 手動で隠していない行
        （長さ＝そのプールの点数のboolマスク。True=表示、1 byte/点。§12.2）
    clip_history       : deque(maxlen=20)             └─ feeds visible: Hideで除外した行の差分
    source_visible     : dict[source_id, bool]        └─ feeds visible
    tree_visible       : dict[tree_id, bool]          └─ feeds visible
    height_range       : tuple[float,float] | None    └─ feeds visible
    selectable_indices : dict[PoolKey, np.ndarray]   ★二次アウトプット（ポリゴン選択が読む）
    source_locked      : dict[source_id, bool]        └─ feeds selectable
    tree_locked        : dict[tree_id, bool]          └─ feeds selectable

旧実装の「assignmentの値で未分類/個体を振り分けるルックアップテーブル」はプールが最初から
バケツになったため不要になり、削除した（§6.3）。

関数一覧：
──────────────────────────────────────
[モジュール関数]
layer_id               ：　PoolKeyをシーンのレイヤ名（"src:1" / "tree:12"）へ変換する

[カタログ（project.json由来。ロード状態と無関係に答えられる）]
TreeStore.open         ：　プロジェクトフォルダを開く（中断した保存/インポートの復旧
                          → project.jsonが無ければ新規作成、の順。§7.4）
TreeStore.source_names ：　source_id -> ファイル名（property）
TreeStore.tree_names   ：　tree_id -> 個体名（property）
TreeStore.unclassified_percent：　各ソースの未分類点の割合(%)。未ロードのソースでも返る
TreeStore.project_bbox ：　全ソースbboxの合成（カメラ初期化・高さ範囲用）
TreeStore.loaded_bbox  ：　ロード済みプールのbboxの合成
TreeStore.add_source   ：　インポート済みソースをmetaに登録しsource_idを発行する（ロードはしない）

[ロード / アンロード（§6.2）]
TreeStore.load_source  ：　assignment==0 の点だけを未分類プールへ載せる
TreeStore.unload_source：　未分類プールを破棄する
TreeStore.load_tree    ：　Trees/<tid>/の3ファイルを個体プールへ載せる
TreeStore.unload_tree  ：　個体プールを破棄する（未保存の変更があれば拒否）
TreeStore.is_source_loaded / is_tree_loaded / is_tree_dirty / has_loaded_pools
TreeStore.pool_xyz     ：　PoolKeyからそのプールのxyzを取り出す
TreeStore.pool_len     ：　PoolKeyからそのプールの点数を取り出す

[表示状態]
TreeStore.set_source_visible / set_tree_visible / set_source_locked / set_tree_locked
TreeStore.set_height_range     ：　表示するZ区間を設定（Noneで解除）
TreeStore.clip_by_indices_exclude：　指定行を非表示にする＝Hide（差分をUndo履歴へ積む）
TreeStore.undo_clip / reset_clip

[編集（§6.4）]
TreeStore.create_tree  ：　選択点を両プールから抜き取り、新しい個体プールへ移す
TreeStore.rename_tree  ：　meta上の個体名を変更する（npyには触れない、§7.5）
TreeStore.set_source_color / set_tree_color

[保存（§7.1〜7.4）]
TreeStore.has_unsaved_changes：　pending / dirty_trees が空でないか
TreeStore.save         ：　dirty_treesの全書き換え → pendingのassignment書き戻し → project.json
                          を1回のマニフェストコミット（project_store.commit）にまとめる

[内部メソッド]
TreeStore._sync_catalog ：　metaに載っている全ソース・個体の色と表示フラグを初期化する
TreeStore._record_pending：　pendingに (local_id配列, 新tree_id) を1件積む
TreeStore._shrink_source_pool / _shrink_tree_pool：　プールから行を抜き、clip_maskを縮小する
TreeStore._shrink_clip_mask：　行削除に伴いclip_maskを新しい行番号へ縮小する（keepで引くだけ、§12.2）
TreeStore._update_visible_indices：　プール単位でvisible_indices/selectable_indicesを再計算する
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core import project_store as ps
from core.project_store import ProjectMeta, SourceMeta, TreeMeta


PALETTE_COLORS: list[list[float]] = [
    [0.79, 0.72, 0.69],  # 1  #CAB8B1
    [0.55, 0.82, 0.79],  # 2  #8BD0C9
    [0.95, 0.38, 0.39],  # 3  #F16163
    [0.35, 0.75, 0.29],  # 4  #58C04A
    [0.96, 0.44, 0.50],  # 5  #F4717F
    [0.58, 0.89, 0.51],  # 6  #94E283
    [0.89, 0.48, 0.63],  # 7  #E47AA1
    [0.86, 0.71, 0.13],  # 8  #DCB420
    [0.78, 0.49, 0.70],  # 9  #C77DB2
    [0.95, 0.82, 0.36],  # 10 #F2D15D
    [0.29, 0.52, 0.77],  # 11 #4B85C4
    [0.94, 0.61, 0.27],  # 12 #F09B46
    [0.25, 0.73, 0.71],  # 13 #40BBB5
    [0.69, 0.49, 0.37],  # 14 #B17C5F
    [0.48, 0.80, 0.78],  # 15 #7ACDC6
]

POOL_SOURCE = "src"
POOL_TREE = "tree"

PoolKey = tuple[str, int]  # ("src", source_id) / ("tree", tree_id)

_GATHER_CHUNK = 1_000_000  # ソースロード時のgatherチャンク（一時バッファを24MBに抑える）


def layer_id(key: PoolKey) -> str:
    """PoolKeyをシーンのレイヤ名へ変換する（("src",1) -> "src:1"）。"""
    kind, ident = key
    return f"{kind}:{ident}"


def _bbox_of(xyz: np.ndarray) -> ps.BBox:
    if len(xyz) == 0:
        return ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    return (tuple(float(v) for v in xyz.min(axis=0)),
            tuple(float(v) for v in xyz.max(axis=0)))


def _combine_bboxes(bboxes: list[ps.BBox]) -> tuple[np.ndarray, np.ndarray] | None:
    if not bboxes:
        return None
    lo = np.min(np.array([b[0] for b in bboxes], dtype=np.float64), axis=0)
    hi = np.max(np.array([b[1] for b in bboxes], dtype=np.float64), axis=0)
    return lo, hi


@dataclass
class SourcePool:
    """未分類プール（§6.1）。assignment == 0 の点のみを持つ。"""
    xyz: np.ndarray       # (M,3) float64
    local_id: np.ndarray  # (M,)  int32  由来ソース内でのインデックス


@dataclass
class TreePool:
    """個体プール（§6.1）。Trees/<tid>/ の3ファイルをそのまま載せたもの。"""
    xyz: np.ndarray        # (K,3) float64
    source_id: np.ndarray  # (K,)  uint16
    local_id: np.ndarray   # (K,)  int32


class TreeStore:

    def __init__(self, folder: str | Path | None = None, meta: ProjectMeta | None = None):
        self.folder: Path | None = Path(folder) if folder is not None else None
        self.meta: ProjectMeta = meta if meta is not None else ProjectMeta()

        self.loaded_sources: dict[int, SourcePool] = {}
        self.loaded_trees: dict[int, TreePool] = {}

        self.source_colors: dict[int, list[float]] = {}
        self.tree_colors: dict[int, list[float]] = {}

        # 未保存の変更（§6.5）。保存完了時にクリアする
        self.pending: dict[int, list[tuple[np.ndarray, int]]] = {}
        self.dirty_trees: set[int] = set()

        self.view_state: dict = {
            "visible_indices": {},      # ★一次アウトプット: dict[PoolKey, np.ndarray]
            "clip_mask": {},            #   └─ feeds visible: 手動で隠していない行のboolマスク（§12.2）
            "clip_history": deque(maxlen=20),  #   └─ feeds visible: Hideの差分（Undo用）
            "source_visible": {},       #   └─ feeds visible: source_id -> 表示/非表示
            "tree_visible": {},         #   └─ feeds visible: tree_id -> 表示/非表示
            "height_range": None,       #   └─ feeds visible: (z_min, z_max) | None
            "selectable_indices": {},   # ★二次アウトプット: dict[PoolKey, np.ndarray]
            "source_locked": {},        #   └─ feeds selectable
            "tree_locked": {},          #   └─ feeds selectable
        }

        self._sync_catalog()

    # ──────────────────────────────────────
    # カタログ（project.json由来。ロード状態と無関係）
    # ──────────────────────────────────────

    @classmethod
    def open(cls, folder: str | Path) -> "TreeStore":
        """プロジェクトフォルダを開く。

        まず前回の保存/インポートが中断していないかを復旧する（§7.4のマニフェスト方式。
        manifest.jsonがあればロールフォワード、無く`.commit/`だけ残っていればロールバック、
        冪等）。その後project.jsonが無ければ空のプロジェクトとして新規作成する（新しい
        フォルダを「Open Project」で指定した場合）。json_versionが無い/未知の場合は
        project_store側がUnsupportedProjectVersionErrorを送出し、ここでは捕まえない（§9）。
        プールは一切ロードしない（遅延ロード、§6）。
        """
        folder = Path(folder)
        ps.recover_commit(folder)
        if (folder / ps.PROJECT_JSON_NAME).exists():
            meta = ps.load_project_json(folder)
        else:
            meta = ProjectMeta()
            ps.save_project_json(folder, meta)
        return cls(folder, meta)

    def _sync_catalog(self):
        """metaに載っている全ソース・個体について、色と表示/ロックフラグを初期化する。

        色は§3.2のとおり保存しないため、毎回PALETTE_COLORSからid順に割り当てる。
        表示/ロック状態も保存しないため、常に「全表示・ロック無し」で開始する。
        """
        for source_id in self.meta.sources:
            self._init_source_state(source_id)
        for tree_id in self.meta.trees:
            self._init_tree_state(tree_id)

    def _init_source_state(self, source_id: int):
        self.source_colors.setdefault(
            source_id, list(PALETTE_COLORS[(source_id - 1) % len(PALETTE_COLORS)]))
        self.view_state["source_visible"].setdefault(source_id, True)
        self.view_state["source_locked"].setdefault(source_id, False)

    def _init_tree_state(self, tree_id: int):
        self.tree_colors.setdefault(
            tree_id, list(PALETTE_COLORS[(tree_id - 1) % len(PALETTE_COLORS)]))
        self.view_state["tree_visible"].setdefault(tree_id, True)
        self.view_state["tree_locked"].setdefault(tree_id, False)

    @property
    def source_names(self) -> dict[int, str]:
        return {sid: s.name for sid, s in self.meta.sources.items()}

    @property
    def tree_names(self) -> dict[int, str]:
        return {tid: t.name for tid, t in self.meta.trees.items()}

    def unclassified_percent(self) -> dict[int, float]:
        """各ソースについて未分類点の割合(%)を返す。metaのキャッシュから算出するため
        ソースがロードされていなくても答えられる（§3.1 n_assigned）。"""
        result = {}
        for source_id, s in self.meta.sources.items():
            result[source_id] = (
                0.0 if s.n_points == 0
                else float(s.n_points - s.n_assigned) / s.n_points * 100
            )
        return result

    def project_bbox(self) -> tuple[np.ndarray, np.ndarray] | None:
        """全ソースbboxの合成（min, max）。ソースが1つも無ければNone。"""
        return _combine_bboxes([s.bbox for s in self.meta.sources.values()])

    def loaded_bbox(self) -> tuple[np.ndarray, np.ndarray] | None:
        """ロード済みのソース・個体のbboxの合成（min, max）。npyは読まない（§11.4）。"""
        bboxes = [self.meta.sources[sid].bbox for sid in self.loaded_sources
                  if sid in self.meta.sources]
        bboxes += [self.meta.trees[tid].bbox for tid in self.loaded_trees
                   if tid in self.meta.trees]
        return _combine_bboxes(bboxes)

    def add_source(self, name: str, n_points: int, bbox: ps.BBox) -> int:
        """インポート済みのソースをmetaへ登録しsource_idを発行する。

        xyzは受け取らない。インポートの出口は Sources/NNNN/xyz.npy であり、
        インポートは常にアンロード状態で完了する（§11.3）。
        """
        source_id = self.meta.next_source_id
        self.meta.next_source_id += 1
        self.meta.sources[source_id] = SourceMeta(
            name=name, n_points=int(n_points), n_assigned=0, bbox=bbox,
        )
        self._init_source_state(source_id)
        return source_id

    # ──────────────────────────────────────
    # ロード / アンロード（§6.2）
    # ──────────────────────────────────────

    def _require_folder(self) -> Path:
        if self.folder is None:
            raise RuntimeError("プロジェクトフォルダが開かれていません")
        return self.folder

    def is_source_loaded(self, source_id: int) -> bool:
        return source_id in self.loaded_sources

    def is_tree_loaded(self, tree_id: int) -> bool:
        return tree_id in self.loaded_trees

    def is_tree_dirty(self, tree_id: int) -> bool:
        return tree_id in self.dirty_trees

    def has_loaded_pools(self) -> bool:
        return bool(self.loaded_sources or self.loaded_trees)

    def pool_xyz(self, key: PoolKey) -> np.ndarray:
        kind, ident = key
        pool = self.loaded_sources[ident] if kind == POOL_SOURCE else self.loaded_trees[ident]
        return pool.xyz

    def pool_len(self, key: PoolKey) -> int:
        return len(self.pool_xyz(key))

    def load_source(self, source_id: int):
        """assignment.npyを読み、==0 の点のxyzだけを未分類プールへ載せる（§6.2）。

        xyz.npyはmmapで開いてチャンクごとにgatherするため、ディスクからは全域を読むが
        **メモリに残るのは未分類点だけ**になる。

        未保存のpendingがあるソースでは、ディスクのassignment.npyがまだ古い。そのまま
        ==0 を取ると既に個体へ移した点が未分類プールに再出現し、不変条件11（2プールが
        交わらない）を破るため、pendingを先に適用してから ==0 を取る。
        """
        if source_id in self.loaded_sources:
            return
        folder = self._require_folder()

        assignment = np.asarray(ps.load_source_assignment(folder, source_id)).copy()
        for local_ids, tid in self.pending.get(source_id, []):
            assignment[local_ids] = tid

        local_id = np.flatnonzero(assignment == 0).astype(np.int32)
        mm = ps.load_source_xyz(folder, source_id, mmap=True)
        xyz = np.empty((len(local_id), 3), dtype=np.float64)
        for s in range(0, len(local_id), _GATHER_CHUNK):
            xyz[s:s + _GATHER_CHUNK] = mm[local_id[s:s + _GATHER_CHUNK]]
        del mm  # mmapのファイルハンドルを掴み続けない（§7.2のWindows注意）

        self.loaded_sources[source_id] = SourcePool(xyz=xyz, local_id=local_id)
        self._init_source_state(source_id)
        self.view_state["clip_mask"][(POOL_SOURCE, source_id)] = \
            np.ones(len(xyz), dtype=bool)
        self.view_state["clip_history"].clear()  # プール構成が変わるため（§11.5）
        self._update_visible_indices()

    def unload_source(self, source_id: int):
        """未分類プールを破棄する。ディスクアクセスも他プールへの移動も発生しない（§6.2）。

        そのソースにpendingが残っていても失われない（pendingはプールと独立に保持され、
        次回の保存で書き戻される）。
        """
        if source_id not in self.loaded_sources:
            return
        del self.loaded_sources[source_id]
        self.view_state["clip_mask"].pop((POOL_SOURCE, source_id), None)
        self.view_state["clip_history"].clear()
        self._update_visible_indices()

    def load_tree(self, tree_id: int):
        """Trees/<tid>/ の3ファイルをそのまま個体プールへ載せる（§6.2）。"""
        if tree_id in self.loaded_trees:
            return
        folder = self._require_folder()
        xyz, source_id_arr, local_id_arr = ps.load_tree_arrays(folder, tree_id)
        self.loaded_trees[tree_id] = TreePool(
            xyz=np.ascontiguousarray(xyz, dtype=np.float64),
            source_id=np.ascontiguousarray(source_id_arr, dtype=np.uint16),
            local_id=np.ascontiguousarray(local_id_arr, dtype=np.int32),
        )
        self._init_tree_state(tree_id)
        self.view_state["clip_mask"][(POOL_TREE, tree_id)] = \
            np.ones(len(xyz), dtype=bool)
        self.view_state["clip_history"].clear()
        self._update_visible_indices()

    def unload_tree(self, tree_id: int):
        """個体プールを破棄する。

        個体プールはメモリが唯一の真値なので、未保存の変更（dirty_trees）がある個体を
        破棄すると変更が失われる。その場合は破棄せずValueErrorを送出する（§11.5）。
        """
        if tree_id not in self.loaded_trees:
            return
        if tree_id in self.dirty_trees:
            raise ValueError(
                f"個体 {self.meta.trees[tree_id].name} には未保存の変更があります。"
                "先に保存してください。"
            )
        del self.loaded_trees[tree_id]
        self.view_state["clip_mask"].pop((POOL_TREE, tree_id), None)
        self.view_state["clip_history"].clear()
        self._update_visible_indices()

    # ──────────────────────────────────────
    # 表示状態（§6.3）
    # ──────────────────────────────────────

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

    def _set_view_flag(self, category: str, key, value: bool):
        """view_state[category][key] = value を設定し、派生インデックスを再計算する。
        この関数を経由しない直接書き込みは禁止（visible/selectableとの不整合を防ぐ）。"""
        self.view_state[category][key] = value
        self._update_visible_indices()

    def _update_visible_indices(self):
        """プール単位で visible_indices / selectable_indices を再計算する。

        プールが最初からバケツに分かれているため、旧実装のような
        「assignmentの値で振り分けるルックアップテーブル」は不要（§6.3）。

        clip_maskはboolマスクのまま保持し、flatnonzeroはここで1回だけ行う（§12.2）。
        """
        height_range = self.view_state.get("height_range")
        clip_mask = self.view_state["clip_mask"]
        visible: dict[PoolKey, np.ndarray] = {}
        selectable: dict[PoolKey, np.ndarray] = {}

        def _add(key: PoolKey, xyz: np.ndarray, shown: bool, unlocked: bool):
            mask = clip_mask.get(key)
            if mask is None or not shown or not mask.any():
                return
            idx = np.flatnonzero(mask)
            if height_range is not None:
                z = xyz[idx, 2]
                idx = idx[(z >= height_range[0]) & (z <= height_range[1])]
            if len(idx) == 0:
                return
            visible[key] = idx
            if unlocked:
                selectable[key] = idx

        for source_id, pool in self.loaded_sources.items():
            _add((POOL_SOURCE, source_id), pool.xyz,
                 self.view_state["source_visible"].get(source_id, True),
                 not self.view_state["source_locked"].get(source_id, False))
        for tree_id, pool in self.loaded_trees.items():
            _add((POOL_TREE, tree_id), pool.xyz,
                 self.view_state["tree_visible"].get(tree_id, True),
                 not self.view_state["tree_locked"].get(tree_id, False))

        self.view_state["visible_indices"] = visible
        self.view_state["selectable_indices"] = selectable

    # ──────────────────────────────────────
    # クリップ操作
    # ──────────────────────────────────────

    def clip_by_indices_exclude(self, excluded: dict[PoolKey, np.ndarray]):
        """指定行を非表示にする（選択範囲を除外）＝Hide。

        clip_maskはプールごとのboolマスク（True=表示、§12.2）。除外はマスクへの
        scatter書き込みだけで済む。Undo履歴にはマスク全体ではなく
        「実際に除外した行（差分）」だけを積む。
        """
        delta: dict[PoolKey, np.ndarray] = {}
        clip_mask = self.view_state["clip_mask"]
        for key, ex_indices in excluded.items():
            mask = clip_mask.get(key)
            if mask is None or len(ex_indices) == 0:
                continue
            ex_indices = np.asarray(ex_indices)
            removed = ex_indices[mask[ex_indices]]  # 実際に消えた分だけを履歴へ
            if len(removed) == 0:
                continue
            delta[key] = removed
            mask[removed] = False
        self.view_state["clip_history"].append(delta)
        self._update_visible_indices()

    def undo_clip(self) -> bool:
        """1つ前の状態に戻す。戻れたらTrue。"""
        if not self.view_state["clip_history"]:
            return False
        delta = self.view_state["clip_history"].pop()
        clip_mask = self.view_state["clip_mask"]
        for key, removed in delta.items():
            mask = clip_mask.get(key)
            if mask is None:
                continue  # 対象プールがアンロードされている
            mask[removed] = True
        self._update_visible_indices()
        return True

    def reset_clip(self):
        """ロード済みの全プールを表示に戻す。"""
        self.view_state["clip_history"].clear()
        for source_id, pool in self.loaded_sources.items():
            self.view_state["clip_mask"][(POOL_SOURCE, source_id)] = \
                np.ones(len(pool.xyz), dtype=bool)
        for tree_id, pool in self.loaded_trees.items():
            self.view_state["clip_mask"][(POOL_TREE, tree_id)] = \
                np.ones(len(pool.xyz), dtype=bool)
        self._update_visible_indices()

    # ──────────────────────────────────────
    # 編集（§6.4, §6.5）
    # ──────────────────────────────────────

    def _record_pending(self, source_id: int, local_ids: np.ndarray, tree_id: int):
        """assignment.npyへ書き戻すべき変更を1件積む（§6.5）。

        由来ソースがロードされているかどうかに関係なく記録できる。これが
        「ソースを開かずに個体の分類をやり直せる」性質の実体である（§7.2）。
        """
        if len(local_ids) == 0:
            return
        self.pending.setdefault(source_id, []).append(
            (np.ascontiguousarray(local_ids, dtype=np.int32), int(tree_id))
        )

    def _shrink_clip_mask(self, key: PoolKey, keep: np.ndarray):
        """行削除に伴い clip_mask を新しい行番号へ縮小する（§6.4）。

        boolマスクなので、削除されない行だけを keep で引き直すだけでよい
        （旧実装のcumsumによる行番号の写像は不要になった、§12.2）。
        """
        mask = self.view_state["clip_mask"].get(key)
        self.view_state["clip_mask"][key] = (
            mask[keep] if mask is not None else np.ones(int(keep.sum()), dtype=bool)
        )

    def _shrink_source_pool(self, source_id: int, rows: np.ndarray):
        pool = self.loaded_sources[source_id]
        keep = np.ones(len(pool.xyz), dtype=bool)
        keep[rows] = False
        pool.xyz = pool.xyz[keep]
        pool.local_id = pool.local_id[keep]
        self._shrink_clip_mask((POOL_SOURCE, source_id), keep)

    def _shrink_tree_pool(self, tree_id: int, rows: np.ndarray):
        pool = self.loaded_trees[tree_id]
        keep = np.ones(len(pool.xyz), dtype=bool)
        keep[rows] = False
        pool.xyz = pool.xyz[keep]
        pool.source_id = pool.source_id[keep]
        pool.local_id = pool.local_id[keep]
        self._shrink_clip_mask((POOL_TREE, tree_id), keep)
        self._refresh_tree_meta(tree_id)

    def _refresh_tree_meta(self, tree_id: int):
        """個体プールの現在の内容からmetaのサマリ（n_points/sources/bbox）を作り直す。"""
        pool = self.loaded_trees[tree_id]
        sids, counts = np.unique(pool.source_id, return_counts=True)
        self.meta.trees[tree_id].n_points = len(pool.xyz)
        self.meta.trees[tree_id].sources = {int(s): int(c) for s, c in zip(sids, counts)}
        self.meta.trees[tree_id].bbox = _bbox_of(pool.xyz)

    def create_tree(self, name: str, selected: dict[PoolKey, np.ndarray]) -> int:
        """選択点を両プールから抜き取り、新しい個体プールへ移す（§6.4）。

        - 未分類プールから取った点 … source_idはそのソース、local_idはプールが持つ値
        - 既存の個体プールから取った点 … source_id/local_idをそのまま引き継ぐ。
          奪われた側の個体もdirty_treesに入る（保存時に書き直す必要があるため）
        どちらの場合も assignment.npy への書き戻しは (local_id配列, 新tree_id) の
        1つの形に統一される（元の所属が0でも他の個体でも同じ）。

        Returns
        -------
        新しく発行した tree_id
        """
        tree_id = self.meta.next_tree_id
        self.meta.next_tree_id += 1

        parts_xyz: list[np.ndarray] = []
        parts_sid: list[np.ndarray] = []
        parts_lid: list[np.ndarray] = []
        victims: set[int] = set()
        gained: dict[int, int] = {}  # source_id -> 未分類から個体へ移った点数

        for key, rows in selected.items():
            rows = np.asarray(rows)
            if len(rows) == 0:
                continue
            kind, ident = key
            if kind == POOL_SOURCE:
                pool = self.loaded_sources[ident]
                local_ids = pool.local_id[rows]
                parts_xyz.append(pool.xyz[rows])
                parts_sid.append(np.full(len(rows), ident, dtype=np.uint16))
                parts_lid.append(local_ids)
                self._record_pending(ident, local_ids, tree_id)
                gained[ident] = gained.get(ident, 0) + len(rows)
                self._shrink_source_pool(ident, rows)
            else:
                pool = self.loaded_trees[ident]
                sub_sid = pool.source_id[rows]
                sub_lid = pool.local_id[rows]
                parts_xyz.append(pool.xyz[rows])
                parts_sid.append(sub_sid)
                parts_lid.append(sub_lid)
                for sid in np.unique(sub_sid):
                    self._record_pending(int(sid), sub_lid[sub_sid == sid], tree_id)
                victims.add(ident)
                self._shrink_tree_pool(ident, rows)

        if parts_xyz:
            xyz = np.vstack(parts_xyz)
            source_id_arr = np.concatenate(parts_sid).astype(np.uint16)
            local_id_arr = np.concatenate(parts_lid).astype(np.int32)
        else:
            xyz = np.empty((0, 3), dtype=np.float64)
            source_id_arr = np.empty(0, dtype=np.uint16)
            local_id_arr = np.empty(0, dtype=np.int32)

        self.loaded_trees[tree_id] = TreePool(xyz, source_id_arr, local_id_arr)
        self.meta.trees[tree_id] = TreeMeta(
            name=name, n_points=0, sources={}, bbox=((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        )
        self._refresh_tree_meta(tree_id)
        self._init_tree_state(tree_id)

        for source_id, n in gained.items():
            self.meta.sources[source_id].n_assigned += n

        self.dirty_trees.add(tree_id)
        self.dirty_trees |= victims

        self.view_state["clip_mask"][(POOL_TREE, tree_id)] = \
            np.ones(len(xyz), dtype=bool)
        # プール構成が変わりUndoの差分が意味を失うため履歴を捨てる（旧実装と同じ扱い）
        self.view_state["clip_history"].clear()
        self._update_visible_indices()
        return tree_id

    def rename_tree(self, tree_id: int, new_name: str):
        """個体名を変更する。npyには一切触れない（§7.5）。"""
        self.meta.trees[tree_id].name = new_name

    def set_source_color(self, source_id: int, color: list[float]):
        self.source_colors[source_id] = list(color)

    def set_tree_color(self, tree_id: int, color: list[float]):
        self.tree_colors[tree_id] = list(color)

    # ──────────────────────────────────────
    # 保存（§7.1〜7.3）
    # ──────────────────────────────────────

    def has_unsaved_changes(self) -> bool:
        return bool(self.pending or self.dirty_trees)

    def save(self):
        """個体 → assignment → project.json を、1回のマニフェストコミットにまとめて書き出す
        （§7.3 の書き込み順序、§7.4 の一括コミット）。

        個体はロード中にしか変更されず、ロード中は全点がメモリにあるので全書き換えでよい（§7.1）。
        assignmentへの書き戻しはpendingをsource_idごとにまとめて適用する。対象ソースが
        ロードされていなくても実行できる（§7.2）。dirty_treesの各個体・pendingの各ソース・
        project.jsonはすべて同じCommitContextに積み、`ps.commit`が1回のmanifest.json置換
        （★コミット点）を経てまとめて確定させるため、保存の途中で中断しても次回起動時の
        `ps.recover_commit`が全部戻すか全部進めるかのどちらかにする。
        """
        folder = self._require_folder()
        ctx = ps.begin_commit(folder)

        for tree_id in sorted(self.dirty_trees):
            pool = self.loaded_trees.get(tree_id)
            if pool is None:
                # 個体はロード中にしか編集されないため、ここに来るのは実装バグ
                raise RuntimeError(f"個体 {tree_id} に未保存の変更があるがロードされていない")
            ps.save_tree_arrays(folder, tree_id, pool.xyz, pool.source_id, pool.local_id, ctx=ctx)

        for source_id, edits in self.pending.items():
            assignment = np.asarray(ps.load_source_assignment(folder, source_id)).copy()
            for local_ids, tree_id in edits:
                assignment[local_ids] = tree_id
            ps.save_source_assignment(folder, source_id, assignment, ctx=ctx)
            self.meta.sources[source_id].n_assigned = int(np.count_nonzero(assignment > 0))

        ps.save_project_json(folder, self.meta, ctx=ctx)
        ps.commit(ctx)

        self.pending = {}
        self.dirty_trees = set()
