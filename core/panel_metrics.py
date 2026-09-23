"""
panel_metrics.py
================
右パネル（プロジェクト／ロード済み）の行の右端に出す値を、プロパティ名 → 値の
辞書に畳むGUI非依存の純関数（docs/panel_metric_column_plan.md §4.1）。

Qt も core.tree_store.TreeStore も import しない（`tests/` の「core/ のみを
ユニットテストする」方針に載せるため）。未分類%の式はここでは書き直さない ―
呼び出し側（main.py）が TreeStore.unclassified_percent() の結果をそのまま渡す
（core.object_table.build_source_rows と合わせて同じ式が3つに増えるのを避ける）。
点数の整形は core.format_utils.format_point_count を使う。

距離（C2C）だけは目録でもプールでもなく、ロード済みAdvanceのC2C計算の結果を
呼び出し側（main.py）が控えたものをそのまま受け取る（docs/c2c_panel_metric_plan.md）。

関数一覧：
──────────────────────────────────────
metric_spec             ：　キーからMetricSpecを引く（未知のキーは先頭のspecを返す）
catalog_source_metrics  ：　目録のSourceEntry群からprog/points/unassignedを組む（未ロードも同じ情報量）
catalog_tree_metrics    ：　目録のTreeEntry群からpointsを組む（prog/unassignedはNone）
pool_metrics            ：　ロード済みプールの実測点数からpointsを組む
                          （unclassified_pctを渡したときだけprogにも値が入る。
                          distancesを渡したときだけdistanceキーが入る、
                          docs/c2c_panel_metric_plan.md §4.1）
loaded_metrics          ：　ロード済みパネルの⇅候補。直近のC2C結果があるときだけ
                          「距離」を末尾に足す（docs/c2c_panel_metric_plan.md §4.1）
format_metric           ：　値を列見出し・行に出す文字列へ整形する（"12.3%" / "5.2M pt" / "対象" / ""）
sorted_ids              ：　行の並び順（旧RightPanel._sorted_ids。プロジェクト/ロード済み
                          計4箇所の呼び出しで共有するためここへ移設、
                          docs/project_panel_treeview_plan.md §4.5）
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from core.format_utils import format_point_count
from core.project_store import Catalog


@dataclass(frozen=True)
class MetricSpec:
    key: str        # 内部キー
    label: str      # 列ヘッダーとメニューに出す名前（ソート矢印はUI側で足す）
    tooltip: str    # 値の出所を書く（列ヘッダーとメニュー項目のツールチップ）


METRIC_PROG = "prog"
METRIC_POINTS = "points"
METRIC_UNASSIGNED = "unassigned"

PROJECT_METRICS: tuple[MetricSpec, ...] = (
    MetricSpec(METRIC_PROG, "Prog.",
               "Share of unassigned points. Comes from the catalog, so it shows for sources that are not loaded."),
    MetricSpec(METRIC_POINTS, "Points",
               "Total points. Comes from the catalog, so it shows for sources that are not loaded."),
    MetricSpec(METRIC_UNASSIGNED, "Unassigned",
               "Number of unassigned points. Comes from the catalog, so it shows for sources that are not loaded."),
)

LOADED_METRICS: tuple[MetricSpec, ...] = (
    MetricSpec(METRIC_PROG, "Prog.",
               "Share of unassigned points. Still the catalog value, not measured from the pool."),
    MetricSpec(METRIC_POINTS, "Points",
               "Points currently in the pool, measured live (includes unsaved edits)."),
)

METRIC_DISTANCE = "distance"

DISTANCE_TARGET = -math.inf      # 「その行が計算の対象だった」ことを表す番兵

DISTANCE_METRIC = MetricSpec(
    METRIC_DISTANCE, "C2C",
    "Shortest C2C distance (m) from the last calculation in the loaded Advance table. "
    "Large clouds are thinned to about 10%, so the value can be an over-estimate. "
    "Cleared when the load set changes.")


def loaded_metrics(distance_available: bool) -> tuple[MetricSpec, ...]:
    """ロード済みパネルの候補。直近のC2C結果があるときだけ末尾に「距離」を足す
    （docs/c2c_panel_metric_plan.md §4.1）。LOADED_METRICS自体は常に2件のまま。"""
    return LOADED_METRICS + (DISTANCE_METRIC,) if distance_available else LOADED_METRICS


def metric_spec(specs: tuple[MetricSpec, ...], key: str) -> MetricSpec:
    """keyに一致するMetricSpecを返す。未知のキーなら先頭のspecを返す（落とさない）。"""
    for spec in specs:
        if spec.key == key:
            return spec
    return specs[0]


def catalog_source_metrics(cat: Catalog,
                            unclassified_pct: dict[int, float],
                            ) -> dict[int, dict[str, float | int | None]]:
    """目録の全ソースについて prog/points/unassigned を組む（未ロードも同じ情報量、§4.1）。"""
    return {
        sid: {
            METRIC_PROG: unclassified_pct.get(sid),
            METRIC_POINTS: entry.n_points,
            METRIC_UNASSIGNED: entry.n_points - entry.n_assigned,
        }
        for sid, entry in cat.sources.items()
    }


def catalog_tree_metrics(cat: Catalog) -> dict[int, dict[str, float | int | None]]:
    """目録の全個体について points を組む。prog/unassignedは個体に無いのでNone。"""
    return {
        tid: {
            METRIC_PROG: None,
            METRIC_POINTS: entry.n_points,
            METRIC_UNASSIGNED: None,
        }
        for tid, entry in cat.trees.items()
    }


def pool_metrics(pool_lens: dict[int, int],
                  unclassified_pct: dict[int, float] | None = None,
                  distances: dict[int, float | None] | None = None,
                  target_ident: int | None = None,
                  ) -> dict[int, dict[str, float | int | None]]:
    """ロード済みプールの実測点数から points を組む（O(1)、len(pool.xyz)をそのまま入れる）。

    unclassified_pct を渡したときだけ prog にも値が入る（ロード済みSourceパネル用）。
    渡さなければ prog は None（ロード済みTreeパネル用。個体はProg.を持たない）。

    distances を渡したときだけ distance キーが入る（直近のC2C計算結果、
    docs/c2c_panel_metric_plan.md §4.1）。渡さなければ "distance" キー自体を
    入れない ―― 未計算なら候補にも値にもならないことをこの型で表す。
    target_ident に一致する ident には DISTANCE_TARGET（対象の番兵）を入れ、
    distances に無い ident（0点プールなど、測れなかった行）には None を入れる。
    """
    metrics = {
        ident: {
            METRIC_PROG: (unclassified_pct.get(ident) if unclassified_pct is not None else None),
            METRIC_POINTS: n,
        }
        for ident, n in pool_lens.items()
    }
    if distances is not None:
        for ident in metrics:
            metrics[ident][METRIC_DISTANCE] = (
                DISTANCE_TARGET if ident == target_ident else distances.get(ident))
    return metrics


def format_metric(key: str, value: float | int | None) -> str:
    """値を列見出し・行に表示する文字列へ整形する。

    None → ""（値の無い行にも空文字のラベルは置くこと、呼び出し側の役割 §4.6の2）。
    prog は 0 なら "Done"、それ以外は "12.3%"。points/unassigned は
    core.format_utils.format_point_count で "5.2M pt" 形式にする。distance は
    対象の番兵なら "対象"、それ以外は "12.345 m"（Advanceテーブルと同じ3桁、
    docs/c2c_panel_metric_plan.md §4.1）。未知のキーは "" 。
    """
    if value is None:
        return ""
    if key == METRIC_PROG:
        return "Done" if value == 0 else f"{value:.1f}%"
    if key in (METRIC_POINTS, METRIC_UNASSIGNED):
        return format_point_count(int(value))
    if key == METRIC_DISTANCE:
        return "Target" if value == DISTANCE_TARGET else f"{value:.3f} m"
    return ""


def sorted_ids(display_names: dict[int, str],
                metrics: dict[int, dict[str, float | int | None]],
                metric_key: str, sort_field: str, ascending: bool) -> list[int]:
    """行の並び順。`metric`指定でも、そのフォルダが選択中のプロパティの値を
    1件も持たないとき（Prog.のTreeなど）は名前順のまま向きだけ従う
    （docs/panel_metric_column_plan.md §1、両パネル4箇所の呼び出しで共通化）。

    値がある行と無い行が混ざるとき（距離：0点プールは値なし、
    docs/c2c_panel_metric_plan.md §4.2）、値の無い行は昇順・降順どちらでも
    末尾に固定し、その中は名前順にする ―― 測れなかった行が「いちばん近い」
    位置に紛れて誤読されるのを防ぐ。既存のプロパティ（全行が値なし／全行が
    値あり）ではこの分岐を通っても結果は変わらない。
    """
    ids = list(display_names)
    if sort_field == "metric":
        values = {i: metrics.get(i, {}).get(metric_key) for i in ids}
        if any(v is not None for v in values.values()):
            present = sorted((i for i in ids if values[i] is not None),
                              key=lambda i: values[i], reverse=not ascending)
            missing = sorted((i for i in ids if values[i] is None),
                              key=lambda i: display_names[i])
            return present + missing
    return sorted(ids, key=lambda i: display_names[i], reverse=not ascending)
