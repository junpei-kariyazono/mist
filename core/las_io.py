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
from typing import Callable, Optional
import numpy as np
import laspy


CHUNK_SIZE = 500_000


def load_las(
    path: str | Path,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> tuple[np.ndarray, dict]:
    """
    LASファイルを読み込む。

    Parameters
    ----------
    on_progress : callable(points_done, points_total), optional
        チャンクを読み終えるたびに呼ばれる進捗コールバック。

    Returns
    -------
    xyz   : np.ndarray shape (N, 3)
    attrs : dict  xyz以外の属性（将来のエクスポート用に保持）
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Not found: {path}")

    with open(path, 'rb') as f, laspy.LasReader(f) as reader:
        total = reader.header.point_count
        dims = reader.header.point_format.dimension_names
        chunks_xyz: list[np.ndarray] = []
        chunks_attrs: dict[str, list[np.ndarray]] = {}
        read = 0

        for chunk in reader.chunk_iterator(CHUNK_SIZE):
            chunks_xyz.append(np.vstack([
                np.array(chunk.x, dtype=np.float64),
                np.array(chunk.y, dtype=np.float64),
                np.array(chunk.z, dtype=np.float64),
            ]).T)
            for dim in dims:
                if dim in {"X", "Y", "Z"}:
                    continue
                try:
                    chunks_attrs.setdefault(dim, []).append(np.array(getattr(chunk, dim)))
                except Exception:
                    pass
            read += len(chunk)
            if on_progress:
                on_progress(read, total)

    xyz = np.vstack(chunks_xyz) if chunks_xyz else np.empty((0, 3), dtype=np.float64)
    attrs = {k: np.concatenate(v) for k, v in chunks_attrs.items()}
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
