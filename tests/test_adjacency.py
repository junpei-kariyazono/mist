"""
test_adjacency.py
==================
core/adjacency.py（docs/adjacent_load_plan.md §6）のテスト。

`ps.Catalog` / `ps.SourceEntry` / `ps.TreeEntry` を手で組んで純関数を叩く。
`TreeStore` もディスクも使わない（隣接判定はbboxのみを見るため、ディスク上の
実体を作る必要がない）。
"""

from __future__ import annotations

from core import project_store as ps
from core.adjacency import AdjacentItem, bbox_gap_xy, find_adjacent, source_remaining_points


# ──────────────────────────────────────
# 組み立てヘルパー
# ──────────────────────────────────────

def _cat(sources: dict[int, ps.SourceEntry] | None = None,
         trees: dict[int, ps.TreeEntry] | None = None) -> ps.Catalog:
    return ps.Catalog(
        rev="000001-aaaa", parent=None, created_at="2026-09-07T00:00:00Z",
        next_source_id=100, next_tree_id=100,
        sources=sources or {}, trees=trees or {},
    )


def _source(name: str, bbox: ps.BBox, n_points: int = 10, n_assigned: int = 0) -> ps.SourceEntry:
    return ps.SourceEntry(name=name, ref="000001-aaaa", n_points=n_points,
                          n_assigned=n_assigned, bbox=bbox)


def _tree(name: str, bbox: ps.BBox, sources: dict[int, int] | None = None,
          n_points: int = 10) -> ps.TreeEntry:
    return ps.TreeEntry(name=name, ref="000001-aaaa", n_points=n_points,
                        sources=sources or {}, bbox=bbox)


# ──────────────────────────────────────
# 1. bbox_gap_xy: 重なる2つ -> 0.0
# ──────────────────────────────────────

def test_bbox_gap_xy_overlapping_is_zero():
    a = ((0.0, 0.0, 0.0), (10.0, 10.0, 10.0))
    b = ((5.0, 5.0, -100.0), (15.0, 15.0, 100.0))
    assert bbox_gap_xy(a, b) == 0.0


# ──────────────────────────────────────
# 2. bbox_gap_xy: Xに3・Yに4離れた2つ -> 5.0（ユークリッドの証明）
# ──────────────────────────────────────

def test_bbox_gap_xy_euclidean_not_chebyshev():
    a = ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0))
    b = ((4.0, 5.0, 0.0), (5.0, 6.0, 0.0))
    assert bbox_gap_xy(a, b) == 5.0  # 軸ごとの判定なら4.0になってしまう


# ──────────────────────────────────────
# 3. d=4.99で出ない、d=5.01で出る（境界）
# ──────────────────────────────────────

def test_find_adjacent_distance_boundary():
    a_bbox = ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0))
    b_bbox = ((4.0, 5.0, 0.0), (5.0, 6.0, 0.0))  # gap=5.0
    cat = _cat(sources={
        1: _source("a.las", a_bbox),
        2: _source("b.las", b_bbox),
    })

    result_below = find_adjacent(cat, "source", 1, 4.99)
    assert [it.ident for it in result_below] == [1]

    result_above = find_adjacent(cat, "source", 1, 5.01)
    assert [it.ident for it in result_above] == [1, 2]
    assert result_above[1].gap == 5.0
    assert result_above[1].reason == "adjacent"


# ──────────────────────────────────────
# 4. Zがまったく離れていてもXYが重なれば出る（Z無視の証明）
# ──────────────────────────────────────

def test_find_adjacent_ignores_z():
    a_bbox = ((0.0, 0.0, 0.0), (10.0, 10.0, 1.0))       # 地物: Z 0-1
    b_bbox = ((0.0, 0.0, 1000.0), (10.0, 10.0, 2000.0))  # 樹冠: Z 1000-2000、XYは同じ
    cat = _cat(sources={
        1: _source("ground.las", a_bbox),
        2: _source("canopy.las", b_bbox),
    })

    result = find_adjacent(cat, "source", 1, 0.0)
    assert [it.ident for it in result] == [1, 2]
    assert result[1].gap == 0.0


# ──────────────────────────────────────
# 5. 起点自身がreason="origin"で必ず先頭にいる
# ──────────────────────────────────────

def test_origin_is_always_first():
    a_bbox = ((0.0, 0.0, 0.0), (10.0, 10.0, 0.0))
    b_bbox = ((10.0, 0.0, 0.0), (20.0, 10.0, 0.0))  # 接触（gap=0）
    cat = _cat(sources={
        1: _source("a.las", a_bbox),
        2: _source("b.las", b_bbox),
    })

    result = find_adjacent(cat, "source", 1, 5.0)
    assert result[0] == AdjacentItem(kind="source", ident=1, gap=None, reason="origin")


# ──────────────────────────────────────
# 6. 起点が個体のとき、TreeEntry.sourcesのソースが、距離判定では届かない
#    位置にあってもreason="parent"で出る
# ──────────────────────────────────────

def test_parent_source_included_regardless_of_distance():
    tree_bbox = ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0))
    far_source_bbox = ((10_000.0, 10_000.0, 0.0), (10_001.0, 10_001.0, 0.0))
    cat = _cat(
        sources={1: _source("far.las", far_source_bbox)},
        trees={7: _tree("tree_007", tree_bbox, sources={1: 5})},
    )

    result = find_adjacent(cat, "tree", 7, distance=1.0)
    assert len(result) == 2
    assert result[0] == AdjacentItem(kind="tree", ident=7, gap=None, reason="origin")
    assert result[1] == AdjacentItem(kind="source", ident=1, gap=None, reason="parent")


# ──────────────────────────────────────
# 7. 結果がgap昇順・同値は名前順に並んでいる
# ──────────────────────────────────────

def test_results_sorted_by_gap_then_name():
    origin_bbox = ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0))
    # bはgap=2、cとdはgap=5で同値（名前順でc, dの順になるはず）
    b_bbox = ((3.0, 0.0, 0.0), (4.0, 1.0, 0.0))    # gap = 3-1 = 2
    c_bbox = ((6.0, 0.0, 0.0), (7.0, 1.0, 0.0))    # gap = 6-1 = 5
    d_bbox = ((6.0, 0.0, 0.0), (7.0, 1.0, 0.0))    # gap = 6-1 = 5
    cat = _cat(sources={
        1: _source("origin.las", origin_bbox),
        2: _source("d.las", d_bbox),
        3: _source("b.las", b_bbox),
        4: _source("c.las", c_bbox),
    })

    result = find_adjacent(cat, "source", 1, distance=10.0)
    ordered_names = [ps_entry_name(cat, it) for it in result]
    assert ordered_names == ["origin.las", "b.las", "c.las", "d.las"]
    gaps = [it.gap for it in result[1:]]
    assert gaps == [2.0, 5.0, 5.0]


def ps_entry_name(cat: ps.Catalog, item: AdjacentItem) -> str:
    return cat.sources[item.ident].name if item.kind == "source" else cat.trees[item.ident].name


# ──────────────────────────────────────
# 8. d=0で接触（辺を共有）しているbboxが出る
# ──────────────────────────────────────

def test_touching_bboxes_found_at_zero_distance():
    a_bbox = ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0))
    b_bbox = ((1.0, 0.0, 0.0), (2.0, 1.0, 0.0))  # 辺x=1を共有
    cat = _cat(sources={
        1: _source("a.las", a_bbox),
        2: _source("b.las", b_bbox),
    })

    result = find_adjacent(cat, "source", 1, distance=0.0)
    assert [it.ident for it in result] == [1, 2]
    assert result[1].gap == 0.0


# ──────────────────────────────────────
# 9. ソースが1つだけの目録 -> 起点のみが返る
# ──────────────────────────────────────

def test_single_source_catalog_returns_only_origin():
    cat = _cat(sources={1: _source("only.las", ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0)))})
    result = find_adjacent(cat, "source", 1, distance=1000.0)
    assert result == [AdjacentItem(kind="source", ident=1, gap=None, reason="origin")]


# ──────────────────────────────────────
# 10. 空の目録 -> 例外ではなく空リスト（起点が無い場合の扱い）
# ──────────────────────────────────────

def test_empty_catalog_returns_empty_list_without_error():
    cat = _cat()
    assert find_adjacent(cat, "source", 1, distance=5.0) == []


# ──────────────────────────────────────
# 11. source_remaining_points: n_points - n_assigned をそのまま返す
#     （隣接スキップ計画§6.2 #1）
# ──────────────────────────────────────

def test_source_remaining_points_is_n_points_minus_n_assigned():
    entry = _source("a.las", ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0)), n_points=100, n_assigned=100)
    assert source_remaining_points(entry) == 0

    entry2 = _source("b.las", ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0)), n_points=100, n_assigned=40)
    assert source_remaining_points(entry2) == 60


# ──────────────────────────────────────
# 12. 残存0の隣接ソースもfind_adjacentは従来どおり返す（候補の集め方と選択可否は
#     別の層、隣接スキップ計画§2.4・§6.2 #2の回帰テスト）
# ──────────────────────────────────────

def test_find_adjacent_still_returns_adjacent_source_with_zero_remaining():
    a_bbox = ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0))
    b_bbox = ((1.0, 0.0, 0.0), (2.0, 1.0, 0.0))  # 辺を共有、gap=0
    cat = _cat(sources={
        1: _source("a.las", a_bbox, n_points=10, n_assigned=0),
        2: _source("done.las", b_bbox, n_points=10, n_assigned=10),  # 残存0
    })

    result = find_adjacent(cat, "source", 1, distance=0.0)
    assert [it.ident for it in result] == [1, 2]
    assert result[1].reason == "adjacent"
    assert source_remaining_points(cat.sources[2]) == 0


# ──────────────────────────────────────
# 13. 残存0の所属ソースもreason="parent"で従来どおり返す
#     （隣接スキップ計画§2.3は変更なし・§6.2 #3の回帰テスト）
# ──────────────────────────────────────

def test_find_adjacent_still_returns_parent_source_with_zero_remaining():
    tree_bbox = ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0))
    far_source_bbox = ((10_000.0, 10_000.0, 0.0), (10_001.0, 10_001.0, 0.0))
    cat = _cat(
        sources={1: _source("far.las", far_source_bbox, n_points=10, n_assigned=10)},  # 残存0
        trees={7: _tree("tree_007", tree_bbox, sources={1: 5})},
    )

    result = find_adjacent(cat, "tree", 7, distance=1.0)
    assert result[1] == AdjacentItem(kind="source", ident=1, gap=None, reason="parent")
    assert source_remaining_points(cat.sources[1]) == 0
