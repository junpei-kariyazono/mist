"""
test_object_properties.py
=========================
core/object_properties.py（右クリック Properties の行）のテスト。目録だけで組み立てる。
"""

from __future__ import annotations

from datetime import timedelta, timezone

from core import project_store as ps
from core.object_properties import (
    MISSING, format_timestamp, source_properties, tree_properties,
)

BBOX = ((0.0, 10.0, 1.0), (4.0, 20.0, 31.0))


def _cat() -> ps.Catalog:
    return ps.Catalog(
        rev="000002-bbbb", parent="000001-aaaa", created_at="2026-12-10T00:00:00Z",
        next_source_id=3, next_tree_id=3,
        sources={
            1: ps.SourceEntry("plot_a.las", "000001-aaaa", 100, 30, BBOX),
            2: ps.SourceEntry("plot_b", "000002-bbbb", 50, 10, BBOX,
                              origin_path=r"D:\lidar\plot_b.laz",
                              imported_at="2026-12-10T01:02:03Z"),
        },
        trees={
            1: ps.TreeEntry("t1", "000002-bbbb", 40, {1: 10, 2: 10, 9: 20}, BBOX,
                            created_at="2026-12-10T02:00:00Z",
                            modified_at="2026-12-10T03:00:00Z"),
            2: ps.TreeEntry("t2", ps.UNWRITTEN_REF, 0, {}, BBOX),
        },
    )


def test_format_timestamp_converts_utc_to_given_zone():
    jst = timezone(timedelta(hours=9))
    assert format_timestamp("2026-12-10T01:02:03Z", jst) == "2026-12-10 10:02:03"
    assert format_timestamp(None) == MISSING
    assert format_timestamp("garbage") == "garbage"


def test_source_properties_with_and_without_records():
    new = dict(source_properties(_cat(), 2))
    assert new["Name"] == "plot_b"
    assert new["Original file"] == r"D:\lidar\plot_b.laz"
    assert new["Imported"] != MISSING
    assert new["Unassigned"] == "40 (80.0%)"
    assert new["Trees"] == "1"
    assert new["Size X / Y / Z (m)"] == "4.00, 10.00, 30.00"

    old = dict(source_properties(_cat(), 1))
    assert old["Name"] == "plot_a"            # 古い拡張子付きの名前も表示名で
    assert old["Original file"] == MISSING
    assert old["Imported"] == MISSING


def test_tree_properties_lists_sources_by_contribution():
    rows = dict(tree_properties(_cat(), 1))
    assert rows["Sources (3)"].splitlines() == [
        "#9: 20 pts (50.0%)",                 # 目録に無いsidは #sid
        "plot_a: 10 pts (25.0%)",             # 同数は source_id 昇順
        "plot_b: 10 pts (25.0%)",
    ]
    assert rows["Created"] != MISSING and rows["Modified"] != MISSING


def test_tree_properties_of_an_unsaved_tree_without_records():
    rows = dict(tree_properties(_cat(), 2))
    assert rows["Sources (0)"] == MISSING
    assert rows["Created"] == MISSING
    assert rows["Ref"] == "(unsaved)"
