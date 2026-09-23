# Edit中の3DViewに黒い残像が残る — 実装手順書

対象ブランチ: `dev_20260904` / 作成: 2026-09-22
関連: `docs/height_clip_edit_polish_plan.md`（対策A＝`order`／対策B＝`depth_mask` を入れた手順書。**本書はその対策Bの取りこぼしを塞ぐ続き**）、
`docs/height_clip_bottom_bar_plan.md`（ダークアウトとプレビュー平面の導入）

---

## 0. 何を変えるか

`docs/height_clip_edit_polish_plan.md` の対策B（プレビュー平面に `depth_mask=False`、
他の visual に `update_gl_state(depth_mask=True)`）を入れたあと、
**Edit 中の 3D ビューに背景色のままの「黒い残像」が残る**ようになった。

原因は板そのものではなく、**`glClear` の深度クリアが `glDepthMask(GL_FALSE)` で
マスクされて効かなくなっていること**である（§3）。
対策Bは「他の visual で `True` に戻す」で state の持ち越しを塞いだつもりだったが、
**戻す処理が走るのは毎フレームのクリアの“後”**で、
クリアの瞬間だけ `False` のまま残る（§3.2）。

- 変えるのは `ui/scene.py` 1 ファイルに**メソッド 1 つと `connect` 1 行**だけ
- **対策A（`HEIGHT_PLANE_ORDER`）も対策B（`depth_mask=False` と 5 か所の `True` 明示）も撤去しない。**
  どちらも意図どおり動いている
- `core/` `main.py` は一切触らない。データ構造・永続層・描画ロジックも変わらない
- 見た目の仕様（板の色・大きさ・枚数、`dim_color`、帯の扱い）は変えない。
  変わるのは**毎フレームの先頭で深度マスクを `True` に戻す**ことだけ

---

## 1. 決定事項

### 1.1 ユーザーが決めたこと

| 聞いたこと | 回答 |
|---|---|
| 対策（案A: クリア前に深度マスクを戻す ／ 案B: 対策Bをセットで撤去） | **案A** |

### 1.2 本書で決めたこと（根拠は §2・§4・§8）

| 項目 | 決定 | 根拠 |
|---|---|---|
| 戻す場所 | **`canvas.events.draw` に `position='first'` で繋いだハンドラ**。`_draw_scene` のクリアより前に `glDepthMask(True)` を積む | クリアは `_draw_scene`（`SceneCanvas.on_draw` の中）で発行される。draw イベントの先頭に割り込めるのはここだけ（§2.1〜§2.3） |
| 発行の手段 | **`self.canvas.context.set_state(depth_mask=True)`**。`gloo.set_state(...)` は使わない | `gloo.set_state` は「今カレントなキャンバス」を見に行く。コンテキストを明示すれば、カレント判定に依存しない（§2.4） |
| 常時実行か、板がある間だけか | **常時**（条件分岐を入れない） | 1 フレームあたり `glDepthMask` 1 回。分岐を足すと「板を消した直後の 1 フレーム」を取りこぼす経路が生まれる（§8） |
| 対策B（`depth_mask=False` と 5 か所の `True`）の扱い | **そのまま残す** | 板同士が両方半透明に見える効果は仕様どおり出ている。5 か所の `True` 明示は、将来 `order` が崩れて板が点より前に描かれたときの保険として意味が残る（§4.3） |
| `blend` / `blend_func` など他の state も戻すか | **戻さない。`depth_mask` だけ** | `glClear` に影響する書き込みマスクのうち、このコードが触っているのは深度マスクだけ。`glColorMask` は誰も触っていない（§4.4） |
| `canvas.render()` 経路 | **対象外**（§10 へ持ち越し） | `render()` は draw イベントを出さずに `_draw_scene` を直接呼ぶので同じ穴が開くが、**このリポジトリに `render()` の呼び出しは 1 か所も無い**（§2.5） |
| テスト | **vispy の規則を偽物で複製する方式**（`tests/test_scene_plane_order.py` と同じ手口）＋ハンドラ本体を偽 self に束ねて呼ぶ | GL を起こさない。§5.3 |

---

## 2. 前提（コードを読んで分かったこと）

推測ではなく、`requirements.txt` が固定している **vispy 0.16.2 の実物**
（`pip download vispy==0.16.2` で wheel を落として中を読んだ）と
`dev_20260904` の現物を読んで確かめた事実。行番号は本書作成時点。

### 2.1 クリアは `_draw_scene` の中で、ビジュアルより前に 1 回だけ出る

`vispy/scene/canvas.py:281-284`:

```python
def _draw_scene(self, bgcolor=None):
    if bgcolor is None:
        bgcolor = self._bgcolor
    self.context.clear(color=bgcolor, depth=True)
    self.draw_visual(self.scene)
```

`vispy/gloo/wrappers.py:186-215` の `clear()` は、ビットを立てて
**`glClear` を 1 本投げるだけ**である。**深度マスクを戻す処理は入っていない。**

```python
bits = 0
... bits |= gl.GL_COLOR_BUFFER_BIT
... bits |= gl.GL_DEPTH_BUFFER_BIT
... bits |= gl.GL_STENCIL_BUFFER_BIT
self.glir.command('FUNC', 'glClear', bits)
```

### 2.2 `glClear` は書き込みマスクの影響を受ける

OpenGL 仕様（`glClear` のリファレンス）:

> The pixel ownership test, the scissor test, dithering, and **the buffer writemasks**
> affect the operation of `glClear`.

`glDepthMask(GL_FALSE)` は深度バッファの書き込みマスクである。
したがって **`glDepthMask(GL_FALSE)` のまま `glClear(GL_DEPTH_BUFFER_BIT)` を呼んでも、
深度バッファは 1 ビットも変わらない**。カラーマスクは誰も触っていないので、
`GL_COLOR_BUFFER_BIT` のほうは普通に効く。

### 2.3 draw イベントのコールバックは「リストの先頭から順に」呼ばれ、`position='first'` は先頭に挿す

`vispy/util/event.py` の `EventEmitter.connect()`:

```python
idx = bounds[1] if position == 'first' else bounds[0]  # 'last'
self._callbacks.insert(idx, callback)
```

`before`/`after` を指定しなければ `bounds = [len(callbacks), 0]` なので、
**`position='first'`（既定値）は常に index 0 に挿入する**。
発火は `self._callbacks[:]` を先頭から回すだけ。

`SceneCanvas.on_draw` は `EmitterGroup` の `auto_connect`
（`auto_connect_format = "on_%s"` → `emitter.connect((source, 'on_draw'))`）で
**キャンバス生成時に**繋がれている。`PointCloudScene.__init__` が
`SceneCanvas(...)` を作ったあとに `position='first'` で繋げば、
**必ず `on_draw` より前**に入る。

`vispy/app/canvas.py:243` は逆側を押さえている:

```python
self.events.draw.connect(self.context.flush_commands, position='last')
```

GLIR キューが実際に GPU へ流れるのはここなので、
**同じ draw の中で積んだコマンドは積んだ順に実行される**。
`glDepthMask(True)` → `glClear` → 各ビジュアルの `set_state`／`draw` の順になる。

### 2.4 `context.set_state(depth_mask=True)` は `glDepthMask` を 1 本積むだけ

`vispy/gloo/context.py:86` — `class GLContext(BaseGlooFunctions)`。
`BaseGlooFunctions`（`gloo/wrappers.py:92`）が `set_state` と `set_depth_mask` を持つ。

`gloo/wrappers.py:28-29`:

```python
_setters = [s[4:] for s in __all__
            if s.startswith('set_') and s != 'set_state']
```

`set_depth_mask` が `__all__` にあるので、`set_state(depth_mask=True)` は
`set_depth_mask(True)` へ振り分けられ、`gloo/wrappers.py:390-398`:

```python
self.glir.command('FUNC', 'glDepthMask', bool(flag))
```

**state のキャッシュや重複排除は無い。**毎フレーム 1 本積まれるが、
`glDepthMask` は状態設定 1 回ぶんで、計測に出る負荷ではない。

`gloo.set_state(...)`（モジュール関数）は `get_current_canvas().context` を引く。
draw ハンドラの中ではカレントになっているはずだが、
**`self.canvas.context` を直接使えばその前提が要らない**。

### 2.5 `canvas.render()` は draw イベントを出さずに `_draw_scene` を呼ぶ

`vispy/scene/canvas.py:240-278` の `render()` は FBO を積んでから
`self._draw_scene(bgcolor=bgcolor)` を**直接**呼ぶ。draw イベントは発火しない。
→ このハンドラは走らない。

ただし **`ui/` `core/` `main.py` を全文検索して `.render(` の呼び出しは 1 件も無い**
（スクリーンショット機能が未実装）。いま塞ぐ必要は無いので §10 へ回す。

### 2.6 現状の実装（対策A/B は入っている）

| 場所 | 現状 |
|---|---|
| `ui/scene.py:154` | `HEIGHT_PLANE_ORDER = 10` |
| `ui/scene.py:567` | `plane.set_gl_state('translucent', depth_test=True, cull_face=False, depth_mask=False)` |
| `ui/scene.py:568` | `plane.order = HEIGHT_PLANE_ORDER`（`parent` 代入より前。正しい） |
| `ui/scene.py:288` `:292` `:297` | ピボット gizmo（`_center_marker` / `_center_axes` / `_center_circles`）の `update_gl_state(depth_mask=True)` |
| `ui/scene.py:419` | `_get_or_create_marker` の `update_gl_state(depth_mask=True)`（静止用・LOD 用の両方が通る） |
| `ui/scene.py:909` | `_polygon_line` の `update_gl_state(depth_mask=True)` |
| `ui/scene.py:232-236` | `SceneCanvas(keys=None, bgcolor=SCENE_BG_RGB, show=False)` |
| `ui/scene.py:308-311` | `canvas.events.mouse_press/mouse_release/mouse_move/mouse_wheel` の `connect`（`__init__` の末尾） |
| `core/format_utils.py:29` | `SCENE_BG_RGB = (0.102, 0.102, 0.102)`（＝`#1a1a1a`、ほぼ黒） |

`canvas.events.draw` に繋いでいるものは**このリポジトリには 1 つも無い**
（`ui/` `core/` `main.py` を全文検索）。

---

## 3. 原因

### 3.1 連鎖

1. 板は `order = HEIGHT_PLANE_ORDER (10)` なので、**そのフレームで最後に描かれる visual** になった
   （`docs/height_clip_edit_polish_plan.md` §4.1 の狙いどおり。`ui/scene.py:568`）
2. `Visual.draw()` → `_configure_gl_state()` → `gloo.set_state(**gl_state)`
   （`vispy/visuals/visual.py:512, 520-521`）が **`glDepthMask(False)` を発行**する
3. gloo の GL 状態はグローバルで、**フレームを跨いで残る**
   （`docs/height_clip_edit_polish_plan.md` §2.2 に書いてあるとおり）
4. 次のフレームの先頭で `_draw_scene()` が `glClear(GL_COLOR | GL_DEPTH | GL_STENCIL)` を投げる（§2.1）
5. §2.2 のとおり **`GL_DEPTH_BUFFER_BIT` は無視され、深度バッファは前フレームの値のまま残る**
6. カラーバッファだけは背景色（`#1a1a1a`）でクリアされる。
   そこへ点を描こうとしても、**前フレームまでに書かれた深度より奥の点は深度テストで捨てられる**
7. 描かれなかった領域が背景色のまま残る ＝ **真っ黒のシルエット（残像）**

### 3.2 対策Bの「点レイヤ側で `True` に戻す」がここでは効かない理由

`ui/scene.py:288 :292 :297 :419 :909` の `update_gl_state(depth_mask=True)` は正しく入っている。
**ただしそれが実行されるのはクリアの「後」である。**

```
フレーム N   : ... → Markers(depth_mask=True) → ... → 板(depth_mask=False)   ← ここで終わる
フレーム N+1 : glClear(COLOR|DEPTH)  ← 誰も True に戻していない。深度が消えない
               → Markers(depth_mask=True) → ... → 板(depth_mask=False)
```

板が列の最後（§2.6）、クリアが次フレームの最初。**このすき間だけ誰も `True` に戻していない。**
対策Bは「フレーム内での持ち越し」は塞いだが、「フレーム間の持ち越し」は塞げていなかった。

### 3.3 症状の性質（実機での確認の手がかり）

深度テストは `GL_LESS` なので、**深度バッファには Edit 開始以降の全フレームの最小値が蓄積する**。
したがって:

| 観察 | 説明 |
|---|---|
| **カメラを回すほど黒い領域が増えていく** | 回した先々で書かれた深度が消えずに積み上がるため |
| 1 フレーム止めただけでは目立たない | 同じ絵を描き直す限り同じ深度になるので落ちない |
| **Cancel / Apply で Edit を抜けると直る** | 板が捨てられ、最後に描かれるのが `depth_mask=True` の `Markers` に戻るので、次のクリアが通る |
| 板を出さない通常表示では絶対に起きない | `depth_mask=False` を出す visual が板しか無いため |

**この 3 つが実機で合っていれば §3.1 の推論は確定**である（§7-1）。

---

## 4. 対策の設計

### 4.1 毎フレームの先頭で深度マスクを `True` に戻す

`PointCloudScene.__init__` の末尾、既存の `canvas.events.*` の `connect` 群（`ui/scene.py:308-311`）
と同じ場所に 1 行足す。

```python
        # 板(depth_mask=False)がフレーム最後に描かれるので、glDepthMask(False)が次フレームへ
        # 持ち越される。glClearは書き込みマスクの影響を受けるため、戻さないと深度バッファが
        # クリアされず前フレームの深度が残る（＝黒い残像、
        # docs/height_clip_depth_mask_clear_plan.md §3.1）。position='first'は
        # SceneCanvas.on_draw（＝_draw_sceneのclear）より前に入るための指定（§2.3）
        self.canvas.events.draw.connect(self._restore_depth_mask, position='first')
        self.canvas.events.mouse_press.connect(self._on_mouse_press)
        ...
```

メソッド本体は `request_update()` / `flush_to_screen()`（`ui/scene.py:469-508`）の
すぐ下、同じ「描画まわり」の区画に置く。

```python
    def _restore_depth_mask(self, event=None):
        """各フレームのクリアより前に深度マスクを True へ戻す（§3/§4.1）。

        高さクリップのプレビュー平面は `depth_mask=False`（板同士が両方半透明に見えるように、
        docs/height_clip_edit_polish_plan.md §4.2）かつ `order=HEIGHT_PLANE_ORDER` で
        **フレームの最後**に描かれる。gloo の GL 状態はグローバルなので、
        `glDepthMask(False)` がそのまま次のフレームへ持ち越される。

        OpenGL の `glClear` は**書き込みマスクの影響を受ける**ので、深度マスクが False の
        ままだと `SceneCanvas._draw_scene()` の `clear(depth=True)` が**深度バッファを
        クリアしない**。結果、前フレームまでの深度が残り続け、奥に来た点が深度テストで
        捨てられて背景色（#1a1a1a）のシルエット＝黒い残像になる。

        他の visual 側の `update_gl_state(depth_mask=True)`（`:288` `:292` `:297` `:419`
        `:909`）は**クリアより後**に走るので、ここを代替できない。

        `gloo.set_state()` ではなく `canvas.context.set_state()` を使うのは、
        「今カレントなキャンバス」の判定に依存させないため（§2.4）。
        """
        self.canvas.context.set_state(depth_mask=True)
```

`event=None` を既定にしておくのは、テストから素で呼べるようにするため（§5.3）。

### 4.2 なぜ `position='first'` で足りるのか

`EventEmitter.connect()` は `before`/`after` を指定しなければ
`position='first'` で**必ず index 0 に挿入**する（§2.3）。
`SceneCanvas.on_draw` はキャンバス生成時に繋がれているので、
`SceneCanvas(...)` の**後**に繋ぐ本行は常にその前に入る。
`__init__` の中で `canvas` 生成より後ならどこに書いても結果は同じだが、
**既存の `connect` 群と並べる**ほうが見つけやすい。

> `before='on_draw'` のような指定は使わない。auto_connect は `ref=False` で繋ぐので
> `on_draw` には文字列の ref が付いておらず、`before` の照合に使えない（§2.3）。

### 4.3 対策B（`depth_mask=False` と 5 か所の `True`）は残す

- `depth_mask=False` は「2 枚の板が同じ側から見て両方半透明に見える」ための指定で、
  これは意図どおり動いている
- 5 か所の `update_gl_state(depth_mask=True)` は、本対策が入れば
  「クリア前に必ず `True`、板だけが `False`、板はフレーム最後」という並びになるので
  **実質的には冗長**になる。だが `HEIGHT_PLANE_ORDER` が将来崩れて板が点より前に
  描かれた場合の保険として意味が残るため、**撤去しない**
- `docs/height_clip_edit_polish_plan.md` §4.2 の「`depth_mask=False` と 5 か所の `True` は
  セット。片方だけ入れてはならない」は**そのまま有効**。本書はそこに
  「**さらにフレーム先頭で戻す 1 本が要る**」を足す

### 4.4 戻すのは `depth_mask` だけ

`glClear` に影響する書き込みマスクは `glDepthMask` / `glColorMask` / `glStencilMask`。
このリポジトリが `set_gl_state` / `update_gl_state` で触っているのは `depth_mask` だけで、
`color_mask` と `stencil_mask` は一度も現れない（`ui/` を全文検索）。
**予防的に足さない**――足すと「何が実際に問題なのか」がコードから読めなくなる。

---

## 5. 変更箇所

### 5.1 `ui/scene.py`

1. `_restore_depth_mask()` を `flush_to_screen()`（`:479-508`）の直後に追加（§4.1 のコード）
2. `__init__` 末尾の `connect` 群（`:308-311`）の**先頭**に
   `self.canvas.events.draw.connect(self._restore_depth_mask, position='first')` を追加（§4.1）
3. ファイル冒頭の関数一覧（`:58-66` の「高さクリップ プレビュー平面」の段落）に、
   `depth_mask=False` の説明の続きとして 1 行足す:

   ```
                             さらに毎フレームのクリア前に _restore_depth_mask が
                             depth_mask=True へ戻す——glClearは書き込みマスクの影響を
                             受けるため、戻さないと深度バッファがクリアされず黒い残像が残る
                             （docs/height_clip_depth_mask_clear_plan.md §3）
   ```

**他のファイルは変更しない。**

### 5.2 `tests/test_scene_depth_mask_reset.py`（新規）

GL を起こさない。`tests/test_scene_plane_order.py` と同じ断り書きを冒頭に置く
（vispy の規則を複製しているので実装と独立に保守が要る）。

| # | 内容 |
|---|---|
| ① | `connect(position='first')` の挿入規則（`util/event.py` の `idx = bounds[1] if position == 'first' else bounds[0]`、`before`/`after` 無しなら `bounds=[len, 0]`）を偽エミッタで複製し、**後から `position='first'` で繋いだハンドラが `on_draw` より前に来る**こと |
| ② | 同じ偽エミッタで、`position='last'` の `flush_commands`（`app/canvas.py:243`）が**必ず最後**に来ること |
| ③ | コマンドキューの順序: 偽コンテキストへ「reset → clear → visual の set_state/draw」を流し、**`glDepthMask(True)` が `glClear` より前**に積まれること |
| ④ | `PointCloudScene._restore_depth_mask` を偽 self（`canvas.context` だけ持つ）に束ねて呼び、`set_state(depth_mask=True)` が**ちょうど 1 回**呼ばれること。引数なしでも `event=None` で呼べること |

④ は `ui.scene` を import する。`tests/test_scene_flush.py` が `import main`（→ `ui.scene` を
巻き込む）で既に通っているので、スイートとしての前提は変わらない。
**キャンバスも `QApplication` も作らない**こと。

### 5.3 `CLAUDE.md`

| 箇所 | 直す内容 |
|---|---|
| `:1589-1597`（プレビュー平面の `depth_mask` の段落） | 末尾に追記: 「`depth_mask=False` は**フレーム間**にも漏れる。`glClear` is affected by the buffer writemasks, so a leftover `glDepthMask(GL_FALSE)` makes `SceneCanvas._draw_scene()`'s `clear(depth=True)` a no-op for depth and the previous frame's depth values survive, punching background-colored holes into the next frame. `PointCloudScene._restore_depth_mask`, connected to `canvas.events.draw` with `position='first'`, puts `glDepthMask(True)` into the GLIR queue **before** the clear. The five per-visual `depth_mask=True` restores run **after** the clear and cannot substitute for it (docs/height_clip_depth_mask_clear_plan.md §3.2).」 |
| `:1849-1852`（gizmo と板は `_markers` の外、の段落） | 「the preview planes are the one visual with `order=HEIGHT_PLANE_ORDER` and `depth_mask=False`」の後に「— and the one reason `_restore_depth_mask` exists」を足す |

---

## 6. 作業順

1. `tests/test_scene_depth_mask_reset.py` の ①②③ を先に書く（vispy の規則の複製なので、
   実装の前に書けるし、書けることがこの対策の前提が正しいことの確認になる）
2. `ui/scene.py` に `_restore_depth_mask()` を追加し、`__init__` で `connect` する（§5.1 の 1・2）
3. `tests/test_scene_depth_mask_reset.py` の ④ を足す。`python -m pytest` 全件通ること
4. `QT_QPA_PLATFORM=offscreen` で `MistApp` が構築できること
5. **実機で §7 を確認する。1 と 2 が両方通ることが最優先**
6. `ui/scene.py` の関数一覧（§5.1 の 3）と `CLAUDE.md`（§5.3）を更新

---

## 7. 実機での確認項目

**直ったことの確認**

1. `height_range` 未適用の状態で Edit を押し、**ハンドルを動かしてからカメラをぐるぐる回す**。
   **黒い領域が一切増えないこと**。（対策前は回すほど増えたはず ＝ §3.3）
2. 真上・斜め上・水平・斜め下・真下から見て、どの向きでも点が正しく描かれること
3. Edit に入ったまま 1 分ほど回し続けても、画面が黒く埋まっていかないこと

**壊していないことの確認（対策A/B の再確認）**

4. 帯の外の点が**上下とも**暗い色で見えること（対策A の効果が残っている）
5. 真下から見て**青とオレンジの板が両方見える**こと（対策B の効果が残っている）
6. Edit を抜けたあと、通常表示で**奥の点が手前の点を上書きしない**こと
7. ピボット表示（Set Center の丸と軸）とポリゴン選択の線が今までどおり見えること
8. Esc / Cancel / Apply / アンロード / Close Project の 5 経路で Edit を抜けても
   板と `:dim` が残らないこと

**性能**

9. Edit 中にスライダーを動かしたときの体感が、対策前と変わらないこと
   （1 フレームあたり `glDepthMask` 1 回。差が出たら別の原因）

---

## 8. 検討して却下した案（要旨。詳細は `claude/height_clip_depth_mask_clear_decisions.md`）

| 案 | 却下理由 |
|---|---|
| 対策B（`depth_mask=False` と 5 か所の `True`）をセットで撤去する | 確実に直るが、「真下から見ると上の板が消える」が戻る。ユーザーが案Aを選んだ |
| 板を `depth_test=False` にする | 深度テストごと切れるので、板より手前にある点まで板に塗り潰される。`order` で最後に描いている以上、`depth_test=True` + `depth_mask=False` が半透明板の正しい組み合わせ |
| 板より後ろに描かれる「state を戻すためだけの visual」を `order=20` で足す | 動くが、**見えないノードを 1 つ増やして描画順に意味を持たせる**という、いちばん読めない解になる。しかも `visible=False` にすると `draw()` が呼ばれず戻らない（`scene/canvas.py:320-330` の invisible_node スキップ） |
| `canvas.events.draw` に `position='last'` で繋いで、フレームの最後に戻す | `flush_commands` も `position='last'` で繋がれている（`app/canvas.py:243`）。同じ 'last' 同士の順序は挿入順に依存し、**後から繋いだほうが後ろに入る**ので動きはする。だが「flush の前か後か」に暗黙に依存する。クリアの直前に置くほうが因果が近い |
| `hide_height_clip_preview()` の中で `True` に戻す | Edit を**抜けるとき**しか走らない。残像は Edit 中に出ているので意味が無い |
| `set_height_clip_preview()` の中で戻す | スライダー操作のたびにしか走らない。カメラを回しているだけのフレームを取りこぼす |
| 板がある間だけハンドラを繋ぐ／中で `if self._height_planes:` する | 「板を消した直後の 1 フレーム」を取りこぼす。`glDepthMask` 1 回を惜しむ理由が無い |
| `gloo.set_state(depth_mask=True)`（モジュール関数）を使う | `get_current_canvas()` に依存する。`self.canvas.context` を使えば依存が 1 つ減る |
| `blend` / `blend_func` / `color_mask` もまとめて戻す | `glClear` に効く書き込みマスクのうち、このコードが触っているのは深度マスクだけ。予防的に足すと問題の所在が読めなくなる |
| `canvas.render()` 経路にも同じ処理を入れる | `render()` の呼び出しがリポジトリに 1 件も無い（§2.5）。使うときに入れる（§10） |
| vispy を 0.17 以降へ上げて様子を見る | 上流の `_draw_scene` は 0.17 でも深度マスクを戻していない。バージョンを動かす理由にならないし、`requirements.txt` の固定を崩す |

---

## 9. やらないこと

- `HEIGHT_PLANE_ORDER` の値・板の `order` の設定位置の変更
- 板の色・大きさ・枚数、`dim_color` の `factor` の変更
- `main.py` の `_redraw_height_edit`（全内／全外の短絡）への変更
- `core/tree_store.py`・`core/project_store.py`・永続層への変更
- `STATIC_BUDGET` / `INTERACTIVE_BUDGET` / デバウンス規則の変更

---

## 10. 持ち越し

- **`canvas.render()` を使う機能を足すときは、`_draw_scene` の前に同じ 1 行が要る**
  （§2.5）。スクリーンショット／画像エクスポートを実装する手順書に必ず書くこと
- **`docs/height_clip_edit_polish_plan.md` §10 の持ち越しはそのまま**
  （`_xyz_cache` をロード時に温める／Edit 入場時のストライド再計算／Edit 中のドローコール数）
- **`ui/scene.py` に GL 状態を触る visual が増えたときの棚卸し。**
  いまは「板だけが `depth_mask=False`」という 1 対多の構図で済んでいるが、
  ここに `color_mask` や `stencil` を使う visual が入ると、
  `_restore_depth_mask` は名前ごと見直しになる
- `docs/height_clip_keep_selection_plan.md` / `docs/ui_english_labels_plan.md` は未実装のまま

---

## 11. 実装プロンプト（そのまま貼れる）

**モデル: Sonnet / Effort: 高 / ローカル実行（GUI 確認が要る）**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール、dev_20260904）で、
Height Clip の Edit 中に 3D ビューへ黒い残像が残る不具合を直す。
仕様は docs/height_clip_depth_mask_clear_plan.md。§番号を根拠として引くこと。

# 原因（調査済み。ここは前提として動かさない）
docs/height_clip_edit_polish_plan.md の対策B で入れた
「プレビュー平面に depth_mask=False」が、フレームを跨いで持ち越されている。
板は order=HEIGHT_PLANE_ORDER(10) でフレームの最後に描かれるので、
フレーム終了時の GL 状態は glDepthMask(False)。
次フレーム先頭の SceneCanvas._draw_scene() は context.clear(color=..., depth=True)
（vispy 0.16.2 scene/canvas.py:281-284）を呼ぶが、glClear は書き込みマスクの影響を
受けるため、GL_DEPTH_BUFFER_BIT が無視されて深度バッファがクリアされない。
結果、前フレームまでの深度が残り、奥に来た点が深度テストで捨てられて
背景色(#1a1a1a)のシルエット＝黒い残像になる。
既存の update_gl_state(depth_mask=True)（ui/scene.py:288 :292 :297 :419 :909）は
クリアの「後」に走るので、これを代替できない（§2、§3）。

# 決定事項（動かさない）
- 対策A（HEIGHT_PLANE_ORDER と plane.order の位置）も対策B（depth_mask=False と
  5 か所の update_gl_state(depth_mask=True)）も撤去しない。残したまま 1 本足す（§4.3）
- 足すのは PointCloudScene._restore_depth_mask(self, event=None) というメソッドと、
  __init__ 末尾の canvas.events.draw.connect(self._restore_depth_mask, position='first')
  の 1 行だけ。ui/scene.py 以外は触らない（§4.1、§5.1）
- 中身は self.canvas.context.set_state(depth_mask=True) の 1 行。
  gloo.set_state(...) は使わない（カレントキャンバス判定に依存させない、§2.4）
- position='first' は SceneCanvas.on_draw より前に入るための指定。
  before='on_draw' は使えない（auto_connect が ref=False で繋ぐため、§2.3/§4.2）
- 条件分岐（板がある間だけ戻す等）を入れない。常時 1 フレーム 1 回でよい（§8）
- depth_mask だけを戻す。blend / color_mask / stencil は触らない（§4.4）
- docstring に「glClear は書き込みマスクの影響を受ける」「他の visual の
  depth_mask=True はクリアの後に走るので代替にならない」を必ず書く（§4.1）
- テストは GL を起こさない。tests/test_scene_plane_order.py と同じく vispy の規則を
  偽物で複製し、冒頭に同じ断り書きを置く。キャンバスも QApplication も作らない（§5.2）

# 作業（§6 の順に）
1. tests/test_scene_depth_mask_reset.py の ①②③（§5.2 の表）を先に書く
2. ui/scene.py: _restore_depth_mask を flush_to_screen の直後に追加し、
   __init__ 末尾の connect 群の先頭で繋ぐ
3. 同テストに ④ を足す。python -m pytest 全件通ること
4. QT_QPA_PLATFORM=offscreen で MistApp が構築できること
5. ui/scene.py 冒頭の関数一覧（§5.1 の 3）と CLAUDE.md（§5.3 の 2 か所）を更新
6. 実機で §7 の 1〜9 を確認し、特に「Edit 中にカメラを回しても黒い領域が増えない」
   （§7-1）と「真下から板が両方見える」（§7-5）の両立を報告する

# 触らないもの
main.py、core/ 配下すべて、HEIGHT_PLANE_ORDER の値、板の色と大きさ、
dim_color の factor、STATIC_BUDGET / INTERACTIVE_BUDGET、デバウンス規則
````
