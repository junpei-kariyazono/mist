"""
test_scene_lod_holders.py
===========================
`ui/scene.py` の操作中LOD、保持者集合化（`_lod_holders`,
docs/height_clip_slider_perf_plan.md §4.1）の**更新規則**だけを検証する。

`PointCloudScene` は vispy の `SceneCanvas` を扱うため import すると GL 依存が
テストスイートへ漏れる（`tests/test_scene_stride.py` と同じ理由）。ここでは
`_enter_lod`/`_exit_lod` の保持者集合の出入りだけを `_LodEngine` という偽オブジェクトへ
複製し、同ファイルの手口（ロジックだけを複製し、定数・規則を手で合わせる）を踏襲する。
"""

from __future__ import annotations


class _LodEngine:
    """`PointCloudScene._enter_lod`/`_exit_lod` の保持者集合ロジックだけを複製した偽オブジェクト。

    `apply_calls` は `_apply_layer_visibility()` が呼ばれた回数に対応する
    （空⇔非空の遷移が起きたときだけ増える。保持者が2人目/1人目残っているだけの
    enter/exitでは増えない）。
    """

    def __init__(self):
        self._lod_holders: set[str] = set()
        self.apply_calls = 0

    @property
    def lod_active(self) -> bool:
        return bool(self._lod_holders)

    def enter_lod(self, holder: str):
        was_active = bool(self._lod_holders)
        self._lod_holders.add(holder)
        if not was_active:
            self.apply_calls += 1

    def exit_lod(self, holder: str):
        self._lod_holders.discard(holder)
        if not self._lod_holders:
            self.apply_calls += 1


def test_initial_state_is_not_lod():
    """(1) 誰も握っていない初期状態は非LOD。"""
    engine = _LodEngine()
    assert engine.lod_active is False


def test_single_holder_enters_and_exits():
    """(2) "camera" が握るとLOD、離すと非LOD。"""
    engine = _LodEngine()
    engine.enter_lod("camera")
    assert engine.lod_active is True
    engine.exit_lod("camera")
    assert engine.lod_active is False


def test_two_holders_stay_lod_until_both_release():
    """(3) "camera" と "overlay" が同時に握り、片方が離してもLODのまま。
    両方離して初めて戻る。"""
    engine = _LodEngine()
    engine.enter_lod("camera")
    engine.enter_lod("overlay")
    assert engine.lod_active is True

    engine.exit_lod("camera")
    assert engine.lod_active is True  # overlayがまだ握っている

    engine.exit_lod("overlay")
    assert engine.lod_active is False


def test_double_enter_and_exit_is_idempotent():
    """(4) 同じholderの二重enter/二重exitが壊さない。"""
    engine = _LodEngine()
    engine.enter_lod("wheel")
    engine.enter_lod("wheel")
    assert engine.lod_active is True
    assert engine._lod_holders == {"wheel"}

    engine.exit_lod("wheel")
    assert engine.lod_active is False
    engine.exit_lod("wheel")  # 二重exitでも例外なし・状態も変わらない
    assert engine.lod_active is False


def test_exit_without_enter_is_noop():
    """(5) 一度もenterしていないholderのexitが例外を出さない。"""
    engine = _LodEngine()
    engine.exit_lod("anim")
    assert engine.lod_active is False


def test_apply_only_fires_on_empty_nonempty_transition():
    """`_apply_layer_visibility`相当の呼び出しは空⇔非空の遷移でしか起きない
    （保持者が重なっている間の追加enter/exitはコストゼロ、§4.1）。"""
    engine = _LodEngine()
    engine.enter_lod("camera")
    assert engine.apply_calls == 1
    engine.enter_lod("overlay")
    assert engine.apply_calls == 1  # 既にLOD中なので追加のapplyは無い
    engine.exit_lod("camera")
    assert engine.apply_calls == 1  # overlayが残っているのでまだ非LODへ戻らない
    engine.exit_lod("overlay")
    assert engine.apply_calls == 2
