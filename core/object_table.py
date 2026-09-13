"""
object_table.py
================
Advanceテーブル群が並べる1行ぶんの値を組み立てるGUI非依存の純関数。
目録（core.project_store.Catalog）から組み立てる系統（`build_source_rows` /
`build_tree_rows`、docs/advance_table_plan.md §4.3）と、いまメモリにあるプールの
実測から組み立てる系統（`build_loaded_rows`、docs/loaded_advance_table_plan.md §4.1）
の2つがある。

どちらも「`.npy` を一切開かない」「Qt を import しない」性質は変わらない。
目録系はキャッシュだけを見るので未ロードの行も同じ情報量で並ぶ
（docs/data_structure.md §11.2）。プール系は逆に、いまロードされている
（＝メモリにある）ものだけを実測するので未保存の編集も値に出る
（docs/loaded_advance_table_plan.md §1.1）。ロード状態・未保存フラグは
メモリ側の状態なのでここには含めず、ダイアログがTreeStoreへ直接聞く（§4.4）。

関数一覧：
──────────────────────────────────────
estimate_source_bytes ：　そのソースの未分類点をロードしたときのメモリ増分(byte)
estimate_tree_bytes   ：　その個体をロードしたときのメモリ増分(byte)
format_bytes          ：　byteを "1.2 GB" / "340 MB" のように整形する
build_source_rows     ：　目録の全ソースをSourceRowへ畳む（source_id昇順）
build_tree_rows       ：　目録の全個体をTreeRowへ畳む（tree_id昇順）
build_loaded_rows     ：　ロード済みプールをLoadedRowへ畳む（ident昇順、docs/loaded_advance_table_plan.md §4.1）
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core.project_store import BBox, Catalog


# メモリ見積もりの係数（docs/data_structure.md §10、TreeStoreのSourcePool/TreePoolのdtype）。
# 推測ではなく実際のdtypeサイズから: xyz float64=24B, local_id int32=4B, source_id uint16=2B
# ui/adjacent_load_dialog.py から移設（docs/advance_table_plan.md §4.6。定義はここ1つだけ）
SOURCE_BYTES_PER_POINT = 28  # 未分類点: xyz(24) + local_id(4)
TREE_BYTES_PER_POINT = 30    # 個体点  : xyz(24) + source_id(2) + local_id(4)


@dataclass(frozen=True)
class SourceRow:
    source_id: int
    name: str            # 目録のファイル名（拡張子つき）
    n_points: int        # 全点数
    n_unassigned: int    # n_points - n_assigned（ロードされる点数）
    unclassified_pct: float   # 0.0〜100.0。n_points==0 なら 0.0
    n_trees: int         # このソースを由来に持つ個体の数
    size_x: float        # bboxの辺長(m)
    size_y: float
    size_z: float
    center_x: float      # bbox中心(m)。タイルの位置合わせ用
    center_y: float
    est_bytes: int       # ロード時のメモリ増分
    ref: str             # このソースのassignment.npyを書いた世代のrev ID


@dataclass(frozen=True)
class TreeRow:
    tree_id: int
    name: str
    n_points: int
    n_source_ids: int        # len(entry.sources)
    main_source_name: str    # 最大寄与のソース名（拡張子を落とす）。sourcesが空なら ""
    main_source_pct: float   # その寄与率(%)。sourcesが空なら 0.0
    size_x: float
    size_y: float
    size_z: float
    center_x: float
    center_y: float
    est_bytes: int
    ref: str


def estimate_source_bytes(n_unassigned: int) -> int:
    """未分類点をロードしたときのメモリ増分(byte)。"""
    return n_unassigned * SOURCE_BYTES_PER_POINT


def estimate_tree_bytes(n_points: int) -> int:
    """個体をロードしたときのメモリ増分(byte)。"""
    return n_points * TREE_BYTES_PER_POINT


def format_bytes(n: int) -> str:
    """byteを "1.2 GB" / "340 MB" / "512 KB" のように整形する。1KB未満はB表記。"""
    value = float(n)
    for unit, size in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if value >= size:
            return f"{value / size:.1f} {unit}"
    return f"{int(value)} B"


def _size_and_center(bbox: BBox) -> tuple[float, float, float, float, float]:
    (x0, y0, z0), (x1, y1, z1) = bbox
    return (x1 - x0, y1 - y0, z1 - z0, (x0 + x1) / 2, (y0 + y1) / 2)


def build_source_rows(cat: Catalog) -> list[SourceRow]:
    """目録の全ソースをSourceRowへ畳む（source_id昇順）。npyは読まない。"""
    n_trees_by_source: dict[int, int] = {}
    for tree in cat.trees.values():
        for sid in tree.sources:
            n_trees_by_source[sid] = n_trees_by_source.get(sid, 0) + 1

    rows: list[SourceRow] = []
    for source_id in sorted(cat.sources):
        entry = cat.sources[source_id]
        n_unassigned = entry.n_points - entry.n_assigned
        pct = (0.0 if entry.n_points == 0
               else float(n_unassigned) / entry.n_points * 100)
        size_x, size_y, size_z, center_x, center_y = _size_and_center(entry.bbox)
        rows.append(SourceRow(
            source_id=source_id,
            name=entry.name,
            n_points=entry.n_points,
            n_unassigned=n_unassigned,
            unclassified_pct=pct,
            n_trees=n_trees_by_source.get(source_id, 0),
            size_x=size_x, size_y=size_y, size_z=size_z,
            center_x=center_x, center_y=center_y,
            est_bytes=estimate_source_bytes(n_unassigned),
            ref=entry.ref,
        ))
    return rows


def _main_source(cat: Catalog, sources: dict[int, int]) -> tuple[str, float]:
    """寄与最大のソース名（拡張子を落とした形）と寄与率(%)。

    同数のときは`source_id`の小さい方を選ぶ（`max`の安定性に頼らず明示的に決める）。
    `sources`が空なら`("", 0.0)`。目録に無い`source_id`が混じっていても落ちず`f"#{sid}"`。
    """
    if not sources:
        return "", 0.0
    total = sum(sources.values())
    best_sid = min(sources, key=lambda sid: (-sources[sid], sid))
    if best_sid in cat.sources:
        name = Path(cat.sources[best_sid].name).stem
    else:
        name = f"#{best_sid}"
    pct = 0.0 if total == 0 else float(sources[best_sid]) / total * 100
    return name, pct


def build_tree_rows(cat: Catalog) -> list[TreeRow]:
    """目録の全個体をTreeRowへ畳む（tree_id昇順）。npyは読まない。"""
    rows: list[TreeRow] = []
    for tree_id in sorted(cat.trees):
        entry = cat.trees[tree_id]
        main_name, main_pct = _main_source(cat, entry.sources)
        size_x, size_y, size_z, center_x, center_y = _size_and_center(entry.bbox)
        rows.append(TreeRow(
            tree_id=tree_id,
            name=entry.name,
            n_points=entry.n_points,
            n_source_ids=len(entry.sources),
            main_source_name=main_name,
            main_source_pct=main_pct,
            size_x=size_x, size_y=size_y, size_z=size_z,
            center_x=center_x, center_y=center_y,
            est_bytes=estimate_tree_bytes(entry.n_points),
            ref=entry.ref,
        ))
    return rows


@dataclass(frozen=True)
class LoadedRow:
    """ロード済みテーブルの1行（docs/loaded_advance_table_plan.md §4.1）。

    値はすべてメモリ上のプールの実測で、目録の値は一切混ざらない。未保存の編集は
    プールに反映済みなので、この行はディスクではなく「いまの状態」を表す（§1.1）。
    """
    ident: int           # source_id または tree_id
    name: str            # 目録の名前（ソースは拡張子つき。stemにするのはui側）
    n_points: int        # len(pool.xyz)。ソース=未分類点、個体=全点
    size_x: float        # 実測bboxの辺長(m)。0点のプールでは 0.0
    size_y: float
    size_z: float
    center_x: float      # 実測bboxの中心(m)。0点のプールでは 0.0
    center_y: float


def build_loaded_rows(pool_xyz: dict[int, np.ndarray],
                       names: dict[int, str]) -> list[LoadedRow]:
    """ロード済みプールをLoadedRowへ畳む（ident昇順）。

    `pool_xyz` は {source_id: SourcePool.xyz} または {tree_id: TreePool.xyz}。
    TreeStore もQtも受け取らないので、小さなndarrayを手で組めばテストできる。

    0点のプールでは min/max が ValueError になる（§3.3）ため、サイズ・中心は 0.0 とする。
    `names` に無い ident は `f"#{ident}"` にフォールバックする（落とさない）。
    """
    rows: list[LoadedRow] = []
    for ident in sorted(pool_xyz):
        xyz = pool_xyz[ident]
        name = names.get(ident, f"#{ident}")
        if len(xyz) == 0:
            size_x = size_y = size_z = center_x = center_y = 0.0
        else:
            lo = xyz.min(axis=0)
            hi = xyz.max(axis=0)
            bbox = ((float(lo[0]), float(lo[1]), float(lo[2])),
                    (float(hi[0]), float(hi[1]), float(hi[2])))
            size_x, size_y, size_z, center_x, center_y = _size_and_center(bbox)
        rows.append(LoadedRow(
            ident=ident,
            name=name,
            n_points=len(xyz),
            size_x=size_x, size_y=size_y, size_z=size_z,
            center_x=center_x, center_y=center_y,
        ))
    return rows
