"""マニフェスト方式の一括コミット（docs/data_structure.md §7.4）に関するテスト。

- ロールフォワード: manifest はあるが一部のtmpしか置換されていない → recover_commitで完了する
- ロールバック: manifestが無く.commit/にtmpだけ残っている → recover_commitで破棄される
- 冪等性: recover_commitを2回続けて呼んでも安全
- インポート: commitを呼ばずに終わると、Sources/NNNN/自体が孤児として残らない（§11.3）
"""

from __future__ import annotations

import json

import laspy
import numpy as np
import pytest

from core import project_store as ps


def _write_las(path, xyz: np.ndarray, scale: float = 0.001):
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.offsets = xyz.min(axis=0) if len(xyz) else [0.0, 0.0, 0.0]
    header.scales = [scale, scale, scale]
    las = laspy.LasData(header)
    las.x, las.y, las.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    las.write(str(path))


# ──────────────────────────────────────
# CommitContext / commit の基本動作
# ──────────────────────────────────────

def test_commit_applies_all_pairs_and_cleans_up(tmp_path):
    a_path, b_path = tmp_path / "a.npy", tmp_path / "b.npy"
    np.save(a_path, np.array([1, 2, 3]))
    np.save(b_path, np.array([4, 5, 6]))

    ctx = ps.begin_commit(tmp_path)
    ps._atomic_save_npy(a_path, np.array([10, 20, 30]), ctx=ctx)
    ps._atomic_save_npy(b_path, np.array([40, 50, 60]), ctx=ctx)
    # commitより前: まだ元の内容のまま
    assert np.array_equal(np.load(a_path), [1, 2, 3])

    ps.commit(ctx)

    assert not (tmp_path / ps.COMMIT_DIRNAME).exists()
    assert np.array_equal(np.load(a_path), [10, 20, 30])
    assert np.array_equal(np.load(b_path), [40, 50, 60])


def test_commit_with_no_pairs_is_a_noop(tmp_path):
    ctx = ps.begin_commit(tmp_path)
    ps.commit(ctx)
    assert not (tmp_path / ps.COMMIT_DIRNAME).exists()


# ──────────────────────────────────────
# recover_commit: ロールバック / ロールフォワード / 冪等性
# ──────────────────────────────────────

def test_recover_rolls_back_when_manifest_missing(tmp_path):
    """コミット点(manifest.jsonの置換)より前で中断: .commit/ごと破棄され、元のファイルは無傷。"""
    original = tmp_path / "x.npy"
    np.save(original, np.array([1, 2, 3]))

    ctx = ps.begin_commit(tmp_path)
    ps._atomic_save_npy(original, np.array([9, 9, 9]), ctx=ctx)
    assert (tmp_path / ps.COMMIT_DIRNAME).exists()
    assert not (tmp_path / ps.COMMIT_DIRNAME / ps.MANIFEST_NAME).exists()

    ps.recover_commit(tmp_path)

    assert not (tmp_path / ps.COMMIT_DIRNAME).exists()
    assert np.array_equal(np.load(original), [1, 2, 3])


def test_recover_rolls_forward_when_manifest_present(tmp_path):
    """コミット点の後、一部のペアだけ置換された状態で中断 → 再実行で残りが完了する。"""
    a_path, b_path = tmp_path / "a.npy", tmp_path / "b.npy"
    np.save(a_path, np.array([1]))
    np.save(b_path, np.array([2]))

    ctx = ps.begin_commit(tmp_path)
    ps._atomic_save_npy(a_path, np.array([100]), ctx=ctx)
    ps._atomic_save_npy(b_path, np.array([200]), ctx=ctx)

    # commit()の手順を手動でなぞり、「manifest書き込み後・aだけ置換済みでbは未置換」を再現する
    manifest_path = ctx.commit_dir / ps.MANIFEST_NAME
    manifest_path.write_text(json.dumps({"pairs": ctx.pairs}), encoding="utf-8")
    tmp_a, final_a = ctx.pairs[0]
    (tmp_path / tmp_a).replace(tmp_path / final_a)  # aだけ先に適用済みという状況を作る
    assert (tmp_path / ctx.pairs[1][0]).exists()  # bはまだ.commit/配下のtmpのまま

    ps.recover_commit(tmp_path)

    assert not (tmp_path / ps.COMMIT_DIRNAME).exists()
    assert int(np.load(a_path)[0]) == 100
    assert int(np.load(b_path)[0]) == 200


def test_recover_commit_is_idempotent(tmp_path):
    a_path = tmp_path / "a.npy"
    np.save(a_path, np.array([1]))
    ctx = ps.begin_commit(tmp_path)
    ps._atomic_save_npy(a_path, np.array([100]), ctx=ctx)
    ps.commit(ctx)

    ps.recover_commit(tmp_path)
    ps.recover_commit(tmp_path)
    assert int(np.load(a_path)[0]) == 100


def test_recover_commit_on_clean_project_does_nothing(tmp_path):
    """`.commit/`が存在しないプロジェクトでは何もしない（毎回のOpenで無条件に呼ばれるため）。"""
    ps.recover_commit(tmp_path)  # 例外を出さないこと


# ──────────────────────────────────────
# os.replace のリトライ（Windows: 他プロセスが開いている対策）
# ──────────────────────────────────────

def test_replace_with_retry_retries_then_succeeds(tmp_path, monkeypatch):
    src, dst = tmp_path / "src.txt", tmp_path / "dst.txt"
    src.write_text("x")
    calls = {"n": 0}
    original_replace = ps.os.replace

    def flaky(s, d):
        calls["n"] += 1
        if calls["n"] < 3:
            raise OSError("locked")
        return original_replace(s, d)

    monkeypatch.setattr(ps.os, "replace", flaky)
    monkeypatch.setattr(ps.time, "sleep", lambda s: None)

    ps._replace_with_retry(src, dst, attempts=5, delay=0)
    assert dst.read_text() == "x"
    assert calls["n"] == 3


def test_replace_with_retry_raises_after_exhausting_attempts(tmp_path, monkeypatch):
    src, dst = tmp_path / "src.txt", tmp_path / "dst.txt"
    src.write_text("x")

    def always_locked(s, d):
        raise OSError("locked")

    monkeypatch.setattr(ps.os, "replace", always_locked)
    monkeypatch.setattr(ps.time, "sleep", lambda s: None)
    with pytest.raises(OSError):
        ps._replace_with_retry(src, dst, attempts=3, delay=0)


# ──────────────────────────────────────
# インポートの孤児ディレクトリ防止（§11.3）
# ──────────────────────────────────────

def test_import_leaves_no_orphan_directory_when_commit_never_happens(tmp_path):
    xyz = np.random.default_rng(1).random((10, 3)) * 10
    las_path = tmp_path / "in.las"
    _write_las(las_path, xyz)

    folder = tmp_path / "project"
    dst = ps.source_dir(folder, 1)
    ctx = ps.begin_commit(folder)
    ps.import_las_to_npy(las_path, dst, ctx=ctx)
    # commit()を呼ばない = 中断を模擬

    assert not dst.exists()  # Sources/0001/ 自体がまだ存在しない

    ps.recover_commit(folder)  # 後始末（ロールバック）
    assert not (folder / ps.COMMIT_DIRNAME).exists()
    assert not dst.exists()


def test_import_with_commit_places_files_normally(tmp_path):
    xyz = np.random.default_rng(2).random((10, 3)) * 10
    las_path = tmp_path / "in.las"
    _write_las(las_path, xyz)

    folder = tmp_path / "project"
    dst = ps.source_dir(folder, 1)
    ctx = ps.begin_commit(folder)
    result = ps.import_las_to_npy(las_path, dst, ctx=ctx)
    ps.commit(ctx)

    assert result["n_points"] == 10
    assert (dst / "xyz.npy").exists()
    assert (dst / "assignment.npy").exists()
    assert not (folder / ps.COMMIT_DIRNAME).exists()


def test_import_without_ctx_is_unchanged(tmp_path):
    """ctxを渡さない場合は従来どおり即座に置換される（後方互換）。"""
    xyz = np.random.default_rng(3).random((5, 3)) * 10
    las_path = tmp_path / "in.las"
    _write_las(las_path, xyz)

    dst = tmp_path / "Sources" / "0001"
    result = ps.import_las_to_npy(las_path, dst)
    assert result["n_points"] == 5
    assert (dst / "xyz.npy").exists()
