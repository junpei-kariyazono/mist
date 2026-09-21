# Identify Point / Set Center のピックが可視点数に比例して遅い問題を直す

「Identify Point」ボタンで点をクリックしたとき、`MistApp._on_identify_pick`
（`main.py` 1707〜1755 行目）は**可視点の全部をスクリーン座標へ投影してから最近傍を取る**。
1クリックあたり可視点1点につき 8〜10 回の numpy パスが走り、
一時配列のピークは **1000万点で約 970MB**。クラウド実測で
**1000万点 943ms / 2000万点 1.78秒**かかっており、その間ウィンドウは無反応になる。
`_on_center_pick`（1668〜1698 行目、Set Center / Set Pivot）は**同じコードの写し**で、
同じだけ遅い。

直し方は 2 つ。

1. **探索そのものを速くする。** クリック位置の ±20px の正方形を
   **ワールド座標の 4 本の線形不等式**に変換し、「箱の中に入るか」だけを
   チャンク単位で判定する。除算も平方根もスクリーン座標も要らず、
   実際の距離計算は生き残った数十点にだけ行う。
   さらに、目録の bbox（`meta.sources[].bbox` / `meta.trees[].bbox`）が
   4 本の不等式のどれか 1 本を箱ごと満たさないプールは、**1 点も触らずに飛ばす**。
   実測 **1000万点 943ms → 119ms（7.9×）**、
   **ソース1000万点＋個体200本 1,529ms → 153ms（10.0×）**、
   一時配列のピークは **970MB → 10MB**。
2. **それでも待たされるときのために「検索中...」ダイアログを出す。**
   他の重い処理と同じ `MistApp._show_busy`（188 行目）をそのまま使う。

- 対象ブランチ: 作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）には触らない。** 保存形式は 1 バイトも変わらない
- **見た目と操作は変わらない。** 速くなることと、長引いたときにダイアログが出ることだけ
- **拾う点は 1 点も変わらない。** 乱数 2,200 通り（カメラ角度・距離・クリック位置・
  クリップ有無・点群内部にカメラがある場合を含む）で現行実装と結果が完全一致（§4.5）
- **`ui/scene.py` の投影まわり（`screen_projection_matrix` /
  `verify_projection_matrix` / `world_to_screen`）は 1 行も変えない**
- **ポリゴン選択（`_select_in_polygon`）は触らない**（§10 で理由）

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 直す場所 | `main.py` の `_on_identify_pick` と `_on_center_pick`、新規 `core/picking.py`、`core/tree_store.py` に読み取り専用の 1 メソッド追加 |
| 探索アルゴリズム | クリック位置 ±`CENTER_PICK_RADIUS_PX` の**正方形を 4 本の線形不等式**にし、チャンク（26万点）単位で `(4,C)` に一括評価。生き残りだけ実際のスクリーン距離を出す（§4.1〜4.3） |
| プール単位の枝刈り | 目録 bbox（`SourceEntry.bbox` / `TreeEntry.bbox`）で箱ごと棄却。**npy も xyz も読まない**（§4.4） |
| クリップ時の候補集合 | **`view_state["visible_indices"]` をそのまま使う**（現行・ポリゴン選択と同じ候補集合）。`clip_mask` を使った連続投影は却下（§6-3、ユーザー決定） |
| ダイアログ | **クリック直後に必ず `_show_busy("検索中...")` を出す**（ユーザー決定）。閉じるのは `_redraw()` の**後**（ハイライト色の再アップロードも待ちのうち、§5.4） |
| キャンセル | **不可のまま**。`_show_busy` と同じくキャンセルボタン無し（ユーザー決定、§6-6） |
| Set Center | **同じヘルパに寄せて一緒に直す**（ユーザー決定）。今は完全な写しコードで、片方だけ直すと乖離する |
| 投影行列 | `screen_projection_matrix()` を**プールごとではなくクリックごとに 1 回**取る。`verify_projection_matrix` も先頭の非空プールで 1 回だけ（`_on_polygon_selected` 1356〜1367 行目と同じ流儀、§4.6） |
| `world_to_screen` | **残す。変更しない。** 呼び出しは無くなるが、行列経路の意味論（`w > 0`）の基準実装であり、`verify_projection_matrix` の説明がここにぶら下がっている（§6-7） |
| 期待する効果 | 1000万点 **943ms → 119ms**、2000万点 **1,778ms → 243ms**、ソース1000万点＋個体200本 **1,529ms → 153ms**、点群から外れた場所をクリックすると **0.1ms 未満**（§3.3） |
| 一時メモリ | 1000万点のクリックで **970MB → 10MB**（§3.4） |
| 回帰テスト | `tests/test_picking.py` を新規。純 numpy の 9 件 ＋ 偽シーン・偽ストアで `_on_identify_pick` を叩く 3 件。**`QApplication` は立てない**（§8） |
| 文書 | `core/picking.py` の docstring、`main.py` の関数一覧コメント、`CLAUDE.md` の「所属確認 (Identify)」と「カメラ」の段落（§5.6） |

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 `MistApp._on_identify_pick`（`main.py` 1707〜1755 行目）

```python
    def _on_identify_pick(self, screen_pt: list[float]):
        self.panel.reset_identify_button()
        screen_pt = np.array(screen_pt)

        best_xyz = None
        best_dist2 = None
        best_key = None
        for key, indices in self.store.view_state["visible_indices"].items():
            if len(indices) == 0:
                continue
            xyz = self.store.pool_xyz(key)[indices]          # ← (K,3) の gather コピー
            try:
                projected, valid = self.scene.world_to_screen(xyz)   # ← (K,4) → (K,2)
            except ProjectionMismatchError as e:
                QMessageBox.critical(self, "エラー", str(e))
                return
            if not valid.any():
                continue
            d2 = np.where(valid, np.sum((projected - screen_pt) ** 2, axis=1), np.inf)
            i = np.argmin(d2)
            if best_dist2 is None or d2[i] < best_dist2:
                best_dist2 = d2[i]
                best_xyz = xyz[i]
                best_key = key

        if best_xyz is None or best_dist2 > CENTER_PICK_RADIUS_PX ** 2:
            self.scene.hide_pick_label()
            self.panel.set_status("No point near the click")
            return
        # …（所属名の組み立て → set_highlight → show_pick_label → set_status → _redraw）
```

`_on_center_pick`（1668〜1698 行目）は、この前半 20 行が `best_key` を持たないだけの
**完全な写し**。後半が `set_camera_center(best_xyz)` に変わる。

### 2.2 `PointCloudScene.world_to_screen`（`ui/scene.py` 850〜884 行目）

```python
        M = self.screen_projection_matrix()                  # ← 毎回チェーンから作り直す
        if not self.verify_projection_matrix(M, world_pts):  # ← 毎回1024点のサンプル検証
            raise ProjectionMismatchError(...)
        mapped = world_pts @ M[:3, :] + M[3, :]              # (N,4)
        w = mapped[:, 3]
        valid = w > 0
        safe_w = np.where(valid, w, 1.0)
        canvas_xy = mapped[:, :2] / safe_w[:, None]
        return canvas_xy, valid
```

**プールごとに呼ばれている**ので、行列の取得とサンプル検証もプールの数だけ走る。
個体を 200 本ロードしていれば 200 回。

### 2.3 候補集合は `visible_indices`（`core/tree_store.py` 801〜843 行目）

`_update_visible_indices` が `clip_mask`（Hide・ポリゴンクリップ）と
`height_range`（Height Clip）と eye を掛け合わせて、プールごとの行番号配列を作る。
`_vis_cache` が効くので、表示状態が変わらない限り**同じ ndarray オブジェクト**が返る。
クリップも高さ絞りも無いプールでは `indices` は全行（`len(indices) == len(xyz)`）。

### 2.4 `xyz` は `float64` の `(N,3)`

`load_source`（702 行目）は `np.empty((len(local_id), 3), dtype=np.float64)`、
`load_tree`（740 行目）は `np.ascontiguousarray(xyz, dtype=np.float64)`。
**1 点 24 バイト。**

### 2.5 目録 bbox はプールの実体より必ず広い

- `SourceEntry.bbox`（`core/project_store.py` 131 行目）はインポート時に
  ソース**全点**から測った箱（`add_source`、`core/tree_store.py` 559〜570 行目）。
  未分類プールはそのソースの `assignment == 0` の点だけなので、**必ず部分集合**。
- `TreeEntry.bbox`（同 140 行目）は `_refresh_tree_meta`（`core/tree_store.py`
  994〜1000 行目）が個体プールの内容が変わるたびに `_bbox_of(pool.xyz)` で作り直す。
  **その個体プールそのものの箱**。
- どちらも clip_mask と height_range は反映していない＝**実際に見えている点より広い**。

「広い箱」は棄却にだけ使える（§4.4）。この箱は Zoom to Fit（`visible_bbox()`、
510 行目）が既に使っているので、ここが狂えば Fit の時点で目に見える。

### 2.6 すでにある同じ形の実装

`_select_in_polygon`（`main.py` 1862〜1901 行目）が、ポリゴン選択で同じ問題を
既に解いている：**チャンク（`_PROJECT_CHUNK = 2_000_000`）単位の gather ＋ 単一 matmul ＋
スクリーン bbox で絞ってから本判定**。
呼び出し側（`_on_polygon_selected` 1356〜1367 行目）は、行列の取得と検証を
**ループの外で 1 回だけ**やっている。今回はこの流儀をピックにも持ち込む。

### 2.7 `_show_busy` はモーダルのビジーダイアログ（`main.py` 188〜196 行目）

```python
        dlg = QProgressDialog(message, None, 0, 0, self._dialog_parent())
        dlg.setWindowTitle("処理中")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setCancelButton(None)
        dlg.show()
        QApplication.processEvents()
```

`_on_polygon_selected` は**vispy のマウス押下コールバックの中から**これを呼んでいる
（1351 行目）。ピックのコールバック（`ui/scene.py` 645〜650 行目）も同じ
`_on_mouse_press` の中なので、経路としては実績がある。

---

## 3. なぜ遅いのか

### 3.1 1 クリックで何が起きているか

可視点 N 点、プール P 個のとき：

| 回数 | 内容 | 1点あたりの読み書き |
|---:|---|---:|
| P | `screen_projection_matrix()` ＋ 1024 点のチェーン検証 | — |
| N | `pool_xyz(key)[indices]` の gather コピー | 24B 読 + 24B 書 |
| N | `(K,3) @ (3,4)` の matmul → `(K,4)` | 24B 読 + 32B 書 |
| N | `w = mapped[:,3]` / `valid = w > 0` | 32B 読（飛び飛び） |
| N | `np.where(valid, w, 1.0)` → `(K,)` | 8B 書 |
| N | `mapped[:,:2] / safe_w[:,None]` → `(K,2)` | 16B 書 |
| N | `(projected - screen_pt) ** 2` → `(K,2)` | 16B 書 |
| N | `np.sum(..., axis=1)` → `(K,)` | 8B 書 |
| N | `np.where(valid, ..., np.inf)` → `(K,)` | 8B 書 |
| N | `np.argmin(d2)` | 8B 読 |

**1 点あたり 200 バイト前後の往復**を、20px の正方形に入るかどうかだけのために払っている。
実際に必要なのは「4 本の不等式を全部満たすか」の bool 1 個だけ。

### 3.2 一言でいうと

**画面全体ぶんの正確なスクリーン座標を作ってから 20px 四方で捨てている。**
20px 四方に入るかどうかは、割り算をする前の同次座標のままで判定できる（§4.1）。

### 3.3 実測（クラウド計測。実機ではない）

**計測環境**: Linux コンテナ（2 vCPU / 7GB）、Python 3.12、numpy 2.4.4。
**プロジェクトの実機（Windows / MSI）ではない**ので、**絶対値は当てにならない**。
倍率と「どこに時間が消えているか」を見るための数字。
再現コードは `main.py` の現行ループと §5.1 の提案実装をそのまま写したもの
（カメラは fov 45°・1600×900・見下ろし、クリック位置は点群の中心）。

| 構成 | 可視点数 | 現行 | 提案 | 倍率 |
|---|---:|---:|---:|---:|
| ソース1本 100万点 | 1,000,000 | 80.8 ms | **11.7 ms** | 6.9× |
| ソース1本 500万点 | 5,000,000 | 455.2 ms | **62.0 ms** | 7.3× |
| ソース1本 1000万点 | 10,000,000 | 943.0 ms | **119.4 ms** | 7.9× |
| ソース1本 2000万点 | 20,000,000 | 1,778.1 ms | **242.7 ms** | 7.3× |
| 1000万点 ＋ Hide で 40% 非表示 | 5,999,187 | 517.3 ms | **150.1 ms** | 3.4× |
| ソース1000万点 ＋ 個体200本×5万点 | 20,000,000 | 1,528.6 ms | **152.5 ms** | 10.0× |
| 個体500本×2万点（ソース無し） | 10,000,000 | 692.7 ms | **35.8 ms** | 19.4× |

**点群から外れた場所をクリックしたとき**（目録 bbox でプールごと飛ばせる場合）：

| 構成 | 現行 | 提案 |
|---|---:|---:|
| ソース1本 2000万点 | 1,764.3 ms | **0.03 ms** |
| ソース1000万点 ＋ 個体200本 | 1,557.6 ms | **1.9 ms** |
| 個体500本×2万点 | 679.5 ms | **4.9 ms** |

ただし**点群の広がりの内側をクリックして外した**場合は箱で飛ばせないので、
当たりと同じだけ掛かる（0.1〜0.25 秒）。ここは正直に書いておく。

**なぜ Hide 中だけ 3.4× に落ちるか**：`visible_indices` の行番号配列で
gather するコピー（飛び飛びの読み出し）が残り、それが 1000万点で約 90ms を占めるため。
gather を避ける案は §6-3 で却下（ユーザー決定）。

**内訳（1000万点・クリップ無し）**：

| 段 | 所要 |
|---|---:|
| `xyz` を 1 回読むだけの下限（`xyz.sum()`） | 20.9 ms |
| `(4,3) @ (3,C)` の matmul（チャンク 26万点） | 約 45 ms |
| 4 本の不等式の判定と `flatnonzero` | 約 60 ms |
| 生き残り（数十点）の距離計算 | 0.01 ms 未満 |
| **合計** | **119 ms** |

チャンク幅は L3 に収まるかどうかで効く（1000万点・4 行版）：

| チャンク | 所要 |
|---:|---:|
| 65,536 | 71.0 ms |
| **262,144** | **66.9 ms** |
| 1,000,000 | 87.0 ms |
| 2,000,000 | 106.1 ms |
| 分割しない | 125.9 ms |

**26万点を採用する**。`_select_in_polygon` の 200万点より小さいのは、
ピックは中間結果 `(4,C)` を最後まで使い回すのに対し、ポリゴンは
bbox 生存点だけを次段へ渡すため（性質が違うので値を揃えない、§7-2）。

`(N,4)` のまま列ごとに判定する書き方（`h[:,0]` などの飛び飛び読み）は
**157.8ms**、行方向に連続な `(4,N)` にすると **105.7ms**。
`np.einsum` は 220.8ms で論外。

### 3.4 一時メモリ

`tracemalloc` で 1 クリックぶんのピーク（1000万点・クリップ無し）：

| | ピーク |
|---|---:|
| 現行 | **970 MB** |
| 提案 | **10 MB**（`(4, 262144)` の再利用バッファ 8.4MB ＋ 生き残り） |

`xyz` 本体（240MB）とは別にこれだけ確保している。
**5000万点なら一時配列だけで 5GB 近く**になり、クリック 1 回で `MemoryError`
になり得る。提案版のピークはチャンク幅で決まるので**可視点数に依存しない**。

---

## 4. 設計

### 4.1 「20px 四方に入る」は割り算する前に判定できる

同次座標の展開は `h = xyz @ M[:3,:] + M[3,:]`、スクリーン座標は
`(h0/h3, h1/h3)`（`h3 = w > 0` のとき、`ui/scene.py` 850〜884 行目）。
クリック位置を `(cx, cy)`、半径を `R` とすると、正方形に入る条件は

```
|h0/w - cx| <= R  かつ  |h1/w - cy| <= R      (w > 0)
```

両辺に `w (> 0)` を掛けると、**割り算が消えて 4 本の 1 次不等式**になる：

```
g1 = h0 - (cx - R)·w >= 0
g2 = (cx + R)·w - h0 >= 0
g3 = h1 - (cy - R)·w >= 0
g4 = (cy + R)·w - h1 >= 0
```

`h0, h1, w` はどれも `xyz` の 1 次式なので、`gi` も `xyz` の 1 次式
（`gi = a_i · p + c_i`）。つまり `(4,3)` の行列 1 本で全部まとめて出せる。

**`w > 0` を別に調べる必要はない。** `g1 + g2 = 2R·w` なので、
`g1 >= 0` かつ `g2 >= 0` なら自動的に `w >= 0`。
（`w == 0` はカメラの光学中心そのもので、そのとき `h0 = h1 = 0` も要求される。
実際の点群では起こらないが、生き残りの数十点に対しては従来どおり `w > 0` を
明示的に確かめるので取りこぼさない。）

### 4.2 生き残りだけ本当の距離を出す

4 本を通った点は 20px 四方の中にいる。その数十点にだけ
`h = xyz @ M[:3,:] + M[3,:]` → `w > 0` → 割り算 → 距離、を従来どおり行う。
最後に `best_d2 > R²` で弾くのも従来どおり
（正方形の角は `R` より遠いので、この判定は**今も必要**）。

**現行と答えが一致する理由**：正方形は半径 `R` の円を含む。
「正方形の中でいちばん近い点」の距離が `R` を超えるなら、円の中には点が 1 つも無い
（円の中の点はすべて正方形の中にあり、それはもっと近いはずだから）。
`R` 以内なら、それは全体の最近傍でもある。**どちらの場合も現行と同じ答えになる。**

同点のときの選ばれ方も変わらない。プールの走査順（`visible_indices` の dict 順）も、
プール内の行番号の昇順も、`<`（狭義）で更新するのも現行のまま。

### 4.3 チャンクは `(4, C)` の行方向に取る

`np.matmul(a, sub.T, out=g[:, :C])` で `(4, C)`（行が連続）に書くと、
続く 4 本の比較が連続配列に対する 1 パスになる。
`(C, 4)` にして列ごとに見ると飛び飛びの読み出しになり、1.5 倍遅い（§3.3）。

バッファ `(4, PICK_CHUNK)` は**クリック 1 回につき 1 個作って全プールで使い回す**。
プールごとに確保すると個体 500 本で 500 回の 8MB 確保になる。

### 4.4 プールごと飛ばす（箱の棄却）

`gi` は 1 次式なので、**軸平行な箱の上での最大値は角のどれかで取る**。
角を 8 個並べる必要すら無く、軸ごとに大きい方を採ればよい：

```
max_over_box(g_i) = Σ_k max(a_ik · lo_k, a_ik · hi_k) + c_i
```

どれか 1 本でも `max < 0` なら、その箱の中の点は 1 つも `gi >= 0` を満たさない＝
**そのプールは 1 点も触らずに飛ばせる**。

箱には**目録 bbox**（§2.5）を使う。`npy` も `xyz` も読まない（O(1)）。
clip も高さ絞りも反映していない**広めの箱**だが、
広い箱で棄却できるなら狭い箱でも棄却できるので**判定は常に安全側**。
逆に、Hide で実体が小さくなっても棄却は強くならない（§7-1 の妥協）。

透視投影でも成り立つ：判定はスクリーン座標ではなく `xyz` の 1 次式の上でやっており、
カメラの後ろ（`w < 0`）の点も `gi` の符号で自然に落ちる。**場合分けは要らない。**

### 4.5 一致確認（クラウドで実施済み）

乱数で 2,200 通り試して、**現行実装と提案実装の戻り値（プール・座標・当たり外れ）が
完全に一致**することを確認した。

| 条件 | 試行 | 不一致 |
|---|---:|---:|
| カメラ方位 0〜360°、仰角 ±89°、距離 5〜400、クリック位置は画面全域、6 プール（半分はクリップ有り） | 2,000 | **0** |
| カメラが点群の内部／真後ろ（距離 0.2〜5、点群の中に入り込む） | 200 | **0** |

当たったのは 2,000 回中 155 回（残りは「近くに点が無い」で、これも一致）。
箱の棄却を入れた場合と入れない場合の両方で一致を確認している。

### 4.6 行列の取得と検証はクリックごとに 1 回

現行はプールごとに `world_to_screen` を呼ぶので、行列の取得とチェーン検証が
プールの数だけ走る。それだけでなく、**プールごとに違う行列で投影し得る**
（間にカメラが動けば）という穴がある。`_on_polygon_selected` と同じく
**クリックの最初に 1 回だけ**取って全プールで使い回す。
検証も先頭の非空プールの先頭 1024 点で 1 回だけ。

ダイアログがモーダルなので、探索中にカメラが動くことはない（§7-4）。

### 4.7 ダイアログ

ユーザー決定により**クリック直後に必ず出す**。`_show_busy("検索中...")` をそのまま使う。
閉じるのは `_redraw()` の後（§5.4）。

---

## 5. 実装

### 5.1 `core/picking.py`（新規）

```python
"""クリック位置に最も近い可視点を探す（Identify / Set Center 共通）。

docs/identify_speed_plan.md §4。

Qtにもvispyにも`TreeStore`にも依存しない純numpy（呼び出し側が`pool_xyz`と
`visible_indices`と投影行列を渡す）。`core/cloud_distance.py`と同じ立ち位置で、
tests/から手で組んだ小さなndarrayだけで叩ける。

考え方は「20px四方に入るかどうかは、同次座標を割り算する前に判定できる」の一点
（§4.1）。画面全体ぶんの正確なスクリーン座標を作ってから捨てる必要は無い。
"""

from __future__ import annotations

import numpy as np

# 1チャンクの点数。中間結果 (4,C) がL3に収まる大きさで最速（§3.3の実測）。
# ポリゴン選択の_PROJECT_CHUNK(200万点)とは性質が違うので値を揃えない（§7-2）。
PICK_CHUNK = 262_144


def pick_planes(M: np.ndarray, screen_pt, radius_px: float) -> tuple[np.ndarray, np.ndarray]:
    """クリック位置を中心とする ±radius_px の正方形を、ワールド座標の4本の1次不等式にする。

    戻り値 (a, c) は a[i] @ p + c[i] >= 0 を4本すべて満たすことが
    「点pはその正方形の中に投影される（かつカメラの前にある）」と同値になるよう作る
    （§4.1）。w > 0 の判定を別に持つ必要は無い（g1 + g2 = 2R·w のため）。

    Parameters
    ----------
    M         : (4,4) scene→canvasの合成同次変換行列（行ベクトル規約、
                PointCloudScene.screen_projection_matrix() の戻り値）
    screen_pt : (2,)  クリック位置（canvas座標）
    radius_px : float 正方形の半径（px）

    Returns
    -------
    a : (4,3) C連続
    c : (4,)
    """
    cx = float(screen_pt[0])
    cy = float(screen_pt[1])
    r = float(radius_px)
    A = M[:3, :]
    b = M[3, :]
    a = np.stack([
        A[:, 0] - (cx - r) * A[:, 3],
        (cx + r) * A[:, 3] - A[:, 0],
        A[:, 1] - (cy - r) * A[:, 3],
        (cy + r) * A[:, 3] - A[:, 1],
    ])
    c = np.array([
        b[0] - (cx - r) * b[3],
        (cx + r) * b[3] - b[0],
        b[1] - (cy - r) * b[3],
        (cy + r) * b[3] - b[1],
    ])
    return np.ascontiguousarray(a), c


def box_rejects(a: np.ndarray, c: np.ndarray, bbox) -> bool:
    """軸平行な箱の中に候補が1点も入り得ないならTrue（§4.4）。

    1次式の箱の上での最大値は軸ごとに大きい方を採れば出る。どれか1本でも
    最大値が負なら、その箱の中の点は1つも不等式を満たせない。

    bbox は ((x_min,y_min,z_min), (x_max,y_max,z_max))（core.project_store.BBox）。
    **実体より広い箱を渡してよい**（広い箱で棄却できるなら狭い箱でも棄却できる）。
    Trueなら「1点も触らずに飛ばしてよい」。Falseは「入るかもしれない」でしかない。
    """
    lo = np.asarray(bbox[0], dtype=np.float64)
    hi = np.asarray(bbox[1], dtype=np.float64)
    upper = np.where(a > 0.0, a * hi, a * lo).sum(axis=1) + c
    return bool((upper < 0.0).any())


def nearest_on_screen(xyz: np.ndarray, indices: np.ndarray, M: np.ndarray,
                      a: np.ndarray, c: np.ndarray, screen_pt,
                      chunk: int = PICK_CHUNK,
                      buf: np.ndarray | None = None) -> tuple[int | None, float]:
    """プール1つ分。正方形に入る点のうち、クリック位置に最も近い行番号と距離²を返す。

    見つからなければ (None, inf)。距離²は正方形の角のぶん radius² を超え得るので、
    呼び出し側で radius² と比べて捨てること（§4.2）。

    - チャンク単位。全候補ぶんの (K,3) コピーは作らない
    - クリップも高さ絞りも無いプール（len(indices) == len(xyz)）では
      gatherせずスライスで読む
    - 4本の不等式を (4,C) の行方向に一括評価し、生き残りにだけ本当の距離を出す
    - buf は (4, chunk) 以上の作業配列。全プールで使い回す（§4.3）

    Returns
    -------
    (row, d2) : row は xyz への行番号（indices の添字ではない）
    """
    n = len(indices)
    if n == 0:
        return None, np.inf
    full = (n == len(xyz))  # クリップも高さ絞りも無い → gatherしない
    A = M[:3, :]
    b = M[3, :]
    if buf is None:
        buf = np.empty((4, min(chunk, n)), dtype=np.float64)

    best_row: int | None = None
    best_d2 = np.inf
    pt = np.asarray(screen_pt, dtype=np.float64)

    for s in range(0, n, chunk):
        rows = indices[s:s + chunk]
        k = len(rows)
        sub = xyz[s:s + k] if full else xyz[rows]

        g = buf[:, :k]
        np.matmul(a, sub.T, out=g)      # (4,k) 行方向に連続
        g += c[:, None]
        m = g[0] >= 0.0
        m &= g[1] >= 0.0
        m &= g[2] >= 0.0
        m &= g[3] >= 0.0
        ci = np.flatnonzero(m)
        if len(ci) == 0:
            continue

        cand = sub[ci]
        h = cand @ A + b
        w = h[:, 3]
        ok = w > 0.0                     # 光学中心ちょうどの退化点を落とす（§4.1）
        if not ok.any():
            continue
        xy = h[:, :2] / np.where(ok, w, 1.0)[:, None]
        d2 = np.where(ok, ((xy - pt) ** 2).sum(axis=1), np.inf)
        j = int(np.argmin(d2))
        if d2[j] < best_d2:
            best_d2 = float(d2[j])
            best_row = int(rows[ci[j]])

    return best_row, best_d2
```

### 5.2 `core/tree_store.py`: `pool_bbox` を足す（読み取りのみ）

`pool_xyz`（673 行目）の直後に置く。

```python
    def pool_bbox(self, key: PoolKey) -> ps.BBox | None:
        """プールの目録bbox。npyもxyzも読まない（§11.4）。

        未分類プールにはソース**全体**の箱（プールはその部分集合）、個体プールには
        その個体そのものの箱（`_refresh_tree_meta`が編集のたびに測り直す）を返す。
        clip_maskもheight_rangeも反映していないので、**実際に見えている点より広い**。
        ピックのプール単位の棄却（docs/identify_speed_plan.md §4.4）専用で、
        「この箱の外なら1点も無い」という向きにだけ使うこと。
        実測の箱が要るときは`_pool_xyz_bounds`（そちらは1パス測りに行く）。
        """
        kind, ident = key
        entry = (self.meta.sources.get(ident) if kind == POOL_SOURCE
                 else self.meta.trees.get(ident))
        return None if entry is None else entry.bbox
```

`core/tree_store.py` 冒頭の関数一覧コメント（78〜82 行目のあたり）にも 1 行足す：

```
TreeStore.pool_bbox    ：　プール1つ分の目録bbox（ピックの棄却用。実体より広い、§4.4）
```

### 5.3 `main.py`: 共通ヘルパ `_pick_nearest_visible`

`_on_center_pick` の直前（1668 行目のあたり）に置く。import は先頭に
`from core import picking as pk` を足す（`ProjectionMismatchError` は既に import 済み）。

```python
    def _pick_nearest_visible(self, screen_pt) -> tuple[PoolKey, np.ndarray, float] | None:
        """クリック位置から CENTER_PICK_RADIUS_PX 以内で最も近い可視点を返す。

        戻り値は (key, xyz(3,), 距離²) か、近くに点が無ければ None。
        Identify（所属表示）と Set Center（回転中心）で共有する
        （docs/identify_speed_plan.md §4）。

        候補集合は`visible_indices`＝ポリゴン選択と同じ、eye・clip・高さ絞りを
        通った点だけ。投影行列はクリックごとに1回だけ取って全プールで使い回す
        （プールごとに取り直すと、途中でカメラが動いたとき別々の行列で投影される）。

        Raises
        ------
        ProjectionMismatchError
            合成行列がvispyのチェーン変換と一致しなかった場合。呼び出し側で
            エラー表示のうえピックを中止すること。
        """
        screen_pt = np.asarray(screen_pt, dtype=np.float64)
        candidates = self.store.view_state["visible_indices"]

        M = self.scene.screen_projection_matrix()
        for key, indices in candidates.items():          # 先頭の非空プールで1回だけ検証
            if len(indices) > 0:
                sample = self.store.pool_xyz(key)[indices[:1024]]
                if not self.scene.verify_projection_matrix(M, sample):
                    raise ProjectionMismatchError(
                        "投影行列がvispyのチェーン変換と一致しません（カメラ構成に"
                        "非線形変換が混入した可能性があります）。"
                    )
                break

        a, c = pk.pick_planes(M, screen_pt, CENTER_PICK_RADIUS_PX)
        buf = np.empty((4, pk.PICK_CHUNK), dtype=np.float64)

        best_key = None
        best_xyz = None
        best_d2 = np.inf
        for key, indices in candidates.items():
            if len(indices) == 0:
                continue
            bbox = self.store.pool_bbox(key)
            if bbox is not None and pk.box_rejects(a, c, bbox):
                continue                                  # 1点も触らずに飛ばす（§4.4）
            xyz = self.store.pool_xyz(key)
            row, d2 = pk.nearest_on_screen(xyz, indices, M, a, c, screen_pt, buf=buf)
            if row is not None and d2 < best_d2:
                best_d2 = d2
                best_xyz = xyz[row]
                best_key = key

        if best_xyz is None or best_d2 > CENTER_PICK_RADIUS_PX ** 2:
            return None                                   # 正方形の角は半径より遠い（§4.2）
        return best_key, best_xyz, best_d2
```

### 5.4 `main.py`: `_on_identify_pick` を置き換える（1707〜1755 行目）

```python
    def _on_identify_pick(self, screen_pt: list[float]):
        """クリック位置に最も近い可視点の所属を表示する。

        点がどのプールにあるかが所属そのものなので、assignmentを引く必要はない（§6.1）。
        探索は`_pick_nearest_visible`（docs/identify_speed_plan.md §4）。
        可視点が多いと待たされるのでビジーダイアログを出す。閉じるのは`_redraw()`の後
        ——ハイライト色の変更は、そのプールのレイヤーをGPUへ積み直させるので、
        大きいソースを当てたときはそちらも待ち時間のうち（§5.4）。
        """
        self.panel.reset_identify_button()
        dlg = self._show_busy("検索中...")
        try:
            hit = self._pick_nearest_visible(screen_pt)
        except ProjectionMismatchError as e:
            dlg.close()
            QMessageBox.critical(self, "エラー", str(e))
            return

        if hit is None:
            dlg.close()
            self.scene.hide_pick_label()
            self.panel.set_status("No point near the click")
            return

        best_key, _best_xyz, _d2 = hit
        kind, ident = best_key
        if kind == POOL_SOURCE:
            text = f"source / {self.store.meta.sources[ident].name}"
            self._highlighted_source_id = ident
            self._highlighted_tree_id = None
        else:
            text = f"tree / {self.store.meta.trees[ident].name}"
            self._highlighted_tree_id = ident
            self._highlighted_source_id = None

        self._identify_active = True
        self.right_panel.set_highlight(self._highlighted_source_id, self._highlighted_tree_id)
        self._redraw()
        dlg.close()
        self.scene.show_pick_label(text)
        self.panel.set_status(text)
```

現行との違いは**探索部分と `dlg` だけ**。所属名の組み立て、`_identify_active`、
`set_highlight`、`show_pick_label`、`set_status`、`_redraw` は 1 行も変えない。
**並びだけ変える**：`show_pick_label` と `set_status` を `_redraw()` と `dlg.close()` の
後ろへ回す（ラベルはモーダルが消えてから出す）。

### 5.5 `main.py`: `_on_center_pick` を置き換える（1668〜1698 行目）

```python
    def _on_center_pick(self, screen_pt: list[float]):
        """クリック位置に最も近い可視点へ回転中心を移す。

        探索は`_on_identify_pick`と同じ`_pick_nearest_visible`
        （docs/identify_speed_plan.md §4）。
        """
        self.panel.reset_center_pick_button()
        dlg = self._show_busy("検索中...")
        try:
            hit = self._pick_nearest_visible(screen_pt)
        except ProjectionMismatchError as e:
            dlg.close()
            QMessageBox.critical(self, "エラー", str(e))
            return

        if hit is None:
            dlg.close()
            self.panel.set_status("回転中心: 近くに点が見つかりませんでした")
            return

        _key, best_xyz, _d2 = hit
        dlg.close()
        self.scene.set_camera_center(best_xyz)
        self.panel.set_status(
            f"回転中心を移動: ({best_xyz[0]:.2f}, {best_xyz[1]:.2f}, {best_xyz[2]:.2f})"
        )
```

`set_camera_center` は 0.3 秒のアニメーション（60fps の `Timer`）なので、
**ダイアログを閉じてから**呼ぶ。モーダルが乗ったままだとアニメーションが
そのぶん遅れて見える。

### 5.6 docstring と文書

- `main.py` 冒頭の関数一覧（92〜100 行目のあたり）に 1 行：
  `MistApp._pick_nearest_visible ：　クリック位置に最も近い可視点を探す（Identify/Set Center共通）`
- `CLAUDE.md`「所属確認 (Identify)」（1133〜1162 行目）：
  「`TreeStore.view_state["visible_indices"]` をスキャンする」という記述を、
  ①クリック位置 ±20px の正方形を 4 本の 1 次不等式にしてチャンク判定すること、
  ②目録 bbox で箱ごと飛ばすプールがあること、
  ③`_show_busy("検索中...")` が出ること、④`_on_center_pick` と共有であること、
  に更新する。`docs/identify_speed_plan.md` を参照として足す。
- `CLAUDE.md`「カメラ」の "Set Center"/"Set Pivot" の段落（1547〜1554 行目）：
  同じヘルパを使うようになった旨を 1 文。
- `CLAUDE.md` の `world_to_screen` の段落（1556〜1573 行目）：
  「callers — `_on_center_pick`, `_on_identify_pick`」という記述が**古くなる**。
  ピックは `screen_projection_matrix` + `verify_projection_matrix` を直接使い、
  `world_to_screen` は基準実装として残る、と書き直す（§6-7）。

---

## 6. 却下した案

| 案 | なぜ却下したか |
|---|---|
| 1. 何も速くせず、ダイアログを出すだけ | 2000万点で 1.8 秒。ダイアログが出ても待ち時間は消えない。しかも一時配列が 970MB あり、点数が増えると `MemoryError` に向かう |
| 2. 投影を `float32` にする | 実測で matmul が 63ms → 35ms。ただし座標が 10⁵ 規模（平面直角座標系）なので `float32` の相対誤差 6e-8 が絶対 3mm に効き、ズームすると数 px ずれる。原点を引いた `float32` 複製を持てば解決するが **1 点 +12 バイト**（5000万点で +600MB）。精度とメモリを 2 段引き換えにするほどの差ではない |
| 3. `clip_mask` で連続投影して gather を避ける | Hide 中に 496ms → 95ms（5.2×。§3.3 の gather 版は 144ms）。ただし「可視とは何か」の定義が `_update_visible_indices` 以外にもう 1 か所増える。`_visible_masks` の注意書き（`core/tree_store.py` 845〜850 行目）と同じ罠を自分で増やすことになる。**ユーザー判断で却下** |
| 4. KD木 / ボクセル索引をプールごとに持つ | ピックは O(log N) になるが、2000万点の `cKDTree` は構築に数秒・メモリ数百MB。Hide や高さ絞りのたびに候補集合が変わり、索引の外で絞り直しが要る。1 クリック 0.12 秒のために持つ道具ではない |
| 5. GPU ピッキング（プール別の色でオフスクリーンに描いて 1px 読む） | 原理的には可視点数に依存しない。ただし LOD 間引き（`_lod_step`／`STATIC_BUDGET`）で**画面に出ていない点は拾えない**、点サイズ 1.5px と DPI 拡大で当たり判定が変わる、`Markers` を picking 用に差し替える経路が増える。「見えた通り」の意味が今と変わってしまう |
| 6. ワーカースレッドで探索してキャンセルを付ける | モーダルで入力を止めれば十分（§7-4）。スレッド中にカメラが動くと投影行列が変わり、「クリックした瞬間の画面」との対応が崩れる。**ユーザー判断でキャンセル無し** |
| 7. 呼び出しが無くなる `world_to_screen` を消す | 行列経路の `w > 0` の意味論と `verify_projection_matrix` の説明がここにぶら下がっており、`CLAUDE.md` 1556〜1573 行目がまるごとこの関数の話。消すと「なぜサンプル検証しているのか」の根拠が散る。**残す**（`_map_via_chain` が検証専用で残っているのと同じ扱い） |
| 8. `(N,4)` のまま列ごとに不等式を見る | 飛び飛びの読み出しで 157.8ms（行方向 `(4,N)` は 105.7ms）。`np.einsum` は 220.8ms |
| 9. 早期打ち切り（見つかった距離で正方形を縮める） | 生き残りの距離計算は全体の 0.01% 未満で、縮めても matmul の回数は減らない。プール走査順に依存する枝刈りは一致確認も面倒になる |

---

## 7. 意図的な妥協

1. **箱の棄却は目録 bbox（clip・高さ絞り前）で行う。**
   Hide で実体が小さくなっても箱は縮まないので、棄却は弱いままになる。
   棄却に失敗しても走査するだけで**答えは変わらない**。実測の箱
   （`_pool_xyz_bounds`）を使えば強くなるが、クリップ直後の 1 回目に
   1000万点ぶんの測り直し（約 150ms）を払う。無料の箱で足りる。
2. **チャンク幅をポリゴン選択（200万点）と揃えない。**
   使い方が違う（§3.3）。値が 2 つ並ぶことになるが、揃えるほうが害が大きい。
3. **点群の広がりの内側で外したクリックは速くならない。**
   箱で飛ばせないので当たりと同じだけ掛かる。ダイアログはそのためにもある。
4. **探索中はモーダルで入力を止める。**
   `_show_busy` は `WindowModal` なので、探索中にカメラを回すことはできない。
   `QApplication.processEvents()` はダイアログを出すときの 1 回だけで、
   チャンクごとには呼ばない（他の重い処理と同じ流儀）。そのぶん Windows の
   「応答なし」表示が出る可能性は残るが、アプリ全体で統一されているほうがよい。
5. **所属ラベルの位置は今までどおり「現在のカーソル位置」。**
   `show_pick_label`（`ui/scene.py` 596〜604 行目）は `QCursor.pos()` を見る。
   探索中にマウスを動かせばラベルはそちらに出る。今もピックが遅ければ同じことが
   起きるので**新しい不具合ではない**。直し方は §10。

---

## 8. テスト（`tests/test_picking.py` を新規）

`QApplication` は立てない。`core/picking.py` は Qt も vispy も `TreeStore` も
import しないので、手で組んだ小さな ndarray だけで成立する
（`tests/test_cloud_distance.py` と同じ立て付け）。
偽シーン・偽ストアで `MistApp._on_identify_pick` を叩く部分は
`tests/test_scene_flush.py` の `_make_app` と同じ手口。

**ヘルパ**（テスト内に置く）

- `_make_matrix(...)`: 見下ろしカメラの view×projection×viewport を組んだ `(4,4)`。
  `ui/scene.py` の行ベクトル規約（`pts_h @ M`）に合わせる。
- `_reference(xyz, indices, M, pt, radius)`: **現行 `main.py` の式をそのまま写した**
  総当たり実装。これが正解の定義。

**純 numpy（9 件）**

1. `test_planes_accept_the_click_itself`
   クリック位置ちょうどに投影される点が 4 本すべてを満たす。
2. `test_planes_reject_outside_the_square`
   クリックから 21px 離れた点は少なくとも 1 本を満たさない（`radius=20`）。
3. `test_planes_reject_behind_camera`
   カメラの後ろの点は、画面上の見かけの位置がクリック位置と重なっていても落ちる
   （`w < 0` の符号反転で拾われた過去の不具合、`CLAUDE.md` 1556〜1564 行目）。
4. `test_box_rejects_far_away_pool`
   クリックから十分離れたところにある箱は `box_rejects` が True。
5. `test_box_never_rejects_a_pool_that_contains_a_hit`
   乱数 300 通り。`_reference` が当たりを返すのに `box_rejects` が True を返すケースが
   **1 件も無い**（棄却が安全側であることの固定）。
6. `test_nearest_matches_reference`
   乱数 200 通り（カメラ方位・仰角・距離、クリック位置、プールの位置）で
   `nearest_on_screen` ＋ 半径判定が `_reference` と一致。
7. `test_chunk_boundary`
   20 点のプールを `chunk=7` で走らせても、`chunk` が十分大きいときと同じ行が返る。
   最近傍がチャンクの境界（7 番目・14 番目）に来る配置を明示的に作る。
8. `test_gather_path_matches_full_path`
   同じ点群に対し、`indices = arange(n)`（スライス経路）と
   `indices = arange(n)[::1]` を手で作った部分集合（gather 経路）で、
   同じ点を選ぶ。
9. `test_empty_and_all_behind`
   `indices` が空、および全点がカメラの後ろのとき `(None, inf)`。

**`MistApp._on_identify_pick`（3 件）**

偽 `store`（`view_state["visible_indices"]` / `pool_xyz` / `pool_bbox` / `meta`）と
偽 `scene`（`screen_projection_matrix` / `verify_projection_matrix` /
`show_pick_label` / `hide_pick_label`）、偽 `panel` / `right_panel`、
`_show_busy` は呼び出しを記録するだけのダミーに差し替える。

10. `test_busy_dialog_is_closed_on_every_path`
    当たり・外れ・`ProjectionMismatchError` の 3 経路すべてで
    `dlg.close()` が 1 回呼ばれる（**出したまま帰る経路が無い**ことの固定）。
11. `test_hit_sets_highlight_and_label`
    個体プールに当てたとき `_identify_active` が True、
    `right_panel.set_highlight(None, tree_id)`、ラベルが `"tree / <name>"`。
12. `test_miss_hides_label_and_keeps_highlight_untouched`
    外したとき `hide_pick_label()` が呼ばれ、`set_highlight` は呼ばれない
    （現行の挙動を変えない）。

`.venv/Scripts/python.exe -m pytest tests/ -q` が全部通ること。**既存テストは変更しない。**

---

## 9. 手動確認（実機でのみ確かめられる項目）

1. 大きいソース（数百万点以上）をロードして Identify → **「検索中...」が出て消え**、
   所属ラベルとステータスが今までどおり出る。
2. 点群から外れた画面の隅をクリック → 即座に「No point near the click」。
3. 個体を多数ロードした状態で個体の上をクリック → 正しい個体名が出て、
   右パネルの行がハイライトされスクロールする（`docs/identify_scroll_plan.md`）。
4. **Escape**：ピック中の取り消し、および結果表示後のハイライト解除が今までどおり。
5. **Hide の後**にクリック → 隠した点は拾わない。
6. **Height Clip で絞った後**にクリック → 絞りで消えている高さの点は拾わない。
   （目録 bbox は高さ絞りを反映していないが、`visible_indices` が効くので拾わない）
7. 真上から見下ろすなど、**カメラの後ろに点がある向き**で、
   背面の点が拾われない。
8. **Set Center** も同じく動き、回転中心が 0.3 秒で移動する。
9. **検索中ダイアログの後に左ドラッグで回転**しても、仰角が ±90°（Z軸）に張り付かない
   （`ui/scene.py` 678〜684 行目の `press_event` を捨てる対処が効いていること。
   モーダルで release を取りこぼす経路が 1 つ増えるため、ここは必ず見る）。
10. Advance テーブルなどのモーダルを出した状態から Identify したとき、
    ダイアログが手前に出る（`_dialog_parent()`、`main.py` 198〜202 行目）。

---

## 10. 将来の余地（今回はやらない）

- **所属ラベルをクリック位置に出す。** `show_pick_label(text, canvas_pt=None)` に
  して、`_on_identify_pick` がクリック座標を渡す。ただし vispy の `event.pos` は
  canvas のピクセル座標で、`QCursor.pos()` を `mapFromGlobal` した Qt のウィジェット
  座標とは **High-DPI 拡大時にずれる**（`AA_EnableHighDpiScaling` 有効、`main.py`
  1905〜1907 行目）。`devicePixelRatioF()` で割る必要があるかを実機で確かめてから。
- **ポリゴン選択も同じ枝刈りに寄せる。** `_select_in_polygon` はポリゴンの
  スクリーン bbox で絞っているので、ポリゴンの bbox を 4 本の不等式にすれば
  そのまま使える。目録 bbox によるプール棄却も効く。今回は触らない
  （選択は既に `_show_busy` が出ており、体感の問題が報告されていない）。
- **Hide 中の gather を避ける。** §6-3。必要になったら `TreeStore` 側に
  「可視かどうか」を 1 か所で答える API を先に用意してから。

---

## 11. 実装プロンプト

> 作業ツリーで、`docs/identify_speed_plan.md` に沿って、Identify Point と
> Set Center のピックを高速化し、探索中にビジーダイアログを出してください。
> 永続層（`project.json` / `revs/` / `data/`）には触らないこと。
> `ui/scene.py` は **1 行も変えないこと**（`world_to_screen` も残すこと）。
> `_select_in_polygon` と `_on_polygon_selected` も変えないこと。
> 拾う点・表示・操作は 1 つも変えないこと（速くなることとダイアログだけ）。
>
> 1. `core/picking.py` を新規作成し、§5.1 の `PICK_CHUNK` /
>    `pick_planes` / `box_rejects` / `nearest_on_screen` をそのまま置く。
>    Qt・vispy・`TreeStore` を import しないこと。docstring に §4.1
>    （20px 四方の判定は割り算の前に 4 本の 1 次不等式でできる。`g1+g2 = 2R·w`
>    なので `w > 0` を別に持たなくてよい）、§4.2（正方形の角は半径より遠いので
>    呼び出し側の半径判定は残す）、§4.3（`(4,C)` の行方向・バッファの使い回し）、
>    §4.4（箱の上での 1 次式の最大値・広い箱を渡してよい）を残すこと。
> 2. `core/tree_store.py` に §5.2 の `pool_bbox` を `pool_xyz` の直後に足す。
>    **読み取りだけ**。`_pool_xyz_bounds` も `_update_visible_indices` も
>    `_vis_cache` も `_xyz_cache` も 1 行も変えないこと。
>    冒頭の関数一覧コメントに 1 行足す。
> 3. `main.py`：
>    - 先頭に `from core import picking as pk` を足す
>    - §5.3 の `_pick_nearest_visible` を `_on_center_pick` の直前に足す
>    - `_on_identify_pick` を §5.4 に、`_on_center_pick` を §5.5 に差し替える
>    - `_show_busy` / `_dialog_parent` / `_redraw` / `CENTER_PICK_RADIUS_PX` /
>      `_select_in_polygon` / `_points_in_polygon` / `_PROJECT_CHUNK` は変えない
>    - `dlg.close()` が**全経路**（当たり・外れ・`ProjectionMismatchError`）に
>      あることを確かめる
>    - 冒頭の関数一覧コメントに `_pick_nearest_visible` を 1 行足す
> 4. `tests/test_picking.py` を新規作成し、§8 の 12 件を書く。
>    `_reference` は**現行 `main.py` の式をそのまま写す**こと（これが正解の定義）。
>    **`QApplication` は立てないこと。**
>    `.venv/Scripts/python.exe -m pytest tests/ -q` が全部通ること。
>    既存テストは 1 行も変更しないこと。
> 5. 文書（§5.6）：`CLAUDE.md` の「所属確認 (Identify)」の段落、
>    「カメラ」の "Set Center"/"Set Pivot" の段落、`world_to_screen` の段落
>    （**`_on_center_pick` / `_on_identify_pick` が呼び出し側だという記述が
>    古くなる**）を更新する。それ以外の段落は書き替えないこと。
> 6. 最後に、変更したファイルの一覧と、§9 の手動確認のうち**コードだけでは
>    確かめられない項目の番号**を挙げてください。とくに項目 9
>    （モーダル後の回転で仰角が張り付かないか）は必ず挙げること。
>    **コミットはしないこと**（人間が行う）。
