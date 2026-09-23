"""
test_scene_depth_mask_reset.py
===============================
vispy の draw イベント配線規則（`EventEmitter.connect(position=...)`、
`vispy/util/event.py`）と GLIR コマンドの発行順序を偽物で複製し、
`PointCloudScene._restore_depth_mask` が毎フレームのクリアより前に
`glDepthMask(True)` を積むことを検証する（docs/height_clip_depth_mask_clear_plan.md §3/§4/§5.2）。

`PointCloudScene` は vispy の `SceneCanvas` を扱うため import すると GL 依存がテスト
スイートへ漏れる（`tests/test_scene_flush.py`/`tests/test_scene_plane_order.py` と同じ理由）。
①②③は vispy の配線規則そのものを偽物で複製するだけで、GL もキャンバスも起こさない
――実装コード（`ui/scene.py`）とは独立に保守が要る。④だけ `ui.scene` を import し、
`_restore_depth_mask` を偽 self に束ねて呼ぶ（キャンバスも `QApplication` も作らない）。
"""

from __future__ import annotations


# ──────────────────────────────────────
# ① `position='first'` の挿入規則
#    （`vispy/util/event.py: EventEmitter.connect()`
#     `idx = bounds[1] if position == 'first' else bounds[0]`、
#     before/after 無しなら `bounds = [len(callbacks), 0]`）
# ──────────────────────────────────────

class _FakeEmitter:
    """`EventEmitter.connect(position=...)` の挿入規則だけを複製する。"""

    def __init__(self):
        self._callbacks: list[str] = []

    def connect(self, callback: str, position: str = "first"):
        bounds = [len(self._callbacks), 0]
        idx = bounds[1] if position == "first" else bounds[0]
        self._callbacks.insert(idx, callback)

    def fire_order(self) -> list[str]:
        return list(self._callbacks)


def test_position_first_inserted_after_auto_connect_still_runs_before_it():
    emitter = _FakeEmitter()
    emitter.connect("on_draw")  # SceneCanvas生成時のauto_connect（キャンバス生成直後）

    emitter.connect("_restore_depth_mask", position="first")  # __init__末尾で後から繋ぐ

    assert emitter.fire_order() == ["_restore_depth_mask", "on_draw"]


def test_position_first_always_inserts_at_index_zero_regardless_of_call_order():
    emitter = _FakeEmitter()
    emitter.connect("a", position="first")
    emitter.connect("b", position="first")
    emitter.connect("c", position="first")

    # 後から繋いだものほど先頭に来る（最後にconnectした_restore_depth_maskが最も先頭）
    assert emitter.fire_order() == ["c", "b", "a"]


# ──────────────────────────────────────
# ② `position='last'` の `flush_commands` は必ず最後に来る
#    （`vispy/app/canvas.py:243`:
#     `self.events.draw.connect(self.context.flush_commands, position='last')`）
# ──────────────────────────────────────

def test_flush_commands_position_last_stays_after_first_handlers():
    emitter = _FakeEmitter()
    emitter.connect("on_draw")
    emitter.connect("_restore_depth_mask", position="first")
    emitter.connect("flush_commands", position="last")

    assert emitter.fire_order() == ["_restore_depth_mask", "on_draw", "flush_commands"]


# ──────────────────────────────────────
# ③ GLIRコマンドキューの順序：glDepthMask(True) が glClear より前に積まれる
# ──────────────────────────────────────

class _FakeGLIRQueue:
    """`GLContext.glir.command('FUNC', name, *args)` を偽物で複製する。"""

    def __init__(self):
        self.commands: list[tuple] = []

    def command(self, kind: str, name: str, *args):
        self.commands.append((kind, name, *args))


class _FakeContext:
    def __init__(self, queue: _FakeGLIRQueue):
        self.glir = queue

    def set_state(self, depth_mask: bool):
        self.glir.command("FUNC", "glDepthMask", bool(depth_mask))

    def clear(self, color, depth: bool):
        bits = 0
        if color is not None:
            bits |= 1  # GL_COLOR_BUFFER_BIT相当
        if depth:
            bits |= 2  # GL_DEPTH_BUFFER_BIT相当
        self.glir.command("FUNC", "glClear", bits)


def test_glDepthMask_true_queued_before_glClear():
    queue = _FakeGLIRQueue()
    ctx = _FakeContext(queue)

    # フレーム終了時に板がdepth_mask=Falseを残した想定 → 次フレーム先頭で戻す
    ctx.set_state(depth_mask=True)          # _restore_depth_mask（position='first'）
    ctx.clear(color=(0, 0, 0), depth=True)  # SceneCanvas._draw_scene のクリア
    ctx.set_state(depth_mask=False)         # 板のset_gl_state（フレーム最後）

    names = [c[1] for c in queue.commands]
    depth_mask_true_idx = names.index("glDepthMask")
    clear_idx = names.index("glClear")

    assert depth_mask_true_idx < clear_idx
    assert queue.commands[depth_mask_true_idx][2] is True


# ──────────────────────────────────────
# ④ PointCloudScene._restore_depth_mask 本体（偽selfに束ねて呼ぶ）
# ──────────────────────────────────────

def test_restore_depth_mask_calls_set_state_depth_mask_true_once():
    from ui.scene import PointCloudScene

    queue = _FakeGLIRQueue()

    class _FakeCanvas:
        def __init__(self):
            self.context = _FakeContext(queue)

    class _FakeSelf:
        def __init__(self):
            self.canvas = _FakeCanvas()

    fake_self = _FakeSelf()

    PointCloudScene._restore_depth_mask(fake_self)

    assert queue.commands == [("FUNC", "glDepthMask", True)]


def test_restore_depth_mask_accepts_no_event_argument():
    from ui.scene import PointCloudScene

    queue = _FakeGLIRQueue()

    class _FakeCanvas:
        def __init__(self):
            self.context = _FakeContext(queue)

    class _FakeSelf:
        def __init__(self):
            self.canvas = _FakeCanvas()

    fake_self = _FakeSelf()

    # canvas.events.draw のハンドラはevent引数を渡して呼ばれるが、
    # 素のテスト呼び出し（event省略）でも動くこと（event=Noneが既定）
    PointCloudScene._restore_depth_mask(fake_self, event=None)

    assert queue.commands == [("FUNC", "glDepthMask", True)]
