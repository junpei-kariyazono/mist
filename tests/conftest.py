"""
conftest.py
===========
core/project_store.py のテスト共通フィクスチャ。

`built_project` フィクスチャは、数十点・2ソース・2個体からなる合成プロジェクトを
tmp_path上にディスクの実体（project.json + Sources/*/  + Trees/*/）として書き出し、
組み立てに使った生データ一式を返す。各テストはこれを土台に、正常系の確認や
意図的な破壊（サボタージュ）を行う。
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
    meta: ps.ProjectMeta
    source_xyz: dict[int, np.ndarray] = field(default_factory=dict)
    source_assignment: dict[int, np.ndarray] = field(default_factory=dict)
    # tree_id -> (xyz, source_id_arr, local_id_arr)  ※save_tree_arrays前の「意図した」並び
    tree_arrays: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]] = field(default_factory=dict)


def _make_bbox(xyz: np.ndarray) -> ps.BBox:
    return (tuple(float(v) for v in xyz.min(axis=0)), tuple(float(v) for v in xyz.max(axis=0)))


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

    meta = ps.ProjectMeta(next_source_id=3, next_tree_id=3)
    meta.sources[1] = ps.SourceMeta(
        name="a.las", n_points=10,
        n_assigned=int(np.count_nonzero(assign1)), bbox=_make_bbox(xyz1),
    )
    meta.sources[2] = ps.SourceMeta(
        name="b.las", n_points=8,
        n_assigned=int(np.count_nonzero(assign2)), bbox=_make_bbox(xyz2),
    )

    # tree1: source1[2,3] + source2[1,4]
    tree1_xyz = np.vstack([xyz1[[2, 3]], xyz2[[1, 4]]])
    tree1_sid = np.array([1, 1, 2, 2], dtype=np.uint16)
    tree1_lid = np.array([2, 3, 1, 4], dtype=np.int32)
    # tree2: source1[6] + source2[7]
    tree2_xyz = np.vstack([xyz1[[6]], xyz2[[7]]])
    tree2_sid = np.array([1, 2], dtype=np.uint16)
    tree2_lid = np.array([6, 7], dtype=np.int32)

    meta.trees[1] = ps.TreeMeta(
        name="tree_001", n_points=4, sources={1: 2, 2: 2}, bbox=_make_bbox(tree1_xyz),
    )
    meta.trees[2] = ps.TreeMeta(
        name="tree_002", n_points=2, sources={1: 1, 2: 1}, bbox=_make_bbox(tree2_xyz),
    )

    folder = tmp_path / "project"
    ps.save_project_json(folder, meta)
    ps.save_source_arrays(folder, 1, xyz1, assign1)
    ps.save_source_arrays(folder, 2, xyz2, assign2)
    ps.save_tree_arrays(folder, 1, tree1_xyz, tree1_sid, tree1_lid)
    ps.save_tree_arrays(folder, 2, tree2_xyz, tree2_sid, tree2_lid)

    return BuiltProject(
        folder=folder,
        meta=meta,
        source_xyz={1: xyz1, 2: xyz2},
        source_assignment={1: assign1, 2: assign2},
        tree_arrays={
            1: (tree1_xyz, tree1_sid, tree1_lid),
            2: (tree2_xyz, tree2_sid, tree2_lid),
        },
    )
