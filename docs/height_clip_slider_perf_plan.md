# 高さクリップ スライダー操作の重さを解消する — 実装手順書

対象ブランチ: `dev_20260904` / 作成: 2026-09-22
関連: `docs/height_clip_bottom_bar_plan.md`（下部バーと Edit 中ダークアウトの導入）、
`docs/visibility_toggle_perf_plan.md`（粘着ストライド・操作中LOD・不変条件V）、
`docs/load_progress_plan.md`（`flush_to_screen` の存在理由）、
`docs/height_clip_edit_plan.md`（Edit モードの状態機械）

---

## 0. 何を変えるか

Height Clip の Edit 中、下部バーの Z レンジスライダーをドラッグすると重い。
**機能は変えない。描画の出し方だけを変える。**

原因は 2 つに分かれる（根拠は §3）。

1. **ドラッグ中のカクつき** — スライダー操作は vispy キャンバスのマウスイベントを通らないため、
   既存の「操作中 LOD」（`INTERACTIVE_BUDGET` = 100 万点）に一切入らない。
   毎ティック **静止用バッファ（最大 800 万点）をフル解像度で再描画**している
2. **手を止めた瞬間の固まり** — `HeightClipBar` の 150 ms デバウンスタイマーが
   **ドラッグ中でも発火する**。発火すると全プールの gather 分割 ＋ 全レイヤの GPU 再アップロード ＋
   `flush_to_screen()`（**同期 repaint**）が走る

本書では次の 5 つを行う。

| # | 対策 | 効く対象 |
|---|---|---|
| A | バー操作中も LOD バッファへ落とす（LOD 保持者を集合で管理する） | 1（主因） |
| B | デバウンスタイマーをドラッグ中は張らない | 2（主因） |
| C | 値が変わらなかったティックではシグナルを出さない | 1 |
| D | Edit 中のコミット再描画を軽くする（全内／全外の gather 省略、同期 repaint の廃止） | 2 |
| E | プレビュー平面の `STTransform` を作り直さず使い回す | 1（軽微） |

- 対象: `ui/scene.py` / `ui/height_clip_bar.py` / `ui/left_panel.py` / `main.py` /
  `tests/` / `CLAUDE.md`
- **データ構造・永続層・`core/tree_store.py` は一切変わらない。**
  `core/format_utils.py` にも触らない
- **UI の見た目・操作方法・Apply/Cancel/Reset の意味は変わらない。**
  変わるのは「ドラッグ中は点が間引かれて表示される」ことだけで、これは
  カメラ回転中と同じ挙動である

---

## 1. 決定事項

### 1.1 ユーザーが決めたこと

| 項目 | 決定 |
|---|---|
| 進め方 | 原因を特定したうえで、実装手順書を先に作る（実装は別セッション） |

### 1.2 本書で決めたこと（§3・§4 が根拠。実機で見て覆してよい）

| 項目 | 決定 | 根拠 |
|---|---|---|
| ドラッグ中の表示 | **LOD（`INTERACTIVE_BUDGET` = 100 万点）に落とす**。カメラ回転中とまったく同じ扱い | 回転が 100 万点に落としているのは「800 万点では対話にならない」と既に判断済みだから（§3.2）。スライダーだけがその判断から漏れている |
| LOD の保持方法 | `_lod_active` の真偽値を **保持者の集合 `_lod_holders`** に置き換える（`"camera"` / `"wheel"` / `"anim"` / `"overlay"`） | 今ある `if not self._dragging:` 2 か所（`scene.py:596` `:767`）は「2 者のうち片方が握っていたら抜けない」を手で書いたもの。3 者目（バー）が増えると条件が組み合わせ爆発する（§4.1） |
| ドラッグ中のダークアウト | **従来どおり更新しない**（離した時と 150 ms 停止後だけ） | `height_clip_bottom_bar_plan.md` §4.2 の決定を覆す理由が無い。実測でも分割は 5 M で 79 ms かかる（§4.4） |
| デバウンスタイマー | **マウスボタンが下りている間は張らない**。離したときは必ずコミットする | `height_clip_bottom_bar_plan.md` §4.2 は「ドラッグ中は一度も発火しない」前提で書かれており、現実装はその前提を満たしていない（§3.3）。タイマー本来の役目（release が来ないキーボード操作の拾い上げ）はそのまま残る |
| コミット再描画の画面反映 | Edit 中は `flush_to_screen()`（同期 repaint）をやめ、**`canvas.update()`（非同期）** にする | `flush_to_screen` は「進行中ダイアログを閉じる前に描き終える」ための経路（`load_progress_plan.md`）。Edit にダイアログは無く、UI スレッドを止める理由が無い（§4.5） |
| Edit 開始時の再描画 | 同じく非同期にする | 同上。Edit 開始はダイアログに覆われていない |
| z 昇順コピーを持つ案 | **採らない**（§8・§10 へ持ち越し） | ドラッグ中もライブに内外を切り替えられるが、可視点ぶんの xyz コピー（点あたり 12 B）が Edit 中ずっと増える。本プロジェクトの主題（メモリと処理の重さの削減）に逆行する |
| ドローコール数（`:dim` で 2 倍） | **本書では触らない** | 主因ではない。A で毎フレームの点数が 1/8 になったあとに実機で測って判断する（§10） |

---

## 2. 前提（コードを読んで分かったこと）

推測ではなく、`dev_20260904` の現物を読んで確かめた事実。行番号は本書作成時点のもの。

### 2.1 操作中 LOD に入る口は 3 つしかなく、すべて vispy キャンバスのイベント経由

`ui/scene.py` は静止用（`STATIC_BUDGET` = 8,000,000、`:145`）と操作中用
（`INTERACTIVE_BUDGET` = 1,000,000、`:144`）の 2 組の `Markers` を `commit_layers()` で
事前にアップロードしておき、`_enter_lod`（`:401`）/ `_exit_lod`（`:409`）で
`visible` フラグを反転するだけで切り替える。

`_enter_lod()` の呼び出しは次の 3 か所だけである。

| 行 | 契機 |
|---|---|
| `scene.py:727` | `_on_mouse_press`：左（回転）/ 右（パン）ドラッグ開始 |
| `scene.py:756` | `_on_mouse_wheel`：ホイールズーム |
| `scene.py:587` | `set_camera_center`：中心移動アニメーション |

いずれも `self.canvas.events.mouse_*`（`:276-279`）の購読、すなわち
**vispy の `SceneCanvas` が受け取ったマウスイベント**である。

### 2.2 下部バーは `canvas.native` の子ウィジェットなので、そのイベントは vispy に届かない

`PointCloudScene.attach_bottom_overlay`（`scene.py:517`）が
`widget.setParent(self.canvas.native)` としている（`height_clip_bottom_bar_plan.md` §5.4）。

`RangeSlider` は `Qt.WA_TransparentForMouseEvents` を付けていない
（付けているのは `_pick_label` だけ、`scene.py:257`）。当然である ―― バーはマウスを
**受け取る**ために存在する（同 §3.2 の表「ホイール：受け取らない／それ以外は受け取る」）。

したがってスライダー上の press / move / release は Qt の子ウィジェットが消費し、
`SceneCanvas` の `mouse_press` には**一度も届かない**。
**`_enter_lod()` は呼ばれない。**

### 2.3 1 ティックごとにシーン全体の再描画が予約される

`RangeSlider.mouseMoveEvent`（`height_clip_bar.py:129`）→ `_apply_drag`（`:112`）→
`sig_moved` → `HeightClipBar._on_slider_moved`（`:258`）→ `sig_preview` →
`LeftPanel.sig_height_range_preview`（`left_panel.py:447` で素通し）→
`MistApp._on_height_range_preview`（`main.py:1803`）→
`PointCloudScene.set_height_clip_preview`（`scene.py:487`）。

`set_height_clip_preview` は板の `transform` を差し替える。vispy の `Node.transform`
setter は変更を通知するので、`canvas.update()` 相当が立ち、次のイベントループで
`paintGL` が走る。`_lod_active` は False のままなので、**描かれるのは静止用バッファ
（最大 800 万点）**である。

つまり **マウスを動かすたびに 800 万点のフル描画**が起きる。

### 2.4 Edit 中は通常より描画負荷が高い

`_redraw_height_edit`（`main.py:963`）は `visible_indices_ignoring_height()` を使うので、
**`height_range` で消えていた点も描く**。さらにプールごとに `:dim` を足すので
**レイヤ数（＝ドローコール数）が 2 倍**になる。

`CLAUDE.md:1576-1580` にも「Edit に入ると総点数がおよそ倍になり `_stride_basis` を
超えてストライドが上がることがあるが、これは意図どおり」と書かれている。
ストライドが上がるので**総点数は `STATIC_BUDGET` に収まる**が、
**レイヤ数は倍のまま**である。

### 2.5 デバウンスタイマーはマウスボタンの状態を見ていない

```python
# ui/height_clip_bar.py:258-261
def _on_slider_moved(self, lo: float, hi: float):
    self._update_labels(lo, hi)
    self.sig_preview.emit(lo, hi)
    self._timer.start()  # 動いている間は保険タイマーを張り直す（一度も発火しない、§4.2）
```

コメントは `height_clip_bottom_bar_plan.md` §4.2 の
「ドラッグ中は次のティックが来るたびにタイマーを張り直すので**一度も発火しない**」
を写している。`CLAUDE.md:1570-1574` にも同じ主張がある。

**これは「マウスが動き続けている間」しか成り立たない。**
ボタンを押したまま 150 ms 手を止めれば発火する。狙いを定めて止める動作は
ドラッグの中で最も自然な動作なので、実際にはかなりの頻度で発火する。

発火すると `sig_committed` → `MistApp._on_height_range_committed`（`main.py:1809`）→
`_redraw()` → `_redraw_height_edit()` が走る。

### 2.6 コミット再描画は同期 repaint で終わる

`_redraw_height_edit` の最後は `self.scene.flush_to_screen()`（`main.py:1013`）。
`flush_to_screen`（`scene.py:417`）は `self.canvas.native.repaint()` で、
docstring が明記しているとおり **`paintGL` をその場で同期実行**する。

この経路が存在するのは「進行中ダイアログを閉じる前に画面を更新し終えたい」ため
（`load_progress_plan.md`）。**Edit 中のコミットにダイアログは無い。**
非同期の `canvas.update()` で足りる。実際、`_on_stride_settle`（`scene.py:378`）は
同じ理由で `canvas.update()` を使っている。

### 2.7 `_redraw_height_edit` は帯の位置に関わらず必ず 2 本の gather を作る

```python
# main.py:985-1005（抜粋）
z = xyz[idx, 2]
inside = (z >= z_min) & (z <= z_max)
...
for part, suffix, base_color in ((inside, "", color), (~inside, ":dim", dim_color(color))):
    ...
    self.scene.set_layer(lid + suffix, xyz[rows], base_color, point_size=POINT_SIZE)
```

帯がそのプールの Z 範囲を**完全に含む**とき（Edit を開いた直後の全開状態、
帯より下にしか点が無い地面ソースなど）でも、`~inside` 側の gather と
`set_layer` が走る。`rows` が空なら `set_layer` は `_pending` から落とすだけなので
**gather のコピーだけが純粋な無駄**になる。

なお `_redraw_height_edit` の先頭は `clear_all_layers()`（`main.py:977`）で、これは
`_pending` と `_active_layers` を空にして全 `Markers` を `visible = False` にする
（`scene.py:447`）。したがって **`set_layer` を呼ばないレイヤは、空配列を渡したのと
同じく非表示になる**。短絡してよい。

### 2.8 `_lod_active` は真偽値 1 本で、保持者の重なりを手書きで捌いている

```python
scene.py:225   self._lod_active = False
scene.py:274   self._dragging = False  # …（ホイールLODタイマーとの競合回避用）
scene.py:596   if not self._dragging:   # 中心アニメ終了時
scene.py:766   if not self._dragging:   # ホイールlinger終了時
```

`_dragging` はカメラドラッグの有無を表すが、その**唯一の用途は LOD の二重解除を
防ぐこと**である（`:274` のコメントがそう書いている）。
保持者が 3 者（ドラッグ・ホイール・アニメ）でこの書き方なので、
4 者目（バー）を足すと条件が増える。§4.1 で集合に置き換える。

### 2.9 `set_height_clip_preview` は毎ティック `STTransform` を作り直している

```python
# scene.py:503-505
plane.transform = STTransform(scale=(side, side, 1.0),
                               translate=(cx, cy, z))
```

docstring（`:492-496`）は「`Plane` の作り直し（＝頂点バッファの再生成）を避けるため」
と書いており、そこは守られている。ただし `Node.transform` への**代入**は、
vispy 側で旧 transform の変更通知の切断と新 transform の接続、
および transform system の張り替えを伴う。`side` は Edit 中不変（`_clip_xy_bounds` は
Edit 開始時に 1 度だけ決まる、`main.py:1781`）なので、
**scale は据え置いて translate だけ差し替えれば済む**。

### 2.10 `_apply_drag` は値が変わらなくても毎回シグナルを出す

```python
# ui/height_clip_bar.py:112-119
def _apply_drag(self, x: float):
    value = self._value_at(x)
    if self._active == "lo":
        self._lo = min(value, self._hi)
    else:
        self._hi = max(value, self._lo)
    self.update()
    self.sig_moved.emit(self._lo, self._hi)
```

`slider_value_at` は `lo`/`hi` でクランプする（`format_utils.py:121`）。
また相手のハンドルでもクランプされる（`min`/`max`）。
**端に張り付いた状態で動かし続けても、1 px 未満の揺れでも、毎回シグナルが出る。**
その 1 回ごとに §2.3 の「800 万点フル描画」が 1 フレーム予約される。

---

## 3. 原因の特定

### 3.1 症状と経路の対応

| 症状 | 経路 | 1 回あたりのコスト |
|---|---|---|
| ドラッグしている間ずっとカクつく | §2.2 →§2.3（LOD を通らず 800 万点をフル描画） | GL 1 フレーム（測定不能、§3.2） |
| 手を止めると一瞬固まる | §2.5 → `_redraw_height_edit` → §2.6（同期 repaint） | numpy 分割 79 ms/5 M（§4.4）＋ 全レイヤ再アップロード ＋ 同期描画 |
| 端まで振り切っても軽くならない | §2.10（値が変わらなくてもシグナルが出る） | 同上（1 フレーム） |

### 3.2 なぜ「800 万点のフル描画」が主因と言えるか

このコンテナには GPU が無いので、GL の 1 フレームの実時間は測れない。
**測れない代わりに、リポジトリ自身の判断を根拠にする。**

`ui/scene.py:135-146` のコメントが書いているとおり、この 2 段構えは
「カメラ操作中は間引き、静止したら高解像度」であり、既定値は
**内蔵 GPU（Intel UHD 等、専用 GPU なし）を基準**にしている。

> `INTERACTIVE_BUDGET = 1_000_000`   # カメラ操作中に描画する点数の上限（フレームレート優先）
> `STATIC_BUDGET = 8_000_000`        # 静止時に描画する点数の上限

つまりこのコードベースは **「800 万点は対話的な連続描画には重すぎる。連続描画するなら
100 万点まで」と既に結論を出している**。回転・パン・ズーム・中心移動アニメの 4 つには
その結論が適用され、**Z スライダーのドラッグにだけ適用されていない**。
スライダーのドラッグは、回転と同じく「1 ティックごとにシーン全体を描き直す連続操作」である。

加えて Edit 中は §2.4 のとおりレイヤ数が 2 倍で、通常より条件が悪い。

対策 A を入れると **1 フレームあたりの点数が最大 800 万 → 最大 100 万（1/8）** になる。
LOD バッファは `commit_layers` で既にアップロード済みなので、
切り替えのコストは `visible` フラグの反転だけで**ゼロ**である（`scene.py:389-399`）。

### 3.3 なぜデバウンス誤発火が second な主因と言えるか

`height_clip_bottom_bar_plan.md` §4.2 と `CLAUDE.md:1570-1574` は、どちらも
「連続ドラッグ中はタイマーが一度も発火しない」ことを前提に
「毎ティックの再分割は成立しないが、離した時だけなら成立する」と結論している。

**前提が満たされていない。** ボタンを押したまま 150 ms 静止すれば発火する。
しかも発火は「動きを止めた直後」＝ユーザーが結果を見ようとした瞬間なので、
体感の悪さに直結する。ここで走るのは分割（§4.4 の実測）＋ 全レイヤの
GPU 再アップロード ＋ **UI スレッドを止める同期 repaint**（§2.6）である。

これは設計意図からの逸脱であり、**仕様変更ではなく不具合の修正**として直す。

---

## 4. 対策の設計

### 4.1 A: LOD 保持者を集合にし、バー操作中も LOD に入る

`_lod_active`（真偽値）を `_lod_holders`（`set[str]`）に置き換える。

```python
# ui/scene.py
self._lod_holders: set[str] = set()   # LODを握っている操作（"camera"/"wheel"/"anim"/"overlay"）

@property
def _lod_active(self) -> bool:        # 既存の読み手（_apply_layer_visibility）のために残す
    return bool(self._lod_holders)

def _enter_lod(self, holder: str):
    """holder が LOD（間引き表示）を要求する。最初の 1 人のときだけ切り替える。"""
    was_active = bool(self._lod_holders)
    self._lod_holders.add(holder)
    if not was_active and self._lod_needed:
        self._apply_layer_visibility()

def _exit_lod(self, holder: str):
    """holder が LOD を手放す。全員が手放したときだけ静止用へ戻す。"""
    self._lod_holders.discard(holder)
    if not self._lod_holders and self._lod_needed:
        self._apply_layer_visibility()
```

既存呼び出しの振り分け:

| 行 | 現在 | 変更後 |
|---|---|---|
| `:727` `_on_mouse_press` | `self._enter_lod()` | `self._enter_lod("camera")` |
| `:746` `_on_mouse_release` | `self._exit_lod()` | `self._exit_lod("camera")` |
| `:756` `_on_mouse_wheel` | `self._enter_lod()` | `self._enter_lod("wheel")` |
| `:766-768` `_on_wheel_lod_timeout` | `if not self._dragging: self._exit_lod()` | `self._exit_lod("wheel")`（**条件は削除**） |
| `:587` `set_camera_center` | `self._enter_lod()` | `self._enter_lod("anim")` |
| `:595-596` `_on_center_anim_tick` | `if not self._dragging: self._exit_lod()` | `self._exit_lod("anim")`（**条件は削除**） |

`self._dragging`（`:274`）は **残す**。`_on_mouse_release` が
「このリリースはカメラドラッグの終わりか」を判定するのに使っている（`:744-746`）。
ただしコメントの「ホイールLODタイマーとの競合回避用」は実態と合わなくなるので、
「押下と解放の対応を取るため」に書き換える。

公開 API を 2 つ足す。

```python
def begin_overlay_interaction(self):
    """キャンバス上のQtオーバーレイ（下部バー等）の操作中、LOD表示を保持する。

    オーバーレイの子ウィジェットはマウスイベントを消費するので、vispyの
    mouse_press には届かず _on_mouse_press 経由のLODに入れない（§2.2）。
    連続操作を始める側から明示的に呼ぶこと。end_overlay_interaction と必ず対で呼ぶ。
    """
    self._enter_lod("overlay")

def end_overlay_interaction(self):
    """begin_overlay_interaction を解除する。多重呼び出しは無害（集合のdiscard）。"""
    self._exit_lod("overlay")
```

**不変条件（新規）**

> `"overlay"` が `_lod_holders` に入っている ⇔ `HeightClipBar._interacting is True`
>
> そして、Height Clip の Edit を抜けたとき（`sig_height_edit_toggled(False)`）は
> **必ず** `"overlay"` が降りている。

降ろし漏れると「Edit を抜けたのに点が間引かれたまま」になり、しかも
カメラ操作でも戻らない（集合が空にならない）。取りこぼしを防ぐため、
降ろす口を 3 つ用意する（すべて冪等）。

1. `RangeSlider` のマウス解放 → `HeightClipBar` が `sig_interaction_finished` を出す
2. デバウンスタイマー満了 → 同上
3. `HeightClipBar.hideEvent`（Apply / Cancel / Esc / アンロードで Edit が畳まれた）→ 同上
4. 保険として `MistApp._on_height_edit_toggled(False)` が
   `self.scene.end_overlay_interaction()` を無条件に呼ぶ

### 4.2 B: デバウンスタイマーをドラッグ中は張らない

`RangeSlider` に「いまドラッグ中か」を持たせ、`HeightClipBar` がそれを見る。

- `RangeSlider._dragging: bool` を追加（`mousePressEvent` で True、`mouseReleaseEvent` で False）
- `RangeSlider.is_dragging() -> bool` を公開
- `HeightClipBar._on_slider_moved` は **`is_dragging()` が False のときだけ** `self._timer.start()`

これで:

| 操作 | コミットの契機 |
|---|---|
| ドラッグ（途中で止まっても） | **離したときだけ 1 回** |
| 溝クリックで跳ぶ → そのままドラッグ | 離したときだけ 1 回 |
| 溝クリックして離す | 離したときだけ 1 回 |
| キーボード（← → Home End、release が来ない） | 値が止まって 150 ms 後に 1 回（**従来どおり**） |

`height_clip_bottom_bar_plan.md` §4.2 が意図していた状態になる。
タイマーは本来の役目（release の来ない経路の拾い上げ）だけを持つ。

### 4.3 C: 値が変わらなかったティックでは何も出さない

`RangeSlider._apply_drag` の先頭で、クランプ後の `(lo, hi)` が前回と同じなら
`update()` もシグナルも出さずに返す。

```python
def _apply_drag(self, x: float):
    value = self._value_at(x)
    if self._active == "lo":
        new_lo, new_hi = min(value, self._hi), self._hi
    else:
        new_lo, new_hi = self._lo, max(value, self._lo)
    if new_lo == self._lo and new_hi == self._hi:
        return          # 端に張り付いている/1px未満の揺れ → 再描画を出さない（§2.10）
    self._lo, self._hi = new_lo, new_hi
    self.update()
    self.sig_moved.emit(self._lo, self._hi)
```

float の等値比較で構わない。**同じ x から同じ式で出た値**を比べているだけで、
誤差が入る余地は無い（`slider_value_at` は純粋関数）。

`_nudge_to` にも同じ短絡を入れる（`Home` を押しっぱなしにしたときのため）。

### 4.4 D: コミット再描画を軽くする

#### 4.4.1 実測（numpy 部分）

`_redraw_height_edit` の分割コスト（`z = xyz[idx, 2]` ＋ ブールマスク ＋ 2 本の gather）。
**このコンテナ上の numpy であり実機ではない。比と桁だけを判断に使う。**
float32 (N,3) C-contiguous、`clip_mask` で 70 % 残す想定、帯は Z 全域の 40 %、5 回の最小値。

| 総点数 | 分割（現状） | 内訳: z gather | 内訳: ブールマスク | 参考: 内側配列の memcpy |
|---|---|---|---|---|
| 1,000,000 | 15.0 ms | 1.5 ms | 0.3 ms | 0.2 ms |
| 5,000,000 | 78.8 ms | 8.4 ms | 1.6 ms | 1.3 ms |
| 20,000,000 | 410.8 ms | 38.6 ms | 6.0 ms | 9.2 ms |

`height_clip_bottom_bar_plan.md` §4.2 の実測（1 M で 24.8 ms、5 M で 138.6 ms）と
**桁が一致**する（帯の幅と負荷状況の違いで倍率が動く範囲）。

**支配しているのは 2 本の gather である。** z の取り出し（8.4 ms/5 M）も
ブールマスク（1.6 ms/5 M）も誤差でしかない。
→ **`z` をキャッシュしても効かない**（実測でも 5 M で 78.8 ms → 81.3 ms と変わらなかった）。
**効くのは「gather を走らせないこと」だけ**である。

#### 4.4.2 全内／全外のプールで gather を省く

帯がそのプールの点を**全部含む**なら `:dim` 側は空、**1 点も含まない**なら本体側が空。
§2.7 のとおり `clear_all_layers()` を通っているので、**`set_layer` を呼ばなければ
そのレイヤは非表示になる**。空配列を渡す必要すら無い。

```python
n_in = int(np.count_nonzero(inside))        # 5Mで約2ms（マスクと同オーダー）
...
if n_in:                                     # 内側があるときだけ
    if n_in == len(idx) and hit is None:
        pts = xyz if len(idx) == len(xyz) else xyz[idx]   # _redraw と同じコピー回避
    else:
        ...（従来どおり）
    self.scene.set_layer(lid, pts, color, point_size=POINT_SIZE)
if n_in != len(idx):                         # 外側があるときだけ（~inside もここで初めて作る）
    ...
    self.scene.set_layer(lid + ":dim", ..., dim_color(color), point_size=POINT_SIZE)
```

効く場面:

- **Edit を開いた直後**（`height_range` 未適用なら帯は Z 全域 ＝ 全プールが「全内」）
  → 分割コストがほぼゼロになる。さらに `clip_mask` も選択も無いプールは
  `xyz` をそのまま渡すので、`commit_layers` の `cached[0] is xyz` 短絡が効いて
  **GPU アップロードすら起きない**
- **帯を端まで振り切ったとき**（全プールが「全内」または「全外」）
- **地面ソースと樹冠個体のように Z 帯が分かれているプールが多い現場**

効かない場面: 帯が全プールを横切っている（分割が本当に必要）。そこは A と B で守る。

#### 4.4.3 同期 repaint をやめる

`_redraw_height_edit` の末尾 `self.scene.flush_to_screen()`（`main.py:1013`）を
`self.scene.request_update()` に変える。

```python
# ui/scene.py
def request_update(self):
    """次のイベントループで1フレーム描き直すよう予約する（flush_to_screenと違い同期repaintしない）。

    commit_layers() が予約したGPUアップロードも、そのpaintGLの中で流れる。
    進行中ダイアログを閉じる前に描き終える必要がある経路だけがflush_to_screen()を使うこと
    （docs/load_progress_plan.md）。
    """
    self.canvas.update()
```

`_on_stride_settle`（`scene.py:378`）の直呼び `self.canvas.update()` も
この公開 API 経由に揃える（意味は同じ。`canvas.native` / `canvas` を触るのは
このクラスの責務、という既存の世界観に合わせる）。

**`_redraw()`（通常経路、`main.py:961`）の `flush_to_screen()` は変更しない。**
あちらは進行中ダイアログに覆われた経路から呼ばれる（`load_progress_plan.md`）。

### 4.5 E: プレビュー平面の transform を使い回す

```python
# ui/scene.py: set_height_clip_preview
plane = self._height_planes.get(key)
if plane is None:
    plane = Plane(width=1.0, height=1.0, direction='+z', color=color)
    plane.set_gl_state('translucent', depth_test=True, cull_face=False)
    plane.parent = self.view.scene
    plane.transform = STTransform(scale=(side, side, 1.0), translate=(cx, cy, z))
    self._height_planes[key] = plane
    continue

tr = plane.transform
if tr.scale[0] != side:      # xy_bounds は Edit 中不変なので通常ここは通らない
    tr.scale = (side, side, 1.0)
tr.translate = (cx, cy, z)   # 毎ティック動くのはここだけ
```

docstring に「`Plane` だけでなく `STTransform` も作り直さない（`Node.transform` への代入は
transform system の張り替えを伴う）」旨を 1 行足す。

### 4.6 修正後の 1 ティックの流れ

```
mouseMove
 └ RangeSlider._apply_drag
     ├ 値が同じ → 何もしない（C）                          ← 再描画ゼロ
     └ 値が動いた
         ├ self.update()                                   ← バーだけ再描画
         └ sig_moved
             └ HeightClipBar._on_slider_moved
                 ├ ラベル更新
                 ├ sig_preview → … → set_height_clip_preview
                 │    └ STTransform.translate だけ差し替え（E）
                 │       → canvas.update() → paintGL：**LODバッファ（最大100万点）**（A）
                 └ is_dragging() が True → タイマーを張らない（B）   ← 途中で固まらない

mouseRelease
 └ sig_released
     ├ HeightClipBar: タイマー停止 → sig_committed
     │    └ MistApp._on_height_range_committed → _redraw_height_edit
     │         ├ 全内/全外のプールは gather を省略（D-1）
     │         └ request_update()（同期repaintしない、D-2）
     └ HeightClipBar: sig_interaction_finished
          └ scene.end_overlay_interaction() → 静止用バッファへ復帰（A）
```

**コミットの後に LOD を抜ける順序**が重要。逆にすると、古い分割のまま
フル解像度で 1 フレーム描いてからチラッと切り替わる。
`HeightClipBar._on_slider_released` の中で `sig_committed` → `sig_interaction_finished` の
順に出すこと（Qt の直結シグナルは同期なので、この順序がそのまま実行順になる）。

---

## 5. ファイル別の変更

### 5.1 `ui/scene.py`

1. `__init__`（`:225`）: `self._lod_active = False` を
   `self._lod_holders: set[str] = set()` に置き換える
2. `_lod_active` を **読み取り専用プロパティ**として残す（`bool(self._lod_holders)`）。
   `_apply_layer_visibility`（`:395`）はそのまま動く
3. `__init__`（`:274`）: `self._dragging` のコメントを
   「押下と解放の対応を取るため（LODの重なりは`_lod_holders`が持つ）」に書き換える
4. `_enter_lod` / `_exit_lod`（`:401` / `:409`）を §4.1 のとおり `holder` 引数付きに変える
5. 呼び出し 6 か所を §4.1 の表のとおり振り分ける。
   **`:596` と `:766-768` の `if not self._dragging:` は削除する**
   （集合が空かどうかで判断するので不要になる）
6. 公開 API を 3 つ足す: `begin_overlay_interaction` / `end_overlay_interaction`（§4.1） /
   `request_update`（§4.4.3）
7. `_on_stride_settle`（`:378`）の `self.canvas.update()` を `self.request_update()` にする
8. `set_height_clip_preview`（`:487`）を §4.5 のとおり書き換え、docstring に 1 行足す
9. ファイル冒頭の「関数一覧」docstring（`:17-53`）を更新する:
   - 「[操作中LOD（クラス内部で完結）]」の節に、
     **`begin_overlay_interaction` で外からも保持できる**ことと保持者集合の話を足す
     （「クラス内部で完結」は正しくなくなる。見出しも直す）
   - `[公開API：点群レイヤー管理]` に `request_update` を追加
   - `[公開API：高さクリップ 下部オーバーレイバー]` に
     `begin_overlay_interaction` / `end_overlay_interaction` を追加

### 5.2 `ui/height_clip_bar.py`

**`RangeSlider`**

1. `self._dragging: bool = False` を `__init__` に追加
2. `is_dragging() -> bool` を公開 API に追加
3. `sig_pressed = pyqtSignal()` を追加。`mousePressEvent` の先頭
   （左ボタン判定の直後）で `self._dragging = True` にし、`sig_pressed` を出す
4. `mouseReleaseEvent`: `self._dragging = False` にしてから `sig_released` を出す。
   **`if event.button() != Qt.LeftButton or self._active is None: return` の
   早期 return より前で `_dragging` を降ろすこと**（`_active` が None のまま
   ボタンだけ離した場合にフラグが残らないようにする）
5. `_apply_drag` と `_nudge_to` に §4.3 の「値が同じなら何もしない」短絡を入れる

**`HeightClipBar`**

6. シグナルを 2 つ足す:
   ```python
   sig_interaction_started = pyqtSignal()   # 連続操作の開始（LODへ落とす）
   sig_interaction_finished = pyqtSignal()  # 連続操作の終了（静止用へ戻す）
   ```
7. `self._interacting: bool = False` を持つ。始点と終点を 1 か所ずつに畳む:
   ```python
   def _begin_interaction(self):
       if self._interacting:
           return
       self._interacting = True
       self.sig_interaction_started.emit()

   def _end_interaction(self):
       if not self._interacting:
           return
       self._interacting = False
       self.sig_interaction_finished.emit()
   ```
8. 配線:
   - `self._slider.sig_pressed.connect(self._begin_interaction)`
   - `_on_slider_moved`: 先頭で `self._begin_interaction()`（キーボード操作もここで入る）。
     末尾は `if not self._slider.is_dragging(): self._timer.start()`（§4.2）
   - `_on_slider_released`: `self._timer.stop()` → `sig_committed.emit(...)` →
     `self._end_interaction()`（**この順序**、§4.6）
   - `_on_timeout`: `sig_committed.emit(...)` → `self._end_interaction()`
9. `hideEvent(self, event)` を足し、`self._timer.stop()` と `self._end_interaction()` を呼ぶ。
   Apply / Cancel / Esc / アンロードで Edit が畳まれると
   `_apply_height_edit_state()` が `self._bar.setVisible(False)`（`left_panel.py:467`）を
   呼ぶので、**ここが「どの出口を通っても必ず降りる」保証になる**
10. ファイル冒頭の docstring に、デバウンスの条件（ドラッグ中は張らない）と
    `sig_interaction_started` / `sig_interaction_finished` の役割を書く。
    **「一度も発火しない」という現在の記述（`:261` のコメントと `:184-185` の docstring）は
    事実と違ったので、条件付きの記述に直す**

### 5.3 `ui/left_panel.py`

1. シグナルを 1 つ足す: `sig_height_interaction_toggled = pyqtSignal(bool)`
2. `_make_height_clip_group()`（`:445` 付近、他の `self._bar.sig_*.connect` の隣）で中継する:
   ```python
   self._bar.sig_interaction_started.connect(
       lambda: self.sig_height_interaction_toggled.emit(True))
   self._bar.sig_interaction_finished.connect(
       lambda: self.sig_height_interaction_toggled.emit(False))
   ```
3. ファイル冒頭の「シグナル一覧」docstring（`:33-38`）に追記する

### 5.4 `main.py`

1. 配線を 1 本追加（`:309` の `sig_height_range_committed` の隣）:
   ```python
   p.sig_height_interaction_toggled.connect(self._on_height_interaction_toggled)
   ```
2. スロットを新設（`_on_height_range_preview` の隣、`:1803` 付近）:
   ```python
   def _on_height_interaction_toggled(self, active: bool):
       """下部バーの連続操作中はLOD（間引き）表示にする
       （docs/height_clip_slider_perf_plan.md §4.1）。

       バーはcanvas.nativeの子ウィジェットなので、その操作はvispyのmouse_pressに
       届かず、カメラ操作用のLODには入らない。ここが唯一の入口になる。
       """
       if active:
           self.scene.begin_overlay_interaction()
       else:
           self.scene.end_overlay_interaction()
   ```
3. `_on_height_edit_toggled`（`:1761`）の `if not active:` の枝の先頭に
   `self.scene.end_overlay_interaction()` を足す（保険。冪等）
4. `_redraw_height_edit`（`:963`）を §4.4.2 のとおり書き換える。
   末尾の `self.scene.flush_to_screen()`（`:1013`）を
   `self.scene.request_update()` にする（§4.4.3）
5. **`_redraw()`（`:890`）の `flush_to_screen()`（`:961`）は変更しない**
6. ファイル冒頭の「関数一覧」docstring に `_on_height_interaction_toggled` を追加し、
   `_redraw_height_edit` の説明に「全内/全外のプールはgatherを省く」を足す

### 5.5 `tests/`

QApplication を立てない既存方針を守る。
`ui/scene.py` は import した時点で GL 依存が漏れるため、
**`tests/test_scene_stride.py` と同じ手口**（ロジックだけを偽オブジェクトへ複製し、
定数と規則を手で合わせる）を使う。そのファイル冒頭の断り書きを踏襲すること。

| ファイル | ケース |
|---|---|
| `tests/test_scene_lod_holders.py`（新規） | `_LodEngine`（`_lod_holders` の出入りだけを複製）に対して。(1) 誰も握っていない初期状態は非LOD (2) `"camera"` が握ると LOD、離すと非LOD (3) `"camera"` と `"overlay"` が同時に握り、**片方が離しても LOD のまま**、両方離して初めて戻る (4) 同じ holder の二重 enter / 二重 exit が壊さない（冪等） (5) 一度も enter していない holder の exit が例外を出さない |
| `tests/test_height_clip_debounce.py`（新規） | `_BarStateMachine`（`HeightClipBar` のデバウンスと interaction 状態だけを複製）に対して。(1) **press → move×5（途中に timeout チャンスを挟む）→ release で、commit はちょうど 1 回**（＝ドラッグ中は発火しない、§4.2） (2) press 無しの move（キーボード）→ timeout で commit 1 回 (3) release 時の順序が `commit` → `interaction_finished`（§4.6） (4) `hide` で interaction が必ず降り、commit は増えない (5) `interaction_started` と `interaction_finished` の回数が必ず釣り合う |
| `tests/test_range_slider_idempotent.py`（新規） | `format_utils.slider_value_at` / `clamp_handles` を使い、**同じ x を 2 回渡すと 2 回目は値が動かない**こと、端を越える x でクランプされて値が動かないことを確かめる（§4.3 の短絡が成り立つ前提の検証） |

`test_height_clip_debounce.py` の (1) が本書の主目的そのものなので、必ず入れる。

### 5.6 `CLAUDE.md`

| 節 | 直すこと |
|---|---|
| `:1651-1669` "Interaction LOD" | **「LOD は `_lod_active` 1 本ではなく保持者の集合（`_lod_holders`）」**に書き換える。保持者は camera / wheel / anim / **overlay** の 4 つで、overlay だけは `begin_overlay_interaction` という公開APIから外（`MistApp`）が握ること、その理由（オーバーレイの子ウィジェットのマウスイベントは vispy に届かない）を書く |
| `:1564-1576`（Edit中ダークアウトのデバウンス説明） | **「a continuous drag never lets that timer fire」は事実ではなかった**ので直す。新しい規則（ドラッグ中はタイマーを張らない／release で必ずコミット／タイマーは release の来ないキーボード操作専用）に書き換える |
| `:1555-1562`（`sig_preview` はプレビュー平面だけ、の説明） | 「板は安い」の中身を更新する。安いのは **LOD に落ちているから**であって、静止用バッファのままなら 800 万点のフル描画になること、`STTransform` は作り直さず `translate` だけ差し替えること |
| `:1576-1580`（ストライドは触らない、の説明） | 変更不要（結論は変わらない）。ただし「Edit 中のドラッグは LOD で描かれる」を 1 行足す |
| `### Height clip`（`:1361`）本文 | Edit 中のドラッグが LOD 表示になること（点が一時的に粗くなるのは仕様）を 1 行足す |
| `ui/scene.py` の節 | `begin_overlay_interaction` / `end_overlay_interaction` / `request_update` を公開 API 一覧へ追加。`flush_to_screen` と `request_update` の使い分け（同期／非同期、ダイアログの有無）を明記 |
| `ui/height_clip_bar.py` の節 | `sig_interaction_started` / `sig_interaction_finished` と `RangeSlider.is_dragging` を追加 |

---

## 6. 実装手順

1. `tests/test_scene_lod_holders.py` と `tests/test_height_clip_debounce.py` を
   **先に**書く（§5.5）。この時点では偽オブジェクトに対して通る
2. `ui/scene.py` の LOD 保持者集合化（§5.1 の 1〜5）。
   `python -m pytest` が全件通ること
3. `ui/scene.py` に公開 API 3 つを足す（§5.1 の 6〜7）
4. `ui/height_clip_bar.py` を §5.2 のとおり直す。
   `python -c "import ui.height_clip_bar"` が通ること
5. `ui/left_panel.py` の中継を足す（§5.3）
6. `main.py` の配線・スロット・保険を足す（§5.4 の 1〜3）。
   **ここでいったん実機で確認する** ―― この時点で §7 の 1〜5 が改善しているはず。
   A と B だけで足りるなら、7 以降は入れなくてもよい
7. `ui/scene.py` の `set_height_clip_preview`（§4.5）と
   `main.py` の `_redraw_height_edit`（§4.4.2 / §4.4.3）を直す
8. `tests/test_range_slider_idempotent.py` を足す。
   `python -m pytest` が全件通ること。
   ヘッドレス（`QT_QPA_PLATFORM=offscreen`）で `MistApp` が構築できること
9. §7 の手動確認
10. `CLAUDE.md` を §5.6 のとおり更新する。各ファイル冒頭の「関数一覧」docstring も更新する

---

## 7. 手動確認

**点数は必ず記録する。** 「5.2 M 点ロード」のように、結果と一緒に書くこと。

1. **ドラッグが滑らかになる** — 500 万点以上ロードし、Apply で帯を狭めてから `Edit`。
   ハンドルをゆっくり往復させる。板が引っかからずに付いてくる。
   **ドラッグ中は点が粗くなる**（カメラ回転中と同じ見え方）。これは仕様
2. **手を止めても固まらない** — ドラッグの途中で 1 秒ほど手を止める。
   **何も起きない**（暗い点の境目は動かない。固まらない）。
   離した瞬間に境目が追いつく
3. **離した後に静止用へ戻る** — 離して 1 秒待つ。点の粗さが元に戻る
4. **端に張り付けても軽い** — ハンドルを下端／上端まで押し付けたまま
   マウスを揺らし続ける。CPU も描画も動かない（§4.3）
5. **溝クリック → そのままドラッグ** — 溝をクリックして跳ばし、離さずに動かし、離す。
   コミットは離したときの 1 回だけ（境目が途中で動かない）
6. **キーボード** — ハンドルを 1 度動かしてから ← → 。1 ステップずつ動き、
   **離す操作が無いので 150 ms 後**に境目が追いつく（従来どおり）
7. **Home / End** — 押しっぱなしにしても、端に着いた後は何も起きない
8. **Apply** — バーと板が消え、通常の見え方に戻る。**点の粗さも元に戻っている**
9. **Cancel / Esc** — 同上。Esc はバーにフォーカスがある状態でも効く
10. **ドラッグ中に Esc** — ハンドルを掴んだまま Esc。
    バーが消え、**点の粗さが元に戻る**（`hideEvent` の保険、§5.2-9）
11. **ドラッグ中にアンロード** — 掴んだまま右パネルからアンロード。
    Edit が畳まれ、粗さが戻る（`_on_height_edit_toggled(False)` の保険、§5.4-3）
12. **カメラ操作との重なり** — Edit 中に 3D ビューを回転させてから離し、
    続けてスライダーをドラッグして離す。**どちらの順でも、最後に必ず高解像度へ戻る**
13. **ホイールとの重なり** — スライダーの上でホイールを回す（3D ビューがズームする）。
    ズームの linger（0.3 秒）が切れても、スライダーを掴んだままなら粗いまま。
    スライダーを離して初めて戻る（§4.1 の集合が効いている）
14. **中心移動アニメとの重なり** — Edit 中に `Set Center` でアニメを走らせ、
    アニメ中にスライダーを掴む。アニメが終わってもスライダーを離すまで粗いまま
15. **Edit を開いた直後** — `height_range` 未適用の状態で `Edit` を押す。
    **待ちを感じない**（帯が全域なので全プールが「全内」、gather が走らない、§4.4.2）
16. **帯を端まで振り切る** — 下限を最上端まで押し上げて離す。
    全プールが「全外」になり、暗い点だけになる。待ちが短い
17. **ポリゴン選択との併用** — 選択した状態で Edit → ドラッグ → 離す。
    帯の中の選択点が赤、外が暗い赤。Apply 後の選択点数が現状と変わらない
18. **通常の再描画が壊れていない** — Edit の外で、eye トグル・ロード・アンロード・
    Hide・Undo をひと通り。表示が今までどおり（`_redraw` の `flush_to_screen` は
    変えていないので、ロード時の進行ダイアログも今までどおり閉じる前に絵が出る）
19. **100 万点未満** — 小さいプロジェクトで Edit → ドラッグ。
    `_lod_needed` が False なので粗くならない。重くもない

---

## 8. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| ドラッグ中も毎ティック内外を分割し直す | `height_clip_bottom_bar_plan.md` §4.2 で実測のうえ却下済み。本書の実測でも 5 M で 79 ms（§4.4.1）。覆せる根拠が無い |
| `STATIC_BUDGET` を下げる | 静止時の表示品質が全体的に落ちる。重いのは「連続操作中に静止用を描いていること」であって、静止用の上限そのものではない |
| `INTERACTIVE_BUDGET` を下げる | カメラ操作の見え方まで変わる。スライダーだけの問題に全体の定数で答えない |
| `_lod_active` を真偽値のまま、バー用に `_bar_dragging` フラグを足す | 保持者が 4 者になり、`if not self._dragging and not self._bar_dragging:` のような条件が 2 か所に増える。既に `if not self._dragging:` が 2 か所あり（§2.8）、次の保持者でまた増える。集合なら増えない |
| `RangeSlider` に `Qt.WA_TransparentForMouseEvents` を付けて vispy にイベントを流す | バーが操作できなくなる（`_pick_label` と違ってバーはマウスを受け取るために在る） |
| `canvas.native` に `eventFilter` を付けて子ウィジェットのマウスイベントを盗み見る | 動くが、どのオーバーレイのどの操作が LOD を要求しているのかが暗黙になる。`begin_overlay_interaction` の明示呼び出しのほうが、`_pick_label` など他のオーバーレイが増えたときに事故らない |
| デバウンスを 150 ms から伸ばす（例: 400 ms） | ドラッグ中に発火する事実は変わらず、手を止めたときの固まりが遅れて来るだけ。原因ではなく症状に触っている |
| デバウンスタイマーそのものを廃止する | キーボード操作（← → Home End）には release が無いので、境目が永久に追いつかなくなる |
| `z = xyz[idx, 2]` をプールごとにキャッシュする | 実測で効かない。支配しているのは 2 本の gather で、z の取り出しは 5 M で 8.4 ms（全体の 1 割）。キャッシュを足すと `_novh_cache` と同じ「pop 忘れで古い行を描く」事故の面が 1 つ増える（`height_clip_bottom_bar_plan.md` §4.3 の教訓）。見合わない |
| Edit 開始時にプールごとの z 昇順コピーを作り、帯を `searchsorted` の連続スライスで切り出す | ドラッグ中もライブに内外を切り替えられる唯一の案だが、可視点あたり 12 B（20 M 点で約 240 MB）を Edit 中ずっと余分に持つ。本プロジェクトの主題（メモリと処理の重さの削減）に正面から逆行する。A と B で足りるかを実機で見てから判断する（§10） |
| `face_color` に (N,4) 配列を渡して 1 レイヤで色を分ける | `height_clip_bottom_bar_plan.md` §8 で却下済み。分割より重い |
| `_redraw_height_edit` でも `_draw_cache` を使う | `indices`/`sel_mask` は帯が動いても変わらないので `is` 判定が誤ヒットする（`CLAUDE.md:1427-1431`）。§4.4.2 の短絡は `n_in` の値だけを見るので、この罠を踏まない |
| コミット再描画を `QTimer.singleShot(0, ...)` で 1 段遅らせる | 同期 repaint をやめれば済む話。イベントループを 1 周またぐと「離したのに一拍遅れて切り替わる」ように見える |
| 対策 A だけ入れて B を見送る | ドラッグ中の固まり（§3.3）が残る。B は 3 行で、しかも元の設計意図（§4.2）どおりに戻すだけ |

---

## 9. やらないこと

- **Edit 中のドローコール数（`:dim` で 2 倍）の削減**。主因ではない。A で毎フレームの
  点数が 1/8 になった後に、実機で測って判断する（§10）
- **バーのラベル更新の間引き**。`QLabel.setText` は `canvas.native` の子ウィジェットの
  再描画を起こすが、GL の FBO 自体は描き直されない（Qt のコンポジションだけ）。
  板の更新で毎ティック `paintGL` が走る以上、ここを削っても効かない
- **`HEIGHT_SLIDER_SCALE` 相当の整数化への回帰**。`height_clip_bottom_bar_plan.md` §1.1 の
  決定を覆す理由が無い。§4.3 の短絡は float のままで成り立つ
- **`docs/height_clip_keep_selection_plan.md`（Apply 後も選択を残す）の実装**。未実装のまま。
  本書は現状（`main.py:1743` の `self._selected = {}`）を前提にしており、触る行が違うので衝突しない
- **`docs/ui_english_labels_plan.md` の実装**。本書は UI 文言を 1 つも増やさない

---

## 10. 持ち越し

- **§7-1 の結果次第で次の手を決める。** A と B を入れてもドラッグが重いなら、順に:
  1. Edit 中だけ `INTERACTIVE_BUDGET` をさらに下げた第 3 のバッファを持つ
     （`:dim` でレイヤが倍になっているぶんの埋め合わせ）
  2. `:dim` レイヤを「暗い色 1 色」ではなくプールごとに持つのをやめ、
     **ソース単位**にまとめてドローコールを減らす（所属の見分けは粗くなる。
     `height_clip_bottom_bar_plan.md` §8 で「単色グレー 1 枚」は却下済みだが、
     「ソース単位」は中間案として未検討）
  3. §8 の z 昇順コピー案（メモリと引き換えにドラッグ中のライブ更新を得る）
- **`_lod_holders` の他の使い道**。右パネルの eye 連打や、将来のオーバーレイ操作も
  同じ公開 API に乗せられる。本書ではバーだけに使う
- **`flush_to_screen` を使っている経路の棚卸し**。本書で Edit 経路を外したので、
  残るのは `_redraw()` の 1 か所。進行ダイアログに覆われない経路から
  `_redraw()` が呼ばれていないかは別途確認したい（本書では触らない）
- **バーの位置をユーザーが動かせるようにする**（`height_clip_bottom_bar_plan.md` §10 のまま）

---

## 11. 実装プロンプト（そのまま貼れる）

**モデル: Sonnet / Effort: 高 / ローカル実行（GUI 確認が要る）**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール、dev_20260904）で、
Height Clip の Z レンジスライダーのドラッグが重い問題を直す。
仕様は docs/height_clip_slider_perf_plan.md。§番号を根拠として引くこと。

# 原因（調査済み。ここは前提として動かさない）
- 下部バーは canvas.native の子ウィジェットなので、その上のマウスイベントは
  vispy の SceneCanvas に届かない。操作中LODに入る口は _on_mouse_press /
  _on_mouse_wheel / set_camera_center の3つだけで、どれも vispy のイベント経由。
  結果、スライダーのドラッグ中だけ静止用バッファ（最大800万点）をフル解像度で
  毎ティック再描画している（§2.1〜§2.3、§3.2）
- HeightClipBar のデバウンスタイマー（150ms）はマウスボタンの状態を見ていないので、
  ドラッグ途中で手を止めると発火し、全プールの gather 分割＋全レイヤの
  GPU再アップロード＋同期 repaint が走る（§2.5、§3.3）

# 決定事項（動かさない）
- ドラッグ中は LOD（INTERACTIVE_BUDGET=100万点）に落とす。カメラ回転と同じ扱い。
  点が一時的に粗くなるのは仕様（§1.2）
- LOD は真偽値 _lod_active ではなく保持者の集合 _lod_holders で持つ。
  保持者は "camera" / "wheel" / "anim" / "overlay" の4つ。既存の
  `if not self._dragging:` 2か所（scene.py:596, :766-768）は削除する（§4.1）
- _lod_active は bool(self._lod_holders) を返す読み取り専用プロパティとして残す
  （_apply_layer_visibility はそのまま動かす）
- バー側の入口は公開API begin_overlay_interaction / end_overlay_interaction。
  eventFilter で盗み見る方式は採らない（§8）
- 不変条件：「"overlay" が _lod_holders にある ⇔ HeightClipBar._interacting is True」。
  Edit を抜けたら必ず降りる。降ろす口は release / timeout / hideEvent /
  _on_height_edit_toggled(False) の4つで、すべて冪等（§4.1）
- デバウンスタイマーはドラッグ中（RangeSlider.is_dragging() が True）は張らない。
  release では必ずコミットする。タイマーは release の来ないキーボード操作専用になる（§4.2）
- release 時の発火順は sig_committed → sig_interaction_finished（逆にすると
  古い分割のままフル解像度で1フレーム描いてしまう、§4.6）
- ドラッグ中のダークアウト更新はしない。離した時と150ms停止後だけ（従来どおり、§1.2）
- _redraw_height_edit の末尾は flush_to_screen() ではなく request_update()（非同期）。
  **_redraw()（通常経路）の flush_to_screen() は変更しない**（§4.4.3）
- z のキャッシュはしない。効かないことを実測済み（§8）
- z 昇順コピー案は採らない（§8）

# 作業（§6 の順に）
1. tests/test_scene_lod_holders.py と tests/test_height_clip_debounce.py を先に書く。
   ui/scene.py は import すると GL 依存が漏れるので、tests/test_scene_stride.py と
   同じ手口（ロジックだけを偽オブジェクトへ複製し、定数を手で合わせる）を使い、
   そのファイル冒頭の断り書きを踏襲すること（§5.5）
2. ui/scene.py の LOD 保持者集合化（§5.1 の 1〜5）。pytest 全件通ること
3. ui/scene.py に begin_overlay_interaction / end_overlay_interaction /
   request_update を追加（§5.1 の 6〜7）
4. ui/height_clip_bar.py を §5.2 の 10 項目のとおり直す
5. ui/left_panel.py に sig_height_interaction_toggled の中継を足す（§5.3）
6. main.py の配線・_on_height_interaction_toggled・保険を足す（§5.4 の 1〜3）。
   **ここでいったん止めて実機で §7 の 1〜5 を確認し、結果を報告すること**
7. ui/scene.py の set_height_clip_preview（§4.5）と
   main.py の _redraw_height_edit（§4.4.2/§4.4.3）を直す
8. tests/test_range_slider_idempotent.py を足す。pytest 全件通ること。
   QT_QPA_PLATFORM=offscreen で MistApp が構築できること
9. CLAUDE.md を §5.6 のとおり更新する。とくに
   「a continuous drag never lets that timer fire」（:1570 付近）は
   **事実ではなかった**ので必ず直すこと。各ファイル冒頭の「関数一覧」docstring も更新する

# 確認
- python -m pytest が全件通る。既存テストを直さないと通らないものがあったら、
  直す前にそのテストが何を保証していたかを報告する
- §7 の手動確認 19 項目を順に実行する。とくに
  項目 1（ドラッグが滑らか）、項目 2（手を止めても固まらない）、
  項目 3（離すと静止用へ戻る）、
  項目 10・11（ドラッグ中に Esc / アンロードしても粗さが戻る）、
  項目 12〜14（カメラ操作・ホイール・中心アニメとの重なりで最後に必ず高解像度へ戻る）、
  項目 18（Edit 外の通常再描画とロード進行ダイアログが壊れていない）

# 報告
- 変えたファイルと行番号、追加したテスト名
- 手順6の時点での §7-1〜5 の体感（ロードした点数を必ず添える）
- 最終形での §7 全項目の結果。項目 1 と 2 は「秒」で
- LOD に落としたことで見え方が許容できるか（ドラッグ中に点が粗くなることが
  作業の邪魔にならないか）。邪魔なら §10 の次の手へ
- 手順書と違う判断をした箇所とその理由
````
