"""
test_panel_metrics.py
======================
core/panel_metrics.py（docs/panel_metric_column_plan.md §4.9、距離まわりは
docs/c2c_panel_metric_plan.md §4.7）のテスト。

目録系（`catalog_source_metrics` / `catalog_tree_metrics`）は `ps.Catalog` /
`ps.SourceEntry` / `ps.TreeEntry` を手で組んで叩く（`tests/test_object_table.py` と
同じ作り）。プール系（`pool_metrics`）は素の dict を渡すだけ。ディスクも TreeStore も
Qt も使わない。
"""

from __future__ import annotations

from core import project_store as ps
from core.panel_metrics import (
    DISTANCE_TARGET, LOADED_METRICS, METRIC_DISTANCE, METRIC_POINTS, METRIC_PROG,
    METRIC_UNASSIGNED, PROJECT_METRICS,
    catalog_source_metrics, catalog_tree_metrics, format_metric, loaded_metrics,
    metric_spec, pool_metrics, sorted_ids,
)


# ──────────────────────────────────────
# 組み立てヘルパー（tests/test_object_table.py と同じ作り）
# ──────────────────────────────────────

def _cat(sources: dict[int, ps.SourceEntry] | None = None,
         trees: dict[int, ps.TreeEntry] | None = None) -> ps.Catalog:
    return ps.Catalog(
        rev="000001-aaaa", parent=None, created_at="2026-09-15T00:00:00Z",
        next_source_id=100, next_tree_id=100,
        sources=sources or {}, trees=trees or {},
    )


_BBOX = ((0.0, 0.0, 0.0), (10.0, 20.0, 5.0))


def _source(name: str, n_points: int = 1000, n_assigned: int = 0) -> ps.SourceEntry:
    return ps.SourceEntry(name=name, ref="000001-aaaa", n_points=n_points,
                           n_assigned=n_assigned, bbox=_BBOX)


def _tree(name: str, n_points: int = 100) -> ps.TreeEntry:
    return ps.TreeEntry(name=name, ref="000001-aaaa", n_points=n_points,
                         sources={}, bbox=_BBOX)


# ──────────────────────────────────────
# 1. catalog_source_metrics：points/unassigned/progの式
# ──────────────────────────────────────

def test_catalog_source_metrics_values():
    cat = _cat(sources={1: _source("a.las", n_points=1000, n_assigned=250)})
    metrics = catalog_source_metrics(cat, {1: 75.0})
    assert metrics[1][METRIC_POINTS] == 1000
    assert metrics[1][METRIC_UNASSIGNED] == 750
    assert metrics[1][METRIC_PROG] == 75.0


# ──────────────────────────────────────
# 2. catalog_source_metrics：目録に無いIDがunclassified_pctに混じっていても落ちない
# ──────────────────────────────────────

def test_catalog_source_metrics_ignores_extra_pct_ids():
    cat = _cat(sources={1: _source("a.las")})
    metrics = catalog_source_metrics(cat, {1: 10.0, 999: 50.0})
    assert set(metrics.keys()) == {1}


# ──────────────────────────────────────
# 3. catalog_tree_metrics：pointsがn_points、prog/unassignedがNone
# ──────────────────────────────────────

def test_catalog_tree_metrics_values():
    cat = _cat(trees={7: _tree("tree_007", n_points=321)})
    metrics = catalog_tree_metrics(cat)
    assert metrics[7][METRIC_POINTS] == 321
    assert metrics[7][METRIC_PROG] is None
    assert metrics[7][METRIC_UNASSIGNED] is None


# ──────────────────────────────────────
# 4. pool_metrics：pointsがプール長。unclassified_pctの有無でprogが変わる
# ──────────────────────────────────────

def test_pool_metrics_points_and_optional_prog():
    metrics = pool_metrics({1: 500, 2: 300})
    assert metrics[1][METRIC_POINTS] == 500
    assert metrics[1][METRIC_PROG] is None
    assert metrics[2][METRIC_POINTS] == 300

    with_pct = pool_metrics({1: 500}, {1: 42.0})
    assert with_pct[1][METRIC_PROG] == 42.0


# ──────────────────────────────────────
# 5. format_metric：各キーの整形と未知キー/Noneの扱い
# ──────────────────────────────────────

def test_format_metric():
    assert format_metric(METRIC_PROG, 0) == "Done"
    assert format_metric(METRIC_PROG, 12.34) == "12.3%"
    assert format_metric(METRIC_POINTS, 5_200_000) == "5.2M pt"
    assert format_metric(METRIC_POINTS, 0) == "0 pt"
    assert format_metric(METRIC_UNASSIGNED, 0) == "0 pt"
    assert format_metric(METRIC_PROG, None) == ""
    assert format_metric("unknown", 123) == ""


# ──────────────────────────────────────
# 6. metric_spec：既知キーで一致するspec、未知キーで先頭のspec
# ──────────────────────────────────────

def test_metric_spec_known_and_unknown_key():
    spec = metric_spec(PROJECT_METRICS, METRIC_POINTS)
    assert spec.key == METRIC_POINTS
    assert spec.label == "Points"

    fallback = metric_spec(PROJECT_METRICS, "unknown")
    assert fallback is PROJECT_METRICS[0]

    fallback_loaded = metric_spec(LOADED_METRICS, "unknown")
    assert fallback_loaded is LOADED_METRICS[0]


# ──────────────────────────────────────
# 7. PROJECT_METRICS/LOADED_METRICSの全keyが、対応するbuilderの返す辞書のキーに含まれている
# ──────────────────────────────────────

def test_all_metric_keys_present_in_builder_output():
    cat = _cat(sources={1: _source("a.las")}, trees={1: _tree("t")})
    source_metrics = catalog_source_metrics(cat, {1: 0.0})
    tree_metrics = catalog_tree_metrics(cat)
    for spec in PROJECT_METRICS:
        assert spec.key in source_metrics[1]
        assert spec.key in tree_metrics[1]

    loaded_source_metrics = pool_metrics({1: 10}, {1: 0.0})
    loaded_tree_metrics = pool_metrics({1: 10})
    for spec in LOADED_METRICS:
        assert spec.key in loaded_source_metrics[1]
        assert spec.key in loaded_tree_metrics[1]

    # 距離ありのロード済み: loaded_metrics(True)の全keyが出力に含まれる（取りこぼし検出、§4.7の6）
    loaded_with_distance = pool_metrics({1: 10}, {1: 0.0}, distances={1: 5.0}, target_ident=None)
    for spec in loaded_metrics(True):
        assert spec.key in loaded_with_distance[1]


# ──────────────────────────────────────
# 8. n_points==0のソース：pointsが0、format_metricが"0 pt"を返し落ちない
# ──────────────────────────────────────

def test_zero_point_source_does_not_crash():
    cat = _cat(sources={1: _source("empty.las", n_points=0, n_assigned=0)})
    metrics = catalog_source_metrics(cat, {1: 0.0})
    assert metrics[1][METRIC_POINTS] == 0
    assert format_metric(METRIC_POINTS, metrics[1][METRIC_POINTS]) == "0 pt"
    assert format_metric(METRIC_PROG, metrics[1][METRIC_PROG]) == "Done"


# ──────────────────────────────────────
# 9. pool_metrics：distancesを渡すと各行にdistanceが入る。渡さなければキー自体が無い
# （docs/c2c_panel_metric_plan.md §4.7の1）
# ──────────────────────────────────────

def test_pool_metrics_distance_key_only_when_distances_given():
    without = pool_metrics({1: 10, 2: 20})
    assert METRIC_DISTANCE not in without[1]
    assert METRIC_DISTANCE not in without[2]

    with_dist = pool_metrics({1: 10, 2: 20}, distances={1: 5.0, 2: 12.0})
    assert with_dist[1][METRIC_DISTANCE] == 5.0
    assert with_dist[2][METRIC_DISTANCE] == 12.0


# ──────────────────────────────────────
# 10. pool_metrics：target_identに指定した行がDISTANCE_TARGET（§4.7の2）
# ──────────────────────────────────────

def test_pool_metrics_target_ident_gets_sentinel():
    metrics = pool_metrics({1: 10, 2: 20}, distances={2: 12.0}, target_ident=1)
    assert metrics[1][METRIC_DISTANCE] == DISTANCE_TARGET
    assert metrics[2][METRIC_DISTANCE] == 12.0


# ──────────────────────────────────────
# 11. pool_metrics：distancesに無いident・値がNoneのidentはNoneで落ちない（0点プール想定、§4.7の3）
# ──────────────────────────────────────

def test_pool_metrics_missing_or_none_distance_is_none():
    metrics = pool_metrics({1: 10, 2: 0, 3: 5}, distances={1: 3.0, 2: None}, target_ident=None)
    assert metrics[1][METRIC_DISTANCE] == 3.0
    assert metrics[2][METRIC_DISTANCE] is None
    assert metrics[3][METRIC_DISTANCE] is None


# ──────────────────────────────────────
# 12. format_metric(METRIC_DISTANCE, ...)：整形（§4.7の4）
# ──────────────────────────────────────

def test_format_metric_distance():
    assert format_metric(METRIC_DISTANCE, 12.3456) == "12.346 m"
    assert format_metric(METRIC_DISTANCE, 0.0) == "0.000 m"
    assert format_metric(METRIC_DISTANCE, DISTANCE_TARGET) == "Target"
    assert format_metric(METRIC_DISTANCE, None) == ""


# ──────────────────────────────────────
# 13. loaded_metrics：Falseで現行の2件と同一、Trueで3件・先頭がProg.・末尾が距離（§4.7の5）
# ──────────────────────────────────────

def test_loaded_metrics_toggle():
    assert loaded_metrics(False) == LOADED_METRICS
    assert len(loaded_metrics(False)) == 2

    with_distance = loaded_metrics(True)
    assert len(with_distance) == 3
    assert with_distance[0].key == METRIC_PROG
    assert with_distance[-1].key == METRIC_DISTANCE


# ──────────────────────────────────────
# 14. sorted_ids：sort_field="name" 昇順・降順（旧RightPanel._sorted_ids、
# docs/project_panel_treeview_plan.md §4.10の1）
# ──────────────────────────────────────

def test_sorted_ids_by_name_ascending_and_descending():
    names = {1: "b", 2: "a", 3: "c"}
    assert sorted_ids(names, {}, METRIC_PROG, "name", True) == [2, 1, 3]
    assert sorted_ids(names, {}, METRIC_PROG, "name", False) == [3, 1, 2]


# ──────────────────────────────────────
# 15. sorted_ids：sort_field="metric" で全行が値を持つ場合（§4.10の2）
# ──────────────────────────────────────

def test_sorted_ids_by_metric_all_present():
    names = {1: "a", 2: "b", 3: "c"}
    metrics = {1: {METRIC_POINTS: 300}, 2: {METRIC_POINTS: 100}, 3: {METRIC_POINTS: 200}}
    assert sorted_ids(names, metrics, METRIC_POINTS, "metric", True) == [2, 3, 1]
    assert sorted_ids(names, metrics, METRIC_POINTS, "metric", False) == [1, 3, 2]


# ──────────────────────────────────────
# 16. sorted_ids：sort_field="metric"で全行が値なし → 名前順のまま向きだけ従う（§4.10の3）
# ──────────────────────────────────────

def test_sorted_ids_by_metric_all_missing_falls_back_to_name():
    names = {1: "b", 2: "a", 3: "c"}
    metrics = {1: {METRIC_PROG: None}, 2: {METRIC_PROG: None}, 3: {METRIC_PROG: None}}
    assert sorted_ids(names, metrics, METRIC_PROG, "metric", True) == [2, 1, 3]
    assert sorted_ids(names, metrics, METRIC_PROG, "metric", False) == [3, 1, 2]


# ──────────────────────────────────────
# 17. sorted_ids：値あり・なしが混ざる → 値なしは昇順・降順どちらでも末尾、
# その中は名前順（§4.10の4）
# ──────────────────────────────────────

def test_sorted_ids_missing_values_sink_to_bottom_in_name_order():
    names = {1: "z", 2: "a", 3: "y", 4: "b"}
    metrics = {
        1: {METRIC_DISTANCE: None}, 2: {METRIC_DISTANCE: 5.0},
        3: {METRIC_DISTANCE: None}, 4: {METRIC_DISTANCE: 2.0},
    }
    # present（値あり）は向きに従う。missing（値なし＝id1,3）はどちら向きでも末尾、
    # その中は名前順（"y" < "z" なので id3 → id1）。
    assert sorted_ids(names, metrics, METRIC_DISTANCE, "metric", True) == [4, 2, 3, 1]
    assert sorted_ids(names, metrics, METRIC_DISTANCE, "metric", False) == [2, 4, 3, 1]


# ──────────────────────────────────────
# 18. sorted_ids：空の辞書で落ちない（§4.10の5）
# ──────────────────────────────────────

def test_sorted_ids_empty_does_not_crash():
    assert sorted_ids({}, {}, METRIC_PROG, "name", True) == []
    assert sorted_ids({}, {}, METRIC_PROG, "metric", True) == []
