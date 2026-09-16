# ロード完了から3D表示までの空白を進行中ダイアログで覆う

点群をロードすると、進行中ダイアログ（`_show_busy("ロード中...")`）が閉じたあと
数百ms〜数秒のあいだ 3D ビューに何も出ない時間がある。この空白を無くし、
**画面に点群が出てからダイアログを閉じる**ようにする計画。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）には一切触らない。** `.npy` も開かない
- **描画結果は 1 ピクセルも変えない。** 変えるのは「いつ描くか」と「いつ閉じるか」だけ
- **`core/` は 1 ファイルも触らない。** 変更は `ui/scene.py` と `main.py` の 2 ファイル
- 新しいシグナルは増やさない。公開 API は `PointCloudScene.flush_to_screen` の **1 本だけ**増える

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 原因の切り分け | **2 つある**。(A) ロード系ハンドラだけが `dlg.close()` を `_after_load_change()` の**前**に置いている、(B) vispy の GPU アップロードは遅延実行で、実際の `glBufferData` は**次の `paintGL` の中**でしか起きない（§2.1・§2.2） |
| (A) の対処 | ロード/アンロードの 4 ハンドラで `dlg.close()` を `_after_load_change()` の**後**へ移す。リポジトリの他の経路（Hide / Invert / 個体作成）は既にこの順序（§2.1） |
| (B) の対処 | `PointCloudScene.flush_to_screen()` を新設し、`MistApp._redraw()` の**末尾**で呼ぶ。`canvas.native.repaint()` で `paintGL` を同期実行し、GLIR に溜まったアップロードと 1 フレーム分の描画をその場で終わらせる（§4.1） |
| 置く場所 | **`_redraw()` の末尾 1 箇所**。呼び出し側 6 箇所に配らない（§5） |
| ダイアログの文言 | ロードが終わった時点で **「表示を更新中...」**へ差し替える。既存の `_on_tree_unassign_requested` の `setLabelText("保存中...")` と同じ作法（§4.2） |
| `_after_load_change` の引数 | **増やさない。** ラベルの差し替えは呼び出し側（dlg を持っている側）で行う |
| 進捗の粒度 | **2 段階（「ロード中...」→「表示を更新中...」）のみ。** GPU アップロードの % は出さない（§5） |
| アップロード量そのもの | **今回は減らさない。** Markers の 52 バイト/点、STATIC_BUDGET、`_layer_cache` の無効化条件はいずれも触らない（§8） |
| テスト | `flush_to_screen` の**呼び出し順序**を偽シーンで検証する 1 本。GL は触らない（§4.6） |

### 1.1 なぜ順序の入れ替えだけでは足りないのか

これが今回いちばん効いた発見である。

`Markers.set_data()` は GPU に書き込まない。`vispy/gloo/buffer.py` の `set_data` は
**"deferred operation"** と自ら書いてあるとおり、GLIR キューに `'DATA'` コマンドを積むだけである。
実際の `glBufferData` は `vispy/app/canvas.py` の

```python
self.events.draw.connect(self.context.flush_commands, position='last')
```

によって、**draw イベントの中**でしか走らない。draw イベントは `QOpenGLWidget.paintGL` から
発火し、`paintGL` は Qt がイベントループに戻ってから配送する。

つまり `dlg.close()` をスロットの最後まで下げても、**同じスロットの中にいる限り
アップロードと最初の 1 フレームは必ず `close()` より後**になる。
「閉じる位置を直す」だけでは空白は残る。イベントループに戻る前に、
こちらから 1 フレーム描かせる必要がある。

### 1.2 なぜ `_redraw()` の末尾なのか

`_redraw()` は「登録 → `commit_layers()` → 画面」の一本道の終点であり、
`_redraw()` を呼ぶ経路はすべて「この直後に画面が新しくなっていてほしい」経路である。
1 箇所に置けば、ロードだけでなく Hide / Invert / 個体作成 / クリップ Undo の
**最後の 1 フレームがダイアログの外に出る問題も同時に閉じる**（それらは既に
`dlg.close()` が `_redraw()` の後にある。足りないのは (B) だけだった）。

`_redraw()` が 1 スロットに 2 回以上呼ばれるのは
**プロジェクトを開き直すとき（`_close_current_project()` → `_open_project()`）だけ**で、
そのときはどちらも空のシーン（`discard_all_layers()` 済み／未ロード）なので
フレームが 2 回描かれてもコストは無い。高さクリップのスライダーは
ドラッグ中には `_redraw()` を呼ばず、`sig_height_range_changed`（「適用」ボタン）
でしか来ない（`ui/left_panel.py:410`）ので、**毎フレームの経路に強制描画が入ることはない**。

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 ロード系 4 ハンドラだけが順序を破っている

現行（`main.py`、行番号は `6fffab9` 時点）:

| ハンドラ | `dlg.close()` | `_after_load_change()` |
|---|---|---|
| `_on_source_load_requested` | **900** | 901 |
| `_on_tree_load_requested` | **928** | 929 |
| `_on_adjacent_load_requested` | **970** | 972 |
| `_on_unload_all_requested` | **1013** | 1015 |
| `_on_tree_unassign_requested` | 1489 | **1479**（正しい順序） |

一方、`_redraw()` を直接呼ぶ経路はすべて `close()` が後にある:

| ハンドラ | `_redraw()` | `dlg.close()` |
|---|---|---|
| `_on_polygon_selected` | 1294 | 1295 |
| `_on_hide_selected` | 1310 | 1311 |
| `_on_invert_selection` | 1332 | 1333 |
| `_on_create_tree` | 1355 | 1368 |
| `_on_clip_undo` | 1523 | 1524 |
| `_on_clip_reset` | 1533 | 1534 |

**つまり「重い処理をダイアログで覆う」という規約はリポジトリに既にあり、
ロード系の 4 つだけが例外になっている。** 新しい規約を作る話ではなく、
外れている 4 つを戻す話である。

`dlg.close()` の後に走っているもの:

1. `_invalidate_c2c()` / `self._selected = {}` — ほぼ 0
2. `_refresh_source_panel()` / `_refresh_tree_panel()` — 行ウィジェットの作り直し
   （`loaded_advance_table_decisions.md` の計測で 1000 行 205ms。パネルは 4 つ作り直す）
3. `_refresh_view_bounds(reset_camera=...)` — bbox は目録から。カメラ fit のみ
4. **`_redraw()`** — プールごとの gather コピー ＋ `Markers.set_data`（§2.3）
5. `_update_window_title()` — `sum(len(p.xyz))` のみ

### 2.2 GPU アップロードは `paintGL` の中でしか起きない

`ui/scene.py` → `Markers.set_data` → `_upload_data` → `self._vbo.set_data(structured_data)`
→ `vispy/gloo/buffer.py: Buffer.set_data` → `self._glir.command('DATA', self._id, 0, data)`。

ここまでが `commit_layers()` の中。GLIR キューが実際に GL に流れるのは
`SceneCanvas` の draw イベント末尾（`app/canvas.py:243`）で、
その draw は `vispy/app/backends/_qt.py: CanvasBackendDesktop.paintGL` から来る。
`CanvasBackendDesktop` は PyQt5 では **`QOpenGLWidget`**（`_qt.py:95`）なので、
`canvas.native.repaint()` で `paintGL` を同期的に実行させられる。

`PointCloudScene._vispy_update` 相当（`canvas.update()`）は**予約するだけ**で、
今回の用途には使えない。

### 2.3 1 点あたり 56 バイト、しかも静止用と LOD 用の 2 本

`vispy/visuals/markers.py: _upload_data` が作る構造化配列は

```
a_position float32×3 / a_fg_color float32×4 / a_bg_color float32×4
a_size float32 / a_edgewidth float32 / a_symbol float32
```

= **14 × 4 = 56 バイト/点**（`a_symbol` を含めて 14 項目。以前の版はこれを数え落として
「52 バイト」としていたが誤りで、下の VBO 表は元から 56 バイト換算で計算されていた
[訂正: `docs/visibility_toggle_perf_plan.md` §2.6]）。色・サイズは全点同じ値でも
点ごとに展開される。

`commit_layers()` は `_lod_needed`（総点数 > `INTERACTIVE_BUDGET` = 100 万）のとき
静止用と LOD 用の **2 本**を作る。ソース 500 万点を 1 件ロードした場合:

| | 点数 | VBO |
|---|---|---|
| 静止用（`static_step=1`、総点数 ≤ `STATIC_BUDGET`=800万） | 500 万 | **280 MB** |
| LOD 用（`lod_step=5`） | 100 万 | **56 MB** |

**合計 336 MB を、ダイアログが閉じた後の最初の paint で PCIe に流している。**
`scene.py:122` が既に断っているとおり既定値は内蔵 GPU（Intel UHD 等）基準であり、
この 1 回の転送が空白の主成分と考えられる。

### 2.4 ストライドが変わると全レイヤーが再アップロードになる

`commit_layers()` のキャッシュ判定は

```python
cached[1] == rgba and cached[2] == point_size
and cached[3] == static_step and cached[4] == lod_step
and np.array_equal(cached[0], xyz)
```

`static_step` / `lod_step` は**総表示点数から決まる**ので、1 件ロードして総点数が
`INTERACTIVE_BUDGET` や `STATIC_BUDGET` をまたぐと、**既にアップロード済みの
レイヤーも全部作り直しになる**。「たくさんロードしているときほど最後の 1 件が遅い」
という体感があるならこれである（今回は直さない。§8 → `docs/visibility_toggle_perf_plan.md`
で目トグル経路について対応した。ロード/アンロード自体で予算を割る方向にストライドが
動く場合は今回も対応していない）。

---

## 3. 実測した数字

> 計測は**このリポジトリを開いているクラウド側の Linux VM（2 コア、numpy 2.2.6）**で行った。
> 実機（Windows / 内蔵 GPU）ではない。**GPU 転送は測れていない。**
> `loaded_advance_table_decisions.md` が記録しているとおり絶対値には環境差があるので、
> ここで意味があるのは「CPU 側は主因ではない」という切り分けのほうである。

| 測ったもの | 100 万点 | 500 万点 |
|---|---|---|
| `flatnonzero(mask)` | 0.5 ms | 6.8 ms |
| `xyz[idx]`（`_redraw` の gather コピー） | 10.5 ms | 63.5 ms |
| `np.array_equal`（`commit_layers` のキャッシュ判定） | 2.0 ms | 10.9 ms |
| 高さクリップの範囲絞り込み | 9.2 ms | 52.8 ms |
| **`Markers.set_data` の CPU 側（構造化配列の組み立て）** | **46.9 ms** | **220.9 ms** |
| 同、できあがる VBO のバイト数 | 56 MB | **280 MB** |

**CPU 側を全部足しても 500 万点で 0.3 秒程度。** パネル再構築（数百 ms）を足しても
「ちょっと間がある」の説明にはこれだけでは足りない。残りは
**336 MB の GPU 転送＋初回のシェーダ確定**であり、それは `paintGL` の中にある。

### 3.1 実機で確かめること（実装前に 1 回やる）

`_after_load_change` を一時的に次の形にして、5 分で切り分けられる。
**この計測コードは実装時には残さない。**

```python
def _after_load_change(self, was_empty: bool):
    import time
    t0 = time.perf_counter()
    self._invalidate_c2c()
    self._selected = {}
    self.panel.set_hide_button_enabled(False)
    self._refresh_source_panel()
    self._refresh_tree_panel()
    t1 = time.perf_counter()
    self._refresh_view_bounds(reset_camera=was_empty and self.store.has_loaded_pools())
    self._redraw()                       # commit_layers まで（アップロードは予約のみ）
    t2 = time.perf_counter()
    self.scene.canvas.native.repaint()   # ここで初めて glBufferData が走る
    t3 = time.perf_counter()
    self._update_window_title()
    print(f"panel={1000*(t1-t0):.0f}ms  redraw={1000*(t2-t1):.0f}ms  paint={1000*(t3-t2):.0f}ms")
```

`paint=` が支配的であれば §1.1 の見立てどおりで、この計画の (B) が効く。
`panel=` が支配的なら、`_refresh_*_panel` の作り直しを間引く別案件になる
（`paint=` を出すのが目的なので、**まず数字を見てから実装に入ること**）。

---

## 4. ファイル別の変更

### 4.1 `ui/scene.py`

`clear_all_layers` の直前（`commit_layers` / `_get_or_create_marker` の後、
`remove_layer` の前）に公開 API を 1 本追加する。

```python
    def flush_to_screen(self):
        """予約済みのGPUアップロードと1フレーム分の描画を、その場で同期的に終わらせる。

        `commit_layers()` は Markers に内容を渡すところまでで、実際の `glBufferData` は
        走っていない ―― vispy の `gloo` はバッファ更新を GLIR キューに積むだけで
        （`vispy/gloo/buffer.py: Buffer.set_data` は "deferred operation"）、
        キューが流れるのは draw イベントの末尾
        （`vispy/app/canvas.py`: `events.draw.connect(context.flush_commands, position='last')`）
        だからである。その draw は `QOpenGLWidget.paintGL` から来るので、
        Qt がイベントループに戻るまで**1 点も GPU に届かない**。

        進行中ダイアログを閉じる前に画面を更新し終えたい経路
        （ロード直後など、docs/load_progress_plan.md）のために、
        `repaint()` で `paintGL` を同期実行してキューを流し切る。
        `canvas.update()` では予約されるだけで足りない。

        `canvas.native` を触るのはこのクラスの責務なので、main.py からは
        このメソッド越しに呼ぶこと（世界観は他の公開APIと同じ）。
        """
        self.canvas.native.repaint()
```

ファイル冒頭の関数一覧「[公開API：点群レイヤー管理（main.pyから呼ばれる）]」に、
`commit_layers` の次の行として追加する:

```
PointCloudScene.flush_to_screen ：　予約済みのGPUアップロードと1フレーム描画を同期実行
                                    （commit_layersは予約までで画面に出ない、docs/load_progress_plan.md）
```

**それ以外は 1 行も触らない。** `commit_layers` も `_layer_cache` も `INTERACTIVE_BUDGET` も現状のまま。

### 4.2 `main.py`

#### (1) `_redraw()` の末尾

```python
        # 登録したレイヤーを静止用/LOD用バッファへ一括反映（操作中LODはscene側で完結）
        self.scene.commit_layers()
        # commit_layersは予約までで、実際のGPUアップロードは次のpaintGLの中で起きる。
        # 進行中ダイアログを閉じる前に画面を更新し終えるため、ここで同期的に1フレーム描く
        # （docs/load_progress_plan.md §1.1）
        self.scene.flush_to_screen()
```

#### (2) ロード / アンロード 4 ハンドラの順序

`_on_source_load_requested` / `_on_tree_load_requested` /
`_on_adjacent_load_requested` / `_on_unload_all_requested` の 4 つで、
**`dlg.close()` を `_after_load_change(...)` の後ろへ移す**。あわせて、
ロードが終わった時点でラベルを差し替える。

`_on_source_load_requested` の完成形（他の 3 つも同じ形）:

```python
        was_empty = not self.store.has_loaded_pools()
        dlg = self._show_busy("ロード中..." if load else "アンロード中...")
        try:
            if load:
                self.store.load_source(source_id)
            else:
                self.store.unload_source(source_id)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self._dialog_parent(), "エラー", str(e))
            return
        # ここから先（パネル再構築・GPUアップロード・最初の1フレーム）もダイアログで覆う
        # ―― 閉じてから表示されるまでの空白を無くす（docs/load_progress_plan.md §2.1）
        dlg.setLabelText("表示を更新中...")
        QApplication.processEvents()
        self._after_load_change(was_empty)
        dlg.close()
        name = self.store.meta.sources[source_id].name
        self.panel.set_status(...)
```

- **例外経路の `dlg.close()` は動かさない**（`QMessageBox` を出す前に閉じる現行のまま）
- `_on_adjacent_load_requested` では、ループ内の `setLabelText(f"ロード中... ({done}/{total}) ...")`
  はそのまま。ループを抜けたところで `setLabelText("表示を更新中...")` に差し替え、
  `_after_load_change` の後に `dlg.close()`、**その後に** `QMessageBox.warning`（失敗一覧）
- `_on_unload_all_requested` のラベルは `"アンロード中..."` → `"表示を更新中..."`
- `_on_tree_unassign_requested` は**順序が既に正しい**ので触らない
  （`_after_load_change` → `setLabelText("保存中...")` → `save()` → `close()`）

#### (3) 冒頭の関数一覧

`MistApp._redraw` の行に追記する:

```
MistApp._redraw                ：　visible_indices + 選択状態をレイヤーに反映し、
                          その場で1フレーム描き切る（docs/load_progress_plan.md §1.2）
```

`_after_load_change` は関数一覧に載っていないので追加不要。

### 4.3 実装上の落とし穴

1. **例外経路の `close()` を下に巻き込まない。** `except` の中の `dlg.close()` は
   `QMessageBox` より前に必要（親が進行中ダイアログのままだと裏に隠れる）
2. **`_after_load_change` に `dlg` を渡さない。** ラベル差し替えは呼び出し側。
   引数が増えると 5 箇所の呼び出しに `None` が生える
3. **`processEvents()` はラベル差し替えの直後に 1 回だけ。** `_after_load_change` の
   中には入れない（`_redraw()` の中で入力イベントを処理させない）
4. **`flush_to_screen()` を `commit_layers()` の中に入れない**（§5）
5. **`_on_adjacent_load_requested` の `QMessageBox.warning` は `dlg.close()` の後**。
   現行もそうなっているので順序を崩さないこと
6. `repaint()` は**描画中の例外を握りつぶさない**。GL 側で落ちれば例外が
   `_redraw()` の呼び出し元まで上がる。今回は `try` で包まない
   （黙って落ちるより、既存の `except Exception` に拾われるほうが追える）
7. `ui/scene.py` の関数一覧への追記を忘れない（このリポジトリの慣習）
8. **`repaint()` が効かない環境に当たったときの逃げ道。** `QOpenGLWidget.repaint()` は
   Qt 5.4 以降の同期描画が契約だが、万一ドライバ・環境の都合で `paintGL` が走らない
   （§7 の 3 で空白が残る）場合は、`flush_to_screen()` の中身だけを
   `self.canvas.update()` ＋ `QApplication.processEvents()` に差し替える。
   **差し替えるのは `flush_to_screen()` の中身だけ**で、呼び出し側の構造は変えない
   ―― この 1 行を 1 箇所に閉じ込めておくことが `flush_to_screen` を作る理由でもある

### 4.4 ドキュメント

- `docs/load_progress_plan.md`（本書）
- `README.md` は**触らない**（機能追加ではなく体感の修正のため）
- `CLAUDE.md` の Architecture に 1 行だけ追記する:
  「`commit_layers()` は GPU アップロードを予約するだけで、画面に出るのは
  `flush_to_screen()`（＝`paintGL`）のとき。重い再描画を進行中ダイアログで
  覆いたい経路は `_redraw()` を呼んだ時点で描き終わっている」

### 4.5 テスト（`tests/test_scene_flush.py` を新規追加）

GL は起動しない。**`_redraw()` が `commit_layers()` の後に `flush_to_screen()` を
呼ぶこと**だけを、呼び出し順を記録する偽シーンで確認する。

```python
class _FakeScene:
    def __init__(self):
        self.calls = []
    def clear_all_layers(self): self.calls.append("clear")
    def set_layer(self, *a, **k): self.calls.append("set_layer")
    def commit_layers(self): self.calls.append("commit")
    def flush_to_screen(self): self.calls.append("flush")
```

- `MistApp` をまるごと立てずに済むよう、`_redraw` を `MistApp` から取り出して
  ダミーの `self` に束ねる形で呼ぶ（`tests/test_camera_fit.py` が
  `PointCloudScene` を立てずに `camera_fit` を検証しているのと同じ考え方）
- 検証項目:
  1. `calls` の最後が `"flush"` であること
  2. `"commit"` が `"flush"` より前にあること
  3. 可視点が 0 件（`visible_indices` が空）でも `"flush"` が呼ばれること
     ―― アンロードで最後の 1 件が消えたときに画面が消えないと困る

`flush_to_screen()` 自体（`canvas.native.repaint()` の 1 行）はテストしない。
**GL のあるところでしか意味が無く、テストできるのは repaint が呼ばれたことだけで、
それは上の 3 本と同じことを二度言うだけになる。**

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `dlg.close()` の順序だけ直す（`flush_to_screen` を入れない） | **これが今回の核心。** GPU アップロードは `paintGL` の中でしか起きないので、同じスロットにいる限り必ず `close()` より後になる。順序だけでは空白は縮むが消えない（§1.1） |
| `flush_to_screen` の代わりに `canvas.update()` ＋ `QApplication.processEvents()` | paint イベントが 1 回の `processEvents` で必ず配送される保証がプラットフォーム依存。加えて入力イベントも一緒に処理するので再入の余地が残る。`repaint()` は同期実行が契約 |
| `canvas.render()`（オフスクリーン描画）で強制フラッシュ | GLIR は確かに流れるが、数百 MB の `glReadPixels` 読み戻しが丸ごと無駄。返ってくる画像は使わない |
| `flush_to_screen()` を `commit_layers()` の中に入れる | `commit_layers` の契約は「アップロードを予約する」。描画まで含めると、レイヤーを組み立てる途中で呼びたい場面（将来のレイヤー単位進捗など）で分離できなくなる。**予約と描画は別の操作**という区別をコードに残す |
| `_redraw()` ではなく呼び出し側 6 箇所に `flush_to_screen()` を配る | 「`_redraw()` を呼んだら画面は新しい」という 1 行の規約が、6 箇所の作法に化ける。付け忘れが静かに再発する |
| レイヤーごとに `flush_to_screen()` して「表示中 3/8」を出す | レイヤーの数だけフルフレームを描く。隣接ロードで 20 件なら 20 フレーム。得られるのは進捗の粒度だけで、総時間は確実に伸びる |
| GPU アップロードの進捗を % で出す | `glBufferData` は 1 回の呼び出しで、途中経過を取る手段が無い。バッファを分割して複数回に割る改造が要る（§8） |
| アップロードを別スレッドへ逃がす | GL コンテキストは GUI スレッド専有。共有コンテキストを作って vispy の GLIR を迂回する話になり、`scene.py` の前提が全部変わる |
| `QProgressDialog` をやめてビュー上のオーバーレイにする | 既存 4 ダイアログの作法と `_dialog_parent()` の手当て（`advance_table_plan.md` §3.6）を捨てることになる。Advance テーブルから来たロードでは、そのモーダルの上に出す必要がある |
| プールを `float32` にして変換とアップロード量を減らす | 位置だけで 12 バイト/点は変わらない（`a_position` は既に float32）。減るのは CPU 側の変換だけで、代わりに選択・距離・エクスポートの精度が `float64` 前提から外れる。v3 の決定に触る |
| `STATIC_BUDGET` を下げて転送量を減らす | 表示品質の決定であって、空白の原因を消すのではなく症状を薄めるだけ。`scene.py:122` が「強力な GPU なら引き上げてよい」と書いている値を、体感の都合で下げるのは筋が違う |
| Markers をやめて自前の Visual（位置 VBO ＋ uniform 色）にする | 52 → 12 バイト/点で 4 倍以上効く**本命の最適化**だが、シェーダを自前で持つ案件。今回の「ダイアログで覆う」という要求とは別の話（§8 へ） |
| `commit_layers` の `np.array_equal` を版番号比較に変える | 500 万点で 10.9ms。今回の主因ではない |
| `_refresh_source_panel` / `_refresh_tree_panel` を差分更新にする | §3.1 の計測で `panel=` が支配的だった場合のみ意味がある。**数字を見る前に手を入れない** |

---

## 6. 意図的な妥協 / 持ち越し

- **進行中ダイアログのアニメーションは `repaint()` の間止まる。** `QProgressDialog(0, 0)` の
  ビジーインジケータは、同期描画のあいだイベントを受け取れないので固まって見える。
  「閉じてから何も無い時間」よりはましという判断
- **進捗は 2 段階だけ。** 「表示を更新中...」が出ているあいだの内訳（パネル / gather /
  アップロード）は見えない
- **総時間は縮まない。** 空白を覆うのが目的で、速くはしていない。むしろ `repaint()` の
  ぶん、ダイアログが閉じるまでの時間は**見かけ上長くなる**（実際に画面が出るまでの
  時間は同じ）
- **ストライドをまたぐと全レイヤーが再アップロードになる**（§2.4）性質はそのまま
- **`_layer_cache` が gather 後の配列を参照し続ける**メモリ二重持ちもそのまま
- **プロジェクトを開き直すときはフレームを 2 回描く**（`_close_current_project()` と
  `_open_project()` がそれぞれ `_redraw()` を呼ぶ）。どちらも空のシーンなので実害は無いが、
  点群の載った状態で 1 スロット 2 回 `_redraw()` する経路を将来足すときは気づくこと
- **Hide / Invert / 個体作成 / クリップ Undo も同じ経路で直る**が、それらの体感は
  今回計測していない

---

## 7. 手動確認

1. §3.1 の計測コードを入れてソースを 1 件ロードし、`panel=` / `redraw=` / `paint=` を記録する
   （**実装前**。`paint=` が支配的であることを確認してから進む）
2. 計測コードを外し、§4 を実装する
3. 500 万点級のソースを 1 件ロード → **ダイアログが閉じた瞬間には点群が出ている**こと。
   閉じてから何も無い時間が無いこと
4. 同じソースをアンロード → ダイアログが閉じた瞬間に消えていること
5. 何もロードしていない状態から 1 件ロード → カメラが合った状態で出ること
   （`reset_camera=was_empty` の経路が壊れていないこと）
6. 隣接ロードで 5 件以上 → `(1/5)...(5/5)` の後に「表示を更新中...」が出て、
   閉じた瞬間に全部出ていること
7. 隣接ロードでわざと失敗を起こす（未保存の個体をアンロード等）→ 失敗一覧の
   `QMessageBox` が**進行中ダイアログが閉じた後**に出ること
8. Advance テーブル（モーダル）からロード → モーダルの上に進行中ダイアログが出て、
   閉じた瞬間に**裏の 3D ビュー**が更新されていること
9. 「すべてアンロード」→ 画面が空になってからダイアログが閉じること
10. 個体を未分類に戻す → 「未分類に戻しています...」→「保存中...」の 2 段階が
    これまでどおりであること（触っていないことの確認）
11. Hide / Invert / 個体作成 / クリップ Undo / 高さクリップ適用 → 画面が出るタイミングが
    改善していること、少なくとも悪化していないこと
12. 高さクリップのスライダーをドラッグ → プレビュー平面の追従が重くなっていないこと
    （`_redraw()` がドラッグ経路に無いことの確認）
13. プロジェクトを開く / 閉じる → 例外が出ないこと（`_redraw()` が空で呼ばれる経路）
14. `pytest` が通ること

---

## 8. 将来の余地（今回はやらない）

- **点あたりのバイト数を 52 → 12 に落とす。** 色・サイズ・edgewidth・symbol を
  uniform にした自前の点群 Visual。転送量が 1/4 以下になり、空白そのものが短くなる。
  §5 で却下したのは「今回の要求と別案件」だからであって、**やる価値が最も高いのはこれ**
- **アップロードを分割して進捗を出す。** バッファを N 分割して `set_data` + `repaint` を
  繰り返せば % が出せるが、フレーム数ぶん遅くなる。上の Visual 化で空白が十分短くなれば不要
- **ストライド変更時の全再アップロードを避ける**（§2.4）。静止用のストライドを
  レイヤーごとに持つ、あるいは総点数ではなく閾値の段階で丸めて変化を減らす
  → `docs/visibility_toggle_perf_plan.md` で対応（目トグル経路。粘着ストライド＋
  `is`判定の3段キャッシュ）
- **パネル再構築の差分更新。** §3.1 で `panel=` が効いていた場合のみ
- **`_layer_cache` が持つ配列の二重持ち解消**

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/load_progress_plan.md` に沿って
> 「ロード完了から 3D 表示までの空白を進行中ダイアログで覆う」を実装してください。
>
> 0. **先に §3.1 の計測コードを一時的に入れて、ソースを 1 件ロードした実測値
>    （`panel=` / `redraw=` / `paint=`）を報告してください。**`paint=` が支配的で
>    あることを確認してから 1 以降に進み、計測コードは必ず外すこと。
>    `panel=` が支配的だった場合は実装に入らず、数字だけ報告して止まること。
> 1. `ui/scene.py` に公開 API `PointCloudScene.flush_to_screen()` を足す（§4.1）。
>    中身は `self.canvas.native.repaint()` の 1 行。docstring には
>    「`commit_layers` は GLIR への予約までで、`glBufferData` は `paintGL` の中でしか
>    走らない」ことを書くこと。**`canvas.update()` にしないこと**（予約されるだけで
>    足りない）。`commit_layers` / `_layer_cache` / `INTERACTIVE_BUDGET` /
>    `STATIC_BUDGET` は 1 行も触らないこと。
> 2. `main.py` の `_redraw()` の末尾、`self.scene.commit_layers()` の直後に
>    `self.scene.flush_to_screen()` を足す（§4.2(1)）。**呼び出し側 6 箇所に配らないこと。**
>    `flush_to_screen()` を `commit_layers()` の中に入れないこと。
> 3. `main.py` の `_on_source_load_requested` / `_on_tree_load_requested` /
>    `_on_adjacent_load_requested` / `_on_unload_all_requested` の 4 つで、
>    `dlg.close()` を `_after_load_change(...)` の**後ろ**へ移す（§4.2(2)）。
>    `_after_load_change` の直前に `dlg.setLabelText("表示を更新中...")` と
>    `QApplication.processEvents()` を 1 回だけ置くこと。
>    **`except` の中の `dlg.close()` は動かさないこと**（`QMessageBox` より前のまま）。
>    `_on_adjacent_load_requested` の失敗一覧の `QMessageBox.warning` は
>    `dlg.close()` の後のままにすること。
> 4. **`_after_load_change` のシグネチャは変えないこと**（`dlg` を渡さない）。
>    `_on_tree_unassign_requested` は順序が既に正しいので 1 行も触らないこと。
> 5. `tests/test_scene_flush.py` を新規追加し、§4.6 の 3 項目
>    （`flush` が最後 / `commit` が `flush` より前 / 可視点 0 件でも `flush` が呼ばれる）を
>    偽シーンで検証する。**GL は起動しないこと。**`PointCloudScene` を import しないこと。
> 6. `ui/scene.py` と `main.py` の冒頭の関数一覧コメントを更新する（§4.1・§4.2(3)）。
> 7. `CLAUDE.md` の Architecture に §4.4 の 1 行を足す。
>    **`README.md` / `core/` 配下 / `ui/right_panel.py` / 各ダイアログは 1 行も触らないこと。**
> 8. `pytest tests/ -q` が既存ぶんも含めて通ることを確認して報告すること。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加した
> メソッドを必ず反映すること。コミットはしないこと。
