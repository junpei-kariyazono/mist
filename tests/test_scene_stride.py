"""
test_scene_stride.py
=====================
`ui/scene.py` のストライド粘着化（sticky stride, docs/visibility_toggle_perf_plan.md §4.2/§4.3）
の**更新規則**だけを検証する。

`PointCloudScene` は vispy の `SceneCanvas` を扱うため import すると GL 依存がテストスイートへ
漏れる（`tests/test_scene_flush.py` が `ui.scene.PointCloudScene` を使わないのと同じ理由）。
ここでは `commit_layers()` / `_on_stride_settle()` のストライド決定部分だけを `_StrideEngine`
という偽オブジェクトへ複製し、`tests/test_scene_flush.py` が `MistApp._redraw` を偽 self に
束ねて呼ぶのと同じ手口で規則を検証する。定数は `ui/scene.py` の値と手で合わせること
（`ui/advance_table_dialog.py` の `_ActionDelegate` が描画色を `main.py` のスタイルシートと
手で合わせているのと同じ事情。GLを起こさないので実装コードとは独立に保守が要る）。
"""

from __future__ import annotations


STATIC_BUDGET = 8_000_000        # ui/scene.py と同じ値
INTERACTIVE_BUDGET = 1_000_000   # ui/scene.py と同じ値
STRIDE_SETTLE_RATIO = 2.0        # ui/scene.py と同じ値


class _StrideEngine:
    """`PointCloudScene` のストライド粘着化ロジックだけを複製した偽オブジェクト。

    `commit(total)` が `commit_layers()` の先頭（`total > self._stride_basis` のときだけ
    再計算）に、`on_settle(total)` が `_on_stride_settle()` のヒステリシス判定に対応する。
    """

    def __init__(self):
        self._stride_basis = 0
        self._static_step = 1
        self._lod_step = 1
        self._lod_needed = False
        self.recompute_calls = 0

    def _recompute_strides(self, basis: int):
        self.recompute_calls += 1
        self._stride_basis = basis
        self._static_step = 1 if basis <= STATIC_BUDGET else -(-basis // STATIC_BUDGET)
        self._lod_step = 1 if basis <= INTERACTIVE_BUDGET else -(-basis // INTERACTIVE_BUDGET)
        self._lod_needed = self._lod_step > 1

    def commit(self, total: int):
        if total > self._stride_basis:
            self._recompute_strides(total)

    def on_settle(self, total: int):
        if total == 0 or total * STRIDE_SETTLE_RATIO > self._stride_basis:
            return
        self._recompute_strides(total)


def test_stride_not_raised_when_total_shrinks():
    """基準点数でステップを決めたあと、totalが縮んでもステップは変わらない
    （＝再アップロードが起きない、§4.2）。"""
    engine = _StrideEngine()
    engine.commit(50_000_000)
    static_before, lod_before = engine._static_step, engine._lod_step

    engine.commit(45_000_000)

    assert engine._static_step == static_before
    assert engine._lod_step == lod_before
    assert engine._stride_basis == 50_000_000


def test_stride_recomputed_when_budget_would_be_exceeded():
    """totalが基準を超えたら再計算され、不変条件S（total/step <= budget）が成り立つ。"""
    engine = _StrideEngine()
    engine.commit(50_000_000)

    engine.commit(55_000_000)

    assert engine._stride_basis == 55_000_000
    assert 55_000_000 / engine._static_step <= STATIC_BUDGET
    assert 55_000_000 / engine._lod_step <= INTERACTIVE_BUDGET


def test_settle_only_when_ratio_exceeded():
    """整定はtotal*RATIOが基準以下(=表示中が基準の1/RATIO以下)のときだけ発火する。"""
    engine = _StrideEngine()
    engine.commit(50_000_000)

    engine.on_settle(30_000_000)  # 30M*2=60M > 50M基準 → ヒステリシス未満、何もしない
    assert engine.recompute_calls == 1  # commit(50M)の1回だけ
    assert engine._stride_basis == 50_000_000

    engine.on_settle(20_000_000)  # 20M*2=40M <= 50M基準 → 発火
    assert engine.recompute_calls == 2
    assert engine._stride_basis == 20_000_000
