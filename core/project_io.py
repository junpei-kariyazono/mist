"""
project_io.py
==============
プロジェクトフォルダの読み書き。

プロジェクトフォルダ構成:
──────────────────────────────────────
<project_folder>/
  project.json   - {"sources": {"1": "a.las", "2": "b.las"}}
  sources/
    1.npz        - np.savez_compressed(..., xyz=xyz)
    2.npz

関数一覧：
──────────────────────────────────────
load_project_meta :　project.jsonを読み込み、source_id -> ファイル名の対応を返す
save_project_meta :　source_id -> ファイル名の対応をproject.jsonに書き出す
load_source_xyz   :　sources/<id>.npzからxyz配列を読み込む
save_source_xyz   :　xyz配列をsources/<id>.npzに書き出す
"""

from __future__ import annotations
import json
from pathlib import Path
import numpy as np


PROJECT_FILE = "project.json"
SOURCES_DIR = "sources"


def load_project_meta(folder: str | Path) -> dict[int, str]:
    """
    project.jsonを読み込む。

    Returns
    -------
    dict[source_id, filename]　　project.jsonが無ければ空辞書
    """
    path = Path(folder) / PROJECT_FILE
    if not path.exists():
        return {}

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    return {int(k): v for k, v in data.get("sources", {}).items()}


def save_project_meta(folder: str | Path, source_names: dict[int, str]):
    """source_id -> ファイル名の対応をproject.jsonに書き出す。"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    data = {"sources": {str(k): v for k, v in source_names.items()}}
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
