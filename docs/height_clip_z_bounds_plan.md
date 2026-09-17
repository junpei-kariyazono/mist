# Height Clip の Z スライダー範囲を「表示中の点群」の実測値に合わせる

Height Clip の Z min / Z max スライダーの**範囲（travel）**が、いまは
`TreeStore.loaded_bbox()`（＝目録 bbox・ロード済みプール全体の Z）に固定されており、
eye の ON/OFF や Hide／ポリゴンクリップでは更新されない。
XY はすでに実測に切り替わっているので（`visible_xy_bounds()`）、**Z も同じ絞り込みで実測する**。

`docs/height_clip_visible_extent_plan.md` §10 の「将来の余地 — XYZ 版（`visible_bounds`）」の実装。
あちらで確立した枠組みを**そのまま延長する**だけで、新しい概念は入れない。

- 対象: `core/tree_store.py` / `core/format_utils.py` / `main.py` / `tests/` / `CLAUDE.md`
- **`ui/left_panel.py` と `ui/scene.py` は変更なし。** Edit の状態遷移も板の描き方も触らない
- **データ構造・永続層は一切変わらない。** `view_state` にキーは足さない。`core/project_store.py` にも触らない
- `visible_indices` の意味も変わらない。**Edit を押した瞬間に描画結果が変わることは無い**（§1.3）

---

## 0. 症状と原因（3 行）

| | |
|---|---|
| 症状 | ソースを eye OFF にして個体 1 本だけ表示しても、Z スライダーの範囲は地面を含むソース全体の Z のまま。Edit に入った直後の板は点群のはるか上下に出る |
| 原因 | `MistApp._refresh_view_bounds`（`main.py:642`）が `store.loaded_bbox()` の Z を `panel.set_height_bounds()` に渡している。`loaded_bbox()` は**目録の bbox** なので eye も `clip_mask` も反映しない。さらにこの関数は**ロード/アンロード/インポート時にしか呼ばれない**（eye トグルでは呼ばない、`CLAUDE.md:1073`） |
| 方針 | XY と**まったく同じ絞り込み・同じタイミング**で Z も実測し、Edit に入る瞬間にスライダー範囲を張り替える |

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 範囲の取り方 | **ロード済みプールの `xyz` から実測**する。目録（`meta.*.bbox`）は使わない |
| 絞り込みに使うもの | **eye（`source_visible` / `tree_visible`）と `clip_mask`（Hide／ポリゴンクリップ）**。XY と同一 |
| `height_range` | **無視する**（§1.1。XY と同一の理由） |
| 取るタイミング | **Edit に入った瞬間の 1 回だけ**。eye トグル・ドラッグ中・Apply 直後には取り直さない（§1.2） |
| 適用中の範囲との関係 | スライダー範囲は「実測 Z」と「適用中の `height_range`」の**和（union）**。実測側だけに切らない（§1.3） |
| 表示中の点が 0 のとき | 現行どおり **Edit に入らない**（`visible_xy_bounds()` が `None` の既存経路に相乗り） |
| 置き場所 | `TreeStore.visible_xyz_bounds()` を新設。`visible_xy_bounds()` はその**先頭 4 要素を返す薄いラッパ**として残す |
| 既存 `visible_bbox()` / `loaded_bbox()` / `_fit_bbox()` | **すべて変更しない。** Zoom to Fit・ビュープリセットは従来どおり目録 bbox 経由 |
| `_refresh_view_bounds` | **クランプとグループ有効化の責任は据え置き**（§1.4）。`loaded_bbox()` の Z をベースラインとして渡す動作は変えない |
| キャッシュ | 既存の `_xy_cache` を `_xyz_cache` に改名し、6 要素を持たせる。`is` 判定のみ（不変条件 V） |
| Edit を抜けたあとの `_z_bounds` | **戻さない**（狭まったまま残す）。非 Edit 時のスライダーは無効なので見えない。次のロード/アンロード、または次の Edit で張り替わる（§4.3） |

### 1.1 `height_range` を無視する理由（XY と同一）

含めると **Apply のたびにスライダー範囲が縮んでいく自己参照**になる。しかも Z では
XY より致命的で、**一度狭めたら二度と広げられない**。

Z 帯 10〜15 m を Apply すると、`visible_indices` から帯の外の点が落ちる。その状態で
実測すると Z の実測値は 10〜15 m になり、スライダーの端がそこで止まる。すると
「もう少し下も見たい」と思っても**スライダーが 10 m より下に行けない**。
XY（板の大きさ）なら見づらいだけで済むが、Z では**操作の自由度そのものが失われる**。

`_visible_masks()` は `height_range` を見ないので、この不変性はすでに担保されている。
Z を足す際に `height_range` を持ち込まないことだけ守れば、**Apply / Reset を何回繰り返しても
スライダー範囲は変わらない**。

### 1.2 Edit 開始時の 1 回だけにする理由

- **eye トグルごとに実測すると重い。** `_redraw()` は eye 1 クリックで走る最短経路で、
  `visibility_toggle_perf_plan` がそこを削ってきた。500 万点の min/max を毎クリック挟むのは逆行
  （`_xyz_cache` が当たれば 0 だが、eye で `clip_mask` は変わらないので実際には当たる。
  それでも「描画の最短経路に点走査を足す」構造を作らない方がよい）
- **操作中に範囲が動くと、スライダーの握り位置と値の対応が変わる。** 板の大きさが変わる XY より
  体感的な違和感が大きい
- **クランプの再入を避けられる。** `_refresh_view_bounds` 相当の処理を `_redraw()` の出口に置くと、
  クランプ → `set_height_range()` → `_update_visible_indices()` → 再描画 という**循環の芽**ができる。
  Edit 開始時の 1 回に限れば、そこは描画パスの外なので循環し得ない

すでに XY で同じ決定をしており（`height_clip_visible_extent_plan` §1）、**タイミングを XY と揃えることで
「Edit を押した瞬間の 1 回」という 1 つのルールに収まる**。Z だけ別のタイミングにすると、
板の大きさと板の初期位置が別々の瞬間のデータに基づくことになり、説明できなくなる。

### 1.3 実測 Z と適用中の `height_range` の「和」を取る理由

実測 Z だけをスライダー範囲にすると、**適用中の値が範囲外に出て表現できなくなる**ケースがある。

例: Z 5〜25 m を Apply 済み → その後クラウンをポリゴン選択して Hide → 再び Edit。
Hide で上が消えているので実測 Z は 5〜12 m。ここでスライダー範囲を 5〜12 にすると、
`set_height_bounds(5, 12, current=(5, 25))` は現在値 25 を範囲外として飲み込んでしまい、
Cancel の戻し先（`_applied_range`）と `TreeStore.view_state["height_range"]` がずれる。
その状態で Apply を押すと、ユーザーが何も動かしていないのに **5〜12 が書き込まれる**（意図しない絞り込み）。

これを避ける方法は 2 つある。

| 方法 | 評価 |
|---|---|
| Edit 開始時に `clamp_height_range` を通し、変わったら `store.set_height_range()` ＋ `_redraw()` | **却下。** Edit ボタンを押しただけで描画が変わる（見た目は同じでも `visible_indices` が動く）。Edit は「見るモードに入る」操作であって、データを触る操作ではない。`_redraw()` を呼ぶ経路が 1 本増えるのも避けたい |
| スライダー範囲を実測 Z ∪ 適用中の範囲に広げる | **採用。** store を一切触らない。適用中の値は常に表現可能。「適用中の帯には必ず戻せる」が保証される |

適用中が `None`（フィルタ未適用）のときは和を取る相手が無いので、**スライダー範囲＝実測 Z そのもの**になる。
これが今回いちばん効く普段の使い方である。

### 1.4 `_refresh_view_bounds` を据え置く理由

`_refresh_view_bounds` は「ロード状態が変わったときに、高さクリップを**成立させ直す**」役で、
スライダーの見た目より**クランプとグループ有効化**が本業である。

- 全アンロードで `set_height_range(None)` ＋ `set_height_clip_enabled(False)`
- ロードが変わったら `clamp_height_range(current, loaded の Z)` で適用中の帯を物理的に可能な範囲へ収める

ここを実測に置き換えると、**全部 eye OFF でも成立する必要がある**ためフォールバックが要り、
`_fit_bbox()` と同じ 3 段構えを Z でも書くことになる（`height_clip_visible_extent_plan` §8 で
`visible_bbox()` を実測化する案を却下したのと同じ理由）。
クランプの土台は「ロードされている点が物理的に取り得る Z」であるべきで、
**そこに eye や Hide を混ぜるのは意味が違う**（eye OFF は点を消していない）。

したがって役割を 2 段に分ける:

| 層 | 誰が | 何を | いつ |
|---|---|---|---|
| ベースライン（クランプの土台） | `_refresh_view_bounds` → `loaded_bbox()` の Z | 適用中の帯を物理的に可能な範囲へクランプ、グループの有効/無効 | ロード/アンロード/インポート/プロジェクト開閉 |
| 操作レンジ（スライダーの travel） | `_on_height_edit_toggled(True)` → `visible_xyz_bounds()` の Z ∪ 適用中 | スライダーの端と初期値 | Edit に入る瞬間 |

非 Edit 時のスライダーは無効なので、ベースラインのまま見えていても実害は無い。
**操作できる瞬間だけ、実測に張り替える。**

---

## 2. 現状の整理

### 2.1 経路

```
（ロード/アンロード/インポート）
  └─ MistApp._refresh_view_bounds                      (main.py:642)
       ├─ store.loaded_bbox()                          (tree_store.py:474)  ← 目録bbox
       ├─ clamp_height_range(current, (z_lo, z_hi))    (format_utils.py)
       └─ panel.set_height_bounds(z_lo, z_hi, new)     (left_panel.py:528)  ← ここで範囲が決まる

（Editボタン）
  └─ LeftPanel._begin_height_edit                      (left_panel.py:464)
       ├─ sig_height_edit_toggled(True)
       │    └─ MistApp._on_height_edit_toggled         (main.py:1574)
       │         └─ store.visible_xy_bounds()          ← XYだけ実測している
       └─ sig_height_range_preview(現在のスライダー値)  ← Zは古い範囲のまま
```

XY は `_on_height_edit_toggled` で実測に切り替わったが、**Z はいまも `_refresh_view_bounds` の
目録 bbox のまま**である。この非対称が症状そのもの。

### 2.2 `loaded_bbox()` が返しているもの

```python
def loaded_bbox(self):
    bboxes = [self.meta.sources[sid].bbox for sid in self.loaded_sources if sid in self.meta.sources]
    bboxes += [self.meta.trees[tid].bbox for tid in self.loaded_trees if tid in self.meta.trees]
    return _combine_bboxes(bboxes)
```

- eye を**まったく**見ない（`visible_bbox()` より粗い）
- `clip_mask` を見ない
- プール単位の bbox なので、ソースがロードされていればその Z はソース全体（地面〜最高木）

実際の作業では「素のソースを載せたまま個体を切り出す」ので、
**ソースが 1 本ロードされている限り Z 範囲は常にソース全体**になる。
ユーザーが「更新されない」と感じているのはこれが理由。

### 2.3 足りない材料は無い

`_visible_masks()`（`tree_store.py:799`）と `_pool_xy_bounds()`（`:820`）がすでに
「eye ＋ `clip_mask` で絞ったプールの `xyz` を実測する」骨格を持っている。
`_pool_xy_bounds` は `pts[:, 0]` と `pts[:, 1]` しか見ていないので、
**`pts[:, 2]` を足すだけ**で Z が出る。ゲート（`mask.all()` でコピーを避ける）も
キャッシュ（`_xy_cache`）もそのまま使える。

---

## 3. `core/tree_store.py` の変更

### 3.1 キャッシュの改名（`_xy_cache` → `_xyz_cache`）

保持する値が 4 要素から 6 要素になるので名前を合わせる。機械的な置換で、**振る舞いは変わらない**。

| 場所 | 行 | 変更 |
|---|---|---|
| `__init__` | `tree_store.py:325-328` | コメントと属性名を `_xyz_cache` に。値の説明を `(xyz, mask, bounds6)` に |
| `unload_source` | `:687` | `self._xyz_cache.pop((POOL_SOURCE, source_id), None)` |
| `unload_tree` | `:724` | `self._xyz_cache.pop((POOL_TREE, tree_id), None)` |
| `unassign_tree` 系 | `:1092` | `self._xyz_cache.pop((POOL_TREE, tree_id), None)` |
| 冒頭の一覧 | `:122` | `TreeStore._xyz_cache ：　visible_xyz_boundsの実測結果のキャッシュ（`is`判定）` |

**`pop` の 3 か所を漏らさないこと。** 漏らすとアンロード→再ロードで古い範囲が生き残る
（§6 の「アンロード後」ケースで検出する）。

### 3.2 `_pool_xy_bounds` → `_pool_xyz_bounds`

```python
def _pool_xyz_bounds(self, key: PoolKey, mask: np.ndarray
                     ) -> tuple[float, float, float, float, float, float] | None:
    """プール1つ分の実測XYZ範囲 (x_min, x_max, y_min, y_max, z_min, z_max)。残る点が0ならNone。

    `_xyz_cache` が `is` 判定で当たる。不変条件V（配列は差し替える、in-placeで書き換えない）
    の上に乗っているので、clip_mask/xyzが差し替われば自動的に外れる。

    min/maxは `axis=0` で3列まとめて取る。列ごとに6回reduceするより配列を1往復で済む
    （C-contiguousな(N,3)前提、docs/height_clip_z_bounds_plan.md §3.4）。
    """
    xyz = self.pool_xyz(key)
    c = self._xyz_cache.get(key)
    if c is not None and c[0] is xyz and c[1] is mask:
        return c[2]

    pts = xyz if mask.all() else xyz[mask]  # クリップ無しならgatherコピーを作らない
    if len(pts) == 0:
        bounds = None
    else:
        lo = pts.min(axis=0)
        hi = pts.max(axis=0)
        bounds = (float(lo[0]), float(hi[0]),
                  float(lo[1]), float(hi[1]),
                  float(lo[2]), float(hi[2]))
    self._xyz_cache[key] = (xyz, mask, bounds)
    return bounds
```

`mask.all()` のゲートは**そのまま残す**。500 万点のソースで `xyz[mask]` は 120 MB の一時配列になる
（`height_clip_visible_extent_plan` §3.3）。

### 3.3 `visible_xyz_bounds()` 新設と `visible_xy_bounds()` のラッパ化

```python
def visible_xyz_bounds(self) -> tuple[float, float, float, float, float, float] | None:
    """いま描かれている点の**実測**XYZ範囲 (x_min, x_max, y_min, y_max, z_min, z_max)。無ければNone。

    visible_bbox() と違い、目録のbboxではなく**ロード済みプールのxyzそのもの**から測る。
    ロード済みプールはメモリ上にあるのでnpyは読まない（§11.4の原則は保たれる）。

    絞り込みは eye（source_visible / tree_visible）と clip_mask（Hide・ポリゴンクリップ）まで。
    **height_range は意図的に無視する**（docs/height_clip_z_bounds_plan.md §1.1）:
    含めるとApplyのたびに範囲が縮む自己参照になり、Zでは「一度狭めたら広げられない」
    という操作不能に直結する。

    用途はHeight Clipのプレビュー平面（XY）とZスライダーの範囲（Z）。
    カメラのFitには visible_bbox() を使うこと（あちらは未ロードへのフォールバックが要る）。
    """
    x_min = y_min = z_min = np.inf
    x_max = y_max = z_max = -np.inf
    found = False
    for key, mask in self._visible_masks():
        b = self._pool_xyz_bounds(key, mask)
        if b is None:
            continue
        found = True
        x_min = min(x_min, b[0]); x_max = max(x_max, b[1])
        y_min = min(y_min, b[2]); y_max = max(y_max, b[3])
        z_min = min(z_min, b[4]); z_max = max(z_max, b[5])
    return (x_min, x_max, y_min, y_max, z_min, z_max) if found else None


def visible_xy_bounds(self) -> tuple[float, float, float, float] | None:
    """visible_xyz_bounds() のXYだけ。プレビュー平面の形を決めるのに使う。

    Zも同時に欲しい呼び出し側は visible_xyz_bounds() を直接使うこと
    （_xyz_cacheが当たるので二度呼んでも実測は1回だが、意図が読めない）。
    """
    b = self.visible_xyz_bounds()
    return None if b is None else b[:4]
```

`visible_xy_bounds()` を残すのは、既存テストと「XY だけ欲しい」という意図の表明のため。
**`main.py` からは `visible_xyz_bounds()` を直接呼ぶ**（§5）。

### 3.4 コスト

Edit ボタンを押した瞬間の 1 回だけ、ロード済みかつ eye ON の点数ぶん `min(axis=0)` / `max(axis=0)`。
`axis=0` の 2 回は列別 6 回の reduce より配列走査が少なく、**XY 版（列別 4 回）より速くなる可能性がある**。
500 万点でおよそ数十 ms。クリップ無しならコピーも発生しない。キャッシュが当たれば 0。
ドラッグ中（`sig_height_range_preview`）はここを通らない。

### 3.5 冒頭の関数一覧（`tree_store.py:75-76`）

```
TreeStore.visible_xyz_bounds：　表示中の点の実測XYZ範囲（Height Clipのプレビュー平面とZスライダー
                          範囲用、npyは読まない）。visible_bboxと違い目録bboxではなくxyzを実測する
TreeStore.visible_xy_bounds：　visible_xyz_boundsのXYだけを返す薄いラッパ
```

---

## 4. `core/format_utils.py` の変更

スライダー範囲を決める小さなロジックを純粋関数として置く。
`clamp_height_range` / `square_xy_extent` と同じ置き場所で、`tests/` からユニットテストできる。

```python
def height_slider_bounds(
    measured: tuple[float, float],
    applied: tuple[float, float] | None,
    min_span: float = 1e-6,
) -> tuple[float, float]:
    """Height ClipのZスライダーの範囲を決める（docs/height_clip_z_bounds_plan.md §1.3）。

    measured : 表示中の点の実測Z範囲 (z_min, z_max)
    applied  : いまTreeStoreに適用されているheight_range。Noneならフィルタ未適用

    適用中の帯を**必ず含む**ように和を取る。実測側だけに切ると、Hideで上が消えた状態で
    Editに入ったときに適用中の値がスライダーで表現できず、ユーザーが何も動かしていないのに
    Applyが範囲を狭めてしまう。

    退化（1点だけ／完全に水平な断面）に備え、幅の下限を入れる。幅0のQSliderは
    setRange(lo, lo) で握りが動かず、Editに入っても何もできない状態になる。
    """
    z_lo, z_hi = measured
    if applied is not None:
        z_lo = min(z_lo, applied[0])
        z_hi = max(z_hi, applied[1])
    if z_hi - z_lo < min_span:
        z_hi = z_lo + min_span
    return z_lo, z_hi
```

`min_span` を `square_xy_extent` の `1e-6` と揃えてあるが、`HEIGHT_SLIDER_SCALE = 100` で
整数化されるため、実際には `setRange(lo, lo)` と同じ 1 目盛り未満になる。
**幅 0 を作らないことが目的**で、使える幅を確保する意図は無い（§9-7 で見え方を確認する）。

冒頭の関数一覧に 1 行追記:

```
height_slider_bounds：　Zスライダーの範囲を実測Zと適用中height_rangeの和から決める（高さクリップ用）
```

---

## 5. `main.py` の変更（1 メソッドのみ）

`_on_height_edit_toggled`（`main.py:1574`）だけを書き換える。**接続もシグナルも増えない。**

```python
def _on_height_edit_toggled(self, active: bool):
    """Height Clip の Edit モード開始/終了（docs/height_clip_edit_plan.md §3.2）。

    開始時に**実際に描かれている点**のXYZ範囲をここで1度だけ確定する
    （docs/height_clip_z_bounds_plan.md）。XYはプレビュー平面の大きさ、ZはZスライダーの
    範囲になる。`_fit_bbox()`/`visible_bbox()`/`loaded_bbox()`（目録bbox）を使わないのは、
    ソースが1本でもロード済みだと板がソース全体に広がり、Zスライダーも地面を含む
    ソース全体のZになってしまうため。`height_range` を測定に含めないのは、含めると
    Applyのたびに範囲が縮む自己参照になるため（§1.1）。

    ドラッグ中・eyeトグル時に取り直さないのは、操作中に板や握りの対応が変わると
    「暴れる」ように見えるのと、`_redraw()` の最短経路に点走査を足さないため（§1.2）。
    """
    if not active:
        self._clip_xy_bounds = None
        self.scene.hide_height_clip_preview()
        return

    b = self.store.visible_xyz_bounds()   # eye + clip_mask 実測。height_rangeは無視（§1.1）
    if b is None:
        self.panel.cancel_height_edit()   # 表示中0点ならEditに入らない（フォールバックしない）
        self.panel.set_status("表示中の点群がありません")
        return

    self._clip_xy_bounds = b[:4]

    # Zスライダーの範囲を実測へ張り替える。適用中の帯は必ず含める（§1.3）。
    # store は触らない（Editを押しただけで描画が変わらないようにする）。
    applied = self.store.view_state["height_range"]
    z_lo, z_hi = height_slider_bounds((b[4], b[5]), applied)
    self.panel.set_height_bounds(z_lo, z_hi, applied)
```

### 5.1 import の追加（`main.py:123`）

```python
from core.format_utils import clamp_height_range, height_slider_bounds
```

### 5.2 なぜ `set_height_bounds` を呼ぶ順序がこれで正しいのか

`LeftPanel._begin_height_edit`（`left_panel.py:464`）は

```python
self._height_edit = True
self._apply_height_edit_state()
self.sig_height_edit_toggled.emit(True)      # ← ここで上記スロットが同期実行される
if self._height_edit:
    self.sig_height_range_preview.emit(      # ← 張り替え後のスライダー値で板が出る
        self._slider_z_min.value() / HEIGHT_SLIDER_SCALE,
        self._slider_z_max.value() / HEIGHT_SLIDER_SCALE,
    )
```

という順序になっている。`sig_height_edit_toggled(True)` が**先**なので、
スロット内で `set_height_bounds()` を呼べば、その直後の初回プレビューは
**張り替え済みの値**で発火する。`set_height_bounds` は内部で `blockSignals` しているため、
`setValue` 由来の余計な preview は飛ばない。**`left_panel.py` に手を入れる必要は無い。**

### 5.3 `_applied_range` の整合

`set_height_bounds(z_lo, z_hi, applied)` の第 3 引数はそのまま `_applied_range` に入る
（`left_panel.py:528`）。ここに渡すのは `store.view_state["height_range"]` **そのもの**なので、
Cancel の戻し先は常に「いま実際に適用されている帯」と一致する。
§1.3 で和を取っているおかげで、この値は必ずスライダー範囲の内側にある。

### 5.4 冒頭の関数一覧（`main.py:84` 付近）

`MistApp._on_height_edit_toggled` の説明を
`高さクリップEditモードの開始/終了（表示中点群の実測XYZから板の範囲とZスライダー範囲を確定）`
に更新する。

---

## 6. ファイル別の変更まとめ

| ファイル | 変更 |
|---|---|
| `core/tree_store.py` | `_xy_cache` → `_xyz_cache`（`__init__` ＋ `pop` 3 か所）。`_pool_xy_bounds` → `_pool_xyz_bounds`（`axis=0` で 6 要素）。`visible_xyz_bounds()` 新設、`visible_xy_bounds()` をラッパ化。冒頭の関数一覧・内部キャッシュ説明を更新 |
| `core/format_utils.py` | `height_slider_bounds(measured, applied, min_span=1e-6)` を新設。冒頭の関数一覧に 1 行 |
| `main.py` | `_on_height_edit_toggled` を §5 のとおり書き換え。`height_slider_bounds` を import。冒頭の関数一覧を更新 |
| `ui/left_panel.py` | **変更なし**（§5.2） |
| `ui/scene.py` | **変更なし** |
| `core/project_store.py` | **変更なし** |
| `tests/test_tree_store.py` | `visible_xyz_bounds` のケースを追加（§7.1） |
| `tests/test_format_utils.py` | `height_slider_bounds` のケースを追加（§7.2） |
| `CLAUDE.md` | `### Height clip` を更新（§8） |

`_refresh_view_bounds` / `_fit_bbox` / `visible_bbox` / `loaded_bbox` / `clamp_height_range` は
**1 文字も変えない。**

---

## 7. テスト

### 7.1 `tests/test_tree_store.py`

`visible_xyz_bounds` は GUI 非依存。既存の `visible_xy_bounds` のテストが使っている
プール構築のヘルパ／フィクスチャに合わせる。

| ケース | 手順 | 期待 |
|---|---|---|
| 基本 | 1 プールをロード、全点表示 | 6 要素がプールの実測 XYZ と一致 |
| XY ラッパの同値 | 同じ状態で両方呼ぶ | `visible_xy_bounds() == visible_xyz_bounds()[:4]` |
| eye OFF を除外 | 2 プールをロードし片方を `set_source_visible(False)` | 残った側の XYZ だけ。**特に Z が縮む**こと |
| clip_mask を反映（Z） | `apply_clip` で**Z の上半分**を落とす | `z_max` が落ちた点を含まない（目録 bbox より小さい） |
| **`height_range` を無視** | `set_height_range((lo, hi))` の前後で 2 回呼ぶ | **6 要素すべて同じ**（§1.1 の肝。ここが落ちたら実装が間違い） |
| Apply の反復で不変 | `set_height_range` を 3 回、帯を狭めながら呼ぶ | 毎回同じ値 |
| 全 eye OFF | 全プールを非表示 | `None` |
| 空プール | `clip_mask` が全 False のプールのみ | `None`（`inf` が漏れない） |
| 未ロード | 何もロードしていない | `None` |
| 複数プールの合成 | Z 範囲が重ならない 2 プールを両方表示 | `z_min` は下のプール、`z_max` は上のプールから来る |
| キャッシュ | 2 回連続で呼ぶ | 同じ値。`apply_clip` を挟むと更新される |
| アンロード後 | ロード → 呼ぶ → アンロード → 再ロード → 呼ぶ | 再ロード後の値が正しい（`_xyz_cache` の `pop` 漏れ検出、3 か所ぶん） |

`visible_bbox()` / `loaded_bbox()` の既存テストが**変わっていない**ことも確認する
（Zoom to Fit とクランプを巻き込んでいないことの担保）。

### 7.2 `tests/test_format_utils.py`

| ケース | 入力 | 期待 |
|---|---|---|
| 未適用 | `measured=(2, 30)`, `applied=None` | `(2, 30)`（実測そのまま） |
| 適用中が内側 | `(2, 30)`, `(10, 20)` | `(2, 30)`（広げる必要なし） |
| 適用中が上にはみ出す | `(5, 12)`, `(5, 25)` | `(5, 25)`（§1.3 の Hide シナリオ） |
| 適用中が下にはみ出す | `(5, 12)`, `(1, 10)` | `(1, 12)` |
| 適用中が両側にはみ出す | `(5, 12)`, `(0, 40)` | `(0, 40)` |
| 退化（水平断面） | `(7.5, 7.5)`, `None` | `z_hi > z_lo`（幅 0 を作らない）、`z_lo == 7.5` |
| 退化＋適用中 | `(7.5, 7.5)`, `(7.5, 7.5)` | `z_hi > z_lo` |
| 負の標高 | `(-3, -1)`, `None` | `(-3, -1)` |

UI の状態遷移（Edit/Cancel/Apply とスライダー範囲の張り替え）は Qt 依存のため
既存方針どおりユニットテストは書かず、§9 の手動確認で担保する。

---

## 8. `CLAUDE.md` の更新

`### Height clip`（`CLAUDE.md:1076`）の該当箇所を書き換える。要点:

1. `MistApp._on_height_edit_toggled(True)` が `store.visible_xyz_bounds()` を **1 回**呼び、
   **XY を `_clip_xy_bounds`（板の大きさ）、Z を `panel.set_height_bounds()`（スライダー範囲）**に
   使うこと。呼び出しは 1 回で、XY と Z は同じ瞬間の同じ実測に基づく
2. スライダー範囲は `core.format_utils.height_slider_bounds(measured_z, applied)` で
   **実測 Z と適用中 `height_range` の和**になること。適用中の帯が必ず表現可能である理由（§1.3）
3. **`_on_height_edit_toggled` は `store` を触らない**こと（Edit を押しただけで
   `visible_indices` は変わらない）。クランプは引き続き `_refresh_view_bounds` の仕事
4. **範囲を決める系統が 3 つに増え、混同してはいけない**こと:
   - `loaded_bbox()` → `_refresh_view_bounds` → **クランプの土台とグループ有効化**。
     ロード/アンロード/インポート時のみ。eye を見ない
   - `visible_bbox()` / `_fit_bbox()` → **Zoom to Fit とビュープリセット**。目録 bbox、未ロードへのフォールバックあり
   - `visible_xyz_bounds()` → **Height Clip の板の XY とスライダーの Z**。実測、eye ＋ `clip_mask` のみ、
     `height_range` を無視、フォールバック無し
5. 既存記述の修正: 「The slider **range** (`_z_bounds`) still tracks `TreeStore.loaded_bbox()`」
   （`CLAUDE.md:1147` 付近）を「ベースラインは `loaded_bbox()` のままだが、**Edit に入る瞬間に
   実測 Z へ張り替わる**」に改める。「never on an eye toggle」は**そのまま正しい**
   （eye では張り替えず、次に Edit を押した時に反映される）ので残す
6. `CLAUDE.md:1073` の「It does not call `_refresh_view_bounds` — the height-clip Z range is
   deliberately **not** recomputed on an eye toggle」に、
   「ただし次に Edit に入った時点で実測 Z へ張り替わる」を 1 文添える
7. `Reset` が `set_height_bounds(*self._z_bounds)` でスライダーを全開に戻す先が、
   Edit 中は**実測 Z（の和）**であること
8. `_xy_cache` → `_xyz_cache`、`visible_xy_bounds` → `visible_xyz_bounds` の名前の更新
   （`CLAUDE.md:846` 付近の TreeStore API の記述も）

---

## 9. 手動確認

1. **退行が無いこと** — ソースを 1 本だけロード（全点表示）→ Edit。
   スライダー範囲・板の大きさがこれまでと同じ。Z min/Z max のラベルがソースの Z 範囲を指す
2. **★ソースを隠して個体だけ表示** — ソースを eye OFF、個体を 1 本だけ eye ON → Edit。
   **Z min / Z max がその個体の足元〜梢になる**（地面の標高から始まらない）。
   板も個体を挟む位置に出る。スライダーの全ストロークが 1 本の木に使える
3. **★Hide したあと** — クラウンをポリゴン選択 → Hide → Edit。
   **`Z max` が残っている点の高さまで下がる**
4. **★Apply の反復で縮まない** — Edit → 帯を狭めて Apply → 再度 Edit。
   **スライダー範囲が Apply 前と変わらない**（§1.1）。3 回繰り返しても変わらない。
   Apply 後に「もっと下も見たい」とスライダーを下げられる
5. **★適用中の帯がはみ出すケース** — Z 5〜25 を Apply → クラウンを Hide（実測 Z は 5〜12 になる）
   → Edit。**スライダーの上端が 25 まであり、握りが 25 の位置にある**。
   何も動かさずに Apply しても、適用中の帯が勝手に狭まらない（§1.3）
6. **Cancel の戻り先** — 上の状態から大きく動かして Cancel。
   握りが 25 に戻り、点群の見え方は変わらない
7. **水平な断面** — 高さクリップで極端に薄い帯を Apply → その帯だけ残った状態にして
   （※ Hide で薄い層だけ残す方が確実）→ Edit。**握りが動かないだけで、落ちたり例外が出たりしない**（§4）
8. **Edit 中の eye トグル** — Edit 中に eye を切り替えても**スライダー範囲も板も変わらない**（§1.2）。
   Cancel → もう一度 Edit で反映される
9. **eye トグルの軽さ** — 500 万点で eye を連打しても、これまでと同じ速さ
   （`_redraw()` に点走査が入っていないことの体感確認）
10. **Edit を押した瞬間に描画が変わらない** — 高さクリップ適用中に Edit を押す。
    **点群の見え方が 1 点も変わらない**（`store` を触っていないことの確認）
11. **全 eye OFF** — すべて非表示にして Edit。板は出ず、
    ステータスに「表示中の点群がありません」、ボタンは `Edit` のまま
12. **Reset** — Edit → Reset。クリップが解除され、スライダーが**実測 Z の全開**に戻る
13. **ロード/アンロードの整合** — Z 範囲の狭い個体だけを残して他をアンロード →
    クランプが効いて適用中の帯が収まる（`_refresh_view_bounds` の退行が無い）→ Edit → Cancel。
    握りが「クランプ後の適用値」に戻る
14. **アンロード → 再ロード** — 個体をアンロード → 再ロード → Edit。
    スライダー範囲が古い値にならない（`_xyz_cache` の `pop` 3 か所の確認）
15. **Zoom to Fit / ビュープリセットの退行が無い** — 全 eye OFF でも従来どおり
    ロード済み／プロジェクト全体に寄る
16. **Edit の出口** — Apply / Cancel / Esc / Close Project / 全アンロードで板が残らない
    （`height_clip_edit_plan` の不変条件が壊れていないこと）
17. **重い点群** — 500 万点規模で Edit を押したときに引っかかりを感じない。
    ドラッグ中の板の追従も従来どおり滑らか

---

## 10. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `loaded_bbox()` を実測に置き換える | クランプの土台とグループ有効化を道連れにする。あちらは「全部 eye OFF でも成立する」必要があり `_fit_bbox` と同じフォールバック段が要る。そもそも eye OFF は点を消していないので、クランプの土台に eye を混ぜるのは意味が違う（§1.4） |
| `_refresh_view_bounds` を eye トグルからも呼ぶ | `_redraw()` の最短経路に点走査とクランプが入る。クランプ → `set_height_range` → `_update_visible_indices` → 再描画の循環の芽ができる（§1.2）。`visibility_toggle_perf_plan` の積み上げに逆行する |
| `_redraw()` の出口で Z 範囲を張り替える | 同上。加えて「Edit 中に握りの意味が変わる」体感の問題が残る |
| スライダー範囲を実測 Z **だけ**にする（和を取らない） | 適用中の帯がはみ出すと表現できず、ユーザーが何も動かしていないのに Apply が範囲を狭める（§1.3） |
| Edit 開始時に `clamp_height_range` を通して `set_height_range` する | Edit ボタンを押しただけで `visible_indices` が動く。Edit は「見るモードに入る」操作であるべき（§1.3 の表） |
| `height_range` も測定に含める | Apply のたびに縮む自己参照。Z では一度狭めたら広げられず操作不能になる（§1.1） |
| `visible_xy_bounds()` を消して `visible_xyz_bounds()` 一本にする | 既存テストと呼び出し意図（XY だけ欲しい）が読めなくなる。4 要素のスライスを返すだけのラッパは安い |
| `visible_bounds()` という名前で `(min_xyz, max_xyz)` の ndarray 2 本を返す（`visible_bbox` と同じ形） | `visible_bbox` と紛らわしく、用途の違う 2 系統を混同させる。素の float タプルなら `float()` 変換も分解も要らない（`height_clip_visible_extent_plan` §4 と同じ判断） |
| Z も `_clip_z_bounds` として `MistApp` に持つ | スライダー範囲は `LeftPanel._z_bounds` がすでに持っている。二重に持つと同期の責任が増える |
| 点を間引いて高速化（`mask[::100]`） | 範囲は外れ値で決まる。間引くとスライダーの端が実際の梢に届かず、最上部の点をクリップで消せなくなる |
| Z 範囲に余白（XY の `margin 1.2` 相当）を足す | スライダーの端は「そこに点がある」ことを意味すべき。余白を足すと最大まで上げても点が残り、「上端まで上げたのに全部消えない」という別の混乱になる |
| Edit 中に eye が変わったら取り直す | 今回はやらない（§11） |

---

## 11. 将来の余地（今回はやらない）

- **Edit 中の追従** — `_redraw()` の出口で `visible_xyz_bounds()` を取り直し、
  板と**スライダー範囲**を張り替える。`_xyz_cache` があるのでコストは低いが、
  「操作中に握りの意味が変わる」体感を先に確かめたい。§9-8 の感触を見て判断する
- **Zoom to Fit の精密化** — `_fit_bbox()` の第一候補を `visible_xyz_bounds()` にして
  「見えているものにぴったり寄る Fit」にする。フォールバック段は残したまま 1 段増やす形
- **スライダーに点数ヒストグラムを重ねる** — Z 方向の点数分布を細い棒で背景に描く。
  実測範囲になった以上、どこに点が集まっているかが分かると帯を決めやすい
- **`Z min` / `Z max` を地面からの相対高さで表示する** — いまは絶対標高。
  実測の `z_min` を 0 とした相対表示に切り替えるトグル
- **板に Z 値のラベルを重ねる** — `scene.show_pick_label` と同じ QLabel 方式が流用できる

---

## 12. 実装プロンプト

> `docs/height_clip_z_bounds_plan.md` に従って、Height Clip の Z スライダーの範囲を
> 「実際に描かれている点」の実測値に変えてください。
>
> 1. `core/tree_store.py`:
>    - `_xy_cache` を `_xyz_cache` に改名する（`__init__` と `unload_source` / `unload_tree` /
>      `unassign_tree` 系の `pop` **3 か所**すべて。漏らすとアンロード後に古い範囲が残る）
>    - `_pool_xy_bounds` を `_pool_xyz_bounds` にし、`pts.min(axis=0)` / `pts.max(axis=0)` で
>      6 要素 `(x_min, x_max, y_min, y_max, z_min, z_max)` を返す。
>      `mask.all()` のゲートは**残す**（§3.2）
>    - `visible_xyz_bounds()` を新設し、`visible_xy_bounds()` はその `[:4]` を返すラッパにする（§3.3）
>    - **`visible_bbox()` / `loaded_bbox()` / `_visible_masks()` は変更しないこと**
> 2. `core/format_utils.py` に `height_slider_bounds(measured, applied, min_span=1e-6)` を
>    追加する（§4）。実測 Z と適用中 `height_range` の**和**を取り、幅 0 を作らない
> 3. `main.py` の `_on_height_edit_toggled` を §5 のとおり書き換える。
>    `visible_xyz_bounds()` を 1 回呼び、`[:4]` を `_clip_xy_bounds` へ、
>    Z を `height_slider_bounds` 経由で `panel.set_height_bounds(z_lo, z_hi, applied)` へ渡す。
>    `applied` は `self.store.view_state["height_range"]` **そのまま**。
>    **`store.set_height_range()` も `_redraw()` も呼ばないこと**（Edit を押しただけで
>    描画が変わってはいけない）。`height_slider_bounds` を import する。
>    **`_refresh_view_bounds()` と `_fit_bbox()` は変更しないこと**
> 4. `ui/left_panel.py` と `ui/scene.py` は触らない（§5.2）
> 5. `tests/` に §7.1 / §7.2 のケースを追加し、`pytest` を通す。
>    必須は次の 3 つ:
>    - `height_range` を適用しても `visible_xyz_bounds()` の 6 要素が変わらない
>    - `visible_xy_bounds() == visible_xyz_bounds()[:4]`
>    - `height_slider_bounds((5, 12), (5, 25)) == (5, 25)`
> 6. 各ファイル冒頭の関数一覧コメントと `CLAUDE.md` の `### Height clip` を更新する（§6, §8）。
>    特に「範囲を決める系統が 3 つあり混同してはいけない」（§8-4）を明記する
>
> **守ること**:
> - `height_range` を範囲の測定に含めない（§1.1）。Apply のたびにスライダー範囲が縮むのは不具合
> - スライダー範囲は適用中の `height_range` を必ず含む（§1.3）
> - `_on_height_edit_toggled` は `store` を変更しない（§1.3 の表）
> - 範囲を取るのは Edit に入る瞬間の 1 回だけ。`_redraw()` / eye トグルに点走査を足さない（§1.2）
> - `_xyz_cache` は `is` 判定のみ。`clip_mask` / `xyz` を in-place で書き換えない（不変条件 V）
> - `height_clip_edit_plan` の不変条件「板が出ている ⇔ `LeftPanel._height_edit is True`」を壊さない
