"""
project_io.py
==============
プロジェクトフォルダの読み書き。

プロジェクトフォルダ構成:
──────────────────────────────────────
<project_folder>/
  project.json   - {"sources": {"1": "a.las", "2": "b.las"},
                     "tree_names": {"1": "tree_001"},
                     "source_colors": {"1": [0.31, 0.76, 0.97]},
                     "tree_colors": {"1": [1.00, 0.55, 0.26]}}
  sources/
    1.npz        - np.savez_compressed(..., xyz=xyz)
    2.npz
  trees/
    1.npz        - np.savez_compressed(..., tree_assignments=tree_assignments)

"source_colors"/"tree_colors"は無くてもよい（無ければ空辞書として読み込まれ、
TreeStore側でPALETTE_COLORSベースの初期色がそのまま使われる）。

関数一覧：
──────────────────────────────────────
load_project_meta     :　project.jsonを読み込み、(source_names, tree_names, source_colors, tree_colors)を返す
save_project_meta     :　source_names/tree_names/source_colors/tree_colorsをproject.jsonに書き出す
load_source_xyz       :　sources/<id>.npzからxyz配列を読み込む
save_source_xyz       :　xyz配列をsources/<id>.npzに書き出す
load_tree_assignments :　trees/<id>.npzからtree_assignments配列を読み込む（無ければNone）
save_tree_assignments :　tree_assignments配列をtrees/<id>.npzに書き出す
"""

from __future__ import annotations
import json
from pathlib import Path
import numpy as np


PROJECT_FILE = "project.json"
SOURCES_DIR = "sources"
TREES_DIR = "trees"


def load_project_meta(
    folder: str | Path,
) -> tuple[dict[int, str], dict[int, str], dict[int, list[float]], dict[int, list[float]]]:
    """
    project.jsonを読み込む。

    Returns
    -------
    (source_names, tree_names, source_colors, tree_colors)
    project.jsonが無ければ全て空辞書
    """
    path = Path(folder) / PROJECT_FILE
    if not path.exists():
        return {}, {}, {}, {}

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    source_names = {int(k): v for k, v in data.get("sources", {}).items()}
    tree_names = {int(k): v for k, v in data.get("tree_names", {}).items()}
    source_colors = {int(k): list(v) for k, v in data.get("source_colors", {}).items()}
    tree_colors = {int(k): list(v) for k, v in data.get("tree_colors", {}).items()}
    return source_names, tree_names, source_colors, tree_colors


def save_project_meta(
    folder: str | Path,
    source_names: dict[int, str],
    tree_names: dict[int, str],
    source_colors: dict[int, list[float]],
    tree_colors: dict[int, list[float]],
):
    """source_names/tree_names/source_colors/tree_colorsをproject.jsonに書き出す。"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    data = {
        "sources": {str(k): v for k, v in source_names.items()},
        "tree_names": {str(k): v for k, v in tree_names.items()},
        "source_colors": {str(k): v for k, v in source_colors.items()},
        "tree_colors": {str(k): v for k, v in tree_colors.items()},
    }
    with open(folder / PROJECT_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_source_xyz(folder: str | Path, source_id: int) -> np.ndarray:
    """sources/<id>.npzからxyz配列(N,3)を読み込む。"""
    path = Path(folder) / SOURCES_DIR / f"{source_id}.npz"
    with np.load(path) as data:
        return data["xyz"]


def save_source_xyz(folder: str | Path, source_id: int, xyz: np.ndarray):
    """xyz配列(N,3)をsources/<id>.npzに書き出す。"""
    sources_dir = Path(folder) / SOURCES_DIR
    sources_dir.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(sources_dir / f"{source_id}.npz", xyz=xyz)


def load_tree_assignments(folder: str | Path, source_id: int) -> np.ndarray | None:
    """trees/<id>.npzからtree_assignments配列を読み込む。ファイルが無ければNone。"""
    path = Path(folder) / TREES_DIR / f"{source_id}.npz"
    if not path.exists():
        return None
    with np.load(path) as data:
        return data["tree_assignments"]


def save_tree_assignments(folder: str | Path, source_id: int, tree_assignments: np.ndarray):
    """tree_assignments配列をtrees/<id>.npzに書き出す。"""
    trees_dir = Path(folder) / TREES_DIR
    trees_dir.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(trees_dir / f"{source_id}.npz", tree_assignments=tree_assignments)
