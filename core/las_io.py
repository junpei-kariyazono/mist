"""
las_io.py
=========
LASファイルの読み込みと書き出しを担当するモジュール。

設計方針:
    - 元LASファイルは絶対に書き換えない
    - 全point attributeを保持する（intensity, return_number等）
    - TreeStoreと連携してエクスポートする
"""

from __future__ import annotations
from pathlib import Path
import numpy as np
import laspy


# ══════════════════════════════════════════
# 読み込み
# ══════════════════════════════════════════

def load_las(path: str | Path) -> tuple[np.ndarray, dict, object, object]:
    """
    LASファイルを読み込む。

    Returns
    -------
    xyz      : np.ndarray, shape (N, 3), float64
    attrs    : dict[str, np.ndarray]  xyz以外の全属性
    header   : laspy.LasHeader
    point_fmt: laspy.PointFormat
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"LAS file not found: {path}")

    las = laspy.read(str(path))
    xyz = np.vstack([
        np.array(las.x, dtype=np.float64),
        np.array(las.y, dtype=np.float64),
        np.array(las.z, dtype=np.float64),
    ]).T  # shape (N, 3)

    # xyz以外の全属性を保存
    attrs = {}
    skip = {"X", "Y", "Z"}  # スケール済みxyzはskip（小文字x,y,zを使う）
    for dim in las.point_format.dimension_names:
        if dim in skip:
            continue
        try:
            attrs[dim] = np.array(getattr(las, dim))
        except Exception:
            pass

    return xyz, attrs, las.header, las.point_format


def load_folder(folder: str | Path) -> dict[str, tuple]:
    """
    フォルダ内の全LASファイルを読み込む。

    Returns
    -------
    dict[filename, (xyz, attrs, header, point_fmt)]
    """
    folder = Path(folder)
    paths = sorted(folder.glob("*.las")) + sorted(folder.glob("*.laz"))

    if not paths:
        raise FileNotFoundError(f"No .las/.laz files found in: {folder}")

    result = {}
    for p in paths:
        print(f"  Loading {p.name} ...", end=" ")
        xyz, attrs, header, point_fmt = load_las(p)
        result[p.name] = (xyz, attrs, header, point_fmt)
        print(f"{len(xyz):,} pts")

    return result


# ══════════════════════════════════════════
# 書き出し
# ══════════════════════════════════════════

def export_tree(
    tree_id: str,
    trees: dict,
    sources_xyz: dict[str, np.ndarray],
    sources_attrs: dict[str, dict],
    sources_meta: dict[str, tuple],  # {name: (header, point_fmt)}
    out_path: str | Path,
):
    """
    個体点群を_cor.lasとして書き出す。

    Parameters
    ----------
    tree_id      : 書き出す個体ID
    trees        : TreeStore.trees
    sources_xyz  : {source_name: xyz_array}
    sources_attrs: {source_name: attrs_dict}
    sources_meta : {source_name: (header, point_fmt)}
    out_path     : 出力先パス
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if tree_id not in trees:
        raise KeyError(f"tree '{tree_id}' not found")

    tree_sources = trees[tree_id]
    if not tree_sources:
        raise ValueError(f"tree '{tree_id}' has no points")

    # 全ソースから点を収集
    xyz_parts = []
    attrs_parts: dict[str, list] = {}

    for source_name, indices in tree_sources.items():
        if len(indices) == 0:
            continue

        xyz_parts.append(sources_xyz[source_name][indices])

        for dim, arr in sources_attrs[source_name].items():
            if len(arr) == len(sources_xyz[source_name]):
                attrs_parts.setdefault(dim, []).append(arr[indices])

    if not xyz_parts:
        raise ValueError(f"tree '{tree_id}' has no valid points")

    xyz_all = np.vstack(xyz_parts)

    # 最初のソースのヘッダーを流用
    first_source = next(iter(tree_sources))
    header_orig, point_fmt = sources_meta[first_source]

    # 新しいヘッダーを作成
    header = laspy.LasHeader(
        point_format=point_fmt.id,
        version=header_orig.version,
    )
    header.offsets = np.array([
        xyz_all[:, 0].min(),
        xyz_all[:, 1].min(),
        xyz_all[:, 2].min(),
    ])
    header.scales = header_orig.scales

    las = laspy.LasData(header=header)
    las.x = xyz_all[:, 0]
    las.y = xyz_all[:, 1]
    las.z = xyz_all[:, 2]

    # 属性を書き込む
    for dim, parts in attrs_parts.items():
        try:
            arr = np.concatenate(parts)
            setattr(las, dim, arr)
        except Exception:
            pass

    las.write(str(out_path))
    print(f"[EXPORT] {out_path.name}  ({len(xyz_all):,} pts)")
    return len(xyz_all)


def export_all_trees(
    trees: dict,
    sources_xyz: dict,
    sources_attrs: dict,
    sources_meta: dict,
    out_dir: str | Path,
    suffix: str = "_cor",
):
    """全個体を一括エクスポートする"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    results = {}
    for tree_id in trees:
        out_path = out_dir / f"{tree_id}{suffix}.las"
        try:
            n = export_tree(
                tree_id, trees,
                sources_xyz, sources_attrs, sources_meta,
                out_path
            )
            results[tree_id] = {"status": "ok", "n_points": n, "path": str(out_path)}
        except Exception as e:
            results[tree_id] = {"status": "error", "message": str(e)}
            print(f"[ERROR] {tree_id}: {e}")

    return results