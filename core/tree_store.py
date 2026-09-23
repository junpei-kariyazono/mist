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
  `meta`（現在の世代の目録 `revs/<rev>.json` のキャッシュ）から答えられる。
  ロード状態と無関係に一覧表示できる。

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
        `_vis_cache`（key -> (xyz, mask, height_range, idx)）がオブジェクト同一性（`is`）で
        判定し、xyz/maskが差し替わっていなければflatnonzeroをやり直さない
        （不変条件V、docs/visibility_toggle_perf_plan.md §4.4(1)）。
    clip_mask          : dict[PoolKey, np.ndarray[bool]]  └─ feeds visible: 手動で隠していない行
        （長さ＝そのプールの点数のboolマスク。True=表示、1 byte/点。§12.2）
    clip_history       : deque(maxlen=20)             └─ feeds visible: Hideで除外した行の差分
    source_visible     : dict[source_id, bool]        └─ feeds visible
    tree_visible       : dict[tree_id, bool]          └─ feeds visible
    height_range       : tuple[float,float] | None    └─ feeds visible
    selectable_indices : dict[PoolKey, np.ndarray]   ★二次アウトプット（ポリゴン選択が読む）
    source_locked      : dict[source_id, bool]        └─ feeds selectable
    tree_locked        : dict[tree_id, bool]          └─ feeds selectable

eye（source_visible/tree_visible）とlock（source_locked/tree_locked）は**ロード済みプールに
紐づく実行時状態**で、キーの生存期間はそのプールの生存期間と同じにする（clip_mask/
_vis_cache/_xyz_cacheと同じ規約）。load_*が明示代入で初期値（表示・ロック無し）に戻し、
unload_*がpopする。色（source_colors/tree_colors）は逆に**目録に紐づく**ため未ロードの
ソース・個体にも配られ、アンロードでは消えない（docs/unload_visibility_reset_plan.md）。

旧実装の「assignmentの値で未分類/個体を振り分けるルックアップテーブル」はプールが最初から
バケツになったため不要になり、削除した（§6.3）。

関数一覧：
──────────────────────────────────────
[モジュール関数]
layer_id               ：　PoolKeyをシーンのレイヤ名（"src:1" / "tree:12"）へ変換する
_xyz_minmax             ：　(N,3)の列ごとの最小・最大。`_bbox_of`/`_pool_xyz_bounds`が使う
                          （axis=0より5〜7倍速い、docs/height_clip_edit_polish_plan.md §3.2）
source_name_key        ：　ソース名の同一性キー（拡張子を落とし大文字小文字を無視、§3.1）
find_duplicate_sources ：　目録・入力どうしで同名になるファイルを検出する（§3.2）

[カタログ（目録 revs/<rev>.json 由来。ロード状態と無関係に答えられる）]
TreeStore.open         ：　プロジェクトフォルダを開く（ポインタ → 目録 → 存在確認、v3 §6.1）
TreeStore.source_names ：　source_id -> ファイル名（property）
TreeStore.tree_names   ：　tree_id -> 個体名（property）
TreeStore.unclassified_percent：　各ソースの未分類点の割合(%)。未ロードのソースでも返る
TreeStore.project_bbox ：　全ソースbboxの合成（カメラ初期化・高さ範囲用）
TreeStore.loaded_bbox  ：　ロード済みプールのbboxの合成
TreeStore.visible_bbox ：　ロード済みかつeye ONのプールのbboxの合成（Zoom to Fit用、§5.3）
TreeStore.visible_xyz_bounds：　表示中の点の実測XYZ範囲（Height Clipのプレビュー平面とZスライダー
                          範囲用、npyは読まない）。visible_bboxと違い目録bboxではなくxyzを実測する
                          （docs/height_clip_z_bounds_plan.md）
TreeStore.visible_xy_bounds：　visible_xyz_boundsのXYだけを返す薄いラッパ
TreeStore.visible_indices_ignoring_height：　height_rangeを無視したvisible_indices（Height Clip
                          のEdit中、範囲外を暗く描くための読み取り専用API。view_stateは変更しない、
                          docs/height_clip_bottom_bar_plan.md §4.3）
TreeStore.selectable_indices_ignoring_height：　height_rangeを無視したselectable_indices（Invertの
                          母集合）
TreeStore.visible_pool_z_bounds：　visible_indices_ignoring_heightと同じプールの実測Z範囲。
                          Edit中の全内/全外の短絡判定に使う読み取り専用API。view_stateは変更しない、
                          _pool_xyz_boundsの_xyz_cacheに相乗りする（docs/height_clip_edit_polish_plan.md §4.4）
TreeStore.add_source   ：　インポート済みソースをmetaに登録しsource_idを発行する（ロードはしない）
TreeStore.import_las_files：　複数のLASを「まとめて1つの世代」としてインポートする（v3 §10.1）。
                          同名は弾く（`find_duplicate_sources`、docs/duplicate_source_plan.md）

[ロード / アンロード（§6.2）]
TreeStore.load_source  ：　assignment==0 の点だけを未分類プールへ載せる
TreeStore.unload_source：　未分類プールを破棄する
TreeStore.load_tree    ：　data/trees/<tid>/<ref>/の3ファイルを個体プールへ載せる
TreeStore.unload_tree  ：　個体プールを破棄する（未保存の変更があれば拒否）
TreeStore.is_source_loaded / is_tree_loaded / is_tree_dirty / has_loaded_pools
TreeStore.pool_xyz     ：　PoolKeyからそのプールのxyzを取り出す
TreeStore.pool_bbox    ：　プール1つ分の目録bbox（ピックの棄却用。実体より広い、docs/identify_speed_plan.md §4.4）
TreeStore.pool_len     ：　PoolKeyからそのプールの点数を取り出す
TreeStore._reset_source_view_flags / _reset_tree_view_flags：　ロード時にeye/lockを
                          初期値へ明示代入する（setdefaultではない、docs/unload_visibility_reset_plan.md §2.3）

[表示状態]
TreeStore.set_source_visible / set_tree_visible / set_source_locked / set_tree_locked
TreeStore.set_height_range     ：　表示するZ区間を設定（Noneで解除）
TreeStore.clip_by_indices_exclude：　指定行を非表示にする＝Hide（差分をUndo履歴へ積む）
TreeStore.undo_clip / reset_clip

[編集（§6.4）]
TreeStore.create_tree  ：　選択点を両プールから抜き取り、新しい個体プールへ移す
TreeStore.rename_tree  ：　meta上の個体名を変更する（npyには触れない、§7.5）
TreeStore.unassign_tree：　個体を削除し全点を由来ソースの未分類点へ戻す（docs/unassign_tree_plan.md, v3 §5.7）
TreeStore.delete_source：　全点が未分類のソースを目録から取り除く（v3 §5.8）
TreeStore.set_source_color / set_tree_color

[保存（v3 §5）]
TreeStore.has_unsaved_changes：　pending / dirty_trees が空でないか
TreeStore.save         ：　dirty_treesの全書き換え → pendingのassignment書き戻し → 目録 → ポインタ
                          の順に新しい世代を1つ作る（v3 §5.2）。既存ファイルには一切触れない

[内部メソッド]
TreeStore._commit_generation：　目録を書きポインタを置換して新しい世代を確定させる（v3 §5.2手順4-5）。
                          _unassigned_tree_snapshotがあればprev_cat側にだけ一時的に戻す
                          （unassign_treeが削除した個体をGCから1世代だけ保護するため）
TreeStore._collect_garbage：　2世代から参照されない版を削除する（v3 §5.4。失敗は無視する）
TreeStore._sync_catalog ：　metaに載っている全ソース・個体の色と表示フラグを初期化する
TreeStore._record_pending：　pendingに (local_id配列, 新tree_id) を1件積む
TreeStore._shrink_source_pool / _shrink_tree_pool：　プールから行を抜き、clip_maskを縮小する
TreeStore._shrink_clip_mask：　行削除に伴いclip_maskを新しい行番号へ縮小する（keepで引くだけ、§12.2）
TreeStore._update_visible_indices：　プール単位でvisible_indices/selectable_indicesを再計算する
TreeStore._vis_cache   ：　visible_indicesのflatnonzero結果のキャッシュ（`is`判定、§4.4(1)）
TreeStore._visible_masks：　_update_visible_indicesのeye+clip_mask絞り込みをheight_range抜きで再現する
                          （visible_xyz_bounds / visible_indices_ignoring_height用、
                          docs/height_clip_visible_extent_plan.md §3.2）
TreeStore._pool_xyz_bounds：　プール1つ分の実測XYZ範囲。`is`判定の`_xyz_cache`で当たる
TreeStore._xyz_cache   ：　visible_xyz_boundsの実測結果のキャッシュ（`is`判定）
TreeStore._novh_cache  ：　visible_indices_ignoring_heightのflatnonzero結果のキャッシュ（`is`判定、
                          _vis_cacheと同じ規約。docs/height_clip_bottom_bar_plan.md §4.3）
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

import numpy as np

from core import project_store as ps
from core.project_store import Catalog, SourceEntry, TreeEntry


class ProjectPointerMissingError(Exception):
    """project.jsonが無い（または壊れている）が、revs/に目録が残っている場合（v3 §6.3）。

    ポインタは再生成できるが、**自動では書き込まず可否をユーザーに確認する**と決まって
    いるため、TreeStore側では再生成せずこの例外で呼び出し側（GUI）へ委ねる。
    `latest_rev`は連番が最大の目録＝現在の世代とみなすべきrev ID。
    """

    def __init__(self, latest_rev: str):
        super().__init__(
            f"project.json not found. It can be rebuilt from catalog {latest_rev}."
        )
        self.latest_rev = latest_rev


class ProjectRefsMissingError(Exception):
    """目録が参照するファイルが実在しない（不変条件12違反、v3 §6.2）。

    `prev_rev`（＝目録のparent）で開き直せる可能性があるため、呼び出し側が
    「1つ前の世代で開く / 中止」を選べるように両方を持たせる（§6.1 手順4）。
    """

    def __init__(self, rev: str, missing: list[str], prev_rev: str | None):
        super().__init__(
            f"Revision {rev} references {len(missing)} file(s) that are missing."
        )
        self.rev = rev
        self.missing = missing
        self.prev_rev = prev_rev


class DuplicateSourceNameError(ValueError):
    """同名のソースが生じるため、1ファイルも書かずにインポートを中止した
    （docs/duplicate_source_plan.md §3.3）。

    `ValueError`を継承するのは、`import_las_files`の未保存ガードが既に`ValueError`を
    投げており、呼び出し側の`except`の粒度を変えないため。メッセージの本文（1件ずつの
    列挙）はGUIの関心事なのでここでは組み立てず、`duplicates`を持たせるだけにする。
    """

    def __init__(self, duplicates: list["DuplicateSource"]):
        super().__init__(
            f"Import cancelled: {len(duplicates)} source name(s) already exist."
        )
        self.duplicates = duplicates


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


def source_name_key(name: str | Path) -> str:
    """ソース名の同一性キー。拡張子を落とし、大文字小文字を無視する
    （docs/duplicate_source_plan.md §2.2, §3.1）。`a.las` / `a.laz` / `A.LAS` / `a`
    はすべて `"a"` に写る。
    """
    return Path(name).stem.casefold()


@dataclass(frozen=True)
class DuplicateSource:
    """インポートを弾かれた入力ファイル1件と、その衝突相手（docs/duplicate_source_plan.md §3.2）。"""
    path: Path        # 弾かれた入力ファイル
    conflict: str     # 衝突相手の名前（目録のname、または選択内で先に現れたファイル名）
    in_catalog: bool  # True: 目録との衝突 / False: 今回選択したファイル同士の衝突


def find_duplicate_sources(
    paths: list[str | Path], source_names: dict[int, str],
) -> list["DuplicateSource"]:
    """同名になる入力ファイルを入力順に返す。空リストなら重複は無い
    （docs/duplicate_source_plan.md §3.2）。`TreeStore`に依存しない純関数。

    - 目録との衝突を先に見る。目録にも選択内にも相手がいる場合は目録側を理由とする
    - 選択内では最初に現れたものを正とし、2つ目以降を重複として報告する
    - 目録側が既に同名を2行持っていても落ちない（`setdefault`で最初の名前を相手にする）
    - 入力順を保つ

    Parameters
    ----------
    source_names : 現在の目録の {source_id: name}（`TreeStore.source_names`）
    """
    catalog_by_key: dict[str, str] = {}
    for name in source_names.values():
        catalog_by_key.setdefault(source_name_key(name), name)

    duplicates: list[DuplicateSource] = []
    batch_by_key: dict[str, Path] = {}
    for p in paths:
        path = Path(p)
        key = source_name_key(path.name)
        catalog_conflict = catalog_by_key.get(key)
        if catalog_conflict is not None:
            duplicates.append(DuplicateSource(path=path, conflict=catalog_conflict, in_catalog=True))
            continue
        batch_conflict = batch_by_key.get(key)
        if batch_conflict is not None:
            duplicates.append(DuplicateSource(path=path, conflict=batch_conflict.name, in_catalog=False))
            continue
        batch_by_key[key] = path
    return duplicates


def _xyz_minmax(pts: np.ndarray) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """(N,3) の列ごとの最小・最大を返す。

    `pts.min(axis=0)` を使わないのは**速いから**である。C連続な (N,3) に対する axis=0 の
    縮約は内側次元が3しかなく、numpyの縮約ループが効かない。列ごと（ストライド付き1次元
    縮約）に6回回すほうが、このコンテナの実測で5〜7倍速い
    （docs/height_clip_edit_polish_plan.md §3.2）。**axis=0 へ戻さないこと。**
    """
    lo = tuple(float(pts[:, i].min()) for i in range(3))
    hi = tuple(float(pts[:, i].max()) for i in range(3))
    return lo, hi


def _bbox_of(xyz: np.ndarray) -> ps.BBox:
    if len(xyz) == 0:
        return ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    return _xyz_minmax(xyz)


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
    """個体プール（§6.1）。data/trees/<tid>/<ref>/ の3ファイルをそのまま載せたもの。"""
    xyz: np.ndarray        # (K,3) float64
    source_id: np.ndarray  # (K,)  uint16
    local_id: np.ndarray   # (K,)  int32


class TreeStore:

    def __init__(self, folder: str | Path | None = None, meta: Catalog | None = None):
        self.folder: Path | None = Path(folder) if folder is not None else None
        # 現在の世代の目録。`meta.rev`が現在の世代、各エントリの`ref`がその版（v3 §4.2）
        self.meta: Catalog = meta if meta is not None else ps.empty_catalog(ps.UNWRITTEN_REF)
        # ゴミ回収が見つけた、どちらの目録にも載っていないraw/のsid（削除せず報告のみ、v3 §5.4）
        self.orphan_raw_source_ids: list[int] = []
        # unassign_treeがmeta.treesから即座に取り除いた個体のエントリ（tree_id -> 削除前のTreeEntry）。
        # self.meta.treesの削除はここでしか起きない。削除を直接self.meta.treesへ反映すると、
        # 次に_commit_generationが呼ばれたとき（このメソッド自身の即時コミット経路でも、
        # 後続のsave()経由でも）prev_cat（=self.meta）も同じオブジェクトなので既に削除済みに
        # なってしまい、ゴミ回収が「1つ前の世代もこの個体を参照していた」ことを見失って
        # 実体をその場で消してしまう（docs/unassign_tree_plan.md §2の「戻せるのは1世代だけ」が
        # 壊れる）。ここに退避しておき、_commit_generationがprev_cat側にだけ一時的に
        # 戻してからGCへ渡す（new_cat側には反映しないので削除自体は正しく効く）
        self._unassigned_tree_snapshot: dict[int, TreeEntry] = {}

        self.loaded_sources: dict[int, SourcePool] = {}
        self.loaded_trees: dict[int, TreePool] = {}

        # visible_indices の flatnonzero 結果のキャッシュ（key -> (xyz, mask, height_range, idx)）。
        # 不変条件V（配列は差し替える、in-placeで書き換えない）の上で `is` 判定のみで当たる
        # （docs/visibility_toggle_perf_plan.md §4.4(1)）。プールのアンロード時にpopすること。
        self._vis_cache: dict[PoolKey, tuple] = {}

        # visible_xyz_bounds のプールごとの実測結果のキャッシュ（key -> (xyz, mask, bounds6)）。
        # _vis_cache と同じく `is` 判定のみで当たる（不変条件V）。アンロード時にpopすること
        # （docs/height_clip_z_bounds_plan.md §3.1）。
        self._xyz_cache: dict[PoolKey, tuple] = {}

        # visible_indices_ignoring_height のプールごとのflatnonzero結果のキャッシュ
        # （key -> (xyz, mask, idx)）。_vis_cache と同じく `is` 判定のみで当たる（不変条件V）。
        # アンロード時にpopすること（docs/height_clip_bottom_bar_plan.md §4.3）。
        self._novh_cache: dict[PoolKey, tuple] = {}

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
    def open(cls, folder: str | Path, rev: str | None = None) -> "TreeStore":
        """プロジェクトフォルダを開く（v3 §6.1: ポインタ → 目録 → 存在確認 → ゴミ回収）。

        v3では保存が既存ファイルに触れずコミット点も1つしかないため、中断した保存の
        復旧処理（v2のマニフェスト方式）は不要になった。読むのは`project.json`と
        目録の2ファイルだけで、**点データは1バイトも読まない**（遅延ロード、§6.1手順6）。

        Parameters
        ----------
        rev : Noneなら`project.json`が指す世代を開く。rev IDを渡すとポインタを読まずに
            その世代を開く（§6.1手順4の「1つ前の世代で開く」と、§6.3のポインタ再生成）。

        Raises
        ------
        ps.UnsupportedProjectVersionError : json_versionが3以外（旧形式を含む、§8）
        ProjectPointerMissingError : project.jsonは無いが目録は残っている（§6.3）
        ProjectRefsMissingError : 目録が参照するファイルが実在しない（§6.2）
        """
        folder = Path(folder)

        from_pointer = rev is None
        if from_pointer:
            if not (folder / ps.PROJECT_JSON_NAME).exists():
                latest = ps.find_latest_rev(folder)
                if latest is not None:
                    # ポインタだけを失った状態。再生成の可否はユーザーが決める（§6.3）
                    raise ProjectPointerMissingError(latest)
                # 目録も無い＝新しいフォルダ。最初の世代を作って開く
                cat = ps.empty_catalog(ps.new_rev_id(None))
                ps.commit_catalog(folder, cat, prev_rev=None)
                return cls(folder, cat)
            try:
                rev = ps.load_pointer(folder).rev
            except ps.UnsupportedProjectVersionError:
                raise  # 旧形式は再生成の対象ではない。必ずエラーで中止する（§8）
            except Exception:
                # project.jsonが壊れている。中身が読めない以上、無いのと同じ扱い（§6.1手順1）
                rev = None

        try:
            cat = ps.load_catalog(folder, rev) if rev is not None else None
        except OSError:
            cat = None  # ポインタが指す目録が読めない
        if cat is None:
            latest = ps.find_latest_rev(folder) if from_pointer else None
            if latest is None:
                raise FileNotFoundError(
                    f"Cannot read the catalog (rev={rev}). No catalog is left under revs/."
                )
            raise ProjectPointerMissingError(latest)

        missing = ps.check_refs(folder, cat)
        if missing:
            raise ProjectRefsMissingError(rev=cat.rev, missing=missing, prev_rev=cat.parent)

        store = cls(folder, cat)
        store._collect_garbage(store._load_parent_catalog())
        return store

    def _load_parent_catalog(self) -> Catalog | None:
        """1つ前の世代の目録を読む。無い/読めない場合はNone。

        ポインタの`prev_rev`ではなく目録の`parent`から辿る。両者は必ず一致し（§4.2）、
        目録は自己記述的なのでポインタが古くても正しい親に行き着く。
        """
        if self.folder is None or self.meta.parent is None:
            return None
        try:
            return ps.load_catalog(self.folder, self.meta.parent)
        except Exception:
            return None

    def _sync_catalog(self):
        """metaに載っている全ソース・個体について、色を初期化する。

        色は§3.2のとおり保存しないため、毎回PALETTE_COLORSからid順に割り当てる。
        表示/ロック状態も保存しないが、色とは寿命が違う（ロード済みプールに紐づく）ため
        ここでは初期化しない。load_source/load_treeが_reset_*_view_flagsで初期化する
        （docs/unload_visibility_reset_plan.md §1/§3.1）。
        """
        for source_id in self.meta.sources:
            self._init_source_state(source_id)
        for tree_id in self.meta.trees:
            self._init_tree_state(tree_id)

    def _init_source_state(self, source_id: int):
        """色だけを初期化する（未ロードのソースにも配る、§1.2）。

        eye / lock は**ロード済みプールに紐づく状態**なので、ここでは作らない。
        ロード時に `_reset_source_view_flags` が初期値を書き、アンロードで消える
        （docs/unload_visibility_reset_plan.md §1）。
        """
        self.source_colors.setdefault(
            source_id, list(PALETTE_COLORS[(source_id - 1) % len(PALETTE_COLORS)]))

    def _init_tree_state(self, tree_id: int):
        """色だけを初期化する（`_init_source_state` と同じ理由）。"""
        self.tree_colors.setdefault(
            tree_id, list(PALETTE_COLORS[(tree_id - 1) % len(PALETTE_COLORS)]))

    def _reset_source_view_flags(self, source_id: int):
        """ロード時に eye / lock を初期値へ戻す（`setdefault` ではなく代入）。

        アンロード前の値が残っていても必ず「表示・ロック無し」で載る
        （docs/unload_visibility_reset_plan.md §2.3）。色は対象外（§1.2）。
        """
        self.view_state["source_visible"][source_id] = True
        self.view_state["source_locked"][source_id] = False

    def _reset_tree_view_flags(self, tree_id: int):
        """`_reset_source_view_flags` の個体版。"""
        self.view_state["tree_visible"][tree_id] = True
        self.view_state["tree_locked"][tree_id] = False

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

    def visible_bbox(self) -> tuple[np.ndarray, np.ndarray] | None:
        """ロード済みかつeye ONのプールのbboxの合成（min, max）。npyは読まない（§11.4と同じ原則）。

        目録のbboxはプール全体の範囲なので、Height Clipやポリゴンクリップ（clip_mask）は
        反映されない。実際に描かれている点より枠がやや大きく出ることがあるが、
        npyを読まないための意図的な妥協である（v3 §5.3）。
        """
        bboxes = [self.meta.sources[sid].bbox for sid in self.loaded_sources
                  if sid in self.meta.sources and self.view_state["source_visible"].get(sid, True)]
        bboxes += [self.meta.trees[tid].bbox for tid in self.loaded_trees
                   if tid in self.meta.trees and self.view_state["tree_visible"].get(tid, True)]
        return _combine_bboxes(bboxes)

    def visible_xyz_bounds(self) -> tuple[float, float, float, float, float, float] | None:
        """いま描かれている点の**実測**XYZ範囲 (x_min, x_max, y_min, y_max, z_min, z_max)。無ければNone。

        visible_bbox() と違い、目録のbboxではなく**ロード済みプールのxyzそのもの**から測る。
        ロード済みプールはメモリ上にあるのでnpyは読まない（§11.4の原則は保たれる）。

        絞り込みは eye（source_visible / tree_visible）と clip_mask（Hide・ポリゴンクリップ）まで。
        **height_range は意図的に無視する**（docs/height_clip_z_bounds_plan.md §1.1）:
        含めるとApplyのたびに範囲が縮む自己参照になり、Zでは「一度狭めたら広げられない」
        という操作不能に直結する。

        用途はHeight Clipのプレビュー平面（XY）とZスライダーの範囲（Z）。
        カメラのFitには visible_bbox() を使うこと（あちらは未ロードへのフォールバックが要る）。
        """
        x_min = y_min = z_min = np.inf
        x_max = y_max = z_max = -np.inf
        found = False
        for key, mask in self._visible_masks():
            b = self._pool_xyz_bounds(key, mask)
            if b is None:
                continue
            found = True
            x_min = min(x_min, b[0]); x_max = max(x_max, b[1])
            y_min = min(y_min, b[2]); y_max = max(y_max, b[3])
            z_min = min(z_min, b[4]); z_max = max(z_max, b[5])
        return (x_min, x_max, y_min, y_max, z_min, z_max) if found else None

    def visible_xy_bounds(self) -> tuple[float, float, float, float] | None:
        """visible_xyz_bounds() のXYだけ。プレビュー平面の形を決めるのに使う。

        Zも同時に欲しい呼び出し側は visible_xyz_bounds() を直接使うこと
        （_xyz_cacheが当たるので二度呼んでも実測は1回だが、意図が読めない）。
        """
        b = self.visible_xyz_bounds()
        return None if b is None else b[:4]

    def visible_indices_ignoring_height(self) -> dict[PoolKey, np.ndarray]:
        """height_range を無視した visible_indices（Height Clip の Edit 中の描画用）。

        絞り込みは _visible_masks() と同じ（eye + clip_mask まで）。view_state は
        一切変更しない。_novh_cache が `is` 判定で当たる（_vis_cache と同じ規約）。
        """
        out: dict[PoolKey, np.ndarray] = {}
        for key, mask in self._visible_masks():
            xyz = self.pool_xyz(key)
            c = self._novh_cache.get(key)
            if c is not None and c[0] is xyz and c[1] is mask:
                idx = c[2]
            else:
                idx = np.flatnonzero(mask)
                self._novh_cache[key] = (xyz, mask, idx)
            if len(idx):
                out[key] = idx
        return out

    def selectable_indices_ignoring_height(self) -> dict[PoolKey, np.ndarray]:
        """height_range を無視した selectable_indices（Invert の母集合）。

        visible_indices_ignoring_height() からロック中のプールを除いたもの。
        view_state は一切変更しない。
        """
        locked = {POOL_SOURCE: self.view_state["source_locked"],
                  POOL_TREE: self.view_state["tree_locked"]}
        return {key: idx for key, idx in self.visible_indices_ignoring_height().items()
                if not locked[key[0]].get(key[1], False)}

    def visible_pool_z_bounds(self) -> dict[PoolKey, tuple[float, float]]:
        """visible_indices_ignoring_height() と同じプールについて、実測Z範囲 (z_min, z_max) を返す。

        絞り込みは _visible_masks() と同じ（eye + clip_mask まで、height_range は無視）。
        view_state は一切変更しない。_pool_xyz_bounds の _xyz_cache（`is` 判定）に乗るだけなので、
        Edit開始時の visible_xyz_bounds() が同じ (xyz, mask) で既に測っていれば
        追加の走査は1回も起きない（docs/height_clip_edit_polish_plan.md §4.4）。
        """
        out: dict[PoolKey, tuple[float, float]] = {}
        for key, mask in self._visible_masks():
            b = self._pool_xyz_bounds(key, mask)
            if b is not None:
                out[key] = (b[4], b[5])
        return out

    def add_source(self, name: str, n_points: int, bbox: ps.BBox, ref: str) -> int:
        """インポート済みのソースをmetaへ登録しsource_idを発行する。

        xyzは受け取らない。インポートの出口は raw/sources/NNNN/xyz.npy であり、
        インポートは常にアンロード状態で完了する（§11.3 / v3 §10.1）。
        `ref`は、そのソースの`assignment.npy`を書いた世代のrev ID（v3 §4.3）。
        """
        source_id = self.meta.next_source_id
        self.meta.next_source_id += 1
        self.meta.sources[source_id] = SourceEntry(
            name=name, ref=ref, n_points=int(n_points), n_assigned=0, bbox=bbox,
        )
        self._init_source_state(source_id)
        return source_id

    def import_las_files(
        self,
        paths: list[str | Path],
        on_file: Callable[[int, Path], None] | None = None,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> list[int]:
        """複数のLASを**まとめて1つの世代**としてインポートする（v3 §10.1）。

        手順は §10.1 のとおり: rev IDを1つ採番 → 各LASを
        `raw/sources/<sid>/xyz.npy` と `data/sources/<sid>/<rev>/assignment.npy` へ書く
        → 目録に全ソースを足して `revs/<rev>.json` を書く → `project.json` を置換
        （★コミット点）→ ゴミ回収。**インポートは常にアンロード状態で完了する**ので、
        3Dビューには何も出ず、目録に行が増えるだけである。

        途中で失敗した場合、`project.json` は元のままなので書きかけのファイルは
        どちらの目録にも載らない孤児になる（`data/`側は次のゴミ回収で消え、`raw/`側は
        報告のみ）。メモリ側も呼び出し前の状態へ巻き戻すので、ディスクと食い違わない。
        やり直しは同じ`sid`が再発行されるが、`import_las_to_npy`が
        「目録に無いsidの`raw/`」だけを回収するので成功する（§10.1）。

        未保存の変更があるときは実行できない。目録には新しい個体の`ref`（保存されるまで
        `UNWRITTEN_REF`）やnpyより先に進んだサマリが載っており、それをコミットすると
        不変条件12を破るためである（設計書に規定が無いための実装上の判断）。

        同名（拡張子を落とし大文字小文字を無視したキー、`source_name_key`）になる
        ファイルは1件でもあれば全件中止する（`DuplicateSourceNameError`）。目録との
        衝突・今回選択したファイル同士の衝突のどちらも対象。rev IDの採番より前に
        検査するので、1ファイルも書かず世代も作らない（docs/duplicate_source_plan.md §3, §4.1）。

        Parameters
        ----------
        on_file : callable(index, path), optional  … 各ファイルの読み込み開始時に呼ぶ
        on_progress : callable(points_done, points_total), optional … 現在のファイルの進捗

        Returns
        -------
        発行した source_id のリスト（入力の順）
        """
        folder = self._require_folder()
        if self.has_unsaved_changes():
            raise ValueError(
                "There are unsaved changes. Save before importing LAS files."
            )

        duplicates = find_duplicate_sources(paths, self.source_names)
        if duplicates:
            raise DuplicateSourceNameError(duplicates)

        rev = ps.new_rev_id(self.meta.rev)
        saved_sources = dict(self.meta.sources)
        saved_next_source_id = self.meta.next_source_id
        added: list[int] = []
        try:
            for i, p in enumerate(paths):
                path = Path(p)
                if on_file is not None:
                    on_file(i, path)
                # 出力先のパスにidが要るので、発行前のidを先に見る（add_sourceが同じidを
                # 発行することを確認してから使う）。この時点でsidは目録に無いため、
                # 中断したインポートの残骸があれば import_las_to_npy が回収する
                source_id = self.meta.next_source_id
                info = ps.import_las_to_npy(
                    path, folder, self.meta, source_id, rev, on_progress=on_progress,
                )
                assigned = self.add_source(path.name, info["n_points"], info["bbox"], ref=rev)
                assert assigned == source_id
                added.append(source_id)

            prev_cat = self._commit_generation(rev)
        except Exception:
            # ディスクは何も確定していない。メモリも呼び出し前の状態へ戻す
            self.meta.sources = saved_sources
            self.meta.next_source_id = saved_next_source_id
            raise

        self._collect_garbage(prev_cat)
        return added

    # ──────────────────────────────────────
    # ロード / アンロード（§6.2）
    # ──────────────────────────────────────

    def _require_folder(self) -> Path:
        if self.folder is None:
            raise RuntimeError("No project folder is open")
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

    def pool_bbox(self, key: PoolKey) -> ps.BBox | None:
        """プールの目録bbox。npyもxyzも読まない（§11.4）。

        未分類プールにはソース**全体**の箱（プールはその部分集合）、個体プールには
        その個体そのものの箱（`_refresh_tree_meta`が編集のたびに測り直す）を返す。
        clip_maskもheight_rangeも反映していないので、**実際に見えている点より広い**。
        ピックのプール単位の棄却（docs/identify_speed_plan.md §4.4）専用で、
        「この箱の外なら1点も無い」という向きにだけ使うこと。
        実測の箱が要るときは`_pool_xyz_bounds`（そちらは1パス測りに行く）。
        """
        kind, ident = key
        entry = (self.meta.sources.get(ident) if kind == POOL_SOURCE
                 else self.meta.trees.get(ident))
        return None if entry is None else entry.bbox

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

        assignment = np.asarray(
            ps.load_source_assignment(folder, self.meta, source_id)).copy()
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
        self._reset_source_view_flags(source_id)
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
        self._vis_cache.pop((POOL_SOURCE, source_id), None)
        self._xyz_cache.pop((POOL_SOURCE, source_id), None)
        self._novh_cache.pop((POOL_SOURCE, source_id), None)
        # eye / lock はロード済みプールに紐づく（docs/unload_visibility_reset_plan.md §1）
        self.view_state["source_visible"].pop(source_id, None)
        self.view_state["source_locked"].pop(source_id, None)
        self.view_state["clip_history"].clear()
        self._update_visible_indices()

    def load_tree(self, tree_id: int):
        """data/trees/<tid>/<ref>/ の3ファイルをそのまま個体プールへ載せる（§6.2）。"""
        if tree_id in self.loaded_trees:
            return
        folder = self._require_folder()
        xyz, source_id_arr, local_id_arr = ps.load_tree_arrays(folder, self.meta, tree_id)
        self.loaded_trees[tree_id] = TreePool(
            xyz=np.ascontiguousarray(xyz, dtype=np.float64),
            source_id=np.ascontiguousarray(source_id_arr, dtype=np.uint16),
            local_id=np.ascontiguousarray(local_id_arr, dtype=np.int32),
        )
        self._init_tree_state(tree_id)
        self._reset_tree_view_flags(tree_id)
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
                f"Tree {self.meta.trees[tree_id].name} has unsaved changes. "
                "Save first."
            )
        del self.loaded_trees[tree_id]
        self.view_state["clip_mask"].pop((POOL_TREE, tree_id), None)
        self._vis_cache.pop((POOL_TREE, tree_id), None)
        self._xyz_cache.pop((POOL_TREE, tree_id), None)
        self._novh_cache.pop((POOL_TREE, tree_id), None)
        # eye / lock はロード済みプールに紐づく（docs/unload_visibility_reset_plan.md §1）
        self.view_state["tree_visible"].pop(tree_id, None)
        self.view_state["tree_locked"].pop(tree_id, None)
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
            if mask is None or not shown:
                return
            c = self._vis_cache.get(key)
            if c is not None and c[0] is xyz and c[1] is mask and c[2] == height_range:
                idx = c[3]  # ヒット: 前回と同じndarrayオブジェクトを返す
            else:
                idx = np.flatnonzero(mask)
                if height_range is not None:
                    z = xyz[idx, 2]
                    idx = idx[(z >= height_range[0]) & (z <= height_range[1])]
                self._vis_cache[key] = (xyz, mask, height_range, idx)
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

    def _visible_masks(self):
        """eye ONかつロード済みのプールについて (key, clip_mask) を順に返す。

        _update_visible_indices の _add と同じ絞り込み条件（height_range を除く）。
        条件を変えるときは4か所（_update_visible_indices / visible_xyz_bounds /
        visible_indices_ignoring_height / visible_pool_z_bounds）を必ず一緒に直すこと
        （docs/height_clip_visible_extent_plan.md §3.2、docs/height_clip_bottom_bar_plan.md §2.6、
        docs/height_clip_edit_polish_plan.md §4.4.1）。
        """
        clip_mask = self.view_state["clip_mask"]
        for source_id in self.loaded_sources:
            if self.view_state["source_visible"].get(source_id, True):
                key = (POOL_SOURCE, source_id)
                mask = clip_mask.get(key)
                if mask is not None:
                    yield key, mask
        for tree_id in self.loaded_trees:
            if self.view_state["tree_visible"].get(tree_id, True):
                key = (POOL_TREE, tree_id)
                mask = clip_mask.get(key)
                if mask is not None:
                    yield key, mask

    def _pool_xyz_bounds(self, key: PoolKey, mask: np.ndarray
                         ) -> tuple[float, float, float, float, float, float] | None:
        """プール1つ分の実測XYZ範囲 (x_min, x_max, y_min, y_max, z_min, z_max)。残る点が0ならNone。

        `_xyz_cache` が `is` 判定で当たる。不変条件V（配列は差し替える、in-placeで書き換えない）
        の上に乗っているので、clip_mask/xyzが差し替われば自動的に外れる。

        min/maxは列ごと（`pts[:,i].min()`）に取る。`axis=0` でまとめて取るより**5〜7倍速い**
        （C連続な(N,3)は内側次元が3しかなく、numpyの縮約ループが効かないため、
        docs/height_clip_edit_polish_plan.md §3.2）。**axis=0 へ戻さないこと。**
        """
        xyz = self.pool_xyz(key)
        c = self._xyz_cache.get(key)
        if c is not None and c[0] is xyz and c[1] is mask:
            return c[2]

        pts = xyz if mask.all() else xyz[mask]  # クリップ無しならgatherコピーを作らない
        if len(pts) == 0:
            bounds = None
        else:
            lo, hi = _xyz_minmax(pts)
            bounds = (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])
        self._xyz_cache[key] = (xyz, mask, bounds)
        return bounds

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
            mask = mask.copy()  # 不変条件V: in-placeで書き換えず差し替える（§4.1）
            mask[removed] = False
            clip_mask[key] = mask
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
            mask = mask.copy()  # 不変条件V: in-placeで書き換えず差し替える（§4.1）
            mask[removed] = True
            clip_mask[key] = mask
        self._update_visible_indices()
        return True

    def reset_clip(self):
        """ロード済みの全プールを表示に戻す。"""
        self.view_state["clip_history"].clear()
        self._vis_cache.clear()  # clip_maskを全部作り直すので明示的に捨てる（自動的にも外れる）
        self._novh_cache.clear()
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
        # まだディスクに版が無いのでrefはセンチネル。保存時にその世代のrev IDへ差し替わる
        self.meta.trees[tree_id] = TreeEntry(
            name=name, ref=ps.UNWRITTEN_REF, n_points=0, sources={},
            bbox=((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        )
        self._refresh_tree_meta(tree_id)
        self._init_tree_state(tree_id)
        self._reset_tree_view_flags(tree_id)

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

    def unassign_tree(self, tree_id: int) -> bool:
        """個体を削除し、その全点を由来ソースの未分類点へ戻す（§6.4の3行目）。

        点が「未分類になる」の実体は assignment が 0 に戻ることであり、未分類プールは
        その射影に過ぎない。したがって由来ソースがロード済みならプールへ追加し、
        未ロードなら pending に積むだけでよい（次の load_source が pending を適用して
        から ==0 を取るため、自然に未分類点として現れる）。

        個体プールが source_id / local_id を自分で持っているため、**由来ソースを1つも
        ロードしていなくても実行できる**（§7.2 と同じ性質）。個体そのものは local_id が
        要るので、未ロードならここでロードする（load_treeは冪等）。

        奪われた点は元の持ち主へは戻らない。個体Bが個体Aから奪った点を含む場合、
        Bを戻すとその点は未分類（0）になり、Aには帰らない。「un-assign」の意味どおり。

        目録から個体の行が消えるため、反映には新しい世代が必要になる。規則は
        `rename_tree` と同じ（v3 §5.6 / §5.7）:
          - 未保存の変更が残らない場合（0点の個体）… その場で目録だけの世代を作る
          - 未保存の変更がある場合 … 次の save() に相乗りさせる

        tree_id は欠番のまま残す（next_tree_id を戻さない）。1つ前の世代の目録が
        同じIDで別のデータを指しているため、再利用すると切り戻しが壊れる。

        `meta.trees`からの削除は`self.meta`を直接書き換えるため、そのままでは
        `_commit_generation`が返す`prev_cat`（=次のコミット時点の`self.meta`）まで
        削除済みになり、ゴミ回収が「1つ前の世代もこの個体を参照していた」ことを
        見失って実データを1世代早く消してしまう。削除した`TreeEntry`は
        `_unassigned_tree_snapshot`に退避し、`_commit_generation`側で`prev_cat`にだけ
        一時的に戻す（v3 §5.7、docs/unassign_tree_plan.md §2）。

        Returns
        -------
        その場で新しい世代を作ったか（Falseなら次回の保存に載る）
        """
        self.load_tree(tree_id)  # local_id が要る。ロード済みなら何もしない
        pool = self.loaded_trees[tree_id]

        for sid in np.unique(pool.source_id):
            sid = int(sid)
            rows = pool.source_id == sid
            local_ids = pool.local_id[rows]
            self._record_pending(sid, local_ids, 0)
            if sid in self.meta.sources:
                # 保存時に書いた配列から数え直されるが、保存までの右パネル表示のために合わせる
                self.meta.sources[sid].n_assigned -= int(len(local_ids))
            src = self.loaded_sources.get(sid)
            if src is None:
                continue  # 未ロード。pendingだけで足りる
            key = (POOL_SOURCE, sid)
            mask = self.view_state["clip_mask"].get(key)
            if mask is None:
                mask = np.ones(len(src.xyz), dtype=bool)
            # clip_mask は追加前の長さで作ってから連結する（順序を逆にすると長さがずれる）
            self.view_state["clip_mask"][key] = np.concatenate(
                [mask, np.ones(len(local_ids), dtype=bool)])
            src.xyz = np.vstack([src.xyz, pool.xyz[rows]])
            src.local_id = np.concatenate([src.local_id, local_ids]).astype(np.int32)

        del self.loaded_trees[tree_id]
        self._unassigned_tree_snapshot[tree_id] = self.meta.trees[tree_id]
        del self.meta.trees[tree_id]
        self.dirty_trees.discard(tree_id)  # 外さないと save() が「ロードされていない」で落ちる
        self.view_state["clip_mask"].pop((POOL_TREE, tree_id), None)
        self._vis_cache.pop((POOL_TREE, tree_id), None)
        self._xyz_cache.pop((POOL_TREE, tree_id), None)
        self._novh_cache.pop((POOL_TREE, tree_id), None)
        self.view_state["tree_visible"].pop(tree_id, None)
        self.view_state["tree_locked"].pop(tree_id, None)
        self.tree_colors.pop(tree_id, None)
        # プール構成が変わりUndoの差分が意味を失うため履歴を捨てる（create_treeと同じ扱い）
        self.view_state["clip_history"].clear()
        self._update_visible_indices()

        if self.folder is None or self.has_unsaved_changes():
            return False
        prev_cat = self._commit_generation(ps.new_rev_id(self.meta.rev))
        self._collect_garbage(prev_cat)
        return True

    def delete_source(self, source_id: int):
        """全点が未分類のソースを目録から取り除く（v3 §5.8）。

        個体から1点も参照されていないソースに限るので、個体・assignmentの整合性
        （不変条件4〜6）に影響しない。未保存の変更があると`n_assigned`がまだ保存値
        ではなく判定が信用できないため、`import_las_files`と同じく拒否する。

        削除は常に**その場で**目録だけの世代を作って確定させる。`self.meta`には
        コミットが成功するまで触れず、ソースを抜いた`sources`を`_commit_generation`へ
        渡すので、`prev_cat`（=コミット前の`self.meta`）はそのソースを参照したまま残る。
        したがって`unassign_tree`のような退避は要らず、ゴミ回収は`data/sources/<sid>/`
        と`raw/sources/<sid>/`を1世代のあいだ残す（戻せるのは1世代だけ）。
        失敗した場合はディスクもメモリも呼び出し前のまま。

        source_id は欠番のまま残す（next_source_id を戻さない、`unassign_tree`と同じ理由）。
        ロード中なら、コミットの後でアンロードする。

        Raises
        ------
        ValueError : 目録に無い / 未保存の変更がある / 分類済みの点がある
        """
        self._require_folder()
        entry = self.meta.sources.get(source_id)
        if entry is None:
            raise ValueError(f"Source {source_id} is not in the catalog")
        if self.has_unsaved_changes():
            raise ValueError("There are unsaved changes. Save before deleting a source.")
        if entry.n_assigned > 0 or any(
                t.sources.get(source_id, 0) > 0 for t in self.meta.trees.values()):
            raise ValueError(
                f"Source {entry.name} has {entry.n_assigned:,} point(s) assigned to trees."
            )

        sources = {sid: s for sid, s in self.meta.sources.items() if sid != source_id}
        prev_cat = self._commit_generation(ps.new_rev_id(self.meta.rev), sources=sources)

        # 未分類プールは pending が無いので破棄して失うものは無い
        self.unload_source(source_id)
        self.source_colors.pop(source_id, None)
        self._collect_garbage(prev_cat)

    def rename_tree(self, tree_id: int, new_name: str) -> bool:
        """個体名を変更する。npyには一切触れない（v3 §5.6）。

        目録は不変なので、リネームの反映にも新しい世代の作成が必要になる。ただし
        書くのは目録だけで、すべてのオブジェクトの`ref`は前の世代から引き継がれるため
        データの書き込みはゼロである。

        - **未保存の変更がない** … その場で目録だけの新しい世代を作る
        - **未保存の変更がある** … 次の保存に相乗りさせる（目録のサマリがnpyより
          先に進むのを防ぐため）

        Returns
        -------
        新しい世代を作ったか（Falseなら次回の保存に載る）
        """
        self.meta.trees[tree_id].name = new_name
        if self.folder is None or self.has_unsaved_changes():
            return False
        prev_cat = self._commit_generation(ps.new_rev_id(self.meta.rev))
        self._collect_garbage(prev_cat)
        return True

    def set_source_color(self, source_id: int, color: list[float]):
        self.source_colors[source_id] = list(color)

    def set_tree_color(self, tree_id: int, color: list[float]):
        self.tree_colors[tree_id] = list(color)

    # ──────────────────────────────────────
    # 保存（§7.1〜7.3）
    # ──────────────────────────────────────

    def has_unsaved_changes(self) -> bool:
        return bool(self.pending or self.dirty_trees)

    def save(self) -> bool:
        """変更されたオブジェクトだけを新しい版として書き、1つの世代を作る（v3 §5.2）。

        手順:
          1. 新しいrev ID `R` を採番する
          2. `dirty_trees` の各個体を `data/trees/<tid>/R/` へ書く。個体はロード中にしか
             変更されず、ロード中は全点がメモリにあるので全書き換えでよい
          3. `pending` の各ソースについて、現在の版の `assignment.npy` を読んで
             scatter writeし、`data/sources/<sid>/R/assignment.npy` へ書く。
             **対象ソースがロードされていなくても実行できる**（個体が source_id /
             local_id を持っているため）
          4. 触れなかったオブジェクトの `ref` はそのまま書き写して `revs/R.json` を書く
          5. `project.json` を差し替える ← ★ コミット点（ここ1回だけ）
          6. `pending` / `dirty_trees` をクリアする
          7. ゴミ回収（失敗は無視する）

        **既存のファイルには一切触れない**ので、5 より前で中断してもディスクの状態は
        まったく変わらず、書きかけのファイルはどちらの目録にも載らない孤児として残る
        だけである（次回のゴミ回収で消える）。

        Returns
        -------
        新しい世代を作ったか（変更が無ければ何も書かずFalse）
        """
        folder = self._require_folder()
        if not self.has_unsaved_changes():
            return False  # 変更なし: 新しい世代を作らない（§5.2）

        rev = ps.new_rev_id(self.meta.rev)
        new_sources = dict(self.meta.sources)
        new_trees = dict(self.meta.trees)

        # 2. dirtyな個体を書く。サマリ（n_points/sources/bbox）は編集時点で
        #    _refresh_tree_meta が更新済みなので、refだけを新しい版に差し替える
        for tree_id in sorted(self.dirty_trees):
            pool = self.loaded_trees.get(tree_id)
            if pool is None:
                # 個体はロード中にしか編集されないため、ここに来るのは実装バグ
                raise RuntimeError(f"Tree {tree_id} has unsaved changes but is not loaded")
            ps.write_tree_arrays(folder, tree_id, rev,
                                 pool.xyz, pool.source_id, pool.local_id)
            new_trees[tree_id] = replace(self.meta.trees[tree_id], ref=rev)

        # 3. assignmentの書き戻し。n_assignedは書いた配列から数え直す（こちらが正）
        for source_id, edits in self.pending.items():
            assignment = np.asarray(
                ps.load_source_assignment(folder, self.meta, source_id)).copy()
            for local_ids, tree_id in edits:
                assignment[local_ids] = tree_id
            ps.write_source_assignment(folder, source_id, rev, assignment)
            new_sources[source_id] = replace(
                self.meta.sources[source_id], ref=rev,
                n_assigned=int(np.count_nonzero(assignment > 0)),
            )

        # 4-5. 目録 → ポインタ（★コミット点）
        prev_cat = self._commit_generation(rev, sources=new_sources, trees=new_trees)

        # 6.
        self.pending = {}
        self.dirty_trees = set()

        # 7.
        self._collect_garbage(prev_cat)
        return True

    # ──────────────────────────────────────
    # 世代の確定とゴミ回収（v3 §5.2 手順4-5, §5.4）
    # ──────────────────────────────────────

    def _commit_generation(self, rev: str,
                           sources: dict[int, SourceEntry] | None = None,
                           trees: dict[int, TreeEntry] | None = None) -> Catalog | None:
        """新しい目録を書き`project.json`を置換して世代を確定させる（§5.2 手順4-5）。

        目録は差分ではなくその世代の完全な状態なので（§4.4）、変更のなかった
        オブジェクトのエントリも前の世代からそのまま書き写す。`sources`/`trees`を
        省略すると現在のものをそのまま引き継ぐ（＝データを書かない、リネームのみの世代）。

        成功した場合だけ`self.meta`を新しい目録へ差し替え、**1つ前の目録を返す**
        （ゴミ回収が参照集合を組み立てるのに要る）。
        """
        folder = self._require_folder()
        parent = self.meta.rev if self.meta.rev != ps.UNWRITTEN_REF else None
        new_cat = Catalog(
            rev=rev,
            parent=parent,
            created_at=ps.utc_now_iso(),
            next_source_id=self.meta.next_source_id,
            next_tree_id=self.meta.next_tree_id,
            sources=dict(self.meta.sources) if sources is None else sources,
            trees=dict(self.meta.trees) if trees is None else trees,
        )
        ps.commit_catalog(folder, new_cat, prev_rev=parent)  # ★ コミット点
        prev_cat = self.meta
        if self._unassigned_tree_snapshot:
            # unassign_treeがmeta.treesから直接取り除いた個体を、GCの参照集合計算のためだけ
            # prev_cat側に一時的に戻す（new_catには含めないので削除自体はそのまま効く）。
            # 復元しないと、その個体の実データが1世代早く回収されてしまう
            # （docs/unassign_tree_plan.md §2）
            prev_cat = replace(prev_cat, trees={**prev_cat.trees, **self._unassigned_tree_snapshot})
            self._unassigned_tree_snapshot = {}
        self.meta = new_cat
        return prev_cat if parent is not None else None

    def _collect_garbage(self, prev_cat: Catalog | None):
        """現在の世代と1つ前から参照されない版を削除する（§5.4）。

        **失敗は無視する。** 削除できなかったものは参照されないファイルとして残るだけで
        正しさには影響せず、次回に再試行される。`raw/`の孤児は削除せず、
        `orphan_raw_source_ids`に記録して呼び出し側の報告に委ねる。

        1つ前の目録が読めなかった場合（prev_catがNoneでmeta.parentが有る）は、
        保持すべき版が分からないためゴミ回収そのものを見送る。誤って
        「1つ前の世代で開く」復旧手段を消してしまわないため。
        """
        if self.folder is None:
            return
        if prev_cat is None and self.meta.parent is not None:
            return
        try:
            self.orphan_raw_source_ids = ps.collect_garbage(self.folder, self.meta, prev_cat)
        except Exception:
            pass
