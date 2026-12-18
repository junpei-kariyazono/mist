"""
tiling.py
==========
インポート時の自動タイル分割（developer_guide.md §8.1）の格子と命名を決める純関数。
Qtにも`TreeStore`にも依存しないので、ダイアログ（`ui/import_dialog.py`・`core/import_plan.py`）、
目録側（`TreeStore.import_las_files`）、ディスク側（`project_store.import_las_tiled_to_npy`）が
同じ格子・同じ名前を使える。

- 格子の原点はファイルのXY最小（LASヘッダのbbox）。正方形のタイルを並べる
- XY範囲が1タイルに収まるファイルは分割しない（`make_tile_grid`がNone）
- タイル番号 k は南西角から X 方向に進み、次の行へ（`k = iy*nx + ix`、0始まり）。
  空のタイルは作らないが、番号は格子の位置で固定する（欠番になる）
- 名前は `<stem>_<k+1>` を格子のタイル総数の桁数で0埋めし、元の拡張子を末尾に残す
  （`plot` が12タイル → `plot_01` … `plot_12`）

関数一覧：
──────────────────────────────────────
TileGrid        ：　格子（原点・タイルサイズ・列数・行数）
make_tile_grid  ：　XY範囲とタイルサイズから格子を作る（1タイルに収まればNone）
tile_index      ：　各点のタイル番号 k（格子外の点は端のタイルへクリップ）
tile_name       ：　タイル k の名前
tile_names      ：　全タイルの名前（k順）
tile_position   ：　タイル k の (列, 行)（1始まり、表示用）
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class TileGrid:
    x0: float
    y0: float
    size: float
    nx: int
    ny: int

    @property
    def n_tiles(self) -> int:
        return self.nx * self.ny


def make_tile_grid(xmin: float, ymin: float, xmax: float, ymax: float,
                   size: float) -> TileGrid | None:
    """XY範囲を `size` 四方のタイルで覆う格子を返す。1×1 で足りるならNone（分割しない）。"""
    if not size > 0:
        raise ValueError(f"Tile size must be positive: {size}")
    nx = max(1, math.ceil((xmax - xmin) / size))
    ny = max(1, math.ceil((ymax - ymin) / size))
    if nx == 1 and ny == 1:
        return None
    return TileGrid(float(xmin), float(ymin), float(size), nx, ny)


def tile_index(x: np.ndarray, y: np.ndarray, grid: TileGrid) -> np.ndarray:
    """各点のタイル番号 k（int32）。格子外の点（ヘッダbboxのずれ、最大辺上の点）は端のタイルへ入れる。"""
    ix = np.floor((np.asarray(x, dtype=np.float64) - grid.x0) / grid.size)
    iy = np.floor((np.asarray(y, dtype=np.float64) - grid.y0) / grid.size)
    ix = np.clip(ix, 0, grid.nx - 1).astype(np.int32)
    iy = np.clip(iy, 0, grid.ny - 1).astype(np.int32)
    return iy * np.int32(grid.nx) + ix


def tile_name(base: str, k: int, grid: TileGrid) -> str:
    """タイル k（0始まり）の名前 `base_01`…（0埋めの桁数はタイル総数の桁数）。"""
    width = len(str(grid.n_tiles))
    return f"{base}_{k + 1:0{width}d}"


def tile_names(base: str, grid: TileGrid) -> list[str]:
    return [tile_name(base, k, grid) for k in range(grid.n_tiles)]


def tile_position(k: int, grid: TileGrid) -> tuple[int, int]:
    """タイル k の (列, 行)。どちらも1始まりで、列はX方向・行はY方向（南から）。"""
    return k % grid.nx + 1, k // grid.nx + 1
