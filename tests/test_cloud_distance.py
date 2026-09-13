"""
test_cloud_distance.py
========================
core/cloud_distance.py（docs/c2c_distance_plan.md §5.8、間引き高速化フォローアップは
§12）のテスト。

`build_index` / `min_distance` / `min_distance_to_many` / `_stride_decimate` の純関数
だけを叩く。GUIのテストは書かない。`TreeStore`もディスクも使わない（core側がQtも
`TreeStore`もimportしない設計なので、手で組んだ小さなndarrayだけでテストが成立する）。

§5.8の10項目（`step`を渡さない＝間引きなしの既定動作）は無改造のまま。
§12の追記分（`_stride_decimate`単体、ストライド間引き有効時に真の値を下回らない
こと）を末尾に追加している。
"""

from __future__ import annotations

import math

import numpy as np

from core.cloud_distance import (
    build_index, min_distance, min_distance_to_many, _stride_decimate,
)


def _brute_force_min(a: np.ndarray, b: np.ndarray) -> float:
    """厳密解の突き合わせ用の総当たり（§3.8/§5.8の項目1）。"""
    diff = a[:, None, :] - b[None, :, :]
    return math.sqrt(((diff ** 2).sum(-1)).min())


def _target(xyz: np.ndarray):
    index = build_index(xyz)
    lo = xyz.min(axis=0)
    hi = xyz.max(axis=0)
    return index, lo, hi


# ──────────────────────────────────────
# 1. 総当たりとの一致（50組、乱数の小さい点群）
# ──────────────────────────────────────

def test_matches_brute_force():
    rng = np.random.default_rng(0)
    for _ in range(50):
        na = rng.integers(1, 61)
        nb = rng.integers(1, 61)
        a = rng.uniform(-10, 10, size=(na, 3)) + rng.uniform(-100, 100, size=3)
        b = rng.uniform(-10, 10, size=(nb, 3)) + rng.uniform(-100, 100, size=3)

        index, lo, hi = _target(a)
        got = min_distance(index, lo, hi, b)
        expected = _brute_force_min(a, b)
        assert abs(got - expected) < 1e-9


# ──────────────────────────────────────
# 2. 間引きが答えを落とさない（最短点が必ずサブサンプルから外れる配置）
# ──────────────────────────────────────

def test_subsample_does_not_miss_true_minimum():
    # ターゲットはXYZ (0,0,0) 付近の1点。
    target = np.array([[0.0, 0.0, 0.0]])
    # 相手: 大半は遠くに離れているが、末尾の1点だけがターゲットに極めて近い。
    # sample_cap=10 かつ len(other)=1000 なら step=100 で、サブサンプルは
    # インデックス 0,100,200,...,900 のみ → 最短点(index=999)は必ず外れる。
    far = np.full((999, 3), 1000.0)
    near = np.array([[0.001, 0.0, 0.0]])
    other = np.vstack([far, near])

    index, lo, hi = _target(target)
    got = min_distance(index, lo, hi, other, sample_cap=10)
    assert abs(got - 0.001) < 1e-9


# ──────────────────────────────────────
# 3. 1点 対 1点
# ──────────────────────────────────────

def test_single_point_pair():
    target = np.array([[0.0, 0.0, 0.0]])
    other = np.array([[3.0, 4.0, 0.0]])
    index, lo, hi = _target(target)
    assert min_distance(index, lo, hi, other) == 5.0


# ──────────────────────────────────────
# 4. 同一点を含む（早期returnの経路）
# ──────────────────────────────────────

def test_shared_point_gives_zero():
    target = np.array([[1.0, 2.0, 3.0], [5.0, 5.0, 5.0]])
    other = np.array([[1.0, 2.0, 3.0], [9.0, 9.0, 9.0]])
    index, lo, hi = _target(target)
    assert min_distance(index, lo, hi, other) == 0.0


# ──────────────────────────────────────
# 5. 相手が0点 → None
# ──────────────────────────────────────

def test_empty_other_returns_none():
    target = np.array([[0.0, 0.0, 0.0]])
    other = np.empty((0, 3))
    index, lo, hi = _target(target)
    assert min_distance(index, lo, hi, other) is None


# ──────────────────────────────────────
# 6. ターゲットが0点 → 全キーがNone（相手の中身を見ない）
# ──────────────────────────────────────

def test_empty_target_returns_all_none_without_reading_others():
    target = np.empty((0, 3))
    others = {
        "a": np.array([[1.0, 2.0, 3.0]]),
        "b": np.empty((0, 3)),
    }
    result = min_distance_to_many(target, others)
    assert result == {"a": None, "b": None}


# ──────────────────────────────────────
# 7. othersが空 → 空dict。例外を投げない
# ──────────────────────────────────────

def test_empty_others_dict():
    target = np.array([[0.0, 0.0, 0.0]])
    assert min_distance_to_many(target, {}) == {}


# ──────────────────────────────────────
# 8. 1軸だけ離れている（3Dで測れていることの確認、§1.2）
# ──────────────────────────────────────

def test_z_only_offset_is_measured_in_3d():
    xs, ys = np.meshgrid(np.arange(5.0), np.arange(5.0))
    target = np.stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)], axis=1)
    other = target.copy()
    other[:, 2] += 10.0

    index, lo, hi = _target(target)
    got = min_distance(index, lo, hi, other)
    assert abs(got - 10.0) < 1e-9


# ──────────────────────────────────────
# 9. on_progress が (1,N) ... (N,N) とN回呼ばれる
# ──────────────────────────────────────

def test_on_progress_called_once_per_other():
    target = np.array([[0.0, 0.0, 0.0]])
    others = {i: np.array([[float(i), 0.0, 0.0]]) for i in range(1, 6)}
    calls = []
    min_distance_to_many(target, others, on_progress=lambda done, total: calls.append((done, total)))
    assert calls == [(i, 5) for i in range(1, 6)]


# ──────────────────────────────────────
# 10. キーが任意（int・タプルの両方）
# ──────────────────────────────────────

def test_arbitrary_key_types():
    target = np.array([[0.0, 0.0, 0.0]])
    others = {
        3: np.array([[1.0, 0.0, 0.0]]),
        ("tree", 7): np.array([[2.0, 0.0, 0.0]]),
    }
    result = min_distance_to_many(target, others)
    assert set(result.keys()) == {3, ("tree", 7)}
    assert result[3] == 1.0
    assert result[("tree", 7)] == 2.0


# ──────────────────────────────────────
# 12. 追記2: ストライド間引き（10%、高速化フォローアップの簡略化、計画§12）
#
# `_stride_decimate`は既定で`_DOWNSAMPLE_MIN_POINTS`（10万点）未満の点群を素通しする
# （速度は変わらず精度だけ落ちるため、モジュールの冒頭コメント参照）。以下のテストは
# 小さい配列で間引きロジックそのものを検証するため、`min_points=2`
# （`build_index`/`min_distance`/`min_distance_to_many`でも同じ`min_points`引数）で
# この閾値を無効化している。
# ──────────────────────────────────────

def test_stride_decimate_keeps_every_nth_point():
    pts = np.arange(30).reshape(10, 3).astype(float)
    result = _stride_decimate(pts, step=2, min_points=2)
    assert np.array_equal(result, pts[::2])


def test_stride_decimate_disabled_is_noop():
    pts = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]])
    assert np.array_equal(_stride_decimate(pts, None, min_points=2), pts)


def test_stride_decimate_step_one_is_noop():
    pts = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]])
    assert np.array_equal(_stride_decimate(pts, 1, min_points=2), pts)


def test_stride_decimate_skips_below_min_points():
    pts = np.arange(30).reshape(10, 3).astype(float)
    result = _stride_decimate(pts, step=2)  # min_points既定＝10万点、10点では間引かれない
    assert np.array_equal(result, pts)


def test_other_side_stride_decimation_never_undershoots_true_minimum():
    rng = np.random.default_rng(2)
    for _ in range(30):
        na = rng.integers(20, 100)
        nb = rng.integers(20, 100)
        center_a = rng.uniform(-5, 5, size=3)
        center_b = rng.uniform(-5, 5, size=3)
        a = center_a + rng.uniform(-0.5, 0.5, size=(na, 3))
        b = center_b + rng.uniform(-0.5, 0.5, size=(nb, 3))

        index, lo, hi = _target(a)
        got = min_distance(index, lo, hi, b, step=10, min_points=2)
        expected = _brute_force_min(a, b)
        assert got >= expected - 1e-9


def test_target_side_stride_decimation_never_undershoots_true_minimum():
    rng = np.random.default_rng(3)
    target = rng.uniform(-0.5, 0.5, size=(200, 3)) + np.array([1.0, 1.0, 1.0])
    other = rng.uniform(-0.5, 0.5, size=(50, 3)) + np.array([3.0, 1.0, 1.0])

    # ターゲット側が実際に間引かれていることの確認（そうでないとこのテストの意味がない）
    decimated_index = build_index(target, step=10, min_points=2)
    assert decimated_index.n < len(target)

    got = min_distance_to_many(target, {"o": other}, step=10, min_points=2)["o"]
    expected = _brute_force_min(target, other)
    assert got >= expected - 1e-9
