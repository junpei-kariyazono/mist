"""
point_reader.py
================
インポートできる点群ファイル（LAS/LAZ・PLY）を、形式によらず同じ形で読むための窓口。

取り込み（`project_store.import_las_to_npy` / `import_las_tiled_to_npy`）とImportダイアログ
（`core/import_plan.py`）は、ここを通して「点数」「XY範囲」「XYZのチャンク列」だけを使う。
形式の判定は拡張子で行う（`.las`/`.laz` → laspy、`.ply` → `core/ply_io.py`）。

- LASはヘッダに点数とbboxがあるので、`read_point_header`はヘッダだけで済む
- PLYのヘッダには点数しか無い。XY範囲は`scan_bbox_xy`で全点を1回読んで求める
  （タイル分割の格子を決めるときだけ必要になる）

関数一覧：
──────────────────────────────────────
SUPPORTED_SUFFIXES：　取り込める拡張子
FILE_DIALOG_FILTER：　ファイル選択ダイアログのフィルタ文字列
PointHeader       ：　点数と（分かれば）XY範囲
is_ply            ：　PLYとして読むファイルか
read_point_header ：　ヘッダだけを読む（PLYのXY範囲はNone）
iter_xyz_chunks   ：　XYZを (n, 3) float64 のチャンクで順に返す
scan_bbox_xy      ：　全点を読んでXY範囲を求める（点が無ければNone）
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import laspy
import numpy as np

from core.ply_io import iter_ply_xyz, ply_vertex_count

SUPPORTED_SUFFIXES = (".las", ".laz", ".ply")
FILE_DIALOG_FILTER = ("Point clouds (*.las *.laz *.ply);;"
                      "LAS files (*.las *.laz);;PLY files (*.ply)")

BBoxXY = tuple[float, float, float, float]   # (xmin, ymin, xmax, ymax)


@dataclass(frozen=True)
class PointHeader:
    n_points: int
    bbox_xy: BBoxXY | None


def is_ply(path: str | Path) -> bool:
    return Path(path).suffix.lower() == ".ply"


def read_point_header(path: str | Path) -> PointHeader:
    """ヘッダだけを読む。読めなければ例外（呼び出し側で理由として表示する）。"""
    if is_ply(path):
        return PointHeader(ply_vertex_count(path), None)
    with laspy.open(str(path)) as reader:
        header = reader.header
        mins, maxs = header.mins, header.maxs
        return PointHeader(int(header.point_count),
                           (float(mins[0]), float(mins[1]), float(maxs[0]), float(maxs[1])))


def iter_xyz_chunks(path: str | Path, chunk_size: int) -> Iterator[np.ndarray]:
    """XYZを最大`chunk_size`点ずつの (n, 3) float64 で順に返す（全点をメモリに載せない）。"""
    if is_ply(path):
        yield from iter_ply_xyz(path, chunk_size)
        return
    with open(path, "rb") as f, laspy.LasReader(f) as reader:
        for chunk in reader.chunk_iterator(chunk_size):
            n = len(chunk)
            if n == 0:
                continue
            xyz = np.empty((n, 3), dtype=np.float64)
            xyz[:, 0] = chunk.x
            xyz[:, 1] = chunk.y
            xyz[:, 2] = chunk.z
            yield xyz


def scan_bbox_xy(path: str | Path, chunk_size: int = 1_000_000) -> BBoxXY | None:
    """全点を1回読んでXY範囲を求める。点が無ければNone。"""
    lo = np.full(2, np.inf)
    hi = np.full(2, -np.inf)
    for xyz in iter_xyz_chunks(path, chunk_size):
        lo = np.minimum(lo, xyz[:, :2].min(axis=0))
        hi = np.maximum(hi, xyz[:, :2].max(axis=0))
    if not np.isfinite(lo).all():
        return None
    return (float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))
