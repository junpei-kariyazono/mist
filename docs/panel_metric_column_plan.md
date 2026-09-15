# パネルの表示プロパティ切替（見出しのソートボタン）

「プロジェクト」「ロード済み」両グループの見出しで、`Advance` の**左隣**に小さなボタンを置き、
各行の右端に出している値（いまは `Prog.` ＝未分類 %）を**点数などに切り替えられる**ようにする計画。
ボタンを押すとメニューが開き、そのパネルの Source / Tree 両フォルダに同じプロパティが効く。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）には一切触らない。** `.npy` も開かない
- 目録側の値は `TreeStore.meta`（目録のキャッシュ）と `TreeStore.unclassified_percent()` から、
  ロード済み側の点数は `len(pool.xyz)` から取る。**新しい計算式は 1 つも書かない**
- `Advance` テーブル（`ui/advance_table_dialog.py` / `ui/loaded_table_dialog.py`）は**触らない**

`docs/project_panel_folder_plan.md` §7 で「個体の点数はパネルに出さず Advance で見る」と決めたが、
本計画はそれを**覆すものではない**。既定は従来どおり `Prog.` のままで、点数は**ユーザーが明示的に
選んだときだけ**出る。常設の列が増えるわけではない（§5 の「常設の点数列を足す」を却下した理由）。

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| ボタンの位置 | 両グループ見出し（`_GroupHeader`）の右端、**`Advance` の左隣** |
| ボタンの見た目 | **アイコンのみ**（`assets/ti-arrows-sort.svg` を `#ccc` で 14px）。**22 × 18px 固定**（高さは `Advance` と同じ 18px、§3.1） |
| 押したときの挙動 | `QMenu` が開き、**排他チェック**（`QActionGroup`）でプロパティを 1 つ選ぶ |
| 候補（プロジェクト） | `Prog.`（未分類 %） / `点数` / `未分類点数` |
| 候補（ロード済み） | `Prog.`（未分類 %） / `点数` ― `未分類点数` は置かない（ロード済み Source では `点数` と同じ値になるため、§1.2） |
| 既定 | 両パネルとも `Prog.`（**起動直後の見た目は現行と 1px も変わらない**） |
| 適用範囲 | **パネル単位**。Source / Tree 両フォルダに同じプロパティが効く（列ヘッダーが共通 1 本のため、§1.1） |
| 値の出所（プロジェクト） | すべて**目録**（`revs/<rev>.json` のキャッシュ）。未ロードの行にも同じ情報量で出る |
| 値の出所（ロード済み） | `点数` は**プールの実測** `len(pool.xyz)`（O(1)、未保存の編集が出る）。`Prog.` は目録のまま（§1.3） |
| bbox 系（ΔX/ΔY/ΔZ・中心） | **候補に入れない**。パネルは表示切替のたびに作り直されるので、500 万点で毎回 229.8ms かかる（§3.4）。サイズは `Advance` テーブルで見る |
| 列ヘッダーの文字列 | 選択中のプロパティ名に変わる（`Prog.` → `点数`）。ソート矢印の作法は現行のまま |
| ソートとの関係 | `_sort_field == "metric"` は「**いま選んでいるプロパティ**」を指す。プロパティを変えると、metric ソート中なら並びもその値で変わる |
| 値を持たない側 | `Prog.` の Tree のように、そのフォルダの全行が値なしのときは**名前順のまま向きだけ従う**（現行の §5.1 の規則をそのまま一般化する） |
| 空欄の扱い | 値の無い行は**空文字**にする（ラベル自体は置く。置かないと右端の列が Source と Tree でずれる、§4.5 の 2） |
| 永続化 | **しない**（このリポジトリは `QSettings` を使っていない）。セッション中は保持し、プロジェクトを開き直しても保持する |
| ボタンの有効・無効 | 隣の `Advance` と**同条件**。プロジェクト側は `set_advance_enabled`、ロード済み側は `_update_loaded_buttons_enabled` に相乗りする（**`main.py` から呼ぶ公開 API は増やさない**） |
| 値の組み立て | **`core/panel_metrics.py`（新規）**。Qt も `TreeStore` も import しない純関数（§4.1） |
| `_GroupHeader` | `right_widget`（1 つ）を `right_widgets`（リスト）に変える。呼び出しは同ファイル内の 2 箇所だけ（§4.2） |

### 1.1 Source と Tree で別々に選べるようにしない理由

列ヘッダーは Source / Tree 共通の **1 本**しかない（`_make_project_column_header` /
`_make_loaded_column_header`）。別々に選べるようにすると、その 1 本に**どちらの名前を出すのか**
という問題が即座に発生し、解くにはヘッダーをフォルダごとに 2 本へ増やすか、フォルダ見出し
（`_FolderHeader`）側にボタンを移すことになる。どちらも「Advance の左隣に 1 つ」という
今回の要望から離れ、`docs/project_panel_folder_plan.md` §4.3 で「共通ヘッダー 1 本」に
揃えた判断まで戻すことになる。

パネル単位なら、片方にしか値が無いプロパティ（`Prog.` / `未分類点数`）は
**もう一方の行が空欄になるだけ**で済む。これは `Prog.` の Tree 行が既にそうなっている、
現行と同じ見え方である。

### 1.2 ロード済みパネルに `未分類点数` を置かない理由

ロード済みの Source プールは**未分類点だけを載せたプール**である（`load_source` が
`assignment == 0` の点だけを取る、`core/tree_store.py` §6.2）。したがって
`len(pool.xyz)` がそのまま未分類点数であり、`点数` と `未分類点数` は**必ず同じ値**になる。
同じ数字を出す選択肢を 2 つ並べても選ぶ意味がない。

### 1.3 ロード済みの `Prog.` を実測に変えない理由

`Prog.` を実測にするなら `len(pool.xyz) / 目録の n_points * 100` になるが、これは
**今回の要望（表示プロパティの切替）とは別の変更**で、現在パネルに出ている値の意味が
黙って変わる。`点数` は実測・`Prog.` は目録という食い違いは残るが、これは
`docs/loaded_advance_table_plan.md` §1.1 が「**その差そのものが『まだ保存していない』ことの
目視確認になる**」として意図的に受け入れた性質と同じものである。§8 に持ち越す。

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 見出しは右ウィジェットを 1 つしか取らない

`ui/right_panel.py: _GroupHeader.__init__(self, text, expanded=True, right_widget=None)`。
末尾で `h.addWidget(right_widget)` するだけなので、2 つ並べるには**リストを取れるようにするか、
コンテナ QWidget で包むか**のどちらかが要る（§5 で比較）。
呼び出しは同じファイルの `_make_project_group` と `_make_loaded_group` の**2 箇所だけ**で、
`ui/adjacent_load_dialog.py` / `ui/export_dialog.py` が import しているのは `_section_label`
であって `_GroupHeader` ではない。

### 2.2 列ヘッダーとソート

- プロジェクト: `_make_project_column_header` が `_ClickableLabel("Prog.")` を
  `self._project_metric_header` に持ち、`_update_project_header_labels` が
  `"Prog." + 矢印` を `setText` する
- ロード済み: `_make_loaded_column_header` と `_update_loaded_header_labels` が同じ形
- 並び替えの状態は 2 組（`_sort_field` / `_sort_ascending` と
  `_loaded_sort_field` / `_loaded_sort_ascending`）で、`"name"` / `"metric"` の 2 値
- `"metric"` のとき、Source は `unclassified_pct.get(sid, 0)` をキーに、Tree は
  **値が無いので名前キーのまま向きだけ従う**（`_render_project_trees` と
  `update_loaded_trees` にそう書いてある）

### 2.3 行の右端の値

| | 現行の渡し方 | Tree 行 |
|---|---|---|
| プロジェクト | `_make_project_row(loaded, label, name, extra_texts: list[str])` | `[]` を渡している（**ラベルごと無い**） |
| ロード済み | `_make_list_row(..., extra_text: str \| None = None, ...)` | 渡していない（既定 `None` ＝ **ラベルごと無い**） |

`extra_text` のラベルは `color: #ccc; padding-right: 4px;` で、レイアウトの**最後**に置かれる。
名前ラベルは `_stretch_name_label` で `QSizePolicy.Ignored` にされており、幅は自由に縮む。
したがって右端の値ラベルを増やしても**名前が押し出されて横スクロールが出ることはない**。

### 2.4 値の供給経路

`main.py: _refresh_source_panel` / `_refresh_tree_panel` が毎回すべて組み直して渡す。

- `self.store.unclassified_percent()` … 目録から**全ソース分**（未ロードも含む）を返す。
  現在 `_refresh_source_panel` の中で**2 回**呼ばれている
- 目録の実体は `self.store.meta`（`core.project_store.Catalog`）。
  `SourceEntry` は `name / ref / n_points / n_assigned / bbox`、
  `TreeEntry` は `name / ref / n_points / sources / bbox`
- プールは `self.store.loaded_sources: dict[int, SourcePool]` /
  `loaded_trees: dict[int, TreePool]`。`len(pool.xyz)` は O(1)（`TreeStore.pool_len` も中身は同じ）

### 2.5 再描画の経路

`update_*` は引数を `_last_project_source_args` などに控えており、`_resort_project_rows` /
`_resort_loaded_rows` は**その控えを使って呼び直す**。つまり**プロパティを変えたときも
`main.py` に聞き直す必要はない** ― パネルが全プロパティの値を最初から持っていればよい。
これが「選択中の 1 つだけを渡す」のではなく「プロパティ名 → 値の辞書を渡す」設計にする理由である（§4.1）。

### 2.6 アイコン

`assets/ti-arrows-sort.svg` が**未使用のまま既にある**。`ui.widgets._load_svg_icon(filename, color, size)`
が任意色に塗って `QIcon` を返す（`_FolderHeader` が 14px で使っている）。

---

## 3. 実測した挙動

計測は `QT_QPA_PLATFORM=offscreen` の Linux 上で、`ui/right_panel.py` と `ui/widgets.py` を
そのまま読み込んで行った。`docs/loaded_advance_table_plan.md` §3.1 が記録しているとおり
**絶対値には環境差がある**ので、ここで意味があるのは「現行と比べて増えるか / 増えないか」である。

### 3.1 ボタンを 2 つ並べても見出しの高さは変わらない

`_GroupHeader("プロジェクト", right_widgets=...)` の `sizeHint().height()`：

| 右端の中身 | 高さ | 幅のヒント |
|---|---|---|
| `Advance` だけ（現行） | **34px** | 236px |
| アイコンボタン（22×18）＋ `Advance` | **34px** | 262px |
| テキストボタン（`Prog. ▾`）＋ `Advance` | **34px** | 312px |

高さは 3 つとも同じ。**ボタンの高さを 18px に固定する**という既存の規則を守る限り、
見出しの高さも折り畳み時の高さ（`_set_group_expanded` が `maximumHeight` に使う値）も動かない。

幅のヒントは 26px 増える。テキストボタン（`Prog. ▾` のように現在値を出す案）は +76px で、
これは狭いパネルでは無視できない ― **アイコンのみにする根拠**である（§5）。

### 3.2 ボタン間の 4px は見出しの背景として振る舞う

`QTest.mouseClick` で、どのシグナルが飛ぶかを調べた：

| クリック位置 | 飛ぶもの |
|---|---|
| ソートボタンの上 | ボタンの `clicked` のみ（**折り畳みは起きない**） |
| `Advance` の上 | ボタンの `clicked` のみ（現行どおり） |
| **2 つのボタンの間（4px）** | **`_GroupHeader.clicked`（＝折り畳みが起きる）** |
| 見出しの余白 | `_GroupHeader.clicked`（現行どおり） |

`QPushButton` は press を消費するが、その隙間は消費しない（プレーンな `QWidget` の
`mousePressEvent` は `ignore()` して親へ流す）。**コンテナ QWidget で包んでも同じ**である
（包んだ場合も隙間は包み側の素の QWidget が受けて親へ流す）。
この 4px は `Advance` の左側の余白と同じ扱いになるだけなので、**受け入れる**（§6）。

### 3.3 最小幅では現行でもボタンははみ出している

`RightPanel.setMinimumWidth(180)` に対し、見出しの幅のヒントは**現行で既に 236px** ある。
180px まで縮めると `Advance` は右へはみ出してクリップされる ― これは今回の変更で
生まれる問題ではない。ソートボタンを足すと、はみ出し始める幅が **236px → 262px** になる。

### 3.4 bbox の実測はパネルに載せられない

`docs/loaded_advance_table_plan.md` §3.2 の計測（`(N,3) float64` の min＋max）：
10 万点 4.7ms / 100 万点 44.6ms / **500 万点 229.8ms**。

`Advance` テーブルは**開いたときに 1 回**払えばよいのでこれを許容しているが、パネルは
**eye を押すたび・ロードするたび・ソートするたび**に `update_loaded_*` で作り直される
（`main.py: _after_load_change` / `_on_all_visible` など）。ここに min/max を置くと、
500 万点のソースを 3 本ロードしただけで eye 1 回が 0.7 秒になる。
対して `len(pool.xyz)` は O(1) で、点数は何を選んでも実質ゼロコストである。

---

## 4. ファイル別の変更

### 4.1 `core/panel_metrics.py`（新規）

パネルの行の右端に出す値を、**プロパティ名 → 値**の辞書に畳む純関数。Qt も `TreeStore` も
import しない（`tests/` の「core/ のみをユニットテストする」方針に載せるため）。

**新しい計算式は書かない。** 未分類 % は `TreeStore.unclassified_percent()` の結果を
そのまま受け取る（同じ式を 3 つ目に増やさないため）。点数は目録の値かプール長をそのまま入れる。

```python
@dataclass(frozen=True)
class MetricSpec:
    key: str        # 内部キー
    label: str      # 列ヘッダーとメニューに出す名前（ソート矢印はUI側で足す）
    tooltip: str    # 値の出所を書く（列ヘッダーとメニュー項目のツールチップ）

METRIC_PROG       = "prog"
METRIC_POINTS     = "points"
METRIC_UNASSIGNED = "unassigned"

PROJECT_METRICS: tuple[MetricSpec, ...] = (...)   # prog / points / unassigned
LOADED_METRICS:  tuple[MetricSpec, ...] = (...)   # prog / points

def metric_spec(specs, key) -> MetricSpec
def catalog_source_metrics(cat: Catalog, unclassified_pct: dict[int, float]) -> dict[int, dict[str, float | int | None]]
def catalog_tree_metrics(cat: Catalog) -> dict[int, dict[str, float | int | None]]
def pool_metrics(pool_lens: dict[int, int], unclassified_pct: dict[int, float] | None = None) -> dict[int, dict[str, float | int | None]]
def format_metric(key: str, value: float | int | None) -> str
```

中身の規則：

| 関数 | `prog` | `points` | `unassigned` |
|---|---|---|---|
| `catalog_source_metrics` | `unclassified_pct[sid]` | `entry.n_points`（**全点数**） | `entry.n_points - entry.n_assigned` |
| `catalog_tree_metrics` | `None` | `entry.n_points` | `None` |
| `pool_metrics` | 渡されたときだけ `pct.get(ident)`、無ければ `None` | `pool_lens[ident]`（**プールの実測**） | `None` |

- `metric_spec` は**未知のキーなら先頭の spec を返す**（落とさない）。
  ロード済み側で `未分類点数` を選んだ状態を作る経路は無いが、保険として持つ
- `format_metric`：
  - `None` → `""`
  - `prog` → `0` なら `"Done"`、それ以外は `f"{value:.1f}%"`（**現行の文字列と完全に同じ**）
  - `points` / `unassigned` → `core.format_utils.format_point_count(int(value))`（`"5.2M pt"`）
  - 未知のキー → `""`
- `catalog_*` は `cat.sources` / `cat.trees` を 1 周するだけ。`build_source_rows` は
  **呼ばない**（`n_trees` の集計など今回使わない仕事が入っているため、§5）

### 4.2 `ui/right_panel.py` — `_GroupHeader`

`right_widget: QWidget | None` を `right_widgets: list[QWidget] | None` に変える。

```python
for w in (right_widgets or []):
    h.addWidget(w)
```

docstring も直す：「`right_widgets` を渡すと右端に**左から順に**並べる。ボタンは押されても
press を消費するため見出しの折り畳みは誤爆しないが、**ボタンどうしの隙間（4px）は見出しの
背景として振る舞う**（`docs/panel_metric_column_plan.md` §3.2）」。

呼び出しは `_make_project_group` と `_make_loaded_group` の 2 箇所だけなので、
`right_widget=self._btn_advance` → `right_widgets=[self._btn_project_metric, self._btn_advance]`
と書き換える（**`Advance` が右端**、ソートボタンがその左）。

### 4.3 `ui/right_panel.py` — ソートボタンとメニュー

```python
def _make_metric_button(self, tooltip: str) -> QPushButton:
    """行の右端に出す値を選ぶボタン（見出しの Advance の左隣、§4.3）。
    高さは Advance と同じ 18px 固定 ― 見出しの高さを変えないため（§3.1）。"""
    btn = QPushButton()
    btn.setIcon(_load_svg_icon("ti-arrows-sort.svg", QColor("#ccc"), size=14))
    btn.setIconSize(QSize(14, 14))
    btn.setFixedSize(22, 18)
    btn.setFocusPolicy(Qt.NoFocus)      # 「すべてアンロード」「Advance」と同じ作法
    btn.setStyleSheet("padding: 0;")
    btn.setToolTip(tooltip)
    return btn

def _show_metric_menu(self, btn, specs, current_key, on_pick):
    """プロパティ選択メニュー。排他チェックで現在の選択が見える（§4.3）。"""
    menu = QMenu(btn)
    menu.setToolTipsVisible(True)       # 値の出所をツールチップで出すため
    group = QActionGroup(menu)
    group.setExclusive(True)
    for spec in specs:
        act = menu.addAction(spec.label)
        act.setCheckable(True)
        act.setChecked(spec.key == current_key)
        act.setToolTip(spec.tooltip)
        group.addAction(act)
        act.triggered.connect(lambda _checked=False, k=spec.key: on_pick(k))
    menu.exec_(btn.mapToGlobal(btn.rect().bottomLeft()))   # _show_palette_popup と同じ出し方
```

- 追加 import：`QSize`（`PyQt5.QtCore`）、`QActionGroup`（`PyQt5.QtWidgets`）。
  `QMenu` / `QPushButton` / `QColor` / `_load_svg_icon` は**既に import 済み**
- `on_pick` は同じキーが選ばれたら**何もしない**（再構築を無駄に走らせない）
- **シグナルは増やさない。** プロパティの選択はパネル内部の表示状態であり、`main.py` は関知しない

状態は `__init__` に 2 つ足す：

```python
self._project_metric_key: str = METRIC_PROG   # プロジェクトパネルの表示プロパティ
self._loaded_metric_key:  str = METRIC_PROG   # ロード済みパネルの表示プロパティ
```

### 4.4 `ui/right_panel.py` — ヘッダー・並び順・行

**列ヘッダーの文字列**（`_update_project_header_labels` / `_update_loaded_header_labels`）：

```python
spec = metric_spec(PROJECT_METRICS, self._project_metric_key)
self._project_name_header.setText("Name" + (arrow if self._sort_field == "name" else ""))
self._project_metric_header.setText(spec.label + (arrow if self._sort_field == "metric" else ""))
self._project_metric_header.setToolTip(spec.tooltip)
self._btn_project_metric.setToolTip(f"行に表示する値を選ぶ（いま: {spec.label}）")
```

**並び順**は 4 箇所（`update_project_sources` / `_render_project_trees` /
`update_loaded_sources` / `update_loaded_trees`）に同じ判断が散るので、1 本の
staticmethod にまとめる：

```python
@staticmethod
def _sorted_ids(display_names: dict[int, str],
                metrics: dict[int, dict[str, float | int | None]],
                metric_key: str, sort_field: str, ascending: bool) -> list[int]:
    """行の並び順。`metric` 指定でも、そのフォルダが選択中のプロパティの値を
    1 件も持たないとき（Prog. の Tree など）は名前順のまま向きだけ従う（§1）。"""
    ids = list(display_names)
    if sort_field == "metric":
        values = {i: metrics.get(i, {}).get(metric_key) for i in ids}
        if any(v is not None for v in values.values()):
            return sorted(ids, key=lambda i: (values[i] if values[i] is not None else 0),
                          reverse=not ascending)
    return sorted(ids, key=lambda i: display_names[i], reverse=not ascending)
```

`display_names` は**表示名**（ソースは `Path(name).stem`）を渡す ― 現行の並び替えキーと
同じものにするため。呼び出し側で先に組んでおき、行の組み立てでも使い回す。

**行の値**：

```python
metric_text = format_metric(key, metrics.get(ident, {}).get(key))
```

- プロジェクト Source: `_make_project_row(loaded, label, display_name, [metric_text])`
- プロジェクト Tree: 同じく `[metric_text]`（**現行の `[]` から変える**）
- ロード済み Source / Tree: `_make_list_row(..., extra_text=metric_text, ...)`
  （**Tree は現行の未指定から変える**）

`metric_text` は値が無ければ `""`。**ラベル自体は必ず置く**（§4.5 の 2）。

**メソッド名**：`_resort_project_rows` / `_resort_loaded_rows` は、これで
「並べ替え直す」だけでなく「プロパティを変えて作り直す」経路からも呼ばれる。
`_rebuild_project_rows` / `_rebuild_loaded_rows` に改名し、冒頭の関数一覧と
`CLAUDE.md` の記述もあわせて直す（呼び出しは各 2 箇所＋新設のハンドラ）。

**有効・無効**：

- `set_advance_enabled(enabled)` の中で `self._btn_project_metric.setEnabled(enabled)` も行う
  （**公開 API は増やさない**）
- `_update_loaded_buttons_enabled` に `self._btn_loaded_metric.setEnabled(enabled)` を足す
  （docstring の「2 つのボタン」を 3 つに直す）

### 4.5 `main.py`

`_refresh_source_panel` / `_refresh_tree_panel` だけを直す。**ハンドラもシグナル配線も増えない。**

```python
def _refresh_source_panel(self):
    pct = self.store.unclassified_percent()          # 現行は同じものを2回呼んでいる
    self.right_panel.update_project_sources(
        self.store.source_names,
        catalog_source_metrics(self.store.meta, pct),
        {sid: self.store.is_source_loaded(sid) for sid in self.store.meta.sources},
    )
    loaded_ids = set(self.store.loaded_sources)
    self.right_panel.update_loaded_sources(
        {sid: name for sid, name in self.store.source_names.items() if sid in loaded_ids},
        self.store.source_colors,
        pool_metrics({sid: len(p.xyz) for sid, p in self.store.loaded_sources.items()}, pct),
        self.store.view_state["source_locked"],
        self.store.view_state["source_visible"],
    )
    self.right_panel.set_advance_enabled(bool(self.store.meta.sources))
```

`_refresh_tree_panel` も同じ形で、`catalog_tree_metrics(self.store.meta)` と
`pool_metrics({tid: len(p.xyz) for tid, p in self.store.loaded_trees.items()})` を渡す
（個体側は `Prog.` を持たないので `unclassified_pct` は**渡さない**）。

import は `from core.panel_metrics import catalog_source_metrics, catalog_tree_metrics, pool_metrics`。

**公開 API の引数**（`ui/right_panel.py`）は、`unclassified_pct` を `metrics` に置き換える：

| メソッド | 現行 | 変更後 |
|---|---|---|
| `update_project_sources` | `(source_names, unclassified_pct, source_loaded)` | `(source_names, metrics, source_loaded)` |
| `update_project_trees` | `(tree_names, tree_loaded)` | `(tree_names, metrics, tree_loaded)` |
| `update_loaded_sources` | `(source_names, source_colors, unclassified_pct, source_locked, source_visible)` | `(source_names, source_colors, metrics, source_locked, source_visible)` |
| `update_loaded_trees` | `(tree_names, tree_colors, tree_locked, tree_visible)` | `(tree_names, tree_colors, metrics, tree_locked, tree_visible)` |

呼び出しは `main.py` の 2 メソッドと、パネル内部の `_last_*_args` 経由の呼び直しだけ。
**GUI のテストは無い**（`tests/` は `core/` のみ）ので他に追随先は無い。

### 4.6 実装上の落とし穴

1. **`metrics` は `{ident: {key: value}}` の二段辞書。** `metrics.get(ident, {}).get(key)` で
   引くこと。`metrics[ident][key]` と書くと、目録に載っていない ID（保存前の一時状態）で落ちる
2. **値が無い行でも値ラベルを置く。** `_make_project_row` に `[]` を渡す／`_make_list_row` の
   `extra_text` を省くと**ラベルごと消える**。Source 行にだけラベルがあると
   `padding-right: 4px` のぶん名前の伸び代が変わり、Source と Tree で右端がずれる。
   空文字 `""` を渡すこと
3. **`_sorted_ids` に渡す名前は表示名。** ソースは `Path(name).stem`（現行の並び替えキーと同じ）。
   拡張子つきの目録名で並べると `.las` / `.laz` 混在時に現行と順序が変わる
4. **プロパティを変えたら列ヘッダーの文字列も変える。** `_update_*_header_labels` を先に呼んでから
   行を作り直す（`_rebuild_*_rows` が既にその順で書かれている）
5. **メニューのクロージャは `spec.key` で束縛する**（ループ変数をそのまま掴まない）
6. **`menu.setToolTipsVisible(True)` を忘れない。** 既定では `QAction` のツールチップは出ない
7. **`_GroupHeader` の引数名を変えたら 2 箇所とも直す。** `right_widget=` のまま残ると
   `TypeError` で起動しなくなる
8. **`set_advance_enabled` の docstring を直す。** 名前は `Advance` だけを指しているが、
   実際にはソートボタンも面倒を見るようになる（改名はしない、§5）

### 4.7 ファイル冒頭のコメント（このリポジトリの慣習）

- `core/panel_metrics.py`（新規）：モジュールの役割・「Qt も TreeStore も import しない」・
  「未分類 % の式はここでは計算せず `TreeStore.unclassified_percent()` の結果を受け取る」・関数一覧
- `ui/right_panel.py`：冒頭の構成図の見出し行に `[⇅][Advance]` を描き足す。
  関数一覧に `_make_metric_button` / `_show_metric_menu` / `_on_project_metric_picked` /
  `_on_loaded_metric_picked` を足し、`_resort_*_rows` の 2 行を改名後の名前に直す。
  公開 API の 4 行の引数説明（`unclassified_pct` → `metrics`）も直す
- `main.py`：`_refresh_source_panel` / `_refresh_tree_panel` の説明に値の出所を 1 行足す

### 4.8 ドキュメント

- `docs/data_structure.md` §11.1 の図：両グループの見出しを `── [⇅][Advance] ─` にし、
  列見出しの `Prog.` の下に「※ 見出しの ⇅ で 点数 などに切り替えられる」を添える
- 同 §11.2：プロジェクトパネルの段に「行の右端に出す値は見出しの ⇅ から
  `Prog.` / `点数` / `未分類点数` を選べる（目録の値、`docs/panel_metric_column_plan.md`）」、
  ロード済みパネルの段に「⇅ から `Prog.` / `点数` を選べる。点数はプールの実測で、
  未保存の編集が出る。`Prog.` は目録の値のまま」を足す
- `CLAUDE.md`：両グループの段落に、ソートボタン・メニュー・`metrics` 引数・
  `_rebuild_*_rows` への改名を書く（`Prog.` が固定の列であるかのように書かれている
  150 / 174 / 197 / 209 行付近を直す）
- `README.md`：パネルの説明に 1 行

### 4.9 テスト（`tests/test_panel_metrics.py`、新規）

`core/` の純関数だけを対象にする（GUI のテストは追加しない）。

1. `catalog_source_metrics`：`points` が `n_points`、`unassigned` が `n_points - n_assigned`、
   `prog` が渡した `unclassified_pct` の値そのもの
2. `catalog_source_metrics`：目録に無い ID が `unclassified_pct` に混じっていても落ちない
3. `catalog_tree_metrics`：`points` が `n_points`、`prog` と `unassigned` が `None`
4. `pool_metrics`：`points` がプール長。`unclassified_pct` を渡せば `prog` に入り、
   渡さなければ `None`
5. `format_metric`：`prog` の `0` → `"Done"`、`12.34` → `"12.3%"`、`points` の `5_200_000`
   → `"5.2M pt"`、`0` → `"0 pt"`、`None` → `""`、未知キー → `""`
6. `metric_spec`：既知キーで一致する spec、未知キーで先頭の spec
7. **`PROJECT_METRICS` / `LOADED_METRICS` の全 `key` が、対応する builder の返す辞書の
   キーに含まれている**（メニューに出るのに値が来ない、の取りこぼしを機械で検出する）
8. `n_points == 0` のソース：`points` が `0`、`format_metric` が `"0 pt"` を返し落ちない

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| ボタンにテキスト（`Prog. ▾` のように現在値）を出す | 見出しの幅のヒントが 236 → **312px** になる（アイコンなら 262px、§3.1）。パネルは 180px まで狭められる設計で、`Advance` が先に切れる。**現在値は列ヘッダーが既に出している**ので、ボタンにもう一度書く必要がない |
| `QComboBox` を見出しに置く | 高さ 18px に収まらず、`_GroupHeader` の見た目と折り畳み時の高さ（`maximumHeight`）が変わる |
| 押すたびに次のプロパティへ巡回する | 候補が 3 つのうちは軽いが、目的の値まで何度も押すことになり、いま何が選ばれているかがボタンからは分からない |
| Source / Tree で別々に選べるようにする | 共通の列ヘッダー 1 本にどちらの名前を出すか決まらない（§1.1） |
| 2 つのボタンをコンテナ QWidget で包み、`_GroupHeader` を無改造で通す | 包んでも隙間の press は親へ流れるので**挙動は同じ**（§3.2）。ウィジェットが 1 枚増えるだけで、得るものが無い |
| `_GroupHeader` に `right_widget2` を足す | 3 つ目が欲しくなった瞬間に破綻する。リストなら増えない |
| bbox の寸法（ΔX/ΔY/ΔZ）や中心を候補に入れる | パネルは表示切替のたびに作り直されるので、500 万点で毎回 229.8ms（§3.4）。`Advance` テーブルの役割 |
| ロード済みの `Prog.` も実測にする | 今回の要望とは別の変更で、既存の値の意味が黙って変わる（§1.3）。§8 に持ち越す |
| ロード済みにも `未分類点数` を置く | ロード済み Source では `点数` と必ず同じ値になる（§1.2） |
| 目録のメモリ推定（`est_bytes`）を候補に入れる | `Advance` テーブルと隣接ロードのダイアログに既にある。パネルの 1 列で見て嬉しい値ではない |
| `core/object_table.build_source_rows` を呼んで値を取る | `n_trees` の集計（全個体 × 由来ソースの周回）など、今回使わない仕事がパネル再構築のたびに走る |
| 未分類 % を `core/panel_metrics.py` で計算し直す | 同じ式が `TreeStore.unclassified_percent` / `object_table.build_source_rows` に既に 2 つある。3 つ目を作らず、呼び出し側から結果を渡す |
| 選択中のプロパティ 1 つぶんの値だけを `main.py` から渡す | プロパティを変えるたびに `main.py` へ組み直しを依頼する経路（シグナル 1 本＋ハンドラ 2 つ）が要る。パネルは `_last_*_args` から自力で作り直せる（§2.5） |
| 選択を `QSettings` で永続化する | このリポジトリは `QSettings` を使っていない。フォルダの折り畳み状態も再起動で保存しない |
| ソートボタンを常に有効にする（ロード済み 0 件でも） | 隣の `Advance` と有効条件が違うと、同じ見出しの中でグレーの規則が 2 つになる |
| `set_advance_enabled` を `set_project_header_buttons_enabled` に改名する | 動いているコードと計画書に触れて、得るのは名前の正確さだけ。docstring を直せば足りる |

---

## 6. 意図的な妥協

- **2 つのボタンの間の 4px を押すとグループが折り畳まれる**（§3.2）。`Advance` の左側の余白と
  同じ扱いで、ボタン本体を押した場合は現行どおり誤爆しない
- **パネルを 262px より狭めると `Advance` が切れ始める**（現行は 236px、§3.3）
- **値を持たない行は空欄**。`Prog.` を選ぶと Tree 行の右端は現行どおり何も出ない
- **ロード済みの `Prog.` は目録の値**のまま。同じ行の `点数` が実測なので、未保存の編集が
  あるソースでは 2 つの数字が食い違う（§1.3）
- **`metric` ソートで値が無い行は `0` として並ぶ。** 実際には「全行が値なし → 名前順」に
  落ちるので、混在するのは目録に ID が無い行だけである
- **選択は再起動で失われる**（`Prog.` に戻る）
- **`点数` の意味がパネルで違う。** プロジェクト側は目録の全点数、ロード済み側は
  いまプールに載っている点数。ツールチップで出所を書くことで補う
- **点数の表記は `format_point_count`**（`5.2M pt`）なので、正確な点数は `Advance` テーブルで見る

---

## 7. 手動確認

1. プロジェクトを開く前 → 両見出しの ⇅ が `Advance` と一緒にグレー
2. プロジェクトを開く → プロジェクト側の ⇅ が有効になる。**列ヘッダーは `Prog.`、行の値も
   現行と同じ**（Source に `12.3%` / `Done`、Tree は空欄）
3. ロード済みが 0 件の間、ロード済み側の ⇅ は `Advance`・`すべてアンロード` と一緒にグレー
4. 見出しの高さが変更前と同じ。グループを折り畳んだときの高さも同じ
5. プロジェクト側の ⇅ を押す → `Prog.` にチェックが付いたメニューが出る。
   項目にカーソルを置くと値の出所がツールチップで出る
6. `点数` を選ぶ → 列ヘッダーが `点数` になり、**Source も Tree も** `5.2M pt` 形式で出る
7. `未分類点数` を選ぶ → Source は未分類ぶんの点数、**Tree は空欄**
8. `Prog.` に戻す → 2 の状態に戻る
9. 列ヘッダーの `点数` をクリック → 点数順に並ぶ。もう一度で逆順。
   **Tree フォルダも点数順に並ぶ**（`Prog.` のときは名前順のままだった）
10. 点数でソートした状態で ⇅ から `Prog.` に変える → **その場で Prog. 順に並び替わり**、
    Tree は名前順（向きだけ従う）に戻る
11. `Name` でソート中に ⇅ でプロパティを変える → **並びは動かず**、右端の値と
    列ヘッダーの文字列だけが変わる
12. ロード済み側の ⇅ を押す → 候補は `Prog.` と `点数` の 2 つだけ
13. ロード済みで `点数` を選ぶ → Source は未分類プールの点数、Tree は個体の点数
14. **プロジェクト側とロード済み側の選択が独立している**（片方を変えても他方は動かない）
15. 個体を作る（未保存の編集） → ロード済み側の `点数` が**その場で変わり**、
    プロジェクト側の `点数` は**保存するまで変わらない**
16. 保存 → 両者が一致する
17. ロード / アンロード / eye / 色変更 / リネームをしても、選んだプロパティが保たれる
18. プロジェクトを閉じて開き直す → 選んだプロパティが保たれる（アプリを再起動すると `Prog.` に戻る）
19. 全点が個体へ移ったソース（0 点）で `点数` → `0 pt`、`Prog.` → `Done`。落ちない
20. パネルを最小幅（180px）まで狭める → 見出しのボタンは切れるが**落ちない**。
    行の名前は縮み、横スクロールバーは出ない
21. Identify で行を上端へ送る動作、行の右クリックメニュー、ハイライトが現行どおり
22. `pytest tests/ -q` が既存ぶんも含めて通る

---

## 8. 将来の余地（今回はやらない）

- ロード済みの `Prog.` を実測（`len(pool.xyz) / 目録の n_points`）にする（§1.3）
- 候補を増やす：由来ソース数（`len(entry.sources)`）、そのソース由来の個体数、
  推定メモリ、最終更新の rev。**値の追加は `core/panel_metrics.py` の辞書 1 行と
  `*_METRICS` の 1 行で済む**ように作る
  （→ docs/c2c_panel_metric_plan.md で距離を追加した）
- 個体の `ΔZ`（樹高）をパネルに出す。目録の bbox なら O(1) で出せるが、
  最後に保存した世代の値になる点の説明が要る
- 選択を `QSettings` で永続化する（このリポジトリに `QSettings` を導入するなら、
  折り畳み状態・列幅・ウィンドウ位置とまとめて 1 回で）
- フォルダ見出し（`_FolderHeader`）の件数の隣に、そのフォルダの合計点数を出す
- Source / Tree で別々のプロパティを選べるようにする（列ヘッダーを 2 本に分ける前提）

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/panel_metric_column_plan.md` に沿って
> パネルの表示プロパティ切替を実装してください。
>
> 1. `core/panel_metrics.py` を新規作成する（§4.1）。`MetricSpec` と `PROJECT_METRICS` /
>    `LOADED_METRICS`、`metric_spec` / `catalog_source_metrics` / `catalog_tree_metrics` /
>    `pool_metrics` / `format_metric` を置く。**Qt も `TreeStore` も import しないこと。**
>    **未分類 % の式をここで書き直さないこと** ― 呼び出し側から
>    `TreeStore.unclassified_percent()` の結果を受け取る。点数の整形は
>    `core.format_utils.format_point_count` を使う。冒頭コメントと関数一覧を必ず書く。
> 2. `ui/right_panel.py` の `_GroupHeader` の引数を `right_widget` から
>    `right_widgets: list[QWidget] | None` に変え、同ファイル内の呼び出し 2 箇所を
>    `right_widgets=[<ソートボタン>, <Advance>]` に直す（**Advance が右端**、§4.2）。
> 3. 同ファイルに `_make_metric_button` と `_show_metric_menu` を足し、両グループの見出しに
>    ソートボタンを置く（アイコンは `assets/ti-arrows-sort.svg`、**22×18px 固定**、§4.3）。
>    `QMenu` は排他チェック（`QActionGroup`）にし、`setToolTipsVisible(True)` を忘れないこと。
>    **シグナルは増やさないこと**（選択はパネル内部の表示状態）。
> 4. `_project_metric_key` / `_loaded_metric_key` を持ち、列ヘッダーの文字列・行の右端の値・
>    並び順に反映する（§4.4）。並び順は `_sorted_ids` に 1 本化し、**選択中のプロパティの値を
>    1 件も持たないフォルダは名前順のまま向きだけ従う**という現行の規則を保つこと。
>    `_resort_project_rows` / `_resort_loaded_rows` は `_rebuild_project_rows` /
>    `_rebuild_loaded_rows` に改名する。
>    **値が無い行にも空文字のラベルを置くこと**（省くと右端の列がずれる、§4.6 の 2）。
> 5. 公開 API 4 本の `unclassified_pct` 引数を `metrics` に置き換え、
>    `update_project_trees` / `update_loaded_trees` にも `metrics` を足す（§4.5 の表）。
>    **公開 API の本数は増やさないこと** ― ボタンの有効・無効は `set_advance_enabled` と
>    `_update_loaded_buttons_enabled` に相乗りさせる。
> 6. `main.py` の `_refresh_source_panel` / `_refresh_tree_panel` だけを直し、
>    `catalog_source_metrics` / `catalog_tree_metrics` / `pool_metrics` で値を組んで渡す（§4.5）。
>    ロード済みの点数は `len(pool.xyz)` を使うこと（`TreeStore` に API を足さない）。
>    **ハンドラもシグナル配線も増やさないこと。**
> 7. `tests/test_panel_metrics.py` に §4.9 の 8 項目を追加する。GUI のテストは追加しない。
> 8. 各ファイル冒頭の構成図・関数一覧を更新する（§4.7）。新規ファイルには冒頭コメントを必ず書く。
> 9. `CLAUDE.md` / `README.md` / `docs/data_structure.md` §11.1・§11.2 を更新する（§4.8）。
>    **`ui/advance_table_dialog.py` / `ui/loaded_table_dialog.py` / `core/object_table.py` と
>    それらの計画書は触らないこと。**
> 10. `pytest tests/ -q` が既存ぶんも含めて通ることと、`QT_QPA_PLATFORM=offscreen` で
>     両グループ見出しの `sizeHint().height()` が変更前と同じであることを確認して報告すること。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加・削除・改名した
> メソッドを必ず反映すること。コミットはしないこと。
