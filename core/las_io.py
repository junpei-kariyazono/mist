"""
las_io.py
=========
LASファイルの読み込みのみ。エクスポートは別途追加予定。

関数一覧：
──────────────────────────────────────
load_las    :　単一lasファイル読み込み（x,y,zの３次元データとして返す）
load_folder :　フォルダ内のlasファイル読み込み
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


def load_folder(folder: str | Path) -> dict[str, tuple[np.ndarray, dict]]:
    """
    フォルダ内の全 .las / .laz を読み込む。

    Returns
    -------
    dict[filename, (xyz, attrs)]
    """
    folder = Path(folder)
    paths = sorted(folder.glob("*.las")) + sorted(folder.glob("*.laz"))

    if not paths:
        raise FileNotFoundError(f"No .las/.laz files in: {folder}")

    result = {}
    for p in paths:
        print(f"  Loading {p.name} ...", end=" ", flush=True)
        xyz, attrs = load_las(p)
        result[p.name] = (xyz, attrs)
        print(f"{len(xyz):,} pts")

    return result