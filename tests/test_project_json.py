"""project.json（json_version: 2）の読み書きに関するテスト（docs/data_structure.md §3, §9）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core import project_store as ps


def test_roundtrip(built_project):
    loaded = ps.load_project_json(built_project.folder)
    assert loaded == built_project.meta


def test_roundtrip_preserves_string_keys_as_int(tmp_path: Path):
    meta = ps.ProjectMeta(next_source_id=2, next_tree_id=2)
    meta.sources[1] = ps.SourceMeta("a.las", 10, 3, ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)))
    meta.trees[1] = ps.TreeMeta("tree_001", 3, {1: 3}, ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)))
    ps.save_project_json(tmp_path, meta)

    raw = json.loads((tmp_path / ps.PROJECT_JSON_NAME).read_text(encoding="utf-8"))
    # JSON上のキーは文字列でなければならない（§3.2）
    assert set(raw["sources"].keys()) == {"1"}
    assert set(raw["trees"].keys()) == {"1"}
    assert set(raw["trees"]["1"]["sources"].keys()) == {"1"}

    loaded = ps.load_project_json(tmp_path)
    # 読み込み後はintキーに変換されている
    assert set(loaded.sources.keys()) == {1}
    assert set(loaded.trees.keys()) == {1}
    assert set(loaded.trees[1].sources.keys()) == {1}


def test_colors_and_view_state_not_persisted(built_project):
    raw = json.loads((built_project.folder / ps.PROJECT_JSON_NAME).read_text(encoding="utf-8"))
    dumped = json.dumps(raw)
    assert "color" not in dumped.lower()
    assert "visible" not in dumped.lower()
    assert "locked" not in dumped.lower()


def test_missing_json_version_raises(tmp_path: Path):
    """json_versionキーが無いプロジェクト（旧形式）は明示的な例外で拒否する（§9）。"""
    folder = tmp_path / "legacy"
    folder.mkdir()
    (folder / ps.PROJECT_JSON_NAME).write_text(
        json.dumps({"sources": {"1": "a.las"}, "tree_names": {"1": "tree_001"}}),
        encoding="utf-8",
    )
    with pytest.raises(ps.UnsupportedProjectVersionError):
        ps.load_project_json(folder)


def test_unknown_json_version_raises(tmp_path: Path):
    """既知でないjson_version（将来バージョン等）も同様に拒否する（§9）。"""
    folder = tmp_path / "future"
    folder.mkdir()
    (folder / ps.PROJECT_JSON_NAME).write_text(
        json.dumps({
            "json_version": 99,
            "next_source_id": 1, "next_tree_id": 1,
            "sources": {}, "trees": {},
        }),
        encoding="utf-8",
    )
    with pytest.raises(ps.UnsupportedProjectVersionError):
        ps.load_project_json(folder)
