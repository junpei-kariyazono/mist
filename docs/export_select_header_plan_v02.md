# LAS出力ダイアログ v02：Source / Tree を `QSplitter` で上下に分け、見出しを動かない固定バーにする

`ui/export_dialog.py` の `ExportSelectionDialog` を、

* `QScrollArea` 1 本＋行ごとの `QWidget`（チェック・色見本・名前）＋
  **viewport に浮かせてスクロールに追従させる見出しウィジェット**

という v01（`docs/export_select_header_plan.md`）の作りから、

* **`QSplitter`（縦）で上下 2 ペイン。上が `Source`、下が `Tree`**
* **各ペイン ＝ 動かない見出しバー（グループ名＋一括チェック）＋ 独立した `QListView`**
* **境界をドラッグして上下の配分を自由に変えられる。見出しだけ残して畳める**

に作り直す計画。

v01 は実装したが、**浮かせた見出しが真っ黒に描かれて使い物にならなかった**。
本計画は v01 の不具合を直すものではなく、**見出しを浮かせるという発想そのものをやめる**もの。
見出しがスクロール領域の**外**にある以上、「スクロールに追従させる」コードが 1 行も要らない。

- 対象ブランチ: 作業ツリーで直接編集し、コミットは人間が行う
- **`core/` にも永続層（`project.json` / `revs/` / `data/`）にも `TreeStore` にも触らない**
- ダイアログの**戻り値の形も、呼び出し方も変えない**（`get_selected_ids(...) -> (source_ids, tree_ids) | None`）。
  `main.py` の `MistApp._on_export_points` は 1 行も変更しない
- **`ui/adjacent_load_dialog.py` は今回触らない。** `docs/adjacent_select_header_plan.md`（未実装）も
  そのまま生かす。乗り換えは次回（§10）
- **`ui/right_panel.py: _section_label` と `ui/widgets.py: _ColorSwatch` は削除しない。**
  `adjacent_load_dialog.py` がまだ使う（§5 の 10）

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 全体の構造 | **`QSplitter(Qt.Vertical)` に `Source` ペインと `Tree` ペインを 1 つずつ。** グループが 0 件なら、そのペインは作らない |
| ペインの中身 | **見出しバー（`QWidget`）＋ `QListView`** を `QVBoxLayout` で縦に。見出しは**スクロール領域の外**なので、そもそも動かない |
| sticky の実装 | **無い。** `paintEvent` も `setGeometry` も `scrollContentsBy` も `_sticky_positions` も要らない |
| 一覧の実体 | **`QListView` ＋ `QStandardItemModel`。** 行ごとの `QWidget` は 1 つも作らない（`ui/loaded_tree.py` と同じ理由＝速度） |
| 行の作り | チェックボックス・色見本・名前を **1 個の `QStandardItem`** に載せる（`setCheckable` ＋ `setIcon` ＋ text）。列も delegate も要らない |
| 色見本 | 行ごとの `_ColorSwatch` ウィジェットを廃止し、**色ごとにキャッシュした `QIcon`**（`ui/loaded_tree.py: _swatch_icon` と同じ手） |
| 見出しの一括チェック | `QCheckBox`（3 状態）。**`clicked` で受ける**（`stateChanged` / `toggled` ではない、§5 の 8） |
| 押したときの動作 | **全部チェック済みなら全解除、そうでなければ全選択**の 2 択。3 状態への巡回はしない（v01 と同じ） |
| 3 状態の判定 | **`ui/widgets.py: _group_check_state` をそのまま使う**（既存・テスト済み・変更なし） |
| 折りたたみ | **`QSplitter` のハンドルを端まで動かせば「見出しバーだけ」になる。** `setChildrenCollapsible(False)` ＋ ペインの `setMinimumHeight(見出し高)` の**2 つで**実現する（§5 の 2） |
| 初期の分割 | 両方が入りきるなら**必要なだけ**渡して余りを大きい方へ、入りきらないなら必要量の比。どちらも最低 3 行は見える。純関数 `_split_sizes` に切り出して `tests/` で検証（§4.7） |
| 分割位置の記憶 | **セッション内だけ**クラス変数で覚える。**永続化しない**（`AdjacentLoadDialog` の距離が session-only なのと同じ流儀） |
| 見出しの左端合わせ | 行のチェックボックスの x を **`SE_ItemViewItemCheckIndicator` で実測**して見出しの左マージンに入れる。決め打ちしない（§4.4） |
| 見出しウィジェット | **`_GroupPane` の中で自前に組む。** `_section_label` は使わない（`leading` は左マージン 0 固定で、ここで要る実測マージンと噛み合わない）。ただし**関数は消さない**（§5 の 10） |
| 選択（ハイライト） | `NoSelection`。このダイアログに「行を選ぶ」意味は無い（チェックが選択そのもの） |
| キーボード | Tab で 2 つの一覧と見出しチェックの間を移動、↑↓ で行移動、Space でチェック。**すべて `QListView` / `QCheckBox` の標準動作**で、自前のキー処理は書かない |
| 一括チェックの emit | `model.blockSignals` で囲み、`dataChanged` を 1 本にまとめて自分で emit（§4.5）。ただし `itemChanged` の本数は減らない（`docs/export_select_all_speed_plan.md` §2.3） |
| ハンドルの見た目 | `QSplitter::handle:vertical { background-color: #444; height: 5px; }` ＋ hover で `#4a9eff`。既定のままだと暗い背景で境界が見えない（§5 の 13） |
| 初期サイズ | `resize(300, 500)` は変えない |
| 新しいファイル | **`ui/select_pane.py`**（`GroupSpec` / 純関数 `_split_sizes` / `_GroupPane`）。`export_dialog.py` は組み立てと結果読みだけの薄い層になる |
| 消えるもの | `_sticky_positions` / `_add_group_header` / `_make_row` / `_checkboxes_of` / `_on_row_toggled` / `_sync_group_headers` / `_reposition_headers` / `eventFilter`、`QScrollArea`・`_section_label`・`_ColorSwatch` の import |
| 残すもの | `selected_source_ids` / `selected_tree_ids` / `get_selected_ids`（**シグネチャも戻り値も同じ**） |

---

## 2. なぜこの形にするのか

### 2.1 v01 が壊れた原因の候補

断定はしない（v02 では**どれであっても起こらない**ので、原因の特定に時間を使う価値が無い）。
考えられるのは次の 4 つで、**全部「見出しを viewport の子として浮かせた」ことに由来する**。

1. **`_section_label` のスタイルシートが子の `QCheckBox` に降りている。**
   `container.setStyleSheet("background-color: #333;")` はセレクタが無いので、
   そのウィジェットと**その子全部**に当たる。`QCheckBox` にスタイルシートが 1 つでも当たると
   インジケータの描画が Fusion から `QStyleSheetStyle` に移り、`::indicator` の規則が無いまま
   下地だけ塗られて黒い四角になることがある
2. **`main.py` の全体 QSS（`QWidget { background-color: #1e1e1e; }`）がダイアログにも降りている。**
   スタイルシートで塗られた viewport の**上に重なる** `WA_StyledBackground` の子は、
   ブラシの解決順によって未初期化の下地が出ることがある
3. **polish 前に `show()` している。** v01 は `setStyleSheet` → `setParent(viewport)` →
   `setFixedHeight(sizeHint())` → `raise_()` → `show()` の順で、
   レイアウトが 1 度も走っていない状態でジオメトリを決めて表示している
4. **High-DPI。** `AA_EnableHighDpiScaling` 下で viewport の子を `setGeometry` で毎フレーム動かすと、
   devicePixelRatio の端数で塗り残しが出ることがある

**v02 でこの 4 つが全部消える理由**：見出しバーは**普通のレイアウトの中の普通のウィジェット**になる。
viewport の子ではないので重ならず、`setGeometry` もされず、`show()` はレイアウトが決めてから走る。
これは `ui/adjacent_load_dialog.py` の見出しが今も正常に出ているのとまったく同じ置き方。

### 2.2 sticky をやめると何が消えるか

| v02（sticky 方式、前案）で必要だったもの | この案 |
|---|---|
| `paintEvent` で delegate を呼んで帯を描く | **不要** |
| 純関数 `_sticky_y` と押し上げの計算 | **不要** |
| `scrollContentsBy` の上書き（blit の残像対策） | **不要** |
| 帯の上のクリック・ホバーを飲む 4 つのイベント上書き | **不要** |
| `scrollTo` の上書き（現在行が帯の下に隠れない） | **不要** |
| `visualRect().isValid()` / 行高の実測まわりの注意点 3 つ | **不要** |
| `ScrollPerPixel` 必須・`uniformRowHeights` 前提 | **任意**（速度のために付けるだけ） |
| デリゲート（見出し行だけ帯＋▾▸＋太字） | **不要**（見出しはウィジェット、一覧は素の `QStyledItemDelegate`） |

`ui/select_pane.py` はおよそ **150 行**、`export_dialog.py` は **110 行**。
sticky 方式（約 280 行＋注意点 15 個）と比べて、**読む人が覚えることが一段減る**。

さらに、要件そのものが良くなる点が 3 つある。

- **2 つの見出しが常に同時に見えている。** sticky 方式では上端の 1 本だけだった。
  v01 が「下端ピン留め」で無理やり実現しようとしていたことが、構造的に満たされる
- **`Tree` を探すのに `Source` を全部スクロールしなくてよい。** 一覧が別々なので、
  ソースが何百件あっても `Tree` 側のスクロールは独立している
- **配分をユーザーが決められる。** ソースを主に見たい人と個体を主に見たい人で最適が違う

### 2.3 設計案の比較

| 案 | 見出しの固定 | 実装量 | ホイール/クリップ | 2 つの見出しの同時可視 | 判定 |
|---|---|---|---|---|---|
| ① `QScrollArea` ＋ 浮かせた見出し（v01） | `setGeometry` を毎スクロール | 大 | 転送コードが要る／実際に壊れた | 上下ピン留めで無理やり | ✗ |
| ② 1 本の `QTreeView` ＋ `paintEvent` で sticky 帯 | 自前描画 | 中（注意点 15 個） | ◎ | 上端の 1 本だけ | △ |
| ③ **`QSplitter` ＋ ペインごとの見出しバー ＋ `QListView`** | **レイアウトが固定する（コード 0 行）** | **小** | ◎（そもそも重なっていない） | **◎ 常に両方** | **◎ 採用** |
| ④ `QHeaderView` | 列／行の見出し専用で、セクションという概念が無い | - | - | - | ✗ |
| ⑤ `QQuickWidget` ＋ QML `ListView`（`section.delegate`） | 標準機能で sticky | 大（導入コスト） | ◎ | 上端の 1 本だけ | ✗ |
| ⑥ `QToolBox` / `QTabWidget` | 見出しは固定される | 小 | ◎ | **✗ 片方しか見えない**（一括チェックのために切り替えが要る） | ✗ |

**③ を採る決め手**：要件のうち「sticky」「クリッピング」「ホイール」「同期」の 4 つが
**実装項目ではなくレイアウトの帰結になる**こと。書かなかったコードは壊れない。

**② を残しておく価値**：グループが 3 つ以上に増えたら、`QSplitter` は
1 ペインあたりが狭くなって破綻する。そのときは ② に戻る。旧案の全文は
`docs/export_select_header_sticky_alt.md` に退避してある（§10）。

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
  `eventFilter`（viewport・一覧コンテナの `Resize`）/ `showEvent` ＋ `QTimer.singleShot(0)`
- チェック状態の実体は `_source_checkboxes` / `_tree_checkboxes` / `_group_checkboxes` の
  **3 つの辞書**に分かれていて、`_sync_group_headers` が毎回手で突き合わせている
- 行あたり `QWidget` + `QHBoxLayout` + `QCheckBox` + `_ColorSwatch` + `QLabel` の **5 ウィジェット**。
  個体 1000 件なら 5000 個

### 3.2 借りられる先例

| 借りるもの | 場所 | v02 での使い道 |
|---|---|---|
| `QStandardItemModel` に `setCheckable` / `setIcon` で行を積む | `LoadedTreeView._build_folder` | `_GroupPane` の一覧 |
| `_swatch_icon`（色ごとに `QIcon` をキャッシュ） | `LoadedTreeView._swatch_icon` | 行の色見本 |
| `_QSS` でビューの背景を**明示**する | `loaded_tree._QSS` | 全体 QSS に埋もれないため（§5 の 11） |
| 見出しバーの色（`#333` / `#ccc` / 太字） | `right_panel._section_label` / `loaded_tree._FOLDER_BG` | 見出しバーの見た目を右パネルと揃える |
| `clicked` で受けて `setCheckState` からの再入を避ける | `export_dialog._on_group_header_clicked`（v01） | そのまま流用（§5 の 8） |
| session-only の既定値をクラス変数で持つ | `AdjacentLoadDialog` の距離 5.0m | 分割位置の記憶（§4.7） |

### 3.3 `ui/widgets.py: _group_check_state`（変更なし）

```python
def _group_check_state(flags: list[bool]) -> Qt.CheckState:
    # 空 → Unchecked / 全部 True → Checked / 混在 → PartiallyChecked
```

`QApplication` 不要の純関数で `tests/test_export_group_check.py` に既存テストがある。
**そのまま使う**（`ui/select_pane.py` から import する）。

### 3.4 `main.py` の全体 QSS

```python
self.setStyleSheet("""
    QMainWindow, QWidget { background-color: #1e1e1e; color: #ddd; }
    ...
""")
```

`ExportSelectionDialog` は `parent=MistApp` で作られるので**この QSS が降りてくる**。
`loaded_tree.py` / `project_tree.py` はこれを前提に自分の `_QSS` でビューの背景を明示している。
v02 も同じにする。

### 3.5 ドキュメント側の既存記述（直す対象）

| ファイル | 行あたり | 内容 |
|---|---|---|
| `CLAUDE.md` | 393〜412 | `export_dialog.py` の説明。`_add_group_header` / `_sticky_positions` / `_reposition_headers` / 浮かせ方式の記述が全部古くなる |
| `CLAUDE.md` | 276〜283 | `_section_label` の「`export_dialog.py` も import している」記述 → `adjacent_load_dialog.py` だけになる |
| `CLAUDE.md` | 352〜355 | `_group_check_state` の「`export_dialog.py` の見出し用」記述 → 参照先を `ui/select_pane.py` に |
| `README.md` | 60〜72 | `ui/` のツリー。`select_pane.py` を足し、`export_dialog.py` の 1 行説明を更新 |
| `ui/right_panel.py` | 103〜109, 203〜214 | `_section_label` の docstring。`export_dialog.py` への言及を外す（**関数は消さない**） |

---

## 4. 実装

### 4.1 全体像

新しいファイル **`ui/select_pane.py`**（新規・約 150 行）と、薄くなった
**`ui/export_dialog.py`**（約 110 行）の 2 本。

```
ui/select_pane.py
  GroupSpec         dataclass（key / title / names / colors）
  _split_sizes      純関数（QApplication 不要 → tests/ で検証）
  _GroupPane        QWidget：見出しバー ＋ QListView ＋ QStandardItemModel

ui/export_dialog.py
  ExportSelectionDialog   QDialog：QSplitter に _GroupPane を並べ、結果を読むだけ
```

```
QDialog
 └ QVBoxLayout
    ├ QSplitter(Qt.Vertical)                     ← ぐりぐり動かす境界
    │   ├ _GroupPane("source")                   ← QWidget
    │   │   └ QVBoxLayout(margins=0, spacing=0)
    │   │       ├ 見出しバー QWidget  (#333, 固定高)   ← スクロールしない
    │   │       │   └ QHBoxLayout: QCheckBox(3状態) + QLabel(太字) + stretch
    │   │       └ QListView (stretch=1)               ← ここだけスクロールする
    │   └ _GroupPane("tree")                     ← 同じ作り
    └ QDialogButtonBox (OK / Cancel)
```

**見出しがスクロール領域の外にある**——これがこの設計のすべて。
「スクロールに追従させる」「クリップする」「ホイールを転送する」「状態を同期する」は
どれも**書くコードが無い**。

### 4.2 `_GroupPane`：見出しバー

```python
_HEADER_BG = "#333"      # ui/loaded_tree.py: _FOLDER_BG と同色
_HEADER_FG = "#ccc"

        self._check = QCheckBox()
        self._check.setTristate(True)      # ■（一部選択）を出すため
        self._check.setToolTip("このグループをまとめて選択 / 解除")
        self._check.clicked.connect(self._on_header_clicked)   # ← clicked（§5 の 8）

        label = QLabel(spec.title)
        label.setStyleSheet(f"font-weight: bold; color: {_HEADER_FG};")

        self._header = QWidget()
        self._header.setStyleSheet(f"background-color: {_HEADER_BG};")
        h = QHBoxLayout(self._header)
        h.setContentsMargins(0, 4, 6, 4)   # 左は align_header() が実測値に差し替える
        h.setSpacing(4)
        h.addWidget(self._check)
        h.addWidget(label)
        h.addStretch()
        self._header.setFixedHeight(self._header.sizeHint().height())
```

`_section_label` は**使わない**。あれは `leading` を渡すと左マージンを 0 に固定する作りで、
ここで要る「行のチェックボックスに合わせた実測マージン」と噛み合わないため
（`_section_label` 自体は `adjacent_load_dialog.py` のために残す、§5 の 10）。

### 4.3 `_GroupPane`：一覧（`QListView`）

```python
        model = QStandardItemModel(self)
        for ident, name in spec.names.items():
            it = QStandardItem(name)
            it.setEditable(False)
            it.setCheckable(True)
            it.setCheckState(Qt.Checked)                    # 既定は全部チェック（v01 と同じ）
            it.setIcon(self._swatch_icon(spec.colors[ident]))   # 色見本は QIcon
            it.setData(ident, _ROLE_IDENT)
            model.appendRow(it)
        model.itemChanged.connect(self._on_item_changed)

        self._view = QListView()
        self._view.setModel(model)
        self._view.setUniformItemSizes(True)               # 行数が多いときの描画コスト
        self._view.setIconSize(QSize(12, 12))
        self._view.setTextElideMode(Qt.ElideRight)
        self._view.setSelectionMode(QListView.NoSelection)
        self._view.setEditTriggers(QListView.NoEditTriggers)
        self._view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setVerticalScrollMode(QListView.ScrollPerPixel)
        # 縦を Ignored にして、一覧が「最低 1 行ぶん」を主張しないようにする。
        # これが無いと、ペインを見出しの高さまで畳んだとき一覧が見出しに重なる（§5 の 1）
        self._view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self._view.setMinimumHeight(0)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._header)
        lay.addWidget(self._view, 1)
        self.setMinimumHeight(self._header.height())    # 見出しだけ残して畳める（§5 の 2）
```

**行のチェックの処理は 1 行も書かない。** `QStyledItemDelegate.editorEvent` が
`ItemIsUserCheckable` の付いた項目のインジケータ押下と Space キーを標準で処理する。

色見本のキャッシュは `ui/loaded_tree.py: _swatch_icon` をそのまま持ってくる。

### 4.4 見出しと行のチェックボックスの左端をそろえる

```python
    def align_header(self):
        """見出しのチェックボックスの左端を、一覧の行のチェックボックスに合わせる。
        行のインジケータ位置はスタイル依存（Fusion では 3px）なので**実測する**。
        ダイアログの `showEvent` から呼ぶ（レイアウトが決まってからでないと測れない）。"""
        model = self._view.model()
        if model.rowCount() == 0:
            return
        opt = QStyleOptionViewItem()
        opt.initFrom(self._view)
        opt.rect = self._view.visualRect(model.index(0, 0))
        opt.features = QStyleOptionViewItem.HasCheckIndicator
        x = self._view.style().subElementRect(
            QStyle.SE_ItemViewItemCheckIndicator, opt, self._view).left()
        lay = self._header.layout()
        m = lay.contentsMargins()
        lay.setContentsMargins(max(x, 0), m.top(), m.right(), m.bottom())
```

v01 が「スペーサの実測値をそのまま使う」（同 §3.4）ことで左端をそろえていたのと同じ発想。
決め打ちの定数を書かないので、スタイルやフォントが変わっても勝手に追従する。

### 4.5 チェック状態

状態の置き場所は**モデルの `CheckStateRole` ただ 1 つ**。
v01 の 3 つの辞書（`_source_checkboxes` / `_tree_checkboxes` / `_group_checkboxes`）は消える。

```python
    def _on_item_changed(self, _item):
        """行のチェックが変わったら見出しの 3 状態を引き直す。"""
        if self._syncing:
            return
        self._sync_header()

    def _sync_header(self):
        model = self._view.model()
        flags = [model.item(r).checkState() == Qt.Checked for r in range(model.rowCount())]
        self._check.setCheckState(_group_check_state(flags))
        # setCheckState は clicked を出さないので _on_header_clicked へは戻らない（§5 の 8）

    def _on_header_clicked(self, _checked=False):
        """全部チェック済みなら全解除、そうでなければ全選択（3 状態への巡回はしない）。

        `blockSignals` で囲むのは、行数ぶんの `dataChanged` を 1 本にまとめるため。
        ただし `itemChanged` の本数は減らない
        （`docs/export_select_all_speed_plan.md` §2.3）。
        `finally` で必ず戻すこと（§5 の 7）。"""
        model = self._view.model()
        n = model.rowCount()
        if n == 0:
            return
        target = Qt.Unchecked if all(model.item(r).checkState() == Qt.Checked
                                     for r in range(n)) else Qt.Checked
        self._syncing = True
        try:
            model.blockSignals(True)
            try:
                for r in range(n):
                    model.item(r).setCheckState(target)
            finally:
                model.blockSignals(False)
            model.dataChanged.emit(model.index(0, 0), model.index(n - 1, 0),
                                   [Qt.CheckStateRole])
        finally:
            self._syncing = False
        self._sync_header()
```

（この一括チェックが `O(n²)` でフリーズしていた不具合とその修正は
`docs/export_select_all_speed_plan.md` §5.1 を参照。上のコードは修正後のもの）

### 4.6 `QSplitter`

```python
        self._splitter = QSplitter(Qt.Vertical)
        self._splitter.setChildrenCollapsible(False)   # 完全に消えるのは行き過ぎ
        self._splitter.setHandleWidth(5)
        for spec in specs:
            self._splitter.addWidget(_GroupPane(spec, self))
```

`setChildrenCollapsible(False)` と `_GroupPane.setMinimumHeight(見出し高)` は**セット**。
前者だけだとペインは `minimumSizeHint` までしか縮まず、後者だけだと 0 まで消える。
2 つ揃って初めて「**見出しバーだけ残して畳める**」になる（§5 の 2）。

```python
_QSS = """
QListView { background-color: #1e1e1e; border: none; outline: none; }
QListView::item { padding: 1px 0; }
QSplitter::handle:vertical { background-color: #444; height: 5px; }
QSplitter::handle:vertical:hover { background-color: #4a9eff; }
"""
```

ハンドルの色を書かないと、暗い背景では境界がどこにあるか分からず
「ぐりぐり動かせる」ことに気づけない（§5 の 13）。hover の `#4a9eff` は
`right_panel._GroupHeader` のアクセント色と同じ。

### 4.7 初期の分割と記憶

```python
def _split_sizes(ideals: list[int], floors: list[int], total: int) -> list[int]:
    """`QSplitter.setSizes` に渡す初期の高さを決める（`QApplication` 不要）。

    `ideals` : そのペインの中身が全部入りきる高さ（見出し＋全行）
    `floors` : そのペインに最低限渡したい高さ（見出し＋3 行）
    `total`  : スプリッタの高さ

    規則：
      * 全部入りきるなら**必要なだけ**渡し、余りは `ideals` が最大のペインへ。
        ソースが 3 件・個体が 500 件のとき、件数比で機械的に割ると
        ソース側が 1 行しか見えないという残念な初期状態になるのを避ける
      * 入りきらないなら `ideals` の比で割り、`floors` を下回らせない
        （`QSplitter` 側で総和が合わなければ Qt が調整する）
    """
    if not ideals:
        return []
    if sum(ideals) <= total:
        sizes = list(ideals)
        sizes[ideals.index(max(ideals))] += total - sum(ideals)
        return sizes
    s = sum(ideals) or 1
    return [max(total * v // s, f) for v, f in zip(ideals, floors)]
```

```python
class ExportSelectionDialog(QDialog):
    _split_sizes_memo: list[int] | None = None   # セッション内だけ覚える。永続化しない

    def showEvent(self, event):
        """レイアウトが決まってからでないと、行の高さもスプリッタの高さも測れない。"""
        super().showEvent(event)
        if self._laid_out:                # showEvent は複数回来る（§5 の 5）
            return
        self._laid_out = True
        for pane in self._panes.values():
            pane.align_header()
        memo = ExportSelectionDialog._split_sizes_memo
        if memo and len(memo) == self._splitter.count():
            self._splitter.setSizes(memo)
        else:
            panes = list(self._panes.values())
            self._splitter.setSizes(_split_sizes([p.ideal_height() for p in panes],
                                                 [p.floor_height() for p in panes],
                                                 self._splitter.height()))
```

`splitterMoved` の接続は **`__init__` で 1 回だけ**（`showEvent` に書くと多重接続になる、§5 の 6）：

```python
        self._splitter.splitterMoved.connect(
            lambda *_: setattr(ExportSelectionDialog, "_split_sizes_memo", self._splitter.sizes()))
```

### 4.8 `ExportSelectionDialog`

```python
    def __init__(self, parent, source_names, source_colors, tree_names, tree_colors):
        super().__init__(parent)
        self.setWindowTitle("出力する点群を選択")
        self.setStyleSheet(_QSS)
        self._laid_out = False
        self._panes: dict[str, _GroupPane] = {}
        specs = []
        if source_names:
            specs.append(GroupSpec("source",
                                   f"Source ({len(source_names)}, unclassified only)",
                                   source_names, source_colors))
        if tree_names:
            specs.append(GroupSpec("tree", f"Tree ({len(tree_names)})",
                                   tree_names, tree_colors))
        ...   # スプリッタ・ボタン・resize(300, 500)

    def selected_source_ids(self) -> list[int]:
        pane = self._panes.get("source")
        return pane.checked_ids() if pane else []

    def selected_tree_ids(self) -> list[int]:
        pane = self._panes.get("tree")
        return pane.checked_ids() if pane else []

    @staticmethod
    def get_selected_ids(parent, source_names, source_colors, tree_names, tree_colors):
        ...   # 中身は現状のまま。1 行も変えない
```

グループが 0 件ならペインを作らないので、`checked_ids` が空リストを返して辻褄が合う
（片方しか行が無い場合、v01 §3.5 と同じ扱い）。

### 4.9 新しい画面

```
┌──────────────────────────────────┐
│ ■ Source (12, unclassified only) │ ← 動かない見出しバー（#333・太字）
├──────────────────────────────────┤
│ ☑ ■ src_001                      │ ▲
│ ☑ ■ src_002                      │ ║ ここだけ独立にスクロール
│ ☐ ■ src_003                      │ ▼
╞══════════════════════════════════╡ ← ドラッグで上下の配分を変える（hover で青）
│ ☑ Tree (34)                      │ ← 常に見えている。畳んでもこの行は残る
├──────────────────────────────────┤
│ ☑ ■ tree_001                     │ ▲
│ ☑ ■ tree_002                     │ ║ こちらも独立にスクロール
│ ☑ ■ tree_003                     │ ▼
└──────────────────────────────────┘
          [ OK ]  [ Cancel ]
```

- 見出しの `■` は 3 状態（☑ 全部・■ 一部・☐ なし）
- 行の `■` は色見本（`QIcon`。ウィジェットではない）
- ハンドルを上端まで動かすと **`Source` の見出しバーだけ**が残り、`Tree` が全画面になる

### 4.10 docstring と文書

1. `ui/select_pane.py` の冒頭に、このアプリの流儀どおり**関数一覧**と
   **「なぜ見出しを浮かせないのか」**（§2.2 の表を 5 行に圧縮）を書く
2. `ui/export_dialog.py` の冒頭 docstring を全面的に書き直す。
   `_sticky_positions` / `_add_group_header` / `_reposition_headers` の説明は全部消える
3. `ui/right_panel.py` の `_section_label`（103〜109 行の一覧と 203〜214 行の docstring）から
   `export_dialog.py` への言及を外す。**関数は消さない**
4. `ui/widgets.py` の `_group_check_state` の docstring の参照先を
   `docs/export_select_header_plan_v02.md` §4.5 に更新
5. `CLAUDE.md` の 3 箇所（§3.5 の表）を書き直し、`ui/` の一覧に `select_pane.py` を足す
6. `README.md` の `ui/` ツリーに `select_pane.py` を足し、`export_dialog.py` の説明を
   「LASエクスポート対象選択ダイアログ（Source / Tree を上下スプリッタで分けた 2 ペイン）」にする
7. `docs/export_select_header_plan.md`（v01）は**消さない**。冒頭に
   「**この計画は実装したが v02 で置き換えた。現行の設計は
   `docs/export_select_header_plan_v02.md` を見ること**」の 2 行を足す

---

## 5. 危ないところ（実装前に押さえる）

1. **ペインを畳むと一覧が見出しバーに重なる。**
   `QListView` は `QAbstractScrollArea` なので、レイアウトに対して「最低 1 行ぶん」の高さを主張する。
   ペインの高さを見出し 1 段まで縮めると、レイアウトは見出し(29px) と一覧(14px) を
   29px に詰め込もうとして**重ねる**（実測：見出し `(0,0,278,29)` に対し一覧 `(0,15,278,14)`）。
   `self._view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)` ＋
   `setMinimumHeight(0)` の**両方**で潰す。**これは実際に踏んだ**（付録 A）。

2. **「見出しだけ残して畳める」は 2 つの設定の組み合わせ。**
   `QSplitter.setChildrenCollapsible(False)` **と**
   `_GroupPane.setMinimumHeight(見出しの高さ)`。
   前者だけならペインは `minimumSizeHint` 止まりで畳みきれず、
   後者だけなら Qt がハンドルを端まで持っていったときにペインごと消える
   （＝一括チェックに手が届かなくなる）。

3. **見出しの高さは `setFixedHeight(sizeHint().height())` で固定する。**
   固定しないと、ペインを縮めたときに見出しバー自身が縮んで文字が切れる。
   固定した高さがそのまま `setMinimumHeight` の値になる（項 2）。

4. **見出しの左マージンは実測する。決め打ちしない。**
   Fusion では行のチェックインジケータの x は 3px だが、スタイル・フォント・
   High-DPI で変わる。`SE_ItemViewItemCheckIndicator`（§4.4）で測る。
   測れるのは**レイアウトが決まってから**なので `showEvent` から呼ぶ。

5. **`showEvent` は複数回呼ばれる。** 最小化からの復帰などでも来る。
   初期分割と `align_header` を毎回やると、ユーザーが動かした配分が戻ってしまう。
   `self._laid_out` フラグで 1 回だけにする。

6. **`splitterMoved` の接続は `__init__` で。**
   `showEvent` の中で `connect` すると表示のたびに重なり、
   同じスロットが 2 回 3 回と呼ばれる（この場合は実害が小さいが、定番の事故）。

7. **`blockSignals(True)` は必ず `finally` で戻す。**
   途中で例外が出たままモデルの信号が止まると、以後チェックしても画面が更新されない
   「静かな死に方」をする。囲んだあと `dataChanged` を**自分で 1 本 emit する**のも忘れない。

8. **見出しのチェックは `clicked` で受ける。`stateChanged` / `toggled` ではない。**
   `clicked` は人の操作（マウス・Space）のときだけ出る。
   `_sync_header` の `setCheckState` では出ないので、そこから `_on_header_clicked` へ
   戻る再入が起きない（v01 §3.1 と同じ理由）。
   併せて、Qt 既定の 3 状態巡回（☐→■→☑→☐）は `_on_header_clicked` の
   2 択ロジックが最後に `setCheckState` で上書きするので表に出ない。

9. **空のグループはペインごと作らない。**
   `source_names` か `tree_names` の片方が空になることがある
   （`MistApp._on_export_points` は**両方空のときだけ**警告して返す）。
   ペインが 1 つだけの `QSplitter` は、ハンドルが無いだけで普通に動く。

10. **`ui/right_panel.py: _section_label` と `ui/widgets.py: _ColorSwatch` を消さない。**
    `ui/adjacent_load_dialog.py` がまだ import している。消すと隣接ロードダイアログが
    `ImportError` で落ちる。実装後に
    `grep -rn "_section_label\|_ColorSwatch" --include=*.py .` で参照が
    `right_panel.py` / `widgets.py` / `adjacent_load_dialog.py` だけになっていることを確認する。

11. **`main.py` の全体 QSS がダイアログにも降りてくる。**
    `QWidget { background-color: #1e1e1e; color: #ddd; }` が当たるので、
    `_QSS` で `QListView` の背景を**明示**する（`loaded_tree.py` / `project_tree.py` と同じ）。

12. **`sizeHintForRow(0)` / `splitter.height()` はレイアウトが済むまで正しくない。**
    `__init__` の中で初期分割を計算すると、スプリッタの高さが 0 のまま割り算することになる。
    必ず `showEvent`（項 5 のフラグ付き）で。

13. **ハンドルに色を付けないと、動かせることに気づけない。**
    Fusion の既定のハンドルは暗い背景でほぼ見えない。`#444` ＋ hover `#4a9eff` ＋
    `height: 5px` を `_QSS` に書く。これは機能ではなく**発見可能性**の問題。

14. **`NoSelection` でもキーボードは動く。**
    `currentIndex` は選択モデルと別なので ↑↓ で動き、Space は
    `QAbstractItemView.keyPressEvent` → `edit(current, AnyKeyPressed)` →
    `QStyledItemDelegate.editorEvent` の経路でチェックが切り替わる（付録 A で確認済み）。

15. **見出しのタイトルは幅 300px では省略されずに切れる。**
    `QLabel` なので `QListView` のような省略記号（…）は付かない。
    `Source (14, unclassified only)` は幅 300px だと右が切れる。
    気になるなら `label.setText(fm.elidedText(...))` を足すか、§10 のとおり件数を分離する。

---

## 6. 却下した案

| 案 | 却下理由 |
|---|---|
| **v01 の黒を直す**（`autoFillBackground` / `WA_StyledBackground` / polish を総当たり） | 黒が直っても、ホイール転送・状態同期・タブ順・リサイズ追従・初期表示・ウィジェット数の問題が残る。原因候補が 4 つある状態で総当たりするのは、直った理由が分からないまま次の環境で再発する典型 |
| **1 本の `QTreeView` ＋ `paintEvent` で sticky 帯を描く**（旧 v02 案） | 設計としては筋が良く、実機検証も通った。が、この案と比べると**注意点が 15 個増えて、見える見出しは 1 本に減る**。グループが 2 つ固定である限り割に合わない。**グループが 3 つ以上に増えたらこちらに戻る**（§10。全文は `docs/export_select_header_sticky_alt.md`） |
| **`QHeaderView`** | 列／行の見出し専用の部品で、「リストの途中に現れるセクション見出し」という概念が無い |
| **`QQuickWidget` ＋ QML `ListView`（`section.delegate`）** | sticky は標準機能で手に入るが、1 ダイアログのために QML のレンダリング経路を持ち込むことになる。vispy の `SceneCanvas` と OpenGL 文脈を共有する不安もあり、Fusion ＋ 既存 QSS と見た目も揃わない |
| **`QToolBox` / `QTabWidget` で Source / Tree を切り替える** | 見出しは固定されるが、**片方しか見えない**。`Tree` を一括解除するのに `Source` を見失う。今回の要件（両方の一括チェックに常に手が届く）を満たさない |
| **行ウィジェット（`QCheckBox` + `_ColorSwatch` + `QLabel`）のまま、スクロール領域だけ 2 本に分ける** | 見出しの問題は解決するが、行あたり 5 ウィジェットはそのまま。個体 1000 件で 5000 ウィジェットを作る現状の重さが残る。`README` の「行ウィジェット方式より 2 桁速い」を捨てる理由が無い |
| **分割位置を `project.json` に永続化する** | 永続層に触らない方針。`AdjacentLoadDialog` の距離と同じく**セッション内だけ**覚える |
| **`ui/loaded_tree.py` と共通の基底クラスを作る** | `docs/loaded_panel_treeview_plan.md` §1.5 と同じ理由。列の数・選択の意味・トグル列の有無が全部違う |

---

## 7. 意図的な妥協

- **グループが 3 つ以上に増えるとこの形は苦しい。** 2 ペインだから成立している。
  増えたら旧 v02（sticky）案に戻る（§10）
- **上下の順は固定**（`Source` が上、`Tree` が下）。入れ替えられるようにはしない
- **分割位置はセッション内だけ。** アプリを再起動すると既定に戻る
- **見出しのタイトルは切れる**（§5 の 15）。v01 も同じだったので実害は変わらない
- **検索・絞り込みは付けない。** 項目が多いときの手当ては「もう一方を畳む」まで
- **`AdjacentLoadDialog` は今回触らない**（`docs/adjacent_select_header_plan.md`）
- **`ExportSelectionDialog` の単体テストは書かない。** `QApplication` が要るため。
  代わりに純関数 2 つ（`_group_check_state` / `_split_sizes`）を pytest で押さえ、
  残りは §9 の手動確認で見る（このリポジトリの既存の方針どおり）

---

## 8. テスト（`tests/test_export_group_check.py` を更新）

`_group_check_state` のテストは**そのまま残す**。`_sticky_positions` のテストを**削除**し、
`ui/select_pane.py: _split_sizes` のテストに置き換える。

```python
from ui.select_pane import _split_sizes

def test_split_sizes_empty():
    assert _split_sizes([], [], 400) == []

def test_split_sizes_one_pane():
    # ペインが 1 つなら全部渡す
    assert _split_sizes([100], [50], 400) == [400]

def test_split_sizes_both_fit():
    # 両方入りきる → 必要なだけ渡し、余りは大きい方へ
    assert _split_sizes([100, 200], [50, 50], 400) == [100, 300]

def test_split_sizes_exactly_fit():
    assert _split_sizes([150, 250], [50, 50], 400) == [150, 250]

def test_split_sizes_proportional():
    # 入りきらない → 必要量の比で割る
    assert _split_sizes([200, 600], [50, 50], 400) == [100, 300]

def test_split_sizes_respects_floor():
    # 比だけで割ると上が 4px になる場面でも、下限は割らない
    sizes = _split_sizes([10, 990], [80, 80], 400)
    assert sizes[0] == 80

def test_split_sizes_total_is_preserved_when_fitting():
    # 入りきる場合は合計が total に一致する（余りを捨てない）
    assert sum(_split_sizes([100, 200], [50, 50], 400)) == 400
```

実行：`pytest tests/test_export_group_check.py -q`

---

## 9. 手動確認

1. `Export LAS` を押す → ダイアログが開き、**上に `Source`、下に `Tree`** のペインが出る
2. **見出しバーが黒くない**（`#333` の帯・太字の文字・3 状態チェックボックスが全部見えている）
3. 見出しのチェックボックスの左端が、下の行のチェックボックスと**縦にそろっている**
4. 上のペインをスクロールしても、**見出しバーは 1 ミリも動かない**。下のペインも影響を受けない
5. 下のペインを独立にスクロールできる。**4 つの見出し／一覧が互いに干渉しない**
6. 境界にカーソルを乗せると**色が変わり（青）**、上下にドラッグすると配分が変わる
7. 境界を上端までドラッグ → **`Source` の見出しバーだけが残り**、その一括チェックは押せる。
   見出しの文字が潰れていない
8. 境界を下端までドラッグ → `Tree` の見出しバーだけが残る
9. 見出しのチェックを押す → そのグループが全解除。もう一度押すと全選択。**もう一方は変わらない**
10. 行を 1 つだけ外す → その見出しが ■（一部選択）になる
11. ダイアログを縦横にリサイズ → 2 つのペインの比が保たれ、見出しバーの高さは変わらない
12. ダイアログを閉じてもう一度開く → **前回動かした分割位置が復元される**。
    アプリを再起動すると既定に戻る
13. ↑↓ で行を移動、Space でチェック。Tab で「上の一括チェック → 上の一覧 → 下の一括チェック →
    下の一覧 → OK → Cancel」と回る
14. 何件か外して OK → 出力される点群が選択どおり。全部外して OK → 従来どおりの挙動
15. ソースだけ／個体だけのプロジェクトで開く → **ペインが 1 つだけ**出て、ハンドルは出ない
16. 個体が 1000 件規模のプロジェクトで開く → **開くのが速い**（v01 との体感差を見る）

---

## 10. 将来の余地（今回はやらない）

- **`AdjacentLoadDialog` を `_GroupPane` に乗せる。**
  `docs/adjacent_select_header_plan.md` は浮かせ方式を前提に書かれているので、
  乗り換えるならあの計画書も作り直す。必要になるのは
  (a) 行の無効化（`setFlags(~Qt.ItemIsEnabled)`）とそれを 3 状態の数から外す、
  (b) 一覧の作り直し（`model.clear()`）、(c) 行の右端に距離／「ロード済み」を出す。
  いずれも `_GroupPane` に引数で足せる範囲。**そのときに初めて足す**
- **グループが 3 つ以上になったら sticky 方式へ。**
  旧案の全文（デリゲート描画・`_sticky_y`・注意点 15 個・実機検証の数値）は
  `docs/export_select_header_sticky_alt.md` にある。そのまま復活させられる
- **絞り込み（インクリメンタルサーチ）。** ペインごとに `QSortFilterProxyModel` を挟むだけ
- **見出しの右端に件数を右寄せで出す**（`ui/loaded_tree.py: _ROLE_COUNT` と同じ手）。
  タイトル文字列から `(12, unclassified only)` を外せば §5 の 15 の切れも解消する
- **分割位置の永続化。** 本当に要るなら、`project.json` ではなく
  `QSettings` かアプリ設定ファイルに置く（永続層には混ぜない）

---

## 11. 実装プロンプト

> `docs/export_select_header_plan_v02.md` に従って、`ExportSelectionDialog` を
> 「`QScrollArea` 1 本＋行ウィジェット＋浮かせた見出し」から
> 「`QSplitter`（縦）で上下 2 ペイン、各ペイン ＝ 固定の見出しバー ＋ 独立した `QListView`」
> に作り直してください。
>
> 手順：
>
> 1. `ui/select_pane.py` を新規作成する（計画書 §4.2〜§4.7）。
>    `GroupSpec`・純関数 `_split_sizes`・`_GroupPane`（見出しバー＋`QListView`＋
>    `QStandardItemModel`＋`align_header`／`ideal_height`／`floor_height`／`checked_ids`）。
>    定数・`_QSS`・`_swatch_icon` は `ui/loaded_tree.py` の書き方に揃える。
>    冒頭 docstring はこのリポジトリの流儀（関数一覧＋設計理由）で書く
> 2. `ui/export_dialog.py` を §4.6〜§4.8 の形に置き換える。
>    `selected_source_ids` / `selected_tree_ids` / `get_selected_ids` の
>    **シグネチャと戻り値は変えない**。`_sticky_positions`・`_add_group_header`・`_make_row`・
>    `_checkboxes_of`・`_on_row_toggled`・`_sync_group_headers`・`_reposition_headers`・
>    `eventFilter` を削除し、`QScrollArea` / `_section_label` / `_ColorSwatch` の import も外す
> 3. **`ui/right_panel.py: _section_label` と `ui/widgets.py: _ColorSwatch` は消さない**
>    （`ui/adjacent_load_dialog.py` がまだ使う）。docstring から `export_dialog.py` への
>    言及だけ外す（§4.10 の 3）
> 4. `tests/test_export_group_check.py` を §8 のとおり更新する
>    （`_group_check_state` のテストは残し、`_sticky_positions` のテストを `_split_sizes` に差し替え）
> 5. `CLAUDE.md`（3 箇所）・`README.md`（`ui/` ツリー）・`docs/export_select_header_plan.md`
>    （冒頭に v02 への差し替え注記）を §4.10 のとおり更新する
> 6. `pytest tests/ -q` が通ることを確認する
>
> 実装中は計画書 §5「危ないところ」を必ず読むこと。特に
> **一覧の `setSizePolicy(Expanding, Ignored)`（畳んだとき見出しに重なる）**、
> **`setChildrenCollapsible(False)` ＋ ペインの `setMinimumHeight` はセット**、
> **`showEvent` は複数回来るのでフラグで 1 回に**、
> **見出しの左マージンは実測**、
> **見出しのチェックは `clicked` で受ける**の 5 点は、
> 落とすとそれぞれ別の形で「見た目は動いているのに壊れている」状態になる。
>
> `core/` と永続層には一切触らないこと。`main.py` も変更しないこと。

---

## 付録 A. プロトタイプでの検証結果

計画を書いたあと、**§4 のコードをそのまま写した約 230 行のプロトタイプ**を
PyQt5 5.15（Qt 5.15、Fusion、`QT_QPA_PLATFORM=offscreen`）で動かし、
`main.py` と同じ全体 QSS をダイアログに当てた状態で確認した。
行は Source 14 件・Tree 40 件、ダイアログは 300×500（スプリッタの高さ 443px）。

| 確認したこと | 結果 |
|---|---|
| **見出しバーが黒くならないか** | **ならない。** `#333` の帯・太字の `#ccc` の文字・3 状態チェック・色見本がすべて正しく描かれた |
| 見出しと行のチェックボックスの左端 | `SE_ItemViewItemCheckIndicator` の実測値は **3px**（Fusion）。両ペインとも一致 |
| 初期の分割（14 件 / 40 件） | `ideal = [381, 1031]`（どちらも入りきらない）→ 比で `[118, 320]`。下限 `floor`（見出し＋3 行 = 104）は下回らない |
| `Source` を畳む | `[29, 409]`。**見出しバー（29px）だけが残り**、一括チェックは押せる |
| `Tree` を畳む | `[409, 29]`。同じ |
| 一括トグル | 40 件 → 0 件 → 40 件。`blockSignals` ＋ 1 本の `dataChanged` で描画も追従 |
| 行 → 見出しの 3 状態 | 1 件だけ外す → 見出しが `PartiallyChecked`（= 1）。**もう一方のペインは変わらない** |
| `NoSelection` でのキーボード | ↑↓ で `currentIndex` が動き、Space でチェックが切り替わった |

**実際に踏んだ落とし穴**（§5 の 1 として本文に足した）：
ペインを見出しの高さ（29px）まで畳んだとき、はじめの実装では
見出し `(0, 0, 278, 29)` に対して一覧が `(0, 15, 278, 14)` と**重なった**。
`QListView` が `QAbstractScrollArea` として「最低 1 行ぶん」の高さを主張するため。
`setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)` と `setMinimumHeight(0)` の
両方を入れると一覧は `(0, 29, 278, 0)` になり、見出しだけがきれいに残る。

プロトタイプ本体は `export_split_prototype.py` として別途手元にある
（**リポジトリには入れない**。`QT_QPA_PLATFORM=offscreen python3 export_split_prototype.py` で
上表の数値と PNG が再現でき、`--gui` を付けると実画面で触れる）。
