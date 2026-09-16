# プロジェクトパネルの表示整理と Advance テーブル

プロジェクトパネルの Source 行を「Prog.（未分類%）だけ」に整理し、パネル見出しの右端に
`Advance` ボタンを足して、ソース・個体の詳細情報を一覧するテーブルビューを開けるようにする
ための計画。テーブルからは各行の「ロード / アンロード」と「隣接ソース・個体もロード」を
実行できる。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）には一切触らない。** 追加する画面は目録
  （`revs/<rev>.json` のキャッシュ＝`TreeStore.meta`）だけを読む。`.npy` は開かない。
  これは性能上の配慮ではなく、「未ロードの行の情報も出す」というプロジェクトパネルの
  成立条件（`docs/data_structure.md` §11.2）をテーブルでも守るためである
- ロード / アンロード / 隣接ロードの**実処理は 1 行も新規に書かない**。`main.py` の既存
  ハンドラ（`_on_source_load_requested` / `_on_tree_load_requested` /
  `_on_adjacent_load_requested`）をそのまま再利用する

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| プロジェクトパネル Source 行 | **Prog.（未分類%）のみ**。点数（`5.2M pt`）は落とす |
| プロジェクトパネル Tree 行 | **現状維持**（点数のみ）。個体に「進捗」は無いので落とすと空になる |
| `Advance` ボタンの位置 | 「プロジェクト」グループ見出し（`_GroupHeader`）の**右端**。「ロード済み」側には付けない |
| ボタンの見た目 | テキスト `Advance`。**高さ 18px 固定**（見出しの高さを変えないため、§3.2） |
| 折り畳みトグルとの関係 | ボタンのクリックは見出しに伝播しない＝**折り畳まれない**（§3.1 で実測） |
| ウィンドウ形式 | **モーダル**（`QDialog.exec_`）。`export_dialog` / `adjacent_load_dialog` と同じ作法 |
| タブ構成 | `QTabWidget` で **Source タブ / Tree タブ**。タブ名に件数を出す（`Source (12)`） |
| 行の操作 | 各行の**右端セルに 2 つのボタン**（「ロード」/「アンロード」と「隣接…」） |
| ロードの実行者 | ダイアログはシグナルを出すだけ。実処理は `main.py` の既存ハンドラ |
| 実行後の画面更新 | シグナルは**直結（同期）**なので、`emit()` から戻った時点で完了している。戻った直後に**ロード状態の列とボタンの文字だけ**を貼り替える（行は作り直さない、§4.4） |
| 並べ替え | 列見出しクリック。数値列は `__lt__` を持つ専用アイテムで**数値比較**する（§3.3） |
| 情報源 | `TreeStore.meta`（目録）と、ロード状態・未保存フラグだけ `TreeStore` から取る |
| 行データの算出 | **`core/object_table.py`（新規）に純関数として置く**。GUI 非依存なので `tests/` で検証できる（`core/adjacency.py` と同じ方針） |
| 列幅・ソート・ウィンドウサイズの永続化 | **しない**（このリポジトリは `QSettings` を使っていない） |
| プロジェクト未オープン時 | `Advance` ボタンを**無効**にする |

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 プロジェクトパネルの Source 行

`ui/right_panel.py`：

```python
# _make_project_source_section（ヘッダ）
h.addWidget(self._project_source_name_header, 1)     # "Name"
h.addWidget(self._project_source_metric_header)      # "Prog."

# update_project_sources（行）
count_text = format_point_count(n_points.get(source_id, 0))
row = _make_project_row(loaded, label, display_name, [count_text, pct_text])
```

- **ヘッダは 2 列（Name / Prog.）なのに、行は 3 列（名前 / 点数 / 未分類%）を並べている。**
  今の見た目では `Prog.` の見出しの下に点数が来ていて、列がずれている。今回の削除は
  この不整合の解消でもある
- `n_points` 引数は `count_text` を作るためだけに使われている。落とすなら引数ごと落とせる
  （呼び出し側は `main.py:_refresh_source_panel` の 1 箇所だけ、`grep` で確認済み）
- ソートは `Name` / `Prog.` の見出しクリックで、`_last_project_source_args` を取っておいて
  `update_project_sources` を呼び直す方式。**点数でソートする経路は元々無い**

### 2.2 グループ見出し

```python
class _GroupHeader(_ClickableRow):
    def __init__(self, text: str, expanded: bool = True):
        ...
        h.addWidget(self._arrow)     # ▾ / ▸（幅 12px 固定）
        h.addWidget(text_lbl)        # 太字のタイトル
        h.addStretch()               # ← ここから右が空いている
```

`_ClickableRow.mousePressEvent` が `clicked` を飛ばし、`RightPanel._toggle_project_group`
が受けている（`docs/panel_collapse_plan.md`）。`addStretch()` の後ろにウィジェットを足せば
右端に置ける。

### 2.3 ロード経路（再利用する既存ハンドラ）

| シグナル | ハンドラ | 中身 |
|---|---|---|
| `sig_source_load_requested(sid, load)` | `MistApp._on_source_load_requested` | `_show_busy` → `store.load_source/unload_source` → `_after_load_change` |
| `sig_tree_load_requested(tid, load)` | `MistApp._on_tree_load_requested` | 同上（未保存の個体のアンロードは `TreeStore` が `ValueError` で拒否し、警告を出す） |
| `sig_adjacent_load_requested(kind, ident)` | `MistApp._on_adjacent_load_requested` | `AdjacentLoadDialog.get_selection` → 選ばれたものを順にロード → `_after_load_change` |

`_after_load_change` が選択の破棄・右パネル再構築・カメラ・再描画・タイトル更新まで面倒を
見るので、**テーブル側は何も足さなくてよい**。

### 2.4 目録から取れる情報（`core/project_store.py`）

```python
@dataclass
class SourceEntry:   name, ref, n_points, n_assigned, bbox
@dataclass
class TreeEntry:     name, ref, n_points, sources: dict[int,int], bbox
```

テーブルの列はすべてこの 6 + 6 フィールドからの算出で賄える（§4.3）。`bbox` は
`((xmin,ymin,zmin), (xmax,ymax,zmax))`。

### 2.5 その他

- `QTableWidget` / `QTreeWidget` / `QHeaderView` はリポジトリ内で**未使用**（`grep` で 0 件）。
  今回が最初の使用になる
- `assets/ti-table.svg` は**どこからも参照されていない**（`grep` で 0 件）。アイコン付きの
  ボタンにしたくなったときはこれを `_load_svg_icon` で使える（今回は文字のみ、§5）
- メモリ見積もりの係数は `ui/adjacent_load_dialog.py` に定数として置かれている
  （`_SOURCE_BYTES_PER_POINT = 28` / `_TREE_BYTES_PER_POINT = 30`）。テーブルでも同じ値が
  要るので、**`core/object_table.py` へ移して両方から import する**（定義を 2 つにしない）

---

## 3. オフスクリーンで実測した挙動

`QT_QPA_PLATFORM=offscreen` の PyQt5（Qt 5.15.14）で、実装前に確かめた事実。

### 3.1 見出しにボタンを置いても折り畳みは誤爆しない

`_ClickableRow` と同じ実装のウィジェットに `QPushButton` を載せてクリックすると:

| クリック位置 | `row.clicked` | `button.clicked` |
|---|---|---|
| ボタンの上 | **0 回** | 1 回 |
| タイトルラベルの上 | 1 回 | 0 回 |

`QPushButton` が press を消費するので `_ClickableRow.mousePressEvent` まで届かない。
**`Advance` を押してもグループは折り畳まれない。** 追加のガード（`event.ignore()` など）は不要。

### 3.2 ボタンを足しても見出しの高さは変わらない

| 見出し | `sizeHint().height()` |
|---|---|
| 現行（▾ ＋ タイトル ＋ stretch） | 33 px |
| ＋ `setFixedHeight(18)` のボタン | 33 px |

`_set_group_expanded` は折り畳み時に `container.setMaximumHeight(header.sizeHint().height())`
を使うので、ここが変わると**折り畳み時の見た目が変わる**。18px 固定なら変わらない。
高さを固定せずに置くと既定の 29px になり、見出しが数 px 伸びる。

### 3.3 `QTableWidget` の既定のソートは点数表記を壊す

`format_point_count` の出力（`5.2M pt` / `900 pt` / `128.0K pt` / `41.0K pt`）をそのまま
`QTableWidgetItem` に入れて昇順ソートすると:

```
128.0K pt, 41.0K pt, 5.2M pt, 900 pt      ← 文字列比較
900 pt, 41.0K pt, 128.0K pt, 5.2M pt      ← __lt__ を数値比較にした場合
```

数値列には `__lt__` を上書きしたアイテムが要る（§4.4 の `_NumItem`）。

### 3.4 `setCellWidget` で置いたボタンはソートに追随する

3 行のテーブルにボタンをセルウィジェットとして置き、名前列で昇順・降順にソートしたところ、
ボタンは**行と一緒に移動した**（Qt 5.15.14）。ただしこれに寄りかからず、
**ボタンのクロージャは行番号ではなく `source_id` / `tree_id` で束縛する**こと（§4.4）。

### 3.5 行数と構築時間

| 行数 × 列数 | 構築時間 |
|---|---|
| 200 × 8 | 4 ms |
| 1000 × 8 | 17 ms |
| 5000 × 8 | 91 ms |

個体が数百件でも一括構築で足りる。遅延生成・仮想化は要らない。

この実測は行アイテムを並べる時間だけで、`setCellWidget`（操作列のボタン）と
`resize*ToContents` を含んでいない。実際の構築時間（個体2000件で1.5秒）は
`docs/advance_open_speed_plan.md` §2 を見ること。

### 3.6 モーダルの上にモーダルを重ねられる

`QDialog.exec_()` の最中に `QProgressDialog`（`_show_busy` 相当）を出すと、親が
メインウィンドウでも表示中のダイアログでも `isVisible() == True` になった。
また `QApplication.activeModalWidget()` は**表示中のダイアログ**を返す。

オフスクリーンでは**重なり順（どちらが手前か）は測れない**。Windows では親子関係が
そのまま Z 順になるので、`Advance` テーブルの上に出すダイアログ（busy / 警告 / 隣接選択）は
**親をテーブル側にする**（§4.5 の `_dialog_parent`）。

---

## 4. ファイル別の変更

```
ui/right_panel.py            変更（Source 行の点数削除、見出しへのボタン、シグナル 1 本追加）
ui/advance_table_dialog.py   新規（テーブルビュー本体）
core/object_table.py         新規（行データの算出。GUI 非依存）
main.py                      変更（配線、_on_advance_requested、ダイアログの親）
ui/adjacent_load_dialog.py   変更（メモリ係数の import 元を core/object_table.py へ）
tests/test_object_table.py   新規
CLAUDE.md / README.md / docs/data_structure.md   変更（説明の追記）
```

### 4.1 `ui/right_panel.py` — Source 行から点数を落とす

`update_project_sources` から `n_points` 引数を削除する。

```python
    def update_project_sources(self, source_names: dict[int, str],
                                unclassified_pct: dict[int, float],
                                source_loaded: dict[int, bool]):
        """プロジェクトパネルのSource一覧を再構築する。project.jsonのキャッシュのみで描画する
        （プールは読まない）ため、未ロードでも未分類%が出る。点数はAdvanceテーブルで見る
        （docs/advance_table_plan.md §4.1）。"""
        self._last_project_source_args = (source_names, unclassified_pct, source_loaded)
        ...
            pct_text = "Done" if pct == 0 else f"{pct:.1f}%"
            label = QLabel(display_name)
            row = _make_project_row(loaded, label, display_name, [pct_text])   # ← 1列だけ
```

- `count_text = format_point_count(...)` の行を消す
- `from core.format_utils import format_point_count` は **Tree 行（`_render_project_trees`）が
  使い続けるので残す**
- `_make_project_row` は変更しない（`extra_texts` は元から可変長）
- ソート（`_source_sort_field`）は触らない。`Name` / `Prog.` の 2 軸のまま
- 呼び出し側（`main.py:_refresh_source_panel`）を §4.5 で合わせる

### 4.2 `ui/right_panel.py` — 見出しに `Advance` ボタンを足す

`_GroupHeader` に「右端に任意のウィジェットを置ける」口を開ける。`_make_loaded_group` 側は
何も渡さないので見た目は変わらない。

```python
class _GroupHeader(_ClickableRow):
    """グループ見出し（「プロジェクト」「ロード済み」）。セクション見出しより一段強調する。
    左端の三角は展開状態を表し、見出しのどこをクリックしても `clicked` が飛ぶ
    （docs/panel_collapse_plan.md §4.3）。`right_widget` を渡すと右端に並べる。
    ボタンは押されてもpressを消費するため、見出しの折り畳みは誤爆しない
    （docs/advance_table_plan.md §3.1）。"""

    def __init__(self, text: str, expanded: bool = True, right_widget: QWidget | None = None):
        ...
        h.addStretch()
        if right_widget is not None:
            h.addWidget(right_widget)
        self.set_expanded(expanded)
```

`_make_project_group` でボタンを作って渡す。

```python
        self._btn_advance = QPushButton("Advance")
        self._btn_advance.setFixedHeight(18)          # 見出しの高さを変えない（§3.2）
        self._btn_advance.setFocusPolicy(Qt.NoFocus)  # 「すべてアンロード」と同じ作法
        self._btn_advance.setEnabled(False)           # プロジェクトを開くまで無効
        self._btn_advance.setToolTip("ソース・個体の詳細を一覧する")
        self._btn_advance.setStyleSheet("padding: 0 6px;")
        self._btn_advance.clicked.connect(self.sig_advance_requested.emit)
        self._project_header = _GroupHeader("プロジェクト", right_widget=self._btn_advance)
```

追加するシグナルと公開 API は 2 本だけ。

```python
    sig_advance_requested = pyqtSignal()      # 「プロジェクト」見出しのAdvanceボタン

    def set_advance_enabled(self, enabled: bool):
        """Advanceボタンの有効・無効（プロジェクト未オープン時は無効、§4.5）。"""
        self._btn_advance.setEnabled(enabled)
```

### 4.3 `core/object_table.py`（新規） — 行データの算出

GUI に依存しない純関数として、目録 1 件ぶんを「テーブル 1 行ぶんの値」に畳む。
`ui/` からは値を読んで並べるだけにする。`tests/` が `core/` のみを対象にしている
（`CLAUDE.md` の "Running"）ので、**列の意味と算出式はここに置けばテストできる**。

```python
"""
object_table.py
================
Advanceテーブル（ui/advance_table_dialog.py）が並べる1行ぶんの値を、目録
（core.project_store.Catalog）から組み立てるGUI非依存の純関数
（docs/advance_table_plan.md §4.3）。

目録のキャッシュだけを見る。実点群のnpyファイルは一切読まない（未ロードの行も
同じ情報量で並べるため、docs/data_structure.md §11.2）。ロード状態・未保存フラグは
メモリ側の状態なのでここには含めず、ダイアログがTreeStoreへ直接聞く（§4.4）。

関数一覧：
──────────────────────────────────────
estimate_source_bytes ：　そのソースの未分類点をロードしたときのメモリ増分(byte)
estimate_tree_bytes   ：　その個体をロードしたときのメモリ増分(byte)
format_bytes          ：　byteを "1.2 GB" / "340 MB" のように整形する
build_source_rows     ：　目録の全ソースをSourceRowへ畳む（source_id昇順）
build_tree_rows       ：　目録の全個体をTreeRowへ畳む（tree_id昇順）
"""
```

係数は `ui/adjacent_load_dialog.py` から**移設**する（コメントもそのまま持ってくる）。

```python
# メモリ見積もりの係数（docs/data_structure.md §10、TreeStoreのSourcePool/TreePoolのdtype）。
SOURCE_BYTES_PER_POINT = 28  # 未分類点: xyz(24) + local_id(4)
TREE_BYTES_PER_POINT = 30    # 個体点  : xyz(24) + source_id(2) + local_id(4)
```

行の型。**表示用の文字列は持たず、生の数値だけを持つ**（整形は `ui/` 側。ソートも
この生値で行う、§4.4）。

```python
@dataclass(frozen=True)
class SourceRow:
    source_id: int
    name: str            # 目録のファイル名（拡張子つき）
    n_points: int        # 全点数
    n_unassigned: int    # n_points - n_assigned（ロードされる点数）
    unclassified_pct: float   # 0.0〜100.0。n_points==0 なら 0.0
    n_trees: int         # このソースを由来に持つ個体の数
    size_x: float        # bboxの辺長(m)
    size_y: float
    size_z: float
    center_x: float      # bbox中心(m)。タイルの位置合わせ用
    center_y: float
    est_bytes: int       # ロード時のメモリ増分
    ref: str             # このソースのassignment.npyを書いた世代のrev ID

@dataclass(frozen=True)
class TreeRow:
    tree_id: int
    name: str
    n_points: int
    n_source_ids: int        # len(entry.sources)
    main_source_name: str    # 最大寄与のソース名（拡張子を落とす）。sourcesが空なら ""
    main_source_pct: float   # その寄与率(%)。sourcesが空なら 0.0
    size_x: float
    size_y: float
    size_z: float
    center_x: float
    center_y: float
    est_bytes: int
    ref: str
```

算出の決めごと:

- `unclassified_pct` は `TreeStore.unclassified_percent()` と**同じ式**
  （`0.0 if n_points == 0 else (n_points - n_assigned) / n_points * 100`）。
  値が食い違うとプロジェクトパネルの `Prog.` と見比べたときに混乱する
- `n_trees` は `sum(1 for t in meta.trees.values() if source_id in t.sources)`。
  目録を 1 周するだけ（個体数百件でも一瞬）
- `main_source_name` は `max(entry.sources.items(), key=lambda kv: kv[1])`。
  同数なら source_id の小さい方（`max` の安定性に頼らず明示的に `(-count, sid)` で選ぶ）。
  目録に無い source_id が混じっていたら `f"#{sid}"` にフォールバックする（落とさない）
- `size_*` / `center_*` は bbox からの引き算・平均。**丸めない**（整形は ui 側）
- `est_bytes` は「これからロードするなら何 MB 増えるか」。既にロード済みでも同じ式で出す
  （実測値は持たない、`adjacent_load_dialog` と同じ割り切り）

### 4.4 `ui/advance_table_dialog.py`（新規） — テーブルビュー本体

```
┌ Advance ─────────────────────────────────────────────────────┐
│ ┌ Source (12) ┬ Tree (134) ┐                                 │
│ │● Name        ID  点数    未分類   Prog.  個体 X  Y  Z  … 操作│
│ │● tile_01     1   5.2M pt 251.0K  4.8%   12  100 100 29  [ロード][隣接…]
│ │○ tile_02     2   4.9M pt 4.9M    100.0% 0   100 100 31  [ロード][隣接…]
│ └──────────────────────────────────────────────────────────┘ │
│ ソース 12 件 / 個体 134 件 ・ 全点数 62.1M pt ・ 全ロードで約 1.7 GB │
│                                                      [閉じる] │
└──────────────────────────────────────────────────────────────┘
```

#### 列

Source タブ（左から。`操作` は必ず右端）:

| 列 | 中身 | ソート |
|---|---|---|
| ● | ロード状態（`_load_status_dot` と同じ色の丸）。ツールチップ「ロード済み/未ロード」 | ロード=1/未=0 |
| Name | `SourceRow.name`（拡張子つき） | 文字列 |
| ID | `source_id` | 数値 |
| 点数 | `format_point_count(n_points)` | `n_points` |
| 未分類 | `format_point_count(n_unassigned)` | `n_unassigned` |
| Prog. | `"Done"` / `"4.8%"` | `unclassified_pct` |
| 個体 | `n_trees` | 数値 |
| X / Y / Z | `f"{size_x:.1f}"` … 単位(m)はヘッダに書く | 数値 |
| 中心X / 中心Y | `f"{center_x:.1f}"` | 数値 |
| メモリ | `format_bytes(est_bytes)` | `est_bytes` |
| rev | `ref` | 文字列 |
| 操作 | ボタン 2 つ（セルウィジェット） | ソート対象外 |

Tree タブ:

| 列 | 中身 | ソート |
|---|---|---|
| ● | ロード状態 | ロード=1/未=0 |
| 未保存 | `TreeStore.is_tree_dirty` なら `●`、それ以外は空。ツールチップ「未保存の変更があるためアンロードできません」 | dirty=1/0 |
| Name / ID / 点数 | Source タブと同じ | 〃 |
| 由来 | `n_source_ids` | 数値 |
| 主な由来 | `f"{main_source_name} ({main_source_pct:.0f}%)"` | `main_source_pct` |
| X / Y / Z / 中心X / 中心Y / メモリ / rev / 操作 | Source タブと同じ | 〃 |

Z（高さ）は個体では樹高そのものなので、**Tree タブの既定ソートは Z 降順**にはしない
（既定は ID 昇順、＝作成順）。並べ替えは利用者に任せる。

#### 数値セル

```python
class _NumItem(QTableWidgetItem):
    """表示は整形済みの文字列、並べ替えは生の数値で行うセル（§3.3）。"""

    def __init__(self, text: str, value: float):
        super().__init__(text)
        self._value = value
        self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def __lt__(self, other):
        if isinstance(other, _NumItem):
            return self._value < other._value
        return super().__lt__(other)
```

すべてのセルは読み取り専用にする（`item.setFlags(item.flags() & ~Qt.ItemIsEditable)`、
あるいはテーブルに `setEditTriggers(QAbstractItemView.NoEditTriggers)`。後者 1 行で済む）。

#### 操作セル

```python
    def _make_action_cell(self, kind: str, ident: int, loaded: bool) -> QWidget:
        """行の右端のボタン 2 つ。クロージャは行番号ではなくIDで束縛する（§3.4）。"""
        cell = QWidget()
        h = QHBoxLayout(cell)
        h.setContentsMargins(2, 0, 2, 0)
        h.setSpacing(2)
        btn_load = QPushButton("アンロード" if loaded else "ロード")
        btn_load.setFixedHeight(18)
        btn_load.setFocusPolicy(Qt.NoFocus)
        btn_load.clicked.connect(lambda _=False, k=kind, i=ident: self._on_load_clicked(k, i))
        btn_adj = QPushButton("隣接…")
        btn_adj.setFixedHeight(18)
        btn_adj.setFocusPolicy(Qt.NoFocus)
        btn_adj.setToolTip("隣接ソース・個体もロード...")
        btn_adj.clicked.connect(
            lambda _=False, k=kind, i=ident: self._on_adjacent_clicked(k, i))
        h.addWidget(btn_load)
        h.addWidget(btn_adj)
        cell.btn_load = btn_load        # ロード後に文字を貼り替えるため保持（§下記）
        return cell
```

行を作り終えたら `resizeRowsToContents()` を呼ぶ（実測で行高 31px → 25px に詰まる）。

> **追記（アイコン化）**: 上記のコード例は初期案で文字ラベルのボタンだったが、実装では
> `btn_load`/`btn_adj` とも `setText("")` + `setIcon(...)` のアイコンボタンに変更した
> （ツールチップで意味を補う：ロード＝「ロード」/アンロード＝「アンロード」、
> 隣接＝「隣接ソース・個体も含めてロード...」）。アイコンはロード＝`ti-arrow-right.svg`
> （右矢印＝読み込む）、隣接＝`ti-arrow-right-double.svg`（ロードの強調版＝まとめて
> 読み込む）、アンロード＝既存の`ti-arrow-back-up.svg`（戻す）を流用。
> `_make_action_cell` は行数ぶん呼ばれるため、`ui.widgets._load_svg_icon` で毎回 SVG を
> レンダリングし直さないよう、3 つの `QIcon` は `AdvanceTableDialog` のクラス変数
> （`_ICON_LOAD` / `_ICON_UNLOAD` / `_ICON_ADJACENT`、`_action_icons()` で遅延生成）に
> キャッシュしている（`widgets._EyeToggle._ICON_VISIBLE` 等と同じパターン、§下記の
> 「ボタンの文字」も同様に「アイコン」に読み替える）。

#### 押したあとの更新

シグナルは**直結＝同期**なので、`emit()` から戻った時点で `main.py` 側のロードと
`_after_load_change`（右パネルの再構築・再描画）まで終わっている。

```python
    def _on_load_clicked(self, kind: str, ident: int):
        loaded = self._is_loaded(kind, ident)
        self.sig_load_requested.emit(kind, ident, not loaded)
        self._refresh_states()      # 直結なので戻った時点で反映済み

    def _on_adjacent_clicked(self, kind: str, ident: int):
        self.sig_adjacent_load_requested.emit(kind, ident)
        self._refresh_states()
```

**行は作り直さない。** ロード / アンロード / 隣接ロードは目録を書き換えないので、
変わるのは「ロード状態」「未保存」「ボタンの文字」だけである。貼り替えるのはその 3 つに絞る。

```python
    def _refresh_states(self):
        """ロード状態の列・未保存の列・ボタンの文字だけを現在のstoreに合わせる。
        目録は変わらないので行の作り直し・並べ替え・スクロール位置の復元は要らない。"""
```

そのために、`ident -> (table, row_widgets)` の対応を作成時に控えておく
（`self._source_cells[sid] = _RowCells(dot_item=…, action_cell=…)`）。**行番号は控えない**
（ソートで動くため、§3.4）。

#### シグナル

```python
    sig_load_requested          = pyqtSignal(str, int, bool)  # (kind, ident, True=ロード)
    sig_adjacent_load_requested = pyqtSignal(str, int)        # (kind, ident)
```

`kind` は `"source"` / `"tree"` で、既存の `sig_adjacent_load_requested`
（`ui/right_panel.py`）と同じ語彙にそろえる。

#### そのほか

- 下部に要約ラベルを 1 行置く: `ソース N 件 / 個体 M 件 ・ 全点数 X ・ 全ロードで約 Y`
  （`est_bytes` の合計。`adjacent_load_dialog` と同じく 2 GB 超で赤字にする）
- ボタンボックスは `閉じる` 1 つ（`QDialogButtonBox.Close`）。Apply も OK も無い
  （このダイアログは「その場で効く操作」しか持たないため）
- 初期サイズ `resize(1000, 600)`。列幅は `resizeColumnsToContents()` のあと
  `horizontalHeader().setStretchLastSection(False)`
- `setSortingEnabled(True)` は**行を入れ終えてから**立てる（入れながらだと並べ替えが走って
  行番号がずれる、Qt の定石）
- `setSelectionBehavior(QAbstractItemView.SelectRows)`、`setAlternatingRowColors(True)`

### 4.5 `main.py`

#### 配線（`_setup_ui` のシグナル接続の並びに足す）

```python
        rp.sig_advance_requested.connect(self._on_advance_requested)
```

#### ダイアログを開く

```python
    def _on_advance_requested(self):
        """プロジェクトパネル見出しの「Advance」から呼ばれる
        （docs/advance_table_plan.md §4.5）。

        ダイアログはロードを自分では行わず、シグナルで既存のハンドラへ委ねる。
        直結なので `emit()` が戻った時点でロードと `_after_load_change` は終わっている。
        """
        dlg = AdvanceTableDialog(self, self.store)
        dlg.sig_load_requested.connect(self._on_object_load_requested)
        dlg.sig_adjacent_load_requested.connect(self._on_adjacent_load_requested)
        dlg.exec_()

    def _on_object_load_requested(self, kind: str, ident: int, load: bool):
        """(kind, ident) を既存のソース／個体のロードハンドラへ振り分ける。"""
        if kind == "source":
            self._on_source_load_requested(ident, load)
        else:
            self._on_tree_load_requested(ident, load)
```

#### ダイアログの親（重なり順）

モーダルの上に出すダイアログは親をモーダル側にする（§3.6）。1 箇所にまとめる。

```python
    def _dialog_parent(self) -> QWidget:
        """モーダルダイアログ（Advanceテーブル等）の表示中は、その上に重ねるために
        現在のモーダルを親にする。何も出ていなければメインウィンドウ
        （docs/advance_table_plan.md §3.6）。"""
        return QApplication.activeModalWidget() or self
```

差し替えるのは次の 3 箇所だけ。**ほかの `QMessageBox` は触らない**（Advance テーブルから
到達しないため）。

| 場所 | 変更 |
|---|---|
| `_show_busy` | `QProgressDialog(message, None, 0, 0, self._dialog_parent())` |
| `_on_source_load_requested` / `_on_tree_load_requested` の `QMessageBox.critical` / `.warning` | 第 1 引数を `self._dialog_parent()` に |
| `_on_adjacent_load_requested` の `AdjacentLoadDialog.get_selection(self, …)` と後段の `QMessageBox.warning` | 同上 |

`_dialog_parent()` を呼ぶのは **busy ダイアログが出ていない瞬間だけ**である
（既存コードはメッセージを出す前に必ず `dlg.close()` している）。busy 自身が
`activeModalWidget()` に化けることはない。

#### `Advance` ボタンの有効・無効

`_refresh_source_panel` の末尾に 1 行足す。プロジェクトを開く / インポート / 個体の作成・
削除のいずれの経路でもここを通る（`grep` で確認済み）。

```python
        self.right_panel.set_advance_enabled(bool(self.store.meta.sources))
```

個体だけあってソースが無い目録は作れない（個体はソースから作る）ので、ソースの有無だけで
判定してよい。

#### §4.1 に合わせた呼び出しの修正

```python
        self.right_panel.update_project_sources(
            self.store.source_names,
            self.store.unclassified_percent(),
            {sid: self.store.is_source_loaded(sid) for sid in self.store.meta.sources},
        )
```

（`{sid: s.n_points …}` の行を削る。）

#### import

```python
from ui.advance_table_dialog import AdvanceTableDialog
```

`QApplication` / `QWidget` / `QProgressDialog` は `main.py` で**既に import 済み**なので、
`_dialog_parent` のために増やす import は無い（確認済み）。

### 4.6 `ui/adjacent_load_dialog.py`

メモリ係数の**定義を移設**し、import に替える。値もコメントも変えない。

```python
from core.object_table import SOURCE_BYTES_PER_POINT, TREE_BYTES_PER_POINT
```

ファイル内の `_SOURCE_BYTES_PER_POINT` / `_TREE_BYTES_PER_POINT` の参照を新しい名前へ置換し、
`_MEMORY_WARN_BYTES` はこのファイルに残す（Advance テーブル側にも同じしきい値を置くなら
そちらも `core/object_table.py` へ移してよいが、**どちらか一方に定義を 1 つだけ**にすること）。

### 4.7 ファイル冒頭のコメント（このリポジトリの慣習）

- `ui/right_panel.py` 冒頭
  - 枠図の「プロジェクト」見出し行に `[Advance]` を書き足す
  - `[シグナル]` に `sig_advance_requested` を追加
  - `[公開API]` に `RightPanel.set_advance_enabled` を追加
  - `update_project_sources` の説明から「点数」を外す
- `ui/advance_table_dialog.py` / `core/object_table.py` は**新規なので冒頭に関数一覧を必ず書く**
  （`adjacent_load_dialog.py` / `adjacency.py` と同じ体裁）
- `main.py` 冒頭の関数一覧に 3 本追加
  - `MistApp._on_advance_requested`：　Advanceテーブルを開く（docs/advance_table_plan.md）
  - `MistApp._on_object_load_requested`：　(kind, ident) をソース／個体のロードへ振り分ける
  - `MistApp._dialog_parent`：　モーダル表示中はその上に重ねるための親を返す
- `core/format_utils.py` は触らない（`format_point_count` をそのまま使う）

### 4.8 ドキュメント

- `CLAUDE.md`
  - Architecture のツリーに `core/object_table.py` と `ui/advance_table_dialog.py` を追加
  - `right_panel.py` の項に 1〜2 文: 「プロジェクトグループの見出し右端に `Advance` ボタンが
    あり、`sig_advance_requested` を出す。Source 行の補足テキストは `Prog.` のみで、点数は
    Advance テーブルで見る」
  - 新しい項 `advance_table_dialog.py`: モーダル、目録のみを読む、行のボタンは既存の
    ロードハンドラへシグナルで委ねる、直結なので押した直後に状態列だけ貼り替える、の 4 点
- `README.md` のディレクトリ構造に 2 ファイルを追加（1 行ずつ）
- `docs/data_structure.md`
  - §11.1 の枠図の見出しに `[Advance]` を足す
  - §11.2 のプロジェクトパネルの責務に 1 文:
    「詳細（点数・未分類点数・個体数・bbox の寸法・rev・推定メモリ）は見出しの `Advance` から
    開くテーブルで見る（`docs/advance_table_plan.md`）。行の右端からロード・隣接ロードも
    実行できる」
- `docs/adjacent_load_plan.md` は**触らない**（実装済みの計画書なので、事後の追記はしない）

### 4.9 テスト（`tests/test_object_table.py`）

`tests/` は `core/` のみが対象（`CLAUDE.md` の "Running"）。**GUI のテストは追加しない。**
`core/object_table.py` に対して、`tests/test_adjacency.py` と同じ作り
（`ps.Catalog` / `ps.SourceEntry` / `ps.TreeEntry` を手で組む。ディスクも `TreeStore` も
使わない）で次を書く。

1. `build_source_rows` が `source_id` 昇順で、件数が目録どおり
2. `unclassified_pct` が `TreeStore.unclassified_percent()` と同じ式
   （`n_points=1000, n_assigned=250` → `75.0`）
3. `n_points == 0` のソースで `unclassified_pct == 0.0`（ゼロ除算しない）
4. `n_trees` が「そのソースを `sources` に持つ個体」の数（2 個体が同じソースを持つケース）
5. `size_x/size_y/size_z` と `center_x/center_y` が bbox どおり
6. `est_bytes == n_unassigned * SOURCE_BYTES_PER_POINT`（個体は `n_points * TREE_…`）
7. `build_tree_rows` の `main_source_name` が最大寄与のソース名（拡張子を落とした形）で、
   `main_source_pct` がその割合
8. 寄与が同数のときは `source_id` の小さい方が選ばれる（決定的であること）
9. `sources` が空の個体で例外にならず `main_source_name == ""` / `main_source_pct == 0.0`
10. 目録に無い `source_id` が `sources` に混じっていても落ちず `#<sid>` になる
11. 空の目録で両関数が空リストを返す

既存の 104 件が壊れていないことは `pytest tests/ -q` で確認する。

GUI 側は下のオフスクリーン描画で目視する。

```
QT_QPA_PLATFORM=offscreen python -c "from PyQt5.QtWidgets import QApplication; \
from ui.right_panel import RightPanel; a=QApplication([]); p=RightPanel(); \
p.set_advance_enabled(True); p.resize(240,800); p.show(); a.processEvents(); \
print(p._project_header.sizeHint().height()); p.grab().save('advance_header.png')"
```

見出しの高さが 33px のままであること（§3.2）と、PNG で `Advance` が右端に収まっていることを
見る。

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| テーブルを `QTableWidget` ではなく `QTableView` + 自作 `QAbstractTableModel` | 行数は数百〜数千で、実測 1000 行 17ms（§3.5）。モデル層を足すのは早すぎる。並べ替えは `_NumItem.__lt__` で足りる |
| 既存の `QScrollArea` + 手組みの行（プロジェクトパネルと同じ作り）を流用する | 列が 13 本あり、列見出しクリックでの並べ替えと列幅の自動調整を全部自前で書くことになる。テーブルが欲しい場面なのでテーブルウィジェットを使う |
| ダイアログをモードレスにして 3D ビューを見ながら操作する | プロジェクトを閉じる・個体を作る・アンロードするたびに、開きっぱなしの窓を無効化 / 破棄する配線が要る（`store` が入れ替わると行が古い ID を指す）。モーダルなら「開いている間は目録が変わらない」が保証でき、状態の貼り替えが 3 つの列だけで済む（§4.4） |
| `MistApp` 側に `self._advance_dialog` を持ち、`_after_load_change` の末尾から `refresh()` を呼ぶ | シグナルは直結＝同期なので、`emit()` の直後にダイアログが自分で貼り替えれば足りる。`MistApp` に窓の寿命を持たせるとモードレス化と同じ配線コストがかかる |
| テーブル側でロード / アンロードを直接 `self._store.load_source(...)` する | busy ダイアログ・失敗時の警告・選択の破棄・カメラ・再描画・タイトル更新（`_after_load_change`）が二重実装になる。ロードの入口は `main.py` の 3 ハンドラに 1 本化する |
| 行の右端ではなく、選択した複数行に対する一括ロードボタンを下部に置く | 一括ロードは既に「隣接ソース・個体もロード...」が担っている（距離で選ぶ）。行ごとのボタンのほうがテーブルの読み方（1 行 = 1 個体）と一致する。§8 に将来案として残す |
| ロード後にテーブル全体を作り直す | 並べ替え・スクロール位置・列幅を復元する処理が要る。目録は変わらないのだから、変わる 3 つ（●・未保存・ボタンの文字）だけ貼り替えるほうが短い |
| `Advance` をアイコンボタン（`assets/ti-table.svg`）にする | 見出しに置くのは 1 個だけで、意味が一目で分かる語が要る。左パネルのアイコンボタンは並びで意味が取れるが、ここは単独。文字のほうが確実（アイコンにしたくなったら §2.5 の未使用 SVG が使える） |
| `Advance` を「ロード済み」グループにも付ける | ロード済みは「いまメモリにあるもの」だけの窓で、詳細はプロジェクト側の全件テーブルで足りる。2 つ置くと同じ表が 2 系統になる |
| 点数の列をプロジェクトパネルに残したまま Advance を足す | 今回の出発点は「パネルが狭く、`Prog.` の見出しの下に点数が出ていて列がずれている」こと（§2.1）。詳細はテーブルへ寄せる |
| 個体の Tree 行からも点数を落とす | 個体行の補足は点数しか無いので、落とすと名前だけになる。進捗の概念も無い |
| 列幅・ソート順を `QSettings` で保存する | このリポジトリは `QSettings` を一切使っておらず、ウィンドウ位置も QSplitter の配分も保存していない（`docs/panel_collapse_plan.md` §5 と同じ判断） |
| 行から実データ（`.npy`）を読んで実測点数・実メモリを出す | 未ロードの行が出せなくなる。目録のキャッシュだけで全件を同じ情報量で並べるのがこのパネル群の前提（`docs/data_structure.md` §11.2） |

---

## 6. 意図的な妥協

- **推定メモリは推定のまま。** dtype から掛け算した理論値で、Python オブジェクトや
  `clip_mask`（1 byte/点）の分は含まない。`adjacent_load_dialog` の見積もりと同じ精度
- **ロード状態の列でソートしてからロードしても、行はその場に留まる**（並べ替えは走らせない）。
  押した行が飛んでいく方が驚きが大きいため。並べ直したいときは見出しをもう一度クリックする
- **テーブルを開いている間、3D ビューは触れない**（モーダル）。ロード結果は閉じてから見る。
  ロード自体は押した瞬間に実行され、右パネルにも反映される
- **rev 列は 12 文字の ID をそのまま出す。** 人間が読む値ではないが、`revs/` 配下のファイルや
  `data/<id>/<rev>/` と突き合わせるときに要る。幅を取るので最後に置く
- **列の表示/非表示の切り替えは持たない。** 横スクロールで済ませる
- **検索・フィルタ欄は持たない**（§8）。並べ替えで足りる範囲に留める。
  ※名前の部分一致による絞り込みは `docs/advance_search_plan.md` で実装済み

---

## 7. 手動確認

プロジェクトパネル:

1. プロジェクト未オープンで起動 → `Advance` が**無効**（押せない）
2. プロジェクトを開く → `Advance` が有効になる
3. Source 行の補足が `4.8%` / `Done` の**1 列だけ**になり、`Prog.` の見出しの真下に来ている
4. Tree 行は**従来どおり点数**が出ている
5. `Name` / `Prog.` の見出しクリックによる並べ替えが従来どおり動く（`▴`/`▾` も出る）
6. 見出しの `Advance` を押す → テーブルが開き、**グループは折り畳まれない**（§3.1）
7. 見出しのタイトル部分を押す → 従来どおり折り畳まれる。折り畳んだ見出しの高さが従来と同じ
8. パネル幅を最小（180px）まで狭める → `Advance` とタイトルが重ならない

テーブル:

9. Source タブに全ソースが、Tree タブに全個体が出る。タブ名の件数が一致する
10. 未ロードの行にも点数・未分類・Prog.・寸法・rev が出ている（＝目録だけで描けている）
11. `点数` の見出しをクリック → `900 pt` < `41.0K pt` < `128.0K pt` < `5.2M pt` の順になる
    （文字列順になっていないこと、§3.3）
12. `Prog.` / `メモリ` / `中心X` でも数値順に並ぶ。`Name` は文字列順
13. 並べ替えた後でもボタンが**その行のもの**として効く（別の個体がロードされない、§3.4）
14. 未ロードの行の `ロード` を押す → busy ダイアログがテーブルの**手前**に出て、
    終わると `●` が緑になりボタンが `アンロード` に変わる
15. そのまま `アンロード` → 元に戻る
16. `隣接…` を押す → 隣接ロードのダイアログがテーブルの手前に出る。サーチ → Apply で
    複数件がロードされ、**テーブルの複数行の `●` が同時に緑になる**
17. 隣接ダイアログをキャンセル → テーブルは何も変わらない
18. 未保存の個体（点を移したあとの個体）の行で `未保存` に `●` が出ており、`アンロード` を
    押すと従来どおり警告が出て、行は `●`（ロード済み）のまま
19. 存在しない `.npy` を消したソースを `ロード` → エラーダイアログがテーブルの手前に出て、
    行は未ロードのまま
20. `閉じる` → メインウィンドウに戻り、右パネルと 3D ビューにロード結果が反映されている
21. 個体 0 件のプロジェクトで Tree タブが空でも落ちない
22. 個体が数百件あるプロジェクトで開く操作が体感で待たされない（§3.5）
23. ウィンドウを 1000px より狭くする → 横スクロールバーが出て、`操作` 列まで辿り着ける

---

## 8. 将来の余地（今回はやらない）

- テーブル上部に検索・フィルタ欄（名前の部分一致、`未ロードのみ` のチェック）。
  ※名前の部分一致は `docs/advance_search_plan.md` で実装済み
- 複数行を選んで一括ロード（`Ctrl` / `Shift` 選択 ＋ 下部のボタン）。§5 で却下した案の再検討
- 行のダブルクリックでその bbox へカメラを寄せる（`ui/camera_fit.py` が既にある。
  ただしモーダルのままだと結果が見えないので、モードレス化とセットになる）
- CSV への書き出し（`ソース・個体の一覧` をそのまま表計算へ）
- `ロード済み` グループにも同種のテーブル（現在のメモリ使用量の実測つき）
- Tree タブに「由来ソースの内訳」を展開表示（`TreeEntry.sources` の全件）

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/advance_table_plan.md` に沿って
> プロジェクトパネルの表示整理と Advance テーブルを実装してください。
>
> 1. `ui/right_panel.py` の `update_project_sources` から `n_points` 引数と点数の表示を
>    落とし、Source 行の補足を `Prog.` の 1 列だけにする（§4.1）。`format_point_count` の
>    import は Tree 行が使うので残すこと。Tree 行は触らないこと。
> 2. `_GroupHeader` に `right_widget` 引数を足し、「プロジェクト」見出しの右端に
>    `Advance` ボタン（高さ 18px 固定）を置く。`sig_advance_requested` と
>    `set_advance_enabled` を追加する（§4.2）。**ボタンの高さを固定しないと折り畳み時の
>    見出しの高さが変わる**ので必ず固定すること。
> 3. `core/object_table.py` を新規作成する（§4.3）。`SourceRow` / `TreeRow` と
>    `build_source_rows` / `build_tree_rows` / `estimate_*` / `format_bytes`。
>    **目録だけを見て `.npy` は読まないこと。ロード状態はここに入れないこと。**
>    メモリ係数は `ui/adjacent_load_dialog.py` から移設し、あちらは import に替える（§4.6）。
> 4. `ui/advance_table_dialog.py` を新規作成する（§4.4）。`QDialog` + `QTabWidget` +
>    `QTableWidget` × 2。数値列は `_NumItem` で数値ソートすること（文字列ソートは §3.3 の
>    とおり壊れる）。行の右端の 2 ボタンは **`source_id` / `tree_id` で束縛**すること。
>    ロードは自分で実行せず `sig_load_requested` / `sig_adjacent_load_requested` を出し、
>    戻ってきたら `●`・`未保存`・ボタンの文字だけを貼り替えること（行は作り直さない）。
> 5. `main.py` に `_on_advance_requested` / `_on_object_load_requested` / `_dialog_parent`
>    を足し、`_show_busy` と既存の 3 ハンドラのダイアログの親を `_dialog_parent()` にする
>    （§4.5）。`_refresh_source_panel` の呼び出しを §4.1 に合わせ、末尾で
>    `set_advance_enabled` を呼ぶこと。**ロード処理そのものは既存ハンドラを再利用し、
>    新しく書かないこと。**
> 6. `tests/test_object_table.py` を §4.9 の 11 項目で追加する。GUI のテストは追加しない。
> 7. 各ファイル冒頭の構成図・関数一覧を更新する（§4.7）。新規 2 ファイルには冒頭コメントを
>    必ず書くこと。
> 8. `CLAUDE.md` / `README.md` / `docs/data_structure.md` §11.1・§11.2 を更新する（§4.8）。
>    `docs/adjacent_load_plan.md` は触らないこと。
> 9. `pytest tests/ -q` が既存ぶんも含めて通ることと、`QT_QPA_PLATFORM=offscreen` での
>    見出しの高さ（33px のまま）を確認して報告すること。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加・削除したメソッドを
> 必ず反映すること。コミットはしないこと。
