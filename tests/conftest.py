"""
conftest.py
===========
テスト共通フィクスチャ（docs/data_structure_v3.md json_version: 3）。

`built_project` フィクスチャは、数十点・2ソース・2個体からなる合成プロジェクトを
tmp_path上にディスクの実体（project.json + revs/<rev>.json + raw/ + data/）として
書き出し、組み立てに使った生データ一式を返す。各テストはこれを土台に、正常系の確認や
意図的な破壊（サボタージュ）を行う。

組み立ては `TreeStore` を経由せず `core/project_store.py` の API だけで行う。
`TreeStore` のテスト（tests/test_tree_store.py）が、土台の生成そのものに
`TreeStore` を使ってしまわないようにするため。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pytest

from core import project_store as ps


@dataclass
class BuiltProject:
    folder: Path
    meta: ps.Catalog
    source_xyz: dict[int, np.ndarray] = field(default_factory=dict)
    source_assignment: dict[int, np.ndarray] = field(default_factory=dict)
    # tree_id -> (xyz, source_id_arr, local_id_arr)  ※write_tree_arrays前の「意図した」並び
    tree_arrays: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = field(default_factory=dict)


def _make_bbox(xyz: np.ndarray) -> ps.BBox:
    return (tuple(float(v) for v in xyz.min(axis=0)), tuple(float(v) for v in xyz.max(axis=0)))


def write_raw_xyz(folder: Path, source_id: int, xyz: np.ndarray):
    """raw/Sources/<sid>/xyz.npy を直接書く（import_las_to_npyを経由しない合成データ用）。

    `raw/` は版を持たず、インポート時に一度だけ書かれて以後不変（§2.1）。
    """
    path = ps.raw_xyz_path(folder, source_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        np.save(f, np.ascontiguousarray(xyz, dtype=np.float64))


@pytest.fixture
def built_project(tmp_path: Path) -> BuiltProject:
    rng = np.random.default_rng(42)

    # source 1: 10点。index 2,3 -> tree1, index 6 -> tree2, 残りは未分類(0)
    xyz1 = rng.random((10, 3)) * 100
    assign1 = np.zeros(10, dtype=np.int32)
    assign1[[2, 3]] = 1
    assign1[6] = 2

    # source 2: 8点。index 1,4 -> tree1, index 7 -> tree2, 残りは未分類(0)
    xyz2 = rng.random((8, 3)) * 100 + 1000  # bboxが重ならないよう平行移動
    assign2 = np.zeros(8, dtype=np.int32)
    assign2[[1, 4]] = 1
    assign2[7] = 2

    # tree1: source1[2,3] + source2[1,4]
    tree1_xyz = np.vstack([xyz1[[2, 3]], xyz2[[1, 4]]])
    tree1_sid = np.array([1, 1, 2, 2], dtype=np.uint16)
    tree1_lid = np.array([2, 3, 1, 4], dtype=np.int32)
    # tree2: source1[6] + source2[7]
    tree2_xyz = np.vstack([xyz1[[6]], xyz2[[7]]])
    tree2_sid = np.array([1, 2], dtype=np.uint16)
    tree2_lid = np.array([6, 7], dtype=np.int32)

    folder = tmp_path / "project"
    # 最初の世代（インポート直後 + 分類済みに相当）を1つ作る。
    # すべてのオブジェクトが同じrevを参照する状態から始まる（§2.2）
    rev = ps.new_rev_id(None)

    source_xyz = {1: xyz1, 2: xyz2}
    source_assignment = {1: assign1, 2: assign2}
    sources = {}
    for sid, xyz in source_xyz.items():
        assign = source_assignment[sid]
        write_raw_xyz(folder, sid, xyz)
        ps.write_source_assignment(folder, sid, rev, assign)
        sources[sid] = ps.SourceEntry(
            name=f"{'ab'[sid - 1]}.las", ref=rev, n_points=len(xyz),
            n_assigned=int(np.count_nonzero(assign > 0)), bbox=_make_bbox(xyz),
        )

    tree_arrays = {
        1: (tree1_xyz, tree1_sid, tree1_lid),
        2: (tree2_xyz, tree2_sid, tree2_lid),
    }
    trees = {}
    for tid, (xyz, sid_arr, lid_arr) in tree_arrays.items():
        ps.write_tree_arrays(folder, tid, rev, xyz, sid_arr, lid_arr)
        sids, counts = np.unique(sid_arr, return_counts=True)
        trees[tid] = ps.TreeEntry(
            name=f"tree_{tid:03d}", ref=rev, n_points=len(xyz),
            sources={int(s): int(c) for s, c in zip(sids, counts)}, bbox=_make_bbox(xyz),
        )

    meta = ps.Catalog(
        rev=rev, parent=None, created_at="2026-09-07T00:00:00Z",
        next_source_id=3, next_tree_id=3, sources=sources, trees=trees,
    )
    ps.commit_catalog(folder, meta, prev_rev=None)

    return BuiltProject(
        folder=folder,
        meta=meta,
        source_xyz=source_xyz,
        source_assignment=source_assignment,
        tree_arrays=tree_arrays,
    )
