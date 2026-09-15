# C2C 距離をパネルの表示プロパティに出す

ロード済み Advance テーブルの C2C（点群間距離）で計算した `距離(m)` を、右パネル
「ロード済み」グループ見出しの **⇅ から選べる 4 つ目のプロパティ**にする計画。
**計算していないときは候補に出ない** ―― 直近の結果を持っているときだけ `距離` が生える。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）には一切触らない。** `.npy` も開かない。
  距離は保存しない（`docs/c2c_distance_plan.md` §7 の「結果は保存されない」を引き継ぐ）
- **距離の計算そのものは変えない。** `core/cloud_distance.py` と
  `ui/loaded_table_dialog.py` は**1 行も触らない**
- **新しい計算式は 1 つも書かない。** 既にある `MistApp._compute_c2c_distances` の
  戻り値を控え、`core/panel_metrics.py` の辞書に 1 キー足すだけ
- 新しいシグナルは増やさない。公開 API は `set_loaded_distance_available` の **1 本だけ**増える

`docs/panel_metric_column_plan.md` §8（将来の余地）の「候補を増やす。**値の追加は
`core/panel_metrics.py` の辞書 1 行と `*_METRICS` の 1 行で済むように作る**」を、
最初に消化するケースである。距離は目録にもプールにも無い「直近の計算結果」なので、
その枠組みが**値の出所が外から来る場合にも耐えるか**の最初の検証になる。

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 出す場所 | **「ロード済み」パネルのみ**（Source / Tree 両フォルダ）。プロジェクトパネルの候補は現行の 3 つのまま（§1.3） |
| 候補に出る条件 | **直近の C2C 結果を持っているときだけ**。持っていなければ ⇅ のメニューに `距離` の行自体が出ない |
| 値の出所 | `MistApp._compute_c2c_distances` の戻り値。ロード済み Advance の「計算」ボタンで走ったものをそのまま控える（**再計算はしない**） |
| 列ヘッダー名 | `距離`（単位は値の側に付ける。ソート矢印の作法は現行のまま） |
| 行の表記 | **`12.345 m`**（Advance テーブルの `距離(m)` 列と同じ 3 桁） |
| 対象になった行 | **`対象`**（`0.000 m` にしない、§5）。並びでは先頭に来る |
| 測れなかった行 | **空欄**（0 点プールなど、結果が `None`）。並びは**末尾に固定**（§3.1） |
| 破棄の条件 | **プールの構成が変わったら即座に破棄**。ロード / アンロード / 個体作成 / 未分類に戻す / プロジェクトを閉じる（§1.1、§2.5） |
| 破棄したときの選択 | `距離` を選んでいたら **`Prog.` に戻す**（メニューから消えた項目を選んだままにしない） |
| eye / 色 / ロック / リネーム / Hide / Height Clip | **破棄しない**（プールの中身が変わらないため） |
| 反映のタイミング | ロード済み Advance を**閉じた直後**に両パネルを作り直す（モーダルの裏では反映しない） |
| 再計算の導線 | **パネルには作らない**（§1.2）。計算はこれまでどおりロード済み Advance の「計算」ボタン |
| 間引き | 現行のまま `DEFAULT_DOWNSAMPLE_STEP`（約 10%）。**パネルの値も安全側の近似**になりうる（ツールチップで断る） |
| 永続化 | **しない**（このリポジトリは `QSettings` を使っていない）。アプリを再起動すると距離も選択も消える |
| 値の運び方 | 既存の `metrics` 二段辞書に `"distance"` キーを足すだけ。**`update_loaded_*` の引数は増やさない**（§2.2） |
| 候補リストの供給 | `core.panel_metrics.loaded_metrics(distance_available)` が `LOADED_METRICS` に `距離` を足したタプルを返す |
| 有効・無効の伝達 | `RightPanel.set_loaded_distance_available(bool)` を `main.py` が**行を作り直す前に**呼ぶ（§4.2、§5 で「キーの有無から推測する」案を却下） |
| 値なしの並び | **`metric` ソートでは値の無い行を末尾に固定**する。この規則は 4 箇所（プロジェクト / ロード済み × Source / Tree）に等しく効くが、**既存のプロパティでは並びが変わらない**ことを確認済み（§3.2） |

### 1.1 なぜ「構成が変わったら破棄」なのか

距離は**そのときメモリにあったプールの配置**に対する値である。1 つアンロードしただけで
相手集合が変わり、個体を作れば未分類プールから点が抜けて同じ ID のままプールの形が変わる。
残した値は「どの時点のものか」を説明できず、**数字としては正しく見えるので気づけない**。

破棄なら説明が 1 行で済む ―― 「ロード構成が変われば消える。もう一度 Advance で測る」。
`docs/c2c_distance_plan.md` §7 が既に「モーダルの間はプールが変わらないので、個体を
作ってから測り直すには一度閉じる必要がある」と受け入れている性質の延長で、
**モーダルの外に出しても同じ約束のまま**にする。

### 1.2 なぜ計算の導線をパネルに作らないのか

⇅ から `距離` を選んだ瞬間に計算を走らせる案は、`docs/c2c_distance_plan.md` §6 で
却下した「コンボを変えた瞬間に自動計算」と同じものである。数秒かかりうる処理を
**列の切替という軽い操作に紐づけない**。加えてパネルには対象（ターゲット）を選ぶ場所が
無く、作るなら見出しにもう 1 つコンボが要る ―― `panel_metric_column_plan.md` §3.3 が
示したとおり見出しの幅は既に足りていない。

### 1.3 なぜプロジェクトパネルに出さないのか

プロジェクトパネルは**目録（`project.json` のキャッシュ）だけで描く**というのが
`docs/data_structure.md` §11.2 の性質で、`panel_metric_column_plan.md` §1 も
「未ロードでも同じ情報量で値が出る」を候補選びの基準にした。距離は**メモリ上のプールから
測った値**なので、出せば未ロードの行が全部空欄になり、この基準がそのパネルで崩れる。
ロード済みパネルは元々ロードされているものしか並ばないので、その問題が起きない。

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 C2C の結果はダイアログの中だけで死ぬ

`MistApp._compute_c2c_distances(kind, ident)`（`main.py`）が
`core.cloud_distance.min_distance_to_many` を呼び、`{(kind, ident): float | None}` を
**戻り値として返すだけ**で、`MistApp` 側には何も残らない。受け取った
`LoadedTableDialog._on_c2c_clicked` が `_apply_c2c_results` で `距離(m)` 列に書き、
ダイアログを閉じれば消える。

> つまり**結果は既に `main.py` を通っている**。控えるのに配線は要らず、代入 2 行で済む
> （シグナルで受け直す必要が無い理由、§5）。

### 2.2 パネルは `metrics` 二段辞書を受け取るだけ

`update_loaded_sources` / `update_loaded_trees` は
`metrics: dict[int, dict[str, float | int | None]]` を受け取り、
`metrics.get(ident, {}).get(self._loaded_metric_key)` を `format_metric` に渡している。
**キーが増えても引数は増えない。** 値の供給は `main.py` の `_refresh_source_panel` /
`_refresh_tree_panel` が `core.panel_metrics.pool_metrics` で組んでいる 1 箇所だけ。

### 2.3 メニューは既に候補リストを引数で受ける

`_show_metric_menu(btn, specs, current_key, on_pick)` は `specs` を引数に取り、
ボタンの `clicked` は `lambda: self._show_metric_menu(self._btn_loaded_metric,
LOADED_METRICS, self._loaded_metric_key, self._on_loaded_metric_picked)` で繋がっている。
**ラムダは押した瞬間に評価される**ので、`LOADED_METRICS` を「そのとき有効な候補を返す
呼び出し」に差し替えるだけで動的な候補になる。固定の参照が残っているのは他に
`_update_loaded_header_labels` の `metric_spec(LOADED_METRICS, ...)` の 1 箇所だけ。

### 2.4 `_sorted_ids` は値なしを 0 として扱う

```python
values = {i: metrics.get(i, {}).get(metric_key) for i in ids}
if any(v is not None for v in values.values()):
    return sorted(ids, key=lambda i: (values[i] if values[i] is not None else 0), ...)
```

現行のプロパティでは「全行が値なし」か「全行が値あり」しか起きないので問題にならないが、
距離は**同じフォルダの中に値あり・値なし・対象が混ざる**（0 点プールは `None`）。
`0` 扱いのままだと、測れなかった行が**いちばん近い行のふり**をして上位に紛れる（§3.1）。

### 2.5 プールの構成が変わる場所

`main.py` を通しで見ると、ロード済みプールの**顔ぶれか中身が変わる**のは次の 3 経路だけ。

| 経路 | 到達点 |
|---|---|
| ロード / アンロード / 隣接ロード / すべてアンロード / 未分類に戻す | すべて **`_after_load_change`** に集まる |
| 個体を作成 | **`_on_create_tree`**（`_after_load_change` は通らず `_refresh_tree_panel` / `_refresh_source_panel` を直接呼ぶ） |
| プロジェクトを閉じる / 開く | **`_close_current_project`**（`_open_project` は必ずこれを経由する） |

eye・色・ロック・リネーム・Hide・Height Clip・選択は**プールの配列を変えない**ので、
破棄の対象にしない。

---

## 3. 実測した挙動

### 3.1 値なしの行は「いちばん近い」位置に紛れる

現行の `_sorted_ids` の本体をそのまま取り出し、距離の入った `metrics` を食わせた結果
（`id=1` が対象 `-inf`、`2` が 5.0m、`3` が 120.0m、`4` が測れなかった行 `None`）:

| 並び | 現行（値なし = 0） | 末尾固定（本計画） |
|---|---|---|
| 昇順 | `[1, 4, 2, 3]` ← **4 が 5m の手前に入る** | `[1, 2, 3, 4]` |
| 降順 | `[3, 2, 4, 1]` | `[3, 2, 1, 4]` |

「近い順に並べて上から見る」がこの列の唯一の使い方なので、**測れなかった行が上位に
入るのは誤読に直結する**。末尾固定にする。

### 3.2 既存のプロパティでは並びが変わらない

同じ比較を現行の使い方（全行が値なし / 全行が値あり）で行うと、現行と末尾固定で
**結果が一致する**。

| 入力 | 現行 | 末尾固定 |
|---|---|---|
| `prog` が全行 `None`（Tree フォルダ） | 名前順 | 名前順（同一） |
| `prog` が全行 値あり | 値順 | 値順（同一） |

つまり `_sorted_ids` の変更は 4 箇所すべてに効くが、**見え方が変わるのは距離だけ**である。

### 3.3 パネル側に計算は増えない

距離は `main.py` が**既に持っている辞書を引き写すだけ**で、パネルの再構築に増える仕事は
`dict.get` が行数ぶんだけ。`panel_metric_column_plan.md` §3.4 が bbox 系を候補から外した
理由（500 万点で毎回 229.8ms）に当たるものは無い。**再計算は一切起きない** ―
だからこそ「構成が変わったら破棄」が成り立つ（古い値を黙って測り直す経路が無い）。

---

## 4. ファイル別の変更

触るのは **`core/panel_metrics.py` / `ui/right_panel.py` / `main.py` /
`tests/test_panel_metrics.py`** の 4 つだけ。
`core/cloud_distance.py`・`ui/loaded_table_dialog.py`・`core/object_table.py`・
`core/tree_store.py` には触らない。

### 4.1 `core/panel_metrics.py`

`math` を import する（対象の番兵に `-math.inf` を使うため）。

```python
METRIC_DISTANCE = "distance"

DISTANCE_TARGET = -math.inf      # 「その行が計算の対象だった」ことを表す番兵

DISTANCE_METRIC = MetricSpec(
    METRIC_DISTANCE, "距離",
    "ロード済みAdvanceで最後に計算したC2C最短距離（m）。大きい点群は約10%に間引いて"
    "測るので真の値以上の近似になることがある。ロード構成が変わると消える")


def loaded_metrics(distance_available: bool) -> tuple[MetricSpec, ...]:
    """ロード済みパネルの候補。直近のC2C結果があるときだけ末尾に「距離」を足す。"""
    return LOADED_METRICS + (DISTANCE_METRIC,) if distance_available else LOADED_METRICS
```

`LOADED_METRICS` 自体は**現行のまま 2 件**（`Prog.` / `点数`）。距離を混ぜない ――
「常に出る候補」と「計算したときだけ出る候補」を型で分けておく。

`pool_metrics` に引数を 2 つ足す（既定 `None` なので既存の呼び出しは壊れない）。

```python
def pool_metrics(pool_lens: dict[int, int],
                  unclassified_pct: dict[int, float] | None = None,
                  distances: dict[int, float | None] | None = None,
                  target_ident: int | None = None,
                  ) -> dict[int, dict[str, float | int | None]]:
```

- `distances is None`（未計算）のときは **`"distance"` キー自体を入れない**。
  入れて `None` を置くのとの違いは、テストで「未計算なら候補にも値にもならない」を
  1 本で確かめられること
- `distances` があるときは、各 ident に
  `DISTANCE_TARGET if ident == target_ident else distances.get(ident)` を入れる。
  **対象の番兵を作るのは core 側**（呼び出し側に `-math.inf` を書かせない）
- `distances` に無い ident は `None`（＝空欄・末尾）。0 点プールがこれに当たる

`format_metric` に分岐を 1 つ足す（`None` は先頭で `""` に落ちている）。

```python
if key == METRIC_DISTANCE:
    return "対象" if value == DISTANCE_TARGET else f"{value:.3f} m"
```

### 4.2 `ui/right_panel.py`

import に `METRIC_DISTANCE` と `loaded_metrics` を足す。

**状態**（`__init__`）:

```python
self._loaded_distance_available: bool = False   # 直近のC2C結果があるか（main.pyが教える）
```

**候補リストの取得**（新しい小さなヘルパー）:

```python
def _loaded_metric_specs(self) -> tuple[MetricSpec, ...]:
    """ロード済みパネルのいまの候補（C2C計算後だけ「距離」が増える）。"""
    return loaded_metrics(self._loaded_distance_available)
```

呼び出しは 2 箇所だけ ―― `_btn_loaded_metric.clicked` のラムダの `LOADED_METRICS` と、
`_update_loaded_header_labels` の `metric_spec(LOADED_METRICS, ...)` を
`self._loaded_metric_specs()` に差し替える。
`metric_spec` は未知キーで先頭（`Prog.`）を返すので、候補から消えたキーが残っていても落ちない。

**新しい公開 API 1 本**:

```python
def set_loaded_distance_available(self, available: bool):
    """直近のC2C結果があるかを受け取る（main.pyが行を作り直す直前に呼ぶ）。

    無くなったのに「距離」を選んだままなら Prog. へ戻す。行はこの直後に呼び出し側が
    作り直すので、ここでは _rebuild_loaded_rows を呼ばない（update_loaded_* から
    呼ばれる経路と相互再帰する）。
    """
    self._loaded_distance_available = available
    if not available and self._loaded_metric_key == METRIC_DISTANCE:
        self._loaded_metric_key = METRIC_PROG
    self._update_loaded_header_labels()
```

**並び順**（`_sorted_ids`、staticmethod のまま）:

```python
if sort_field == "metric":
    values = {i: metrics.get(i, {}).get(metric_key) for i in ids}
    if any(v is not None for v in values.values()):
        present = sorted((i for i in ids if values[i] is not None),
                          key=lambda i: values[i], reverse=not ascending)
        missing = sorted((i for i in ids if values[i] is None),
                          key=lambda i: display_names[i])
        return present + missing
return sorted(ids, key=lambda i: display_names[i], reverse=not ascending)
```

値の無い行は**昇順でも降順でも末尾**、その中では名前順。対象（`-inf`）は昇順で先頭、
降順で（値ありの）末尾に来る ―― 番兵をそのまま数値として並べた自然な結果で、特別扱いしない。

`update_loaded_sources` / `update_loaded_trees` / `_rebuild_loaded_rows` /
`_update_loaded_buttons_enabled` は**変更なし**。⇅ ボタンの有効条件も現行のまま
（ロード済みが 0 件なら距離も無い）。

### 4.3 `main.py`

**状態**（`__init__`）:

```python
self._c2c_results: dict[tuple[str, int], float | None] | None = None  # 直近のC2C結果
self._c2c_target: tuple[str, int] | None = None                       # そのときの対象
```

**控える**（`_compute_c2c_distances` の末尾）。現行は `return min_distance_to_many(...)` が
`try` の中にあるので、一度変数に受けて `finally` を抜けてから控えて返す:

```python
    try:
        ...
        results = min_distance_to_many(target, others, on_progress=on_progress,
                                        step=DEFAULT_DOWNSAMPLE_STEP)
    finally:
        busy.close()
    self._c2c_results = results          # パネルの「距離」列の出所（計画§2.1）
    self._c2c_target = (kind, ident)
    return results
```

**捨てる**（新しいメソッド 1 本）:

```python
def _invalidate_c2c(self):
    """プールの構成が変わったらC2Cの結果を捨てる（計画§1.1）。

    残すと「どの時点の距離か」を説明できない値がパネルに出続ける。
    パネルを作り直す前に呼ぶこと（後だと1回ぶん古い値が出る）。
    """
    self._c2c_results = None
    self._c2c_target = None
```

呼ぶ場所は §2.5 の 3 箇所だけ:

1. `_after_load_change` の**先頭**（`self._selected = {}` の隣）
2. `_on_create_tree` の `self.store.create_tree(...)` の**直後**
3. `_close_current_project` の後片付け（`self.scene.discard_all_layers()` の並び、
   `_refresh_source_panel()` より前）

**渡す**（`_refresh_source_panel` / `_refresh_tree_panel`）:

```python
def _loaded_distances(self, kind: str) -> tuple[dict[int, float | None] | None, int | None]:
    """直近のC2C結果を kind で絞り、(距離の辞書, 対象ident) にして返す。

    結果は (kind, ident) キーなので、必ずここで kind を落としてからパネルへ渡す ――
    ソースと個体はID空間が別で、素のidentでは衝突する（計画§4.4の5）。
    """
    if self._c2c_results is None:
        return None, None
    dists = {ident: d for (k, ident), d in self._c2c_results.items() if k == kind}
    target = self._c2c_target[1] if self._c2c_target[0] == kind else None
    return dists, target
```

両メソッドで、ロード済み側の `pool_metrics` に渡す:

```python
self.right_panel.set_loaded_distance_available(self._c2c_results is not None)
dists, target = self._loaded_distances("source")     # Tree 側は "tree"
...
pool_metrics({sid: len(p.xyz) for sid, p in self.store.loaded_sources.items()}, pct,
              distances=dists, target_ident=target),
```

`set_loaded_distance_available` は**両方のメソッドで呼ぶ**（片方だけ呼ばれる経路が
あるため）。同じ値を 2 回渡すだけなので副作用は無い。
プロジェクト側（`catalog_source_metrics` / `catalog_tree_metrics`）は**触らない**。

**反映**（`_on_loaded_advance_requested` の末尾、`dlg.exec_()` の直後）:

```python
dlg.exec_()
if self._c2c_results is not None:      # ダイアログ内で計算した距離をパネルへ出す
    self._refresh_source_panel()
    self._refresh_tree_panel()
```

モーダルの裏でパネルを作り直さないので、`_apply_c2c_results`（ダイアログ側）との
二重描画も起きない。

### 4.4 実装上の落とし穴

1. **`set_loaded_distance_available` から `_rebuild_loaded_rows` を呼ばない。**
   `_rebuild_loaded_rows` → `update_loaded_*` の経路と相互再帰する。呼び出し側
   （`main.py`）が直後に行を作り直すので、ここは状態とヘッダー文字列だけ直す
2. **破棄はパネル再構築より前。** `_after_load_change` の末尾に置くと、
   その 1 回だけ古い距離が出てから消える
3. **距離キーは無いこともある。** 未計算なら `metrics` に `"distance"` が入らない。
   `metrics.get(ident, {}).get(key)` で引く（`metrics[ident][METRIC_DISTANCE]` と書かない）
4. **`None` と `DISTANCE_TARGET` を混同しない。** `None` は「測れなかった / 相手にされ
   なかった」、`-math.inf` は「その行が対象だった」。**`nan` は使わない** ――
   比較が全て偽になりソートが壊れる（`docs/c2c_distance_plan.md` §5.5 の 7 と同じ理由）
5. **`(kind, ident)` を kind で絞ってから渡す。** ソースと個体の ID は別空間なので、
   絞らずに `ident` だけで引くと `source_id == tree_id` の行に他方の距離が出る
6. **`loaded_metrics()` は毎回新しいタプルを返す。** `is` で比較しない
   （キーの一致 `spec.key == current_key` で判定する現行の作法をそのまま使う）
7. **`距離` を選択中に破棄されたら `Prog.` に戻る。** `_loaded_sort_field` は `"metric"`
   のままなので、その場で `Prog.` 順に並び替わる（仕様。§7 の 12 で確認する）
8. **`_sorted_ids` の変更は 4 箇所すべてに効く。** 既存プロパティで並びが変わらないことは
   §3.2 で確認済み。新しい分岐を距離専用にしない（メトリクスごとの規則を増やさない）
9. **`_compute_c2c_distances` の `return` を `finally` の外へ出す。** `try` の中で
   `return` したままでは控える行を書く場所が無い。busy を閉じる順序は変えないこと

### 4.5 ファイル冒頭のコメント（このリポジトリの慣習）

- `core/panel_metrics.py`：モジュール説明に「距離だけは目録でもプールでもなく、
  ロード済み Advance の C2C 計算の結果を呼び出し側から受け取る」を 1 行。
  関数一覧に `loaded_metrics` を足し、`pool_metrics` の行に `distances` / `target_ident` を書く
- `ui/right_panel.py`：冒頭の構成図のロード済みの段に
  「※ C2C を計算した後は ⇅ に `距離` が増える」を添える。関数一覧に
  `set_loaded_distance_available` と `_loaded_metric_specs` を足し、`_sorted_ids` の説明に
  「値の無い行は末尾に固定する」を書く。公開 API 一覧にも 1 行
- `main.py`：関数一覧に `_invalidate_c2c` と `_loaded_distances` を足し、
  `_compute_c2c_distances` の説明に「結果を控えてパネルの `距離` 列にも出す」を書く。
  `_refresh_source_panel` / `_refresh_tree_panel` の説明にも 1 行

### 4.6 ドキュメント

- `CLAUDE.md`：ロード済みパネルの段（`⇅` の候補が `Prog.` / `点数` と書かれている
  211〜216 行付近）に「C2C を計算した後は `距離` が 3 つ目の候補として増え、
  ロード構成が変わると消える」。ロード済み Advance の C2C の段（409〜415 行付近）に
  「結果は `MistApp._c2c_results` に控えられ、パネルの `⇅` からも選べる」の 1 行
- `README.md`：`core/panel_metrics.py` の行の括弧内に `距離` を足す
- `docs/data_structure.md` §11.1 の図：ロード済みの `※ 見出しの⇅で Prog. / 点数に
  切り替えられる` の行に「（C2C 計算後は `距離` も）」。§11.2 のロード済みパネルの段に 1 行
- `docs/c2c_distance_plan.md`：§13 として短い追記（「結果の行き先が Advance テーブルの
  `距離(m)` 列だけでなくパネルの表示プロパティにも増えた。§7 の『結果は保存されない』は
  変わらない。詳細は `docs/c2c_panel_metric_plan.md`」）
- `docs/panel_metric_column_plan.md` §8：「候補を増やす」の項に
  `（→ docs/c2c_panel_metric_plan.md で距離を追加した）` を添える

### 4.7 テスト（`tests/test_panel_metrics.py` に追加）

`core/` の純関数だけを対象にする（GUI のテストは追加しない。既存 8 件はそのまま通ること）。

1. `pool_metrics` に `distances` を渡すと各行に `distance` が入る。**渡さなければ
   `"distance"` キー自体が入らない**
2. `target_ident` に指定した行の値が `DISTANCE_TARGET`（`-math.inf`）
3. `distances` に無い ident・値が `None` の ident は `None`（0 点プール想定）で落ちない
4. `format_metric(METRIC_DISTANCE, ...)`：`12.3456` → `"12.346 m"`、`0.0` → `"0.000 m"`、
   `DISTANCE_TARGET` → `"対象"`、`None` → `""`
5. `loaded_metrics(False)` は `LOADED_METRICS` と同一（2 件）、`loaded_metrics(True)` は
   3 件で**先頭が `Prog.`・末尾が `距離`**（既定の見た目と順序を固定する）
6. 既存の「`*_METRICS` の全 `key` が builder の出力に含まれる」テストを
   `loaded_metrics(True)` × `distances` つき `pool_metrics` にも広げる
   （メニューに出るのに値が来ない、の取りこぼしを機械で検出し続ける）

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `距離` を常にメニューに出し、未計算のときはグレーにする | 同じメニューの中にグレーの規則が 2 つできる（`panel_metric_column_plan.md` §5 で「ソートボタンだけ常に有効にする」を却下したのと同じ理由）。「選べるのに値が無い」状態も作る |
| ⇅ で `距離` を選んだらその場で計算を走らせる | 数秒かかる処理を列の切替に紐づけない（§1.2、`c2c_distance_plan.md` §6 の「コンボを変えた瞬間に自動計算」と同じ判断） |
| パネルの見出しに対象コンボと「計算」を置く | 見出しの幅は 262px で既に `Advance` が切れ始める（`panel_metric_column_plan.md` §3.3）。ロード済み Advance に同じ帯が既にある |
| 距離が使えるかを `metrics` のキーの有無から推測する | 公開 API は増えないが、Source → Tree の 2 回の更新の**間で判定が揺れる**（片方が空フォルダだと False になり、同じ再構築の中で Source は距離・Tree は Prog. になりうる）。順序に依存する分岐は作らない |
| 結果を `TreeStore` に持たせる | 距離は目録でもプールでもない**一時的な表示状態**。`TreeStore` は永続層の担当という v3 の切り分け（`docs/data_structure_v3.md`）を崩す |
| 結果を `LoadedTableDialog` からシグナルで返す | 結果は既に `distance_fn` のコールバックで `main.py` を通っている（§2.1）。受け口を増やす理由が無い。しかも**シグナルは値を返せない**（`c2c_distance_plan.md` §6 で同じ理由でコールバックを選んだ） |
| 構成が変わっても値を残し、「古い」印を出す | 印の置き場（列ヘッダーか行か）と「どこから古いのか」の説明が要る。破棄なら説明が 1 行で済む（§1.1） |
| 個体を作ったときだけ残す（相手集合は変わらないので） | 未分類プールから点が抜けるので、そのソースとの距離は実際に変わる。「変わらない場合だけ残す」規則はユーザーには見えない |
| `距離` を `Prog.` のような常設列にする | 既定の見た目を変えないのが `panel_metric_column_plan.md` の前提。計算していないときは列ごと無意味になる |
| プロジェクトパネルにも候補として出す | 未ロードの行が全部空欄になり、「目録の値だけで描く」性質から外れる（§1.3） |
| 対象行を `0.000 m` と表示する | 「接している（実際に 0）」と区別できない。Advance テーブルが `対象` と出しているのと揃える |
| パネルでは 2 桁に丸める（`12.35 m`） | 同じ値が Advance テーブルでは 3 桁で出る。表記が食い違うほうが幅より高くつく |
| 単位を列ヘッダー側に置く（`距離(m)` ＋ `12.345`） | ヘッダーにはソート矢印が付く。`距離(m) ▴` は狭いパネルで先に切れる |
| 複数回の計算結果を列として貯める | 「行の右端に出す値は 1 つ」という今回の枠組み（`panel_metric_column_plan.md` §1）から外れる |
| `QSettings` で選択と距離を永続化 | このリポジトリは `QSettings` を使っていない（折り畳み状態も保存しない） |
| 値なしを末尾に送る規則を距離だけに効かせる | メトリクスごとに並び順の規則が分かれる。既存プロパティでは結果が変わらないことを確認済み（§3.2） |

---

## 6. 意図的な妥協 / 持ち越し

- **残るのは最後の 1 回ぶんだけ。** 対象を変えて計算し直せば上書きされる（どの対象に
  対する距離かは、パネルでは `対象` と出る行でしか分からない）
- **約 10% 間引きの近似値**（真の最短距離以上）がそのままパネルに出る。断りは
  ⇅ メニューと列ヘッダーのツールチップだけ（`c2c_distance_plan.md` §12 の性質を引き継ぐ）
- **eye で消した点・Hide した点・Height Clip の外の点も距離に効く**（プール全体で測る）。
  パネルの行が薄く表示されていても距離は変わらない
- **`12.345 m` は `12.3%` より広い。** 狭いパネルでは名前の伸び代がその分減る
  （パネルの最小幅 180px 自体は変わらない）
- **破棄は保守的ではない側に倒していない。** 個体作成のように「実際にはほとんど変わらない」
  場合でも捨てる。測り直しはロード済み Advance を開いて「計算」1 回
- **アプリを再起動すると消える**（距離も、選んだプロパティも）
- **同名の個体を対象コンボで区別できない**（`rename_tree_decisions.md` からの持ち越し）
- **Advance テーブル側の `距離(m)` 列とは独立**。ダイアログを開き直せば列は空に戻るが、
  パネルの値は残る（出所は同じ 1 回の計算なので値は食い違わない）

---

## 7. 手動確認

1. プロジェクトを開き、ソースを 2 つ以上ロードする → ロード済みの ⇅ の候補は
   **`Prog.` と `点数` の 2 つだけ**（現行と同じ）
2. ロード済み `Advance` を開き、対象を選んで「計算」→ `距離(m)` 列が出る。閉じる
3. ロード済みの ⇅ を押す → **`距離` が 3 つ目に増えている**。ツールチップに出所と
   間引きの断りが出る
4. `距離` を選ぶ → 列ヘッダーが `距離` になり、Source / Tree 両フォルダの行に
   `12.345 m` 形式で出る。**対象にした行は `対象`**
5. 列ヘッダー `距離` をクリック → 近い順に並ぶ（対象が先頭）。もう一度で逆順
6. 0 点のプールがある場合（全点を個体に移したソース）→ **空欄で、昇順でも降順でも末尾**
7. プロジェクトパネルの ⇅ の候補は**現行の 3 つのまま**（`距離` は出ない）
8. eye / 色 / ロック / 個体のリネーム / Hide / Height Clip を操作 → **距離は消えない**
9. 個体を作成 → **距離が消え、⇅ の候補が 2 つに戻り、列は `Prog.` に戻る**
10. もう 1 つソースをロード → 同じく消える。アンロードでも消える
11. すべてアンロード → 行が消え、⇅ も `Advance` も `すべてアンロード` もグレー
12. `距離` でソート中に個体を作る → `Prog.` 順に並び替わり、ヘッダーも `Prog.` になる（§4.4 の 7）
13. ロード済み Advance を**計算せずに**開いて閉じる → 直前の距離がそのまま残っている
14. 対象を変えてもう一度計算 → **新しい対象の行が `対象`** になり、他の行の値も入れ替わる
15. プロジェクトを閉じて開き直す → 距離は消えている（選択も `Prog.`）
16. 個体だけをロードした状態で個体を対象に計算 → Tree フォルダに値が出て、Source
    フォルダは空（行が無い）。落ちない
17. ロード済みが 1 件だけのとき → Advance の帯が「比較する相手がありません」のままで、
    ⇅ に `距離` は増えない
18. パネルを最小幅（180px）まで狭める → 距離の行でも横スクロールバーは出ない。落ちない
19. Identify で行を上端へ送る動作、行の右クリックメニュー、ハイライトが現行どおり
20. `pytest tests/ -q` が既存ぶんも含めて通る

---

## 8. 将来の余地（今回はやらない）

- 対象を変えた複数回の結果を持ち、⇅ で「どの対象に対する距離か」を選ぶ
- 距離を CSV / Advance テーブルから書き出す（`c2c_distance_plan.md` §9 の持ち越しと合流）
- パネルから対象を選んで計算する導線（見出しの幅を先に解決する必要がある、§1.2）
- 間引きなし（厳密）で測り直すオプション。いまは `DEFAULT_DOWNSAMPLE_STEP` 固定
- 距離のしきい値で行を色分けする（近すぎる個体の目視検出）
- 構成が変わったときに**自動で測り直す**（数秒かかる処理を暗黙に走らせない現在の判断を覆す）

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/c2c_panel_metric_plan.md` に沿って
> 「C2C の距離をロード済みパネルの表示プロパティに出す」を実装してください。
>
> 1. `core/panel_metrics.py` に `METRIC_DISTANCE` / `DISTANCE_TARGET`（`-math.inf`）/
>    `DISTANCE_METRIC` / `loaded_metrics(distance_available)` を足す（§4.1）。
>    **`LOADED_METRICS` 自体は 2 件のまま**にし、距離は `loaded_metrics` が足す形にすること。
>    `pool_metrics` に `distances` / `target_ident`（どちらも既定 `None`）を足し、
>    **`distances` が `None` のときは `"distance"` キー自体を入れない**こと。
>    `format_metric` に `"対象"` と `f"{value:.3f} m"` の分岐を足す。
>    **Qt も `TreeStore` も import しない**という既存の方針を守ること。
> 2. `ui/right_panel.py` に `_loaded_metric_specs` と公開 API
>    `set_loaded_distance_available(available)` を足す（§4.2）。⇅ のラムダと
>    `_update_loaded_header_labels` が参照している `LOADED_METRICS` を
>    `self._loaded_metric_specs()` に差し替える。距離が無くなったのに選択が `距離` なら
>    `Prog.` へ戻すこと。**`set_loaded_distance_available` から `_rebuild_loaded_rows` を
>    呼ばないこと**（相互再帰する）。型注釈に `MetricSpec` を使うなら import に足すこと。
>    **シグナルは 1 本も増やさないこと。公開 API はこの 1 本だけ増やすこと。**
> 3. 同ファイルの `_sorted_ids` を、`metric` ソートで**値の無い行を末尾（その中は名前順）に
>    固定する**形に変える（§4.2）。距離専用の分岐にしないこと。
> 4. `main.py` に `self._c2c_results` / `self._c2c_target` を持ち、
>    `_compute_c2c_distances` の戻り値を控える（§4.3）。`return` を `finally` の外に出し、
>    busy を閉じる順序は変えないこと。
> 5. `main.py` に `_invalidate_c2c` と `_loaded_distances` を足し、
>    `_after_load_change` の先頭 / `_on_create_tree` の `create_tree` 直後 /
>    `_close_current_project` の後片付け（`_refresh_*` より前）で破棄する（§2.5、§4.3）。
>    **eye・色・ロック・リネーム・Hide・Height Clip では破棄しないこと。**
> 6. `_refresh_source_panel` / `_refresh_tree_panel` の両方で
>    `set_loaded_distance_available(self._c2c_results is not None)` を呼び、
>    ロード済み側の `pool_metrics` に `distances` / `target_ident` を渡す（§4.3）。
>    結果は必ず `kind` で絞ってから渡すこと。**プロジェクト側
>    （`catalog_source_metrics` / `catalog_tree_metrics`）は触らないこと。**
> 7. `_on_loaded_advance_requested` の `dlg.exec_()` の直後で、結果があれば両パネルを
>    作り直す（§4.3）。**モーダルの裏では作り直さないこと。**
> 8. `tests/test_panel_metrics.py` に §4.7 の 6 項目を足す。既存 8 件はそのまま通ること。
>    GUI のテストは追加しない。
> 9. 各ファイル冒頭の構成図・関数一覧・公開 API 一覧を更新する（§4.5）。
> 10. `CLAUDE.md` / `README.md` / `docs/data_structure.md` §11.1・§11.2 を更新し、
>     `docs/c2c_distance_plan.md` に §13 の追記、`docs/panel_metric_column_plan.md` §8 に
>     1 行の参照を足す（§4.6）。
>     **`core/cloud_distance.py` / `ui/loaded_table_dialog.py` / `core/object_table.py` /
>     `core/tree_store.py` は 1 行も触らないこと。**
> 11. `pytest tests/ -q` が既存ぶんも含めて通ることと、`QT_QPA_PLATFORM=offscreen` で
>     `ui/right_panel.py` を読み込んで `RightPanel` が構築できること（距離が無い状態の
>     ⇅ の候補が 2 件であること）を確認して報告すること。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加・改名した
> メソッドを必ず反映すること。コミットはしないこと。
