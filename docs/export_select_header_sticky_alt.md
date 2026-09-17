> **この案は採用していない。** 現行の設計は `docs/export_select_header_plan_v02.md`
> （Source / Tree を `QSplitter` で上下に分け、見出しを動かない固定バーにする案）。
> ここに残してあるのは、**グループが 3 つ以上に増えたときに戻ってくるため**。
> 実機検証済みで、そのまま復活させられる。

# LAS出力ダイアログ v02：見出しの sticky を「浮かせたウィジェット」から「QTreeView＋デリゲート描画」へ作り直す

`ui/export_dialog.py` の `ExportSelectionDialog` を、

* `QScrollArea` ＋ 行ごとの `QWidget`（チェック・色見本・名前）＋ **viewport に浮かせた見出しウィジェット**

という v01（`docs/export_select_header_plan.md`）の作りから、

* **1 枚の `QTreeView` ＋ `QStandardItemModel` ＋ `QStyledItemDelegate`**
* **sticky 見出しは「ウィジェット」ではなく `paintEvent` で描く帯**

に作り直す計画。`ui/project_tree.py` / `ui/loaded_tree.py` が行ウィジェット方式から
移行したときと**同じ設計・同じ書き方**に揃える（`docs/project_panel_treeview_plan.md`・
`docs/loaded_panel_treeview_plan.md`）。

v01 は実装したが、**浮かせた見出しが真っ黒に描かれて使い物にならなかった**。
本計画は v01 の不具合を直すものではなく、**その不具合が起こりようのない構造に置き換える**もの。

- 対象ブランチ: 作業ツリーで直接編集し、コミットは人間が行う
- **`core/` にも永続層（`project.json` / `revs/` / `data/`）にも `TreeStore` にも触らない。**
  変更は「ダイアログの中でチェックボックスをどう見せて、どう操作させるか」だけ
- ダイアログの**戻り値の形も、呼び出し方も変えない**（`get_selected_ids(...) -> (source_ids, tree_ids) | None`）。
  `main.py` の `MistApp._on_export_points` は 1 行も変更しない
- **`ui/adjacent_load_dialog.py` は今回触らない。** `docs/adjacent_select_header_plan.md`（未実装）も
  そのまま生かす。新しいビューは最初から使い回せる形にしておくが、**乗り換えは次回**（§10）
- **`ui/right_panel.py: _section_label` は削除しない。** `adjacent_load_dialog.py` がまだ使う（§5 の 9）

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 一覧の実体 | **`QTreeView` ＋ `QStandardItemModel` 1 枚**。`QScrollArea` と行ウィジェットは全廃（§4.1） |
| 新しいファイル | **`ui/select_tree.py`**（`GroupSelectTreeView` と純関数 `_sticky_y`）。`export_dialog.py` は「仕様を組み立てて結果を読む」だけの薄い層になる（§4.9） |
| グループの表現 | **トップレベル項目 = グループ見出し、その子 = 項目**。`Source` / `Tree` の 2 つ |
| 折りたたみ | **する。** 見出し行のチェックボックス以外をクリックすると開閉する（§4.6）。初期状態は両方展開 |
| 列 | **1 列だけ。** チェックボックス・色見本（`DecorationRole` の `QIcon`）・名前を 1 個の `QStandardItem` に載せる。`setFirstColumnSpanned` も複数列も要らない（§4.2） |
| 色見本 | **行ごとの `_ColorSwatch` ウィジェットを廃止**し、色ごとにキャッシュした `QIcon` にする（`ui/loaded_tree.py: _swatch_icon` と同じ手、§4.2） |
| sticky 見出し | **`paintEvent` で `itemDelegate().paint()` を 1 回呼ぶだけ**。ウィジェットを作らない・`setGeometry` しない（§4.4） |
| sticky の同期 | **同期しない。同期する必要が無い。** 通常の見出しと sticky は**同じ `QModelIndex` を同じデリゲートで描いた同じ絵**（§4.4） |
| 押し上げ | 次のグループ見出しの viewport 内 y が見出し 1 段ぶんより上に来たら、その差だけ sticky を負の y へずらす。純関数 `_sticky_y` に切り出して `tests/` で検証する（§4.4） |
| クリッピング | **viewport への描画なので定義上クリップされる。** 追加のコードは無し（§2.2） |
| ホイール | **何もしない。** sticky は「viewport に塗られた絵」なので、その上でのホイールはそのままビューのスクロールになる（§2.2） |
| スクロールモード | **`ScrollPerPixel` 必須**。`ScrollPerItem` だと押し上げが 1 行単位でガタつく（§5 の 3） |
| スクロール時の再描画 | `scrollContentsBy` を上書きして `viewport().update()`。Qt はスクロールを blit でやるので、これが無いと sticky 帯が尾を引く（§5 の 4） |
| 行の高さ | `setUniformRowHeights(True)`。見出し行と項目行は**同じ高さ**（§5 の 12） |
| 見出しの 3 状態 | **`ui/widgets.py: _group_check_state` をそのまま使う**（既存・テスト済み・変更なし） |
| 見出しの巡回 | **させない。** 見出し項目から `Qt.ItemIsUserCheckable` を外して Qt 既定の 3 状態巡回を殺し、`mousePressEvent` で「全部チェック済みなら全解除、そうでなければ全選択」の 2 択に倒す（§4.6・§5 の 6） |
| 一括チェックの emit | `model.blockSignals` で囲み、**`dataChanged` を 1 本にまとめて**自分で emit する（§4.8） |
| 子→親の反映 | `itemChanged` で `_group_check_state` を引き直す。`QStandardItem.setAutoTristate` は**使わない**（§6） |
| 下端ピン留め | **廃止する。** v01 の目的（ソースが多くても `Tree` の一括選択に手が届く）は**折りたたみ**で代替する（§6） |
| 選択（ハイライト） | `NoSelection`。このダイアログに「行を選ぶ」意味は無い（チェックが選択そのもの、§5 の 13） |
| キーボード | ↑↓ で currentIndex が動き、項目行は Space でトグル。見出し行の Space は `keyPressEvent` で一括トグルに割り当てる（§4.7） |
| 初期サイズ | `resize(300, 500)` は変えない |
| 見出しの件数表示 | `Source (12, unclassified only)` / `Tree (34)`。**テキストに埋める**（`loaded_tree.py` のような右寄せ件数にはしない、§7） |
| 消えるもの | `_sticky_positions` / `_add_group_header` / `_make_row` / `_checkboxes_of` / `_on_row_toggled` / `_sync_group_headers` / `_reposition_headers` / `eventFilter` / `showEvent`、`QScrollArea`・`_section_label`・`_ColorSwatch` の import |
| 残すもの | `selected_source_ids` / `selected_tree_ids` / `get_selected_ids` の 3 つ（**シグネチャも戻り値も同じ**） |

---

## 2. なぜ v01 を捨てるのか

### 2.1 見出しが真っ黒になった原因の候補

断定はしない（v02 では**どれであっても起こらない**ので、原因の特定に時間を使う価値が無い）。
考えられるのは次の 4 つ。

1. **`_section_label` のスタイルシートが子の `QCheckBox` に降りている。**
   `container.setStyleSheet("background-color: #333;")` はセレクタが無いので、**そのウィジェットと
   その子全部**に当たる。`QCheckBox` にスタイルシートが 1 つでも当たると、
   インジケータの描画は Fusion から `QStyleSheetStyle` に移り、`::indicator` の規則が無いまま
   下地だけ塗られて黒い四角になることがある。パネル内（`QScrollArea` の中の普通の子）では
   出なかったものが、viewport 直下＋`WA_StyledBackground` の組み合わせで出た可能性。
2. **`main.py` の全体 QSS がダイアログにも降りている。**
   `QMainWindow, QWidget { background-color: #1e1e1e; color: #ddd; }` は `parent` 経由で
   `ExportSelectionDialog` にも当たる。スタイルシートで塗られた viewport の**上に重なる**
   `WA_StyledBackground` の子は、ブラシの解決順によって未初期化の下地が出ることがある。
3. **polish 前に `show()` している。**
   v01 は `setStyleSheet` → `setParent(viewport)` → `setFixedHeight(sizeHint())` → `raise_()` → `show()`
   の順で、**レイアウトが 1 度も走っていない状態**でジオメトリを決めて表示している。
   その後 `_reposition_headers` が `setGeometry` で動かすので、バッキングストア上に
   一度も塗られていない領域が残る経路がある。
4. **High-DPI。** `AA_EnableHighDpiScaling` が入っているので、viewport の子を
   `setGeometry` で毎フレーム動かすと devicePixelRatio の端数で塗り残しが出ることがある。

**v02 でこの 4 つが全部消える理由**：見出しは**ウィジェットではなくなる**。
スタイルシートも `setGeometry` も `show()` も無く、`painter.fillRect(rect, QColor("#333"))` で
明示的に塗る。**これは `ui/loaded_tree.py: _FolderCountDelegate` が同じアプリ内で
すでに正しく動かしている方法**（右パネルの `Source` / `Tree` のグレーの帯がそれ）。

### 2.2 浮かせ方式が構造的に抱える問題（黒を直しても残る）

| 要件 | 浮かせたウィジェット（v01） | viewport に描く帯（v02） |
|---|---|---|
| クリッピング | viewport の子なので一応クリップされるが、`setGeometry` の負 y と backing store の相性が悪い | **定義上クリップされる。**`QPainter(self.viewport())` の外には出ようがない |
| ホイール | 見出しの上でホイールが止まる。`QCheckBox` は `wheelEvent` を食う。転送コードが要る | **何もしなくてよい。**帯は viewport に塗られた絵で、ウィジェットではない |
| 通常見出しとの同期 | 見出しの実体が 1 つ（浮かせたもの）で、流し込み側は**空のスペーサ**。位置合わせの計算がずれると左端が揃わない | **同じ `QModelIndex` を同じデリゲートで描く。**ずれる余地が無い |
| チェック状態の同期 | `QCheckBox` の実体と行の `QCheckBox` 群を `_sync_group_headers` で手で合わせる | **状態はモデルの `CheckStateRole` 1 箇所だけ。**描画はそれを読むだけ |
| タブ順 | 浮かせた見出しは**行より後ろ**のタブ順になる（v01 §6 の妥協） | ビューは 1 個のウィジェットなので、そもそもタブ順の問題が無い |
| リサイズ追従 | viewport と一覧コンテナに `eventFilter` を張って `_reposition_headers` | **不要。**`paintEvent` が毎回いまの `viewport().width()` を読む |
| 初期表示 | `showEvent` ＋ `QTimer.singleShot(0)` の二重の保険が要る | **不要** |
| 1000 行のとき | 行あたり `QWidget` + `QHBoxLayout` + `QCheckBox` + `_ColorSwatch` + `QLabel` の 5 個 ＝ 5000 ウィジェット | **可視行ぶんだけ描画。**`QStandardItem` が行あたり 1 個 |

最後の行が大きい。README にもあるとおり、右パネルは同じ移行で
**「行ウィジェット方式より 2 桁速い」**という結果が出ている。このダイアログは
プロジェクトが大きいほど行が増える場所なので、本件は見た目の話であると同時に速度の話でもある。

### 2.3 設計案の比較

**前提**：Qt Widgets には「セクション見出しを上端に貼り付ける」標準機能は**無い**
（QML の `ListView.section.delegate` にはある）。したがって「Qt 標準を最大限使う」とは
*sticky を実装しなくて済む部品を探す*ことではなく、
**スクロール・状態・描画をそれぞれ `QAbstractScrollArea` / model / delegate に預けて、
自前コードを `paintEvent` の中の数行に閉じ込める**ことを指す。

| 案 | sticky の実装 | クリップ | ホイール | 見出しとの同期 | 折りたたみ | 1000 行 | 判定 |
|---|---|---|---|---|---|---|---|
| ① `QScrollArea` ＋ 行ウィジェット ＋ 浮かせた見出し（v01） | `setGeometry` を毎スクロール | △（実際に壊れた） | 転送コードが要る | 手で同期 | 自前 | 5000 ウィジェット | ✗ |
| ② `QListView` ＋ フラットモデル（行に種別ロール） | `paintEvent` で delegate 呼び出し | ◎ | 不要 | ◎ | **不可**（親子が無い） | 軽い | △ |
| ③ **`QTreeView` ＋ `QStandardItemModel`** | `paintEvent` で delegate 呼び出し | ◎ | 不要 | ◎ | **標準機能** | 可視行だけ | **◎ 採用** |
| ④ `QHeaderView` | 列／行の見出し専用で、**セクションという概念が無い**。`QTableView` の 1 本の固定ヘッダーにしかならない | - | - | - | - | - | ✗ |
| ⑤ `QQuickWidget` ＋ QML `ListView`（`section.delegate`） | **標準機能で sticky** | ◎ | ◎ | ◎ | 自前 | 軽い | ✗ |

- **② を採らない理由**：折りたたみが要る（§1 の決定）。フラットモデルで折りたたみを作ると
  「行の出し入れ」を自前で書くことになり、`QTreeView` がタダでくれるものを再実装することになる。
  なお ② と ③ で sticky まわりのコードは**ほとんど同じ**なので、将来フラットに戻したくなっても移植は容易。
- **⑤ を採らない理由**：`QQuickWidget` を 1 ダイアログのために持ち込むと、
  レンダリング経路（OpenGL）が vispy の `SceneCanvas` と同居することになり、
  Fusion ＋ 既存 QSS と見た目も揃わない。sticky 1 個の代償として大きすぎる。
- **③ を採る決め手**：`ui/project_tree.py` と `ui/loaded_tree.py` で**このアプリはすでに
  この形を 2 回書いている**。読み手にとって新しい概念が 1 つも増えない。

---

## 3. 現状の構造（コードで確認した事実）

### 3.1 `ui/export_dialog.py`（273 行）

```
ExportSelectionDialog.__init__
  ├ QScrollArea(self._scroll)  ── setWidgetResizable(True)
  │   └ QWidget(self._list_container) + QVBoxLayout
  │       ├ spacer(QWidget, 高さだけ)            ← Source 見出しの場所取り
  │       ├ row(QWidget+QHBoxLayout+QCheckBox+_ColorSwatch+QLabel) × ソース数
  │       ├ spacer                                ← Tree 見出しの場所取り
  │       └ row × 個体数
  └ viewport() の子（浮かせた実体）
      ├ _section_label("Source (...)", leading=QCheckBox)
      └ _section_label("Tree (n)",     leading=QCheckBox)
```

- 見出しの位置は `_reposition_headers` が `spacer.mapTo(viewport, QPoint(0,0))` と
  純関数 `_sticky_positions` で決め、`setGeometry` で毎回動かす
- 再計算のきっかけは 3 つ：`verticalScrollBar().valueChanged` /
  `eventFilter`（viewport・一覧コンテナの `Resize`）/ `showEvent`＋`QTimer.singleShot(0)`
- チェック状態の実体は `_source_checkboxes` / `_tree_checkboxes` / `_group_checkboxes` の
  **3 つの辞書**に分かれていて、`_sync_group_headers` が毎回手で突き合わせている

### 3.2 `ui/loaded_tree.py` の先例（そのまま真似できるもの）

| 借りるもの | 場所 | v02 での使い道 |
|---|---|---|
| `QTreeView` ＋ `QStandardItemModel` の組み立て順 | `LoadedTreeView.__init__` | `GroupSelectTreeView.__init__` |
| `_ITEM_INDENT = 14` / `setRootIsDecorated(False)` / 自前で ▾▸ を描く | `_FolderCountDelegate.paint` | 見出し行の描画（§4.3） |
| `painter.fillRect(option.rect, _FOLDER_BG)` で帯を塗る | 同上 | **これが動いている実績**（§2.1） |
| `_swatch_icon`（色ごとに `QIcon` をキャッシュ） | `LoadedTreeView._swatch_icon` | 行の色見本（§4.2） |
| `mousePressEvent` で「フォルダ判定 → トグル列 → `super()`」の順に分岐 | `LoadedTreeView.mousePressEvent` | 見出しのチェック／開閉の判定（§4.6） |
| `_QSS` で `QTreeView` の背景を**明示**する | `loaded_tree._QSS` | `main.py` の全体 QSS に埋もれないため（§5 の 10） |
| `_ROLE_KIND` / `_ROLE_IDENT` の `Qt.UserRole + n` | `loaded_tree` 冒頭 | 同じ命名で（§4.2） |

### 3.3 `ui/widgets.py: _group_check_state`（変更なし）

```python
def _group_check_state(flags: list[bool]) -> Qt.CheckState:
    # 空 → Unchecked / 全部 True → Checked / 混在 → PartiallyChecked
```

`QApplication` 不要の純関数で `tests/test_export_group_check.py` に既存テストがある。
**v02 でもそのまま使う**（`ui/select_tree.py` から import する）。

### 3.4 `main.py` の全体 QSS

```python
self.setStyleSheet("""
    QMainWindow, QWidget { background-color: #1e1e1e; color: #ddd; }
    ...
    QScrollArea { border: none; }
""")
```

`ExportSelectionDialog` は `parent=MistApp` で作られるので**この QSS が降りてくる**。
`QWidget` セレクタはダイアログの中の全ウィジェットに当たる。
`loaded_tree.py` / `project_tree.py` はこれを前提に、自分の `_QSS` で
`QTreeView { background-color: #1e1e1e; }` を明示している。v02 も同じにする。

### 3.5 ドキュメント側の既存記述（直す対象）

| ファイル | 行あたり | 内容 |
|---|---|---|
| `CLAUDE.md` | 393〜412 | `export_dialog.py` の説明。`_add_group_header` / `_sticky_positions` / `_reposition_headers` / 浮かせ方式の記述が全部古くなる |
| `CLAUDE.md` | 276〜283 | `_section_label` の「`export_dialog.py` も import している」記述 → `adjacent_load_dialog.py` だけになる |
| `CLAUDE.md` | 352〜355 | `_group_check_state` の「`export_dialog.py` の見出し用」記述 → 参照先を `ui/select_tree.py` に |
| `README.md` | 60〜72 | `ui/` のツリー。`select_tree.py` を足し、`export_dialog.py` の 1 行説明を更新 |
| `ui/right_panel.py` | 103〜109, 203〜214 | `_section_label` の docstring。`export_dialog.py` への言及を外す（**関数は消さない**） |

---

## 4. 実装

### 4.1 全体像

新しいファイル **`ui/select_tree.py`**（新規・約 280 行）と、薄くなった
**`ui/export_dialog.py`**（約 110 行）の 2 本になる。

```
ui/select_tree.py
  GroupSpec                    dataclass（key / title / names / colors）
  _sticky_y                    純関数（QApplication 不要 → tests/ で検証）
  _GroupRowDelegate            QStyledItemDelegate（見出し行だけ帯＋▾▸＋太字）
  GroupSelectTreeView          QTreeView（モデル構築・sticky 描画・クリック・キー）

ui/export_dialog.py
  ExportSelectionDialog        QDialog（GroupSpec を 2 個作って渡し、結果を読むだけ）
```

**描画の重ね方**（これが v02 の要）：

```
QTreeView.paintEvent
  ├ super().paintEvent(e)                      ← Qt が全行を delegate で描く（通常の見出しも含む）
  └ QPainter(self.viewport())                  ← その上に 1 回だけ
       itemDelegate().paint(painter, opt, group_index)
          opt.rect = QRect(0, y, viewport.width(), row_h)   y は 0 か負（押し上げ中）
```

sticky は**同じ index を同じ delegate で描いた同じ絵**なので、
「通常の見出しと sticky の表示・状態を常に同期する」という要件は**実装せずに満たされる**。

### 4.2 モデル（`GroupSelectTreeView.__init__`）

```python
from dataclasses import dataclass, field

_ITEM_INDENT = 14                 # ui/loaded_tree.py と同値
_ROLE_KIND  = Qt.UserRole + 1     # _KIND_GROUP / _KIND_ITEM
_ROLE_IDENT = Qt.UserRole + 2     # 項目の id（見出し行は None）
_ROLE_GROUP = Qt.UserRole + 3     # 所属グループのキー（"source" / "tree"）
_KIND_GROUP = "group"
_KIND_ITEM  = "item"

_HEADER_BG = QColor("#333")       # ui/loaded_tree.py: _FOLDER_BG と同値
_HEADER_FG = QColor("#ccc")

_QSS = """
QTreeView { background-color: #1e1e1e; border: none; outline: none; }
QTreeView::item { padding: 1px 0; }
"""


@dataclass(frozen=True)
class GroupSpec:
    """1 グループぶんの表示材料。`ui/export_dialog.py` が組み立てて渡す。"""
    key: str                          # "source" / "tree"
    title: str                        # "Source (12, unclassified only)"
    names: dict[int, str]             # id → 表示名（この順に並ぶ）
    colors: dict[int, list[float]]    # id → [r, g, b]
```

```python
        model = QStandardItemModel(self)
        for spec in groups:
            if not spec.names:
                continue                      # 空のグループは行ごと作らない（§5 の 8）
            g = QStandardItem(spec.title)
            g.setEditable(False)
            g.setSelectable(False)
            g.setCheckable(True)                                   # チェックボックスを「描く」
            g.setFlags(g.flags() & ~Qt.ItemIsUserCheckable)        # Qt 既定の 3 状態巡回を殺す（§5 の 6）
            g.setData(_KIND_GROUP, _ROLE_KIND)
            g.setData(spec.key, _ROLE_GROUP)
            for ident, name in spec.names.items():
                it = QStandardItem(name)
                it.setEditable(False)
                it.setCheckable(True)
                it.setCheckState(Qt.Checked)                       # 既定は全部チェック（v01 と同じ）
                it.setIcon(self._swatch_icon(spec.colors[ident]))  # 色見本は QIcon（ウィジェットではない）
                it.setData(_KIND_ITEM, _ROLE_KIND)
                it.setData(ident, _ROLE_IDENT)
                it.setData(spec.key, _ROLE_GROUP)
                g.appendRow(it)
            model.appendRow(g)
            self._group_items[spec.key] = g
        model.itemChanged.connect(self._on_item_changed)
        self.setModel(model)
```

ビューの設定（**上から順に意味がある**）：

```python
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)                 # ▾▸ は delegate が自分で描く
        self.setIndentation(_ITEM_INDENT)
        self.setUniformRowHeights(True)                # sticky の高さ計算が 1 回で済む（§5 の 12）
        self.setVerticalScrollMode(QTreeView.ScrollPerPixel)   # 押し上げを滑らかに（§5 の 3）
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # sticky の x を 0 に固定できる（§5 の 5）
        self.setIconSize(QSize(12, 12))
        self.setTextElideMode(Qt.ElideRight)
        self.setSelectionMode(QTreeView.NoSelection)   # 行の「選択」に意味が無い（§5 の 13）
        self.setEditTriggers(QTreeView.NoEditTriggers)
        self.setExpandsOnDoubleClick(False)            # 開閉は mousePressEvent が一手で受ける
        self.setItemDelegate(_GroupRowDelegate(self))
        self.setStyleSheet(_QSS)
        self.expandAll()
        for key in self._group_items:
            self._sync_group(key)                      # 行が全部入ってから 3 状態を決める
```

色見本のキャッシュは `ui/loaded_tree.py: _swatch_icon` をそのまま持ってくる
（`PALETTE_COLORS` は有限なので色ごとに 1 枚で足りる）。

### 4.3 デリゲート（`_GroupRowDelegate`）

見出し行だけ「帯を塗る・▾▸ を描く・太字にする」。項目行は `super()` に丸投げ。

```python
class _GroupRowDelegate(QStyledItemDelegate):
    """見出し行だけ、左端 `_ITEM_INDENT` 幅のガターに ▾/▸ を描き、
    行全体を `_HEADER_BG` で塗り、太字で描く。項目行は QStyledItemDelegate のまま。

    **sticky 帯もこの paint() が描く**（`ui/select_tree.py: GroupSelectTreeView.paintEvent`）。
    通常の見出しと sticky の見た目がずれないのは、両方がこの 1 つの関数を通るから。
    """

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.data(_ROLE_KIND) != _KIND_GROUP:
            return
        # PyQt5 の値型プロパティは getter がコピーを返す。
        # option.font.setBold(True) は効かない（§5 の 1）
        font = QFont(option.font)
        font.setBold(True)
        option.font = font
        option.fontMetrics = QFontMetrics(font)
        palette = QPalette(option.palette)
        palette.setColor(QPalette.Text, _HEADER_FG)
        palette.setColor(QPalette.WindowText, _HEADER_FG)
        option.palette = palette
        option.backgroundBrush = QBrush(_HEADER_BG)   # ← sticky が不透明である根拠
        option.state &= ~QStyle.State_Selected        # 見出し行は選択表示しない

    def paint(self, painter, option, index):
        if index.data(_ROLE_KIND) != _KIND_GROUP:
            super().paint(painter, option, index)
            return
        painter.save()
        painter.fillRect(option.rect, _HEADER_BG)     # 帯（backgroundBrush の保険も兼ねる）
        painter.setPen(_HEADER_FG)
        arrow = QRect(option.rect.left(), option.rect.top(), _ITEM_INDENT, option.rect.height())
        painter.drawText(arrow, Qt.AlignCenter, "▾" if self.parent().isExpanded(index) else "▸")
        painter.restore()
        opt = QStyleOptionViewItem(option)
        opt.rect = content_rect(option.rect)          # ガターぶん右へ（§5 の 7）
        super().paint(painter, opt, index)
```

`content_rect` はモジュール関数にして、**描画とクリック判定の両方から呼ぶ**。
これを共有しないと「見えているチェックボックスと当たり判定がずれる」という
いちばん見つけにくいバグになる。

```python
def content_rect(row_rect: QRect) -> QRect:
    """見出し行の、▾▸ ガターを除いた中身の矩形。`_GroupRowDelegate.paint` と
    `GroupSelectTreeView._check_rect` が**同じ式を使うため**にモジュール関数にしてある。"""
    return row_rect.adjusted(_ITEM_INDENT, 0, 0, 0)
```

### 4.4 sticky 見出し（純関数 ＋ `paintEvent`）

#### 純関数

```python
def _sticky_y(group_top: int | None, next_top: int | None, header_h: int) -> int | None:
    """貼り付ける見出しの viewport 内 y を返す。`None` なら貼り付けない。

    `group_top` : いま一覧の最上部に見えている行が属するグループの、見出し行の**自然位置**
                  （viewport 内 y。上へスクロールしていれば負）。グループが無ければ None
    `next_top`  : 次のグループの見出し行の自然位置。無ければ None
    `header_h`  : 見出し 1 段の高さ

    規則：
      * `group_top > 0` → **貼り付けない**。見出しはまだ自然位置で見えているので、
        上に重ねると本物とずれて 2 段に見える
      * 次の見出しが `header_h` より上に来たら、その差だけ**負の y** へ押し上げる。
        戻り値の下端（y + header_h）が次の見出しの上端にちょうど一致するので、
        2 枚が重ならずに入れ替わる
      * `next_top` が 0 まで来ると y は `-header_h` ＝ 完全に画面外。その瞬間、
        呼び出し側の `indexAt(0, 0)` は次のグループを返すので y は 0 に戻る（連続する）

    `QApplication` を立てずに呼べるので tests/ で検証できる。
    """
    if group_top is None or group_top > 0:
        return None
    if next_top is None:
        return 0
    return min(max(next_top, 0), header_h) - header_h
```

#### ビュー側

```python
    def _row_height(self) -> int:
        """見出し 1 段の高さ。`setUniformRowHeights(True)` なので全行同じ。

        **`sizeHintForRow(0)` は使わない。** レイアウトが済む前に呼ぶと
        デリゲートの太字ぶんを含んだ値（実測 23px）を返し、実際の行高（同 21px）と
        2px ずれる。その 2px は「貼り付いた見出しだけ 2px 高い」という形で出る（§5 の 14）。
        """
        if self._row_h is None:
            rect = self.visualRect(self.model().index(0, 0))
            if not rect.isValid():
                return self.sizeHintForRow(0)     # まだレイアウト前。キャッシュしない
            self._row_h = rect.height()
        return self._row_h

    def _sticky(self) -> tuple[QModelIndex, QRect] | None:
        """いま貼り付けるべき (見出しの index, viewport 内の矩形)。無ければ None。"""
        model = self.model()
        if model.rowCount() == 0:
            return None
        top = self.indexAt(QPoint(0, 0))
        if not top.isValid():
            return None
        group = top if not top.parent().isValid() else top.parent()
        group_rect = self.visualRect(group)
        if not group_rect.isValid():
            return None
        nxt = model.index(group.row() + 1, 0)
        next_rect = self.visualRect(nxt) if nxt.isValid() else QRect()
        h = self._row_height()
        y = _sticky_y(group_rect.top(),
                      next_rect.top() if next_rect.isValid() else None,
                      h)
        if y is None:
            return None
        return group, QRect(0, y, self.viewport().width(), h)

    def paintEvent(self, event):
        """通常の描画のあと、sticky 見出しを viewport に 1 回だけ描く。

        ウィジェットを作らないので `setGeometry` も `raise_()` も `show()` も要らず、
        `QPainter(self.viewport())` への描画なので**クリッピングは定義上かかる**。
        帯の上のホイールは「viewport の上のホイール」そのものなので、転送も要らない。
        """
        super().paintEvent(event)
        sticky = self._sticky()
        if sticky is None:
            return
        index, rect = sticky
        painter = QPainter(self.viewport())
        option = self.viewOptions()          # PyQt5 では protected も呼べる（§5 の 2）
        option.rect = rect
        option.showDecorationSelected = False
        option.state &= ~(QStyle.State_MouseOver | QStyle.State_Selected | QStyle.State_HasFocus)
        self.itemDelegate().paint(painter, option, index)
```

### 4.5 スクロール時の再描画

```python
    def scrollContentsBy(self, dx, dy):
        """Qt は viewport の内容を **blit（画素のコピー）** でずらすので、
        前フレームの sticky 帯がそのまま下へ引きずられる。全面を塗り直させる。
        `setUniformRowHeights(True)` ＋ 可視行だけの描画なので、ダイアログの規模では十分軽い。"""
        super().scrollContentsBy(dx, dy)
        self.viewport().update()
```

`valueChanged` への接続も `eventFilter` も `showEvent` も要らない
（リサイズは `paintEvent` が毎回 `viewport().width()` を読み直すことで吸収される）。

### 4.6 マウス処理

判定の順番は **sticky 帯 → 見出し行 → それ以外** の 3 段。
`ui/loaded_tree.py: mousePressEvent` の書き方に合わせる。

```python
    def _check_rect(self, index, row_rect: QRect) -> QRect:
        """その行のチェックボックス（インジケータ）の矩形。
        描画と**同じ** `content_rect` を通すので当たり判定がずれない（§4.3）。"""
        option = self.viewOptions()
        option.rect = content_rect(row_rect) if index.data(_ROLE_KIND) == _KIND_GROUP else row_rect
        self.itemDelegate().initStyleOption(option, index)
        option.rect = content_rect(row_rect) if index.data(_ROLE_KIND) == _KIND_GROUP else row_rect
        return self.style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator, option, self)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        sticky = self._sticky()
        if sticky is not None and sticky[1].contains(event.pos()):
            index, rect = sticky
            if self._check_rect(index, rect).contains(event.pos()):
                self._toggle_group(index.data(_ROLE_GROUP))
            return                       # ★ 帯の下の行へ落とさない（§5 の 7）
        index = self.indexAt(event.pos())
        if index.isValid() and index.data(_ROLE_KIND) == _KIND_GROUP:
            if self._check_rect(index, self.visualRect(index)).contains(event.pos()):
                self._toggle_group(index.data(_ROLE_GROUP))
            else:
                self.setExpanded(index, not self.isExpanded(index))
            return
        super().mousePressEvent(event)   # 項目行は QStyledItemDelegate.editorEvent が処理する

    def mouseMoveEvent(self, event):
        if self._is_on_sticky(event.pos()):
            return                       # 帯の下の行にホバーを付けない
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._is_on_sticky(event.pos()):
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._is_on_sticky(event.pos()):
            return
        super().mouseDoubleClickEvent(event)
```

**項目行のチェックは 1 行も書かない。** `QStyledItemDelegate.editorEvent` が
`Qt.ItemIsUserCheckable` の付いた項目のインジケータ押下を標準で処理する。
書く必要があるのは、`ItemIsUserCheckable` を**外した**見出し行だけ。

### 4.7 キーボード

```python
    def keyPressEvent(self, event):
        """見出し行の Space を一括トグルに割り当てる。
        項目行の Space は `QAbstractItemView` が `editorEvent` へ渡すので何もしなくてよい。"""
        if event.key() in (Qt.Key_Space, Qt.Key_Select):
            index = self.currentIndex()
            if index.isValid() and index.data(_ROLE_KIND) == _KIND_GROUP:
                self._toggle_group(index.data(_ROLE_GROUP))
                return
        super().keyPressEvent(event)

    def scrollTo(self, index, hint=QTreeView.EnsureVisible):
        """↑↓ で動いた先が sticky 帯の下に隠れないよう、見出し 1 段ぶん余計に戻す。"""
        super().scrollTo(index, hint)
        if not index.parent().isValid():
            return
        rect = self.visualRect(index)
        h = self._row_height()
        if rect.isValid() and rect.top() < h:
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() - (h - rect.top()))
```

v01 の「見出しのチェックボックスはタブ順が行より後ろになる」という妥協（v01 §6）は消える。
ビューは 1 個のウィジェットなので、ダイアログのタブ順は `[一覧] → [OK] → [Cancel]` だけになる。

### 4.8 チェック状態の伝播

```python
    def _on_item_changed(self, item):
        """項目行のチェックが変わったら、そのグループの見出しの 3 状態を引き直す。"""
        if self._syncing or item.data(_ROLE_KIND) != _KIND_ITEM:
            return
        self._sync_group(item.data(_ROLE_GROUP))

    def _sync_group(self, key: str):
        """見出しの 3 状態を、そのグループの項目行の実態に合わせる（`_group_check_state`）。"""
        g = self._group_items[key]
        flags = [g.child(r).checkState() == Qt.Checked for r in range(g.rowCount())]
        state = _group_check_state(flags)
        if g.checkState() != state:
            self._syncing = True
            try:
                g.setCheckState(state)
            finally:
                self._syncing = False

    def _toggle_group(self, key: str):
        """見出しのチェックボックス押下：**全部チェック済みなら全解除、そうでなければ全選択**。
        3 状態への巡回はしない（v01 と同じ 2 択、`docs/export_select_header_plan.md` §3.1）。

        `blockSignals` で囲むのは、行数ぶんの `dataChanged` を 1 本にまとめるため。
        `finally` で必ず戻すこと（§5 の 11）。"""
        g = self._group_items[key]
        n = g.rowCount()
        if n == 0:
            return
        target = Qt.Unchecked if all(g.child(r).checkState() == Qt.Checked
                                     for r in range(n)) else Qt.Checked
        model = self.model()
        model.blockSignals(True)
        try:
            for r in range(n):
                g.child(r).setCheckState(target)
        finally:
            model.blockSignals(False)
        model.dataChanged.emit(model.indexFromItem(g.child(0)),
                               model.indexFromItem(g.child(n - 1)),
                               [Qt.CheckStateRole])
        self._sync_group(key)
        self.viewport().update()          # sticky 帯のチェックも描き直す
```

**状態の置き場所はモデルの `CheckStateRole` ただ 1 つ**になる。
v01 の 3 つの辞書（`_source_checkboxes` / `_tree_checkboxes` / `_group_checkboxes`）は消える。

### 4.9 結果の取り出しと `ExportSelectionDialog`

```python
    def checked_ids(self, key: str) -> list[int]:
        """そのグループのチェック済み id を、渡された `names` の順で返す。
        グループが無ければ空リスト（片方しか行が無い場合、v01 §3.5）。"""
        g = self._group_items.get(key)
        if g is None:
            return []
        return [g.child(r).data(_ROLE_IDENT) for r in range(g.rowCount())
                if g.child(r).checkState() == Qt.Checked]
```

```python
class ExportSelectionDialog(QDialog):
    def __init__(self, parent, source_names, source_colors, tree_names, tree_colors):
        super().__init__(parent)
        self.setWindowTitle("出力する点群を選択")
        groups = []
        if source_names:
            groups.append(GroupSpec("source",
                                    f"Source ({len(source_names)}, unclassified only)",
                                    source_names, source_colors))
        if tree_names:
            groups.append(GroupSpec("tree", f"Tree ({len(tree_names)})",
                                    tree_names, tree_colors))
        self._tree = GroupSelectTreeView(groups, self)

        layout = QVBoxLayout(self)
        layout.addWidget(self._tree, stretch=1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.resize(300, 500)

    def selected_source_ids(self) -> list[int]:
        return self._tree.checked_ids("source")

    def selected_tree_ids(self) -> list[int]:
        return self._tree.checked_ids("tree")

    @staticmethod
    def get_selected_ids(parent, source_names, source_colors, tree_names, tree_colors):
        ...   # 中身は現状のまま。1 行も変えない
```

`main.py` からの呼び出しも戻り値も変わらない。

### 4.10 新しい画面

```
┌──────────────────────────────────┐
│ ▾ ■ Source (12, unclassified only)│ ← スクロール中は上端に貼り付く（描かれた帯）
├──────────────────────────────────┤
│   ☑ ■ src_004                    │
│   ☑ ■ src_005                    │
│   ☐ ■ src_006                    │
│        ……                        │
│ ▾ ☑ Tree (34)                    │ ← 上端に近づくと Source を押し上げて入れ替わる
│   ☑ ■ tree_001                   │
│   ☑ ■ tree_002                   │
└──────────────────────────────────┘
          [ OK ]  [ Cancel ]
```

- `▾` / `▸` は delegate が左端 14px のガターに描く（`ui/loaded_tree.py` と同じ）
- 見出しの帯は `#333`、文字は `#ccc` の太字（右パネルのフォルダ行と同じ見た目）
- `■` は色見本（`QIcon`。ウィジェットではない）

### 4.11 docstring と文書

1. `ui/select_tree.py` の冒頭に、このアプリの流儀どおり **関数一覧**と
   **「なぜ浮かせたウィジェットではないのか」**（§2.2 の表を 5 行に圧縮）を書く
2. `ui/export_dialog.py` の冒頭 docstring を全面的に書き直す。
   `_sticky_positions` / `_add_group_header` / `_reposition_headers` の説明は全部消える
3. `ui/right_panel.py` の `_section_label`（103〜109 行の一覧と 203〜214 行の docstring）から
   `export_dialog.py` への言及を外す。**関数は消さない**（`adjacent_load_dialog.py` が使う）
4. `ui/widgets.py` の `_group_check_state` の docstring の参照先を
   `docs/export_select_header_plan_v02.md` §4.8 に更新
5. `CLAUDE.md` の 3 箇所（§3.5 の表）を書き直し、`ui/` の一覧に `select_tree.py` を足す
6. `README.md` の `ui/` ツリーに `select_tree.py` を足し、`export_dialog.py` の説明を
   「LASエクスポート対象選択ダイアログ（`select_tree.py` の見出し sticky 付きツリー）」にする
7. `docs/export_select_header_plan.md`（v01）は**消さない**。冒頭に
   「**この計画は実装したが v02 で置き換えた。現行の設計は
   `docs/export_select_header_plan_v02.md` を見ること**」の 2 行を足す

---

## 5. 危ないところ（実装前に押さえる）

1. **PyQt5 の値型プロパティは getter がコピーを返す。**
   `option.font.setBold(True)` / `option.palette.setColor(...)` は**何も起きない**（一時オブジェクトを
   変更して捨てているだけ）。必ず `QFont(option.font)` / `QPalette(option.palette)` で作り直して
   **代入し戻す**。`option.fontMetrics` も font を変えたら付け替える。ここは 1 時間溶かす定番。

2. **`viewOptions()` は PyQt5 では呼べる。** C++ では protected だが PyQt は
   サブクラスから呼べるように公開している。ただし **Qt6 / PyQt6 では
   `initViewItemOption(option)` に変わっている**ので、将来の移行時にここを直すことになる。
   `paintEvent` と `_check_rect` の 2 箇所だけなので、コメントで印を付けておく。

3. **`ScrollPerItem` では押し上げがガタつく。**
   既定のままだとスクロール位置が行単位なので、`_sticky_y` の戻り値が 0 か `-header_h` しか
   取らず、見出しが「ぬるっと押し上がる」効果にならない。
   `setVerticalScrollMode(QTreeView.ScrollPerPixel)` は**必須**。
   `QTreeView.visualRect` の座標計算も `ScrollPerPixel` ＋ `uniformRowHeights` のときが
   いちばん素直（1 本の式で出る）。

4. **Qt はスクロールを blit でやる。**
   `viewport()->scroll(dx, dy)` で画素をコピーしてから差分だけ塗り直すので、
   前フレームの sticky 帯が下へコピーされて残像になる。`scrollContentsBy` の上書きで
   `viewport().update()` を呼ぶこと（§4.5）。**これを忘れると「帯が何本も残る」という
   v01 の黒とは別の見え方の不具合になる**ので、症状で混同しないこと。

5. **`visualRect()` は無効な行に `QRect()` を返し、その `top()` は 0。**
   「次のグループが無い」と「次のグループの上端が y=0」は**まったく違う意味**なのに、
   `.top()` だけ見ると区別が付かない。必ず `rect.isValid()` を先に見て、
   無効なら `None` を `_sticky_y` に渡す（§4.4）。
   同じ理由で、sticky の x は 0 固定でよいが、それは
   `setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)` で横スクロールを封じているから。
   将来横スクロールを許すなら `-self.horizontalOffset()` を足す必要がある。

6. **`setFlags(~Qt.ItemIsUserCheckable)` はチェックボックスの描画を消さない。**
   `QStyledItemDelegate.initStyleOption` は `Qt.CheckStateRole` が有効なら
   `HasCheckIndicator` を立てるので、**見た目はそのまま**。
   一方 `editorEvent` は `ItemIsUserCheckable` が無いと即 `False` を返すので、
   **Qt 既定の 3 状態巡回（☐→■→☑→☐）だけが止まる**。これが狙い。
   間違えて `setCheckable(False)` にすると**チェックボックスごと消える**ので注意。

7. **sticky 帯の上のクリックは必ず飲む（`super()` に渡さない）。**
   帯はただの絵なので、`super().mousePressEvent` に渡すと
   **帯の下に隠れている項目行**が反応する。「見出しの余白を押したら知らない個体のチェックが外れた」
   という一番たちの悪いバグになる。`mousePressEvent` / `mouseReleaseEvent` /
   `mouseDoubleClickEvent` / `mouseMoveEvent` の 4 つとも塞ぐこと。
   当たり判定は `content_rect` を**描画と共有する**（§4.3）。

8. **空のグループは行ごと作らない。**
   `source_names` か `tree_names` の片方が空になることがある
   （`MistApp._on_export_points` は**両方空のときだけ**警告して返す）。
   `GroupSpec` を作らなければ `_group_items` にキーが入らず、
   `checked_ids` が空リストを返して辻褄が合う（v01 §3.5 と同じ扱い）。

9. **`ui/right_panel.py: _section_label` を消さない。**
   `ui/adjacent_load_dialog.py` がまだ import している。
   消すと隣接ロードダイアログが `ImportError` で落ちる。
   docstring の「`export_dialog.py` も使う」という記述だけ直す（§4.11 の 3）。
   同様に `ui/widgets.py: _ColorSwatch` も**消さない**（`adjacent_load_dialog.py` が使う）。
   実装後に `grep -rn "_section_label\|_ColorSwatch" --include=*.py .` で参照が
   `right_panel.py` / `widgets.py` / `adjacent_load_dialog.py` だけになっていることを確認する。

10. **`main.py` の全体 QSS がダイアログにも降りてくる。**
    `QWidget { background-color: #1e1e1e; color: #ddd; }` が当たるので、
    `_QSS` で `QTreeView` の背景を**明示**する（`loaded_tree.py` / `project_tree.py` と同じ）。
    書かないと親の規則がそのまま効いてしまい、将来 `main.py` の色を変えたときに
    ダイアログだけ追従しない／しすぎるという形で壊れる。

11. **`blockSignals(True)` は必ず `finally` で戻す。**
    途中で例外が出たままモデルの信号が止まると、以後チェックしても画面が更新されない
    「静かな死に方」をする。囲んだあと `dataChanged` を**自分で 1 本 emit する**のも忘れない
    （忘れると一括操作の結果が描画されない）。

12. **`setUniformRowHeights(True)` の前提は「見出し行と項目行が同じ高さ」。**
    見出しだけ高くしたくなったら `False` にする必要があり、そのとき
    `visualRect` / `sizeHintForRow` のコストが行数に比例するようになる。
    高さを変えるより、太字＋背景色で差を付ける方（いまの右パネルと同じ）を採る。

13. **`NoSelection` でもキーボードは動く。**
    `currentIndex` は選択モデルと別なので ↑↓ で動き、Space は
    `QAbstractItemView.keyPressEvent` → `edit(current, AnyKeyPressed)` →
    `QStyledItemDelegate.editorEvent` の経路でチェックが切り替わる。
    **PyQt5 5.15 のオフスクリーン実機で確認済み**（付録 A）。
    万一環境によって Space が効かなかったら、`SingleSelection` ＋
    `QTreeView::item:selected { background: transparent; }` に切り替える
    （見た目を変えずに選択モデルだけ生かす）。

14. **行の高さは `visualRect().height()` から採る。`sizeHintForRow(0)` ではない。**
    レイアウトが済む前の `sizeHintForRow(0)` は**デリゲートの太字ぶんを含んだ値**を返す。
    実測で `sizeHintForRow(0)=23` に対し実際の行高は `21`（付録 A）。
    この 2px を掴んだままキャッシュすると、**貼り付いた見出しだけ 2px 高い**という
    「言われないと気づかないが、言われると気になる」ずれになる。
    `_row_height()` は `visualRect(model.index(0,0))` を見て、
    まだ無効なら**キャッシュせずに**その場しのぎの値を返す（§4.4）。
    同じ理由で、垂直スクロールバーの `maximum()` もダイアログが表示されるまで 0 のまま。
    手で `setValue()` して貼り付きを確かめるときは**表示後**に行うこと（付録 A で実際に踏んだ）。

15. **見出しのタイトルは幅 300px では省略される**（`Source (14, unclassifi…`）。
    `setTextElideMode(Qt.ElideRight)` の既定どおりで、v01（`QLabel` で右が切れる）と
    実害は変わらない。気になるなら §10 のとおり件数を右寄せに分離する。

---

## 6. 却下した案

| 案 | 却下理由 |
|---|---|
| **v01 の黒を直す**（`autoFillBackground` / `WA_StyledBackground` / `polish` を総当たり） | 黒が直っても §2.2 の表の 7 行（ホイール・同期・タブ順・リサイズ・初期表示・ウィジェット数）が残る。原因が 4 つ候補にある状態で総当たりするのは、直った理由が分からないまま次の環境で再発する典型 |
| **`QHeaderView` を使う** | 列／行の見出し専用の部品で、「リストの途中に現れるセクション見出し」という概念が無い。`QTableView` の上に 1 本固定ヘッダーを出すことしかできず、グループが 2 つ以上あるこの要件に当たらない |
| **`QQuickWidget` ＋ QML `ListView`（`section.delegate`）** | sticky は標準機能で手に入るが、1 ダイアログのために QML のレンダリング経路を持ち込むことになる。vispy の `SceneCanvas` と OpenGL 文脈を共有する不安もあり、Fusion ＋ 既存 QSS と見た目も揃わない |
| **`QListView` ＋ フラットモデル** | sticky まわりのコードは `QTreeView` 案とほぼ同じだが、**折りたたみが作れない**（§1 の決定）。行の出し入れを自前で書くと `QTreeView` がタダでくれるものの再実装になる |
| **`QScrollArea.setViewportMargins` で見出し帯の場所を確保する** | Qt が `QTableView` のヘッダーを置くのに使っている正統な手だが、(a) 帯が**常に 1 行ぶん場所を取る**、(b) 帯の中で「前の見出しが出ていく／次が入ってくる」を自前で描くので結局デリゲート描画になる、(c) 流し込み側の見出しと帯が二重に見えるのでどちらかを抑制する分岐が要る。得るものが無い |
| **見出し行を `setIndexWidget` で実ウィジェットにする** | 行ウィジェット方式への逆戻り。Model/View に移した意味が消える |
| **`QStandardItem.setAutoTristate(True)` に子→親を任せる** | Qt が自動で 3 状態を巻き上げてくれるが、(a) **親→子の一括は結局自前**なので半分しか楽にならない、(b) 既にテスト済みの `_group_check_state` があり、将来「無効な行を数から外す」（`adjacent_load_dialog.py` の要件）に広げるとき Qt の内部規則と綴じ合わせたくない |
| **下端ピン留めを残す**（v01 §4.4 の主目的） | **折りたたみで代替する**。`Source` を畳めば `Tree` の見出しは 1 行下に来るので、元の動機（ソースが何十件あっても `Tree` の一括選択に手が届く）は満たされる。sticky を上下 2 本にすると、クリックを飲む帯が上下に増えて当たり判定が一気に難しくなる。どうしても要るなら §10 に戻し方を書いた |
| **`ui/loaded_tree.py` と共通の基底クラスを作る** | `docs/loaded_panel_treeview_plan.md` §1.5 と同じ理由。列の数・選択の意味・トグル列の有無が全部違う。**共有するのは `_group_check_state` と `_swatch_icon` の考え方だけ**にする |

---

## 7. 意図的な妥協

- **sticky 帯の上ではホバー表示が出ない。** 帯の下の行も光らない（`mouseMoveEvent` を飲むため）。
  チェックボックスの押下は効くので実用上の不都合は無い
- **sticky 見出しからは折りたためない。** 帯の上ではチェックボックスだけが効き、
  それ以外のクリックは飲む。帯を押したら一覧が飛ぶ（畳んだぶんスクロール位置が変わる）方が驚きが大きい
- **見出しの件数はテキストに埋める。** `ui/loaded_tree.py` は `_ROLE_COUNT` を右寄せで描いているが、
  ここは `Source (12, unclassified only)` という既存の文字列をそのまま使う（`_ROLE_COUNT` を足さない）
- **検索・絞り込みは付けない。** 項目が多いときの手当ては折りたたみまで。§10
- **`AdjacentLoadDialog` は今回触らない。** 同じビューに乗せられる形にはしておくが、
  あちらは「無効な行」「一覧の作り直し」という別の要件を持つ（`docs/adjacent_select_header_plan.md`）
- **`ExportSelectionDialog` の単体テストは書かない。** `QApplication` が要るため。
  代わりに純関数 2 つ（`_group_check_state` / `_sticky_y`）を pytest で押さえ、
  残りは §9 の手動確認で見る（このリポジトリの既存の方針どおり）

---

## 8. テスト（`tests/test_export_group_check.py` を更新）

`_group_check_state` のテストは**そのまま残す**。`_sticky_positions` のテストを**削除**し、
`ui/select_tree.py: _sticky_y` のテストに置き換える。

```python
from ui.select_tree import _sticky_y

H = 22   # 見出し 1 段

def test_sticky_y_no_group():
    # 一覧が空 / 最上部に行が無い → 貼り付けない
    assert _sticky_y(None, None, H) is None

def test_sticky_y_header_still_natural():
    # 見出しがまだ自然位置で見えている → 貼り付けない（二重に見せない）
    assert _sticky_y(5, 400, H) is None
    assert _sticky_y(1, None, H) is None

def test_sticky_y_pinned():
    # 見出しが上へ出ており、次のグループはまだ遠い → 上端に貼る
    assert _sticky_y(0, None, H) == 0
    assert _sticky_y(-300, None, H) == 0
    assert _sticky_y(-300, 400, H) == 0
    assert _sticky_y(-300, H, H) == 0          # ちょうど 1 段ぶん下＝まだ押し上げない

def test_sticky_y_pushed_up():
    # 次のグループの見出しが近づいた → その差だけ負の y へ
    assert _sticky_y(-300, 10, H) == 10 - H    # == -12
    assert _sticky_y(-300, 1, H) == 1 - H
    assert _sticky_y(-300, 0, H) == -H         # 完全に画面外（この直後に入れ替わる）

def test_sticky_y_clamps_negative_next():
    # 次の見出しが既に上端より上（丸め・端数で起こりうる）→ -H で止める
    assert _sticky_y(-300, -5, H) == -H

def test_sticky_y_bottom_edge_meets_next_top():
    # 押し上げ中、貼り付けた見出しの下端は次の見出しの上端にちょうど一致する
    for next_top in range(0, H + 1):
        y = _sticky_y(-300, next_top, H)
        assert y + H == next_top
```

最後のテストが**この設計の不変条件**そのもの（2 枚の見出しが重ならず、隙間も空かない）。

実行：`pytest tests/test_export_group_check.py -q`

---

## 9. 手動確認

1. `Export LAS` を押す → ダイアログが開き、`Source` / `Tree` の見出しが `#333` の帯、
   項目は全部チェック済み、色見本が出ている
2. **見出しが黒くない**（帯・▾・太字の文字・チェックボックスが全部見えている）
3. ゆっくりホイールでスクロール → `Source` の見出しが上端に貼り付く
4. さらにスクロール → `Tree` の見出しが上がってくると `Source` が**押し上げられて**入れ替わる。
   このとき **2 枚が重ならず、隙間も空かない**
5. **sticky 見出しの上でホイール** → 普通にスクロールする（止まらない）
6. sticky 見出しが**一覧の外にはみ出していない**（ダイアログの枠や OK ボタンの上に出ない）
7. sticky 見出しのチェックボックスを押す → そのグループが全解除。もう一度押すと全選択。
   **同時に、下にある通常の見出しのチェックも同じになっている**（スクロールして確認）
8. 項目を 1 つだけ外す → 見出しが ■（一部選択）になる。sticky 側も同じ
9. 見出しの**チェックボックス以外**を押す → 折りたたむ / 開く。▾ ▸ が変わる
10. `Source` を畳む → `Tree` の見出しがすぐ下に来て、スクロールせずに `Tree` の一括選択に手が届く
11. 帯の上の**チェックボックス以外**を押す → **何も起きない**（下の行のチェックが変わらない）
12. ↑↓ で移動 → 現在行が sticky 帯の下に隠れない。Space で項目のチェックが切り替わる。
    見出し行で Space → 一括トグル
13. ダイアログを横にも縦にもリサイズ → 帯の幅が追従し、残像が出ない
14. 何件か外して OK → 出力される点群が選択どおり。全部外して OK → 従来どおりの挙動
15. ソースだけ / 個体だけのプロジェクトで開く → 片方の見出しだけが出て、貼り付きも正常
16. 個体が 1000 件規模のプロジェクトで開く → **開くのが速い**（v01 との体感差を見る）

---

## 10. 将来の余地（今回はやらない）

- **`AdjacentLoadDialog` を `GroupSelectTreeView` に乗せる。**
  `docs/adjacent_select_header_plan.md` は浮かせ方式を前提に書かれているので、
  乗り換えるならあの計画書も v02 化する。必要になるのは
  (a) 行の無効化（`setEnabled(False)` 相当＝`setFlags(~Qt.ItemIsEnabled)`）と
  それを 3 状態の数から外す、(b) 一覧の作り直し（`model.clear()` ＋ `_group_items` の作り直し）、
  (c) 行の右端に距離／「ロード済み」を出す列。いずれも `GroupSelectTreeView` に
  引数で足せる範囲。**そのときに初めて足す**
- **下端ピン留めを戻す。** `paintEvent` の中で `_sticky_y` をもう 1 組、
  「まだ来ていない次のグループの見出しを `viewport_h - header_h` に貼る」向きで呼び、
  2 枚目の帯を描く。クリックを飲む帯が上下 2 本になるので、
  `_is_on_sticky` を「上下どちらかの帯」に拡張する
- **絞り込み（インクリメンタルサーチ）。** `QSortFilterProxyModel` を挟むだけで入る。
  sticky 側は `indexAt` / `visualRect` を通しているのでプロキシでもそのまま動く
- **見出しの右端に件数を右寄せで描く**（`ui/loaded_tree.py: _ROLE_COUNT` と同じ手）。
  タイトル文字列から `(12, unclassified only)` を外して見た目を揃えるなら

---

## 11. 実装プロンプト

> `docs/export_select_header_plan_v02.md` に従って、`ExportSelectionDialog` の一覧を
> `QScrollArea` ＋ 行ウィジェット ＋ 浮かせた見出しから、`QTreeView` ＋ `QStandardItemModel` ＋
> デリゲート描画の sticky 見出しに作り直してください。
>
> 手順：
>
> 1. `ui/select_tree.py` を新規作成する（計画書 §4.2〜§4.9）。
>    `GroupSpec`・純関数 `_sticky_y`・`content_rect`・`_GroupRowDelegate`・`GroupSelectTreeView`。
>    定数・ロール・`_QSS`・`_swatch_icon` は `ui/loaded_tree.py` の書き方に揃える。
>    冒頭 docstring はこのリポジトリの流儀（関数一覧＋設計理由）で書く
> 2. `ui/export_dialog.py` を §4.9 の形に置き換える。
>    `selected_source_ids` / `selected_tree_ids` / `get_selected_ids` の
>    **シグネチャと戻り値は変えない**。`_sticky_positions`・`_add_group_header`・`_make_row`・
>    `_checkboxes_of`・`_on_row_toggled`・`_sync_group_headers`・`_reposition_headers`・
>    `eventFilter`・`showEvent` を削除し、`QScrollArea` / `_section_label` / `_ColorSwatch` の
>    import も外す
> 3. **`ui/right_panel.py: _section_label` と `ui/widgets.py: _ColorSwatch` は消さない**
>    （`ui/adjacent_load_dialog.py` がまだ使う）。docstring から `export_dialog.py` への
>    言及だけ外す（§4.11 の 3）
> 4. `tests/test_export_group_check.py` を §8 のとおり更新する
>    （`_group_check_state` のテストは残し、`_sticky_positions` のテストを `_sticky_y` に差し替え）
> 5. `CLAUDE.md`（3 箇所）・`README.md`（`ui/` ツリー）・`docs/export_select_header_plan.md`
>    （冒頭に v02 への差し替え注記）を §4.11 のとおり更新する
> 6. `pytest tests/ -q` が通ることを確認する
>
> 実装中は計画書 §5「危ないところ」を必ず読むこと。特に
> **PyQt5 の値型プロパティのコピー（`option.font` / `option.palette`）**、
> **`scrollContentsBy` での `viewport().update()`**、
> **sticky 帯のクリックを `super()` に渡さないこと**、
> **`visualRect()` の `isValid()` チェック**の 4 点は、
> 落とすとそれぞれ別の形で「見た目は動いているのに壊れている」状態になる。
>
> `core/` と永続層には一切触らないこと。`main.py` も変更しないこと。

---

## 付録 A. プロトタイプでの検証結果

計画を書いたあと、**§4 のコードをそのまま写した約 230 行のプロトタイプ**を
PyQt5 5.15（Qt 5.15、Fusion、`QT_QPA_PLATFORM=offscreen`）で動かし、
`main.py` と同じ全体 QSS（`QWidget { background-color: #1e1e1e; color: #ddd; }`）を
ダイアログに当てた状態で描画を確認した。行は Source 14 件・Tree 19 件、
ダイアログは `resize(300, 500)`。

| 確認したこと | 結果 |
|---|---|
| 行の高さ | **`sizeHintForRow(0)` は 23px を返すが、実際の行高は 21px**（`visualRect().height()`）。レイアウト前に呼ぶとデリゲートの太字ぶんが混じる → §5 の 14 として本文に足した |
| **見出しが黒くならないか** | **ならない。** `#333` の帯・太字の `#ccc` の文字・▾・チェックボックス・色見本がすべて正しく描かれた |
| 貼り付き（`scroll=60`） | `_sticky()` → `("Source (14, unclassified only)", y=0)` |
| 押し上げ（`scroll=334`、次の見出しの上端 = 11px） | `y = -12`。**帯の下端（-12+23=11）が次の見出しの上端と一致** |
| 押し上げ（`scroll=340`、上端 = 5px） | `y = -18`。同じく下端 5px で一致 |
| 入れ替わり（`scroll=345`、上端 = 0px） | `_sticky()` → `("Tree (19)", y=0)`。**Source から Tree へ不連続なく切り替わる** |
| sticky のチェックボックスの当たり判定 | `_check_rect` → `QRect(17, 4, 14, 14)`。描画位置と一致（`content_rect` を共有しているため） |
| 一括トグル | 14 件 → 0 件 → 14 件。`blockSignals` ＋ 1 本の `dataChanged` で描画も追従 |
| 子 → 親の 3 状態 | 1 件だけ外す → 見出しが `PartiallyChecked`（= 1） |
| `NoSelection` でのキーボード | ↑↓ で `currentIndex` が動き、項目行の Space でチェックが切り替わった。 |
| | ↑↑ で見出し行にも `currentIndex` が乗る（= §4.7 の `keyPressEvent` が必要かつ到達可能） |
| `option.font.setBold(True)` | **効かない**ことを確認（§5 の 1）。`QFont(option.font)` で作り直して代入すると効く |
| `viewOptions()` / `initViewItemOption` | PyQt5 では `viewOptions()` が有り、`initViewItemOption` は**無い**（§5 の 2 のとおり） |
| `QStyle.SE_ItemViewItemCheckIndicator` / `QStyleOptionViewItem.backgroundBrush` / `showDecorationSelected` / `QStandardItem.setAutoTristate` | すべて PyQt5 5.15 に存在 |

プロトタイプ本体は `export_sticky_header_prototype.py` として別途手元にある
（**リポジトリには入れない**。`QT_QPA_PLATFORM=offscreen python3 export_sticky_header_prototype.py` で
上表の数値と PNG が再現でき、`--gui` を付けると実画面で触れる）。

踏んだ落とし穴（§5 の 14・15 として本文に足した）：
**表示前に `verticalScrollBar().setValue()` を呼ぶと 0 に丸められる。**
最初の計測では貼り付きが起きていないように見えたが、原因は
スクロールバーの `maximum()` がまだ 0 だったこと。ロジックは正しかった。
