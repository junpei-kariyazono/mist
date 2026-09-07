"""書き込みの規律に関するテスト（docs/data_structure_v3.md §5.3）。

v3の規律は v2 と異なり、対象ごとに方法が分かれる。

| 対象                | 方法                                   |
|---------------------|----------------------------------------|
| `data/` `raw/` のnpy | 最終パスへ直接書いて fsync             |
| `revs/<rev>.json`   | 一時ファイル → fsync → os.replace      |
| `project.json`      | 一時ファイル → fsync → os.replace（★コミット点）|

**既存のファイルを上書きしてはならない**というのが全体を貫く原則で、npy側は
「新しい名前で書く」ことでそれを満たし、json側は「置換する」ことで半端な内容が
最終パスに現れないようにしている。
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from core import project_store as ps


# ──────────────────────────────────────
# data/ raw/ のnpy: 最終パスへ直接書き、既存を上書きしない
# ──────────────────────────────────────

def test_write_new_npy_writes_final_path_without_tmp_file(tmp_path):
    """npyは一時ファイルを経由せず最終パスに直接現れる（新しい名前なので誰も参照していない）。"""
    path = tmp_path / "d" / "x.npy"
    ps._write_new_npy(path, np.array([1, 2, 3], dtype=np.int32))

    assert np.array_equal(np.load(path), np.array([1, 2, 3], dtype=np.int32))
    assert list(path.parent.glob("*.tmp*")) == []


def test_write_new_npy_refuses_to_overwrite(tmp_path):
    """既存ファイルへの書き込みは拒否する（版は不変、§5.3）。"""
    path = tmp_path / "x.npy"
    ps._write_new_npy(path, np.array([1, 2, 3], dtype=np.int32))
    with pytest.raises(FileExistsError):
        ps._write_new_npy(path, np.array([9, 9, 9], dtype=np.int32))
    assert np.array_equal(np.load(path), np.array([1, 2, 3], dtype=np.int32))


def test_writing_a_new_version_leaves_the_old_version_untouched(built_project):
    """新しい版を書いても、前の版のファイルは1バイトも変わらない。"""
    folder = built_project.folder
    old_ref = built_project.meta.sources[1].ref
    old_path = ps.assignment_path(folder, built_project.meta, 1)
    old_bytes = old_path.read_bytes()
    old_mtime = old_path.stat().st_mtime_ns

    new_rev = ps.new_rev_id(old_ref)
    changed = built_project.source_assignment[1].copy()
    changed[0] = 99
    ps.write_source_assignment(folder, 1, new_rev, changed)

    assert old_path.read_bytes() == old_bytes
    assert old_path.stat().st_mtime_ns == old_mtime


def test_writing_a_new_version_does_not_touch_raw(built_project):
    """assignmentの新しい版を書いても raw/ の xyz.npy には触れない（raw は不変、§2.1）。"""
    folder = built_project.folder
    raw_path = ps.raw_xyz_path(folder, 1)
    mtime_before = raw_path.stat().st_mtime_ns

    ps.write_source_assignment(folder, 1, ps.new_rev_id(built_project.meta.rev),
                               built_project.source_assignment[1])

    assert raw_path.stat().st_mtime_ns == mtime_before
    assert np.array_equal(np.load(raw_path), built_project.source_xyz[1])


# ──────────────────────────────────────
# json: 一時ファイル → replace（半端な内容が最終パスに現れない）
# ──────────────────────────────────────

def test_atomic_write_json_does_not_truncate_on_failure_before_replace(tmp_path, monkeypatch):
    """os.replace直前までに失敗しても、既存ファイルは元の内容のまま残る。"""
    path = tmp_path / "x.json"
    ps._atomic_write_json(path, {"a": 1})

    def boom(*_args, **_kwargs):
        raise RuntimeError("simulated crash before replace")

    monkeypatch.setattr(ps.os, "replace", boom)
    with pytest.raises(RuntimeError):
        ps._atomic_write_json(path, {"a": 2})

    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 1}


def test_atomic_write_json_leaves_no_tmp_file_on_success(tmp_path):
    path = tmp_path / "x.json"
    ps._atomic_write_json(path, {"a": 1})
    ps._atomic_write_json(path, {"a": 2})
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 2}
    assert list(path.parent.glob(path.name + ".tmp*")) == []


def test_pointer_replacement_is_the_only_mutated_file(built_project):
    """世代を進めても置換されるのは project.json だけで、目録は新しい名前で増える。"""
    folder = built_project.folder
    revs_before = {p.name for p in (folder / ps.REVS_DIRNAME).iterdir()}

    new_rev = ps.new_rev_id(built_project.meta.rev)
    cat = ps.Catalog(
        rev=new_rev, parent=built_project.meta.rev, created_at=ps.utc_now_iso(),
        next_source_id=built_project.meta.next_source_id,
        next_tree_id=built_project.meta.next_tree_id,
        sources=dict(built_project.meta.sources), trees=dict(built_project.meta.trees),
    )
    ps.commit_catalog(folder, cat, prev_rev=built_project.meta.rev)

    revs_after = {p.name for p in (folder / ps.REVS_DIRNAME).iterdir()}
    assert revs_after == revs_before | {f"{new_rev}.json"}  # 既存の目録は書き換わっていない
    assert ps.load_pointer(folder).rev == new_rev
    assert ps.load_pointer(folder).prev_rev == built_project.meta.rev
