# Height Clip の UI/UX 修正（Edit モードとレイヤ範囲）

Height Clip パネルに **Edit モード**を導入し、プレビュー平面（上面・下面レイヤ）の
XY サイズを **表示中の点群に合わせた正方形**にするための計画。

きっかけは「レイヤが消えずに残ることがある」という不具合。原因は
`sig_height_range_preview` が出た（＝スライダーが動いた）のに、それを消す責任を持つ
`Apply` / `Reset` / プロジェクトを閉じる、のどれも通らない経路が存在するため。
**「レイヤが出ている期間＝Edit モード中」という 1 つの状態に束ね、モードの出口を
すべて `hide_height_clip_preview()` に通す**ことで、残留の起きる余地を構造的に消す。

- 対象: `ui/left_panel.py` / `ui/scene.py` / `main.py` / `core/format_utils.py` / `tests/` / `CLAUDE.md`
- **データ構造・永続層は一切変わらない。** `core/project_store.py` / `core/tree_store.py` には触れない
- 描画結果（`visible_indices`）の意味も変わらない。変わるのは UI の状態管理とプレビュー平面の見た目だけ

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| Edit ボタンの位置 | **Height Clip グループの見出し行の右端**（`"Height Clip"` ラベルの右、`addStretch()` で右寄せ） |
| 非 Edit 時 | スライダー・Apply・Reset はすべて**無効（押せない・動かせない）**、レイヤは**非表示** |
| Edit 時 | スライダー・Apply・Reset が有効、レイヤが**表示**。ボタンは `Cancel` に変わる |
| Apply の後 | **Edit を自動終了**する（レイヤが消え、ボタンは `Edit` に戻る） |
| Reset の後 | Apply と同じく **Edit を自動終了**する |
| Cancel の挙動 | **適用中の height_range までスライダーを巻き戻し**、レイヤを消して Edit を抜ける（未 Apply の変更は破棄） |
| Esc | Edit 中なら Cancel と同じ（既存の Esc の後始末に相乗り） |
| レイヤの XY 範囲 | **表示中の点群**（`_fit_bbox()`＝可視→ロード済み→プロジェクト全体のフォールバック）の XY bbox |
| レイヤの形 | **正方形**。1 辺 = `max(dx, dy) × 1.2`、中心は XY bbox の中心 |
| 範囲を取るタイミング | **Edit に入った瞬間の 1 回だけ**（ドラッグ中は再計算しない） |
| モード排他 | ポリゴン選択 / Set Center / Identify とは**排他にしない**（Height Clip はピックモードではなくカメラも止めないため） |

---

## 2. 現状の整理（読んで確かめた事実）

### 2.1 レイヤが残る経路

`main.py` で `scene.hide_height_clip_preview()` を呼んでいるのは 4 か所だけ:

| 場所 | 行 |
|---|---|
| `_close_project` | `main.py:449` |
| `_on_height_range_changed`（Apply） | `main.py:1519` |
| `_on_height_range_reset`（Reset） | `main.py:1528` |
| — | それ以外に無い |

一方、平面を出すのは `_on_height_range_preview`（`main.py:1533`）で、これは
`LeftPanel._on_z_min_slider_changed` / `_on_z_max_slider_changed`
（`left_panel.py:423` / `:437`）から **スライダーが動くたび**に発火する。

つまり「スライダーを動かした後、Apply も Reset も押さずに放置」すると
レイヤは出たまま残る。さらに悪いことに、

- `_refresh_view_bounds`（`main.py:628`）が `set_height_clip_enabled(False)` で
  グループごとグレーアウトしても、**平面は消えない**（アンロードして全部消したのに
  空中に 2 枚の板だけ残る）
- `set_height_bounds` はシグナルを `blockSignals` して値を戻すので、
  値だけ変わって**平面は古い位置に残る**

今回の Edit モードは、この「出口の無い状態」をなくすのが本質である。

### 2.2 平面の XY サイズ

`PointCloudScene.set_height_clip_preview`（`scene.py:367`）は
`xy_bounds = (x_min, x_max, y_min, y_max)` を受け取り、
`width = dx * 1.1`, `height = dy * 1.1` の**長方形**を作る。

渡している `MistApp._xy_bounds`（`main.py:153` で初期化、`:656` で代入）は
`store.project_bbox()` ＝ **プロジェクト全体**の XY bbox である。
ロード済みが 1 本の個体だけでも、平面はプロジェクト全体に広がった巨大な板になる。
これが「レイヤがどこにあるか分からない」「画面外にはみ出す」の原因。

`_xy_bounds` の参照箇所は `_on_height_range_preview` **1 か所だけ**なので、
この変数は安全に置き換えられる。

### 2.3 平面は毎回作り直されている

`set_height_clip_preview` は呼ばれるたびに `Plane(...)` を 2 つ新規生成し、
古い方を `parent = None` にしている。スライダーのドラッグ中は 1 ティックごとに
これが走るので、無駄が大きい。**単位サイズの Plane を 1 度だけ作り、
以後は `STTransform` の `scale` / `translate` を差し替えるだけ**にする（§5.2）。

### 2.4 既存のモードボタンの作法

`Start (Space)` / `Set Center` / `Identify Point` は

- 押す → 背景色を赤 `#4d1e1e` にし、テキストを変え、`_set_mode_buttons(...)` で他を無効化
- 終了 → `reset_*_button()` という**公開メソッド**を `main.py` が呼んで元に戻す

という形をとっている（`left_panel.py:509-564`）。Edit ボタンもこの作法に合わせ、
**`cancel_height_edit()` という公開メソッドを `main.py` 側から呼べる**ようにする。

---

## 3. UI 仕様

### 3.1 見た目

```
┌────────────────────────────┐
│ Height Clip         [ Edit ]│   ← 見出し行（Edit は右端）
│ Z min: 12.34                │
│ ──────●──────────           │   ← 非 Edit 時はグレーアウト
│ Z max: 28.90                │
│ ────────────●────           │
│ [   Apply   ] [  Reset  ]   │   ← 非 Edit 時は無効
└────────────────────────────┘
```

- `Edit`: 背景 `#1e3a4d`（既存の Set Center / Identify と同じ青）
- `Cancel`: 背景 `#4d1e1e`（既存のモード実行中と同じ赤）
- ボタンは小さめ（`setFixedHeight(20)` / `font-size: 8pt` / `setFixedWidth(56)`）。
  見出しラベルと同じ行に収める

### 3.2 状態遷移

| 現在 | 操作 | 次 | 副作用 |
|---|---|---|---|
| 非 Edit | `Edit` を押す | Edit | XY 正方範囲を確定 → レイヤ表示、スライダー/Apply/Reset を有効化 |
| Edit | スライダー操作 | Edit | レイヤの Z 位置だけ追従（`visible_indices` は変わらない） |
| Edit | `Apply` | 非 Edit | `set_height_range((lo,hi))` → 再描画 → レイヤ非表示 |
| Edit | `Reset` | 非 Edit | `set_height_range(None)` → 再描画 → スライダー全開 → レイヤ非表示 |
| Edit | `Cancel` | 非 Edit | **適用中の値へスライダーを巻き戻し** → レイヤ非表示（`visible_indices` は不変） |
| Edit | `Esc` | 非 Edit | Cancel と同じ |
| Edit | ロード状態が変わり `set_height_clip_enabled(False)` | 非 Edit | 強制終了。レイヤ非表示 |
| Edit | Close Project | 非 Edit | 強制終了。レイヤ非表示 |

**不変条件:** 「レイヤが表示されている ⇔ `LeftPanel._height_edit is True`」。
Edit を抜ける経路は `_end_height_edit()` ただ 1 本にし、そこから必ず
`sig_height_edit_toggled(False)` → `scene.hide_height_clip_preview()` が走るようにする。

### 3.3 Cancel が戻す先

Cancel は「Edit に入る前の状態」に戻す。スライダーの戻し先は
**いま `TreeStore` に適用されている height_range** であり、これは
`LeftPanel.set_height_bounds(z_min, z_max, current)` の第 3 引数として
すでに `main.py` から渡ってきている（`main.py:651`）。
これを `self._applied_range` に覚えておき、Cancel でそこへ戻す。

- `_applied_range is None`（フィルタ未適用）→ スライダーは全開（`_z_bounds`）に戻る
- `_applied_range = (lo, hi)` → その位置に戻る

`Apply` を押したときは `_applied_range` を新しい値で更新する。

---

## 4. 正方形レイヤの計算

`xy_bounds = (x_min, x_max, y_min, y_max)` から中心と 1 辺を出す純粋関数を
`core/format_utils.py` に置く（GUI 非依存なので `tests/` でユニットテストできる。
`clamp_height_range` と同じく「高さクリップの小さなロジック」の置き場所）。

```python
def square_xy_extent(
    xy_bounds: tuple[float, float, float, float],
    margin: float = 1.2,
) -> tuple[float, float, float]:
    """XY範囲を包む正方形の (中心x, 中心y, 1辺) を返す。

    1辺 = max(dx, dy) * margin。長辺に合わせるので、細長い点群でも
    平面が点群を確実に覆う。退化（1点だけ等）に備えて下限を入れる。
    """
    x_min, x_max, y_min, y_max = xy_bounds
    cx = (x_min + x_max) / 2.0
    cy = (y_min + y_max) / 2.0
    side = max(x_max - x_min, y_max - y_min) * margin
    return cx, cy, max(side, 1e-6)
```

`margin = 1.2` の根拠: 既存の `HEIGHT_PLANE_MARGIN = 1.1` だと平面の縁が点群の縁と
ほぼ重なり、上から見たときに平面の存在が分かりにくい。20% 出すと「板が点群より
少しはみ出している」のが一目で分かる。

---

## 5. ファイル別の変更

### 5.1 `core/format_utils.py`

- `square_xy_extent` を追加（§4 のとおり）
- 冒頭の「関数一覧」に 1 行追記

### 5.2 `ui/scene.py`

**定数**（`scene.py:107-109` 付近）

```python
HEIGHT_PLANE_COLOR_MIN = [0.3, 0.5, 1.0, 0.25]
HEIGHT_PLANE_COLOR_MAX = [1.0, 0.5, 0.3, 0.25]
HEIGHT_PLANE_MARGIN = 1.2     # 1.1 → 1.2。XY長辺に対する正方形の拡大率（§4）
```

**`set_height_clip_preview`**（`scene.py:367`）を書き換える。
単位サイズ（1×1）の `Plane` を最初の 1 回だけ作り、以後は `STTransform` の
`scale` / `translate` だけを差し替える（§2.3）:

```python
def set_height_clip_preview(self, z_min: float, z_max: float,
                             xy_bounds: tuple[float, float, float, float]):
    """xy_bounds=(x_min,x_max,y_min,y_max) を包む正方形のZ min/max平面を表示・更新する。

    平面は「1×1の単位Plane＋STTransformのscale」で作る。スライダーのドラッグ中は
    1ティックごとにここへ来るので、Planeの作り直し（＝頂点バッファの再生成）を
    避けるためである。
    """
    cx, cy, side = square_xy_extent(xy_bounds, HEIGHT_PLANE_MARGIN)

    for key, z, color in (('min', z_min, HEIGHT_PLANE_COLOR_MIN),
                           ('max', z_max, HEIGHT_PLANE_COLOR_MAX)):
        plane = self._height_planes.get(key)
        if plane is None:
            plane = Plane(width=1.0, height=1.0, direction='+z', color=color)
            plane.set_gl_state('translucent', depth_test=True, cull_face=False)
            plane.parent = self.view.scene
            self._height_planes[key] = plane
        plane.transform = STTransform(scale=(side, side, 1.0),
                                       translate=(cx, cy, z))
```

- `from core.format_utils import square_xy_extent` を import に追加
- `hide_height_clip_preview`（`scene.py:385`）は現状のまま
  （`parent = None` ＋ `dict.clear()`）。Edit を抜けるたびに 2 枚捨てて入るたびに
  2 枚作るが、Edit の出入りは人間の操作速度なので問題にならない
- 冒頭の関数一覧コメント（`scene.py:36-37`）の説明文を「表示中の点群のXY範囲に
  合わせた正方形の平面」に更新

### 5.3 `ui/left_panel.py`

**新しいシグナル**（`left_panel.py:115` 付近）

```python
sig_height_edit_toggled = pyqtSignal(bool)   # Height Clip の Edit モード開始/終了
```

**`_make_height_clip_group`**（`left_panel.py:381`）

見出し行を `QHBoxLayout` にして Edit ボタンを左端に置く:

```python
self._height_edit = False
self._applied_range: tuple[float, float] | None = None
self._z_bounds = (0.0, 0.0)

header = QHBoxLayout()
header.setSpacing(6)
self._btn_height_edit = QPushButton("Edit")
self._btn_height_edit.setFocusPolicy(Qt.NoFocus)
self._btn_height_edit.setFixedSize(56, 20)
self._btn_height_edit.setToolTip("高さクリップを編集（上下のレイヤを表示）")
self._btn_height_edit.clicked.connect(self._on_height_edit_clicked)
header.addWidget(self._btn_height_edit)
lbl = QLabel("Height Clip")
lbl.setStyleSheet("font-weight: bold; color: #aaa; font-size: 8pt;")
header.addWidget(lbl)
header.addStretch()
layout.addLayout(header)
```

Apply / Reset はローカル変数をやめ、`self._btn_height_apply` /
`self._btn_height_reset` として保持する（有効/無効を切り替えるため）。
Apply の `lambda` も名前付きメソッドにする:

```python
self._btn_height_apply.clicked.connect(self._on_height_apply_clicked)
self._btn_height_reset.clicked.connect(self._on_height_reset_clicked)
```

グループ作成の最後に `self._apply_height_edit_state()` を呼び、
**初期状態＝非 Edit（スライダー無効）**にしておく。

**Edit モードの内部処理（新規）**

```python
_HEIGHT_EDIT_QSS_OFF = "QPushButton { background-color: #1e3a4d; font-size: 8pt; }"
_HEIGHT_EDIT_QSS_ON  = "QPushButton { background-color: #4d1e1e; font-size: 8pt; }"

def _apply_height_edit_state(self):
    """_height_edit をウィジェットの見た目・有効状態へ反映する（唯一の反映点）。"""
    on = self._height_edit
    self._slider_z_min.setEnabled(on)
    self._slider_z_max.setEnabled(on)
    self._btn_height_apply.setEnabled(on)
    self._btn_height_reset.setEnabled(on)
    self._btn_height_edit.setText("Cancel" if on else "Edit")
    self._btn_height_edit.setStyleSheet(
        self._HEIGHT_EDIT_QSS_ON if on else self._HEIGHT_EDIT_QSS_OFF)

def _on_height_edit_clicked(self):
    if self._height_edit:
        self.cancel_height_edit()
    else:
        self._begin_height_edit()

def _begin_height_edit(self):
    self._height_edit = True
    self._apply_height_edit_state()
    # 先に toggled を出す。main 側がここで XY 範囲を確定してから preview を受ける
    self.sig_height_edit_toggled.emit(True)
    if self._height_edit:        # main が範囲を取れずに cancel した場合に備える
        self.sig_height_range_preview.emit(
            self._slider_z_min.value() / HEIGHT_SLIDER_SCALE,
            self._slider_z_max.value() / HEIGHT_SLIDER_SCALE,
        )

def _end_height_edit(self, restore: bool):
    """Edit を抜ける唯一の出口。restore=True なら適用中の値へスライダーを戻す。"""
    if not self._height_edit:
        return
    self._height_edit = False
    if restore:
        self.set_height_bounds(*self._z_bounds, self._applied_range)
    self._apply_height_edit_state()
    self.sig_height_edit_toggled.emit(False)

def cancel_height_edit(self):
    """Edit中なら取り消して抜ける（Esc・Close Project から main.py が呼ぶ公開API）。"""
    self._end_height_edit(restore=True)
```

**Apply / Reset**

```python
def _on_height_apply_clicked(self):
    z_min = self._slider_z_min.value() / HEIGHT_SLIDER_SCALE
    z_max = self._slider_z_max.value() / HEIGHT_SLIDER_SCALE
    self._applied_range = (z_min, z_max)
    self._end_height_edit(restore=False)     # 値は確定済みなので戻さない
    self.sig_height_range_changed.emit(z_min, z_max)

def _on_height_reset_clicked(self):
    self._applied_range = None
    self._end_height_edit(restore=False)
    self.sig_height_range_reset.emit()
    self.set_height_bounds(*self._z_bounds)  # スライダーを全開に戻す（従来どおり）
```

**スライダーのスロット**（`left_panel.py:423` / `:437`）

ラベル更新は従来どおり行い、**プレビューの発火だけを Edit 中に限定**する:

```python
    if self._height_edit:
        self.sig_height_range_preview.emit(...)
```

（スライダー自体が非 Edit 時は無効なので通常は届かないが、
`setValue` 由来の経路まで含めて「レイヤが出るのは Edit 中だけ」を保証する）

**`set_height_bounds`**（`left_panel.py:452`）

先頭に `self._applied_range = current` を追加する。
`main._refresh_view_bounds` がクランプ後の値を渡してくるので、
Cancel の戻し先は常に「いま実際に適用されている範囲」と一致する。

**`set_height_clip_enabled`**（`left_panel.py:475`）

```python
def set_height_clip_enabled(self, enabled: bool):
    if not enabled:
        # 全アンロード等でグループが死ぬとき、Editを残すとレイヤが空中に残る（§2.1）
        self._end_height_edit(restore=False)
    self._height_clip_group.setEnabled(enabled)
    self._apply_height_edit_state()   # 再有効化後もスライダーは非Editのまま無効に保つ
```

**冒頭の docstring** の「関数一覧」「シグナル」「公開API」に
`sig_height_edit_toggled` / `cancel_height_edit` / `_apply_height_edit_state` などを追記。
ファイル先頭の説明行も
`Height Clip: Edit toggle + Z min/max sliders with Apply/Reset` に更新する。

### 5.4 `main.py`

**`_xy_bounds` → `_clip_xy_bounds` に置き換え**

| 行 | 現状 | 変更 |
|---|---|---|
| `main.py:153` | `self._xy_bounds = None` | `self._clip_xy_bounds: tuple[float,float,float,float] \| None = None`（コメントを「Edit開始時に確定する、表示中点群のXY範囲」に） |
| `main.py:439` | `self._xy_bounds = None` | `self._clip_xy_bounds = None` |
| `main.py:656` | `self._xy_bounds = (...)` を代入 | **削除**（`_refresh_view_bounds` は XY 範囲を持たなくなる。直前の `lo, hi = bounds` は `zoom_to_fit` 用に残す） |
| `main.py:1534` | `if self._xy_bounds is None: return` | `if self._clip_xy_bounds is None: return`（以降も同様） |

**接続を 1 本追加**（`main.py:268` の隣）

```python
p.sig_height_edit_toggled.connect(self._on_height_edit_toggled)
```

**新しいスロット**（`_on_height_range_preview` の手前に置く）

```python
def _on_height_edit_toggled(self, active: bool):
    """Height Clip の Edit モード開始/終了（docs/height_clip_edit_plan.md §3.2）。

    開始時に**表示中の点群**のXY範囲をここで1度だけ確定する。ドラッグ中に
    取り直さないのは、eyeトグル等で平面の大きさが操作中に変わると
    「板が暴れる」ように見えるため。
    """
    if not active:
        self._clip_xy_bounds = None
        self.scene.hide_height_clip_preview()
        return

    bbox = self._fit_bbox()          # 表示中 → ロード済み → プロジェクト全体
    if bbox is None:
        self.panel.cancel_height_edit()
        self.panel.set_status("表示中の点群がありません")
        return
    lo, hi = bbox
    self._clip_xy_bounds = (float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1]))
```

**`_close_project`**（`main.py:444` 付近、`reset_*_button` が並ぶところ）

```python
self.panel.cancel_height_edit()     # Editを残さない（レイヤも一緒に消える）
```
を追加する（既存の `self.scene.hide_height_clip_preview()` は保険として残す）。

**`keyPressEvent` の Esc**（`main.py:1643`）

```python
self.panel.reset_identify_button()
self.panel.cancel_height_edit()     # ← 追加
```

**`_on_height_range_changed` / `_on_height_range_reset`**（`main.py:1515` / `:1524`）

変更不要。`hide_height_clip_preview()` の呼び出しはそのまま残す
（`sig_height_edit_toggled(False)` 経由でも消えるので二重だが、無害な保険）。

**冒頭の関数一覧コメント**（`main.py:79-81` 付近）に
`MistApp._on_height_edit_toggled` を追記。

### 5.5 テスト

`tests/test_format_utils.py` に `square_xy_extent` のケースを足す:

| ケース | 入力 | 期待 |
|---|---|---|
| 横長 | `(0, 10, 0, 4)`, margin 1.2 | `side == 12.0`、中心 `(5, 2)` |
| 縦長 | `(0, 4, 0, 10)`, margin 1.2 | `side == 12.0`、中心 `(2, 5)` |
| 正方形 | `(-5, 5, -5, 5)`, margin 1.0 | `side == 10.0`、中心 `(0, 0)` |
| 退化（1 点） | `(3, 3, 7, 7)` | `side > 0`（0 除算・ゼロサイズの Plane を作らない）、中心 `(3, 7)` |
| 負座標 | `(-20, -10, -8, -4)` | 中心 `(-15, -6)`、`side == 12.0` |

UI の状態遷移（Edit/Cancel）は Qt 依存のため既存方針どおりユニットテストは書かず、
§7 の手動確認で担保する。

### 5.6 `CLAUDE.md`

`### Height clip`（`CLAUDE.md:1043` 付近）を書き換える。要点:

- Height Clip グループは **Edit トグル**を持ち、**非 Edit 時はスライダー・Apply・Reset が
  すべて無効、プレビュー平面は非表示**であること
- 「平面が出ている ⇔ Edit 中」が不変条件で、Edit を抜ける経路は
  `LeftPanel._end_height_edit()` 1 本であること
- Apply / Reset / Cancel / Esc / Close Project / `set_height_clip_enabled(False)` の
  すべてが Edit を終了させること
- 平面の XY 範囲が **`MistApp._fit_bbox()`（表示中の点群）から Edit 開始時に 1 度だけ**
  確定される正方形（`max(dx,dy) × HEIGHT_PLANE_MARGIN`）であり、
  **もはやプロジェクト全体の bbox ではない**こと（`_xy_bounds` は `_clip_xy_bounds` に置換）
- 平面は単位 Plane ＋ `STTransform` の scale で表現し、ドラッグ中は作り直さないこと

---

## 6. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| Edit を廃止し、「スライダーから手を離したら数秒でレイヤを消す」タイマー方式 | 消えるタイミングが読めず、微調整の途中で消える。状態が時間に依存すると再現も難しい |
| 非 Edit 時もレイヤを出しっぱなしにする | そもそもの不満（レイヤが邪魔・残る）が消えない |
| Reset は Edit 外でも押せるようにする | 「Height Clip を触るには必ず Edit を通る」という単一のルールが崩れる。Reset だけ例外にすると `_applied_range` とスライダー位置の整合を別途考える必要が出る。解除は Edit → Reset の 2 クリックで足りる |
| Edit を他のモード（ポリゴン選択等）と排他にする | Height Clip はカメラも点のピックも奪わないので排他にする理由がない。選択範囲を見ながら高さを詰める操作も潰してしまう |
| 平面の XY を**ドラッグのたびに**表示中 bbox から取り直す | eye トグルや Apply 直後に板の大きさが変わって見え、かえって不安定。Edit 開始時の 1 回で十分 |
| 正方形ではなく点群の XY アスペクトのままの長方形 | 「上面図で見たとき板が点群の枠と一致しすぎて見えない」問題が残る。正方形＋20% 余白なら常にはみ出して視認できる |
| `Plane` の `width`/`height` を毎回作り直す（現状維持） | ドラッグ 1 ティックごとに頂点バッファ再生成。scale 変換で済む |

---

## 7. 手動確認

1. **起動直後** — プロジェクトを開く前、Height Clip グループ全体がグレー。Edit も押せない
2. **ロード後** — Edit が押せる。押すと青→赤 `Cancel` に変わり、スライダーが効くようになり、
   上下 2 枚の板が出る
3. **板の形** — Top ビューで見て**正方形**で、表示中の点群より少しはみ出している。
   個体を 1 本だけ表示して Edit すると、板はその個体まわりの小さな正方形になる
   （プロジェクト全体に広がらない）
4. **ドラッグ** — Z min/max を動かすと板が滑らかに上下する。カクつかない（§2.3 の効果）
5. **Apply** — 点群がクリップされ、**板が消え**、ボタンが `Edit` に戻り、スライダーが無効化される
6. **再 Edit → Cancel** — スライダーを大きく動かしてから Cancel。板が消え、
   **スライダーが Apply した位置へ戻り**、点群の見え方は変わらない
7. **Esc** — Edit 中に Esc。Cancel と同じ結果になる
8. **Reset** — Edit → Reset。クリップが解除され、スライダーが全開に戻り、板が消え、Edit に戻る
9. **★残留の再現テスト** — Edit → スライダーを動かす → **Apply も Cancel も押さずに**
   ロード済みをすべてアンロード。
   → グループがグレーアウトし、**板も同時に消える**（従来は残っていた）
10. **Close Project** — Edit 中に Close Project。板が残らず、ボタンも `Edit` に戻っている
11. **クランプとの整合** — 高さクリップを適用した状態で、より Z 範囲の狭い個体だけを
    残してアンロード → 再度 Edit → Cancel。スライダーが「クランプ後の適用値」に戻る
    （`set_height_bounds` の第 3 引数と一致する）
12. **eye トグル** — Edit 中に右パネルの eye を切り替えても板の大きさは変わらない（仕様どおり）

---

## 8. 将来の余地（今回はやらない）

- Edit 中に eye が変わったら板の正方形を取り直す（`sig_*_visibility` の後に
  `_on_height_edit_toggled(True)` 相当を再実行する）
- Edit ボタンにアイコン（`assets/ti-edit.svg` を追加して `_svg_icon("edit")`）
- 板の縁だけを `Line` で描いて、半透明面と二重にする（薄い点群でも縁が見える）
- Height Clip のキーボードショートカット（例: `C` で Edit トグル）。
  既存の `H`/`I`/`D`/`R` と衝突しない文字を選ぶ必要がある
- 板に Z 値のラベルを重ねる（`scene.show_pick_label` と同じ QLabel 方式が流用できる）

---

## 9. 実装プロンプト

> `docs/height_clip_edit_plan.md` に従って Height Clip の Edit モードを実装してください。
>
> 1. `core/format_utils.py` に `square_xy_extent(xy_bounds, margin=1.2)` を追加（§4）。
>    `tests/test_format_utils.py` に §5.5 の 5 ケースを追加し、`pytest` を通す。
> 2. `ui/scene.py`: `HEIGHT_PLANE_MARGIN` を 1.2 にし、`set_height_clip_preview` を
>    「単位 Plane ＋ `STTransform(scale=(side, side, 1), translate=(cx, cy, z))`」方式に
>    書き換える（§5.2）。`square_xy_extent` を import する。
> 3. `ui/left_panel.py`: `sig_height_edit_toggled(bool)` を追加し、見出し行に Edit ボタンを
>    置く。`_height_edit` / `_applied_range` を持ち、`_apply_height_edit_state()` /
>    `_begin_height_edit()` / `_end_height_edit(restore)` / `cancel_height_edit()` /
>    `_on_height_apply_clicked()` を実装する。Apply/Reset をメンバに保持して有効/無効を
>    切り替え、スライダーのプレビュー発火を Edit 中に限定し、`set_height_bounds` で
>    `_applied_range` を更新し、`set_height_clip_enabled(False)` で Edit を強制終了する（§5.3）。
> 4. `main.py`: `_xy_bounds` を `_clip_xy_bounds` に置き換え、`_refresh_view_bounds` での
>    代入を削除。`_on_height_edit_toggled` を追加して `sig_height_edit_toggled` に接続し、
>    Edit 開始時に `_fit_bbox()` から XY 範囲を確定、終了時に `hide_height_clip_preview()`。
>    `_close_project` と Esc に `panel.cancel_height_edit()` を追加する（§5.4）。
> 5. 各ファイル冒頭の関数一覧コメントと `CLAUDE.md` の `### Height clip` を更新する（§5.6）。
>
> **不変条件を壊さないこと**: 「プレビュー平面が表示されている ⇔ `LeftPanel._height_edit is True`」。
> Edit を抜ける経路は `_end_height_edit()` 1 本だけにし、そこから必ず
> `sig_height_edit_toggled(False)` が出るようにしてください。
