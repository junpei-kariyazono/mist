# ロード済みパネルの目アイコン（表示/非表示）を即時反映にする

ロード済みパネルの目アイコンを押してから 3D ビューに反映されるまで、点群が多いほど
はっきり待たされる。**1 回のトグルで、表示中の全レイヤーが GPU へ再アップロードされている**
のが主因である。これを **アップロード 0 回・CPU 側もほぼ 0** にする計画。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）には一切触らない。** `.npy` も開かない
- **見える結果は変えない。** 変えるのは「同じ絵を出すためにどれだけ作り直すか」だけ
  （唯一の例外は §4.3 のストライド整定。これも**品質が上がる方向にしか動かない**）
- 変更は **`core/tree_store.py` / `ui/scene.py` / `main.py` の 3 ファイル**。
  `ui/right_panel.py` / `ui/loaded_tree.py` / 各ダイアログは 1 行も触らない
- **新しいシグナルも新しい公開 API も増やさない。** `commit_layers()` の引数も増やさない
- この計画は `docs/load_progress_plan.md` §8「将来の余地」に積まれていた
  「ストライド変更時の全再アップロードを避ける」の回収である

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| **実機で計測済み（§3.1）** | 総点数 63.8M・表示中 59.3M で **1 クリック 1.32〜1.89 秒**。**29,144 点（全体の 0.05%）を消すだけでも 1.32 秒**かかる ―― つまり主因は「変化量に比例する処理」ではなく、**変化量と無関係に毎回かかる固定費**である |
| 主因（毎回かかる固定費、合計 約 1.1〜1.3 秒） | (a) `_redraw()` の `xyz[non_sel]` gather コピー **約 780 ms**（§2.3）、(b) `commit_layers()` のキャッシュ判定 `np.array_equal` **約 275 ms**（§2.4。**アップロードしないと決めるためだけに**払っている）、(c) `_update_visible_indices()` の全プール `flatnonzero` **約 150 ms**（§2.2） |
| 副因（断続的なスパイク、+約 350 ms） | **ストライドが「表示中の総点数」から決まる**ため、**約 100 万点以上のプールを触ると `lod_step` が動いて全レイヤーが再アップロード**される（§2.5）。計測では 4 回中 2 回で発火し、`commit` が 275 → 625 ms に跳ねた |
| 主因の対処 | **「配列は差し替える、in-place で書き換えない」**という 1 本の不変条件を入れ、3 段のキャッシュをすべて**オブジェクト同一性（`is`）**で判定する（§4.1・§4.4）。(a)(b)(c) がまとめて消える |
| 副因の対処 | ストライドを**粘着（sticky）**にする。`commit_layers()` は自分が前回使った基準点数を覚え、**予算を割るときだけ上げる**。下げるのは整定タイマーだけ（§4.2） |
| 実装順 | **§4.4 のキャッシュを先、§4.2 のストライドを後。** 効果が大きいのは前者で、後者だけ入れてもスパイクが消えるだけ（§9） |
| 到達点 | `store` / `gather` / `commit` がいずれも数 ms 級になり、残るのは `paint` **約 185 ms**（7.4M 点を 1 フレーム描く実コスト）。**1.32〜1.89 秒 → 約 0.2 秒、7〜9 倍**。`paint` のさらなる短縮はこの計画の範囲外（§7） |
| 品質の担保 | 描画が止まって 400 ms 後に 1 度だけストライドを組み直す整定タイマーを `PointCloudScene` 内に持つ。**表示中の点数が基準の 1/2 以下になったときだけ**動く（ヒステリシス、§4.3） |
| 整定の描画 | `flush_to_screen()`（同期 `repaint`）ではなく `canvas.update()`（非同期）。クリックの 400 ms 後に UI を止めない（§4.3） |
| 目トグル専用の API | **足さない。** `_redraw()` を単一経路のまま速くする（§1.2） |
| `commit_layers()` の引数 | **増やさない。** ストライド基準は `PointCloudScene` が自分の `_pending` から決める（LOD は「クラス内部で完結」という既存の世界観のまま、`ui/scene.py` 冒頭コメント §29 行目） |
| `flush_to_screen()` | **触らない。** `_redraw()` 末尾の同期 `repaint` はそのまま（`docs/load_progress_plan.md` の成果を壊さない） |
| パネル再構築 | **今回はやらない。** 目アイコン経路（`_on_source_visibility`）はそもそもパネルを作り直していない。作り直すのはテーブル経由とヘッダの全表示だけ（§7） |
| 52 → 56 バイト | `docs/load_progress_plan.md` §2.3 の「52 バイト/点」は **`a_symbol` を数え落としている**。ピン止めされた `vispy==0.16.2` の実装は 14×float32 = **56 バイト/点**（§2.6）。この計画で直す |
| テスト | `core/` 3 本（`_vis_cache` の同一性・clip の差し替え）＋ `ui/scene.py` 相当 3 本（粘着ストライド）を GL 抜きで。既存 `tests/test_scene_flush.py` は壊さない（§5.6） |

### 1.0 計測が示した核心：**消した量と時間が無関係**

§3.1 の実機計測でいちばん効いた 1 行がこれである。

| 操作 | 増減した点数 | かかった時間 |
|---|---|---|
| 4,472,143 点を消す | 全体の **7.5%** | 1,762 ms |
| **29,144 点を消す** | 全体の **0.05%** | **1,322 ms** |

**150 倍の差があるのに、時間は 1.3 倍しか違わない。**
つまり「消したプールを描画から外す」仕事はほぼ無料で、
**時間のほとんどは「残っている 59M 点を毎回まるごと作り直している」ぶん**である。

内訳もそのとおりで、`gather`（残り全プールの丸ごとコピー）と
`commit` の `np.array_equal`（残り全レイヤーの全要素比較）だけで約 1.05 秒。
**この 2 つは「何も変わっていないことを確認するため」だけに払われている。**
§4.4 の 3 段キャッシュはここを狙い撃ちにする。

### 1.1 なぜ大きいプールを触ると全部が再アップロードになるのか

`ui/scene.py: commit_layers()` の現行:

```python
total = sum(len(xyz) for xyz, _, _ in self._pending.values())
static_step = 1 if total <= STATIC_BUDGET else -(-total // STATIC_BUDGET)
lod_step    = 1 if total <= INTERACTIVE_BUDGET else -(-total // INTERACTIVE_BUDGET)
self._lod_needed = lod_step > 1

for layer_id, (xyz, rgba, point_size) in self._pending.items():
    cached = self._layer_cache.get(layer_id)
    if (cached is not None and cached[1] == rgba and cached[2] == point_size
            and cached[3] == static_step and cached[4] == lod_step
            and np.array_equal(cached[0], xyz)):
        continue                       # ← ここに入れば再アップロードなし
    ...
```

`_pending` には **表示中のレイヤーしか入らない**（`_redraw()` は `visible_indices` を
回すだけなので、目を消したプールは `set_layer()` されない）。したがって `total` は
**目を 1 つ消すたびに減る**。そして

```
lod_step = ceil(total / INTERACTIVE_BUDGET)      # INTERACTIVE_BUDGET = 1,000,000
```

は 100 万点刻みの粗い階段なので、**500 万点のソースを 1 件消せば lod_step は 5 段動く**。
`lod_step` が変われば上の `and cached[4] == lod_step` が偽になり、
**残っている全レイヤーが `continue` に入れず、静止用と LOD 用の 2 本とも作り直される**。

- 消した 1 件のぶんだけ軽くなるはずの操作が、**残り全部の再アップロード**になっている
- 点群が多いほど `total` が大きく、残るレイヤーも多いので、**如実に遅くなる**
- `STATIC_BUDGET`（800 万）側は階段が粗いので変わらないこともあるが、
  `INTERACTIVE_BUDGET`（100 万）側は **総点数が 100 万を超えていれば実質毎回変わる**

`docs/load_progress_plan.md` §2.4 が「たくさんロードしているときほど最後の 1 件が遅い
という体感があるならこれである（今回は直さない）」と書いて先送りしたのと同じ罠が、
ロード時ではなく**目トグルという毎秒押される操作**で踏まれている。

### 1.2 なぜ「目トグル専用の O(1) API」を足さないのか

`scene.set_layer_visible(layer_id, bool)` を足して `_on_source_visibility` から
直接叩けば確かに最速になる。それでも足さない理由は 3 つ:

1. **レイヤーの可視状態を決める場所が 2 つになる。** 現行は
   `_apply_layer_visibility()`（`_active_layers` × `_lod_active` × `_lod_needed`）が
   唯一の決定点で、`CLAUDE.md` も「`clear_all_layers()` / `set_layer()` + `commit_layers()` /
   `discard_all_layers()` 以外でレイヤーを触るな」と明記している。近道を 1 本通すと、
   次に選択やクリップが絡んだときに「目は消えているのに `sel` レイヤーだけ残る」類の
   不整合が入り込む
2. **選択が絡むと近道が使えない。** `_on_source_visibility` は `self._selected = {}` で
   選択を捨てる。選択が入っていた場合、他レイヤーは「プール − 選択」から「プール全体」へ
   内容が変わるので、結局 `_redraw()` が要る。近道は「選択が元から空のときだけ有効」という
   条件付きになり、条件を書き間違えたときに**古い絵が残る**
3. **§4 をやれば `_redraw()` 自体が O(レイヤー数) になる。** 目トグル 1 回の仕事は
   「dict を 20 個ぶん引いて `is` を 20 回比較して、`.visible` を 40 個立てて 1 フレーム描く」
   になる。近道を足す動機がそもそも消える

**単一経路のまま速くする。** これがこの計画の基本方針である。

---

## 2. 現状の構造（コードで確認した事実）

行番号は現在の作業ツリー（`dev_20260904`）時点。

### 2.1 目トグルの呼び出し経路は 3 本ある

| 経路 | 発火元 | main のハンドラ | パネル再構築 |
|---|---|---|---|
| ロード済みパネルの行の目 | `ui/loaded_tree.py:563` `sig_source_visibility` / `sig_tree_visibility` | `_on_source_visibility` (`main.py:1173`) / `_on_tree_visibility` (`main.py:1400`) | **しない** |
| ヘッダの全表示の目 | `ui/loaded_tree.py:604` `sig_all_visible` | `_on_all_visible` (`main.py:1179`) | する（全行） |
| ロード済み Advance テーブル | `_on_object_visibility_requested` (`main.py:1130`) | 上記へ振り分け ＋ `_refresh_*_panel()` | する（全行） |

今回の主題は 1 本目である。ハンドラの現行は 4 行しかない:

```python
def _on_source_visibility(self, source_id: int, visible: bool):
    self.store.set_source_visible(source_id, visible)
    self._selected = {}
    self.panel.set_hide_button_enabled(False)
    self._redraw()
```

**この 4 行にパネル再構築は 1 つも無い。** 重いのは `set_source_visible()` と `_redraw()` の
中身だけであり、右パネルの作り直しは**主因ではない**（§7 で持ち越す）。

### 2.2 `_update_visible_indices()` は毎回全プールを作り直す

`set_source_visible` → `_set_view_flag` → `_update_visible_indices`（`core/tree_store.py:704`）。

```python
def _add(key, xyz, shown, unlocked):
    mask = clip_mask.get(key)
    if mask is None or not shown or not mask.any():
        return
    idx = np.flatnonzero(mask)                 # ← 全プールぶん毎回
    if height_range is not None:
        z = xyz[idx, 2]
        idx = idx[(z >= height_range[0]) & (z <= height_range[1])]
    ...
    visible[key] = idx
```

目のオン/オフは `shown` を通じて **dict に入れるか入れないか**しか変えていない。
にもかかわらず、**入る側のプールは全部 `flatnonzero` をやり直している**。
しかも `mask.any()` も毎回 O(N) の走査である。

副作用として、`visible[key]` は**毎回別のオブジェクト**になる。これが §2.3・§2.4 の
キャッシュが一切効かない根本の理由でもある。

### 2.3 `_redraw()` は毎回全プールを gather コピーする

`main.py:837`:

```python
candidates = self.store.view_state["visible_indices"]
self.scene.clear_all_layers()
for key, indices in candidates.items():
    xyz = self.store.pool_xyz(key)
    sel_mask = self._selected.get(key)
    if sel_mask is None:
        non_sel = indices
    ...
    self.scene.set_layer(layer_id(key), xyz[non_sel], color, point_size=POINT_SIZE)
```

目トグルの直前に `self._selected = {}` が走るので `sel_mask` は常に `None`、
`non_sel` は `indices` そのもの。つまり実際に起きているのは

```python
xyz[indices]        # indices は「clip も高さ絞りも無ければ 0..N-1 の全行」
```

という **プール全体の fancy-index コピー**である。`xyz` は float64 なので
**24 バイト/点の丸ごとコピー**。50M 点で約 1.2 GB のアロケートとコピーが、
「何も変わっていないプール」に対しても毎回走っている。

### 2.4 `commit_layers()` のキャッシュ判定は `np.array_equal`＝O(N) 全比較

§1.1 の `np.array_equal(cached[0], xyz)`。`xyz` は §2.3 で毎回新しく作られるので
**同一性判定には絶対に当たらず、常に全要素比較に落ちる**。

**実機で 275 ms**（§3.1 の ② ③、`lod_step` が動かずアップロードが 1 件も起きなかった回の
`commit` の中身はこれだけである）。つまりこの 275 ms は
**「アップロードしなくてよい」と結論するためだけに払われている**。
`cached[0] is xyz` を前に置いて短絡させれば丸ごと消える（§4.4(3)）。

### 2.5 ストライドは「表示中の総点数」から決まる

§1.1 のとおり。`lod_step = ceil(total / 1,000,000)` なので、
**目でトグルするプールが約 100 万点以上あると `lod_step` が 1 段以上動く**。

実機（総 63.8M / 表示 59.3M、`static_step = 8` 固定）での発火状況:

| トグルしたプール | `lod_step` | 再アップロード | `commit` |
|---|---|---|---|
| 4,472,143 点 | 64 → 60 | **あり** | 621 ms |
| 29,144 点 | 60 → 60 | なし | 283 ms |
| 29,144 点（戻す） | 60 → 60 | なし | 267 ms |
| 485,607 点 | 60 → 59 | **あり** | 629 ms |

- **48.5 万点で発火している。** 境界はプール単体のサイズではなく
  「`total` が 100 万点の目盛りをまたぐか」なので、小さいプールでも
  **連続でトグルすればドリフトが溜まってどこかで必ず発火する**
- 発火すると `commit` が 275 → 625 ms（+350 ms）、`paint` も 184 → 245 ms（+60 ms、
  GLIR キューに溜まった `glBufferData` がここで流れるぶん）
- `static_step` は 8 で動いていない。**効いているのは `lod_step` だけ**という §1.1 の見立てどおり

### 2.6 1 点あたり 56 バイト（既存 doc の 52 は誤り）

ピン止めされた `vispy==0.16.2` の `vispy/visuals/markers.py: _upload_data`:

```python
structured_data = np.zeros(n, dtype=[
    ('a_position',  np.float32, 3),
    ('a_fg_color',  np.float32, 4),
    ('a_bg_color',  np.float32, 4),
    ('a_size',      np.float32),
    ('a_edgewidth', np.float32),
    ('a_symbol',    np.float32),          # ← load_progress_plan.md §2.3 はこれを数え落としている
])
```

3+4+4+1+1+1 = **14 × 4 = 56 バイト/点**。しかも `_prepare_data_dict` が
`position` / `fg` / `bg` / `size` / `edgewidth` / `symbol` を**先に別配列として展開**してから
構造化配列へコピーするので、**アップロード 1 回につき CPU 側で 2 周ぶんのアロケートとコピー**が起きる。

### 2.7 `flush_to_screen()` は同期 `repaint`

`_redraw()` 末尾の `self.scene.flush_to_screen()` は `canvas.native.repaint()`＝
`paintGL` の同期実行（`docs/load_progress_plan.md` §4.1）。
**これは残す。** 目トグルの即時反映にはむしろ必要で、§4 のあとは
「フレームを 1 枚描く」だけのコストになる。整定パス（§4.3）だけが例外。

---

## 3. 実測した数字

### 3.1 実機の計測結果（★これが根拠）

**実施済み。** §3.3 の計測コードを入れて、実機（Windows / 内蔵 GPU）で
**総ロード 63,821,286 点・表示中 59,349,143 点**の状態から目を 4 回トグルした結果:

| 操作 | 増減した点数 | `lod_step` | `store` | `gather` | `commit` | `paint` | **合計** | 再UP |
|---|---|---|---|---|---|---|---|---|
| 4.47M 消す | −4,472,143 | 64 → 60 | 160 | 769 | 621 | 212 | **1,762 ms** | あり |
| 0.03M 消す | −29,144 | 60 → 60 | 121 | 734 | 283 | 184 | **1,322 ms** | なし |
| 0.03M 戻す | +29,144 | 60 → 60 | 173 | 785 | 267 | 185 | **1,410 ms** | なし |
| 0.49M 消す | −485,607 | 60 → 59 | 158 | 826 | 629 | 278 | **1,891 ms** | あり |

`static_step` は全回 **8** で不変（59.3M / 8 = **7.4M 点**を毎フレーム描いている）。

**読み取れること:**

1. **固定費が支配的**（§1.0）。29,144 点＝全体の 0.05% を消すだけで 1.32 秒。
   `gather` **734〜826 ms**（残り全プールの丸ごとコピー）＋
   `commit` の `np.array_equal` **267〜283 ms**（残り全レイヤーの全要素比較）＋
   `store` **121〜173 ms**（全プールの `flatnonzero`）で、**約 1.1〜1.3 秒が毎回**
2. **ストライドのスパイクは断続的**（§2.5）。4 回中 2 回で `lod_step` が動き、
   `commit` が 275 → 625 ms（+350 ms）、`paint` も 184 → 245 ms（+60 ms）に跳ねた
3. **`paint` の下限は約 185 ms。** アップロードが 1 件も起きなかった回（② ③）でこの値。
   これは 7.4M 点を 1 フレーム描く実コストで、**この計画では減らない**（§7）

**§4 を実装したあとの見込み:**

| 工程 | 現状 | §4 後 | 効くもの |
|---|---|---|---|
| `store` | 121–173 ms | **〜0** | §4.4(1) `_vis_cache` |
| `gather` | 734–826 ms | **〜0** | §4.4(2) `_draw_cache` ＋ `pts = xyz` 枝 |
| `commit` | 267–629 ms | **〜0** | §4.4(3) `is` 短絡 ＋ §4.2 粘着ストライド |
| `paint` | 184–278 ms | **184 ms 前後**（変わらない） | ― |
| **合計** | **1,322–1,891 ms** | **約 200 ms** | **7〜9 倍** |

### 3.2 参考: クラウド VM での工程別ベンチ

> こちらは**クラウド側の Linux VM**（numpy 2.x）での事前見積り。
> 実機ではない。**GPU 転送は含まない。**絶対値ではなく内訳の比率と
> VBO のバイト数を見るためのもの。§3.1 の実測とよく一致している。

「N 個のプールを表示中の状態から、目で 1 件消す」1 回ぶんの CPU コスト:

| 工程 | 5M (5×1M) | 20M (10×2M) | 50M (10×5M) |
|---|---|---|---|
| A. `_update_visible_indices`（§2.2） | 13.6 ms | 55.5 ms | 128.4 ms |
| B. `_redraw` の `xyz[non_sel]` コピー（§2.3） | 103.9 ms | 355.6 ms | **962.2 ms** |
| C. `commit_layers` の `np.array_equal`（§2.4） | 19.2 ms | 76.6 ms | 196.5 ms |
| D. `Markers.set_data` CPU 側・静止用（§2.6） | 230.3 ms | 280.2 ms | 539.6 ms |
| E. `Markers.set_data` CPU 側・LOD 用 | 49.7 ms | 66.4 ms | 72.7 ms |
| **CPU 合計** | **417 ms** | **834 ms** | **1,899 ms** |
| D+E で作られ **再転送される VBO** | 224 + 56 MB | 336 + 56 MB | **420 + 56 MB** |
| `lod_step` の変化 | 5 → 4 | 20 → 18 | 50 → 45 |

- **D と E は「ストライドが変わったから作り直した」ぶんであり、本来ゼロでよい。**
- 逆に、**§4 を全部やると A〜E がすべて消える**。残るのは
  「dict をレイヤー数ぶん引く」＋「`.visible` を立てる」＋「1 フレーム描く」だけ
- **実機（§3.1）との突き合わせ:** 59.3M 点での実測 `gather` 780 ms に対し
  クラウド VM の 50M 点で B = 962 ms、実測 `commit`(HIT) 275 ms に対し C = 197 ms。
  **どちらも同じオーダーで、内訳の比率も一致している。**
  見立てのモデルが正しかったことの傍証として残す

### 3.3 計測コード（**実施済み → 結果は §3.1**）

> **この節は完了している。** §3.1 に結果があり、分岐の判定も済んでいる
> （`gather` と `commit` が支配的 ＝ §4.4 のキャッシュが本命、
> `[STRIDE]` の `lod` も動いていた ＝ §4.2 も必要）。
> 実装時にもう一度やる必要はない。**計測コードは実装前に必ず外すこと。**
> 実装後の効果確認（§8 の 1）には同じコードをもう一度入れて使ってよい。

`_on_source_visibility` を一時的に次の形にして切り分ける。**この計測コードは実装時には残さない。**

```python
def _on_source_visibility(self, source_id: int, visible: bool):
    import time
    t0 = time.perf_counter()
    self.store.set_source_visible(source_id, visible)      # = §2.2
    t1 = time.perf_counter()
    self._selected = {}
    self.panel.set_hide_button_enabled(False)
    candidates = self.store.view_state["visible_indices"]
    self.scene.clear_all_layers()
    # --- _redraw と同じことを手で展開して計る ---
    from core.tree_store import layer_id, POOL_SOURCE
    for key, indices in candidates.items():
        kind, ident = key
        xyz = self.store.pool_xyz(key)
        color = (self.store.source_colors[ident] if kind == POOL_SOURCE
                 else self.store.tree_colors[ident])
        self.scene.set_layer(layer_id(key), xyz[indices], color, point_size=POINT_SIZE)
    t2 = time.perf_counter()
    self.scene.commit_layers()                              # = §2.4 + set_data
    t3 = time.perf_counter()
    self.scene.flush_to_screen()                            # = GPU 転送 + 1 フレーム
    t4 = time.perf_counter()
    print(f"store={1000*(t1-t0):.0f}ms  gather={1000*(t2-t1):.0f}ms  "
          f"commit={1000*(t3-t2):.0f}ms  paint={1000*(t4-t3):.0f}ms")
```

さらに `commit_layers()` の先頭に 1 行だけ足して、ストライドが動いているかを見る:

```python
print(f"[STRIDE] total={total} static={static_step} lod={lod_step}")
```

**実際の結果と判定（§3.1）:**

| 事前に立てた分岐 | 実測 | 判定 |
|---|---|---|
| `gather=` が支配的 → §4.4 のキャッシュが本命 | **734–826 ms（最大）** | **該当。§4.4 を最優先で実装する** |
| `[STRIDE]` の `lod` が動く → §4.2 も要る | **4 回中 2 回で動いた** | **該当。§4.2 も実装する** |
| `store=` だけが支配的 → §4.4(1) だけで足りる | 121–173 ms | 非該当（ただし §4.4(1) は入れる） |
| `paint=` だけが大きい → **この計画ではなく別案件** | 184–278 ms、固定費のほうが 5〜7 倍大きい | **非該当。この計画で進めてよい** |

`paint` の約 185 ms は 7.4M 点を描く実コストなので、
§4 をすべて実装しても残る。**それでも 1.3〜1.9 秒 → 約 0.2 秒**になる（§3.1）。
さらに縮めたい場合は `STATIC_BUDGET` の引き下げか §7 の点あたりバイト数削減で、別案件。

---

## 4. 設計

### 4.1 不変条件：配列は差し替える、in-place で書き換えない

> **不変条件 V:** `pool.xyz` / `view_state["clip_mask"][key]` / `MistApp._selected[key]` は、
> 内容が変わるときは**必ず新しい配列オブジェクトへ差し替える**。既存オブジェクトへの
> in-place 書き込みで内容を変えてはならない。

これが入ると、「この配列の中身は前回と同じか？」が **`is` 1 回**で判定できる。
バージョン番号のカウンタを各所に撒く必要が無くなり、撒き忘れによる
「古い絵が残る」バグの余地も消える。

現状で不変条件 V を破っているのは **3 箇所だけ**:

| 場所 | 現行 | 直し方 |
|---|---|---|
| `core/tree_store.py: clip_by_indices_exclude` | `mask[removed] = False` | `mask = mask.copy(); mask[removed] = False; clip_mask[key] = mask` |
| `core/tree_store.py: undo_clip` | `mask[removed] = True` | 同上 |
| `main.py: _on_polygon_selected` | `m[indices[inside]] = True` | `m = m.copy()` してから書き、`self._selected[key] = m` で戻す |

コストは bool 配列 1 本ぶんの memcpy（1 バイト/点）。50M 点で 50 MB ＝数 ms であり、
どれも進行中ダイアログの中で走る重い操作なので、体感には出ない。
`reset_clip` / `_shrink_clip_mask` / `unassign_tree` / `_shrink_tree_pool` は
**既に配列ごと差し替えている**ので変更不要（`core/tree_store.py:783, 829, 926` 付近）。

### 4.2 ストライドの粘着化（sticky stride）と安全網

`PointCloudScene` に「前回ストライドを決めた基準点数」を持たせる。

```python
self._stride_basis = 0        # 現在の static_step / lod_step を決めた総点数
self._static_step = 1
self._lod_step = 1
```

`commit_layers()` の先頭を次のルールにする（**引数は増やさない**）:

```python
total = sum(len(xyz) for xyz, _, _ in self._pending.values())

# ストライドは「予算を割るときだけ上げる」。下げるのは _on_stride_settle だけ（§4.3）
if total > self._stride_basis:
    self._recompute_strides(total)        # _stride_basis = total も中で入る
```

`_recompute_strides(basis)` は従来の式そのまま:

```python
self._stride_basis = basis
self._static_step = 1 if basis <= STATIC_BUDGET else -(-basis // STATIC_BUDGET)
self._lod_step    = 1 if basis <= INTERACTIVE_BUDGET else -(-basis // INTERACTIVE_BUDGET)
self._lod_needed  = self._lod_step > 1
```

これで何が起きるか:

| 操作 | `total` | `_stride_basis` | ストライド | アップロード |
|---|---|---|---|---|
| 初回ロード 50M | 50M | 0 → 50M | 再計算 | 全レイヤー（従来どおり、ダイアログの中） |
| 追加ロード 5M | 55M | 50M → 55M | 再計算 | 全レイヤー（従来どおり、ダイアログの中） |
| **目で 5M を消す** | **45M** | **50M のまま** | **据え置き** | **0 件** |
| **目で戻す** | **50M** | **50M のまま** | **据え置き** | **0 件** |
| アンロード 5M | 45M | 50M のまま | 据え置き | 0 件（400 ms 後に §4.3 が整定） |

**守られる不変条件:**

> **不変条件 S:** `total / static_step <= STATIC_BUDGET` かつ
> `total / lod_step <= INTERACTIVE_BUDGET` は常に成り立つ。
> `_stride_basis >= total` が維持され、ストライドは `_stride_basis` から決まるため。

つまり**予算を超えることは絶対にない**。粘着によって起きうるのは
「消した割に細かく間引いたまま」＝**品質が必要以上に落ちる方向だけ**で、
VRAM とフレームレートの安全側である。そこを埋めるのが次の §4.3。

### 4.3 整定タイマー（遅延高精細化）

`PointCloudScene` の中に、`_wheel_lod_timer` と同じ作法で vispy の `Timer` を 1 本持つ。

```python
STRIDE_SETTLE_SEC   = 0.4    # 描画が止まってからストライドを組み直すまでの待ち
STRIDE_SETTLE_RATIO = 2.0    # 表示中が基準の 1/2 以下になって初めて組み直す（ヒステリシス）
```

- `commit_layers()` の末尾で **毎回タイマーを再スタート**する（`_settling` 中は除く）。
  連打している間は一度も発火しない
- 発火時 `_on_stride_settle()`:

```python
def _on_stride_settle(self, event=None):
    total = sum(len(xyz) for xyz, _, _ in self._pending.values())
    if total == 0 or total * STRIDE_SETTLE_RATIO > self._stride_basis:
        return                                   # 得が小さい → 何もしない（アップロード 0）
    self._settling = True
    try:
        self._recompute_strides(total)
        self.commit_layers()                     # ストライドが変わったので全レイヤー再アップロード
    finally:
        self._settling = False
    self.canvas.update()                         # 非同期。repaint() で UI を止めない
```

- `_settling` フラグが無いと `commit_layers()` → タイマー再スタート → 発火 → … の
  自己ループになる。**必須**
- `STRIDE_SETTLE_RATIO = 2.0` により、数件消した程度では**一切アップロードが起きない**。
  「半分以上を非表示にして作業を続ける」ときだけ、手が止まって 400 ms 後に一度だけ品質が上がる
- 整定後に目を戻すと `total > _stride_basis` になり §4.2 の安全網で 1 回だけ再アップロードされる。
  これは意図した動作（予算を守るため必要）。ヒステリシスのおかげで頻度は低い
- `clear_all_layers()` の先頭と `discard_all_layers()` でタイマーを `stop()` する。
  `discard_all_layers()` では `_stride_basis = 0` に戻す（プロジェクトを閉じる経路）

### 4.4 3 段のキャッシュ（すべて `is` 判定）

不変条件 V のおかげで、次の 3 段がすべてオブジェクト同一性で書ける。

**(1) `TreeStore._vis_cache` — `flatnonzero` をやり直さない**

```python
# key -> (xyz, mask, height_range, idx)   ※ xyz / mask は「そのときの配列オブジェクト」
self._vis_cache: dict[PoolKey, tuple] = {}
```

`_update_visible_indices()` の `_add()` を:

```python
def _add(key, xyz, shown, unlocked):
    mask = clip_mask.get(key)
    if mask is None or not shown:
        return                                   # ← mask.any() の O(N) 走査もここで回避
    c = self._vis_cache.get(key)
    if c is not None and c[0] is xyz and c[1] is mask and c[2] == height_range:
        idx = c[3]                               # ヒット: 同じオブジェクトを返す
    else:
        idx = np.flatnonzero(mask)
        if height_range is not None:
            z = xyz[idx, 2]
            idx = idx[(z >= height_range[0]) & (z <= height_range[1])]
        self._vis_cache[key] = (xyz, mask, height_range, idx)
    if len(idx) == 0:
        return
    visible[key] = idx
    if unlocked:
        selectable[key] = idx
```

- `mask.any()` は消える。`len(idx) == 0` で同じ判定ができる（`flatnonzero` の結果を使うので二度手間にならない）
- ヒット時は**前回と同じ ndarray オブジェクト**が `visible_indices[key]` に入る ← (2) の前提
- `unload_source` / `unload_tree` / `unassign_tree` は `self._vis_cache.pop(key, None)` を 1 行足す。
  **プロジェクトを閉じる経路は追加対応が要らない** ―― `main.py: _close_current_project` は
  `self.store = TreeStore()` で `TreeStore` ごと作り直す（`main.py:436`）ので、
  `_vis_cache` は参照ごと捨てられる
- `_vis_cache` は `xyz` と `mask` への参照を持つが、どちらも `TreeStore` が既に持っている
  オブジェクトなので**メモリは増えない**。`pop` を忘れるとアンロード後も参照が残るため、
  上の 1 行は必須（`docs/project_open_close_plan.md` §2.4 と同じ性質の話）

**(2) `MistApp._draw_cache` — gather コピーをやり直さない**

```python
# layer_id -> (indices, sel_mask, pts)
self._draw_cache: dict[str, tuple] = {}
```

`_redraw()` のループを:

```python
for key, indices in candidates.items():
    kind, ident = key
    xyz = self.store.pool_xyz(key)
    sel_mask = self._selected.get(key)
    lid = layer_id(key)

    c = self._draw_cache.get(lid)
    if c is not None and c[0] is indices and c[1] is sel_mask:
        pts = c[2]                               # ヒット: 前回と同じオブジェクト
    else:
        if sel_mask is None:
            # clip も高さ絞りも無ければ indices は全行 → コピーせず xyz をそのまま渡す
            pts = xyz if len(indices) == len(xyz) else xyz[indices]
        else:
            hit = sel_mask[indices]
            pts = xyz[indices[~hit]]
            if hit.any():
                sel_parts.append(xyz[indices[hit]])
        self._draw_cache[lid] = (indices, sel_mask, pts)

    color = ...
    self.scene.set_layer(lid, pts, color, point_size=POINT_SIZE)
```

- **`pts = xyz` の枝が効く場面が圧倒的に多い**（クリップも高さ絞りもしていない通常状態）。
  コピーがゼロになるだけでなく、`pts` が `pool.xyz` そのものなので
  `_layer_cache` の `is` 判定にもそのまま当たる
- `sel_parts` はキャッシュヒット時に積まれないので、**`sel` レイヤーだけは別扱いが要る**。
  §5.4 の落とし穴 (2) を参照
- `_draw_cache` は `_redraw()` の先頭で `candidates` に無いレイヤー分を掃除する
  （`live = {layer_id(k) for k in candidates}` で絞り込む）。
  アンロードされたプールの配列を掴み続けないための掃除であり、
  **目で消したレイヤーのエントリもここで落ちる**。それでよい ――
  再表示時に `pts` を作り直すが、クリップも高さ絞りも無ければ `pts = xyz` で
  コピーは発生せず、`_layer_cache` 側も `cached[0] is xyz` で当たるため
  **アップロードは 0 件のまま**である（クリップが効いている状態での再表示だけ、
  gather 1 回と `np.array_equal` 1 回が入る。現状と同じコストが 1 度きり）。
  プロジェクトを閉じる経路（`main.py:454` の `discard_all_layers()` の隣）で `clear()`

**再表示（目を戻す）側も 0 件になる理由:** 非表示中のレイヤーは `_pending` に入らないだけで、
`Markers` インスタンスも `_layer_cache` のエントリも**そのまま残っている**
（`clear_all_layers()` は `_layer_cache` を消さない）。再表示時に同じ `pool.xyz` が
渡れば `cached[0] is xyz` で当たり、`_apply_layer_visibility()` が `.visible` を
立て直すだけで絵が戻る。

**(3) `PointCloudScene._layer_cache` — `np.array_equal` を短絡する**

```python
if (cached is not None and cached[1] == rgba and cached[2] == point_size
        and cached[3] == self._static_step and cached[4] == self._lod_step
        and (cached[0] is xyz or np.array_equal(cached[0], xyz))):
    continue
```

`cached[0] is xyz` を**前**に置くのが肝。(2) がヒットしていれば必ずここで短絡し、
`np.array_equal` は 1 回も走らない。`np.array_equal` を残すのは、
`sel` レイヤーや将来の呼び出し元が毎回新しい配列を渡してきても正しく動かすため
（安全側のフォールバック）。

**3 段が噛み合ったときの目トグル 1 回:**

```
set_source_visible → _set_view_flag → _update_visible_indices
    → 全プールで _vis_cache ヒット（flatnonzero 0 回）      … dict 引きのみ
_redraw
    → clear_all_layers（_pending クリア＋Markers.visible=False）
    → 全レイヤーで _draw_cache ヒット（コピー 0 回）        … dict 引きのみ
    → commit_layers: total <= _stride_basis → ストライド据え置き
                     全レイヤーで cached[0] is xyz → continue（アップロード 0 件）
                     _apply_layer_visibility()                … .visible を立て直すだけ
    → flush_to_screen（1 フレーム描く）
```

---

## 5. ファイル別の変更

### 5.1 `core/tree_store.py`

1. `__init__` に `self._vis_cache: dict[PoolKey, tuple] = {}` を足す
2. `_update_visible_indices()` の `_add()` を §4.4(1) の形にする。
   **`mask.any()` を消し、`len(idx) == 0` で判定する**
3. `clip_by_indices_exclude()` / `undo_clip()` を §4.1 の「copy してから書いて差し替え」にする
4. `unload_source()` / `unload_tree()` / `unassign_tree()` に
   `self._vis_cache.pop(key, None)` を足す（`clip_mask.pop(...)` の隣）
5. `reset_clip()` は `clip_mask` を丸ごと作り直しているので変更不要
   （新しい配列に差し替わるので `is` が外れ、自動的にキャッシュミスになる）。
   ただし意図を明示するため `self._vis_cache.clear()` を 1 行足しておく。
   `_shrink_clip_mask()`（`core/tree_store.py:810`）と `unassign_tree()` の
   `np.concatenate` による伸長も**既に差し替え**なので不変条件 V を満たしており、変更不要
6. ファイル冒頭の関数一覧コメントに `_vis_cache` の説明を 1 行足す（§40 行目付近、
   `visible_indices ★一次アウトプット` の下）

**触らないもの:** `set_source_visible` / `set_tree_visible` / `_set_view_flag` の
シグネチャと呼び出し関係、`load_source` / `load_tree` の中身、`view_state` のキー構成、
永続層まわり全部。

### 5.2 `ui/scene.py`

1. モジュール定数に `STRIDE_SETTLE_SEC = 0.4` / `STRIDE_SETTLE_RATIO = 2.0` を足す
   （`LOD_WHEEL_LINGER_SEC` の隣。既存の budget 定数のコメント作法に合わせて由来を書く）
2. `__init__` に `self._stride_basis = 0` / `self._static_step = 1` / `self._lod_step = 1` /
   `self._settling = False` / `self._stride_settle_timer: Optional[Timer] = None` を足す
3. `_recompute_strides(self, basis: int)` を private で新設（§4.2）
4. `commit_layers()` を §4.2 + §4.4(3) の形にする。
   **引数は増やさない。** ローカル変数 `static_step` / `lod_step` は
   `self._static_step` / `self._lod_step` に置き換える
5. `commit_layers()` の末尾（`_apply_layer_visibility()` の後）で
   `if not self._settling: self._restart_stride_settle_timer()`
6. `_restart_stride_settle_timer()` / `_on_stride_settle()` を private で新設（§4.3）
7. `clear_all_layers()` の先頭でタイマーを `stop()`、
   `discard_all_layers()` でタイマー `stop()` ＋ `_stride_basis = 0` ＋ ステップを 1 に戻す
8. ファイル冒頭の「操作中LOD（クラス内部で完結）」の説明に、
   **ストライドが粘着で、下がるのは整定タイマーのときだけ**である旨を追記する

**触らないもの:** `set_layer()` のシグネチャ、`_apply_layer_visibility()` /
`_enter_lod()` / `_exit_lod()` / `flush_to_screen()` / `remove_layer()` の中身、
`INTERACTIVE_BUDGET` / `STATIC_BUDGET` の値、カメラ・ピック・ポリゴン系全部。

### 5.3 `main.py`

1. `__init__` に `self._draw_cache: dict[str, tuple] = {}` を足す（`self._selected` の隣）
2. `_redraw()` を §4.4(2) の形にする。**`clear_all_layers()` → `set_layer()` ×N →
   `commit_layers()` → `flush_to_screen()` の順序は 1 ミリも変えない**
   （`tests/test_scene_flush.py` が守っている不変条件）
3. `_on_polygon_selected()` の `m[indices[inside]] = True` を §4.1 の
   「copy してから書いて差し替え」にする
4. プロジェクトを閉じる経路（`main.py:454` の `self.scene.discard_all_layers()` の隣）で
   `self._draw_cache.clear()`
5. ファイル冒頭の関数一覧コメントに `_draw_cache` の説明を 1 行足す

**触らないもの:** `_on_source_visibility` / `_on_tree_visibility` / `_on_all_visible` /
`_on_object_visibility_requested` の中身（**1 行も変えない**。速くなるのは呼び先だけ）、
`_after_load_change`、ロード系 4 ハンドラのダイアログ順序、`_refresh_*_panel`、
`flush_to_screen()` の呼び位置。

### 5.4 実装上の落とし穴

1. **`_settling` フラグを忘れると無限ループになる。**
   `_on_stride_settle` → `commit_layers` → タイマー再スタート → 発火 → …。
   `_restart_stride_settle_timer()` は `_settling` 中に呼ばれたら何もしないこと
2. **`sel` レイヤーは `_draw_cache` のヒットで積み損ねる。**
   §4.4(2) のコードはキャッシュヒット時に `sel_parts.append()` を通らない。
   **`sel_parts` もキャッシュのタプルに入れること**:
   `self._draw_cache[lid] = (indices, sel_mask, pts, sel_pts)` とし、
   ヒット時も `if sel_pts is not None: sel_parts.append(sel_pts)` を必ず通す。
   これを落とすと「選択したまま目をトグルすると赤い点が消える」バグになる
   （目トグル経路は選択を捨てるので気づきにくい。**クリップ Undo 経路で顕在化する**）
3. **`_vis_cache` に `height_range` を入れ忘れると高さクリップが効かなくなる。**
   `height_range` は `view_state` のグローバル値でプール横断。`c[2] == height_range` の
   比較はタプル同士の `==`（`None` も含む）。`is` にしないこと
4. **`pts = xyz` の枝の条件を `len(indices) == len(xyz)` より緩くしないこと。**
   「clip_mask が全 True」を別経路で判定しようとすると、高さクリップが効いている状態で
   全点を描いてしまう。`len` の一致だけが安全な判定である
5. **`np.flatnonzero` の結果を呼び出し側で書き換えないこと。**
   `_vis_cache` が返す `idx` は複数回の `_update_visible_indices` で共有される
   同一オブジェクトになる。読む側を確認済み ―― `main.py:847`(`_redraw`)、
   `main.py:882`(`_visible_point_count`)、`main.py:1279`(`_on_polygon_selected`)、
   `main.py:1338`(`_on_invert_selection`)、`main.py:1569`(`_on_center_pick`)、
   `main.py:1613`(`_on_identify_pick`) の 6 箇所はいずれも
   `len()` / fancy-index / 比較にしか使っておらず **in-place 書き込みは無い**。
   実装でここに書き込みを増やさないこと
6. **`clear_all_layers()` は `_layer_cache` を消さない**（既存の意図どおり）。
   ここを「ついでに掃除」しないこと。消すとキャッシュが毎回外れて元の木阿弥になる
7. **`_stride_basis` の初期値は 0。** `1` にすると初回 `commit_layers` で
   `total > 1` により再計算されるので結果は同じだが、`0` のほうが「まだ決めていない」と読める

### 5.5 ドキュメント

- `CLAUDE.md` の「Scene layer convention」に 2 段落追記:
  - ストライドは粘着で、`commit_layers()` は**予算を割るときだけ上げる**。
    下げるのは `STRIDE_SETTLE_SEC` 後の整定タイマーだけ。
    これにより**目の表示/非表示では GPU アップロードが 1 件も起きない**
  - 不変条件 V（`pool.xyz` / `clip_mask[key]` / `_selected[key]` は差し替える、
    in-place 禁止）と、それに乗る 3 段のキャッシュ
    （`TreeStore._vis_cache` / `MistApp._draw_cache` / `PointCloudScene._layer_cache`）
- `docs/load_progress_plan.md` §2.3 の「52 バイト/点」を **56 バイト/点**に訂正し、
  §8 の「ストライド変更時の全再アップロードを避ける」に
  「→ `docs/visibility_toggle_perf_plan.md` で対応」と 1 行足す
- **`README.md` は触らない**

### 5.6 テスト

GL は一切起動しない。`core/` のテストは既存 `tests/test_tree_store.py` の作法に、
scene 側は `tests/test_scene_flush.py` の偽シーン方式に合わせる。

**`tests/test_tree_store.py` に追記（3 本）**

1. `test_visible_indices_object_is_reused_across_visibility_toggle`
   — ソースを 2 件ロードし、`visible_indices[key]` のオブジェクトを控える。
   片方の目を消して戻したあと、**残っていたプールの配列が `is` で同一**であること
2. `test_clip_replaces_mask_object`
   — `clip_by_indices_exclude` の前後で `view_state["clip_mask"][key]` が
   **別オブジェクト**になっていること（不変条件 V）。`undo_clip` でも同様
3. `test_vis_cache_dropped_on_unload`
   — `unload_source` の後 `_vis_cache` にそのキーが残っていないこと
   （プール配列への参照が残らない）

**`tests/test_scene_stride.py` を新規追加（3 本）**

`PointCloudScene` は GL を起こすので **import しない**。`commit_layers` のストライド決定部だけを
`_recompute_strides` と同じ式で検証するのではなく、**`_stride_basis` の更新規則**を
偽オブジェクトに束ねて呼ぶ（`tests/test_scene_flush.py` が `MistApp._redraw` を
偽 self に束ねて呼ぶのと同じ手口）。

1. `test_stride_not_raised_when_total_shrinks`
   — basis 50M でステップを決めたあと、`total` 45M で `commit_layers` しても
   `_static_step` / `_lod_step` が変わらないこと（＝再アップロードが起きない）
2. `test_stride_recomputed_when_budget_would_be_exceeded`
   — `total` が `_stride_basis` を超えたら再計算され、
   **不変条件 S（`total / static_step <= STATIC_BUDGET`）が成り立つ**こと
3. `test_settle_only_when_ratio_exceeded`
   — `_on_stride_settle` が `total * 2 > _stride_basis` のときは何もせず、
   `total * 2 <= _stride_basis` のときだけ `_recompute_strides` を呼ぶこと

**既存テスト:** `tests/test_scene_flush.py` の 3 本は
`clear` → `set_layer` → `commit` → `flush` の順序だけを見ているので、
§5.3 の変更後もそのまま通らなければならない。**通らなくなったら設計を疑うこと。**

---

## 6. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `scene.set_layer_visible(layer_id, bool)` を足して目トグルから直接叩く | §1.2。可視状態の決定点が 2 つになり、選択が絡むと結局 `_redraw()` が要る。§4 をやれば動機が消える |
| ストライドを**ロード済み総点数**（表示中ではなく）から決める | §4.2 とほぼ同じ効果だが、`TreeStore.loaded_point_count()` を新設して `main.py` から `commit_layers(basis)` に渡す配線が要る。**`PointCloudScene` が自分の `_pending` だけで決められる**なら外から渡す理由がない（LOD はクラス内部で完結、という既存の世界観） |
| ストライドを 2 の冪に丸めて変化を減らす | 階段が粗くなるだけで、またぐ瞬間の全再アップロードは残る。`lod_step` は 1〜50 の範囲を動くので、2 冪だと品質の飛びが大きい |
| ストライドをレイヤーごとに持つ | 予算配分の規則を決める必要があり（各レイヤーに何点割り当てるか）、プールが増減するたびに配分が変わって結局全レイヤーが動く。粘着のほうが単純で強い |
| `commit_layers()` に `stride_basis` 引数を足す | 呼び出し元（`_redraw` 1 箇所）に「いま何を基準にすべきか」の判断を持たせることになる。§4.2 の規則は基準を 1 つに決めるので引数が不要 |
| `np.array_equal` を配列のハッシュに置き換える | ハッシュ計算も O(N)。`is` で足りる |
| バージョン番号（`_pool_rev` など）のカウンタ方式 | 変更箇所すべてでカウンタを上げる必要があり、**上げ忘れが「古い絵が残る」バグ**になる。不変条件 V＋`is` は上げ忘れが原理的に起きない（配列を差し替えれば `is` が外れる） |
| 点あたり 56 → 12 バイトの自前 Visual | やる価値は最も高い（`docs/load_progress_plan.md` §8）が、**この案件で解くべき問題ではない**。§4 をやれば目トグルのアップロードは 0 件になり、56 バイトが効くのはロード時だけになる。別案件として残す（§7） |
| `flush_to_screen()` を `canvas.update()` に変える | `docs/load_progress_plan.md` が同期 `repaint` を入れた理由（進行中ダイアログを閉じる前に描き終える）を壊す。整定パスだけ `update()` を使う |
| パネル再構築の差分更新 | 目アイコン経路はそもそもパネルを作り直していない（§2.1）。別案件（§7） |

---

## 7. 意図的な妥協 / 持ち越し

- **ロード/アンロード自体は速くならない。** ストライドが上がる方向では従来どおり
  全レイヤーが再アップロードされる。そこは進行中ダイアログで覆われている
  （`docs/load_progress_plan.md`）
- **ヘッダの全表示の目（`_on_all_visible`）とロード済みテーブル経由は、
  パネル再構築のぶんだけ残る。** `_refresh_source_panel()` /
  `_refresh_tree_panel()` は `QStandardItemModel` を毎回作り直しており、
  行数が多いプロジェクトでは数百 ms 級になりうる。**差分更新は別案件**
  （§3.3 の計測で `store=` / `gather=` がどれも小さく、パネル側が支配的だと
  分かった場合のみ着手する）
- **半分以上を非表示にしたあと目を戻す 1 回**だけは、整定で下がったストライドを
  戻すために再アップロードが入る（§4.3）。ヒステリシス 2.0 で頻度を抑える妥協
- **`paint` の約 185 ms は残る。** 実機では `static_step = 8` で **7.4M 点**を
  毎フレーム描いており、これは §4 のどれでも減らない（描画量そのもののコスト）。
  1.3〜1.9 秒 → 約 0.2 秒まで来れば「クリック＝反映」の体感になるので、今回はここで止める。
  さらに縮める手は 2 つあり、どちらも**別案件**:
  - `STATIC_BUDGET` を 8M → 4M に下げる（`ui/scene.py` の定数 1 行。品質とのトレードオフ）
  - 点あたり 56 → 12 バイトの自前 Visual（`docs/load_progress_plan.md` §8。転送量も 1/4 以下になる）
- **点あたり 56 バイトはそのまま。** 自前 Visual 化は別案件（§6）
- **`_vis_cache` / `_draw_cache` はサイズ上限を持たない。** キーはロード済みプールの数
  （高々数百）なので上限は要らないが、`unload` / `close` での `pop` / `clear` は必須（§5.4）
- **副次的な改善: メモリが減る。** §4.4(2) の `pts = xyz` 枝により、
  `PointCloudScene._layer_cache` が持つのは**プール配列そのもの**になり、
  現状の「gather コピーを scene 側にもう 1 本持つ」二重持ちが
  通常状態では解消される（`docs/load_progress_plan.md` §8 の最後の項目）。
  `discard_all_layers()` がプロジェクトを閉じるときに参照を切る仕組みは
  そのまま効く（`docs/project_open_close_plan.md` §2.4）

---

## 8. 手動確認

実機（Windows / 内蔵 GPU）で、**総点数 2,000 万点以上**をロードした状態で行う。

1. **目トグルが即時になる** — ロード済みパネルでソースの目を 10 回連打する。
   1 回あたりの体感が「クリック＝反映」になること。§3.3 の計測コードを入れ直して、
   **§3.1 の実測値と直接比べる**（同じ 60M 点級の状態で）:

   | | 修正前（実測） | 修正後の合格ライン |
   |---|---|---|
   | `store` | 121–173 ms | **1 桁 ms** |
   | `gather` | 734–826 ms | **1 桁 ms** |
   | `commit` | 267–629 ms | **1 桁 ms** |
   | `paint` | 184–278 ms | **184 ms 前後のまま**（変わらなくてよい） |
   | 合計 | 1,322–1,891 ms | **約 200 ms** |

   `[STRIDE]` の `lod` が**一度も動かない**ことも合わせて確認する
   （動いていたら §4.2 の粘着が効いていない）。確認できたら計測コードを外す
2. **個体の目も同じ** — 個体行の目でも 1 と同じであること
3. **ヘッダの全表示の目** — 全消し/全表示が（パネル再構築のぶんを除いて）速くなっていること
4. **絵が変わらない** — 目を消す前後で、残った点群の**色・点の密度・位置が変わらない**こと。
   特に「消した瞬間に急に粗くなる/細かくなる」が起きないこと（＝ストライドが動いていない証拠）
5. **整定が効く** — 8 割のソースを非表示にして 1 秒待つ。
   **0.4 秒あたりで一度だけ描画が細かくなる**こと。そのあと目を戻すと元の粗さに戻ること
6. **連打でチラつかない** — 目を 1 秒間連打し続けても、途中で整定が挟まらないこと
7. **選択との組み合わせ** — ポリゴンで選択 → 赤くなることを確認 → 目をトグル →
   選択が消えて（`_on_source_visibility` の仕様どおり）**赤い点が残らない**こと
8. **クリップとの組み合わせ** — ポリゴン選択 → 非表示（Hide）→ 目をトグル →
   クリップで消した点が**復活しない**こと。Undo で正しく戻ること
9. **高さクリップとの組み合わせ** — 高さ範囲を適用した状態で目をトグル →
   高さ絞りが**外れない**こと
10. **ロック列との組み合わせ** — ロックしたソースの目をトグル →
    ロック状態が保たれ、選択対象から外れたままであること
11. **ロード/アンロード** — 目で何件か消した状態から追加ロード →
    絵が正しく更新されること。アンロード → 0.4 秒後に整定が入っても破綻しないこと
12. **プロジェクトを閉じる** — 閉じてから別プロジェクトを開き、
    メモリが返っていること（タスクマネージャ）。`_vis_cache` / `_draw_cache` /
    整定タイマーがプロジェクトをまたいで残っていないこと
13. **個体の作成/削除** — 選択 → 個体作成 → 目をトグル。
    個体プールの内容が正しく出ること。`unassign` 後も同様

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/visibility_toggle_perf_plan.md` に沿って
> 「ロード済みパネルの目アイコン（表示/非表示）を即時反映にする」を実装してください。
>
> 0. **事前計測は実施済みです。結果は §3.1 にあります**（総 63.8M / 表示 59.3M で
>    1 クリック 1,322〜1,891 ms、内訳 `store` 121–173 / `gather` 734–826 /
>    `commit` 267–629 / `paint` 184–278 ms、`lod_step` は 4 回中 2 回で変化）。
>    **もう一度計測する必要はありません。**§3.3 の計測コードが作業ツリーに
>    残っている場合は、実装に入る前に必ず外してください。
>
> **実装順の指定:** §3.1 の内訳どおり、効果が大きいのは §4.4 の 3 段キャッシュ
> （`store` + `gather` + `commit` の約 1.1〜1.3 秒がここで消える）です。
> **1 → 3 → 2 の順（`core/tree_store.py` → `main.py` → `ui/scene.py`）で実装し、
> 1 と 3 が終わった時点で一度 §3.3 の計測コードを入れて効果を測り、報告してください。**
> そこで `gather` と `store` が数 ms 級に落ちていることを確認してから 2（ストライド）へ
> 進むこと。落ちていなければ設計を疑い、報告して止まること。
>
> 1. **`core/tree_store.py`**（§5.1）
>    - `__init__` に `self._vis_cache: dict[PoolKey, tuple] = {}` を足す。
>    - `_update_visible_indices()` の `_add()` を §4.4(1) の形にする。
>      キャッシュ判定は `c[0] is xyz and c[1] is mask and c[2] == height_range`。
>      **`height_range` だけは `is` ではなく `==` にすること**（§5.4 の 3）。
>      **`mask.any()` は消し、`len(idx) == 0` で判定すること**。
>    - `clip_by_indices_exclude()` / `undo_clip()` で `clip_mask[key]` を
>      **`copy()` してから書き、辞書へ差し替える**（不変条件 V、§4.1）。
>      `reset_clip()` には `self._vis_cache.clear()` を 1 行足す。
>    - `unload_source()` / `unload_tree()` / `unassign_tree()` に
>      `self._vis_cache.pop(key, None)` を足す（`clip_mask.pop(...)` の隣）。
>    - **`set_source_visible` / `set_tree_visible` / `_set_view_flag` / `load_source` /
>      `load_tree` の中身とシグネチャは 1 行も変えないこと。**
>      **`view_state` のキー構成を増やさないこと。** 永続層まわりには触らないこと。
>
> 2. **`ui/scene.py`**（§5.2）
>    - 定数 `STRIDE_SETTLE_SEC = 0.4` / `STRIDE_SETTLE_RATIO = 2.0` を
>      `LOD_WHEEL_LINGER_SEC` の隣に足す（既存 budget 定数と同じ作法で由来をコメントに書く）。
>    - `__init__` に `_stride_basis = 0` / `_static_step = 1` / `_lod_step = 1` /
>      `_settling = False` / `_stride_settle_timer = None` を足す。
>    - `_recompute_strides(basis)` を新設（§4.2）。`_lod_needed` もここで決める。
>    - `commit_layers()` を §4.2 + §4.4(3) の形にする。
>      **ストライドは `total > self._stride_basis` のときだけ再計算する。**
>      キャッシュ判定は `cached[0] is xyz` を `np.array_equal` の**前**に置いて短絡させ、
>      `np.array_equal` はフォールバックとして残すこと。
>      **`commit_layers()` に引数を足さないこと。**
>    - `commit_layers()` の末尾（`_apply_layer_visibility()` の後）で
>      `_settling` でなければ整定タイマーを再スタートする。
>    - `_restart_stride_settle_timer()` / `_on_stride_settle()` を新設（§4.3）。
>      **`_settling` フラグを必ず入れること**（無いと自己ループする、§5.4 の 1）。
>      整定の画面反映は `self.canvas.update()` にすること。
>      **`flush_to_screen()` を呼ばないこと。**
>    - `clear_all_layers()` の先頭でタイマーを停止。`discard_all_layers()` でも停止し、
>      `_stride_basis = 0` / ステップを 1 に戻す。
>    - **`set_layer()` のシグネチャ、`_apply_layer_visibility()` / `_enter_lod()` /
>      `_exit_lod()` / `flush_to_screen()` / `remove_layer()` の中身、
>      `INTERACTIVE_BUDGET` / `STATIC_BUDGET` の値は 1 行も変えないこと。**
>      カメラ・ピック・ポリゴン系にも触らないこと。
>
> 3. **`main.py`**（§5.3）
>    - `__init__` に `self._draw_cache: dict[str, tuple] = {}` を足す。
>    - `_redraw()` を §4.4(2) の形にする。**キャッシュのタプルには
>      `sel_parts` に積むぶん（`sel_pts`）も入れ、ヒット時も必ず積むこと**
>      （§5.4 の 2。落とすとクリップ Undo で赤い点が消える）。
>      `sel_mask is None` かつ `len(indices) == len(xyz)` のときは
>      **コピーせず `xyz` をそのまま渡すこと**。条件をこれより緩くしないこと（§5.4 の 4）。
>    - `_redraw()` の先頭で `_draw_cache` から今回描かないレイヤーを落とす。
>    - **`clear_all_layers()` → `set_layer()` ×N → `commit_layers()` →
>      `flush_to_screen()` の順序は 1 ミリも変えないこと**
>      （`tests/test_scene_flush.py` が守っている不変条件）。
>    - `_on_polygon_selected()` の `m[indices[inside]] = True` を
>      `copy()` してから書いて `self._selected[key]` へ差し替える形にする（不変条件 V）。
>    - プロジェクトを閉じる経路（`self.scene.discard_all_layers()` の隣）で
>      `self._draw_cache.clear()`。
>    - **`_on_source_visibility` / `_on_tree_visibility` / `_on_all_visible` /
>      `_on_object_visibility_requested` は 1 行も変えないこと。**
>      `_after_load_change` / ロード系 4 ハンドラのダイアログ順序 /
>      `_refresh_source_panel` / `_refresh_tree_panel` にも触らないこと。
>
> 4. **テスト**（§5.6）
>    - `tests/test_tree_store.py` に 3 本追記
>      （`visible_indices` のオブジェクト再利用 / clip のマスク差し替え / unload での `_vis_cache` 掃除）。
>    - `tests/test_scene_stride.py` を新規追加し 3 本
>      （縮んでもストライドが上がらない / 予算超過で再計算されて不変条件 S が成り立つ /
>      整定は比率を超えたときだけ）。
>      **`PointCloudScene` を import しないこと。GL を起動しないこと。**
>      `tests/test_scene_flush.py` の偽シーン方式に合わせること。
>    - `tests/test_scene_flush.py` の既存 3 本が**そのまま通ること**を確認する。
>      通らなくなったら実装ではなく設計を疑い、報告して止まること。
>
> 5. **ドキュメント**（§5.5）
>    - `CLAUDE.md` の「Scene layer convention」に、粘着ストライドと
>      不変条件 V＋3 段キャッシュの 2 段落を足す。
>    - `docs/load_progress_plan.md` §2.3 の「52 バイト/点」を **56 バイト/点**に訂正し
>      （`a_symbol` の数え落とし）、§8 の該当項目に
>      「→ `docs/visibility_toggle_perf_plan.md` で対応」と足す。
>    - 各ファイル冒頭の関数一覧コメントに、追加したメソッド・属性を反映する
>      （このリポジトリの慣習）。
>    - **`README.md` / `ui/right_panel.py` / `ui/loaded_tree.py` / 各ダイアログ /
>      `core/project_store.py` は 1 行も触らないこと。**
>
> 6. `.venv/Scripts/python.exe -m pytest tests/ -q` が既存ぶんも含めて全部通ることを
>    確認して報告すること。
>
> 7. 最後に、§8 の手動確認のうち **1・4・5・7・8・9** について
>    「何を見れば OK か」を箇条書きで人間に渡すこと。
>
> **コミットはしないこと。**
