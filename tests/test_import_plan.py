"""Importダイアログの判断ロジック（core/import_plan.py）のテスト。

ダイアログ（ui/import_dialog.py）はこの結果を色と文言に写すだけなので、
`QApplication`を立てずにここで出力ごとの判定・ボタン可否・件数表示を確かめる。
"""

from __future__ import annotations

from pathlib import Path

import laspy
import numpy as np
import pytest

from core.import_plan import (
    MAX_TILES_PER_FILE, ImportItem, PointSummary, PlannedOutput, can_import, check_import_names,
    entry_problem, format_file_size, format_import_count, grid_for, plan_outputs,
    planned_outputs, read_point_summary,
)
from core.tiling import TileGrid

CATALOG = {1: "a.las", 2: "Plot_B.laz"}
GRID_2X1 = TileGrid(0.0, 0.0, 10.0, 2, 1)
OK = PointSummary(100, 1000, bbox_xy=(0.0, 0.0, 15.0, 5.0))


def _write_las(path, xyz: np.ndarray):
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.offsets = xyz.min(axis=0)
    header.scales = [0.001, 0.001, 0.001]
    las = laspy.LasData(header)
    las.x, las.y, las.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    las.write(str(path))
    return path


# ── check_import_names ──────────────────────────

def test_no_problems_for_new_unique_names():
    assert check_import_names(["c", "d"], CATALOG) == [None, None]


def test_catalog_conflict_ignores_legacy_extension_and_case():
    # 目録の古い名前は拡張子付き（a.las）。問題文はパネルと同じ表示名（拡張子なし）
    problems = check_import_names(["A", "plot_b"], CATALOG)
    assert problems == ["Already in project (a)", "Already in project (Plot_B)"]


def test_batch_conflict_flags_only_later_rows():
    problems = check_import_names(["p", "P", "p"], CATALOG)
    assert problems == [None, "Same name as p", "Same name as p"]


def test_catalog_conflict_wins_over_batch_conflict():
    problems = check_import_names(["a", "a"], CATALOG)
    assert problems == ["Already in project (a)", "Already in project (a)"]


def test_empty_name_is_a_problem_and_is_not_a_conflict_partner():
    problems = check_import_names(["  ", "", "c"], CATALOG)
    assert problems == ["Name is empty", "Name is empty", None]


def test_dot_in_name_is_a_problem_and_is_not_a_conflict_partner():
    problems = check_import_names(["c.las", "plot.v2", "c"], CATALOG)
    assert problems == ["Name cannot contain '.'", "Name cannot contain '.'", None]


def test_renaming_resolves_conflict():
    assert check_import_names(["a"], CATALOG) == ["Already in project (a)"]
    assert check_import_names(["a_2025"], CATALOG) == [None]


def test_surrounding_whitespace_is_ignored():
    assert check_import_names([" c ", "c"], CATALOG) == [None, "Same name as c"]


# ── grid_for / planned_outputs ──────────────────────────

def test_grid_for_off_or_unreadable_or_small_is_none():
    assert grid_for(OK, None) is None
    assert grid_for(PointSummary(None, 10, "bad"), 10.0) is None
    assert grid_for(PointSummary(0, 10, bbox_xy=(0, 0, 100, 100)), 10.0) is None
    assert grid_for(OK, 20.0) is None                    # 15 m × 5 m は 20 m の1タイルに収まる
    assert grid_for(OK, 10.0) == TileGrid(0.0, 0.0, 10.0, 2, 1)


def test_planned_outputs_expands_tiled_items():
    items = [ImportItem(Path("x.las"), " x "), ImportItem(Path("p.las"), "p", GRID_2X1)]
    assert planned_outputs(items) == [
        (0, None, "x"), (1, 0, "p_1"), (1, 1, "p_2"),
    ]


# ── entry_problem / plan_outputs ──────────────────────────

def test_entry_problem():
    assert entry_problem(OK, None) is None
    assert entry_problem(PointSummary(None, 1, "Cannot read"), None) == "Cannot read"
    many = TileGrid(0, 0, 1, MAX_TILES_PER_FILE + 1, 1)
    assert entry_problem(OK, many).startswith("Too many tiles")


def test_plan_outputs_checks_tile_names_against_catalog_and_each_other():
    items = [ImportItem(Path("p.las"), "p", GRID_2X1), ImportItem(Path("q.las"), "p_2")]
    out = plan_outputs(items, [OK, OK], {1: "P_1.laz"})
    assert out == [
        PlannedOutput(0, 0, "p_1", "Already in project (P_1)"),
        PlannedOutput(0, 1, "p_2", None),
        PlannedOutput(1, None, "p_2", "Same name as p_2"),
    ]


def test_plan_outputs_unreadable_file_is_one_row_and_does_not_block_names():
    bad = PointSummary(None, 4, "Cannot read header (x)")
    items = [ImportItem(Path("a1.las"), "c"), ImportItem(Path("a2.las"), "c")]
    out = plan_outputs(items, [bad, OK], CATALOG)
    assert out == [
        PlannedOutput(0, None, "c", "Cannot read header (x)"),
        PlannedOutput(1, None, "c", None),
    ]


def test_plan_outputs_too_many_tiles_is_one_row():
    many = TileGrid(0, 0, 1, MAX_TILES_PER_FILE + 1, 1)
    out = plan_outputs([ImportItem(Path("p.las"), "p", many)], [OK], {})
    assert len(out) == 1 and out[0].tile is None and out[0].problem.startswith("Too many tiles")


# ── can_import / format ──────────────────────────

def test_can_import():
    assert can_import([None, None])
    assert not can_import([])
    assert not can_import([None, "Name is empty"])


def test_format_import_count():
    assert format_import_count(0, 0, 0, False) == ""
    assert format_import_count(1, 1, 0, False) == "1 file → 1 source"
    assert format_import_count(2, 2, 1, False) == "2 files → 2 sources · 1 problem"
    assert format_import_count(3, 27, 2, True) == "3 files → up to 27 sources · 2 problems"


def test_format_file_size():
    assert format_file_size(None) == "—"
    assert format_file_size(512) == "512 B"
    assert format_file_size(2048) == "2.0 KB"
    assert format_file_size(5 * 1024 ** 2) == "5.0 MB"
    assert format_file_size(3 * 1024 ** 4) == "3072.0 GB"


# ── read_point_summary ──────────────────────────

def test_read_point_summary_reads_point_count_size_and_bbox(tmp_path):
    xyz = np.random.default_rng(0).random((321, 3)) * 10 + [100, 200, 0]
    path = _write_las(tmp_path / "in.las", xyz)
    s = read_point_summary(path)
    assert s.n_points == 321
    assert s.size_bytes == path.stat().st_size
    assert s.error is None
    xmin, ymin, xmax, ymax = s.bbox_xy
    assert xmin == pytest.approx(xyz[:, 0].min(), abs=1e-3)
    assert ymax == pytest.approx(xyz[:, 1].max(), abs=1e-3)


def test_read_point_summary_reports_broken_file(tmp_path):
    path = tmp_path / "broken.las"
    path.write_bytes(b"not a las file")
    s = read_point_summary(path)
    assert s.n_points is None
    assert s.size_bytes == len(b"not a las file")
    assert s.error and s.error.startswith("Cannot read header")


def test_read_point_summary_reports_missing_file(tmp_path):
    s = read_point_summary(tmp_path / "missing.las")
    assert s.n_points is None and s.size_bytes is None
    assert s.error and s.error.startswith("Cannot access file")
