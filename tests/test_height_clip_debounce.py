"""
test_height_clip_debounce.py
==============================
`ui/height_clip_bar.py: HeightClipBar` のデバウンス規則（ドラッグ中はタイマーを張らない、
releaseでは必ずコミットする、interaction開始/終了はcommitと正しい順序で出る）だけを検証する
（docs/height_clip_slider_perf_plan.md §4.2/§4.6）。

`HeightClipBar` は QWidget（QTimer・QPainter依存）なので import すると Qt 依存が
テストスイートへ漏れる（`tests/test_scene_stride.py`/`test_scene_lod_holders.py` と同じ理由）。
ここでは `_on_slider_moved`/`_on_slider_released`/`_on_timeout`/`hideEvent` の
状態遷移だけを `_BarStateMachine` という偽オブジェクトへ複製する。QTimerの「動いているか」は
`_timer_active`という真偽値で置き換え、実際の待ち時間は再現しない（テストの関心は
「タイマーが張られるかどうか」であって「何ms後か」ではない）。
"""

from __future__ import annotations


class _BarStateMachine:
    """`HeightClipBar` のデバウンス・interaction状態だけを複製した偽オブジェクト。

    - `press()`   : `RangeSlider.mousePressEvent`相当（`_dragging = True`）
    - `move()`    : `_on_slider_moved`相当（`sig_moved`のたびに呼ぶ）
    - `release()` : `RangeSlider.mouseReleaseEvent` → `_on_slider_released`相当
    - `timeout()` : デバウンスタイマー満了（`_timer_active`が立っているときだけ効く）
    - `hide()`    : `hideEvent`相当（Apply/Cancel/Esc/アンロードでバーが畳まれる保険）
    """

    def __init__(self):
        self._dragging = False
        self._interacting = False
        self._timer_active = False
        self.commit_count = 0
        self.started_count = 0
        self.finished_count = 0
        self.events: list[str] = []

    def is_dragging(self) -> bool:
        return self._dragging

    def _begin_interaction(self):
        if self._interacting:
            return
        self._interacting = True
        self.started_count += 1
        self.events.append("started")

    def _end_interaction(self):
        if not self._interacting:
            return
        self._interacting = False
        self.finished_count += 1
        self.events.append("finished")

    def _commit(self):
        self.commit_count += 1
        self.events.append("committed")

    def press(self):
        self._dragging = True

    def move(self):
        self._begin_interaction()  # キーボード操作もここでinteractionに入る
        if not self.is_dragging():
            self._timer_active = True  # ドラッグ中は張らない（§4.2）
        else:
            self._timer_active = False

    def release(self):
        self._dragging = False
        self._timer_active = False  # timer.stop()
        self._commit()
        self._end_interaction()

    def timeout(self):
        if not self._timer_active:
            return
        self._timer_active = False
        self._commit()
        self._end_interaction()

    def hide(self):
        self._timer_active = False
        self._end_interaction()


def test_drag_with_pauses_commits_once_on_release():
    """(1) press → move×5（途中にtimeoutチャンスを挟む）→ releaseで、commitはちょうど1回
    （＝ドラッグ中は発火しない、§4.2）。"""
    m = _BarStateMachine()
    m.press()
    for _ in range(5):
        m.move()
        m.timeout()  # ドラッグ中はタイマーが張られていないので、呼んでも何も起きない
    assert m.commit_count == 0

    m.release()
    assert m.commit_count == 1


def test_keyboard_move_without_press_commits_on_timeout():
    """(2) press無しのmove（キーボード）→ timeoutでcommit 1回。"""
    m = _BarStateMachine()
    m.move()
    assert m.commit_count == 0

    m.timeout()
    assert m.commit_count == 1


def test_release_order_is_commit_then_interaction_finished():
    """(3) release時の順序が commit → interaction_finished（§4.6:
    逆にすると古い分割のままフル解像度で1フレーム描いてしまう）。"""
    m = _BarStateMachine()
    m.press()
    m.move()
    m.release()
    assert m.events[-2:] == ["committed", "finished"]


def test_hide_ends_interaction_without_extra_commit():
    """(4) hideでinteractionが必ず降り、commitは増えない。"""
    m = _BarStateMachine()
    m.press()
    m.move()
    assert m.finished_count == 0

    m.hide()
    assert m.finished_count == 1
    assert m.commit_count == 0

    m.hide()  # 冪等（Apply/Cancel/Esc/アンロードが重なって呼んでも壊れない）
    assert m.finished_count == 1


def test_started_and_finished_counts_balance():
    """(5) interaction_startedとinteraction_finishedの回数が必ず釣り合う。"""
    m = _BarStateMachine()
    for _ in range(3):
        m.press()
        m.move()
        m.release()
    assert m.started_count == m.finished_count == 3
