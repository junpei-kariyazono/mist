"""
adjacency.py
============
プロジェクトパネルの行から「隣接ソース・個体も一緒にロード」するための、
目録のbboxだけを見るGUI非依存の純関数（docs/adjacent_load_plan.md §2, §3.1）。

`core.project_store.Catalog` のbboxキャッシュだけを見る。実点群のnpyファイルは
一切読まない。これはロード状態への依存を断つための機能の成立条件であって、
性能上の配慮ではない（docs/data_structure.md §8.5、計画§2.1）。距離はXY水平のみで、
2つのbboxの水平方向の隙間のユークリッド距離（計画§2.2）。Zは式に出てこない。

関数一覧：
──────────────────────────────────────
bbox_gap_xy             ：　2つのbboxの水平方向の隙間（ユークリッド距離）。重なっていれば0.0。Zは無視する
find_adjacent           ：　起点(kind, ident)から水平距離distance以内のソース・個体を返す（計画§2.2）。
                          目録のbboxのみを見る。npyは読まない
source_remaining_points ：　そのソースの未分類点数（n_points - n_assigned）。目録のキャッシュのみ、
                          npyは読まない（隣接スキップ計画§3.1）
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from core.project_store import BBox, Catalog, SourceEntry


@dataclass(frozen=True)
class AdjacentItem:
    kind: str          # "source" | "tree"
    ident: int
    gap: float | None  # 水平距離。所属ソース・起点自身はNone
    reason: str        # "origin" | "parent" | "adjacent"


def bbox_gap_xy(a: BBox, b: BBox) -> float:
    """2つのbboxの水平方向の隙間（ユークリッド距離）。重なっていれば0.0。Zは無視する（計画§2.2）。

    軸ごとに `gap <= d` を見るチェビシェフ距離ではなく、`hypot(gap_x, gap_y)` を返す
    （斜め方向で最大√2·dまで拾ってしまうことを避けるため、計画§2.2）。
    """
    gap_x = max(0.0, b[0][0] - a[1][0], a[0][0] - b[1][0])
    gap_y = max(0.0, b[0][1] - a[1][1], a[0][1] - b[1][1])
    return math.hypot(gap_x, gap_y)


def _bbox_of(meta: Catalog, kind: str, ident: int) -> BBox | None:
    entry = meta.sources.get(ident) if kind == "source" else meta.trees.get(ident)
    return entry.bbox if entry is not None else None


def _name_of(meta: Catalog, item: AdjacentItem) -> str:
    return meta.sources[item.ident].name if item.kind == "source" else meta.trees[item.ident].name


def find_adjacent(meta: Catalog, kind: str, ident: int, distance: float) -> list[AdjacentItem]:
    """起点(kind, ident)から水平距離distance以内にあるソース・個体を返す（計画§2.2）。

    - 起点自身は reason="origin" で先頭に入る
    - 起点が個体なら、その個体が属するソース（`TreeEntry.sources` のキー）は距離に
      関係なく reason="parent" で入る（計画§2.3。境界の切り直しには未分類プールが要る
      ため、所属は幾何ではなく判定なしで含める）
    - 残りは reason="adjacent"。gap昇順、同値は名前順（計画§2.2）
    - 目録のbboxのみを見る。npyは読まない（計画§2.1）
    - 起点がmetaに存在しない場合（空の目録を含む）は空リストを返す。例外は送出しない
    """
    origin_bbox = _bbox_of(meta, kind, ident)
    if origin_bbox is None:
        return []

    result: list[AdjacentItem] = [AdjacentItem(kind=kind, ident=ident, gap=None, reason="origin")]

    excluded_source_ids = {ident} if kind == "source" else set()
    excluded_tree_ids = {ident} if kind == "tree" else set()

    if kind == "tree":
        parent_items = [
            AdjacentItem(kind="source", ident=sid, gap=None, reason="parent")
            for sid in meta.trees[ident].sources if sid in meta.sources
        ]
        parent_items.sort(key=lambda it: _name_of(meta, it))
        result.extend(parent_items)
        excluded_source_ids |= {it.ident for it in parent_items}

    adjacent_items: list[AdjacentItem] = []
    for sid, entry in meta.sources.items():
        if sid in excluded_source_ids:
            continue
        gap = bbox_gap_xy(origin_bbox, entry.bbox)
        if gap <= distance:
            adjacent_items.append(AdjacentItem(kind="source", ident=sid, gap=gap, reason="adjacent"))
    for tid, entry in meta.trees.items():
        if tid in excluded_tree_ids:
            continue
        gap = bbox_gap_xy(origin_bbox, entry.bbox)
        if gap <= distance:
            adjacent_items.append(AdjacentItem(kind="tree", ident=tid, gap=gap, reason="adjacent"))

    adjacent_items.sort(key=lambda it: (it.gap, _name_of(meta, it)))
    result.extend(adjacent_items)
    return result


def source_remaining_points(entry: SourceEntry) -> int:
    """そのソースの未分類点数（目録のキャッシュだけで求まる、npyは読まない）。

    `n_assigned` は個体の作成・削除のたびにその場で更新され、保存時に書いた配列から
    数え直される（core/tree_store.py の create_tree / unassign_tree / save）。そのため
    この値が0であることと、`TreeStore.load_source` が作る未分類プールが空であることは、
    未保存のpendingが残っていても一致する（隣接スキップ計画§2.3）。
    """
    return entry.n_points - entry.n_assigned
