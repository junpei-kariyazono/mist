# Height Clip プレビュー平面を「表示中の点群」の実測範囲に合わせる

Height Clip の Edit モードで出る上下 2 枚のプレビュー平面が、いまは**ロード済みプール全体**に
広がってしまう。これを「実際に画面に描かれている点」の XY 範囲まで縮める。

`docs/height_clip_edit_plan.md` の続き。あちらで作った Edit モードの枠組み
（不変条件「板が出ている ⇔ `_height_edit is True`」、`square_xy_extent`、単位 Plane ＋ `STTransform`）は
**そのまま維持する**。変えるのは「`_clip_xy_bounds` に何を入れるか」だけ。

- 対象: `core/tree_store.py`（主）/ `main.py`（1 か所）/ `tests/` / `CLAUDE.md`
- **`ui/scene.py` と `ui/left_panel.py` は変更なし。** 板の描き方も Edit の状態遷移も触らない
- **データ構造・永続層は一切変わらない。** `view_state` にキーは足さない。`core/project_store.py` にも触らない
- `visible_indices` の意味も変わらない。描画結果は 1 点も変わらない

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 範囲の取り方 | **ロード済みプールの `xyz` から実測**する。目録（`meta.*.bbox`）は使わない |
| 絞り込みに使うもの | **eye（`source_visible` / `tree_visible`）と `clip_mask`（Hide／ポリゴンクリップ）** |
| `height_range` | **無視する**（適用中の高さクリップは XY 範囲の計算に含めない） |
| 取るタイミング | **Edit に入った瞬間の 1 回だけ**（`height_clip_edit_plan` §1 の決定を踏襲。Edit 中は再計算しない） |
| 表示中の点が 0 のとき | **フォールバックしない**。Edit に入らず「表示中の点群がありません」を出して終わる |
| 置き場所 | `TreeStore.visible_xy_bounds()` として `core/tree_store.py` に新設 |
| 既存 `visible_bbox()` | **そのまま残す**。Zoom to Fit / ビュープリセットは従来どおり目録 bbox 経由 |
| 既存 `_fit_bbox()` | **触らない** |
| 板の形・余白 | 変更なし（正方形、`HEIGHT_PLANE_MARGIN = 1.2`） |

### 1.1 `height_range` を無視する理由

含めると **Apply のたびに板が縮んでいく自己参照**になる。

高さクリップを適用すると `visible_indices` から帯の外の点が落ちる。その状態で再び Edit を押すと、
残った帯の点だけで XY を測ることになり、板は前より小さくなる。細い幹だけが残るような Z 帯を
適用済みだと、板は幹の太さ（数十 cm）まで縮んでしまい、「どこを切っているか」を見るための板が
役に立たなくなる。さらに Reset するとまた広がるので、同じ操作をしても板の大きさが
「そのとき何が適用されていたか」で変わる。

eye と `clip_mask` までで止めれば、**Z をどう動かしても板の大きさは変わらない**。
板は「この平面図の範囲を、この高さで切っている」を示す道具なので、これが正しい。

### 1.2 フォールバックを外す理由

現行は `_fit_bbox()` の 3 段フォールバック（表示中 → ロード済み → プロジェクト全体）に乗っている。
しかし「表示中の点が 0 なのでプロジェクト全体の板を出す」は、この修正で潰そうとしている症状
そのものである。全部 eye OFF のときに巨大な板だけが宙に浮くくらいなら、Edit に入らない方がよい。

なお `set_height_clip_enabled(True)` は「ロード済みプールが 1 つでもあれば True」なので、
**全部 eye OFF でも Edit ボタンは押せる**。この経路は `_begin_height_edit` の

```python
self.sig_height_edit_toggled.emit(True)
if self._height_edit:        # mainが範囲を取れずにcancelした場合に備える
    self.sig_height_range_preview.emit(...)
```

（`left_panel.py:468-473`）が既に想定して作ってあるので、`main` 側で `cancel_height_edit()` を
呼べば板は 1 フレームも出ない。**`left_panel.py` に手を入れる必要は無い。**

---

## 2. 現状の整理（なぜ「ロード済み」と同じになるのか）

### 2.1 経路

```
LeftPanel._begin_height_edit
  └─ sig_height_edit_toggled(True)
       └─ MistApp._on_height_edit_toggled        (main.py:1574)
            └─ self._fit_bbox()                  (main.py:1586 → :672)
                 └─ TreeStore.visible_bbox()     (tree_store.py:470)
```

### 2.2 `visible_bbox()` が返しているもの

```python
def visible_bbox(self):
    bboxes = [self.meta.sources[sid].bbox for sid in self.loaded_sources
              if sid in self.meta.sources and self.view_state["source_visible"].get(sid, True)]
    bboxes += [self.meta.trees[tid].bbox for tid in self.loaded_trees
               if tid in self.meta.trees and self.view_state["tree_visible"].get(tid, True)]
    return _combine_bboxes(bboxes)
```

これは**目録（`project.json`）に書かれたプール単位の bbox** の合成であり、

- eye の ON/OFF **しか**反映しない
- `clip_mask`（Hide・ポリゴンクリップ）を反映しない
- `height_range` を反映しない
- 何より、**ソースが 1 本でも eye ON なら、そのソースの bbox はソース全体**

最後の 1 点が決定的である。実際の作業では「素のソースを載せたまま、個体を切り出して見る」ので、
ソースが eye ON である限り `visible_bbox()` ≒ `loaded_bbox()` ≒ プロジェクト全体になる。
ユーザーが「ロード済みに合っている」と感じているのはこれが理由。

docstring 自身が「実際に描かれている点より枠がやや大きく出ることがある」「npy を読まないための
意図的な妥協である」と認めている（`tree_store.py:471-476`）。

### 2.3 その妥協は Height Clip には要らない

npy を読まない妥協は「**ロードされていないものの範囲も知りたい**」ための割り切りである
（Zoom to Fit は全 eye OFF でも何かを映さないと壊れて見える、`view_preset_plan` §5.5）。

ところが Height Clip のプレビュー平面が相手にするのは**ロード済みプールだけ**であり、
そのプールの `xyz` は既にメモリ上にある（`TreeStore.pool_xyz(key)`, `tree_store.py:597`）。
**npy を読む必要がそもそも無いので、妥協する理由も無い。**

### 2.4 実測に必要な材料はすべて揃っている

`_update_visible_indices`（`tree_store.py:715`）が `visible_indices` を組む手順が、そのまま
「何が描かれているか」の定義である:

```python
mask = clip_mask.get(key)
if mask is None or not shown:      # shown = eye
    return
idx = np.flatnonzero(mask)
if height_range is not None:
    idx = idx[Zで絞る]
```

今回ほしいのは **`height_range` の 1 行を抜いたもの**。しかも `flatnonzero` も要らない
（bool マスクのまま `xyz[mask]` で min/max が取れる）。

---

## 3. 新 API: `TreeStore.visible_xy_bounds()`

### 3.1 本体

```python
def visible_xy_bounds(self) -> tuple[float, float, float, float] | None:
    """いま描かれている点の**実測**XY範囲 (x_min, x_max, y_min, y_max)。無ければNone。

    visible_bbox() と違い、目録のbboxではなく**ロード済みプールのxyzそのもの**から測る。
    ロード済みプールはメモリ上にあるのでnpyは読まない（§11.4の原則は保たれる）。

    絞り込みは eye（source_visible / tree_visible）と clip_mask（Hide・ポリゴンクリップ）まで。
    **height_range は意図的に無視する**（docs/height_clip_visible_extent_plan.md §1.1）:
    プレビュー平面の大きさが適用中の高さクリップで決まると、Applyのたびに板が縮んでいく
    自己参照になるため。

    用途はHeight Clipのプレビュー平面。カメラのFitには visible_bbox() を使うこと
    （あちらは未ロードへのフォールバックが要る、§2.3）。
    """
    x_min = y_min = np.inf
    x_max = y_max = -np.inf
    found = False
    for key, mask in self._visible_masks():
        b = self._pool_xy_bounds(key, mask)
        if b is None:
            continue
        found = True
        x_min = min(x_min, b[0]); x_max = max(x_max, b[1])
        y_min = min(y_min, b[2]); y_max = max(y_max, b[3])
    return (x_min, x_max, y_min, y_max) if found else None
```

### 3.2 対象プールの列挙

`_update_visible_indices` の `_add` と**同じ絞り込み**を、`height_range` 抜きで再現する。
ここを 2 か所に書くと必ずずれるので、列挙だけを小さな関数に切る。

```python
def _visible_masks(self):
    """eye ONかつロード済みのプールについて (key, clip_mask) を順に返す。

    _update_visible_indices の絞り込みと同じ条件（height_range を除く）。
    条件を変えるときは両方を必ず一緒に直すこと。
    """
    clip_mask = self.view_state["clip_mask"]
    for source_id in self.loaded_sources:
        if self.view_state["source_visible"].get(source_id, True):
            key = (POOL_SOURCE, source_id)
            mask = clip_mask.get(key)
            if mask is not None:
                yield key, mask
    for tree_id in self.loaded_trees:
        if self.view_state["tree_visible"].get(tree_id, True):
            key = (POOL_TREE, tree_id)
            mask = clip_mask.get(key)
            if mask is not None:
                yield key, mask
```

### 3.3 プール 1 つ分の実測とキャッシュ

```python
def _pool_xy_bounds(self, key: PoolKey, mask: np.ndarray):
    """プール1つ分の実測XY範囲。残る点が0ならNone。

    `_xy_cache`（key -> (xyz, mask, bounds)）が `is` 判定で当たる。
    不変条件V（配列は差し替える、in-placeで書き換えない）に乗っているので、
    clip_maskが変わればキャッシュは自動的に外れる（§3.4）。
    """
    xyz = self.pool_xyz(key)
    c = self._xy_cache.get(key)
    if c is not None and c[0] is xyz and c[1] is mask:
        return c[2]

    pts = xyz if mask.all() else xyz[mask]   # クリップ無しならgatherコピーを作らない
    if len(pts) == 0:
        bounds = None
    else:
        bounds = (float(pts[:, 0].min()), float(pts[:, 0].max()),
                  float(pts[:, 1].min()), float(pts[:, 1].max()))
    self._xy_cache[key] = (xyz, mask, bounds)
    return bounds
```

`mask.all()` の分岐を入れるのは、**クリップしていない普通の状態でコピーを作らない**ため。
500 万点のソースなら `xyz[mask]` は 120 MB の一時配列になる。`_redraw` が
「クリップも高さ絞りも無ければ `pts` は `xyz` そのもの（コピー無し）」としているのと同じ発想
（`main.py:885-886`）。

### 3.4 キャッシュの寿命

`__init__`（`tree_store.py:316` の `_vis_cache` の隣）に足す:

```python
# visible_xy_bounds のプールごとの実測結果のキャッシュ（key -> (xyz, mask, bounds)）。
# _vis_cache と同じく `is` 判定のみで当たる（不変条件V）。アンロード時にpopすること。
self._xy_cache: dict[PoolKey, tuple] = {}
```

明示の破棄が要るのは**アンロードだけ**。`_vis_cache.pop(...)` の隣に 1 行ずつ足す:

| 場所 | 行 |
|---|---|
| `unload_source` | `tree_store.py:648` |
| `unload_tree` | `tree_store.py:684` |

それ以外は `is` 判定が勝手に外す。`clip_mask` を書き換える 4 経路
（`apply_clip` `:779`、`undo_clip` `:795`、`_shrink_clip_mask` `:838`、`add_points_to_tree` `:1000`）
はすべて `mask.copy()` か `np.concatenate` で**新しい配列に差し替えて**おり、in-place 代入は
1 か所も無いことを確認済み。`xyz` 側も同様（プールの差し替え）。

### 3.5 コスト

Edit ボタンを押した瞬間の 1 回だけ、ロード済みかつ eye ON の点数ぶん min/max を 4 回走る。
500 万点でおよそ数十 ms。クリップ無しならコピーも発生しない。キャッシュが当たれば 0。
ドラッグ中（`sig_height_range_preview`）はここを通らないので、板の追従は従来どおり軽いまま。

---

## 4. 呼び出し側の変更（`main.py` の 1 か所）

`_on_height_edit_toggled`（`main.py:1574`）の bbox 取得だけを差し替える。

```python
def _on_height_edit_toggled(self, active: bool):
    """Height Clip の Edit モード開始/終了（docs/height_clip_edit_plan.md §3.2）。

    開始時に**実際に描かれている点**のXY範囲をここで1度だけ確定する
    （docs/height_clip_visible_extent_plan.md）。_fit_bbox()（目録bbox）を使わないのは、
    ソースが1本でもeye ONだと板がソース全体に広がってしまうため（§2.2）。
    ドラッグ中に取り直さないのは、操作中に板の大きさが変わると「板が暴れる」ように
    見えるため。
    """
    if not active:
        self._clip_xy_bounds = None
        self.scene.hide_height_clip_preview()
        return

    xy = self.store.visible_xy_bounds()      # eye + clip_mask 実測。height_rangeは無視（§1.1）
    if xy is None:
        self.panel.cancel_height_edit()      # 表示中0点ならEditに入らない（§1.2）
        self.panel.set_status("表示中の点群がありません")
        return
    self._clip_xy_bounds = xy
```

- `np.ndarray` ではなく素の `tuple[float, ...]` が返るので、`lo, hi = bbox` の分解と `float()` 変換は不要になる
- `_clip_xy_bounds` の型注釈（`main.py:163`）は `tuple[float,float,float,float] | None` のままで合う
- `_on_height_range_preview`（`main.py:1594`）は変更不要
- `_fit_bbox()`（`main.py:672`）は**変更しない**。Zoom to Fit とビュープリセット専用に戻る。
  `_fit_bbox` の docstring から Height Clip への言及があれば外す

---

## 5. ファイル別の変更まとめ

| ファイル | 変更 |
|---|---|
| `core/tree_store.py` | `_xy_cache` を `__init__` に追加。`_visible_masks` / `_pool_xy_bounds` / `visible_xy_bounds` を新設。`unload_source` / `unload_tree` に `_xy_cache.pop` を 1 行ずつ追加。冒頭の関数一覧（`:90` 付近）と内部キャッシュの説明（`:115` 付近）に追記 |
| `main.py` | `_on_height_edit_toggled` の bbox 取得を `self.store.visible_xy_bounds()` に差し替え、docstring を更新（§4）。冒頭の関数一覧（`:85`）の説明文も「実際に描かれている点のXY範囲」に |
| `ui/scene.py` | **変更なし** |
| `ui/left_panel.py` | **変更なし** |
| `core/format_utils.py` | **変更なし**（`square_xy_extent` はそのまま） |
| `tests/` | `visible_xy_bounds` のケースを追加（§6） |
| `CLAUDE.md` | `### Height clip` と TreeStore の API 一覧を更新（§7） |

---

## 6. テスト

`visible_xy_bounds` は GUI 非依存なので `TreeStore` レベルでユニットテストできる。
ロードは npy を要求するので、既存のテストが使っているプール構築のヘルパ／フィクスチャに合わせること。

| ケース | 手順 | 期待 |
|---|---|---|
| 基本 | 1 プールをロード、全点表示 | プールの実測 XY と一致 |
| eye OFF を除外 | 2 プールをロードし片方を `set_source_visible(False)` | 残った側の XY だけになる |
| clip_mask を反映 | `apply_clip` で片側半分を落とす | 残った点の実測 XY（目録 bbox より小さい） |
| **height_range を無視** | `set_height_range((lo, hi))` の前後で 2 回呼ぶ | **同じ値**（§1.1 の肝。ここが落ちたら実装が間違い） |
| 全 eye OFF | 全プールを非表示 | `None` |
| 空プール | `clip_mask` が全 False のプールのみ | `None`（`_combine` に `inf` が混ざらないこと） |
| 未ロード | 何もロードしていない | `None` |
| キャッシュ | 2 回連続で呼ぶ | 同じ値。`apply_clip` を挟むと更新される |
| アンロード後 | ロード → 呼ぶ → アンロード → 再ロード → 呼ぶ | 再ロード後の値が正しい（`_xy_cache` の `pop` 漏れ検出） |

`visible_bbox()` の既存テストがあれば、それが**変わっていない**ことも確認する
（Zoom to Fit を巻き込んでいないことの担保）。

---

## 7. `CLAUDE.md` の更新

`### Height clip` に書き足す要点:

- プレビュー平面の XY 範囲は `TreeStore.visible_xy_bounds()`（**ロード済みプールの xyz からの実測**）で、
  **目録 bbox の `visible_bbox()` でも `_fit_bbox()` でもない**
- 絞り込みは **eye ＋ `clip_mask` まで**。**`height_range` は意図的に無視**する
  （板の大きさが適用中の高さクリップで変わらないようにするため）
- 確定は **Edit に入った瞬間の 1 回だけ**。Edit 中に eye を切り替えても板は変わらない
- 表示中の点が 0 なら **Edit に入らない**（フォールバックしない）
- `visible_bbox()` / `_fit_bbox()` は Zoom to Fit・ビュープリセット専用。**用途が違う 2 系統がある**ことを明記

TreeStore の API 一覧にも `visible_xy_bounds` を 1 行足し、`visible_bbox` との使い分けを併記する。

---

## 8. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `visible_bbox()` 自体を実測に置き換える | Zoom to Fit とビュープリセットを道連れにする。あちらは「全部 eye OFF でも何か映す」ために未ロードへのフォールバックが要り、プリセットを押すたびに全点走査するのも割に合わない。**要求が違う 2 つの関数は分けたまま**にする |
| `_fit_bbox()` に引数を足して切り替える | 呼び出し側が「いまどちらのモードか」を覚えることになる。関数名で読み分けられる方がよい |
| `visible_indices` から取る（`height_range` 込み） | §1.1 の自己参照。加えて `idx` は fancy index なので `xyz[idx]` のコピーが bool マスク版より重い |
| 未ロードのソースも npy を mmap して含める | ロードしていないものは描かれていない。板の対象外。§11.4（npy を読まない）にも反する |
| 点を間引いて高速化（`mask[::100]` など） | bbox は外れ値で決まる。間引くと板が点群より小さくなり、`margin 1.2` の余白を食い潰す。実測の意味が薄れる |
| Edit 中に eye が変わったら取り直す | 今回はやらない（§9）。板の大きさが操作中に変わる見え方を先に確かめたい |
| 板を正方形から実測アスペクトの長方形に戻す | 別件。`height_clip_edit_plan` §6 で「上面図で点群の枠と一致して見えなくなる」ため却下済み |
| `view_state` に `visible_xy_bounds` をキャッシュとして持つ | `view_state` は描画の一次／二次アウトプットの置き場所。`_vis_cache` と同じく**インスタンス属性の私的キャッシュ**にする方が既存の作法に合う |

---

## 9. 手動確認

1. **従来どおりの場合** — ソースを 1 本だけロード（全点表示）→ Edit。板はソース全体まわりの正方形。
   これまでと同じ見え方になる（退行が無いことの確認）
2. **★ソースを隠して個体だけ表示** — ソースを eye OFF、個体を 1 本だけ eye ON → Edit。
   板は**その個体まわりの小さな正方形**になる。従来はソース全体に広がっていた
3. **★Hide したあと** — ポリゴン選択 → Hide で一部を消す → Edit。板は**残っている点に合わせて縮む**
4. **★高さクリップ適用後** — Apply してから再度 Edit。**板の大きさが Apply 前と変わらない**（§1.1）。
   さらにもう一度 Apply しても縮んでいかない
5. **全 eye OFF** — すべて非表示にして Edit を押す。板は出ず、ステータスに「表示中の点群がありません」、
   ボタンは `Edit` のまま（`Cancel` にならない）
6. **Edit 中の eye トグル** — Edit 中に eye を切り替えても板の大きさは変わらない（§1 の決定どおり）
7. **Zoom to Fit / ビュープリセットの退行が無い** — 全 eye OFF でも従来どおりロード済み／プロジェクト全体に寄る
8. **アンロード** — 個体をアンロード → 再ロード → Edit。板が古い範囲にならない（`_xy_cache` の pop 確認）
9. **重い点群** — 500 万点規模で Edit を押したときに引っかかりを感じない。
   ドラッグ中の板の追従も従来どおり滑らか
10. **Edit の出口** — Apply / Cancel / Esc / Close Project / 全アンロードで板が残らない
    （`height_clip_edit_plan` の不変条件が壊れていないこと）

---

## 10. 将来の余地（今回はやらない）

- **Edit 中の追従** — `_redraw()` の出口で `_clip_xy_bounds` を取り直し、preview を再発火する。
  `_xy_cache` があるのでコストは低い。eye を切りながら板を見たいという要望が出たら
- **Zoom to Fit の精密化** — `_fit_bbox()` の第一候補を `visible_xy_bounds` の XYZ 版にして、
  「見えているものにぴったり寄る Fit」にする。フォールバック段は残したまま 1 段増やす形
- **XYZ 版（`visible_bounds`）** — 高さスライダーの Z 範囲も目録 bbox（＝ロード済み全体）ではなく
  実測にする。いまは `_refresh_view_bounds` が `loaded_bbox()` の Z を使っている（`main.py:657`）ので、
  「表示中に合わせる」を Z にも広げるならここ
- **板の縁を `Line` で描く** — 薄い点群でも板の範囲が分かるように

---

## 11. 実装プロンプト

> `docs/height_clip_visible_extent_plan.md` に従って、Height Clip のプレビュー平面の XY 範囲を
> 「実際に描かれている点」の実測値に変えてください。
>
> 1. `core/tree_store.py` に `_xy_cache`（`__init__`、`_vis_cache` の隣）と
>    `_visible_masks()` / `_pool_xy_bounds(key, mask)` / `visible_xy_bounds()` を追加する（§3）。
>    `unload_source` / `unload_tree` に `self._xy_cache.pop(key, None)` を 1 行ずつ足す。
>    **`visible_bbox()` は変更しないこと。**
> 2. `main.py` の `_on_height_edit_toggled` で `self._fit_bbox()` をやめ、
>    `self.store.visible_xy_bounds()` を使う。`None` なら `cancel_height_edit()` ＋
>    ステータス表示で Edit に入らない（フォールバックしない）。docstring を §4 のとおり更新する。
>    **`_fit_bbox()` は変更しないこと。**
> 3. `ui/scene.py` と `ui/left_panel.py` は触らない。
> 4. `tests/` に §6 のケースを追加し、`pytest` を通す。
>    特に「`height_range` を適用しても `visible_xy_bounds()` の戻り値が変わらない」は必須。
> 5. 各ファイル冒頭の関数一覧コメントと `CLAUDE.md` の `### Height clip` を更新する（§5, §7）。
>
> **守ること**:
> - `height_range` を XY 範囲の計算に含めない（§1.1）。板の大きさが Apply のたびに縮むのは不具合とみなす
> - `_visible_masks()` の絞り込み条件は `_update_visible_indices` の `_add` と一致させる（`height_range` を除く）
> - `_xy_cache` は `is` 判定のみ。`clip_mask` / `xyz` を in-place で書き換えない（不変条件V）
> - `height_clip_edit_plan` の不変条件「板が出ている ⇔ `LeftPanel._height_edit is True`」を壊さない
