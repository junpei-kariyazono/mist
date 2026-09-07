"""
las_io.py
=========
LASファイルの読み込み・書き出し。

関数一覧：
──────────────────────────────────────
save_las    :　xyz配列(N,3)をLASファイルとして書き出す

読み込み側（インポート）は core/project_store.py の import_las_to_npy にある。
全点をRAMに載せずに raw/Sources/NNNN/xyz.npy へ直接書き出すため、こちらには
戻り値でxyzを返す関数を置かない（docs/data_structure_v3.md §10.1）。
"""

from __future__ import annotations
from pathlib import Path
import numpy as np
import laspy


def save_las(path: str | Path, xyz: np.ndarray):
    """xyz配列(N,3)をLASファイルとして書き出す（xyz以外の属性は持たない）。"""
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.offsets = xyz.min(axis=0)
    header.scales = [0.001, 0.001, 0.001]

    las = laspy.LasData(header)
    las.x = xyz[:, 0]
    las.y = xyz[:, 1]
    las.z = xyz[:, 2]
    las.write(str(path))
