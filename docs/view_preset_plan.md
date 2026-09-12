# ビュー切替（上面・側面など）と全体表示ズームの追加

CloudCompare の「上面図／正面図／側面図」ボタンと「全体表示（Global Zoom）」に相当する
機能を左パネルの View グループに追加するための計画。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **データ構造・永続層は一切変わらない。** `core/project_store.py` には触れない
- `core/tree_store.py` への追加は「表示中プールの bbox を合成する読み取り専用メソッド 1 本」だけ

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| ボタンの置き場所 | **左パネルの View グループ**（Set Center / Identify の上）。3D ビュー上のオーバーレイは作らない |
| プリセット | Top / Bottom / Front / Back / Left / Right / Iso の 7 つ |
| Zoom to Fit の対象 | **表示中の点群**（ロード済みかつ eye ON のプール）。目録の bbox を合成し、npy は読まない |
| 遷移 | **即時**。アニメーションしない |
| 選択個体へのズーム | **今回は入れない**（既存の Set Center で代用） |
| 投影方式 | **透視のまま**（fov=45）。上面図でも正射投影には切り替えない |
| キーボードショートカット | 今回は入れない（§8 に将来案のみ記す） |

---

## 2. カメラの仕組み（vispy 0.16.2 のソースで確認した事実）

計画の前提になるので、思い込みではなく実装を読んで確かめた内容を残す。
参照: `vispy/scene/cameras/perspective.py`, `.../turntable.py`

### 2.1 画面に入る範囲を決めているのは `distance` だけ

`Base3DRotationCamera._update_projection_transform` は

```python
dist = fy / (2 * tan(radians(fov)/2))
self._actual_distance = dist = self._distance or dist
self._projection.set_perspective(fov, fx/fy, dist/val, dist*val)
```

となっている。`_PanRightCamera` は `distance` を明示して生成しているので、

- 縦の画角は**常に `fov`（=45°）に固定**される
- `scale_factor` は投影の画角には**効かない**（near/far も `distance` から決まる）
- したがって「どこまで写るか」は `camera.distance` の一点だけで決まる

距離 `d` のとき、回転中心を通る面で見える範囲は

```
縦の半幅 = d * tan(fov/2)
横の半幅 = d * tan(fov/2) * aspect
```

既存の `_PanRightCamera._update_pan` が `2*d*tan(fov/2)/h` を 1px あたりの移動量に
使っているのと同じ前提である。

### 2.2 aspect は常に `w/h`

`PerspectiveCamera._update_transform` は `w/h > 1` のとき `fx *= w/h`、そうでないとき
`fy *= h/w` とするため、`fx/fy` は**どちらの場合も `w/h`** になる。
つまり縦画角 45° は固定で、横が aspect 倍に広がる。`w, h` は `self.view.size`
（ViewBox のサイズ）を使う。

### 2.3 画面の基底ベクトル

`up='+z'`（既定）のとき、azimuth `az` / elevation `el`（度）に対して

```
right   = ( cos az,            sin az,           0     )
up      = (-sin az * sin el,   cos az * sin el,  cos el)
forward =  up × right        # カメラ→中心の視線方向
```

`right` / `up` は既存の `_update_pan` の式そのままで、新規に導入する仮定はない。
検算: `az=0, el=0` で `forward = (0,1,0)`。vispy の docstring
「elevation と azimuth が 0 のときカメラは +y 方向を向く」と一致する。

### 2.4 真上・真下（elevation ±90）はそのまま使える

`TurntableCamera.elevation` の setter は `min(90, max(-90, elev))` とクランプしており、
±90 は正規の値である。回転ドラッグは「押下時の値＋ドラッグ量」で決まる
（`_update_rotation`）ので、真上から掴んで戻すこともできる。
89.9° のような逃げは不要。

---

## 3. プリセットの定義

| ボタン | azimuth | elevation | 視線 | 画面右 | 画面上 |
|---|---:|---:|---|---|---|
| Top（上面）    |   0 |  90 | −Z | +X | +Y |
| Bottom（底面） |   0 | −90 | +Z | +X | −Y |
| Front（正面）  |   0 |   0 | +Y | +X | +Z |
| Back（背面）   | 180 |   0 | −Y | −X | +Z |
| Right（右）    |  90 |   0 | −X | +Y | +Z |
| Left（左）     | −90 |   0 | +X | −Y | +Z |
| Iso（等角）    |  45 |  30 | 斜め | − | − |

- Iso は現在の初期値（`_PanRightCamera(fov=45, distance=50, elevation=30, azimuth=45)`）と同じ
- Front は「−Y 側から +Y を見る」＝南から北を見る向き。LiDAR の座標系では絶対的な
  「正面」は無いので、ボタンのツールチップに軸（例: `Front (−Y → +Y)`）を併記する
- `roll` は触らない（常に 0）

---

## 4. Zoom to Fit の計算

対象 bbox `(lo, hi)` と現在の向き（azimuth / elevation）から、中心と距離を求める。

1. `center = (lo + hi) / 2`
2. bbox の 8 隅 `c_i` の中心からの相対ベクトル `r_i = c_i − center`
3. `h_up = max|r_i·up|` / `h_right = max|r_i·right|` / `h_fwd = max|r_i·forward|`
4. `t = tan(fov/2)`、`aspect = w/h`
5. `d = MARGIN * max(h_up / t, h_right / (t * aspect)) + h_fwd`
   - `+ h_fwd` は手前側の隅が視錐台の外に出ないための奥行き補正（透視投影では
     カメラに近い隅ほど大きく写るため）
   - `MARGIN = 1.1`
6. `d` に下限を入れる（`d <= 0` や bbox が 1 点のときは既定距離にフォールバック）
7. 適用:
   - `camera.center = center`
   - `camera.distance = d`
   - `camera.scale_factor = 2 * d * t` ← vispy の既定の関係に合わせる。§2.1 のとおり
     画角には効かないが、**Shift+左ドラッグの translate 速度**（`_dist_to_trans`）が
     `scale_factor` を見るので、放置すると距離を変えた後に移動量がおかしくなる

### 退化ケース

| ケース | 扱い |
|---|---|
| bbox が None（何も表示されていない） | 何もしない（no-op） |
| bbox の全辺が 0（点 1 つ） | 中心だけ合わせ、距離は現在値を維持 |
| 平面状（片方の辺が 0） | 式のまま成立する（`h_*` の一部が 0 になるだけ） |
| `view.size` の w か h が 0（初期化直後） | `aspect = 1.0` として計算する |

---

## 5. ファイル別の変更

### 5.1 `ui/camera_fit.py`（新規）

純粋な numpy 計算だけをここに置き、**vispy も PyQt も import しない**。
GUI 無しで pytest から叩けるようにするため。

```python
VIEW_PRESETS: dict[str, tuple[float, float]]   # name -> (azimuth, elevation)
FIT_MARGIN = 1.1

def camera_basis(azimuth, elevation) -> tuple[np.ndarray, np.ndarray, np.ndarray]
    """(right, up, forward) を返す（§2.3 の式）。"""

def fit_camera(bbox, azimuth, elevation, fov, aspect, margin=FIT_MARGIN)
    -> tuple[np.ndarray, float] | None
    """(center, distance) を返す。bbox が None なら None。"""
```

### 5.2 `ui/scene.py`

- `from ui.camera_fit import VIEW_PRESETS, fit_camera` を追加
- 公開 API を 2 本追加する
  - `set_view_preset(name: str, bbox=None)`
    — azimuth / elevation をプリセット値にし、`bbox` が与えられていれば続けて fit する
  - `zoom_to_fit(bbox)`
    — 現在の向きのまま center と distance を合わせる
- 共通の後処理（両方から呼ぶ内部メソッド `_apply_camera(center, distance)`）
  - `camera.center` / `camera.distance` / `camera.scale_factor` を設定
  - `hide_pick_label()`（ラベルは canvas 固定なので、カメラが動くと位置がズレる）
  - 中心ギズモが表示中なら `_update_center_marker()`（半径が distance 比例のため）
- `reset_camera(xyz_all)` は**廃止し**、`zoom_to_fit(bbox)` に置き換える
  - 現在の実装は「点群の平均を中心、最大辺 × 1.5 を距離」であり、
    平均は外れ値に引かれるうえ aspect も向きも見ていない。§4 の式が上位互換になる
  - 唯一の呼び出し元は `MistApp._refresh_view_bounds`（`np.vstack([lo, hi])` を渡している）。
    新 API は `(lo, hi)` をそのまま受ける
- モジュール冒頭の**関数一覧コメントを更新する**（このリポジトリの慣習。
  `[公開API：カメラ操作]` の節に 2 本追加し、`reset_camera` の行を差し替える）
- 外部から「いまモード中か」を見られるようにプロパティを 1 つ追加する
  ```python
  @property
  def is_pick_mode_active(self) -> bool:
      return self._polygon_mode or self._center_pick_mode or self._identify_mode
  ```
  `main.py` から `scene._polygon_mode` のような private 属性を触らせないため。

### 5.3 `core/tree_store.py`

`loaded_bbox()` の直下に 1 本だけ追加する。

```python
def visible_bbox(self) -> tuple[np.ndarray, np.ndarray] | None:
    """eye が ON のロード済みプールの bbox 合成。npy は読まない（§11.4 と同じ原則）。"""
```

- `loaded_sources` のうち `view_state["source_visible"]` が真のもの、
  `loaded_trees` のうち `view_state["tree_visible"]` が真のものを `_combine_bboxes` に渡す
- **制限を明記する**: 目録の bbox はプール全体の範囲なので、Height Clip と
  ポリゴンクリップ（`clip_mask`）は反映されない。実際に描かれている点より枠がやや
  大きく出ることがある。これは npy を読まないための意図的な妥協である
- 冒頭の関数一覧コメント（67〜68 行目付近）に `TreeStore.visible_bbox` を追記

### 5.4 `ui/left_panel.py`

- シグナルを 2 本追加
  - `sig_view_preset = pyqtSignal(str)`（`"top"` / `"bottom"` / `"front"` / `"back"` / `"left"` / `"right"` / `"iso"`）
  - `sig_zoom_fit = pyqtSignal()`
- `_make_view_group` の先頭（Set Center の上）に
  - `QGridLayout` で 2 行 × 4 列のボタン。Top / Bottom / Front / Back / Left / Right / Iso / Fit
  - **アイコンのみ**（ラベルはツールチップに逃がす）。`assets/view-*.svg` を追加し、
    `_view_icon(name)`（`_load_svg_icon` のラッパ）で 20px の QIcon にする。
    ツールチップは `"Top — Top (−Z → 中心)"` のように名前＋軸を併記する
  - アイコンは等角の立方体（Tabler と同じ 24px・stroke 2・round）で、その向きから
    見える面を塗ったもの。**手前の面（Top / Front / Right）は不透明、奥の面
    （Bottom / Back / Left）は `fill-opacity="0.38"`** で塗り分ける。
    6 面はそれぞれ等角投影で別の平行四辺形に写るので、同じ立方体のまま
    6 方向を区別できる（§3 の表の面と 1 対 1 で対応）。
    Iso は 3 面を濃淡で塗った立方体、Fit は四隅のブラケット＋小さな立方体
  - `grid.setColumnStretch(col, 1)` で 4 列を等幅にする（パネル幅 220px、
    左右マージン 8px なので 1 列あたり約 48px）
  - 既存のボタンと同じく `setFocusPolicy(Qt.NoFocus)`（Space が奪われないように）
  - 幅を詰めるため `setMinimumWidth` は付けず、グリッドに任せる
- **有効・無効の管理はしない**（常時有効）。何も表示されていないときは
  `visible_bbox()` が None になり `main.py` 側で no-op になる。
  `set_height_clip_enabled` のような状態同期をもう 1 本増やさないための判断
- 冒頭の docstring（関数一覧・シグナル一覧）を更新

### 5.5 `main.py`

- 配線
  ```python
  self.panel.sig_view_preset.connect(self._on_view_preset)
  self.panel.sig_zoom_fit.connect(self._on_zoom_fit)
  ```
- 対象 bbox のヘルパー
  ```python
  def _fit_bbox(self):
      return (self.store.visible_bbox()
              or self.store.loaded_bbox()
              or self.store.project_bbox())
  ```
  （全部 eye OFF のときに何も起きないと壊れて見えるので、ロード済み → 全体の順に落とす）
- **モード中のガード**（重要）
  ```python
  if self.scene.is_pick_mode_active:
      return
  ```
  ポリゴン選択中にカメラが動くと、打った頂点の画面座標と点群の対応が崩れる。
  中心ピック・所属ピックも同様。押しても無視する（Esc で抜けてから使う）
- `_refresh_view_bounds` の `reset_camera` 呼び出しを `self.scene.zoom_to_fit(target)` に変更
  （`np.vstack` は不要になる）
- 冒頭の関数一覧コメントに `_on_view_preset` / `_on_zoom_fit` / `_fit_bbox` を追記

### 5.6 テスト

`core/` 以外は従来テスト対象外だが、§5.1 を純関数に切り出したのでここは書ける。

- `tests/test_tree_store.py` に追記
  - eye を 1 つ OFF にすると `visible_bbox()` が縮むこと
  - 全部 OFF で `None` になること
  - ロードしていないソースは含まれないこと
- `tests/test_camera_fit.py`（新規、numpy のみ）
  - `camera_basis` が正規直交で、`az=0, el=0` のとき `forward == (0,1,0)` であること
  - 立方体 bbox を各プリセットで fit したとき、8 隅すべてが視錐台に収まること
    （`r·up / (d*t) <= 1` と `r·right / (d*t*aspect) <= 1` を隅ごとに検算）
  - aspect を横長・縦長で変えたとき距離が期待どおり変わること
  - 退化 bbox（1 点 / 平面）で NaN・ZeroDivision が出ないこと

### 5.7 `CLAUDE.md`

「### Camera」節に、プリセットと Zoom to Fit の段落を追加する
（§2.1 の「distance が画角を決める」という事実と、`visible_bbox` の制限を必ず書く）。
`README.md` は v3 改修前の記述のままなので**触らない**（実装計画 v3 のフェーズ 3 で扱う）。

---

## 6. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| vispy の `camera.set_range()` を使う | シーン内の visual の bounds から計算するため、LOD 用の非表示 Markers・中心ギズモ・高さクリップのプレビュー平面まで枠に含んでしまう。目録の bbox のほうが速く、意味も明確 |
| 上面図のとき正射投影（`fov=0`）に切り替える | `_update_pan` が `tan(fov/2)` で割っているのでゼロ除算になり、`world_to_screen` / `screen_projection_matrix` の前提（W>0 による背面判定）も変わる。ポリゴン選択の当たり判定に波及するため、別案件として切る |
| 視点切替をアニメーションさせる | 既存の中心移動アニメ（`_on_center_anim_tick`）を azimuth / elevation / distance に拡張することになり、補間中の LOD 制御も増える。CloudCompare も即時 |
| ViewCube（画面隅の立方体ギズモ） | 当たり判定と描画で別案件の規模 |
| 3D ビュー上のオーバーレイツールバー | `_pick_label` と同じ手法で作れるが、`resizeEvent` での位置追従とマウスイベントの取り扱いが増える。左パネルで用は足りる |
| `visible_indices` から実座標の min/max を毎回取る | Height Clip やクリップまで正確に反映できるが、数百万点の min/max をボタンのたびに走らせることになる。目録 bbox で十分 |
| 選択個体へのズーム（Zoom to Selection） | 今回はスコープ外。入れるなら `meta.trees[tid].bbox` を `zoom_to_fit` に渡すだけなので、後から足せる |

---

## 7. 手動確認

1. プロジェクトを開き、ソースを 1 つロードする → Fit を押すと点群全体が画面に収まる
2. 縦長・横長にウィンドウをリサイズしてから Fit → どちらでもはみ出さない
3. Top / Bottom / Front / Back / Left / Right / Iso を順に押す
   → 向きが表 §3 のとおりで、押した直後も距離は変わらない（向きだけ変わる）
4. Top の直後に左ドラッグ → 真上から普通に回転して戻せる（±90 に貼り付かない）
5. Top の直後に右ドラッグ → パン量が画面の動きと一致する
6. Top の直後に Shift+左ドラッグ → 移動量が破綻しない（`scale_factor` 同期の確認）
7. 個体を 2 つロードし、片方の eye を OFF → Fit すると表示中の個体だけに寄る
8. すべて eye OFF → Fit してもクラッシュしない（ロード済み全体に落ちる）
9. 何もロードしていない状態で全ボタンを押す → 何も起きない（例外も出ない）
10. ポリゴン選択を開始し、頂点を 2 つ打った状態で Top / Fit を押す
    → **何も起きない**。Esc で抜けてから押せば効く
11. Set Center で回転中心を移した後に Fit → 中心が bbox 中心に戻る
12. 数百万点のソースで Fit を連打 → 描画が乱れない（LOD バッファに触れていないこと）

---

## 8. 将来の余地（今回はやらない）

- キーボードショートカット。既存の `MistApp.keyPressEvent` に表を足すだけで入る
  （例: `1`〜`6` で各面、`0` で Iso、`F` で Fit）。ただし右パネルの検索欄に
  フォーカスがあると数字キーが取られるので、`focusWidget()` が `QLineEdit` の
  ときは無視する分岐が要る
- Zoom to Selection（§6 の最終行）
- 正射投影トグル

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/view_preset_plan.md` に沿って
> ビュー切替プリセットと Zoom to Fit を実装してください。
>
> 1. `ui/camera_fit.py` を新規作成する（§5.1）。numpy だけを import すること。
>    `VIEW_PRESETS` / `camera_basis` / `fit_camera` を §2.3・§4 の式そのままに書く。
>    退化ケース（§4 の表）を関数内で処理すること。
> 2. `core/tree_store.py` に `visible_bbox()` を追加する（§5.3）。
>    既存メソッドは変更しない。冒頭の関数一覧コメントも更新する。
> 3. `ui/scene.py` に `set_view_preset` / `zoom_to_fit` / `is_pick_mode_active` を追加し、
>    `reset_camera` を削除する（§5.2）。`camera.scale_factor` の同期を忘れないこと。
> 4. `ui/left_panel.py` の View グループにボタン 8 個（7 プリセット＋Fit）を
>    2 行 × 4 列で追加し、`sig_view_preset` / `sig_zoom_fit` を出す（§5.4）。
> 5. `main.py` で 2 本を配線し、`_fit_bbox` とモードガードを入れ、
>    `_refresh_view_bounds` の呼び出しを新 API に合わせる（§5.5）。
> 6. テストを追加する（§5.6）。既存の 104 件は 1 件も書き換えないこと。
> 7. `CLAUDE.md` の「### Camera」節を更新する（§5.7）。`README.md` は触らない。
>
> 各ファイル冒頭の関数一覧コメント・シグナル一覧はこのリポジトリの慣習なので、
> 追加・削除したメソッドを必ず反映すること。
> 終わったら `pytest tests/ -q` を実行し、件数と結果を報告すること。
> コミットはしないこと。
