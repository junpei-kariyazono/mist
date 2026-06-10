"""
project.py
==========
MISTプロジェクトの保存・読み込みを担当するモジュール。

保存構造:
    {project_dir}/
    ├── project.json          # プロジェクト全体のメタ情報
    ├── tree_001/
    │   ├── meta.json         # 個体のメタ情報
    │   └── indices_{source}.npz  # ソースごとのインデックス
    ├── tree_002/
    │   ├── meta.json
    │   └── indices_{source}.npz
    └── ...
"""

from __future__ import annotations
from pathlib import Path
from datetime import datetime
import json
import numpy as np

from core.tree_store import TreeStore


# ══════════════════════════════════════════
# 保存
# ══════════════════════════════════════════

def save_project(
    store: TreeStore,
    sources_meta: dict,       # {source_name: (header, point_fmt)}
    project_dir: str | Path,
    project_name: str = "",
):
    """
    プロジェクトを保存する。

    Parameters
    ----------
    store        : TreeStore
    sources_meta : {source_name: (header, point_fmt)}
    project_dir  : 保存先フォルダ
    project_name : プロジェクト名（省略時はフォルダ名）
    """
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)

    if not project_name:
        project_name = project_dir.name

    # ── project.json ──
    project_json = {
        "project_name": project_name,
        "version": "0.1",
        "saved_at": datetime.now().isoformat(),
        "sources": list(store.sources.keys()),
        "trees": list(store.trees.keys()),
        "locked_trees": list(store.view_state["locked_trees"]),
        "z_filter": store.view_state["z_filter"],
    }
    _write_json(project_dir / "project.json", project_json)

    # ── 個体ごとの保存 ──
    for tree_id, source_indices in store.trees.items():
        tree_dir = project_dir / tree_id
        tree_dir.mkdir(exist_ok=True)

        # meta.json
        meta = {
            "tree_id": tree_id,
            "sources": list(source_indices.keys()),
            "total_points": int(store.get_tree_point_count(tree_id)),
            "locked": store.is_locked(tree_id),
        }
        _write_json(tree_dir / "meta.json", meta)

        # インデックスをnpzで保存（ソースごと）
        for source_name, indices in source_indices.items():
            safe_name = _safe_filename(source_name)
            npz_path = tree_dir / f"indices_{safe_name}.npz"
            np.savez_compressed(str(npz_path), indices=indices)

    print(f"[SAVE] {project_dir}  ({len(store.trees)} trees)")


# ══════════════════════════════════════════
# 読み込み
# ══════════════════════════════════════════

def load_project(
    project_dir: str | Path,
    store: TreeStore,
) -> dict:
    """
    プロジェクトを読み込み、TreeStoreを復元する。

    Parameters
    ----------
    project_dir : プロジェクトフォルダ
    store       : 復元先のTreeStore（sourcesは読み込み済みである必要がある）

    Returns
    -------
    project_json の内容
    """
    project_dir = Path(project_dir)
    if not project_dir.exists():
        raise FileNotFoundError(f"Project not found: {project_dir}")

    project_json_path = project_dir / "project.json"
    if not project_json_path.exists():
        raise FileNotFoundError(f"project.json not found in: {project_dir}")

    project_info = _read_json(project_json_path)

    # ソースの整合性チェック
    saved_sources = set(project_info["sources"])
    loaded_sources = set(store.sources.keys())
    missing = saved_sources - loaded_sources
    if missing:
        raise ValueError(
            f"Sources not loaded: {missing}\n"
            f"Load these LAS files before opening the project."
        )

    # 個体を復元
    store.trees.clear()
    store.view_state["locked_trees"].clear()

    for tree_id in project_info["trees"]:
        tree_dir = project_dir / tree_id
        if not tree_dir.exists():
            print(f"[WARN] tree dir not found: {tree_dir}, skipping")
            continue

        meta = _read_json(tree_dir / "meta.json")
        store.trees[tree_id] = {}

        # インデックスを復元
        for source_name in meta["sources"]:
            safe_name = _safe_filename(source_name)
            npz_path = tree_dir / f"indices_{safe_name}.npz"
            if not npz_path.exists():
                print(f"[WARN] indices not found: {npz_path}, skipping")
                continue
            data = np.load(str(npz_path))
            store.trees[tree_id][source_name] = data["indices"].astype(np.int32)

    # ロック状態を復元
    for tree_id in project_info.get("locked_trees", []):
        if tree_id in store.trees:
            store.lock_tree(tree_id)

    # 高さフィルターを復元
    z_filter = project_info.get("z_filter")
    if z_filter:
        store.set_z_filter(z_filter[0], z_filter[1])

    print(f"[LOAD] {project_dir}  ({len(store.trees)} trees restored)")
    return project_info


# ══════════════════════════════════════════
# ユーティリティ
# ══════════════════════════════════════════

def _write_json(path: Path, data: dict):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _read_json(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _safe_filename(source_name: str) -> str:
    """ソースファイル名をファイルシステムで安全な文字列に変換"""
    return source_name.replace("/", "_").replace("\\", "_").replace(".", "_")