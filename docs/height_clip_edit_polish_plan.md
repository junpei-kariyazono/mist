# 高さクリップ Edit の 2 つの不具合を直す — 実装手順書

対象ブランチ: `dev_20260904` / 作成: 2026-09-22
関連: `docs/height_clip_bottom_bar_plan.md`（下部バーとダークアウトの導入）、
`docs/height_clip_slider_perf_plan.md`（ドラッグ中の LOD とデバウンス）、
`docs/height_clip_z_bounds_plan.md`（Z スライダーの範囲＝`visible_xyz_bounds`）

---

## 0. 何を変えるか

ユーザーから 2 件。

1. **「上下のレイヤ（帯の外の点）が片側だけ半透明に見える。板が片側から見ると不透明に見える」**
   → 実際に起きているのは「プレビュー平面が**深度バッファへ書き込んでいる**うえに、
   `:dim` レイヤの `Markers` より**先に描かれてしまう場合がある**」。
   板の向こう側にある暗い点が深度テストで捨てられ、板が**不透明な壁**に見える。
   ユーザーの証言「**2 回目以降は直る**」が、この「描画順」説の決定的な裏付けになっている（§3.1）。
2. **「Edit を押してからの立ち上がりが若干重い」**
   → 支配しているのは `TreeStore._pool_xyz_bounds()` の
   `pts.min(axis=0)` / `pts.max(axis=0)`。C 連続な `(N,3)` float32 に対する `axis=0` の縮約は、
   **列ごとに縮約するより 5〜7 倍遅い**（§3.2 の実測）。
   コード中のコメント（`core/tree_store.py:922-923`）は**事実と逆のことを書いている**。

- 対象ファイル: `ui/scene.py` / `core/tree_store.py` / `main.py` / `tests/` / `CLAUDE.md`
- **データ構造・永続層は一切変わらない。** `core/project_store.py` には触れない。
  `core/tree_store.py` に足すのは**読み取り専用の公開 API 1 つ**（`visible_pool_z_bounds`）と
  **内部ヘルパ 1 つ**（`_xyz_minmax`）だけで、`view_state` の意味も
  `_update_visible_indices` の計算も変えない
- 見た目の仕様（ダークアウトの色、板の色・大きさ、帯の扱い）は変えない。
  変わるのは**描かれる順序**と**同じ結果を出すまでの時間**だけ

---

## 1. 決定事項

### 1.1 ユーザーが決めたこと

| 聞いたこと | 回答 |
|---|---|
| 症状はどちらか | **「板が片側から見ると不透明に見える」** |
| Cancel → Edit 押し直しで直るか | **「2 回目以降は直る」** |
| 成果物の分け方 | **1 本にまとめる**（透明度と立ち上がりで触るファイルが重なるため） |

### 1.2 本書で決めたこと（根拠は §3・§4・§8）

| 項目 | 決定 | 根拠 |
|---|---|---|
| 板を必ず最後に描く手段 | **`Node.order` を上げる**（`HEIGHT_PLANE_ORDER = 10`）。`_markers` 側の作成順には手を入れない | vispy の描画順は `children.sort(key=lambda ch: ch.order)` の 1 か所で決まる（§2.1）。順序を**データで固定**するほうが、生成順の約束に頼るより壊れにくい |
| `order` を代入する位置 | **`plane.parent = ...` より前**。必ず `order` → `parent` の順 | 描画順キャッシュ `_draw_order` を無効化するのは `children_change` だけで、`order` の変更では無効化されない（§2.1、§5 の落とし穴 1） |
| 板同士の重なり（下から見ると上の板が消える） | **`depth_mask=False` を板に付ける**。併せて**点レイヤ側に `depth_mask=True` を明示**する | `'translucent'` プリセットは `depth_mask` を含まない（§2.2）。gloo の状態は**グローバルで残る**ので、板を `False` にしたら次フレームの先頭で必ず戻す必要がある（§4.2） |
| Edit 立ち上がりの主対策 | **`min/max` を列ごとに取る**。`axis=0` をやめる | §3.2 の実測。1 M 点で 43 → 6 ms、20 M 点で 860 → 160 ms |
| 同 副対策 | **プールの実測 Z 範囲で「全内／全外」を先に判定し、`z` の gather と内外マスクをまるごと省く** | Edit を押した直後（帯＝実測全域）は**全プールが全内**になる。§3.3 |
| 新 API の形 | `TreeStore.visible_pool_z_bounds() -> dict[PoolKey, tuple[float, float]]` | `_pool_xyz_bounds` の `_xyz_cache`（`is` 判定）に乗るだけなので、直前の `visible_xyz_bounds()` が同じ `(xyz, mask)` で測っていれば**追加の走査は 1 回も起きない** |
| 短絡の比較に使う値 | **帯の値を `xyz.dtype` へキャストしてから**比べる | 素の float と float32 配列の比較は NEP 50 で float32 に落ちる。短絡側を float64 のまま比べると境界の 1 点だけ結果がずれうる（§4.3） |
| ストライド再計算による全再アップロード | **触らない**（§10 へ持ち越し） | 予算（`STATIC_BUDGET`）の方針そのものの話で、Edit 1 か所の問題に全体の定数で答えない |

---

## 2. 前提（コードを読んで分かったこと）

推測ではなく、`dev_20260904` の現物と `requirements.txt` が固定している
**vispy 0.16.2 の実物**を読んで確かめた事実。行番号は本書作成時点。

### 2.1 vispy の描画順は「`order` で安定ソート、同点は追加順」

`vispy/scene/canvas.py:342`:

```python
children.sort(key=lambda ch: ch.order)
```

`Node.order` の既定値は 0（`vispy/scene/node.py:51`）。Python の `sort` は安定なので、
**`order` が同じノードは `parent` を代入した順に描かれる**。

そしてこの並びは `SceneCanvas._draw_order`（`canvas.py:308-309`）にキャッシュされ、
**無効化されるのは `children_change` イベントだけ**（`canvas.py:171` で
`node.events.children_change` に `_update_scenegraph` を接続、`canvas.py:348-350`）。
`Node.order` のセッタ（`node.py:155-157`）は `self.update()` を呼ぶだけで、
**このキャッシュを落とさない**。

> **したがって `order` は `parent` を代入する前に決めておく必要がある。**
> 親を付けたあとに `order` を変えても、次にシーングラフの形が変わるまで反映されない。

### 2.2 `'translucent'` プリセットは `depth_mask` を含まない

`vispy/gloo/wrappers.py:42-47`:

```python
'translucent': dict(depth_test=True, cull_face=False, blend=True,
                    blend_func=('src_alpha', 'one_minus_src_alpha', 'zero', 'one'),
                    blend_equation='func_add'),
```

`depth_mask` が無い＝**既定の `True` のまま**なので、半透明の板も**深度バッファへ書く**。
`Visual.draw()` は自分の `gl_state` に入っているキーしか `gloo.set_state` へ渡さないため、
**`depth_mask` は一度書き換えると次に誰かが書き換えるまで残る**（グローバルな GL 状態）。

`Markers` 側も `depth_mask` を指定していない（`vispy/visuals/markers.py:703`
`set_gl_state(depth_test=True, blend=True, blend_func=...)`）。
`Plane` は `MeshVisual` 派生で、既定は `set_gl_state('translucent', depth_test=True, cull_face=False)`
（`vispy/visuals/mesh.py:104`）。`ui/scene.py:551` はそれを同じ内容で上書きしているだけ。

### 2.3 点レイヤの `Markers` は**遅延生成**される

`ui/scene.py:398-405`:

```python
def _get_or_create_marker(self, markers, layer_id):
    m = markers.get(layer_id)
    if m is None:
        m = Markers(parent=self.view.scene)   # ← ここで初めてシーングラフへ足される
```

つまり `src:12:dim` / `tree:3:dim` / `sel:dim` の `Markers` は、
**そのレイヤが初めて中身を持った `commit_layers()` の瞬間**にシーングラフの**末尾**へ足される。

### 2.4 板は Edit のたびに作り直され、そのたび末尾へ付く

`hide_height_clip_preview()`（`ui/scene.py:562-565`）は `parent = None` にして
`_height_planes` を空にする。`set_height_clip_preview()`（`:533`）は無ければ作る（`:549-555`）。
→ **Edit に入るたびに板は「その時点の末尾」に足される。**

### 2.5 Edit 開始時の呼び出し順

`LeftPanel._begin_height_edit()`（`ui/left_panel.py:493-500`）:

1. `sig_height_edit_toggled(True)` → `MistApp._on_height_edit_toggled(True)`（`main.py:1800`）
   → `visible_xyz_bounds()`（`:1822`）→ `set_height_bounds` → `_redraw()`
   → `_redraw_height_edit()`（`:970`）→ `commit_layers()` → **ここで必要な `Markers` が作られる**
2. その**あと**で `sig_height_range_preview` → `set_height_clip_preview()` → **ここで板が作られる**

### 2.6 `visible_xyz_bounds()` の呼び出し元は 1 か所だけ

`main.py:1822` のみ（`ui/` と `core/` を全文検索して確認）。
つまり `_xyz_cache` は **Edit を初めて押した瞬間は必ず冷えている**。
クリップ（Hide／ポリゴン）や `create_tree` のたびに `mask`／`xyz` が差し替わるので、
**編集作業のあと最初の Edit は毎回冷える**。

### 2.7 `_pool_xyz_bounds` のコメントは事実と逆

`core/tree_store.py:922-923`:

> min/maxは `axis=0` で3列まとめて取る。列ごとに6回reduceするより配列を1往復で済む

実測（§3.2）はこの逆で、`axis=0` のほうが**5〜7 倍遅い**。
`(N,3)` の `axis=0` 縮約は内側次元が 3 しかなく、numpy の縮約ループが機能しない。

同じ書き方は `_bbox_of()`（`core/tree_store.py:285-289`）にもある。
こちらはインポート時と `create_tree` 後（`:1050`）に走る。

---

## 3. 原因

### 3.1 「板が片側から見ると不透明」

§2.3 + §2.4 + §2.5 を重ねると、次の 1 ケースだけ順序が壊れる。

```
Edit を押す（height_range 未適用）
  → 帯＝実測全域なので :dim レイヤは 1 枚も作られない   （§2.5 の 1）
  → 板が作られ、children の末尾に付く                  （§2.5 の 2）
  → ハンドルを動かして手を離す（sig_committed）
  → ここで初めて src:*:dim / sel:dim の Markers が作られ、板より後ろに付く（§2.3）
```

この Edit セッションの間ずっと、**暗い点は板より後に描かれる**。
板は深度を書いている（§2.2）ので:

| カメラの位置 | 見え方 |
|---|---|
| 板より上から見る | 板の**向こう側**（下）にある暗い点は深度テストで捨てられる → **板が不透明な壁に見える** |
| 板より下から見る | 同じ点が板の**手前**に来るので普通に描かれる → **板が半透明に見える** |

これが「**板が片側から見ると不透明**」の正体である。

そして Cancel すると板は捨てられ（§2.4）、次の Edit で**末尾＝`:dim` より後ろ**に作り直される。
→ **2 回目以降は直る。** ユーザーの証言と完全に一致する。

**放置できない理由**: 直るのは偶然であって、`:dim` が初めて生まれる Edit セッションでは必ず再発する
（新しいソース／個体を読んだあと、`sel:dim` が初めて出たとき、など）。
順序を生成タイミングに委ねている限り、同じ事故は形を変えて戻ってくる。

### 3.2 「Edit 立ち上がりが重い」— 主因は `min(axis=0)`

**実測**（このコンテナの numpy 2.4.4。**実機ではない**。numpy は 2.4.6 固定なので
桁と比だけを判断に使う。float32 C 連続 `(N,3)`、5〜7 回の最小値）:

| 点数 | 現状 `p.min(axis=0)` + `p.max(axis=0)` | 列ごとに `p[:,i].min()/max()` ×3 | 比 |
|---|---|---|---|
| 1,000,000 | 43.2 ms | 6.3 ms | **6.9×** |
| 5,000,000 | 217 ms | 28〜55 ms | 4〜7× |
| 20,000,000 | 859 ms | 160 ms | **5.4×** |

クリップがあるとき（`xyz[mask]` の gather を挟む、70 % が残る場合）:

| 点数 | 現状 | gather + 列ごと min/max |
|---|---|---|
| 1,000,000 | 44.9 ms | 18.4 ms |
| 5,000,000 | 232 ms | 116 ms |
| 20,000,000 | 937 ms | 457 ms |

参考に却下した書き方（§8 に理由）:

| 書き方 | 1 M | 5 M |
|---|---|---|
| `np.minimum.reduce(xyz, axis=0)` | 40.8 ms | 219 ms |
| 64 Ki 行ずつのチャンク（各チャンクで `axis=0`） | 40.8 ms | 218 ms |
| `min(axis=0, where=mask[:,None], initial=inf)`（gather 回避） | 45.1 ms | 230 ms |
| `xyz[mask, i]` を列ごとに gather | 21.9 ms | 122 ms |

**プールが 1 つ 500 万点あれば、Edit を押した瞬間に UI が 0.2 秒止まる。**
進行中ダイアログも出さないので、単に固まったように見える。これが「立ち上がりが重い」。

### 3.3 副因 — 帯が全部を含んでいても毎回 z を取り直している

`main.py:1001-1003` はプールごとに無条件で

```python
z = xyz[idx, 2]
inside = (z >= z_min) & (z <= z_max)
n_in = int(np.count_nonzero(inside))
```

を走らせる。**Edit を押した直後は帯＝実測全域なので、これは必ず「全内」になる**。
実測（70 % クリップ時）: `z` の gather が 1 M で 1.6 ms、5 M で 11.2 ms、20 M で 55 ms。
`inside` + `count_nonzero` がさらに 1 M で 0.3 ms、20 M で 7.8 ms。

主因（§3.2）ほどではないが、**個体を多数ロードしているときはプール数だけ積み上がる**。
しかも帯の外にある個体・帯の中に丸ごと入る個体は、スライダーを動かすたびに同じ無駄を払う。

---

## 4. 対策の設計

### 4.1 対策 A — 板の `order` を上げる（§3.1 の直接の対策・必須）

`ui/scene.py` に定数を 1 つ足し、板の生成部（`:549-555`）で `parent` より**前**に代入する。

```python
# 点レイヤ(_markers/_lod_markers)は commit_layers のたびに遅延生成されるので、
# 板より後ろに足されることがある（docs/height_clip_edit_polish_plan.md §2.3/§3.1）。
# order を上げて「板は必ず最後」をデータで固定する。0 は Node の既定値。
HEIGHT_PLANE_ORDER = 10
```

```python
plane = Plane(width=1.0, height=1.0, direction='+z', color=color)
plane.set_gl_state('translucent', depth_test=True, cull_face=False, depth_mask=False)
plane.order = HEIGHT_PLANE_ORDER   # ← parent より前（§2.1）
plane.parent = self.view.scene
plane.transform = STTransform(scale=(side, side, 1.0), translate=(cx, cy, z))
```

これで、板がいつ作られても**全レイヤより後に**描かれる。
半透明の板の向こうの点は、板より先に深度バッファへ入っているので捨てられない。

### 4.2 対策 B — `depth_mask` を板で落とし、点レイヤで戻す（板同士の重なり）

対策 A だけだと、**板と板**の関係が残る。
2 枚の板のうち先に描かれた側（`'min'`）が深度を書くので、
**カメラが両方の板より下にあると、後から描く `'max'` の板が深度テストで丸ごと落ちる**。
「両方半透明にしたい」を満たすため、板は深度を**書かない**ようにする（上の §4.1 のコードに
`depth_mask=False` として既に入れてある）。

ただし gloo の状態はグローバルで、**指定しなかったキーは前の visual の値が残る**（§2.2）。
板はフレームの**最後**に描かれるので、`depth_mask=False` のまま次のフレームへ持ち越される。
そのままだと**点群が深度を書かなくなり、奥の点が手前の点を上書きする**。

→ `ui/scene.py` で `parent = self.view.scene` している**板以外のすべての visual** に
`depth_mask=True` を明示する。

| 場所 | 対象 |
|---|---|
| `:275` | `self._center_marker`（`Markers`） |
| `:278` | `self._center_axes`（`Line`） |
| `:281` | `self._center_circles`（`Line` × 3） |
| `:401` | `_get_or_create_marker` が作る点レイヤ（静止用・LOD 用の両方） |
| `:885` | `self._polygon_line`（`Line`） |

いずれも既存の `set_gl_state` を壊さないよう **`update_gl_state(depth_mask=True)`** を使う
（`set_gl_state` はプリセットごと置き換えてしまう）。

> **対策 B は A と分けて入れてよい。** ユーザーが報告した症状は A だけで直る。
> B を見送る場合は `depth_mask=False` を書かず、`update_gl_state` の 5 か所も入れないこと
> （**片方だけ入れるのが最悪**）。§6 の作業順もそのように切ってある。

### 4.3 対策 C — `min/max` を列ごとに取る（§3.2 の対策）

`core/tree_store.py` にモジュール関数を 1 つ足し、`_bbox_of` と `_pool_xyz_bounds` の両方から呼ぶ。

```python
def _xyz_minmax(pts: np.ndarray) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """(N,3) の列ごとの最小・最大を返す。

    `pts.min(axis=0)` を使わないのは**速いから**である。C連続な (N,3) に対する axis=0 の
    縮約は内側次元が3しかなく、numpyの縮約ループが効かない。列ごと（ストライド付き1次元
    縮約）に6回回すほうが、このコンテナの実測で5〜7倍速い
    （docs/height_clip_edit_polish_plan.md §3.2）。**axis=0 へ戻さないこと。**
    """
    lo = tuple(float(pts[:, i].min()) for i in range(3))
    hi = tuple(float(pts[:, i].max()) for i in range(3))
    return lo, hi
```

- `_bbox_of`（`:285-289`）→ `return _xyz_minmax(xyz)`（`len(xyz) == 0` の分岐はそのまま）
- `_pool_xyz_bounds`（`:930-938`）→ `lo, hi = _xyz_minmax(pts)` にして
  `bounds = (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])`
- **`:922-923` のコメントを書き換える**（事実と逆なので、残すと次の人が戻す）

`pts = xyz if mask.all() else xyz[mask]`（`:930`）は**そのまま**。
gather を避ける `where=` 版は実測で遅い（§3.2 の表、§8）。

### 4.4 対策 D — 「全内／全外」の短絡（§3.3 の対策）

#### 4.4.1 `TreeStore` に読み取り専用 API を 1 つ足す

```python
def visible_pool_z_bounds(self) -> dict[PoolKey, tuple[float, float]]:
    """visible_indices_ignoring_height() と同じプールについて、実測Z範囲 (z_min, z_max) を返す。

    絞り込みは _visible_masks() と同じ（eye + clip_mask まで、height_range は無視）。
    view_state は一切変更しない。_pool_xyz_bounds の _xyz_cache（`is` 判定）に乗るだけなので、
    Edit開始時の visible_xyz_bounds() が同じ (xyz, mask) で既に測っていれば
    **追加の走査は1回も起きない**（docs/height_clip_edit_polish_plan.md §4.4）。
    """
    out: dict[PoolKey, tuple[float, float]] = {}
    for key, mask in self._visible_masks():
        b = self._pool_xyz_bounds(key, mask)
        if b is not None:
            out[key] = (b[4], b[5])
    return out
```

`_visible_masks()` の docstring（`:896-899`）に書かれている「条件を変えるときは 3 か所」を
**4 か所**（`_update_visible_indices` / `visible_xyz_bounds` /
`visible_indices_ignoring_height` / `visible_pool_z_bounds`）へ更新する。
新しいキャッシュは足さない（`_xyz_cache` に相乗りするだけ）ので、
アンロード時の `pop` 箇所（`:772-773` `:814-815` `:1196-1197`）と
`clear`（`:990` 付近）は**そのまま**でよい。

#### 4.4.2 `_redraw_height_edit` の分割部を短絡させる

`main.py:992` の直後で Z 範囲を 1 度だけ取り、ループの中で先に判定する。

```python
candidates = self.store.visible_indices_ignoring_height()
pool_z = self.store.visible_pool_z_bounds()
```

```python
xyz = self.store.pool_xyz(key)
n_total = len(idx)

# 帯がこのプールを丸ごと含む/丸ごと外すなら、zのgatherも内外マスクも作らない（§4.4）。
# 比較は xyz と同じ型へ落としてから行う（§4.3 の落とし穴）。
zb = pool_z.get(key)
zlo = xyz.dtype.type(z_min)
zhi = xyz.dtype.type(z_max)
if zb is not None and zlo <= zb[0] and zb[1] <= zhi:
    inside, n_in = None, n_total          # 全内
elif zb is not None and (zb[1] < zlo or zb[0] > zhi):
    inside, n_in = None, 0                # 全外
else:
    z = xyz[idx, 2]
    inside = (z >= z_min) & (z <= z_max)
    n_in = int(np.count_nonzero(inside))
```

`inside is None` になるのは `n_in == n_total` か `n_in == 0` のときだけで、
その 2 つは**既存のコードが `inside` を触らない経路**である。ただし**外側の分岐に
`n_in == 0` の枝が無い**ので足す（現状は `out_rows = idx[~inside]` で落ちる）:

```python
if n_in != n_total:
    if n_in == 0:
        out_rows, out_hit = idx, hit      # 全外: 帯でのふるい分けは不要
    else:
        out_rows = idx[~inside]
        out_hit = None if hit is None else hit[~inside]
    if out_hit is None:
        pts = xyz if len(out_rows) == len(xyz) else xyz[out_rows]   # ← ゼロコピー化
    else:
        ...
```

`pts = xyz if len(out_rows) == len(xyz) else xyz[out_rows]` は、
内側の枝（`main.py:1026`）と同じゼロコピー短絡を外側にも付けるもの。
**帯の外に丸ごと出た個体は `commit_layers` の `cached[0] is xyz` に当たり、
GPU アップロードも起きなくなる。** 個体を多数ロードしているときに効く。

### 4.5 実装しないこと（この手順書では）

- `visible_xyz_bounds()` をロード時に先に温めておく（§10 の持ち越し）
- ストライド再計算による全再アップロード（§10）
- 板同士の前後関係をカメラ位置で並べ替える（§8）

---

## 5. 変更箇所

### 5.1 `ui/scene.py`

1. 定数に `HEIGHT_PLANE_ORDER = 10` を足す（`:140-142` の近く、コメントは §4.1 のとおり）
2. `set_height_clip_preview` の生成部（`:550-553`）を §4.1 のコードへ差し替える
   （`depth_mask=False` の追加、`plane.order` を `parent` より前に）
3. **（対策 B を入れるなら）** `:275` `:278` `:281` `:401` `:885` の 5 か所に
   `update_gl_state(depth_mask=True)` を足す（§4.2 の表）。`_get_or_create_marker` は
   静止用・LOD 用の両方がここを通るので 1 行で足りる
4. ファイル冒頭の関数一覧（`:58-59`）の `set_height_clip_preview` の説明に
   「描画順は `order` で最後に固定」を 1 行足す

### 5.2 `core/tree_store.py`

1. モジュール関数 `_xyz_minmax()` を `_bbox_of` の直前に追加（§4.3）
2. `_bbox_of`（`:285-289`）を `_xyz_minmax` 呼び出しへ
3. `_pool_xyz_bounds`（`:934-938`）を `_xyz_minmax` 呼び出しへ。
   **`:922-923` のコメントを事実に合わせて書き換える**
4. `visible_pool_z_bounds()` を `visible_indices_ignoring_height()`（`:571-588`）の直後に追加
5. `_visible_masks()` の docstring（`:896-899`）の「3 か所」→「4 か所」
6. ファイル冒頭の API 一覧（`:85-87` の近く）に `visible_pool_z_bounds` を 1 行足す

### 5.3 `main.py`

1. `_redraw_height_edit`（`:970`）を §4.4.2 のとおり直す。
   docstring に「全内／全外はプールの実測 Z 範囲で先に判定し、z の gather を省く」を足す
2. ファイル冒頭の一覧（`:29-30`）の `_redraw_height_edit` の説明を 1 行更新

### 5.4 `tests/`

GL を起こさないこと。既存の手口（`tests/test_scene_flush.py` の「偽 self に
`MistApp` のメソッドを束ねて呼ぶ」、`tests/test_scene_stride.py` の「ロジックだけ複製」）を踏襲する。

| ファイル | 内容 |
|---|---|
| `tests/test_tree_store_height_edit.py`（追記） | `visible_pool_z_bounds()`: ① `visible_indices_ignoring_height()` とキーが一致する ② `height_range` を掛けても結果が変わらない ③ eye OFF のプールが落ちる ④ Hide（`clip_mask`）が効く ⑤ 2 度呼んでも同じ配列/値（`_xyz_cache` が当たる） |
| `tests/test_tree_store_minmax.py`（新規） | `_xyz_minmax()` が `(pts.min(axis=0), pts.max(axis=0))` と**完全一致**すること。float32/float64、負値、1 点、`inf` を含まないランダム 10 ケース。`_bbox_of` の空配列の戻り（`((0,0,0),(0,0,0))`）が変わらないこと |
| `tests/test_height_edit_split.py`（新規） | `MistApp._redraw_height_edit` を偽 self に束ねて呼ぶ（`test_scene_flush.py:45-60` の `_make_app` をそのまま拡張）。① 全内のプール: `<lid>:dim` が `set_layer` されない／本体の `pts is xyz` ② 全外のプール: `<lid>` が `set_layer` されない／`<lid>:dim` の `pts is xyz` ③ 帯が跨ぐプール: 内外の点数が正しい ④ **境界一致**: `z_min` がプールの実測 z 最小と厳密に等しいとき、短絡経路と通常経路（`pool_z` を空 dict にして強制）が**同じ結果**になる |
| `tests/test_scene_plane_order.py`（新規） | vispy の並べ替え規則（`children.sort(key=lambda ch: ch.order)`、安定ソート）を偽ノードで複製し、**`order=10` の板は追加順がどこであっても最後に来る**ことを検証する。冒頭に `test_scene_stride.py:6-14` と同じ断り書き（GL を起こさないので実装と独立に保守が要る／定数は `ui/scene.py` と手で合わせる）を置く |

### 5.5 `CLAUDE.md`

| 箇所 | 直す内容 |
|---|---|
| `:1553-1564`（プレビュー平面の段落） | 「板は `HEIGHT_PLANE_ORDER = 10` で**必ず最後に描く**。点レイヤの `Markers` は `commit_layers` のたびに遅延生成されるため追加順に頼れない。`order` は `parent` 代入**前**に設定すること（vispy の `_draw_order` キャッシュは `children_change` でしか落ちない）」を追記。対策 B を入れたなら「板は `depth_mask=False`、他の visual は `update_gl_state(depth_mask=True)` で必ず戻す（gloo の状態はグローバル）」も |
| `:1120-1128`（`visible_xyz_bounds` の段落） | 「`_visible_masks()` の読み手は **4 つ**」へ。`visible_pool_z_bounds()` を追加 |
| `:1440-1448`（Edit 開始の段落） | 「`visible_xyz_bounds()` の呼び出し元はここ 1 か所きりなので `_xyz_cache` は Edit 初回で必ず冷える。だから列ごと min/max が Edit の体感に直結する」を 1 行 |
| `:1578-1590`（ダークアウトの段落） | 「帯がプールを丸ごと含む／丸ごう外すときは、`visible_pool_z_bounds()` の実測 Z で先に判定して `xyz[idx,2]` の gather ごと省く」を追記。既存の「25ms/1M・140ms/5M」の数字は**分割が実際に走るときの数字**であることを明示 |
| `:1805-1807`（gizmo と板は `_markers` の外、の段落） | 「その 2 つは `order` と `depth_mask` を自前で持つ」を 1 行 |

---

## 6. 作業順

1. **`tests/test_tree_store_minmax.py` を先に書く。** 現状の `_bbox_of` / `_pool_xyz_bounds` で
   通ること（＝リファクタ前に正解を固定する）
2. `core/tree_store.py` に `_xyz_minmax` を入れ、`_bbox_of` と `_pool_xyz_bounds` を差し替え、
   コメント（`:922-923`）を直す。`python -m pytest` 全件通ること
3. `ui/scene.py` の **対策 A のみ**（`HEIGHT_PLANE_ORDER` と `plane.order`。
   `depth_mask=False` はまだ書かない）＋ `tests/test_scene_plane_order.py`
4. **ここでいったん止めて実機で §7 の 1〜4 を確認し、結果を報告すること。**
   透明度の問題がここで直っているかどうかが、以降の判断の入力になる
5. `core/tree_store.py` に `visible_pool_z_bounds()` を追加 ＋
   `tests/test_tree_store_height_edit.py` に 5 ケース追記
6. `main.py` の `_redraw_height_edit` を §4.4.2 のとおり直す ＋
   `tests/test_height_edit_split.py`。`python -m pytest` 全件通ること
7. **（対策 B を入れると決めたら）** `ui/scene.py` の `depth_mask=False` と
   `update_gl_state(depth_mask=True)` ×5 か所を**同じコミットで**入れる
8. `QT_QPA_PLATFORM=offscreen` で `MistApp` が構築できること
9. `CLAUDE.md` を §5.5 のとおり更新
10. 実機で §7 を全部確認

---

## 7. 実機での確認項目

**透明度（対策 A / B）**

1. `height_range` 未適用の状態で **Edit を押し、そのまま下ハンドルを上げて手を離す**。
   帯の下の点が**暗い色で見える**こと（消えないこと）。**これが今回の再現手順そのもの**
2. 同じ状態で上ハンドルを下げ、帯の上の点も暗い色で見えること。**上下で見え方が同じ**こと
3. カメラを回して**真上・斜め上・水平・斜め下・真下**から見る。
   どの向きでも板の向こうの暗い点が透けること
4. Cancel → もう一度 Edit。**1 回目と 2 回目で見え方が変わらない**こと
   （変わるなら対策 A が効いていない）
5. **（対策 B を入れた場合）** 真下から見て**青とオレンジの板が両方見える**こと
6. **（対策 B を入れた場合）** Edit を抜けたあと、通常表示で**奥の点が手前の点を上書きしない**こと
   （`depth_mask` の戻し漏れの検出。近くの個体と遠くの個体が重なる向きで見る）
7. ピボット表示（Set Center の丸と軸）とポリゴン選択の線が、今までどおり見えること

**立ち上がり（対策 C / D）**

8. ロード直後（`_xyz_cache` が冷えている状態）に **Edit を押してから下部バーが出るまでの体感**。
   対策前と比べて短くなっていること。**点数と一緒に秒数を記録する**
9. Hide を 1 回してから Edit を押す（`mask` が差し替わってキャッシュが冷える経路）。同上
10. 個体を 20 個以上ロードした状態で、スライダーを動かして手を離したときの待ち時間。
    **帯の外に丸ごと出ている個体が多いほど速くなっている**はず
11. Apply 後の見え方が従来どおりであること（帯の外が消える）
12. Reset が従来どおり効くこと
13. Esc / Cancel / Apply / アンロード / Close Project の 5 経路で Edit を抜けても
    板と `:dim` が残らないこと

---

## 8. 検討して却下した案（要旨。詳細は `claude/height_clip_edit_polish_decisions.md`）

| 案 | 却下理由 |
|---|---|
| `_get_or_create_marker` を Edit 開始時に全レイヤぶん先回りで呼ぶ | 順序を「生成順の約束」に戻すだけ。`sel:dim` や新規プールで同じ事故が再発する |
| 板を毎回 `parent = None` → 再代入して末尾へ持っていく | 動くが、`children_change` を 2 回起こして `_draw_order` を作り直す。`order` なら宣言 1 回で済む |
| `depth_mask=False` だけ入れて `order` を入れない | 板が点より先に描かれる状況は残る。`depth_mask=False` の板は深度を書かないので点は消えなくなるが、**板が常に点の後ろに回る**（手前にあるのに透けない）。症状が別の形で残る |
| 板を `'additive'` にする | 深度テストごと切れるので必ず最前面に見える。色が加算になって「暗くした点」の意図と衝突する |
| `min(axis=0)` を `np.minimum.reduce(axis=0)` に置換 | 実測で同じ（§3.2）。同じ縮約ループを通る |
| チャンク分割して `axis=0` | 実測で同じ（§3.2）。内側次元 3 の問題はチャンクでは消えない |
| `min(axis=0, where=mask[:,None], initial=inf)` で gather を回避 | 実測で gather 版より遅い（§3.2）。メモリは減るが時間が増える |
| `xyz` を Fortran 順で持つ | 実測では最速（1 M で 1.0 ms）だが、`xyz[rows]` の行 gather が全経路で遅くなる。**データ構造の話**なので Edit 1 か所の都合で決めない |
| 実測を間引きサンプルで済ませる | Z スライダーの上限が実際の最高点より下になり、**最上部の点を帯から外せなくなる** |
| `_redraw_height_edit` で `_draw_cache` を使う | `indices`/`sel_mask` が帯の移動で変わらないため `is` 判定が誤ヒットする（`CLAUDE.md:1584` 付近の既存の決定） |
| 板の前後をカメラ位置（elevation の符号）で並べ替える | 回転中は `set_height_clip_preview` が呼ばれないので、並べ替える口が無い。`depth_mask=False` で足りる |
| Edit 押下中に進行ダイアログを出す | 速くならない。§4.5 の本筋を避けているだけ |

---

## 9. やらないこと

- ダークアウトの色・濃さ（`dim_color` の `factor`）の変更
- 板の色・大きさ・枚数の変更
- ドラッグ中のライブ分割（`docs/height_clip_slider_perf_plan.md` §8 で却下済み）
- `STATIC_BUDGET` / `INTERACTIVE_BUDGET` の変更
- `core/project_store.py`・永続層への変更

---

## 10. 持ち越し

- **`_xyz_cache` をロード時に温める**。`load_source` / `load_tree` の中（進行中ダイアログが
  出ている間）で `_pool_xyz_bounds(key, mask)` を 1 回呼んでおけば、Edit 初回も含めて
  常に温かくなる。対策 C で 5〜7 倍速くなったあとで、まだ足りなければ次の手
- **Edit 入場時のストライド再計算による全再アップロード**。`height_range` を無視すると
  総点数が増えるので `total > _stride_basis` になり、`commit_layers` が全レイヤを
  上げ直す。§7-8 の秒数を見てから判断する
- **Edit 中のドローコール数**（`:dim` でレイヤ 2 倍）。
  `docs/height_clip_slider_perf_plan.md` §10 の持ち越しのまま
- **`_bbox_of` の高速化がインポート時間にどれだけ効くか**。対策 C のついでで入るが、
  インポートは I/O 律速なので測っていない
- `docs/height_clip_keep_selection_plan.md` / `docs/ui_english_labels_plan.md` は未実装のまま

---

## 11. 実装プロンプト（そのまま貼れる）

**モデル: Sonnet / Effort: 高 / ローカル実行（GUI 確認が要る）**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール、dev_20260904）で、
Height Clip の Edit まわりの2件を直す。
仕様は docs/height_clip_edit_polish_plan.md。§番号を根拠として引くこと。

# 原因（調査済み。ここは前提として動かさない）
1. 透明度: vispy の描画順は children を order で安定ソートしただけ（同点は parent 代入順）。
   点レイヤの Markers は _get_or_create_marker が遅延生成するので、height_range 未適用で
   Edit に入ると「板 → あとから :dim の Markers」の順になり、板が深度を書いているせいで
   板の向こうの暗い点が捨てられる。だから板が片側から見ると不透明に見える。Cancel すると
   板が捨てられ次の Edit で末尾に作り直されるので「2回目以降は直る」（§2.1〜§2.5、§3.1）
2. 立ち上がり: TreeStore._pool_xyz_bounds の pts.min(axis=0)/max(axis=0) が主因。
   C連続な (N,3) float32 に対する axis=0 の縮約は、列ごとの縮約より5〜7倍遅い。
   visible_xyz_bounds() の呼び出し元は main.py:1822 の1か所だけなので、_xyz_cache は
   Edit 初回に必ず冷えている（§2.6、§2.7、§3.2）
3. 副因: _redraw_height_edit が帯の位置に関わらず毎回 xyz[idx,2] を gather している。
   Edit 押下直後は帯＝実測全域で必ず全内になる（§3.3）

# 決定事項（動かさない）
- 板は HEIGHT_PLANE_ORDER = 10 で必ず最後に描く。order は plane.parent への代入より
  「前」に設定する。vispy の _draw_order キャッシュは children_change でしか落ちないため（§2.1、§4.1）
- 生成順に依存する書き方（Edit 開始時に全 Markers を先回りで作る等）は採らない（§8）
- depth_mask は「板で False、板以外の visual で True を明示」をセットで入れる。
  片方だけは入れない。gloo の状態はグローバルで、指定しなかったキーは残る（§2.2、§4.2）
  対象は ui/scene.py の :275 :278 :281 :401 :885 の5か所、update_gl_state(depth_mask=True)
- min/max は列ごと（pts[:,i].min()）。axis=0 へ戻さない。np.minimum.reduce も
  チャンク分割も where= も実測で効かない（§3.2、§8）
- _xyz_minmax は core/tree_store.py のモジュール関数にし、_bbox_of と _pool_xyz_bounds の
  両方から呼ぶ。コメント :922-923 は事実と逆なので必ず書き換える（§4.3）
- 全内/全外の短絡は TreeStore.visible_pool_z_bounds()（新規・読み取り専用、_xyz_cache に
  相乗り）で判定する。新しいキャッシュは足さない（§4.4.1）
- 短絡の比較は帯の値を xyz.dtype.type() でキャストしてから行う。float64 のまま比べると
  境界の1点で通常経路と結果がずれる（§4.3、§4.4.2）
- inside = None になるのは n_in == n_total か n_in == 0 のときだけ。
  外側の分岐に n_in == 0 の枝を足すこと（今は idx[~inside] で落ちる）（§4.4.2）
- 外側にも「len(out_rows) == len(xyz) なら xyz をそのまま渡す」ゼロコピー短絡を足す（§4.4.2）
- テストは GL を起こさない。tests/test_scene_flush.py の「偽 self にメソッドを束ねる」手口と
  tests/test_scene_stride.py の「ロジックだけ複製＋冒頭の断り書き」を踏襲する（§5.4）

# 作業（§6 の順に）
1. tests/test_tree_store_minmax.py を先に書き、現状のコードで通ることを確認する
2. core/tree_store.py: _xyz_minmax を追加し _bbox_of と _pool_xyz_bounds を差し替え、
   :922-923 のコメントを直す。pytest 全件通ること
3. ui/scene.py: HEIGHT_PLANE_ORDER と plane.order のみ（depth_mask はまだ書かない）。
   tests/test_scene_plane_order.py を足す
4. **ここでいったん止めて実機で §7 の 1〜4 を確認し、結果を報告すること**
5. core/tree_store.py: visible_pool_z_bounds() を追加。_visible_masks の docstring の
   「3か所」を「4か所」へ。tests/test_tree_store_height_edit.py に §5.4 の5ケース追記
6. main.py: _redraw_height_edit を §4.4.2 のとおり直す。tests/test_height_edit_split.py を足す。
   pytest 全件通ること
7. （対策Bを入れると決まったら）ui/scene.py の depth_mask=False と
   update_gl_state(depth_mask=True) ×5 を同じコミットで入れる
8. QT_QPA_PLATFORM=offscreen で MistApp が構築できること
9. CLAUDE.md を §5.5 の表のとおり更新する
10. 実機で §7 を全部確認し、8・9・10 は点数と秒数つきで報告する

# 触らないもの
core/project_store.py、dim_color の factor、板の色と大きさ、
STATIC_BUDGET / INTERACTIVE_BUDGET、ドラッグ中のデバウンス規則
````
