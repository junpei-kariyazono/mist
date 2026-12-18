"""インポート時のタイル分割の格子と命名（core/tiling.py）のテスト。"""

from __future__ import annotations

import numpy as np
import pytest

from core.tiling import TileGrid, make_tile_grid, tile_index, tile_name, tile_names, tile_position


def test_fits_in_one_tile_is_none():
    assert make_tile_grid(0, 0, 20, 20, 20) is None          # ちょうど1辺
    assert make_tile_grid(5, 5, 5, 5, 20) is None            # 1点だけ


def test_grid_size_and_origin():
    g = make_tile_grid(100.0, 200.0, 150.0, 210.0, 20.0)
    assert g == TileGrid(100.0, 200.0, 20.0, 3, 1)
    assert g.n_tiles == 3


def test_exact_multiple_does_not_add_an_empty_column():
    assert make_tile_grid(0, 0, 40, 10, 20) == TileGrid(0.0, 0.0, 20.0, 2, 1)


def test_non_positive_size_is_rejected():
    with pytest.raises(ValueError):
        make_tile_grid(0, 0, 10, 10, 0)


def test_tile_index_is_row_major_from_south_west():
    g = TileGrid(0.0, 0.0, 10.0, 3, 2)
    x = np.array([1, 15, 25, 1, 29.9])
    y = np.array([1, 1, 1, 15, 19.9])
    assert tile_index(x, y, g).tolist() == [0, 1, 2, 3, 5]


def test_tile_index_clips_points_outside_the_grid():
    g = TileGrid(0.0, 0.0, 10.0, 2, 2)
    x = np.array([-0.001, 20.0, 25.0])     # 最大辺上・外側は端のタイルへ
    y = np.array([-5.0, 20.0, 5.0])
    assert tile_index(x, y, g).tolist() == [0, 3, 1]
    assert tile_index(x, y, g).dtype == np.int32


def test_tile_names_are_zero_padded_to_the_tile_count():
    g12 = TileGrid(0, 0, 1, 4, 3)
    assert tile_names("plot", g12)[:2] == ["plot_01", "plot_02"]
    assert tile_names("plot", g12)[-1] == "plot_12"
    g9 = TileGrid(0, 0, 1, 3, 3)
    assert tile_name("plot", 8, g9) == "plot_9"
    g100 = TileGrid(0, 0, 1, 10, 10)
    assert tile_name("plot", 0, g100) == "plot_001"


def test_tile_position():
    g = TileGrid(0, 0, 1, 3, 2)
    assert [tile_position(k, g) for k in range(6)] == [(1, 1), (2, 1), (3, 1), (1, 2), (2, 2), (3, 2)]
