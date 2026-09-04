"""アトミック書き込み（一時ファイル→os.replace）に関するテスト（docs/data_structure.md §7.3）。"""

from __future__ import annotations

import numpy as np
import pytest

from core import project_store as ps


def test_atomic_save_npy_replaces_without_truncating_on_write_failure(tmp_path, monkeypatch):
    """os.replace直前までに失敗しても、既存ファイルはtruncateされず元の内容のまま残る。"""
    path = tmp_path / "x.npy"
    original = np.array([1, 2, 3], dtype=np.int32)
    ps._atomic_save_npy(path, original)

    def boom(*_args, **_kwargs):
        raise RuntimeError("simulated crash before replace")

    monkeypatch.setattr(ps.os, "replace", boom)
    with pytest.raises(RuntimeError):
        ps._atomic_save_npy(path, np.array([9, 9, 9], dtype=np.int32))

    # 既存ファイルは書き換わっていない（直接上書き禁止、§7.3）
    assert np.array_equal(np.load(path), original)


def test_atomic_save_npy_replaces_content_on_success(tmp_path):
    path = tmp_path / "x.npy"
    ps._atomic_save_npy(path, np.array([1, 2, 3], dtype=np.int32))
    ps._atomic_save_npy(path, np.array([4, 5, 6], dtype=np.int32))
    assert np.array_equal(np.load(path), np.array([4, 5, 6], dtype=np.int32))
    # 一時ファイルが残らない
    assert list(path.parent.glob(path.name + ".tmp*")) == []


def test_atomic_write_bytes_replaces_without_truncating_on_write_failure(tmp_path, monkeypatch):
    path = tmp_path / "x.json"
    ps._atomic_write_bytes(path, b'{"a": 1}')

    def boom(*_args, **_kwargs):
        raise RuntimeError("simulated crash before replace")

    monkeypatch.setattr(ps.os, "replace", boom)
    with pytest.raises(RuntimeError):
        ps._atomic_write_bytes(path, b'{"a": 2}')

    assert path.read_bytes() == b'{"a": 1}'
