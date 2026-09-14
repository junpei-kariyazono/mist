"""
test_text_match.py
====================
core/text_match.py（GUI非依存の名前検索ロジック、docs/advance_search_plan.md §7）のテスト。
"""

from __future__ import annotations

import pytest

from core.text_match import matches_query, normalize_for_search


# ──────────────────────────────────────
# matches_query
# ──────────────────────────────────────

@pytest.mark.parametrize("haystack, query, expected", [
    ("tile_03.las", "tile", True),
    ("tile_03.las", "03", True),
    ("Tile_03.las", "TILE", True),
    ("tile_03.las", "ＴＩＬＥ", True),
    ("スギ_01", "ｽｷﾞ", True),
    ("anything", "", True),
    ("anything", "   ", True),
    ("杉_03_北", "杉 03", True),
    ("杉_03_北", "杉 99", False),
    ("杉_03_北", "杉　03", True),
    ("tile_03", "  tile  ", True),
    ("tile_03", "zzz", False),
    ("", "a", False),
    ("", "", True),
])
def test_matches_query(haystack, query, expected):
    assert matches_query(haystack, query) is expected


# ──────────────────────────────────────
# normalize_for_search
# ──────────────────────────────────────

@pytest.mark.parametrize("s, expected", [
    ("ＡＢＣ", "abc"),
    ("ｽｷﾞ", "スギ"),
])
def test_normalize_for_search(s, expected):
    assert normalize_for_search(s) == expected
