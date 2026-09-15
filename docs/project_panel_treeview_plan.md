# プロジェクトパネルのQTreeView化（＋ゴミ回収を開く処理から外す）

プロジェクトフォルダを開いてからパネルに行が出るまでのラグを消す計画。
主因は**プロジェクトパネルが行ごとにウィジェットを作っていること**で、
2202 ソースのプロジェクトで **6.4 秒**（実測、§3.1）かかっている。
行ウィジェットをやめて `QTreeView` ＋ `QStandardItemModel` に置き換え、**7ms** にする。
あわせて副因である `TreeStore.open` のゴミ回収を、開く処理の同期経路から外す。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層のフォーマット（`project.json` / `revs/` / `data/` / `raw/`）には一切触らない。**
  `.npy` も開かない。目録の読み方も変えない
- **`RightPanel` の公開 API（`update_project_sources` / `update_project_trees` /
  `set_advance_enabled` / `set_highlight` …）のシグネチャは 1 つも変えない。**
  したがって `main.py` はフェーズ 1 では 1 行も変わらない
- **ロード済みパネルには触らない**（行ごとに eye/lock/色見本を持つため、置き換えるなら
  `QStyledItemDelegate` が要る。行数も少なく効果が小さい。§8 に持ち越す）
- `ui/advance_table_dialog.py` / `ui/loaded_table_dialog.py` / `ui/adjacent_load_dialog.py` /
  `core/object_table.py` とそれらの計画書は**触らない**

`claude/panel_open_lag.md` の対策候補 1（構築中だけ hide）と 2（行内 `setStyleSheet` 全廃）は、
**本計画で行ウィジェットそのものが消えるため不要になる**。1・2 は実施しない。

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 置き換える範囲 | **プロジェクトパネルの本体だけ**（列ヘッダー＋Source/Treeの2フォルダ＋行）。グループ見出し（`_GroupHeader`）・`Advance`・`⇅` ボタンはそのまま |
| ビュー | `QTreeView` 1 つ。Source / Tree は**トップレベルの2項目**、その子が行 |
| モデル | `QStandardItemModel`（2列）。**行数が変わるたびに作り直す**（2202行で7ms、§3.3） |
| 置き場所 | **`ui/project_tree.py`（新規）**。`ProjectTreeView(QTreeView)` が自分のデータ・並び順・表示プロパティ・モデルを持つ。`right_panel.py` は見出しとシグナルの中継だけ（§4.1） |
| 列 | 0 = 名前（`Stretch`）、1 = 値（`ResizeToContents`、右寄せ）。ヘッダーは `QHeaderView`（＝`_make_project_column_header` と `_column_header_margins` の桁合わせが不要になる） |
| 並べ替え | **Python 側で並べてからモデルに流す**。`QSortFilterProxyModel` も `view.setSortingEnabled` も**使わない**（§1.2） |
| 並べ替えのロジック | 現行の `RightPanel._sorted_ids` を **`core/panel_metrics.sorted_ids` へ移す**（中身は変えない）。ロード済みパネルも同じものを使い続ける（§4.5） |
| ソート矢印 | `QHeaderView` の標準のソートインジケータ（`setSortIndicator`）。ヘッダー文字列への `▴`/`▾` 連結はやめる |
| フォルダ行 | `setRootIsDecorated(False)` とし、**`▾`/`▸` はフォルダ項目のテキストに入れる**（現行と同じ見え方にするため、§1.5）。背景 `#333`、太字 `#ccc`、アイコンは `DecorationRole`、件数は列1に `#888` |
| ロード状態のドット | 子行の `DecorationRole` に**あらかじめ作った `QPixmap` 2枚**（緑/グレー）。**行ごとの `setStyleSheet` は 1 回も呼ばない** |
| 名前のツールチップ | `Qt.ToolTipRole` にフル名（現行の `_stretch_name_label` と同じ情報） |
| 選択（ハイライト） | **`QTreeView` の標準選択（`SingleSelection`）に載せる。左クリックでも選択される**（現行は右クリックのみ、§1.3）。右クリックは従来どおり、メニューを出す前にその行を選択する |
| 選択の色 | 現行のハイライトと同じ `#2d3d2d`（QSS の `QTreeView::item:selected`） → 既定色に戻した（`docs/loaded_panel_treeview_plan.md` フェーズ1） |
| 個体の改名 | 個体の名前セルだけ `ItemIsEditable`。ダブルクリックと右クリックメニューの「名前を変更」（`view.edit(index)`）から編集、Enter/フォーカス外れで確定、ESC で取り消し（`_InlineEditLabel` と同じ作法をビューの標準機能で得る） |
| 改名の発火 | `model.itemChanged` を使い、**作り直し中は無視する**（`_building` フラグ、§4.8 の 3） |
| 右クリックメニュー | 現行の `_show_load_menu` をそのまま使う（**メニューの中身・順序・条件は変えない**）。位置は `view.viewport().mapToGlobal(pos)` |
| フォルダの折り畳み | `QTreeView` の展開/折り畳み。**作り直しをまたいで状態を保つ**。フォルダ行はどこをクリックしても開閉する（現行の `_FolderHeader` と同じ） |
| 作り直しで保つもの | 展開状態・選択中の行・**スクロール位置**（現行は行を作り直すと上端へ飛んでいた） |
| `_FolderHeader` | **消さない**（ロード済みパネルが使い続ける）。プロジェクト側が使わなくなるだけ |
| `_make_project_row` / `_load_status_dot` | **削除**（プロジェクトパネル専用だったため、§4.4） |
| ゴミ回収 | `TreeStore.open` の同期経路から外し、**パネルを描いた後**に `QTimer.singleShot(0, ...)` で走らせる（フェーズ2、§4.6） |
| `raw/` の孤児の報告 | ゴミ回収が終わってから**ステータス行に追記**する（開いた直後の1行目には出さない、§1.4） |
| ゴミ回収のディレクトリ走査 | `Path.iterdir()` ＋ `is_dir()` → **`os.scandir()` ＋ `entry.is_dir()`**（syscall が半分になる、§3.4） |
| `check_refs` | **変えない**。開く前の不変条件12の確認なので後回しにできない（§8 に持ち越す） |
| テスト | `tests/test_panel_metrics.py` に `sorted_ids` の並び順を移して増やす。GUIのテストは追加しない。ゴミ回収の遅延は `tests/test_tree_store.py` に2件足す |

### 1.1 行ウィジェットの小手先の改善（hide で挟む / `setStyleSheet` を減らす）を採らない理由

`claude/panel_open_lag.md` で測ったとおり、構築中だけ親を隠せば 2202 行で 6.4 秒 → 1.7 秒、
行内の `setStyleSheet` も全廃すれば 0.67 秒になる。だが**どれも行数に比例して増え続ける**。
`QTreeView` は 2202 行で 7ms、つまり**2 桁違う**うえ、以降の「ロード 1 件ごとに全行作り直し」
（§2.3）も同時に無料になる。小手先の 2 つを先に入れると、消える予定のコード
（`_make_project_row` とその呼び出し）に手を入れてから消すことになる。

### 1.2 `QSortFilterProxyModel` を使わない理由

いまの並び順には 2 つの規則がある（`_sorted_ids` の docstring）:

1. `metric` 指定でも、そのフォルダが選択中のプロパティの値を**1件も持たない**ときは
   名前順のまま向きだけ従う（`Prog.` の Tree など）
2. 値のある行と無い行が混ざるとき、**値の無い行は昇順・降順どちらでも末尾**に置き、
   その中は名前順（C2C の距離、`docs/c2c_panel_metric_plan.md` §4.2）

どちらも「列の値だけを見る `lessThan`」では表せない ―― 1 はフォルダ全体を見てから決まり、
2 は向きに依存しない。プロキシで再現するには `lessThan` に同じ前提をもう一度書くことになり、
**同じ規則が 2 箇所になる**。すでに動いている `_sorted_ids` をそのまま使い、
並べ終わった順にモデルへ積むほうが安全で、コストも 2202 行で 1ms 未満である。

### 1.3 左クリックでも選択されるようにする

現行のプロジェクトパネルは**右クリックしたときだけ**行がハイライトされ、左クリックでは何も
起きない（ロード済みパネルの左クリックは 3D ビューのハイライトに連動するが、プロジェクト側は
見た目だけ）。`QTreeView` の標準選択に載せると、**左クリックでも選択され、上下キーで移動できる**
ようになる。ファイル管理ソフトと同じ作法で、プロジェクトパネルの選択は見た目だけという性質
（3D ビューに連動しない）も変わらない。右クリックが「まずその行を選ぶ」のも現行どおりで、
メニューをキャンセルしても選択は残る。

選択が Source と Tree で排他になる点も現行と同じである（現行も
`_highlighted_project_source_id` / `_highlighted_project_tree_id` の一方を `None` にしている）。

### 1.4 `raw/` の孤児の報告を後回しにしてよい理由

いまは `TreeStore.open` の中でゴミ回収まで済ませているので、
`main.py: _orphan_raw_note()` が開いた直後のステータス行に
「`raw/` に目録が参照しないソース 0007 が残っています」と書ける。ゴミ回収を後ろへ倒すと、
この情報は 1 行目には間に合わない。

孤児の報告は**自動削除しないデータについての注意喚起**であって、開く操作の成否ではない。
ゴミ回収が終わってからステータス行に追記すれば用は足りる。
逆に `check_refs`（§6.2 の検証）は開けるかどうかの判定なので、**後回しにしてはならない**。

### 1.5 フォルダ行の三角をテキストに入れる理由

`QTreeView` の標準のブランチインジケータ（`setRootIsDecorated(True)`）を使うと、
その 14px ぶんの帯は項目のセルではないので `BackgroundRole` の `#333` が乗らず、
**フォルダ行の帯が左端だけ欠ける**。`setRootIsDecorated(False)` にして `▾`/`▸` を
フォルダ項目のテキストの先頭に置けば、帯は行全体に乗り、現行の `_FolderHeader` と同じ
見え方になる。三角の更新は `expanded` / `collapsed` シグナルで行う。

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 プロジェクトパネルの組み立て

`_make_project_group` → `_make_project_body`:

- `_make_project_column_header(scrollbar_width)` … スクロール領域の**外**に固定した列ヘッダー。
  行の中身と 0px で揃えるため、左右マージンを `_column_header_margins(2, バー幅)` から算出し、
  桁ズレを防ぐために `scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)` にしている
- その下に `QScrollArea` 1 つ。中身は
  `_FolderHeader("Source", "ti-cloud.svg")` → `_project_source_items`（`QVBoxLayout`）→
  `_FolderHeader("Tree", "ti-tree.svg")` → `_project_tree_items` → `addStretch()`
- `_set_folder_expanded` が中身の `QWidget` を `setVisible` するだけ（親が素の `QVBoxLayout`
  なので `maximumHeight` の固定は不要、§4.5）

### 2.2 行の中身

`_make_project_row(loaded, label, name, extra_texts)`:
`_ClickableRow` ＋ `QHBoxLayout`（左マージン `2 + _ITEM_INDENT`）＋
`_load_status_dot(loaded)`（`QLabel` に `setStyleSheet`）＋ 名前ラベル
（Source は `QLabel`、Tree は `_InlineEditLabel` ＝ `QWidget`＋`QLabel`＋`QLineEdit`）＋
値ラベル（`QLabel` に `setStyleSheet`）。
**Source 行で 5 ウィジェット・`setStyleSheet` 2 回、Tree 行で 8 ウィジェット。**

### 2.3 誰が行を作り直しているか

`update_project_sources` / `_render_project_trees` は `_clear_layout` で全行を捨てて作り直す。
呼ばれるのは:

- `main.py: _refresh_source_panel` / `_refresh_tree_panel` ← **プロジェクトを開いたとき、
  1 ソースをロード / アンロードするたび、個体を作る・消す・改名するたび**
  （`main.py` の 459/511/729/1070/1120/1144/1170/1356/1390/1441 付近）
- `RightPanel._rebuild_project_rows` ← 列ヘッダーのクリック、`⇅` でのプロパティ切替

つまり 2202 ソースのプロジェクトでは、**1 行をロードするたびに 6.4 秒**払っている。

### 2.4 ハイライト・右クリック・改名

- `_on_project_row_context_menu` が `_highlighted_project_*_id` を差し替え →
  `_refresh_project_row_styles` → `_apply_row_highlight`（状態が変わる行だけ `setStyleSheet`、
  `claude/panel_row_highlight_perf.md` の修正済み） → `_show_load_menu`
- `_show_load_menu` のメニュー: 「ロード/アンロード」「隣接ソース・個体もロード...」、
  個体行にはさらに区切り＋「名前を変更」、区切り＋「未分類に戻す」
- 改名はメニューから `row.name_label.start_edit()`、またはラベルのダブルクリック。
  確定で `sig_tree_renamed`

### 2.5 ロード済みパネルと共有しているもの（触らない）

`_FolderHeader` / `_set_folder_expanded` / `_show_load_menu` / `_apply_row_highlight` /
`_scroll_row_to_top` / `_column_header_margins` / `_ITEM_INDENT` / `_CONTENT_MARGIN` /
`_InlineEditLabel` / `_make_list_row` / `_stretch_name_label` はロード済みパネルも使う。
**プロジェクト側が使わなくなるだけで、削除してよいのは `_make_project_row` と
`_load_status_dot`、`_make_project_column_header` の 3 つだけ**である。

### 2.6 開く処理のファイル走査

`TreeStore.open` は `project.json` → 目録 → `check_refs` → `_collect_garbage(親目録)` の順。
ソース 2202・個体 0 のプロジェクトでは:

- `check_refs`: `raw/Sources/<sid>/xyz.npy` と `data/Sources/<sid>/<ref>/assignment.npy` で
  **`Path.exists()` 4404 回**
- `collect_garbage`: `revs/` を `iterdir`、`data/Sources` を `iterdir` して
  **その下の 2202 ディレクトリを 1 つずつ `iterdir`**、さらに `raw/Sources` の
  2202 エントリを `is_dir`。**ディレクトリ走査 2205 回＋ `is_dir` 4404 回**
- 目録 JSON は 0.8MB ×2 世代（現在＋親）

`_collect_garbage` の結果は `orphan_raw_source_ids` に入り、`main.py: _orphan_raw_note()` が
開いた直後のステータス行で使う（§1.4）。

---

## 3. 実測した挙動

Linux ＋ `QT_QPA_PLATFORM=offscreen` で、`_make_project_row` の構成と `main.py` の全体QSSを
再現して測った。`docs/loaded_advance_table_plan.md` §3.1 のとおり**絶対値には環境差がある**ので、
意味があるのは方式どうしの比である。

### 3.1 行ウィジェット方式（現行）

Source 行（`QLabel`）:

| 行数 | 現行 | 構築中だけ親を hide | hide ＋ 行内 `setStyleSheet` 全廃 |
|---|---|---|---|
| 500 | 515 ms | 314 ms | 134 ms |
| 1000 | 1463 ms | 727 ms | 292 ms |
| 2202 | **6402 ms** | 1675 ms | 667 ms |

Tree 行（`_InlineEditLabel`）は Source 行の約 1.8 倍（2202 行で 10.9 秒）。

### 3.2 なぜ行数の 2 乗に近く増えるのか

行を追加する先の親が表示状態のままなので、`QScrollArea`（`setWidgetResizable(True)`）が
1 行足すたびにジオメトリの再計算を親子へ伝播させる。切り分け（2202 行）:

| 条件 | 時間 |
|---|---|
| 現行 | 6402 ms |
| `setWidgetResizable(False)` | 2629 ms |
| 構築中だけ親を `setVisible(False)` | 1675 ms |
| `setUpdatesEnabled(False)` | 6644 ms（**効かない**。描画を止めるだけでレイアウト計算は止まらない） |
| スクロール領域を外して素の親に入れる | 7380 ms（**悪化**） |

### 3.3 モデル / ビュー

`QTreeWidget`（＝`QStandardItemModel` 相当）に同じ 2 列を流し込んだ場合:

| 行数 | 時間 |
|---|---|
| 500 | 2 ms |
| 1000 | 3 ms |
| 2202 | **7 ms** |

行ウィジェット方式の 0.67 秒（§3.1 の最良）に対しても 2 桁速い。
`setUniformRowHeights(True)` と、**モデルに挿す前に子を組み立てる**こと（§4.8 の 1）が前提。

### 3.4 ファイル走査の書き方による差

ソース 2202 相当の合成ディレクトリ（Linux、キャッシュが温まった状態）:

| 処理 | `pathlib` | `os` |
|---|---|---|
| `check_refs` 相当（exists 4404 回） | 46 ms（`Path.exists`） | 15 ms（`os.path.exists`） |
| ゴミ回収の走査（2202 ディレクトリ） | 28 ms（`Path.iterdir`＋`is_dir`） | 12 ms（`os.scandir`＋`entry.is_dir`） |

`os.scandir` はディレクトリエントリが持つ種別をそのまま使うので、`is_dir()` のたびの
`stat` が要らない。**Windows 実機の値はこの表からは分からない**（本セッションからは
リモートマウント越しにしか測れず桁が違う）。実機での内訳は
`Claude outputs/bench_open.py` で測れるようにしてある。

---

## 4. ファイル別の変更

### 4.1 `ui/project_tree.py`（新規）

プロジェクトパネルの本体。`right_panel.py` は 1218 行あり、ここに 200 行を足すより
独立させたほうが冒頭の構成図も読める（`ui/camera_fit.py` と同じ切り出し方）。

```python
class ProjectTreeView(QTreeView):
    """プロジェクトパネルの Source / Tree を 1 つの QTreeView で描く。"""

    sig_source_load_requested = pyqtSignal(int, bool)
    sig_tree_load_requested   = pyqtSignal(int, bool)
    sig_adjacent_load_requested = pyqtSignal(str, int)
    sig_tree_renamed          = pyqtSignal(int, str)
    sig_tree_unassign_requested = pyqtSignal(int)
    sig_context_menu_requested = pyqtSignal(object, object, bool, int, bool)
        # (row_widget=self, global_pos, is_source, obj_id, loaded)
        #   ← メニューの組み立ては RightPanel._show_load_menu に残す
```

持つ状態:

| 名前 | 中身 |
|---|---|
| `_source_args` / `_tree_args` | 直近の `(names, metrics, loaded)`（現行の `_last_project_*_args` の移設） |
| `_metric_key` | 行の右端に出すプロパティ（既定 `METRIC_PROG`） |
| `_sort_field` / `_sort_ascending` | `"name"` / `"metric"` と向き |
| `_source_expanded` / `_tree_expanded` | フォルダの展開状態（作り直しをまたいで保つ） |
| `_building` | 作り直し中フラグ（`itemChanged` を無視するため） |

公開メソッド: `set_sources(names, metrics, loaded)` / `set_trees(names, metrics, loaded)` /
`set_metric_key(key)` / `metric_key` / `selected()` / `edit_tree_name(tree_id)` /
`refresh()`。

ビューの設定（`__init__`）:

```python
self.setModel(QStandardItemModel(self))
self.setUniformRowHeights(True)        # 行高を一定にして描画を軽くする（§3.3）
self.setRootIsDecorated(False)         # 三角はフォルダ項目のテキストで出す（§1.5）
self.setIndentation(_ITEM_INDENT)      # 子行の字下げは現行と同じ 14px
self.setSelectionMode(QTreeView.SingleSelection)
self.setSelectionBehavior(QTreeView.SelectRows)
self.setEditTriggers(QTreeView.DoubleClicked)   # 個体の名前セルだけ編集可
self.setContextMenuPolicy(Qt.CustomContextMenu)
self.setExpandsOnDoubleClick(False)    # フォルダはシングルクリックで開閉する
self.header().setSectionResizeMode(0, QHeaderView.Stretch)
self.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
self.header().setSectionsClickable(True)
self.header().setSortIndicatorShown(True)
```

作り直し（`refresh()`）の骨格:

```python
self._building = True
scroll = self.verticalScrollBar().value()
sel = self.selected()                      # (kind, ident) | None
model.clear()
model.setHorizontalHeaderLabels(["Name", spec.label])
self._append_folder("Source", "ti-cloud.svg", True,  *self._source_args)
self._append_folder("Tree",   "ti-tree.svg",  False, *self._tree_args)
self._restore(sel, scroll)
self._building = False
```

`_append_folder` は **フォルダ項目をモデルに挿す前に子を全部 `appendRow` する**（§4.8 の 1）。
並び順は `core.panel_metrics.sorted_ids(...)` に任せる（§1.2）。
子の作り方（1 行あたり `QStandardItem` 2 個、`setStyleSheet` は 0 回）:

```python
name_item = QStandardItem(display_name)
name_item.setData(ident, _ROLE_IDENT)
name_item.setData(loaded, _ROLE_LOADED)
name_item.setToolTip(full_name)
name_item.setIcon(self._dot_loaded if loaded else self._dot_unloaded)  # 事前に作った QIcon 2枚
name_item.setEditable(is_tree)                # Source は編集不可
metric_item = QStandardItem(format_metric(self._metric_key, metrics.get(ident, {}).get(...)))
metric_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
metric_item.setEditable(False)
folder_item.appendRow([name_item, metric_item])
```

ドットの `QIcon` は `__init__` で 2 枚だけ作る（10×10 の `QPixmap` に
`QPainter.drawEllipse`、緑 `#4caf50` / グレー `#555`）。

### 4.2 `ui/right_panel.py`

**消すもの**（プロジェクトパネル専用だったもの）:

- `_make_project_row`（モジュール関数）
- `_make_project_column_header`
- `_make_project_body` の中の `QScrollArea` ／ `_FolderHeader` ×2 ／
  `_project_source_items` ／ `_project_source_layout` ／ `_project_tree_items` ／
  `_project_tree_layout` ／ `_project_source_rows` ／ `_project_tree_rows`
- `_toggle_source_folder` / `_toggle_tree_folder`
- `_refresh_project_row_styles` / `_highlighted_project_source_id` /
  `_highlighted_project_tree_id`（選択はビューが持つ）
- `_sorted_ids`（`core/panel_metrics.py` へ移す、§4.5）
- `_last_project_source_args` / `_last_project_tree_args` / `_sort_field` /
  `_sort_ascending`（`ProjectTreeView` へ移す）
- `_update_project_header_labels` と `_on_name_header_clicked` /
  `_on_metric_header_clicked`（ヘッダーはビューが持つ）

**残すもの**: `_GroupHeader` / `_FolderHeader`（ロード済みが使う）/ `_show_load_menu` /
`_make_metric_button` / `_show_metric_menu` / `_set_folder_expanded` /
`_column_header_margins` / `_ITEM_INDENT` / `_CONTENT_MARGIN` / ロード済みパネル一式。

**書き換えるもの**:

```python
def _make_project_body(self) -> QWidget:
    self._project_view = ProjectTreeView()
    self._project_view.sig_source_load_requested.connect(self.sig_source_load_requested)
    ...                                      # 5 本そのまま中継する
    self._project_view.sig_context_menu_requested.connect(self._on_project_context_menu)
    return self._project_view

def update_project_sources(self, source_names, metrics, source_loaded):
    self._project_view.set_sources(source_names, metrics, source_loaded)

def update_project_trees(self, tree_names, metrics, tree_loaded):
    self._project_view.set_trees(tree_names, metrics, tree_loaded)

def _on_project_metric_picked(self, key):
    if key == self._project_metric_key:
        return
    self._project_metric_key = key
    self._project_view.set_metric_key(key)
```

`_on_project_context_menu` は現行の `_on_project_row_context_menu` から
ハイライトの差し替え（ビューがやる）を抜いたもので、`_show_load_menu` の呼び方は変えない。
「名前を変更」は `lambda: self._project_view.edit_tree_name(tid)` にする。

**`Path(name).stem` の扱いに注意**: 現行の `update_project_sources` は
表示名を `Path(name).stem`（拡張子を落とす）にしてからソートしている。
`ProjectTreeView.set_sources` でも**同じ位置で同じ変換をする**こと（`.las` を含めて
ソートすると順序が変わる）。

### 4.3 QSS（`ui/project_tree.py` の中で `ProjectTreeView` 自身に当てる）

`main.py` の全体QSS（`QMainWindow, QWidget {...}`）は触らない。

```css
QTreeView { background-color: #1e1e1e; border: none; outline: none; }
QTreeView::item { padding: 1px 0; }
QTreeView::item:selected { background-color: #2d3d2d; color: #ddd; }
QTreeView::item:selected:!active { background-color: #2d3d2d; color: #ddd; }
QHeaderView::section { background-color: #1e1e1e; color: #ccc; border: none;
                        border-bottom: 1px solid #444; padding: 2px 4px; }
```

`:!active`（フォーカスが他所にあるとき）を必ず書くこと ―― 書かないと、右クリックメニューを
開いた瞬間に選択色が OS 既定の灰色に変わる。

### 4.4 `ui/widgets.py`

- `_load_status_dot` を**削除**（`_make_project_row` 専用だった）
- `_stretch_name_label` は `_make_list_row` が使うので**残す**
- 冒頭の関数一覧から `_load_status_dot` の行を削る

### 4.5 `core/panel_metrics.py`

`RightPanel._sorted_ids` を `sorted_ids` としてここへ移す。**中身は 1 文字も変えない**
（docstring の参照先だけ直す）。Qt を import しない純関数なので方針どおり。
`ui/right_panel.py`（ロード済み 2 箇所）と `ui/project_tree.py` の両方から使う
――`right_panel` → `project_tree` の import 方向しかないので、共有はここに置くしかない。

### 4.6 ゴミ回収を開く処理から外す（フェーズ2）

**`core/project_store.py`**:

- `collect_garbage` の 3 つのディレクトリ走査を `os.scandir` に置き換える（§3.4）。
  `with os.scandir(...) as it:` で必ず閉じること（Windows でハンドルが残るため）。
  **削除の条件・順序・戻り値（孤児の sid の昇順リスト）は変えない**

**`core/tree_store.py`**:

- `TreeStore.open(cls, folder, rev=None, defer_gc: bool = False)` を足す。
  `defer_gc=True` のときは `store._collect_garbage(...)` を呼ばず、
  `orphan_raw_source_ids` は `[]` のままにする
- `TreeStore.collect_garbage_now()` を足す。
  `self._collect_garbage(self._load_parent_catalog())` を呼び、
  `self.orphan_raw_source_ids` を返す。**2 回呼ばれても安全**であること
  （すでに消えているものを消そうとするだけ）
- 保存・インポート・改名の経路（564 / 999 / 1021 / 1100 行付近）は**変えない**

**`main.py`**:

- `_open_project` で `TreeStore.open(folder, rev, defer_gc=True)` を使う
- ステータス行を出した**後**に `QTimer.singleShot(0, lambda s=store: self._run_deferred_gc(s))`
- `_run_deferred_gc(store)`: `self.store is not store` なら**何もしない**
  （閉じた / 開き直した後にタイマーが来た場合）。走らせて孤児があれば
  `self.panel.set_status(現在の文面 + self._orphan_raw_note())` で追記する
- `_open_with_prev_generation` / `_regenerate_pointer` からの呼び直しも同じ経路を通る
  （どちらも `_open_project` を呼ぶだけなので追加の変更は要らない）

**`QTimer.singleShot(0, ...)` で十分な理由**: `_open_project` から戻った時点では
まだ 1 度もイベントループに戻っていないので、0ms のタイマーは
**パネルの描画が終わってから**発火する。スレッドは使わない
（ゴミ回収はファイルを消すので、保存処理と同じ GUI スレッドに置いたままにする）。

### 4.7 実装上の落とし穴

1. **`QStandardItem` はモデルに挿してから `appendRow` すると 1 行ごとにシグナルが飛ぶ。**
   フォルダ項目を作り、子を全部足してから `model.invisibleRootItem().appendRow([folder, count])`
   の順にすること。逆にすると §3.3 の 7ms は出ない
2. **`model.clear()` はヘッダーのラベルも消す。** `clear()` のたびに
   `setHorizontalHeaderLabels` を呼び直すこと
3. **`itemChanged` は作り直し中にも飛ぶ。** `_building` が True の間は即 `return` する。
   これを忘れると、パネルを作り直すたびに全個体ぶんの `sig_tree_renamed` が飛び、
   `main.py` が保存を走らせる
4. **改名の確定で `sig_tree_renamed` を出したあと、`main.py` が `_refresh_tree_panel` を
   呼んで作り直す。** その `refresh()` が `itemChanged` の処理中に走らないよう、
   シグナルの発火は `QTimer.singleShot(0, ...)` でイベントループに戻してから行う
5. **`ResizeToContents` の列は中身が変わるたびに全行を測りにいく。**
   列 1 に付けてよいのは、モデルを作り終えてからである（`refresh()` の末尾で
   `resizeColumnToContents(1)` を 1 回呼ぶほうが確実）
6. **`selected()` の復元はモデルを作り直した後**に `setCurrentIndex` する。
   復元対象が消えている（アンロードで並びが変わった等）ときは選択なしにする
7. **スクロール位置の復元は `setValue` の前にレイアウトを確定させる**
   （`_scroll_row_to_top` が `adjustSize()` で踏んだのと同じ罠、
   `docs/identify_scroll_plan.md` §3.2）。`QTreeView` では
   `self.updateGeometries()` を呼んでから `setValue`
8. **フォルダ行のクリックでの開閉は `clicked` で拾う。** `setExpandsOnDoubleClick(False)` に
   しているので、ダブルクリックは個体の改名だけに効く
9. **`_ITEM_INDENT` はビューの `indentation` に移るが、`_CONTENT_MARGIN` と
   `_column_header_margins` はロード済みパネルが使い続ける。** 消さないこと

### 4.8 ファイル冒頭のコメント（このリポジトリの慣習）

- `ui/project_tree.py` に冒頭コメント（役割・図・関数一覧）を必ず書く
- `ui/right_panel.py` の冒頭図と関数一覧から、消したメソッドを削り、
  プロジェクトパネルが `ProjectTreeView` になったことを図に反映する
- `ui/widgets.py` の関数一覧から `_load_status_dot` を削る
- `core/panel_metrics.py` の関数一覧に `sorted_ids` を足す
- `core/tree_store.py` の関数一覧に `collect_garbage_now` を足し、`open` の説明に
  `defer_gc` を書く

### 4.9 ドキュメント

- `CLAUDE.md` の `right_panel.py` の節（139 行目付近）の「プロジェクト」グループの説明を、
  `QScrollArea` ＋行ウィジェット → `ProjectTreeView`（`QTreeView` ＋
  `QStandardItemModel`）に書き換える。`ui/project_tree.py` の項目を足す
- `README.md` のディレクトリ構造に `ui/project_tree.py` を足す。
  167 行目付近の「次回開いたときのゴミ回収で片付く」を、遅延実行になった旨に直す
- `docs/data_structure_v3.md` §5.4 の「保存の最後と、プロジェクトを開いた直後に実行する」と
  §6.1 手順 5 を、**「開いたときは、パネルを描いた後に実行する」**に直す。
  §6.2（検証）は変えない
- 本計画書（`docs/project_panel_treeview_plan.md`）は残す

### 4.10 テスト

`tests/` は core のみをユニットテストする方針なので、**GUI のテストは追加しない**。

`tests/test_panel_metrics.py` に `sorted_ids` のテストを足す（いまこの規則にテストが無い）:

1. `sort_field="name"` 昇順・降順
2. `sort_field="metric"` で全行に値がある場合
3. `sort_field="metric"` で**全行が値なし**→ 名前順のまま向きだけ従う
4. `sort_field="metric"` で値あり・なしが混ざる → **値なしは昇順でも降順でも末尾**、
   その中は名前順
5. 空の辞書で落ちない

`tests/test_tree_store.py` にゴミ回収の遅延を 2 件:

6. `TreeStore.open(folder, defer_gc=True)` は**何も削除せず**、
   `orphan_raw_source_ids` が `[]` である
7. そのあと `collect_garbage_now()` を呼ぶと、参照されない版が消え、
   `raw/` の孤児が返る。**2 回呼んでも落ちない**

既存のテストで「開いた直後にゴミが消えている」ことに依存しているものがあれば
（`tests/test_tree_store.py` 361 / 387 行付近）、`defer_gc` を使わない既定の呼び方
（`TreeStore.open(folder)`）のままにして**テストを書き換えないこと**。
`defer_gc` の既定値が `False` なのはこのためである。

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| 構築中だけ親を `setVisible(False)` で挟む（対策1） | 2202 行で 1.7 秒。行数に比例して増え続ける。`QTreeView` なら 7ms（§1.1） |
| 行内の `setStyleSheet` を全廃する（対策2） | 上と同じ。合わせても 0.67 秒で、2 桁の差が残る |
| `setUpdatesEnabled(False)` で囲む | **効かない**（6644ms）。描画を止めるだけでレイアウト計算は止まらない（§3.2） |
| `setWidgetResizable(False)` にする | 2629ms。名前ラベルが伸縮しなくなり、パネル幅に追従しなくなる |
| 行ウィジェットのまま仮想スクロール（見えている行だけ作る）を自作する | `QTreeView` が既にやっていることを自前で書くことになる。スクロール・キー操作・選択・編集を全部自分で持つ |
| `QListView` を 2 つ（Source / Tree）並べる | フォルダの折り畳み・件数・共通の列ヘッダーを自分で組むことになり、いまの `QScrollArea` の構造がそのまま残る。`QTreeView` 1 つなら全部ビューの機能で済む |
| `QTreeWidget` を使う | `QTreeWidgetItem` は `QStandardItem` とほぼ同じコストだが、モデルを差し替える将来（§8 の仮想モデル）への移行がしづらい。`QTreeView` ＋ `QStandardItemModel` にしておけば、モデルだけ `QAbstractItemModel` に替えられる |
| 自前の `QAbstractItemModel` を最初から書く | 2202 行で 7ms なら `QStandardItemModel` で足りる。行数がもう 1 桁増えたら考える（§8） |
| `QSortFilterProxyModel` に並べ替えさせる | 並び順の規則 2 つが `lessThan` では表せず、同じ規則が 2 箇所になる（§1.2） |
| `view.setSortingEnabled(True)` にする | 上と同じ。加えてモデルを作り直すたびに勝手に並べ替えが走る |
| 表示プロパティ（`⇅`）もビューのヘッダーの右クリックメニューへ移す | `⇅` はグループ見出しにあるという `docs/panel_metric_column_plan.md` の決定を覆す。今回の変更とは無関係 |
| 選択を `QTreeView` の標準に載せず、背景ロールで自前描画する | 右クリックだけがハイライトするという現行の挙動は保てるが、分岐が増え、キー操作も死ぬ。左クリック選択は害が無い（§1.3） |
| `setRootIsDecorated(True)`（標準の三角）を使う | フォルダ行の `#333` の帯が左端 14px だけ欠ける（§1.5） |
| ロード済みパネルも同時に `QTreeView` 化する | 行に eye/lock/色見本があり `QStyledItemDelegate` が要る。行数はロード済みのぶんだけで、効果が小さい（§8） |
| ゴミ回収をワーカースレッドで走らせる | ファイルを消す処理を、保存と別のスレッドに置くことになる。0ms タイマーで描画の後ろへ回せば目的は足りる（§4.6） |
| ゴミ回収を開くときに一切やらない（保存時だけにする） | 「1 つ前の世代で開く」で切り戻した直後に、新しい世代のデータが次の保存まで残り続ける。遅延なら同じ回で片付く |
| `check_refs` も遅延させる | 開けるかどうかの判定（不変条件12、§6.2）なので後回しにできない（§1.4） |
| `check_refs` を `os.scandir` でまとめ読みに書き換える | ソース 1 件につき別々の 2 ディレクトリを見るので、走査回数は減らない。`Path.exists` → `os.path.exists` の置き換えだけなら §8 で |

---

## 6. 意図的な妥協

- **左クリックでも行が選択される**（現行は右クリックのみ）。キーボードの上下でも動く（§1.3）
- **行の間の 2px の隙間が無くなる。** いまは `QVBoxLayout` の `setSpacing(2)` で
  行が離れているが、`QTreeView` の行は詰まって並ぶ。QSS の `padding` で近づけるが完全同一にはしない
- **名前が長いとき、末尾が切れるのではなく `…` で省略される**（`QTreeView` の既定）。
  フル名はツールチップで出るのは現行と同じ
- **値の列が右寄せになり、桁が揃う。** いまは名前の直後に置かれるだけで揃っていない
- **フォルダ行のアイコンと三角の順が入れ替わる**（現行 `[▾][icon][Source]` →
  新 `[icon][▾ Source]`）。`DecorationRole` はテキストより前にしか置けないため
- **フォルダの件数の位置が、行の右端から値の列へ移る**（ほぼ同じ位置だが、
  値の列の幅に合わせて動く）
- **ソート矢印が `QHeaderView` の標準インジケータになる**（`▴`/`▾` の文字ではなくなる）
- **列ヘッダーが `QHeaderView` になるので、ユーザーが列幅をドラッグできる**ようになる。
  名前列は `Stretch` なので実質は値の列との境界だけが動く
- **スクロールバーは必要なときだけ出る**（現行は桁合わせのため常時表示だった）。
  ヘッダーがビューの中にあるので桁ズレは起きない
- **`raw/` の孤児の注意は、開いた直後ではなくゴミ回収が終わってからステータス行に足される**（§1.4）
- **ゴミ回収そのものは速くならない**（`os.scandir` で走査が半分になるだけ）。
  待ち時間が描画の後ろへ移る

---

## 7. 手動確認

行数の多いプロジェクト（`Desktop/mist_tky_1`、ソース 2202）と、小さいプロジェクトの両方で。

1. プロジェクトを開く → **行が出るまでが体感で一瞬**になる。
   開く前後でステータス行の文面が現行と同じ（`N ソース / M 個体（未ロード）`）
2. `raw/` に孤児があるプロジェクトを開く → ステータス行に少し遅れて
   「`raw/` に目録が参照しないソース ... が残っています」が**追記**される
3. Source / Tree のフォルダ行をクリック → 開閉する。件数が右端に出ている
4. 折り畳んだ状態でソースを 1 つロード → **折り畳んだまま**で、ドットが緑になる
5. 行を 1 つロード → **待ちが無い**。ロード済みパネルに現れる
6. 行を左クリック → 選択される。上下キーで移動できる
7. 行を右クリック → その行が選択され、現行と同じメニューが出る
   （Source は 2 項目、Tree は 2 項目＋区切り＋「名前を変更」＋区切り＋「未分類に戻す」）
8. メニューをキャンセル → 選択は残る
9. 個体行をダブルクリック → その場で編集できる。Enter で確定、ESC で取り消し。
   フォーカスを外しても確定する
10. 右クリック →「名前を変更」でも同じ編集が始まる
11. **Source 行はダブルクリックしても編集できない**
12. 改名した直後、選択が改名した行に残っている
13. 列ヘッダーの `Name` をクリック → 名前順で反転。ソートインジケータが向きを表す
14. 値の列のヘッダーをクリック → その値で並ぶ。**`Prog.` のとき Tree フォルダは名前順のまま**
15. `⇅` で `点数` に変える → 列名が変わり、Source も Tree も値が出る。
    `metric` ソート中なら並びもその場で変わる
16. `⇅` で `未分類点数` → Tree は空欄
17. C2C 計算後、ロード済みパネルの `⇅` に「距離」が出る（**ロード済み側は現行のまま**）
18. 値の列で並べた状態でソースをロード → 並びと選択とスクロール位置が保たれる
19. スクロールを下のほうに置いたまま個体を作る → **スクロール位置が保たれる**
    （現行は上端へ飛んでいた）
20. Identify でロード済みパネルの行が上端に送られる動作が現行どおり（**ロード済み側**）
21. パネルを最小幅（180px）まで狭める → 名前が `…` で省略され、横スクロールバーは出ない
22. プロジェクトを閉じる → プロジェクトパネルが空になり、`Advance` と `⇅` がグレーになる
23. プロジェクトを開き直す → 選んでいた表示プロパティとソートが保たれる
24. 「1 つ前の世代で開く」の復旧ダイアログ経由で開く → 同じように描かれ、
    ゴミ回収も（遅れて）走って新しい世代のデータが消える
25. 保存 → ゴミ回収が従来どおり保存の最後に走る（遅延させたのは**開くとき**だけ）
26. `pytest tests/ -q` が既存ぶんも含めて通る
27. `QT_QPA_PLATFORM=offscreen` で、2202 行の `update_project_sources` が
    **50ms 未満**で返ることを測って報告する

---

## 8. 将来の余地（今回はやらない）

- ロード済みパネルも `QTreeView` 化する（eye/lock/色見本を `QStyledItemDelegate` で描く）。
  そこまでやれば `_make_list_row` / `_apply_row_highlight` / `_scroll_row_to_top` /
  `_column_header_margins` / `_FolderHeader` が全部消え、`ui/right_panel.py` は
  見出しとシグナルの中継だけになる
  → `docs/loaded_panel_treeview_plan.md` で実施（delegateではなく独立3列、§1.1）
- モデルを `QStandardItemModel` から自前の `QAbstractItemModel` に替える
  （目録の辞書を直接見る）。行数がもう 1 桁増えたら
- 行を全部作り直すのをやめ、**変わった行だけ `setData` する**。
  ロード 1 件で 7ms すら払わなくなるが、並び替えとの兼ね合いが要る
- `check_refs` を `os.path.exists` に置き換える（§3.4 で 3 倍差）。
  こちらは開く経路の同期処理なので、Windows 実機で測ってから決める
- `main.py` の全体QSS `QMainWindow, QWidget { ... }` をクラス指定に絞る
  （`claude/panel_row_highlight_perf.md` の持ち越し）
- プロジェクトパネルに絞り込み（インクリメンタルサーチ）を足す。
  `QSortFilterProxyModel` はここでこそ効く
- 開く処理に進捗ダイアログ（`_show_busy`）を足す。
  本計画の後でもまだ待つようなら

---

## 9. 実装プロンプト

### フェーズ 1（プロジェクトパネルの QTreeView 化）

> `dev_20260904` の作業ツリーで、`docs/project_panel_treeview_plan.md` に沿って
> プロジェクトパネルを `QTreeView` ＋ `QStandardItemModel` に置き換えてください。
>
> 1. `core/panel_metrics.py` に `RightPanel._sorted_ids` を `sorted_ids` として移す（§4.5）。
>    **中身は 1 文字も変えないこと**（docstring の参照先だけ直す）。
>    `ui/right_panel.py` のロード済み側 2 箇所の呼び出しをこれに向ける。
> 2. `ui/project_tree.py` を新規作成し、`ProjectTreeView(QTreeView)` を書く（§4.1）。
>    - モデルは `QStandardItemModel`、2 列（名前 / 値）。**行ごとの `setStyleSheet` を
>      1 回も呼ばないこと** ―― ロード状態のドットは `__init__` で作った `QIcon` 2 枚を
>      `setIcon` する
>    - `setUniformRowHeights(True)` / `setRootIsDecorated(False)` /
>      `setIndentation(_ITEM_INDENT)` / `setExpandsOnDoubleClick(False)` を必ず入れる
>    - フォルダ項目は **モデルに挿す前に子を全部 `appendRow` すること**（§4.7 の 1）。
>      これを守らないと速くならない
>    - 三角 `▾`/`▸` はフォルダ項目のテキストの先頭に置き、`expanded`/`collapsed` で更新する（§1.5）
>    - 並び順は `core.panel_metrics.sorted_ids` に任せる。**`QSortFilterProxyModel` も
>      `setSortingEnabled` も使わないこと**（§1.2）
>    - Source の表示名は現行どおり `Path(name).stem`。**ソートもこの表示名で行うこと**（§4.2）
>    - 作り直しをまたいで、フォルダの展開状態・選択中の行・スクロール位置を保つ（§4.7 の 6・7）
>    - QSS は §4.3 のものを `ProjectTreeView` 自身に当てる。`:!active` を忘れないこと
> 3. `ui/right_panel.py` から §4.2 の「消すもの」を削り、`_make_project_body` を
>    `ProjectTreeView` を返すだけにする。**`update_project_sources` /
>    `update_project_trees` / `set_advance_enabled` / `set_highlight` の
>    シグネチャは変えないこと** ―― `main.py` はこのフェーズで 1 行も変わらない。
>    `_FolderHeader` / `_set_folder_expanded` / `_show_load_menu` /
>    `_column_header_margins` / `_ITEM_INDENT` / `_CONTENT_MARGIN` /
>    ロード済みパネル一式は**残すこと**。
> 4. 右クリックメニューは現行の `_show_load_menu` をそのまま使う。
>    **メニューの項目・順序・出す条件を変えないこと**。「名前を変更」は
>    `ProjectTreeView.edit_tree_name(tid)` を呼ぶ。
> 5. 個体の改名は名前セルの編集で行い、確定時に `sig_tree_renamed` を出す。
>    **作り直し中の `itemChanged` を無視するガード（`_building`）を必ず入れること**
>    （§4.7 の 3。忘れると作り直しのたびに全個体が改名扱いになる）。
>    シグナルは `QTimer.singleShot(0, ...)` でイベントループに戻してから出す（§4.7 の 4）。
> 6. `ui/widgets.py` から `_load_status_dot` を削除する。
>    **`_stretch_name_label` は `_make_list_row` が使うので残すこと。**
> 7. `tests/test_panel_metrics.py` に `sorted_ids` のテストを §4.10 の 1〜5 で足す。
>    **GUI のテストは追加しないこと。**
> 8. 各ファイル冒頭の構成図・関数一覧を更新する（§4.8）。
>    `ui/project_tree.py` には冒頭コメントを必ず書く。
> 9. `CLAUDE.md` の `right_panel.py` の節と `README.md` のディレクトリ構造を更新する（§4.9）。
>    **`docs/data_structure_v3.md` はこのフェーズでは触らないこと**（フェーズ 2 で直す）。
>    `ui/advance_table_dialog.py` / `ui/loaded_table_dialog.py` /
>    `ui/adjacent_load_dialog.py` / `core/object_table.py` と、
>    **ロード済みパネルのコードには一切触らないこと。**
> 10. `pytest tests/ -q` が既存ぶんも含めて通ることと、`QT_QPA_PLATFORM=offscreen` で
>     ソース 2202 件の `update_project_sources` が **50ms 未満**で返ることを
>     計測して報告すること（現行は約 6.4 秒）。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加・削除・改名した
> メソッドを必ず反映すること。コミットはしないこと。

### フェーズ 2（ゴミ回収を開く処理から外す）

> `dev_20260904` の作業ツリーで、`docs/project_panel_treeview_plan.md` §4.6 に沿って
> プロジェクトを開くときのゴミ回収を、パネルを描いた後へ回してください。
> **永続層のフォーマットと、ゴミ回収が何を消すかの規則は一切変えません。**
>
> 1. `core/project_store.py` の `collect_garbage` の 3 つのディレクトリ走査を
>    `Path.iterdir()` ＋ `is_dir()` から `os.scandir()` ＋ `entry.is_dir()` に置き換える。
>    `with os.scandir(...) as it:` で必ず閉じること（Windows でハンドルが残る）。
>    **削除の条件・順序・戻り値（孤児 sid の昇順リスト）を変えないこと。**
> 2. `core/tree_store.py` の `TreeStore.open` に `defer_gc: bool = False` を足す。
>    True のときはゴミ回収を呼ばず、`orphan_raw_source_ids` を `[]` のままにする。
>    **既定は False**（既存のテストと保存経路をそのまま通すため）。
> 3. `TreeStore.collect_garbage_now()` を足す。`_load_parent_catalog()` から親目録を読んで
>    `_collect_garbage` を呼び、`orphan_raw_source_ids` を返す。**2 回呼んでも安全なこと。**
>    保存・インポート・改名の経路（`_collect_garbage` の既存の 4 箇所）は**変えないこと**。
> 4. `main.py` の `_open_project` を `TreeStore.open(folder, rev, defer_gc=True)` にし、
>    ステータス行を出した後に `QTimer.singleShot(0, ...)` でゴミ回収を走らせる。
>    ハンドラは **`self.store` が開いたときの store と同一でなければ何もしないこと**
>    （閉じた後・開き直した後にタイマーが来る）。孤児があればステータス行に
>    `_orphan_raw_note()` を**追記**する。スレッドは使わないこと。
> 5. `tests/test_tree_store.py` に §4.10 の 6・7 を足す。
>    **既存のテストを書き換えないこと** ―― `defer_gc` の既定が False なので通るはず。
>    通らないものがあれば、直す前に理由を報告すること。
> 6. `docs/data_structure_v3.md` の §5.4（「保存の最後と、プロジェクトを開いた直後に実行する」）と
>    §6.1 手順 5 を、開くときはパネル描画の後に回す旨へ直す。**§6.2（検証）は変えないこと。**
>    `README.md` 167 行目付近も直す。`core/tree_store.py` の関数一覧に
>    `collect_garbage_now` を足し、`open` の説明に `defer_gc` を書く。
> 7. `pytest tests/ -q` が通ることと、実プロジェクトを開いて
>    (a) パネルが出た後に遅れてゴミ回収が走ること、
>    (b) 保存時のゴミ回収は従来どおりであること、
>    (c) 「1 つ前の世代で開く」で切り戻した後もゴミ回収が効くこと
>    を確認して報告すること。
>
> コミットはしないこと。
