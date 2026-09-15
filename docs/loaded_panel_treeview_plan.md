# ロード済みパネルのQTreeView化（＋行ハイライトを既定の選択色に戻す）

`docs/project_panel_treeview_plan.md` でプロジェクトパネルを `QTreeView` ＋
`QStandardItemModel` に置き換えた続き。同§8「将来の余地」の 1 番目
（**ロード済みパネルも `QTreeView` 化する**）を実施する。

あわせて、行のハイライトに使っている緑（`#2d3d2d`）をやめ、**両パネルとも Qt（Fusion）の
既定の選択色**に戻す。実測した既定値は `#308cc6`（青、§3.3）。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/` / `raw/`）には一切触らない。**
  `.npy` も開かない。`TreeStore` の公開面も変えない
- **`RightPanel` の公開 API（`update_loaded_sources` / `update_loaded_trees` /
  `set_highlight` / `set_loaded_distance_available` / `set_advance_enabled`）の
  シグネチャは 1 つも変えない。** したがって **`main.py` は 1 行も変わらない**
- **プロジェクトパネル（`ui/project_tree.py`）には、QSS の 2 行（緑の指定）以外
  触らない**
- `ui/advance_table_dialog.py` / `ui/loaded_table_dialog.py` /
  `ui/adjacent_load_dialog.py` / `ui/export_dialog.py` / `core/object_table.py` は
  **触らない**（`ui/widgets.py` から import しているものを消さないこと、§4.5）

フェーズは 2 つに分ける。**フェーズ 1（緑の廃止）は 2 行の変更で、単独で確認できる**。
フェーズ 2（`QTreeView` 化）はその上に載せる。

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 置き換える範囲 | **ロード済みパネルの本体だけ**（共通の列ヘッダー＋Source/Treeの2フォルダ＋行）。グループ見出し（`_GroupHeader`）・`Advance`・`⇅`・「すべてアンロード」はそのまま |
| ビュー | `QTreeView` 1 つ。Source / Tree は**トップレベルの2項目**（フォルダ）、その子が行。プロジェクト側と同じ作り |
| 置き場所 | **`ui/loaded_tree.py`（新規）**。`LoadedTreeView(QTreeView)` が自分のデータ・並び順・表示プロパティ・展開状態・選択・スクロール位置を持つ。`right_panel.py` は見出しとシグナルの中継だけになる |
| 列 | **5列**。0 = lock（固定 `_ITEM_INDENT`＋22px）、1 = eye（固定22px）、2 = 色見本（固定22px）、3 = Name（`Stretch`）、4 = 値（`Interactive`・右寄せ）。**いまの行の並び順（lock/eye/色/名前/値）をそのまま列にする** |
| eye / lock / 色見本 | **独立した3列に `DecorationRole` の `QIcon` を置くだけ**。`QStyledItemDelegate` も `setIndexWidget` も使わない（§1.1） |
| その3列のクリック | `mousePressEvent` で列を見て処理し、**`super()` を呼ばずに返す**（＝選択＝ハイライトを動かさない、§1.2・§3.4の2） |
| 色見本のポップアップ | 既存の `_show_palette_popup` に `anchor_rect` 引数を足し、`viewport()` ＋ `visualRect(index)` を渡す（§4.5） |
| ヘッダーの全表示 eye | 列1のヘッダーに `QIcon` を置き、`sectionClicked` が 1 を返したら `sig_all_visible` を出す（§3.4の3）。列3/列4のクリックはこれまでどおり並べ替え |
| フォルダ行 | `setRootIsDecorated(False)`。`▾`/`▸` はフォルダ項目のテキスト先頭（プロジェクト側と同じ）。**`setFirstColumnSpanned` で全幅に伸ばす**（掛けないと列0の36pxでフォルダ名がクリップされる、§3.4の7） |
| フォルダの件数 | span した行の右端に `QStyledItemDelegate` で右寄せに描く（20行、**フォルダ行だけ**。プロジェクト側と同じ見え方にするため、§1.3） |
| ハイライト | **`QTreeView` の標準選択そのものにする**（`SingleSelection` / `SelectRows`）。左クリック・上下キーで選択が動き、そのまま 3D ビューのハイライト対象になる（§1.2） |
| ハイライトの色 | **指定しない**。Qt（Fusion）の既定 `#308cc6`（§3.3）。`QTreeView::item:selected` の QSS は書かない |
| 選択の解除 | **選択中の行をもう一度クリックすると解除**（現行の名前クリックのトグルと同じ）。Qt は自前では解除しないので `mousePressEvent` で書く（§3.4の5） |
| Source と Tree の排他 | **ビューが1つなので自動的に成立する**（現行は `_highlighted_source_id` / `_tree_id` を手で潰し合っていた） |
| 右クリック | **選択を動かさない**（`docs/unload_plan.md` §3.2。ハイライトが3Dビューと連動するため）。**プロジェクト側と逆なので取り違えないこと**（§3.4の8） |
| 右クリックメニュー | 現行の `RightPanel._show_load_menu` をそのまま使う（**項目・順序・出す条件は変えない**）。`loaded` は常に `True` |
| 個体の改名 | Name セル（Treeの行のみ編集可）のインライン編集。確定は `model.itemChanged`、**作り直し中は `_building` で無視**し、`sig_tree_renamed` は `QTimer.singleShot(0, ...)` で出す（プロジェクト側と同じ、§4.7の5） |
| 並べ替え | 現行と同じ `core.panel_metrics.sorted_ids`。`QSortFilterProxyModel` も `setSortingEnabled` も使わない |
| ソート矢印 | `QHeaderView` の標準インジケータ（`setSortIndicator`）。ヘッダー文字列への `▴`/`▾` 連結はやめる |
| 表示プロパティ（⇅） | **キーと候補（`loaded_metrics`）の持ち主をビューに移す**。`RightPanel` は `view.metric_key` / `view.metric_specs` を読んでメニューを組む（§4.4） |
| Identify のスクロール | `scrollTo(index, QTreeView.PositionAtTop)` 1 行。`_scroll_row_to_top`（30行＋`mapTo`の座標計算）は**削除**。末尾付近でクランプする挙動は現行と同じ（§6） |
| 作り直しで保つもの | 展開状態・選択（＝ハイライト）・**スクロール位置** |
| `main.py` | **1 行も変えない** |
| 削除するもの | `ui/right_panel.py`: `_FolderHeader` / `_set_folder_expanded` / `_make_loaded_body` / `_make_loaded_column_header` / `_column_header_margins` / `_ITEM_INDENT` / `_CONTENT_MARGIN` / `_update_loaded_header_labels` / `_on_loaded_name_header_clicked` / `_on_loaded_metric_header_clicked` / `_rebuild_loaded_rows` / `_toggle_loaded_source_folder` / `_toggle_loaded_tree_folder` / `_on_source_name_clicked` / `_on_tree_name_clicked` / `_refresh_row_styles` / `_apply_row_highlight` / `_scroll_row_to_top`。`ui/widgets.py`: `_make_list_row` / `_InlineEditLabel` / `_ClickableLabel` / `_stretch_name_label` / `_LockToggle` / `_clear_layout`（**消す前に grep で参照0を確認する**、§4.5） |
| テスト | **GUI のテストは追加しない**（`tests/` は core のみの方針）。core 側の変更は無し |

### 1.1 eye / lock / 色見本を「独立した3列＋アイコン」にする理由

`docs/project_panel_treeview_plan.md` §8 は「eye/lock/色見本を `QStyledItemDelegate` で描く」
と書いていたが、**列に分ければ delegate は要らない**。

- 見た目は `DecorationRole` に `QIcon` を置くだけ。アイコンは `__init__` で作って使い回す
  ので、**行ごとの `setStyleSheet` も `QPixmap` の描き直しも 1 回も起きない**
- 当たり判定は `indexAt(pos).column()` で済む。delegate の `editorEvent` で
  `option.rect` からピクセル位置を逆算する必要がない（高DPI で崩れる箇所が消える）
- **列ヘッダーと自動で桁が揃う**。いまは `_column_header_margins`
  （行のマージン＋インデント＋スクロールバー幅を足し戻す関数、
  `docs/loaded_panel_folder_plan.md` §3.3）で手で合わせているが、これが丸ごと要らなくなる
- ヘッダーの「全表示」eye は、列1のヘッダーセクションのアイコン＋`sectionClicked` になる

`setIndexWidget` で現行のウィジェットを載せる案は却下した（§5）。行ごとにウィジェットを
作る現行のコストと `setStyleSheet` がそのまま残り、置き換える意味が半減する
（50行で 61ms、1000行で 2.2 秒、§3.1）。

### 1.2 ハイライトを「選択そのもの」にする理由

ロード済みパネルのハイライトは、**プロジェクトパネルの選択とは意味が違う**。
プロジェクト側は見た目だけだが（`docs/project_panel_treeview_plan.md` §1.3）、
ロード済み側は **3D ビューの強調と Identify に連動する状態**である
（`docs/unload_plan.md` §3.2、`docs/identify_scroll_plan.md`）。

いまは「選択」という概念が無く、名前ラベルのクリック（`_on_source_name_clicked`）が
`_highlighted_source_id` を直接書き換え、`_apply_row_highlight` が行の背景を塗っていた。
`QTreeView` に載せると:

- **Source と Tree の排他が構造で保証される**。1 つのビューの `SingleSelection` なので、
  `_highlighted_source_id = None` を手で入れて回る必要がない
- 上下キーでハイライトを動かせる（現行はマウスだけ）
- `set_highlight`（Identify から）は `setCurrentIndex` ＋ `scrollTo` の 2 行になる
- 塗るコードが消える。`_apply_row_highlight` は `claude/panel_row_highlight_perf.md` で
  一度直した箇所だが、**そもそも要らなくなる**

そのかわり、**選択を動かしてはいけない経路**が 3 つできる。いずれも取りこぼすと
3D ビューが勝手に動くので、実装時にいちばん気をつける場所である（§4.7の6〜8）:

1. eye / lock / 色見本のクリック（列0〜2）
2. 右クリック（`docs/unload_plan.md` §3.2。**プロジェクト側は選択する**、逆である）
3. `set_highlight` とモデルの作り直しによる選択の復元（`sig_*_highlighted` を
   出し返すと `main._on_*_highlighted` が `_identify_active = False` にして
   `_redraw()` する）

### 1.3 フォルダ行に `setFirstColumnSpanned` と件数用の delegate が要る理由

列0は lock の列（36px 固定）なので、フォルダ項目のテキスト（`▾ Source`）を
そのまま置くと **36px でクリップされる**（§3.4の7 で実測）。
`setFirstColumnSpanned` を掛けると列0の項目が行の全幅に描かれ、いまの `_FolderHeader`
（左端から三角→アイコン→ラベル）と同じ見え方になる。

ただし span すると「右端の列に件数」が置けなくなる（列1〜4が描かれない）。
プロジェクトパネルは件数を列1に右寄せで出しているので、見え方を揃えるために
**フォルダ項目にだけ効く 20 行の `QStyledItemDelegate`** を書き、
`super().paint()` の後に `option.rect` の右端へ件数を描く。§3.4の9 で動作を確認済み。

（フォルダのテキストに `▾ Source 3` と混ぜる案は §6 に妥協案として残す。
delegate を書きたくない場合はそれでもよいが、プロジェクト側と見え方が変わる。）

### 1.4 緑（`#2d3d2d`）をやめて既定色に戻す理由

- ハイライトを `QTreeView` の選択に載せるので、**「選択の色」を自前で決める必要が無い**
- Fusion の既定ハイライトは `#308cc6`、`Active` と `Inactive` が**同じ値**である
  （§3.3 で実測）。つまり `docs/project_panel_treeview_plan.md` §4.3 で入れた
  `:!active` の対策行も要らない ―― パネルからフォーカスが外れても色は変わらない
- プロジェクト／ロード済みで選択の見え方が揃う

**両パネルとも**既定に戻す。`ui/project_tree.py` の QSS から `::item:selected` の
2 行を消すだけで、他は触らない（フェーズ 1）。

### 1.5 `ProjectTreeView` と共通の基底クラスを作らない

似ているのは「フォルダ項目を組んでから根に挿す」「作り直しで展開・選択・スクロールを保つ」の
2 点で、行にすると 40 行ほどである。一方で違うのは、列の数と役割、選択の意味（見た目だけ /
3D 連動）、右クリックが選択するかどうか、トグル列の有無、span と delegate の有無、
ドット（プロジェクト側だけ。ロード済みは全部ロード済みなので不要）。
**基底に載るのは 40 行で、載らない差分のほうが多い**ので、`ui/loaded_tree.py` は
独立したファイルとして書く。共有したいロジック（`sorted_ids` / `format_metric` /
`metric_spec`）は既に `core/panel_metrics.py` にある。

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 ロード済みパネルの組み立て

`RightPanel._make_loaded_group` → `_make_loaded_body`（`ui/right_panel.py` 633〜678）:

```
QWidget
 ├ _make_loaded_column_header(...)   ← 列ヘッダー1本（枠・eye・枠・Name・値）
 ├ _make_separator()
 └ QScrollArea (setWidgetResizable(True), ScrollBarAlwaysOn)
     └ inner (QVBoxLayout, margin=_CONTENT_MARGIN)
         ├ _FolderHeader("Source", "ti-cloud.svg")
         ├ _loaded_source_items  (QWidget + QVBoxLayout)   ← 行はここ
         ├ _FolderHeader("Tree", "ti-tree.svg")
         ├ _loaded_tree_items    (QWidget + QVBoxLayout)
         └ addStretch()
```

列ヘッダーはスクロール領域の**外**にあるので、行と桁を合わせるために
`_column_header_margins(row_margin, scrollbar_width)` で
「コンテナのマージン＋行のインデント＋スクロールバー幅」を足し戻している
（`docs/loaded_panel_folder_plan.md` §3.3）。

### 2.2 行の中身

`_make_list_row`（`ui/widgets.py` 326）が 1 行につき作るもの:

| | Source 行 | Tree 行 |
|---|---|---|
| 入れ物 | `_ClickableRow` ＋ `QHBoxLayout` | 同じ |
| lock | `_LockToggle`（`QPushButton`、`setStyleSheet`） | 同じ |
| eye | `_EyeToggle`（`QPushButton`、`setStyleSheet`） | 同じ |
| 色見本 | `_ColorSwatch`（`QLabel`、`setStyleSheet`） | 同じ |
| 名前 | `_ClickableLabel` | **`_InlineEditLabel`**（`QWidget`＋`QLabel`＋`QLineEdit`） |
| 値 | `QLabel`（`setStyleSheet`） | 同じ |

Source 行で 6 ウィジェット、Tree 行で 8 ウィジェット。1 行につき `setStyleSheet` が 3〜4 回
走り、その都度 `main.py` の全体QSS（`QMainWindow, QWidget { ... }` ＝全ウィジェットに
当たる規則）との再照合が起きる（`claude/panel_row_highlight_perf.md`）。

### 2.3 誰が行を作り直しているか

`update_loaded_sources` / `update_loaded_trees` は毎回 `_clear_layout` で全行を捨てて
作り直す。呼ばれるのは `main._refresh_source_panel` / `_refresh_tree_panel` からで、
**ロード / アンロード / 個体作成 / 改名 / 未分類に戻す / 表示の全切り替え / C2C 計算**の
たびに走る。並べ替えとプロパティ切替も `_rebuild_loaded_rows` 経由で同じ経路を通る。

### 2.4 ハイライト・右クリック・改名

- ハイライト: `_on_source_name_clicked` / `_on_tree_name_clicked`（トグル）と、
  外から来る `set_highlight`（Identify）。どちらも `_refresh_row_styles` →
  `_apply_row_highlight` で、**状態が変わる行だけ** `setStyleSheet` する
  （`claude/panel_row_highlight_perf.md` で直した）
- 右クリック: `_on_loaded_row_context_menu` → `_show_load_menu(row, pos, True, ...)`。
  **ハイライトは変えない**
- 改名: `_InlineEditLabel` のダブルクリック、または右クリックの「名前を変更」→
  `row.name_label.start_edit()`。確定で `sig_tree_renamed` → `main._on_tree_renamed` →
  `_refresh_tree_panel()`（＝パネルの作り直し）
- Identify のスクロール: `_scroll_row_to_top`。Source/Tree が 1 つのスクロール領域に
  同居するので `mapTo(inner, ...)` で座標を直し、畳んだフォルダは先に開いて
  `adjustSize()` してから `setValue` する（`docs/identify_scroll_plan.md` §3.1・§3.2）

### 2.5 プロジェクトパネルと共有しているもの

- `RightPanel._show_load_menu`（右クリックメニューの組み立て。**両方が使う**）
- `core.panel_metrics.sorted_ids` / `format_metric` / `metric_spec`
- `_GroupHeader`（グループ見出し）、`_make_metric_button` / `_show_metric_menu`
- `sig_tree_renamed` / `sig_tree_unassign_requested` / `sig_source_load_requested` /
  `sig_tree_load_requested` / `sig_adjacent_load_requested` は**両パネルから飛びうる**

### 2.6 `ui/widgets.py` の誰が何を使っているか（削除の可否）

| 部品 | ロード済み以外の使用者 | 置き換え後 |
|---|---|---|
| `_ColorSwatch` | `adjacent_load_dialog.py` / `export_dialog.py` | **残す** |
| `_EyeToggle` | `loaded_table_dialog.py` | **残す** |
| `_ClickableRow` | `right_panel._GroupHeader` | **残す** |
| `_show_palette_popup` | ロード済みパネルのみ | **残す**（引数を1つ足す） |
| `_section_label` | `adjacent_load_dialog.py` / `export_dialog.py` | **残す** |
| `_load_icon` | `_EyeToggle` / `_LockToggle` / 新ビュー | **残す** |
| `_LockToggle` | 無し | **削除** |
| `_make_list_row` | 無し | **削除** |
| `_InlineEditLabel` | 無し | **削除** |
| `_ClickableLabel` | 無し（`_InlineEditLabel` と列ヘッダーのみ） | **削除** |
| `_stretch_name_label` | 無し（`_make_list_row` のみ） | **削除** |
| `_clear_layout` | 無し（ロード済みの2箇所のみ） | **削除** |

---

## 3. 実測した挙動

環境: Linux / `QT_QPA_PLATFORM=offscreen` / PyQt5 5.15.11（Qt 5.15.14）/ Fusion。
Windows 実機の絶対値は違うが、桁と傾向は `docs/project_panel_treeview_plan.md` §10 と
同じ読み方でよい。

### 3.1 構築時間

現行の行構成（`_ClickableRow` ＋ lock ＋ eye ＋ 色見本 ＋ 名前 ＋ 値、
`QScrollArea(setWidgetResizable(True))` の中、全体QSSあり）と、5列の `QTreeView` の比較:

| 行数 | 行ウィジェット（Source行） | 行ウィジェット（Tree行） | **QTreeView 5列** |
|---|---|---|---|
| 50 | 61 ms | 72 ms | **5.1 ms** |
| 200 | 279 ms | 369 ms | **7.6 ms** |
| 500 | 763 ms | 978 ms | **13.9 ms** |
| 1000 | 2193 ms | 2866 ms | **36.6 ms** |

プロジェクトパネルのとき（§3.2 of `project_panel_treeview_plan.md`）と同じく行数の
2 乗に近く増える。原因も同じで、表示状態の親に `addWidget` するたび `QScrollArea` が
ジオメトリの再計算を伝播させるためである。

**ロード済みパネルの行数はメモリに載る数が上限**なので、プロジェクトパネルほど極端な
場面は無い。それでも **50 行で 61ms、200 行で 0.28 秒**は、ロード/アンロードのたび・
個体を 1 つ作るたびに払っている。個体を数百作った状態の作業では効いてくる。

### 3.2 何が無料になるか

置き換えると、行数に比例して払っていた以下がまとめて消える:

- 行ウィジェットの生成（上の表）
- 行ごとの `setStyleSheet` 3〜4 回（全体QSSとの再照合）
- `_apply_row_highlight` の塗り替え
- 列ヘッダーの桁合わせ（`_column_header_margins`）
- `_scroll_row_to_top` の `mapTo` ＋ `adjustSize` ＋ クランプ対策

### 3.3 Fusion の既定ハイライト

```
Highlight (Active)   : #308cc6
Highlight (Inactive) : #308cc6      ← 同じ値。:!active の対策が要らない
HighlightedText      : #ffffff
```

`QTreeView` に `background-color` だけの QSS を当てた状態で選択行を描かせたところ、
**選択行 `#308cc6` / 非選択行 `#1e1e1e`** となった。
つまり `::item:selected` を書かなくても、既定の青で塗られる。

### 3.4 設計の前提として確認したこと

1. **`QTreeView::item:selected` を書かなければ既定の青**（上）
2. **アイコン列のクリックで選択を動かさずに済む**。`mousePressEvent` で
   `indexAt(pos).column()` を見て、対象列なら `super()` を呼ばずに返せばよい
   （選択行は動かず、Name 列のクリックでは従来どおり動いた）
3. **ヘッダーのセクションにアイコンを置ける**。
   `model.setHorizontalHeaderItem(col, item_with_icon)` で表示され、
   クリックで `sectionClicked(col)` が飛ぶ
4. **`scrollTo(index, PositionAtTop)` で行が上端に来る**（`y=0`）。
   末尾付近の行はスクロールバーが下端で丸めるので上端までは来ない
   ―― **現行 `_scroll_row_to_top` と同じ挙動**（`docs/identify_scroll_plan.md` §6）
5. **選択中の行を再クリックしても Qt は選択を解除しない。**
   いまの「名前をもう一度クリックするとハイライトが消える」を残すなら自分で書く
6. **フォルダ項目は `setFlags(Qt.ItemIsEnabled)` で選択されない**
   （クリックしても選択は直前の行に残った）
7. **`setFirstColumnSpanned` を掛けないとフォルダ名が列0（36px）でクリップされる。**
   掛けると全幅に描かれる。span 中の `indexAt` は**行のどこを指しても列0を返す**
8. **`header().minimumSectionSize()` の既定は 36px。**
   先に `setMinimumSectionSize(20)` を呼ばないと、`resizeSection(c, 22)` が
   黙って 36px にされる（20px 台のアイコン列が作れない）
9. **span した行にも delegate の `paint` は効く。**
   `super().paint()` の後に `option.rect` の右端へ件数を描けた
10. アイコンは 14px、列幅 22px で欠けずに描かれた（実測で 13px ぶん描画）

---

## 4. ファイル別の変更

### 4.1 `ui/project_tree.py`（フェーズ 1・2 行だけ）

```diff
 QTreeView { background-color: #1e1e1e; border: none; outline: none; }
 QTreeView::item { padding: 1px 0; }
-QTreeView::item:selected { background-color: #2d3d2d; color: #ddd; }
-QTreeView::item:selected:!active { background-color: #2d3d2d; color: #ddd; }
 QHeaderView::section { background-color: #1e1e1e; color: #ccc; border: none;
```

冒頭コメントの「選択の色」に触れている記述があれば直す。**それ以外は触らない。**

### 4.2 `ui/loaded_tree.py`（新規）

`LoadedTreeView(QTreeView)` 1 クラスで完結させる（`ui/project_tree.py` と同じ作り）。
モジュール定数:

```python
_ITEM_INDENT = 14          # 子行の字下げ（旧 right_panel._ITEM_INDENT と同じ値）
_TOGGLE_COL_WIDTH = 22
COL_LOCK, COL_EYE, COL_SWATCH, COL_NAME, COL_METRIC = range(5)
_TOGGLE_COLS = (COL_LOCK, COL_EYE, COL_SWATCH)

_ROLE_KIND = Qt.UserRole + 1     # "source" / "tree" / "folder"
_ROLE_IDENT = Qt.UserRole + 2
_ROLE_OLD_NAME = Qt.UserRole + 3
_ROLE_LABEL = Qt.UserRole + 4    # フォルダの三角抜きラベル
_ROLE_COUNT = Qt.UserRole + 5    # フォルダの件数（delegate が右端に描く）
```

**シグナル**（現行 `RightPanel` のものと同じ名前・同じ引数。中継するだけにするため）:

```
sig_source_visibility(int, bool)      sig_tree_visibility(int, bool)
sig_source_lock_changed(int, bool)    sig_tree_lock_changed(int, bool)
sig_source_color_changed(int, list)   sig_tree_color_changed(int, list)
sig_source_highlighted(object)        sig_tree_highlighted(object)
sig_all_visible(bool)                 sig_tree_renamed(int, str)
sig_context_menu_requested(object, object, bool, int)   # (viewport, pos, is_source, ident)
```

**公開 API**:

| メソッド | 役割 |
|---|---|
| `set_sources(names, colors, metrics, locked, visible)` | Source 側の描画引数を控えて作り直す |
| `set_trees(names, colors, metrics, locked, visible)` | Tree 側 |
| `set_metric_key(key)` / `metric_key` | ⇅ で選んだプロパティ |
| `set_distance_available(bool)` | C2C の有無で候補を差し替える。無くなったのに「距離」を選んでいたら `METRIC_PROG` に戻す |
| `metric_specs` | いまの ⇅ 候補（`RightPanel` がメニューを組むのに読む） |
| `set_highlight(source_id, tree_id)` | 外（Identify）からの選択。**シグナルは出さない** |
| `edit_tree_name(tree_id)` | 右クリック「名前を変更」 |
| `row_count()` | Source ＋ Tree の行数（`RightPanel` のボタン有効化に使う） |
| `refresh()` | モデルを作り直す（展開・選択・スクロールを保つ） |

**`__init__` で作るもの**（行ごとには作らない）:

- `_load_icon("lock.png", QColor("#eee"))` / `QColor("#444")` の 2 枚
- `_load_icon("eye.png", QColor("#eee"))` / `QColor("#444")` の 2 枚
- `_load_svg_icon("ti-cloud.svg", ...)` / `"ti-tree.svg"`（フォルダのアイコン）
- 色見本の `QIcon` は**色ごとにキャッシュ**（`dict[tuple[int,int,int], QIcon]`）。
  `PALETTE_COLORS` は有限なので初回だけ描く

ビューの設定:

```python
self.setUniformRowHeights(True)
self.setRootIsDecorated(False)
self.setIndentation(_ITEM_INDENT)
self.setIconSize(QSize(14, 14))
self.setTextElideMode(Qt.ElideRight)
self.setSelectionMode(QTreeView.SingleSelection)
self.setSelectionBehavior(QTreeView.SelectRows)
self.setEditTriggers(QTreeView.DoubleClicked)
self.setExpandsOnDoubleClick(False)
self.setContextMenuPolicy(Qt.CustomContextMenu)
self.setItemDelegate(_FolderCountDelegate(self))

header = self.header()
header.setMinimumSectionSize(20)      # ← 既定36pxのままだと22px列が作れない（§3.4の8）
header.setSectionsClickable(True)
header.setSortIndicatorShown(True)
header.setStretchLastSection(False)
header.sectionClicked.connect(self._on_header_clicked)
```

`refresh()` は `ProjectTreeView.refresh` と同じ骨格（`_building` で挟み、
スクロール値と選択を控え、`model.clear()` の後に列の設定をやり直し、
子を全部足したフォルダ項目を根に挿し、**span を掛け直し**、選択を戻し、
`updateGeometries()` の後にスクロールを戻す）。列の設定は毎回:

```python
header.setSectionResizeMode(COL_LOCK, QHeaderView.Fixed)
header.resizeSection(COL_LOCK, _ITEM_INDENT + _TOGGLE_COL_WIDTH)
for c in (COL_EYE, COL_SWATCH):
    header.setSectionResizeMode(c, QHeaderView.Fixed)
    header.resizeSection(c, _TOGGLE_COL_WIDTH)
header.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
header.setSectionResizeMode(COL_METRIC, QHeaderView.Interactive)
```

**列ヘッダー**: `["", "", "", "Name", spec.label]`。列1には全表示 eye の `QIcon` を
`setHorizontalHeaderItem` で載せ、列4に `spec.tooltip` を `ToolTipRole` で付ける。

**`mousePressEvent`**（この順序で判定する）:

```python
index = self.indexAt(event.pos())
1. index が無効 → super()
2. その行がフォルダ（_ROLE_KIND == "folder"）→ 開閉して return
   （span 中は index.column() が常に 0 なので、トグル列の判定より先に見る）
3. index.column() in _TOGGLE_COLS → 対応するトグルを処理して return（選択は動かさない）
4. 既に選択中の行を左クリック → 選択を外し、sig_*_highlighted(None) を出して return
5. それ以外 → super()
```

**選択の中継**: `selectionModel().selectionChanged` で、選択された行の
`(kind, ident)` から `sig_source_highlighted` / `sig_tree_highlighted` を出す。
`_syncing` が True の間は**出さない**（`set_highlight` と `refresh()` の復元）。

`_FolderCountDelegate(QStyledItemDelegate)` は `paint` だけを持つ:
`super().paint(...)` の後、`index.data(_ROLE_COUNT)` が `None` でなければ
`option.rect.adjusted(0, 0, -6, 0)` に `Qt.AlignRight | Qt.AlignVCenter` で
`#888` の件数を描く。

### 4.3 `ui/right_panel.py`

**消す**（§1 の表）。`_make_loaded_body` は `ProjectTreeView` 側と同じ形になる:

```python
def _make_loaded_body(self) -> QWidget:
    self._loaded_view = LoadedTreeView()
    self._loaded_view.sig_source_visibility.connect(self.sig_source_visibility)
    ...（10本を素通し）...
    self._loaded_view.sig_context_menu_requested.connect(self._on_loaded_context_menu)
    return self._loaded_view
```

`_make_loaded_group` は、`body` の中身が
`[_make_loaded_body(), btn_row（すべてアンロード）]` になるだけで、他は変えない。

**残す公開 API（シグネチャ不変）**:

```python
def update_loaded_sources(self, source_names, source_colors, metrics,
                          source_locked, source_visible=None):
    self._loaded_view.set_sources(source_names, source_colors, metrics,
                                  source_locked, source_visible)
    self._update_loaded_buttons_enabled()

def update_loaded_trees(self, tree_names, tree_colors, metrics,
                        tree_locked, tree_visible=None):
    self._loaded_view.set_trees(...)
    self._update_loaded_buttons_enabled()

def set_highlight(self, source_id, tree_id):
    self._loaded_view.set_highlight(source_id, tree_id)

def set_loaded_distance_available(self, available):
    self._loaded_view.set_distance_available(available)
    self._update_loaded_metric_tooltip()
```

`_update_loaded_buttons_enabled` は `self._loaded_view.row_count() > 0` で判定する
（`_loaded_source_rows` / `_loaded_tree_rows` は消える）。
`_loaded_metric_specs()` は `self._loaded_view.metric_specs` を返す。
`_on_loaded_metric_picked(key)` は `self._loaded_view.set_metric_key(key)` ＋
⇅ ボタンのツールチップ更新。

`_on_loaded_context_menu(viewport, pos, is_source, obj_id)`:
中身は現行 `_on_loaded_row_context_menu` とほぼ同じ。違いは
`on_rename` が `lambda tid=obj_id: self._loaded_view.edit_tree_name(tid)` になること
だけ（`row.name_label.start_edit()` をやめる）。

`self._highlighted_source_id` / `self._highlighted_tree_id` は
**ビューの選択が唯一の持ち主**になるので削除する。

### 4.4 表示プロパティ（⇅）の持ち主を移す

いまは `RightPanel._loaded_metric_key` と `_loaded_distance_available` が持ち主で、
`set_loaded_distance_available` が「距離」が消えたときのフォールバックを書いている。
これを**ビューへ移す**。理由は、ラベル（列ヘッダー）と行の値と並べ替えが全部ビュー側に
あるからで、`RightPanel` に残すと 1 つの状態を 2 箇所で持つことになる。

`RightPanel` はメニューを組むときだけ `view.metric_specs` / `view.metric_key` を読む。
**`set_loaded_distance_available` の呼ばれ方（`main.py` が行を作り直す直前に呼ぶ）は
変えない。** 呼ばれた時点でビューが 1 回作り直されることがあるが、直後に
`update_loaded_*` が来るので結果は同じである（数 ms、§3.1）。

### 4.5 `ui/widgets.py`

`_show_palette_popup` に引数を 1 つ足す（**既存の呼び出しは変えない**）:

```python
def _show_palette_popup(anchor, on_pick, current=None, anchor_rect=None):
    ...
    rect = anchor.rect() if anchor_rect is None else anchor_rect
    menu.exec_(anchor.mapToGlobal(rect.bottomLeft()))
```

ビューからは `_show_palette_popup(self.viewport(), on_pick, current=color,
anchor_rect=self.visualRect(index))` と呼ぶ。

**削除**: `_make_list_row` / `_InlineEditLabel` / `_ClickableLabel` /
`_stretch_name_label` / `_LockToggle` / `_clear_layout`。
消す前に必ず確認する:

```
grep -rn -E "_make_list_row|_InlineEditLabel|_ClickableLabel|_stretch_name_label|_LockToggle|_clear_layout" --include=*.py main.py ui core tests
```

`ui/widgets.py` の定義以外に 1 件でも残っていたら、そのファイルを直してから消すこと。
**`_ColorSwatch`（`adjacent_load_dialog` / `export_dialog`）と
`_EyeToggle`（`loaded_table_dialog`）と `_ClickableRow`（`_GroupHeader`）は残す。**

### 4.6 `core/` とテスト

**変更なし。** `sorted_ids` / `format_metric` / `metric_spec` / `loaded_metrics` を
そのまま使う。`tests/` は core のみをユニットテストする方針なので、
**GUI のテストは追加しない**。`pytest tests/ -q` が既存ぶんそのまま通ることだけ確認する。

### 4.7 実装上の落とし穴

1. **`header().setMinimumSectionSize(20)` を最初に呼ぶ。**
   既定は 36px で、`resizeSection(c, 22)` が黙って無視される（§3.4の8）
2. **`model.clear()` は列もヘッダーもリサイズモードも消す。**
   `refresh()` のたびに列の設定とヘッダーのラベル・アイコンをやり直す
3. **`setFirstColumnSpanned` は作り直しのたびに掛け直す。**
   忘れるとフォルダ名が 36px でクリップされる（§3.4の7）
4. **span 中の `indexAt` は必ず列0を返す。**
   `mousePressEvent` では**フォルダ判定をトグル列の判定より先に**行う。
   逆にすると、フォルダ行のどこをクリックしても lock のトグルが走る
5. **`itemChanged` は作り直し中にも飛ぶ。** `_building` が True の間は即 `return`。
   忘れると作り直しのたびに全個体ぶんの `sig_tree_renamed` が飛び、`main.py` が
   保存を走らせる。確定シグナルは `QTimer.singleShot(0, ...)` で出す
   （`main._on_tree_renamed` がその場で `_refresh_tree_panel()` を呼ぶため）
6. **`set_highlight` と `refresh()` の選択復元では `sig_*_highlighted` を出さない。**
   `_syncing` フラグで挟む。出してしまうと `main._on_source_highlighted` が
   `_identify_active = False` にするので、**Identify の直後に Esc が効かなくなる**
7. **右クリックで選択を動かさない。** `_on_context_menu` は `indexAt(pos)` から
   `(is_source, ident)` を読むだけで、`setCurrentIndex` を**呼ばない**
   （`docs/unload_plan.md` §3.2）。**`ui/project_tree.py` は逆に選択するので、
   そちらのコードをコピーしてくるときに落とし穴になる**
8. **eye / lock / 色見本のクリックで `super().mousePressEvent` を呼ばない。**
   呼ぶと選択（＝3Dのハイライト）が動く
9. **選択中の行の再クリックによる解除は自前で書く**（§3.4の5）
10. **色見本の `QIcon` は色ごとにキャッシュする。** 毎行 `QPixmap` を描くと
    §3.1 の数字が出ない
11. **`_load_icon` の戻り値はビューの `__init__` で 4 枚作って使い回す。**
    `_EyeToggle._ICON_VISIBLE` のようなクラス変数を外から触らないこと
12. `resizeColumnToContents(COL_METRIC)` はモデルを作り終えてから 1 回だけ
13. **フォルダ項目は `setFlags(Qt.ItemIsEnabled)`。** 選択されると
    `sig_*_highlighted` の分岐に `None` が紛れる
14. 行の `_ROLE_IDENT` は Source / Tree で**ID 空間が別**。
    `(kind, ident)` の組で扱い、ident 単体で辞書を引かないこと

### 4.8 ファイル冒頭のコメント（このリポジトリの慣習）

- `ui/loaded_tree.py` に冒頭コメント（役割・列の図・クラス/関数一覧・シグナル一覧）を
  必ず書く
- `ui/right_panel.py` の冒頭図と関数一覧から、消したメソッドを削り、
  ロード済みパネルが `LoadedTreeView` になったことを図に反映する。
  「行ウィジェット＋QScrollArea方式のまま（§8に持ち越し）」の記述を書き換える
- `ui/widgets.py` の関数一覧から、消した 6 つを削る。
  `_show_palette_popup` の説明に `anchor_rect` を足す
- `ui/project_tree.py` の冒頭コメントで選択の色に触れている箇所を直す（フェーズ1）

### 4.9 ドキュメント

- `CLAUDE.md`: `right_panel.py` の節の「ロード済み」の説明を `LoadedTreeView` に
  書き換え、`loaded_tree.py` の項目を `project_tree.py` の隣に足す。
  `widgets.py` のヘルパー一覧から消した 6 つを削る。
  `project_tree.py` の項の "standard blue-ish highlight" の記述は、
  **緑をやめて本当に既定の青になった**ので整合する（値を書いているなら直す）
- `README.md`: ディレクトリ構造に `ui/loaded_tree.py` を足す
- `docs/project_panel_treeview_plan.md` §8 の 1 番目（ロード済みも `QTreeView` 化）に
  「→ `docs/loaded_panel_treeview_plan.md` で実施」と 1 行追記する。
  §1 の「選択の色 `#2d3d2d`」の行に「→ 既定色に戻した（本計画フェーズ1）」と追記する
- `docs/loaded_panel_folder_plan.md` / `docs/identify_scroll_plan.md` の冒頭に、
  本計画で本体が `QTreeView` に置き換わった旨の注記を 1 行足す（**中身は書き換えない**。
  経緯の記録として残す）
- 本計画書（`docs/loaded_panel_treeview_plan.md`）は残す

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `setIndexWidget` で `_LockToggle` / `_EyeToggle` / `_ColorSwatch` をそのまま各行に載せる | 移植は最小だが、行ごとにウィジェットを作るコストと `setStyleSheet` がそのまま残る（50行で61ms、1000行で2.2秒、§3.1）。`QTreeView` にする理由の半分が消える。`setUniformRowHeights` との相性も悪く、並べ替えのたびにウィジェットを作り直すことになる |
| `QStyledItemDelegate` で 1 列に lock/eye/色見本をまとめて描く | `docs/project_panel_treeview_plan.md` §8 が想定していた形。列に分ければ描画も当たり判定も Qt が持つので、`option.rect` からのピクセル逆算（高DPIで崩れる）を自分で持つ理由が無い。delegate は**フォルダの件数だけ**に絞る（§1.3） |
| ハイライトを選択とは別に持ち、`BackgroundRole` で塗る | 「選択」と「ハイライト」の 2 概念が残り、`_apply_row_highlight` 相当が形を変えて生き残る。Source/Tree の排他も手で潰し合うまま。既定の青にする今回の指示とも噛み合わない |
| 選択の色を QSS で明示する（`selection-background-color`） | Fusion の既定が `Active`/`Inactive` とも `#308cc6` であることを実測した（§3.3）。書かなくても青く塗られるので、**書かないほうが「既定のまま」という指示に忠実**。将来スタイルを変えたときも自動で追従する |
| `ProjectTreeView` と共通の基底クラスを作る | 共有できるのは 40 行ほどで、列・選択の意味・右クリックの作法・span・delegate が全部違う（§1.5） |
| フォルダ行を span せず、フォルダ名を Name 列（列3）に置く | フォルダ見出しが左端から 80px ほど字下げされて見え、いまの `_FolderHeader`（左端から三角）と別物になる |
| 列の並びを Name 先頭にして span を避ける | 列の論理順＝見た目の順なので、lock/eye/色見本が名前の右に移る。`header().moveSection` で見た目だけ戻しても、ツリーの字下げとフォルダ名は論理列0の位置に描かれるため解決しない（実測） |
| 上下キーでの選択移動では 3D を再描画しない（デバウンスする） | 押しっぱなしのときだけの話で、いまの「クリックで即ハイライト」を複雑にする。§8 の余地に残す |
| ロード済みパネルにもロード状態のドットを置く | ここに出ているものは**全部ロード済み**なので情報量が無い（現行の `_apply_row_highlight` の docstring にも同じ理由が書いてある） |
| `update_loaded_*` の引数を整理する（5 引数を dataclass にまとめる等） | `main.py` が変わる。本計画の「`main.py` は 1 行も変えない」を崩してまで得るものが無い |
| ロード済みパネルにも絞り込み（検索）を足す | 別の機能。§8 |

---

## 6. 意図的な妥協

- **上下キーでの選択移動が 3D の再描画を毎回起こす。**
  `main._on_source_highlighted` は `_redraw()` を呼ぶので、キーを押しっぱなしにすると
  その回数だけ再描画が走る。クリック 1 回ぶんのコストと同じなので許容し、
  必要になったら §8 のデバウンスを入れる
- **`scrollTo(PositionAtTop)` は末尾付近の行を上端まで持って来られない**
  （スクロールバーが下端で丸める）。現行 `_scroll_row_to_top` と同じ挙動なので、
  Identify の見え方は変わらない（`docs/identify_scroll_plan.md` §6）
- **フォルダの件数を delegate で描くことにした**（§1.3）。
  delegate を書きたくないなら、フォルダのテキストを `▾ Source  3` にする手もあるが、
  プロジェクトパネルと見え方が揃わなくなる
- **ヘッダーの「全表示」eye は、行の eye を個別に消しても ON のまま**。
  これは現行と同じ挙動で、今回は直さない
  （`docs/loaded_advance_table_plan.md` の持ち越しと同じ）
- **列の幅（Name / 値）はセッション中だけ保持され、再起動で既定に戻る。**
  プロジェクトパネルと同じ
- **ロード済みパネルの行数は多くても数百**なので、§3.1 の 1000 行の数字は上限の目安で
  あって、実際に払っているのは 50〜200 行ぶん（61〜280ms）である。
  それでも払う必要は無い

---

## 7. 手動確認

**フェーズ 1（緑の廃止）**

1. プロジェクトパネルの行を左クリック → 選択が**青**（既定）で塗られる
2. パネルからフォルダビューへフォーカスを移す → **選択の色が変わらない**（§3.3）
3. 緑（`#2d3d2d`）がどこにも残っていない（`grep -rn 2d3d2d --include=*.py`）

**フェーズ 2（ロード済みパネルの `QTreeView` 化）**

4. ソースを数件ロード → ロード済みパネルに Source フォルダと行が出る。
   lock / eye / 色見本 / 名前 / 値の**並びと桁がこれまでと同じ**
5. Source / Tree のフォルダ行をクリック → 開閉する。**件数が右端に出ている**
6. 行の eye をクリック → 3D で消える／出る。**選択（青）は動かない**
7. 行の lock をクリック → ロックが切り替わる。**選択は動かない**
8. 色見本をクリック → パレットが**その色見本の真下**に出る。選んだ色が反映される。
   **選択は動かない**
9. 行の名前をクリック → 行が青く選択され、3D でその個体が強調される
10. **同じ行をもう一度クリック → 選択が外れ、3D の強調も消える**
11. Source の行を選んでから Tree の行を選ぶ → **Source 側の選択が外れる**（排他）
12. 上下キーで選択を動かす → 3D の強調が追従する
13. 行を右クリック → **選択は動かないまま**、現行と同じメニューが出る
    （Source は 2 項目、Tree は 2 項目＋区切り＋「名前を変更」＋区切り＋「未分類に戻す」）
14. 個体行をダブルクリック → その場で編集できる。Enter で確定、ESC で取り消し、
    フォーカスを外しても確定する。**Source 行は編集できない**
15. 右クリック →「名前を変更」でも同じ編集が始まる
16. 同名の個体名に変更 → 現行どおり警告が出て、名前が元に戻る
17. 改名の直後、選択（＝ハイライト）が改名した行に残っている
18. 列ヘッダーの `Name` をクリック → 名前順で反転。ソートインジケータが向きを表す
19. 値の列のヘッダーをクリック → その値で並ぶ。
    **`Prog.` のとき Tree フォルダは名前順のまま**（`sorted_ids` の規則）
20. **ヘッダーの eye（列1）をクリック → 全ソース・全個体がまとめて消える／出る**
21. `⇅` で `点数` に変える → 列名が変わり、Source も Tree も値が出る
22. C2C を計算 → `⇅` に「距離」が増える。選んで並べ替えると、
    **値の無い行（0点プール）が昇順・降順どちらでも末尾**に来る
23. C2C の結果が無くなる操作をする → 「距離」が候補から消え、`Prog.` に戻る
24. Identify で 3D の点をクリック → 該当行が**上端まで送られ、青く選択される**。
    畳んだフォルダの中なら先に開く
25. そのまま Esc → 選択と 3D の強調が消える（`_identify_active` の経路が壊れていない）
26. 個体を 1 つ作る → **待ちが無い**。スクロール位置・展開状態・選択が保たれる
27. ソースを 1 つアンロード → その行が消える。他の行の選択は保たれる
28. 選択中の行をアンロード → 選択が消えるだけで、**`sig_*_highlighted` は飛ばない**
    （3D の状態が勝手に変わらない）
29. 「すべてアンロード」→ パネルが空になり、`Advance` と `⇅` がグレーになる
30. パネルを最小幅（180px）まで狭める → 名前が `…` で省略され、
    横スクロールバーは出ない。lock/eye/色見本は欠けない
31. グループ見出しの `▾` で「ロード済み」を畳む／開く → 現行どおり
32. `pytest tests/ -q` が既存ぶんも含めて通る
33. `QT_QPA_PLATFORM=offscreen` で、**200 件の `update_loaded_sources` が
    20ms 未満**で返ることを測って報告する（現行は約 280ms、§3.1）

---

## 8. 将来の余地（今回はやらない）

- `ProjectTreeView` / `LoadedTreeView` の共通部分（フォルダ項目の組み立て・
  作り直しで状態を保つ処理）を、両方が育ってから改めて括り出す
- モデルを `QStandardItemModel` から自前の `QAbstractItemModel` にする
- 行を全部作り直すのをやめ、**変わった行だけ `setData` する**
  （ロード 1 件で数 ms すら払わなくなる）
- 上下キーの押しっぱなしで 3D の再描画をデバウンスする
- 両パネルに絞り込み（インクリメンタルサーチ）を足す。
  `QSortFilterProxyModel` はここでこそ効く
- 列幅と並べ替えの状態をセッションをまたいで保存する
- `main.py` の全体QSS `QMainWindow, QWidget { ... }` をクラス指定に絞る
  （`claude/panel_row_highlight_perf.md` の持ち越し。両パネルから行ウィジェットが
  消えたので、効く相手はだいぶ減っている）
- ヘッダーの「全表示」eye を、行の eye の状態と同期させる

---

## 9. 実装プロンプト

### フェーズ 1（行ハイライトを既定の選択色に戻す）

> `dev_20260904` の作業ツリーで、`docs/loaded_panel_treeview_plan.md` §4.1 に沿って、
> パネルの行ハイライトの緑（`#2d3d2d`）をやめ、Qt の既定の選択色に戻してください。
>
> 1. `ui/project_tree.py` の `_QSS` から `QTreeView::item:selected` と
>    `QTreeView::item:selected:!active` の 2 行を削除する。
>    **他の行（背景・padding・`QHeaderView::section`）は触らないこと。**
> 2. `ui/right_panel.py` の `_apply_row_highlight` の `#2d3d2d` は、
>    **このフェーズでは触らない**（フェーズ 2 でメソッドごと消える）。
> 3. `ui/project_tree.py` の冒頭コメントと `CLAUDE.md` で選択の色に触れている箇所を、
>    「Qt（Fusion）の既定のハイライト色（実測 `#308cc6`、`Active`/`Inactive` とも同値）」に
>    直す。`docs/project_panel_treeview_plan.md` §1 の「選択の色」の行に
>    「→ 既定色に戻した（`docs/loaded_panel_treeview_plan.md` フェーズ1）」と追記する。
> 4. アプリを起動し、プロジェクトパネルの行を左クリックして**青で選択される**こと、
>    フォーカスを別ウィジェットへ移しても**色が変わらない**ことを確認する。
>
> コミットはしないこと。

### フェーズ 2（ロード済みパネルの QTreeView 化）

> `dev_20260904` の作業ツリーで、`docs/loaded_panel_treeview_plan.md` に沿って
> ロード済みパネルを `QTreeView` ＋ `QStandardItemModel` に置き換えてください。
> **`main.py` は 1 行も変わりません。永続層にも `core/` にも触りません。**
>
> 1. `ui/widgets.py` の `_show_palette_popup` に `anchor_rect=None` を足す（§4.5）。
>    **既存の 2 箇所の呼び出し（`adjacent_load_dialog` / `export_dialog`）は
>    変えないこと。**
> 2. `ui/loaded_tree.py` を新規作成し、`LoadedTreeView(QTreeView)` を書く（§4.2）。
>    - 列は 0=lock / 1=eye / 2=色見本 / 3=Name / 4=値 の 5 列。
>      **`header().setMinimumSectionSize(20)` を列幅を設定する前に呼ぶこと**
>      （既定 36px のままだと 22px の列が作れない、§3.4の8）
>    - lock / eye のアイコンは `__init__` で `_load_icon` から 4 枚作って使い回す。
>      色見本の `QIcon` は色ごとにキャッシュする。
>      **行ごとの `setStyleSheet` も `QPixmap` の生成も 1 回も行わないこと**
>    - フォルダ行は `setFirstColumnSpanned` で全幅に伸ばす。
>      **`refresh()` のたびに掛け直すこと**（§4.7の3）。件数は
>      `_FolderCountDelegate` が `option.rect` の右端に右寄せで描く
>    - `mousePressEvent` は §4.2 の 5 段階の順で判定する。
>      **フォルダ判定をトグル列の判定より先に行うこと**（span 中の `indexAt` は
>      常に列0を返す、§4.7の4）
>    - ハイライトは `QTreeView` の標準選択そのものにする。
>      **`QTreeView::item:selected` の QSS は書かないこと**（既定の青のまま、§1.4）
>    - **選択中の行の再クリックで選択を外す**処理を自分で書く（§3.4の5）
>    - `set_highlight` と `refresh()` の選択復元では、`_syncing` フラグで
>      **`sig_source_highlighted` / `sig_tree_highlighted` を出さないこと**
>      （§4.7の6。出すと Identify 直後の Esc が効かなくなる）
>    - 並び順は `core.panel_metrics.sorted_ids` に任せる。
>      **`QSortFilterProxyModel` も `setSortingEnabled` も使わないこと**
>    - Source の表示名は現行どおり `Path(name).stem`。**ソートもこの表示名で行う**
>    - 個体の改名は Name セルの編集で行い、`_building` ガードと
>      `QTimer.singleShot(0, ...)` を必ず入れる（§4.7の5）
>    - 作り直しをまたいで、展開状態・選択・スクロール位置を保つ
> 3. `ui/right_panel.py` から §1 の表の「削除するもの」を消し、`_make_loaded_body` を
>    `LoadedTreeView` を作ってシグナルを中継するだけにする（§4.3）。
>    **`update_loaded_sources` / `update_loaded_trees` / `set_highlight` /
>    `set_loaded_distance_available` / `set_advance_enabled` のシグネチャは
>    変えないこと。** `_GroupHeader` / `_show_load_menu` / `_make_metric_button` /
>    `_show_metric_menu` / `_update_loaded_buttons_enabled` /「すべてアンロード」/
>    グループの折り畳み / **プロジェクトパネル一式**は残すこと。
> 4. 右クリックは現行の `_show_load_menu` をそのまま使い、**項目・順序・出す条件を
>    変えないこと**。**ロード済みパネルでは右クリックで選択（＝ハイライト）を
>    動かさないこと**（`docs/unload_plan.md` §3.2。`ui/project_tree.py` は
>    逆に選択するので、コピーしてくるときに注意）。
> 5. 表示プロパティ（⇅）のキーと候補の持ち主を `LoadedTreeView` に移す（§4.4）。
>    `RightPanel` はメニューを組むときに `view.metric_key` / `view.metric_specs` を読む。
> 6. `ui/widgets.py` から `_make_list_row` / `_InlineEditLabel` / `_ClickableLabel` /
>    `_stretch_name_label` / `_LockToggle` / `_clear_layout` を削除する。
>    **消す前に §4.5 の grep で参照が 0 件であることを確認し、結果を報告すること。**
>    `_ColorSwatch` / `_EyeToggle` / `_ClickableRow` / `_section_label` /
>    `_show_palette_popup` / `_load_icon` / `_load_svg_icon` /
>    `_keep_cell_widgets_positioned` は**残すこと**。
> 7. 各ファイル冒頭の構成図・関数一覧を更新する（§4.8）。
>    `ui/loaded_tree.py` には冒頭コメントを必ず書く。
> 8. `CLAUDE.md` と `README.md` を更新する（§4.9）。
>    `docs/project_panel_treeview_plan.md` §8 に実施済みの追記を入れる。
>    **`ui/advance_table_dialog.py` / `ui/loaded_table_dialog.py` /
>    `ui/adjacent_load_dialog.py` / `ui/export_dialog.py` / `core/` /
>    `main.py` には一切触らないこと。**
> 9. `pytest tests/ -q` が既存ぶんも含めて通ることと、`QT_QPA_PLATFORM=offscreen` で
>    200 件の `update_loaded_sources` が **20ms 未満**で返ることを計測して
>    報告すること（現行は約 280ms）。**GUI のテストは追加しないこと。**
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加・削除・改名した
> メソッドを必ず反映すること。コミットはしないこと。
