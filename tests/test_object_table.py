"""
test_object_table.py
=====================
core/object_table.py（docs/advance_table_plan.md §4.9）のテスト。

`ps.Catalog` / `ps.SourceEntry` / `ps.TreeEntry` を手で組んで純関数を叩く。
`tests/test_adjacency.py` と同じ作り。ディスクも `TreeStore` も使わない。
"""

from __future__ import annotations

from core import project_store as ps
from core.object_table import (
    SOURCE_BYTES_PER_POINT, TREE_BYTES_PER_POINT,
    build_source_rows, build_tree_rows,
)


# ──────────────────────────────────────
# 組み立てヘルパー
# ──────────────────────────────────────

def _cat(sources: dict[int, ps.SourceEntry] | None = None,
         trees: dict[int, ps.TreeEntry] | None = None) -> ps.Catalog:
    return ps.Catalog(
        rev="000001-aaaa", parent=None, created_at="2026-09-13T00:00:00Z",
        next_source_id=100, next_tree_id=100,
        sources=sources or {}, trees=trees or {},
    )


def _source(name: str, bbox: ps.BBox, n_points: int = 1000, n_assigned: int = 0,
            ref: str = "000001-aaaa") -> ps.SourceEntry:
    return ps.SourceEntry(name=name, ref=ref, n_points=n_points,
                           n_assigned=n_assigned, bbox=bbox)


def _tree(name: str, bbox: ps.BBox, sources: dict[int, int] | None = None,
          n_points: int = 100, ref: str = "000001-aaaa") -> ps.TreeEntry:
    return ps.TreeEntry(name=name, ref=ref, n_points=n_points,
                         sources=sources or {}, bbox=bbox)


_BBOX = ((0.0, 0.0, 0.0), (10.0, 20.0, 5.0))  # size (10,20,5), center (5,10)


# ──────────────────────────────────────
# 1. build_source_rowsがsource_id昇順で、件数が目録どおり
# ──────────────────────────────────────

def test_build_source_rows_sorted_by_id():
    cat = _cat(sources={
        3: _source("c.las", _BBOX),
        1: _source("a.las", _BBOX),
        2: _source("b.las", _BBOX),
    })
    rows = build_source_rows(cat)
    assert [r.source_id for r in rows] == [1, 2, 3]
    assert len(rows) == 3


# ──────────────────────────────────────
# 2. unclassified_pctがTreeStore.unclassified_percent()と同じ式
# ──────────────────────────────────────

def test_unclassified_pct_matches_tree_store_formula():
    cat = _cat(sources={1: _source("a.las", _BBOX, n_points=1000, n_assigned=250)})
    rows = build_source_rows(cat)
    assert rows[0].unclassified_pct == 75.0


# ──────────────────────────────────────
# 3. n_points==0のソースでunclassified_pct==0.0（ゼロ除算しない）
# ──────────────────────────────────────

def test_unclassified_pct_zero_points_no_division_error():
    cat = _cat(sources={1: _source("empty.las", _BBOX, n_points=0, n_assigned=0)})
    rows = build_source_rows(cat)
    assert rows[0].unclassified_pct == 0.0


# ──────────────────────────────────────
# 4. n_treesが「そのソースをsourcesに持つ個体」の数
# ──────────────────────────────────────

def test_n_trees_counts_trees_referencing_source():
    cat = _cat(
        sources={1: _source("a.las", _BBOX), 2: _source("b.las", _BBOX)},
        trees={
            10: _tree("tree_010", _BBOX, sources={1: 50}),
            11: _tree("tree_011", _BBOX, sources={1: 30, 2: 20}),
        },
    )
    rows = {r.source_id: r for r in build_source_rows(cat)}
    assert rows[1].n_trees == 2
    assert rows[2].n_trees == 1


# ──────────────────────────────────────
# 5. size_x/size_y/size_zとcenter_x/center_yがbboxどおり
# ──────────────────────────────────────

def test_size_and_center_from_bbox():
    cat = _cat(sources={1: _source("a.las", _BBOX)})
    row = build_source_rows(cat)[0]
    assert row.size_x == 10.0
    assert row.size_y == 20.0
    assert row.size_z == 5.0
    assert row.center_x == 5.0
    assert row.center_y == 10.0


# ──────────────────────────────────────
# 6. est_bytes == n_unassigned * SOURCE_BYTES_PER_POINT（個体はn_points * TREE_…）
# ──────────────────────────────────────

def test_est_bytes_source_and_tree():
    cat = _cat(
        sources={1: _source("a.las", _BBOX, n_points=1000, n_assigned=400)},
        trees={10: _tree("tree_010", _BBOX, n_points=300)},
    )
    source_row = build_source_rows(cat)[0]
    tree_row = build_tree_rows(cat)[0]
    assert source_row.est_bytes == 600 * SOURCE_BYTES_PER_POINT
    assert tree_row.est_bytes == 300 * TREE_BYTES_PER_POINT


# ──────────────────────────────────────
# 7. main_source_nameが最大寄与のソース名（拡張子を落とした形）で、
#    main_source_pctがその割合
# ──────────────────────────────────────

def test_main_source_is_largest_contributor():
    cat = _cat(
        sources={1: _source("ground.las", _BBOX), 2: _source("canopy.laz", _BBOX)},
        trees={10: _tree("tree_010", _BBOX, sources={1: 30, 2: 70})},
    )
    row = build_tree_rows(cat)[0]
    assert row.main_source_name == "canopy"
    assert row.main_source_pct == 70.0


# ──────────────────────────────────────
# 8. 寄与が同数のときはsource_idの小さい方が選ばれる（決定的であること）
# ──────────────────────────────────────

def test_main_source_tie_breaks_by_smaller_source_id():
    cat = _cat(
        sources={1: _source("a.las", _BBOX), 2: _source("b.las", _BBOX)},
        trees={10: _tree("tree_010", _BBOX, sources={2: 50, 1: 50})},
    )
    row = build_tree_rows(cat)[0]
    assert row.main_source_name == "a"
    assert row.main_source_pct == 50.0


# ──────────────────────────────────────
# 9. sourcesが空の個体で例外にならずmain_source_name==""/main_source_pct==0.0
# ──────────────────────────────────────

def test_main_source_empty_sources_no_error():
    cat = _cat(trees={10: _tree("tree_010", _BBOX, sources={})})
    row = build_tree_rows(cat)[0]
    assert row.main_source_name == ""
    assert row.main_source_pct == 0.0
    assert row.n_source_ids == 0


# ──────────────────────────────────────
# 10. 目録に無いsource_idがsourcesに混じっていても落ちず#<sid>になる
# ──────────────────────────────────────

def test_main_source_unknown_source_id_falls_back_to_hash_id():
    cat = _cat(trees={10: _tree("tree_010", _BBOX, sources={99: 10})})
    row = build_tree_rows(cat)[0]
    assert row.main_source_name == "#99"
    assert row.main_source_pct == 100.0


# ──────────────────────────────────────
# 11. 空の目録で両関数が空リストを返す
# ──────────────────────────────────────

def test_empty_catalog_returns_empty_lists():
    cat = _cat()
    assert build_source_rows(cat) == []
    assert build_tree_rows(cat) == []
