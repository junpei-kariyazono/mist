# 高さクリップの編集 UI を画面下部のバーへ移す — 実装手順書

対象ブランチ: `dev_20260904` / 作成: 2026-09-22
関連: `docs/height_clip_edit_plan.md`（Edit モードの導入）、
`docs/height_clip_z_bounds_plan.md`（Z スライダーの範囲）、
`docs/height_clip_visible_extent_plan.md`、`docs/ui_english_labels_plan.md`（新規文言は英語）

---

## 0. 何を変えるか

いまの Height Clip は、左パネルの中に「Edit トグル ＋ Z min/Z max の 2 本の QSlider ＋
Apply/Reset」が全部入っている。**Edit を押すまでスライダーが灰色で動かない**ことが
一見して分からず、「壊れている」と読めてしまう。

本書では次の 3 つを行う。

1. 左サイドの常設パネルには **現在の有効範囲・Edit・Reset の 3 つだけ**を残す
   （スライダーと Apply はパネルから消える）
2. Edit を押すと、**3D ビューの中央下に編集用のバーが浮かぶ**（Cyclone Register の
   高さバーに相当）。バーには 1 本のデュアルハンドル・レンジスライダーと Apply / Cancel が乗る
3. **Edit 中はクリップ範囲外の点も描く**。範囲外は元の色を暗く落とした別レイヤで描き、
   範囲内だけが明るく浮かぶようにする

- 対象: `core/format_utils.py` / `core/tree_store.py` / `ui/height_clip_bar.py`（新規） /
  `ui/left_panel.py` / `ui/scene.py` / `main.py` / `tests/` / `CLAUDE.md`
- **データ構造・永続層は一切変わらない。** `core/project_store.py` には触れない。
  `core/tree_store.py` は**読み取り専用の公開 API を 1 つ足すだけ**で、`view_state` の
  意味も `_update_visible_indices` の計算も変えない
- `height_range` の適用（Apply）後の見え方も変わらない。変わるのは
  **UI の置き場所**と、**Edit 中だけの描画**である

---

## 1. 決定事項（ユーザーが決めたこと）

| 項目 | 決定 |
|---|---|
| 下部バーの置き方 | **`scene.canvas.native` の子ウィジェットとして中央下に浮かべる**（オーバーレイ）。3D ビューの大きさもカメラも変わらない |
| スライダーの形 | **1 本のデュアルハンドル・レンジスライダー**（自作 `QWidget`）。帯の内側を明るく塗る |
| Edit 中の範囲外 | **描く**。元の色を暗くした別レイヤ（`dim_color`）で、所属が薄く分かる状態を保つ |
| 左パネルに残すもの | 見出し `Height Clip` ／ 現在の有効範囲テキスト ／ `Edit` ／ `Reset` の 4 つだけ |
| Reset の有効条件 | **Edit の外でも押せる**。押せるのは `height_range` が適用されているときだけ（未適用なら無効） |
| Apply / Cancel の置き場所 | **下部バーのみ**。Edit 中、左パネルの `Edit` ボタンは無効化して `Editing…` と表示する |
| Esc | 従来どおり Cancel と同じ |
| Edit 中の store | **触らない**（従来どおり）。`height_range` は Apply の瞬間だけ動く |
| 新規 UI 文言 | **英語**（`docs/ui_english_labels_plan.md` §1 の決定に合わせる） |

### 1.1 上に付随して本書で決めたこと（根拠は §4・§8）

| 項目 | 決定 | 根拠 |
|---|---|---|
| ダークアウトの更新タイミング | ドラッグ中は更新しない。**ハンドルを離したとき**と、**値が止まって 150 ms 後**の 2 つで 1 回だけ組み直す。プレビュー平面は従来どおり毎ティック追従 | 実測で 1 M 点あたり約 25 ms・5 M 点で約 140 ms かかり、毎ティックでは間に合わない（§4.2） |
| Edit 中に無視するもの | **`height_range` だけ**。eye（`source_visible` / `tree_visible`）と `clip_mask`（Hide・ポリゴンクリップ）は従来どおり効く | 「高さで隠したものだけを一時的に見せる」が要望。Hide した点まで戻ると別機能になる |
| ロード / アンロード中の Edit | `_refresh_view_bounds` の先頭で **Edit を畳む**（`cancel_height_edit()`） | 板の XY と Z 範囲は Edit 開始時の実測に固定されている（`height_clip_edit_plan.md` §1.2）。ロード構成が変わると前提が崩れる |
| スライダーの内部値 | **float のまま**持つ（`HEIGHT_SLIDER_SCALE` は廃止） | `QSlider` を使わなくなるので整数化の理由が消える（§2.1） |
| Edit 中の選択表示 | 選択点も範囲内 / 範囲外で 2 レイヤに分ける（赤 / 暗い赤）。`_selected` 自体は触らない | 既存の「Edit は選択に触れない」（`height_clip_keep_selection_plan.md` §1）を維持したまま、見た目だけ揃える |

---

## 2. 前提（コードを読んで分かったこと）

推測ではなく、`dev_20260904` の現物を読んで確かめた事実。行番号は本書作成時点のもの。

### 2.1 いまの Height Clip グループ

`ui/left_panel.py:394` `_make_height_clip_group()` が組み立てているのは次の 7 個。

| ウィジェット | 行 |
|---|---|
| `QLabel("Height Clip")` | 407 |
| `self._btn_height_edit`（`Edit` / `Cancel`） | 411 |
| `self._lbl_z_min` / `self._slider_z_min` | 417 / 418 |
| `self._lbl_z_max` / `self._slider_z_max` | 422 / 423 |
| `self._btn_height_apply` / `self._btn_height_reset` | 433 / 436 |

`QSlider` は整数しか扱えないので、`HEIGHT_SLIDER_SCALE = 100`（`left_panel.py:72`）で
100 倍して整数化し、読み書きのたびに割っている（`left_panel.py:489-513`）。
自作ウィジェットに替えると、この掛け算・割り算は全部消える。

2 本のスライダーは互いを押す実装になっている（`_on_z_min_slider_changed:489` が
max を、`_on_z_max_slider_changed:502` が min を `blockSignals` して引きずる）。
デュアルハンドル 1 本にすると、この「相手を引きずる」処理は
**ハンドルの位置クランプ 1 か所**に畳める。

### 2.2 Edit の状態機械は `LeftPanel` が 1 人で持っている

`_height_edit` / `_applied_range` / `_z_bounds` の 3 つが状態のすべてで、
すべて `_make_height_clip_group` の中（`left_panel.py:400-402`）で初期化されている。

- 反映点は `_apply_height_edit_state()`（`:447`）**ただ 1 か所**
- 出口は `_end_height_edit(restore)`（`:475`）**ただ 1 つ**で、必ず
  `sig_height_edit_toggled(False)` を出す
- 外から畳む口は `cancel_height_edit()`（`:485`）で、`main.py` の
  `keyPressEvent`（`:1894`）と `_close_project`（`:483`）と
  `set_height_clip_enabled(False)`（`:553`）が呼ぶ

`CLAUDE.md:1294` に「**プレビュー平面が出ている ⇔ `_height_edit is True`**」という
不変条件として明記されている。**この不変条件と唯一の出口は、本書でも壊さない。**
下部バーの表示・非表示も、ダークアウトの ON/OFF も、この 1 本の状態にぶら下げる。

### 2.3 描画はレイヤ単位で色が一様

`PointCloudScene.set_layer(layer_id, xyz, color, point_size)`（`ui/scene.py:250`）は
`color` を 1 つしか取らず、`commit_layers`（`:274`）で
`m.set_data(xyz[::step], face_color=rgba, edge_color=rgba, ...)` と**レイヤ全体に同じ色**を渡す。

つまり **「同じレイヤの中で点ごとに色を変える」手段は今の API に無い**。
範囲外を暗くするには、**レイヤを 2 枚に分けるしかない**（§4.1）。
`face_color` に (N,4) 配列を渡せば頂点ごとに色は付けられるが、
毎回 N×4 の float 配列を作って GPU へ上げることになり、分割より重い（§8）。

レイヤ名は `core/tree_store.py:221` の `layer_id(key)` が `"src:12"` / `"tree:3"` を返す。
`main.py:_redraw`（`:872`）は `candidates`（= `visible_indices`）のキーからこれを作り、
選択点だけ `"sel"` という 1 枚にまとめている（`:930`）。

### 2.4 Edit 中も `height_range` は効いている（＝いま範囲外は見えない）

`_on_height_edit_toggled`（`main.py:1682`）は、**store を一切触らない**。
コメント（`:1708`）に「Edit を押しただけで描画が変わらないようにする」と明記されている。
`view_state["height_range"]` は Apply のときだけ動く（`main.py:1665`）。

その結果、**すでに Apply 済みの帯があると、Edit 中も帯の外は消えたまま**である。
スライダーを広げてもプレビュー平面が外へ動くだけで、点は増えない。
「範囲外も見えてほしい」という今回の要望は、ここが原因。

なお `visible_indices` は `_update_visible_indices`（`core/tree_store.py:817`）で
`clip_mask` → `height_range` の順に絞られる。**行番号は動かない**ので、
Edit 中に `height_range` を無視して描いても、選択マスクもポリゴン選択も一切ずれない。

### 2.5 キャンバス上のオーバーレイには前例がある

`ui/scene.py:210` で `self._pick_label = QLabel(self.canvas.native)` としており、
**vispy の `SceneCanvas` の native ウィジェットに Qt の子ウィジェットを載せる**のは
このリポジトリで既に動いている方法である（Identify の所属ラベル、`show_pick_label:596`）。

ただし `_pick_label` はカーソル位置に置くだけで、**リサイズ追従の仕組みは無い**。
中央下に固定するバーには、ホストのリサイズを拾って置き直す仕掛けが要る（§5.4）。
`_pick_label` は `Qt.WA_TransparentForMouseEvents`（`:220`）でマウスを透過させているが、
バーは**逆に受け取る**（透過させない）。

### 2.6 範囲外も描くには `height_range` を無視した indices が要る

`_visible_masks()`（`core/tree_store.py:861`）が、まさに
「eye ON かつロード済み、`clip_mask` まで適用、`height_range` は除く」という
条件で `(key, mask)` を返す。`visible_xyz_bounds()` がこれを使っている。
docstring に「`_update_visible_indices` の `_add` と同じ絞り込み条件（`height_range` を除く）。
**条件を変えるときは両方を必ず一緒に直すこと**」と書かれている（`:864-866`）。

今回はこの列に 3 つ目の読み手が増えるだけで、条件そのものは変えない。
`np.flatnonzero(mask)` の結果だけが欲しいので、`_vis_cache` と同じ
`is` 判定のキャッシュを 1 本足す（§5.1 ではなく §5.2 の TreeStore 側、詳細は §4.3）。

### 2.7 いまの UI 文言は英語化の途中

`docs/ui_english_labels_plan.md` が未実装で残っている（`core/selection_utils.py` が
無いのと同じく、計画だけの状態）。§4.2 の表に
`left_panel.py:414`「高さクリップを編集（上下のレイヤを表示）」→
`Edit the height clip (shows the layers above and below)` が入っている。

**本書で追加・変更する文言はすべて英語で書く。** 上記のツールチップは本書で
文面ごと置き換わるので、英語化計画の §4.2 からはこの 1 行が落ちる（§5.7）。

---

## 3. UI 仕様

### 3.1 左パネル（常設）

```
────────────────────────
Height Clip            [Edit]
Range: 12.30 – 18.40
                      [Reset]
────────────────────────
```

| 要素 | 仕様 |
|---|---|
| 見出し | `Height Clip`（現状のまま。`font-weight: bold; color: #aaa; font-size: 8pt`） |
| `Edit` | 見出し行の右端（現状の位置のまま、`QPushButton`、`56×20`）。青 `#1e3a4d` |
| 有効範囲ラベル | `Range: 12.30 – 18.40` ／ 未適用なら `Range: off`。`color: #aaa; font-size: 8pt` |
| `Reset` | 見出しの下、幅いっぱいの `QPushButton`。`height_range` が適用されているときだけ有効 |

- **Edit 中**: `Edit` は `setEnabled(False)` にし、テキストを `Editing…` にする。
  ツールチップは `Use the bar at the bottom of the 3D view`
- **Edit 中の `Reset`**: そのまま押せる。押すと解除して Edit も畳む（現状と同じ挙動）
- 何もロードされていないとき: グループごと無効（`set_height_clip_enabled(False)`、現状のまま）

### 3.2 下部バー（`HeightClipBar`）

3D ビューの中央下に浮かぶ。Edit 中だけ表示。

```
┌──────────────────────────────────────────────────────┐
│ Z  12.30  ▐■■■■■■■■■■■■■■■■■■▌  18.40   [Apply] [Cancel] │
└──────────────────────────────────────────────────────┘
```

| 要素 | 仕様 |
|---|---|
| 背景 | `rgba(20, 20, 20, 220)` ／ `border: 1px solid #555` ／ `border-radius: 6px` ／ 内側余白 `8px` |
| 左 | `Z` ラベル、続けて現在の下限（`{:.2f}`、等幅で 6 文字ぶん確保して数字が揺れないようにする） |
| 中央 | `RangeSlider`（伸縮する。最小幅 200px） |
| 右 | 現在の上限（`{:.2f}`）、区切り、`Apply`、`Cancel` |
| 配置 | 幅 = `clamp(ホスト幅 × 0.6, 360, 880)`、高さ = `sizeHint()`、下端から 16px、左右中央 |
| リサイズ | ホスト（`canvas.native`）の `Resize` / `Show` を拾って置き直す（§5.4） |
| ホイール | **受け取らない**（`event.ignore()`）。3D ビューのズームを奪わない |

### 3.3 状態遷移

| いまの状態 | 操作 | 次の状態 | 起きること |
|---|---|---|---|
| 非 Edit | `Edit` を押す | Edit | 実測 → Z 範囲を張り替え → バー表示 → 板表示 → **範囲外込みで再描画** |
| 非 Edit | `Reset` を押す | 非 Edit | `height_range = None`、通常描画、ラベルが `Range: off` に |
| Edit | ハンドルをドラッグ | Edit | 板だけが毎ティック追従（ダークアウトは据え置き） |
| Edit | ハンドルを離す / 150 ms 停止 | Edit | 範囲内・範囲外の分割を組み直して再描画 |
| Edit | `Apply` | 非 Edit | `height_range` を適用、バーと板が消え、通常描画へ |
| Edit | `Cancel` / `Esc` | 非 Edit | 適用中の値へ巻き戻し、バーと板が消え、通常描画へ |
| Edit | `Reset` | 非 Edit | 解除して Edit も畳む |
| Edit | ロード / アンロード | 非 Edit | `_refresh_view_bounds` が Edit を畳む（§1.1） |
| Edit | Close Project | 非 Edit | 現状のまま（`_close_project` が `cancel_height_edit()`） |
| Edit | eye トグル | Edit | Edit は続く。板の大きさは変わらない（現状の仕様どおり）。描画は eye に追従する |

**不変条件（§2.2 の拡張、これを壊さない）**

> プレビュー平面が出ている ⇔ 下部バーが出ている ⇔ 範囲外が描かれている ⇔
> `LeftPanel._height_edit is True`

3 つとも `_apply_height_edit_state()`（バー）と `sig_height_edit_toggled`（板・描画）
だけが切り替える。

### 3.4 レンジスライダーの操作

| 操作 | 挙動 |
|---|---|
| ハンドルをドラッグ | 近い方のハンドルを掴む。`lo > hi` にはならない（相手の位置でクランプ） |
| 溝をクリック | 近い方のハンドルがその位置へ跳ぶ。そのままドラッグに入る |
| 帯（ハンドルの間）をドラッグ | **今回は実装しない**（§9）。掴むのはハンドルだけ |
| ← / → キー | 直近に動かしたハンドルを 1 ステップ（= 範囲幅 / 200）動かす |
| Home / End | 直近に動かしたハンドルを下端 / 上端へ |
| ホイール | 無視してホストへ流す（3D ビューのズーム） |
| ハンドルが重なったとき | クリック位置が重なり位置より左なら下限、右なら上限を掴む |

---

## 4. Edit 中の描画（範囲外のダークアウト）

### 4.1 レイヤ構成

Edit 中だけ、1 プールあたり 2 枚のレイヤを出す。

| レイヤ名 | 中身 | 色 |
|---|---|---|
| `src:12` / `tree:3` | そのプールの**帯の中**の非選択点 | ソース色 / 個体色（現状のまま） |
| `src:12:dim` / `tree:3:dim` | そのプールの**帯の外**の非選択点 | `dim_color(元の色)` |
| `sel` | **帯の中**の選択点 | `SELECTED_COLOR`（現状のまま） |
| `sel:dim` | **帯の外**の選択点 | `dim_color(SELECTED_COLOR)` |

- 非 Edit 時は `:dim` と `sel:dim` を出さない。`set_layer` に空配列を渡せば
  `_pending` / `_active_layers` / `_layer_cache` から自動的に落ちる（`scene.py:257-260`）ので、
  **消すための特別な処理は要らない**
- `_redraw` は先頭で `self.scene.clear_all_layers()` を呼んでいる（`main.py:893`）ので、
  Edit を抜けた直後の 1 回で `:dim` は消える

### 4.2 分割をいつ走らせるか（実測）

帯の内外に分けるには、プールごとに `z` を読んで比較し、2 本の gather コピーを作る。

```python
z = xyz[idx, 2]
hit = (z >= z_min) & (z <= z_max)
pts_in  = xyz[idx[hit]]
pts_out = xyz[idx[~hit]]
```

**実測**（このコンテナ上の numpy。**実機ではない**ので絶対値は参考値。
比と桁だけを判断に使う。float32 (N,3) C-contiguous、5 回の最小値）:

| 点数 | クリップ無し（`idx` が全行） | クリップ有り（`idx` が 70%） |
|---|---|---|
| 1,000,000 | 24.8 ms | 18.7 ms |
| 5,000,000 | 138.6 ms | 108.9 ms |
| 20,000,000 | 562.9 ms | 420.2 ms |

参考に、**z でソートしておいて連続スライスで切り出す**案も測った（毎ティックの
gather を避けられるが、並べ替えた順の gather はキャッシュに当たらない）。
1 M で 22.8 ms、5 M で 234.1 ms、20 M で 1056.7 ms と、
**5 M 以上ではむしろ遅い**うえ、Edit 開始時に `argsort` が 5 M で 681 ms 要る。**却下**（§8）。

さらにこの後に GPU アップロードが乗る（`commit_layers` は 2 組の `Markers` へ
`set_data` する）。測っていないが、5 M 点なら数十 MB の転送になる。

→ **毎ティックの再分割は成立しない。** ドラッグ中は従来どおり板だけを動かし、
分割は「ハンドルを離したとき」と「値が止まって 150 ms 後」だけにする。
150 ms は、キーボード操作やクリック跳びのように release が来ない経路を拾うための保険で、
ドラッグ中は次のティックが来るたびにタイマーを張り直すので**一度も発火しない**。

### 4.3 `TreeStore` に足す読み取り専用 API

```python
def visible_indices_ignoring_height(self) -> dict[PoolKey, np.ndarray]:
    """height_range を無視した visible_indices（Height Clip の Edit 中の描画用）。

    絞り込みは _visible_masks() と同じ（eye + clip_mask まで）。view_state は
    一切変更しない。_novh_cache が `is` 判定で当たる（_vis_cache と同じ規約）。
    """
    out: dict[PoolKey, np.ndarray] = {}
    for key, mask in self._visible_masks():
        xyz = self.pool_xyz(key)
        c = self._novh_cache.get(key)
        if c is not None and c[0] is xyz and c[1] is mask:
            idx = c[2]
        else:
            idx = np.flatnonzero(mask)
            self._novh_cache[key] = (xyz, mask, idx)
        if len(idx):
            out[key] = idx
    return out
```

- `self._novh_cache: dict[PoolKey, tuple] = {}` を `__init__`（`core/tree_store.py:333`
  の `_vis_cache` の隣）に足す
- **`_vis_cache` / `_xyz_cache` を `pop` している 3 か所すべてで一緒に `pop` する**:
  `:741-742`（`unload_source`）、`:782-783`（`unload_tree`）、`:1161-1162`。
  `:956` の `self._vis_cache.clear()` も同様に `clear()` を足す。
  **ここを 1 か所でも忘れると、アンロード後に古い行番号で描く**
- `_visible_masks` の docstring（`:864-866`）の「両方を必ず一緒に直すこと」を
  「3 か所（`_update_visible_indices` / `visible_xyz_bounds` /
  `visible_indices_ignoring_height`）」に更新する

### 4.4 `main.py` 側の分岐

`MistApp` に状態を 1 つ足す。

```python
self._height_edit_range: tuple[float, float] | None = None   # Edit 中の帯。None なら非 Edit
```

`_redraw()`（`main.py:872`）の先頭で分ける。

```python
def _redraw(self):
    if self._height_edit_range is not None:
        self._redraw_height_edit()
        return
    ...  # 以下は現状のまま
```

`_redraw_height_edit()` の骨子:

```python
def _redraw_height_edit(self):
    z_min, z_max = self._height_edit_range
    candidates = self.store.visible_indices_ignoring_height()
    self.scene.clear_all_layers()
    sel_in, sel_out = [], []

    for key, idx in candidates.items():
        kind, ident = key
        xyz = self.store.pool_xyz(key)
        z = xyz[idx, 2]
        inside = (z >= z_min) & (z <= z_max)
        sel_mask = self._selected.get(key)
        hit = None if sel_mask is None else sel_mask[idx]

        color = (ソース/個体の色。現状の :920-926 と同じ分岐)
        for part, suffix, base in ((inside, "", color), (~inside, ":dim", dim_color(color))):
            if hit is None:
                rows = idx[part]
            else:
                rows = idx[part & ~hit]
                s = idx[part & hit]
                if len(s):
                    (sel_in if suffix == "" else sel_out).append(xyz[s])
            self.scene.set_layer(layer_id(key) + suffix, xyz[rows], base,
                                 point_size=POINT_SIZE)

    self.scene.set_layer("sel", np.vstack(sel_in) if sel_in else EMPTY,
                         SELECTED_COLOR, point_size=POINT_SIZE)
    self.scene.set_layer("sel:dim", np.vstack(sel_out) if sel_out else EMPTY,
                         dim_color(SELECTED_COLOR), point_size=POINT_SIZE)
    self.scene.commit_layers()
    self.scene.flush_to_screen()
```

`EMPTY` は `np.empty((0, 3), dtype=np.float32)`。空を渡せばレイヤは自動的に落ちる（§4.1）。

**`_draw_cache` は Edit 中は使わない。** キャッシュのキーは
`(indices, sel_mask)` のオブジェクト同一性（`main.py:902`）で、帯が動いても
どちらも変わらないので、そのまま使うと**古い分割を描き続ける**。
Edit の開始時と終了時に `self._draw_cache.clear()` を呼び、Edit 中は
`_redraw_height_edit` がキャッシュを読み書きしない（上のコードは触っていない）。

**ストライド（LOD）はそのままでよい。** Edit に入ると総点数が増えるので
`commit_layers`（`scene.py:290`）が `total > _stride_basis` で間引きを上げることがある。
これは意図どおり（重くならない）。Edit を抜けて点が減れば、整定タイマー
`_on_stride_settle`（`scene.py:334`）が 400 ms 後に戻す。**追加の手当ては不要。**

### 4.5 色

```python
SCENE_BG_RGB = (0.102, 0.102, 0.102)   # ui/scene.py の bgcolor '#1a1a1a'

def dim_color(rgb, factor=0.3, bg=SCENE_BG_RGB):
    """背景へ向けて寄せた「暗い版」の色を返す（Height Clip の帯の外）。"""
    return [b + (c - b) * factor for c, b in zip(rgb[:3], bg)]
```

単純な乗算（`c * 0.3`）ではなく**背景へ寄せる**のは、暗い色のソースが背景に
沈んで消えるのを避けるため。`PALETTE_COLORS`（`core/tree_store.py:195-211`）は
どれも明るいので実害は小さいが、ユーザーが選べる色である以上、式で担保しておく。
例: `#F16163` → `#5B2F30`、白 `#FFFFFF` → `#5E5E5E`。背景 `#1A1A1A` との差は残る。

点サイズは範囲内・範囲外とも `POINT_SIZE`（`main.py:159` = 1.5）のままにする
（サイズも落とすと、薄い点群で範囲外がほぼ消える）。

---

## 5. ファイル別の変更

### 5.1 `core/format_utils.py`

Qt に依存しない純粋関数だけを置く既存の方針（冒頭 docstring）に従って、
**自作ウィジェットの座標計算をここへ出し、`tests/` から叩けるようにする**。

| 追加する関数 | 役割 |
|---|---|
| `slider_x_at(value, lo, hi, x0, width) -> float` | 値 → 溝の中の x |
| `slider_value_at(x, lo, hi, x0, width) -> float` | x → 値（`lo`/`hi` でクランプ） |
| `nearest_handle(x, x_lo, x_hi) -> str` | `"lo"` / `"hi"`。等距離なら x が左側なら `"lo"` |
| `clamp_handles(lo_val, hi_val, bounds) -> tuple[float, float]` | `lo <= hi` と範囲内を保証 |
| `dim_color(rgb, factor=0.3, bg=SCENE_BG_RGB) -> list[float]` | §4.5 |
| `overlay_bottom_rect(host_w, host_h, hint_h, margin=16, min_w=360, max_w=880, ratio=0.6) -> tuple[int, int, int, int]` | 中央下オーバーレイの `(x, y, w, h)` |
| `format_height_range(applied) -> str` | `"Range: 12.30 – 18.40"` / `"Range: off"` |

- `width <= 0`（まだレイアウトされていない）と `hi <= lo`（退化）を必ず扱う。
  `hi <= lo` のときは `slider_x_at` が `x0` を返し、`slider_value_at` が `lo` を返す
- `SCENE_BG_RGB` はここに定数として置き、`ui/scene.py` の `SceneCanvas(bgcolor=...)` も
  この値を使うようにして二重定義を作らない
- 冒頭 docstring の「関数一覧」に追記する

### 5.2 `ui/height_clip_bar.py`（新規）

```
ui/height_clip_bar.py
  RangeSlider(QWidget)      … デュアルハンドルのレンジスライダー（描画と入力だけ）
  HeightClipBar(QWidget)    … Z ラベル + RangeSlider + Apply/Cancel をまとめたバー
```

**`RangeSlider`**

| メンバ | 内容 |
|---|---|
| 状態 | `_bounds: tuple[float, float]` / `_lo: float` / `_hi: float` / `_active: str \| None`（直近に触ったハンドル） |
| シグナル | `sig_moved(float, float)`（値が動いた）／ `sig_released()`（マウスを離した） |
| 公開 | `set_bounds(lo, hi, values)` / `values() -> tuple[float, float]` |
| 描画 | `paintEvent`: 溝（`#2d2d2d`, 高さ 6px, 角丸）→ 帯（`#4a9eff`）→ ハンドル 2 個（`#ddd`, 幅 10px, 角丸） |
| 入力 | `mousePressEvent` / `mouseMoveEvent` / `mouseReleaseEvent` / `keyPressEvent` / `wheelEvent`（`ignore()`） |
| 計算 | 上の 4 つとも §5.1 の純粋関数を呼ぶだけにする（ウィジェット側に算数を書かない） |

- `setFocusPolicy(Qt.StrongFocus)`（キーボード用）。ただし `Esc` は握らずに
  メインウィンドウへ流す（`keyPressEvent` で `Key_Escape` は `event.ignore()`）
- `setMinimumWidth(200)` / `setFixedHeight(20)`

**`HeightClipBar`**

| メンバ | 内容 |
|---|---|
| シグナル | `sig_preview(float, float)` / `sig_committed(float, float)` / `sig_apply()` / `sig_cancel()` |
| 公開 | `set_bounds(lo, hi, values)`（ラベルも更新） / `values()` |
| デバウンス | `QTimer`（`setSingleShot(True)`, 150 ms）。`sig_moved` で `sig_preview` を出しつつタイマーを張り直し、`sig_released` とタイマー満了の両方で `sig_committed` を出す（張り直し時にタイマーを止めるので二重発火しない） |

- `Apply` / `Cancel` は `QPushButton`（`setFocusPolicy(Qt.NoFocus)`）
- `setAttribute(Qt.WA_StyledBackground, True)` を付けないと、`QWidget` に付けた
  `background-color` が描かれない（子ウィジェットではないトップレベル扱いの落とし穴）

### 5.3 `ui/left_panel.py`

1. `HEIGHT_SLIDER_SCALE`（`:72`）を**削除**。`main.py` からの import は無い（確認済み）
2. `_make_height_clip_group()`（`:394`）を組み直す:
   - `self._slider_z_min` / `_slider_z_max` / `_lbl_z_min` / `_lbl_z_max` /
     `_btn_height_apply` を**削除**
   - `self._lbl_height_range = QLabel(...)` を追加（§3.1）
   - `self._bar = HeightClipBar()` を作り、**このレイアウトには入れない**。
     `self._bar.setVisible(False)`
   - `self._btn_height_reset` は見出しの下に幅いっぱいで置く
3. `LeftPanel.height_clip_bar` を追加（プロパティでもメソッドでもよい）。
   `MistApp._setup_ui` がこれを受け取ってキャンバスへ載せる
4. `_apply_height_edit_state()`（`:447`）を**唯一の反映点のまま**拡張する:
   ```python
   on = self._height_edit
   self._bar.setVisible(on)
   self._btn_height_edit.setEnabled(not on)
   self._btn_height_edit.setText("Editing…" if on else "Edit")
   self._btn_height_edit.setToolTip(
       "Use the bar at the bottom of the 3D view" if on
       else "Edit the height clip (shows the layers above and below)")
   self._btn_height_reset.setEnabled(self._applied_range is not None)
   self._lbl_height_range.setText(format_height_range(self._applied_range))
   ```
   `_btn_height_edit` の QSS は従来の青/赤の 2 種を残し、Edit 中は赤＋無効にする
   （`_DISABLED_QSS` と同じ理由で、`:disabled` を自分の stylesheet に含めること）
5. スライダー由来のスロット `_on_z_min_slider_changed` / `_on_z_max_slider_changed`
   （`:489` / `:502`）を**削除**し、バーからの中継に置き換える:
   ```python
   self._bar.sig_preview.connect(self.sig_height_range_preview.emit)
   self._bar.sig_committed.connect(self.sig_height_range_committed.emit)
   self._bar.sig_apply.connect(self._on_height_apply_clicked)
   self._bar.sig_cancel.connect(self.cancel_height_edit)
   ```
6. **シグナルを 1 つ足す**: `sig_height_range_committed = pyqtSignal(float, float)`
7. `_on_height_apply_clicked`（`:515`）: 値の取得を `self._bar.values()` に変える。
   残りは現状のまま（`_applied_range` 更新 → `_end_height_edit(restore=False)` →
   `sig_height_range_changed`）
8. `_on_height_reset_clicked`（`:522`）: 現状のまま（Edit 外から呼ばれても成り立つ）
9. `set_height_bounds`（`:528`）: `blockSignals` の作法ごと `self._bar.set_bounds(...)` に置き換え、
   最後に `_apply_height_edit_state()` を呼んで Reset の有効状態とラベルを更新する
10. `_begin_height_edit`（`:464`）: `sig_height_range_preview.emit(...)` に渡す値を
    `self._bar.values()` から取る。**`sig_height_edit_toggled(True)` を先に出す順序は変えない**
    （`main` 側がここで実測して `set_height_bounds` を呼ぶため、`height_clip_edit_plan.md` §3.2）
11. ファイル冒頭の「関数一覧」docstring を更新する

### 5.4 `ui/scene.py`

1. `SCENE_BG_RGB` を `core.format_utils` から import し、`SceneCanvas(bgcolor=...)` に使う
2. オーバーレイの置き直しを足す:
   ```python
   class _BottomOverlayPlacer(QObject):
       """ホストのリサイズに合わせて、子ウィジェットを中央下へ置き直す。"""
       def __init__(self, host, widget, margin=16):
           ...
       def eventFilter(self, obj, event):
           if obj is self._host and event.type() in (QEvent.Resize, QEvent.Show):
               self.place()
           return False
       def place(self):
           x, y, w, h = overlay_bottom_rect(
               self._host.width(), self._host.height(),
               self._widget.sizeHint().height(), self._margin)
           self._widget.setGeometry(x, y, w, h)
           self._widget.raise_()
   ```
3. 公開 API を 2 つ:
   - `attach_bottom_overlay(widget, margin=16)` — 親を `canvas.native` にし、
     `_BottomOverlayPlacer` を作って `installEventFilter`。参照をインスタンスに保持する
     （`QObject` を捨てるとフィルタが外れる）
   - `place_bottom_overlay()` — 外から置き直させる（バーを `show()` した直後に呼ぶ）
4. `Plane` の色・`set_height_clip_preview` は**変更しない**
5. ファイル冒頭の「関数一覧」docstring に 2 つの公開 API を追記する

> `QOpenGLWidget` の上に Qt の子ウィジェットを重ねるのは `_pick_label`（`:210`）で
> 既に動いている（§2.5）。`raise_()` を置き直しのたびに呼ぶのは、
> `_pick_label` が後から `raise_()` される（`:604`）ため。

### 5.5 `main.py`

1. `self._height_edit_range: tuple[float, float] | None = None` を `__init__`（`:182` の
   `_clip_xy_bounds` の隣）に追加
2. `_setup_ui`（`:222`）: `splitter.addWidget(self.scene.canvas.native)`（`:244`）の後に
   ```python
   self.scene.attach_bottom_overlay(self.panel.height_clip_bar)
   ```
3. 配線に 1 本追加（`:295` 付近）:
   ```python
   p.sig_height_range_committed.connect(self._on_height_range_committed)
   ```
4. `_on_height_edit_toggled`（`:1682`）:
   - `active=False` の枝で `self._height_edit_range = None` →
     `self._draw_cache.clear()` → `self._redraw()` を足す（板消し・`_clip_xy_bounds` は現状のまま）
   - `active=True` の枝で、`set_height_bounds` の直後に
     ```python
     self._height_edit_range = applied if applied is not None else (z_lo, z_hi)
     self._draw_cache.clear()
     self._redraw()
     self.scene.place_bottom_overlay()
     ```
   - 実測できずに `cancel_height_edit()` する枝（`:1702`）は**そのまま**。
     `cancel` 側が `toggled(False)` を出して後始末が走る
5. `_on_height_range_preview`（`:1714`）: 先頭で `self._height_edit_range = (z_min, z_max)`。
   板の更新は現状のまま（**ここでは再描画しない**）
6. `_on_height_range_committed`（新規）:
   ```python
   def _on_height_range_committed(self, z_min: float, z_max: float):
       """スライダーから手が離れた（または値が止まった）ときだけ、帯の内外を描き分け直す。"""
       if self._height_edit_range is None:
           return
       self._height_edit_range = (z_min, z_max)
       self._redraw()
   ```
7. `_redraw`（`:872`）の先頭に §4.4 の分岐、`_redraw_height_edit`（新規）を足す
8. `_refresh_view_bounds`（`:664`）の先頭に `self.panel.cancel_height_edit()` を足す（§1.1）
9. `_on_height_range_changed`（`:1664`）/ `_on_height_range_reset`（`:1673`）:
   `self._height_edit_range = None` を足す（Apply / Reset は `_end_height_edit` を
   通るので `toggled(False)` 経由でも消えるが、**順序に依存させない**）
10. `keyPressEvent`（`:1894`）/ `_close_project`（`:479`）は**変更不要**。
    どちらも `panel.cancel_height_edit()` を通っている
11. ファイル冒頭の「関数一覧」docstring を更新する

### 5.6 `tests/`

QApplication を立てない既存方針を守り、`core/` だけを叩く。

| ファイル | ケース |
|---|---|
| `tests/test_format_utils.py`（既存に追記） | `slider_value_at` / `slider_x_at` が往復すること（誤差 1e-9）。`width=0` と `hi<=lo` で例外を出さないこと。`nearest_handle` の等距離・重なり。`clamp_handles` が `lo>hi` を直すこと。`dim_color` が背景へ寄ること（各成分が元と背景の間にある）。`overlay_bottom_rect` が中央・下端 margin・`min_w`/`max_w` のクランプを守ること。`format_height_range(None) == "Range: off"` |
| `tests/test_tree_store_height_edit.py`（新規） | `visible_indices_ignoring_height()` が (1) `height_range` を適用しても結果が変わらない (2) eye OFF のプールを含まない (3) `clip_mask` で Hide した行を含まない (4) 同じ状態で 2 回呼ぶと**同じ配列オブジェクト**を返す（`is` 判定のキャッシュ） (5) `unload_source` の後に古い結果を返さない、を確かめる |

`_novh_cache` の (4)(5) は §4.3 の「pop を忘れると壊れる」への保険なので、必ず入れる。

### 5.7 `CLAUDE.md`

| 節 | 直すこと |
|---|---|
| `:122` `ui/left_panel.py` の説明 | Height Clip の中身がスライダー 2 本ではなくなったこと、バーが別ファイルにあること |
| `:669` `ui/scene.py` の説明 | `attach_bottom_overlay` / `place_bottom_overlay` を追記 |
| `:63` `format_utils.py` の説明 | 追加した 7 関数 |
| `:1019` / `:1346` `visible_xyz_bounds` の説明 | 読み手が 3 つになったこと |
| `:1284-1412` "Height clip" 節 | **本書の §3 と §4 に合わせて書き直す**。とくに「不変条件」（`:1294`）を §3.3 の 4 つ組に拡張し、`HEIGHT_SLIDER_SCALE` の記述（`:1286`）を削る |
| 新規 | `ui/height_clip_bar.py` の項を `ui/` の一覧に追加 |

`docs/ui_english_labels_plan.md` §4.2 の `left_panel.py:414` の行は、本書で文面ごと
置き換わるので**その表から落とす**（英語化を先に実装した場合は、こちらが上書きする）。

---

## 6. 実装手順

1. `core/format_utils.py` に §5.1 の 7 関数と `SCENE_BG_RGB` を足し、
   `tests/test_format_utils.py` を先に書いて通す（ここだけで GUI 無しに固められる）
2. `core/tree_store.py` に `visible_indices_ignoring_height()` と `_novh_cache` を足す。
   **`pop` / `clear` の 4 か所（`:741` `:782` `:956` `:1161`）を同じコミットで直す**。
   `tests/test_tree_store_height_edit.py` を書いて通す
3. `ui/height_clip_bar.py` を新規作成する（§5.2）。算数は §5.1 の関数を呼ぶだけにする
4. `ui/scene.py` に `_BottomOverlayPlacer` と 2 つの公開 API を足す（§5.4）
5. `ui/left_panel.py` を §5.3 のとおり組み直す。この時点で
   `python -c "import ui.left_panel"` が通ること
6. `main.py` を §5.5 のとおり直す。**`_redraw_height_edit` は最後**に入れる
   （先に UI だけ動かして、Edit 中の描画は従来どおりという状態で一度確認できる）
7. `python -m pytest` が全件通ること。ヘッドレス（`QT_QPA_PLATFORM=offscreen`）で
   `MistApp` が構築できること
8. §7 の手動確認
9. `CLAUDE.md` を §5.7 のとおり更新する

---

## 7. 手動確認

1. **起動直後** — プロジェクトを開く前、Height Clip グループ全体がグレー。
   `Range: off`。`Edit` も `Reset` も押せない
2. **ロード後** — `Edit` が押せる。`Reset` は**押せない**（まだ適用していないので）
3. **Edit を押す** — 画面中央下にバーが出る。左パネルの `Edit` が `Editing…` で無効。
   3D ビューの大きさ・見えている範囲・カメラが**変わらない**（オーバーレイなので）
4. **範囲外が出る** — 先に Apply して帯を狭めた状態から `Edit` を押す。
   **帯の外の点が暗い色で現れる**。どのソース / 個体かが暗いなりに見分けられる
5. **ドラッグ** — ハンドルを掴んで動かす。板が滑らかに追従する。
   ドラッグ中は暗い点の境目は動かない。**手を離した瞬間に境目が追いつく**
6. **クリック跳び** — 溝の何もない所をクリック。近い方のハンドルが跳び、
   離さずにドラッグへ入れる。離さないまま 0.2 秒ほど止めると境目が追いつく
7. **ハンドルを重ねる** — 下限を上限まで押し上げる。追い越さない。
   重なった状態から左をクリックすると下限、右をクリックすると上限が動く
8. **キーボード** — ハンドルを 1 度動かしてから ← → 。1 ステップずつ動き、
   離した瞬間ではなく**150 ms 後**に境目が追いつく
9. **ホイール** — バーの上でホイールを回すと**3D ビューがズームする**（バーが食べない）
10. **Apply** — バーと板が消え、`Editing…` が `Edit` に戻り、
    左パネルが `Range: 12.30 – 18.40` になり、`Reset` が押せるようになる。
    暗い点が消えて通常の見え方になる
11. **Cancel** — 大きく動かしてから `Cancel`。バー・板・暗い点が消え、
    点群の見え方が Edit 前に戻る。ラベルも変わらない
12. **Esc** — Edit 中に `Esc`。Cancel と同じ結果。**バーにフォーカスがある状態でも効く**
    （§5.2 の `Key_Escape` の `ignore()`）
13. **Reset を Edit 外から** — Apply 済みの状態で、`Edit` を押さずに `Reset`。
    クリップが解除され、`Range: off` になり、`Reset` が再び無効になる
14. **ウィンドウのリサイズ** — Edit 中にウィンドウを横に伸縮。バーが中央下に留まり、
    幅が追従する。右パネルのスプリッタを動かしても同じ
15. **eye トグル** — Edit 中に右パネルの eye を切る。消したプールの点が
    明るい方からも暗い方からも消える。板の大きさは変わらない
16. **ロード / アンロード** — Edit 中に右パネルからアンロード。
    **Edit が畳まれ**、バー・板・暗い点がすべて消える（§1.1）
17. **Close Project** — Edit 中に Close Project。バーが残らない
18. **大きい点群** — 5 M 点以上ロードして Edit。ドラッグがカクつかないこと。
    手を離してから暗い点が追いつくまでの待ちが許容範囲か（**ここが今回の最大の賭け**。
    待ちが長すぎるなら §10 の「間引いた点だけで先に切り替える」へ進む）
19. **ポリゴン選択との併用** — 選択した状態で Edit。
    帯の中の選択点が赤、帯の外の選択点が**暗い赤**で出る。Apply 後の選択点数が現状と変わらない

---

## 8. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| 下部バーをレイアウトで 3D ビューの下に足す | Edit の開始 / 終了のたびにキャンバスが縮む / 伸びる。ビューポートのアスペクトが変わって見ている絵が動く。オーバーレイなら 3D 側は一切変わらない |
| バーを枠なしの独立ウィンドウにする | 移動・前面維持・マルチモニタの面倒が増える。子ウィジェットなら置き直しは `resizeEvent` 1 本で済む |
| 現行の 2 本 `QSlider` をそのまま下部へ移す | 「有効範囲」という 1 つの量を 2 本のバーで表すのは読み取りづらい。帯を塗れないので、今回の「範囲外をダークアウト」と見た目が対応しない |
| `Edit` ボタンを Edit 中も `Cancel` として押せるままにする（現状維持） | バーに `Cancel` が出るので出口が 2 つになる。左右に目線が散るのと、「`Editing…` と出ているボタンを押すと取り消される」という読み違いが起きる。出口はバーと `Esc` に絞る<br>**2026-09-22 追記**: ユーザー判断によりこの却下を覆した。ボタンのテキストを実際に `Cancel` に変えることで「見た目と裏腹に押すと取り消される」という読み違いの理由は解消するとし、「出口が2つになる」点は左パネルから即キャンセルできる利便性を優先して許容。バー側の `Cancel` は削除せず両立させる。`ui/left_panel.py: _apply_height_edit_state` 参照、CLAUDE.md にも反映済み |
| 範囲外を単色グレー 1 レイヤでまとめる | レイヤ数は減るが、帯の外がどのソース / 個体か全く分からなくなる。分離作業の途中で「上の方は別の木」を確認したい場面が潰れる |
| `Markers.set_data(face_color=(N,4) 配列)` で点ごとに色を変える | 分割よりも重い。N×4 の float 配列を毎回作って GPU へ上げることになり、gather コピー 2 本より確実に大きい。`commit_layers` の「内容が同じならアップロードしない」短絡（`scene.py:297`）も効かなくなる |
| 帯の外を明るいまま残し、板だけで示す | いまと同じ（帯の外は `height_range` で消えている）。要望が満たせない |
| z でソートした配列を持ち、帯を連続スライスで切り出す | §4.2 の実測で 5 M 以上ではむしろ遅い（並べ替えた順の gather がキャッシュに当たらない）。加えて Edit 開始時の `argsort` が 5 M で 681 ms |
| ドラッグ中も毎ティック分割し直す | §4.2 の実測で 1 M でも 25 ms、5 M で 140 ms。GPU アップロードも乗るので、ドラッグが確実にカクつく |
| Edit 中に `store.set_height_range(None)` して全点を描く | store を触った瞬間に `_update_visible_indices` が走り、`visible_indices` が変わる。ポリゴン選択・個体作成・エクスポートが Edit 中だけ別の集合を見ることになる。**Edit は描画だけの状態**という現在の設計（`main.py:1708`）を壊す |
| Edit 中に eye や `clip_mask` も無視して全点を出す | Hide した点まで戻ると「Hide が効いていない」ように見える。無視するのは `height_range` だけにする |
| ロード / アンロード時に板と Z 範囲を測り直して Edit を続行する | 操作中に板の大きさとハンドルの対応が変わって「暴れる」。`height_clip_edit_plan.md` §6 で同じ理由により却下済み。畳む方が一貫する |
| `HEIGHT_SLIDER_SCALE` を残して整数で持つ | `QSlider` を使わなくなるので整数化の理由が消える。掛けて割る往復がそのまま丸め誤差の温床になる |

---

## 9. やらないこと

- **帯（ハンドルの間）を掴んで平行移動**。あると便利だが、掴み分けの判定が増えるわりに
  「両方を同じだけ動かす」は Apply 後に `Edit` からやり直しても大差ない。§10 に回す
- **Z 軸の目盛り・ヒストグラム**をバーに描くこと（点の Z 分布を出すと選びやすいが、
  Edit 開始時に全点の Z をビン詰めする実測が別途要る）
- **キーボードショートカットで Edit をトグル**すること（`height_clip_edit_plan.md` §8 のまま持ち越し）
- **板に Z 値のラベルを重ねる**こと（同上）
- `docs/height_clip_keep_selection_plan.md`（Apply 後も選択を残す）の実装。
  **未実装のまま**であり、本書は現状（`main.py:1666` の `self._selected = {}`）を前提にしている。
  先にあちらを実装しても、本書の変更点とは衝突しない（触る行が違う）
- `docs/ui_english_labels_plan.md` の実装。本書は**新規・変更ぶんだけ**英語で書く

---

## 10. 持ち越し

- **大きい点群での待ち時間**（§7-18）。許容できないなら、
  「手を離した直後はまず `INTERACTIVE_BUDGET` に間引いた点だけで切り替え、
  400 ms 後の整定で全点に戻す」という二段構えが次の手。
  `scene.py` の LOD バッファ（`_lod_markers`）と整定タイマー（`_on_stride_settle`）が
  既にあるので、`commit_layers` に「LOD だけ先に上げる」経路を足す形になる
- **帯の平行移動**（§9）
- **バーの位置をユーザーが動かせるようにする**（ドラッグで上下）。
  下端 16px 固定で不足かどうかは実機で見てから
- **`Set Center` / `Set Pivot` の不統一**（`ui/left_panel.py:369` / `:629`）。
  `docs/ui_english_labels_plan.md` §11 の持ち越しのまま。本書では触らない

---

## 11. 実装プロンプト（そのまま貼れる）

**モデル: Sonnet / Effort: 高 / ローカル実行（GUI 確認が要る）**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール、dev_20260904）で、
Height Clip の編集 UI を「左パネルは常設の最小表示、編集は 3D ビュー中央下の
オーバーレイバー」に作り替え、Edit 中はクリップ範囲外の点も暗い色で表示する。
仕様は docs/height_clip_bottom_bar_plan.md。§番号を根拠として引くこと。

# 決定事項（動かさない）
- 下部バーは scene.canvas.native の子ウィジェット（オーバーレイ）。
  レイアウトで 3D ビューの下に足さない。3D ビューの大きさは変えない（§1、§8）
- スライダーはデュアルハンドル 1 本の自作 QWidget。QSlider は使わない。
  HEIGHT_SLIDER_SCALE は削除し、値は float のまま持つ（§1.1、§5.3）
- 左パネルに残すのは 見出し / Range ラベル / Edit / Reset の 4 つだけ。
  Apply と Cancel はバーにだけ置く。Edit 中は左の Edit ボタンを
  setEnabled(False) + "Editing…" にする（§3.1）
- Reset は Edit の外でも押せる。押せるのは height_range が適用されているときだけ（§1）
- Edit 中も store は触らない。set_height_range を呼ぶのは Apply / Reset だけ（§8）
- Edit 中に無視するのは height_range だけ。eye と clip_mask は効いたまま（§1.1）
- 範囲外のダークアウトは「元の色を背景へ寄せた色の別レイヤ」。
  単色グレーにまとめない。face_color の (N,4) 配列は使わない（§4.1、§8）
- 分割の再計算はドラッグ中に走らせない。ハンドルを離したときと、
  値が止まって 150ms 後だけ。プレビュー平面は従来どおり毎ティック追従（§1.1、§4.2）
- 「プレビュー平面が出ている ⇔ バーが出ている ⇔ 範囲外が描かれている ⇔
  LeftPanel._height_edit is True」を不変条件として保つ。Edit の出口は
  _end_height_edit 1 つのまま（§2.2、§3.3）
- 新しく足す・書き換える UI 文言はすべて英語（§1、§2.7）
- ウィジェットの座標計算は core/format_utils.py の純粋関数に出し、
  tests/ から QApplication 無しで叩けるようにする（§5.1）

# 作業（§6 の順に）
1. core/format_utils.py に SCENE_BG_RGB と §5.1 の 7 関数を追加。
   先に tests/test_format_utils.py を書いて通す
2. core/tree_store.py に visible_indices_ignoring_height() と _novh_cache を追加。
   **_vis_cache/_xyz_cache を pop/clear している 4 か所（741・782・956・1161）を
   同じコミットで直す**。_visible_masks の docstring の「両方」を「3 か所」に更新。
   tests/test_tree_store_height_edit.py を新規に書いて通す（§5.6 の 5 ケース）
3. ui/height_clip_bar.py を新規作成（RangeSlider と HeightClipBar、§5.2）
4. ui/scene.py に _BottomOverlayPlacer と attach_bottom_overlay /
   place_bottom_overlay を追加（§5.4）
5. ui/left_panel.py を §5.3 の 11 項目のとおり組み直す
6. main.py を §5.5 の 11 項目のとおり直す。_redraw_height_edit は最後に入れる
7. python -m pytest が全件通ること。QT_QPA_PLATFORM=offscreen で MistApp が
   構築できること
8. CLAUDE.md を §5.7 のとおり更新する。各ファイル冒頭の「関数一覧」docstring も
   忘れずに更新する

# 確認
- python -m pytest が全件通る。既存テストを直さないと通らないものがあったら、
  直す前にそのテストが何を保証していたかを報告する
- §7 の手動確認 19 項目を順に実行する。とくに
  項目 4（Apply 済みの帯から Edit に入ると範囲外が暗く現れる）、
  項目 5（ドラッグ中は境目が動かず、離すと追いつく）、
  項目 9（バーの上のホイールが 3D ビューに届く）、
  項目 16（アンロードで Edit が畳まれる）、
  項目 18（5M 点以上での待ち時間）

# 報告
- 変えたファイルと行番号、追加したテスト名
- 手動確認の結果。項目 18 の待ち時間を秒で（ロードした点数も添えて）
- QOpenGLWidget の上に子ウィジェットを重ねた結果、描画の乱れ（バーの下に
  3D が描き込まれる・バーがちらつく等）が出たかどうか。出たなら現象をそのまま
- 手順書と違う判断をした箇所とその理由
````
