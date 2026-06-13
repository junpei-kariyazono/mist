"""
las_io.py
=========
LASファイルの読み込み・書き出し。

関数一覧：
──────────────────────────────────────
load_las    :　単一lasファイル読み込み（x,y,zの３次元データとして返す）
save_las    :　xyz配列(N,3)をLASファイルとして書き出す
"""

from __future__ import annotations
from pathlib import Path
import numpy as np
import laspy


def load_las(path: str | Path) -> tuple[np.ndarray, dict]:
    """
    LASファイルを読み込む。

    Returns
    -------
    xyz   : np.ndarray shape (N, 3)
    attrs : dict  xyz以外の属性（将来のエクスポート用に保持）
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Not found: {path}")

    las = laspy.read(str(path))
    xyz = np.vstack([
        np.array(las.x, dtype=np.float64),
        np.array(las.y, dtype=np.float64),
        np.array(las.z, dtype=np.float64),
    ]).T

    attrs = {}
    for dim in las.point_format.dimension_names:
        if dim in {"X", "Y", "Z"}:
            continue
        try:
            attrs[dim] = np.array(getattr(las, dim))
        except Exception:
            pass

    return xyz, attrs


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