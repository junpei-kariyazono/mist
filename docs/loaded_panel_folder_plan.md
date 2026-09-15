# 「ロード済み」パネルを「フォルダ＋アイテム」構造に変える

> 本計画の行ウィジェット＋`QScrollArea`という本体は、`docs/loaded_panel_treeview_plan.md`で
> `QTreeView`（`ui/loaded_tree.py: LoadedTreeView`）に置き換わった。以下は経緯の記録として残す。

右パネル下段の「ロード済み」グループ（表示制御＝eye / lock / 色を集約したパネル。
会話では「ディスプレイパネル」と呼ばれている）の中身を、`Source` / `Tree` の
**2 つのフォルダ**と、その中にインデントして並ぶアイテム行に組み替え、
列ヘッダーを **1 本に共通化**するための計画。

「プロジェクト」グループに対して先に行った同じ改修（`docs/project_panel_folder_plan.md`、
実装済み）の続きで、`docs/project_panel_folder_plan.md` §8「将来の余地」に挙げていた項目である。

- 対象ブランチ: 作業ツリーで直接編集し、コミットは人間が行う
- **データ構造・永続層には一切触らない。**
- 変更は `ui/right_panel.py` / `ui/widgets.py` / `main.py` の 3 本とドキュメント 4 本
- **「プロジェクト」グループのレイアウトは変えない。** 触れるのは列ヘッダーの
  マージン計算を共通ヘルパーに差し替える 1 箇所だけ（§4.4、見た目は変わらない）
- グループ見出しの表記は **「ロード済み」のまま**変えない

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 対象 | 右パネル下段の「ロード済み」グループ。見出しの文字列は**変えない** |
| `Source` / `Tree` の位置づけ | **フォルダ見出し行**（`▾`/`▸` ＋ アイコン ＋ 名前 ＋ 件数）。プロジェクト側と同じ `_FolderHeader` を使い回す |
| 内側の `QSplitter` | **廃止**。2 フォルダを 1 つの `QScrollArea` に縦に流す |
| 列ヘッダー | **Source / Tree 共通で 1 本**。スクロール領域の外・上端に固定 |
| ヘッダーの列 | `[lock枠] [eye] [色枠] Name / Prog.`。行の lock / eye / 色見本の**真上**に来るよう揃える |
| 全表示 eye | **共通ヘッダーに 1 つだけ**。Source と Tree をまとめて表示 / 非表示にする |
| シグナル | `sig_source_all_visible` ＋ `sig_tree_all_visible` を **`sig_all_visible(bool)` 1 本に統合**（`main.py` のハンドラも 1 本に） |
| ソート | プロジェクト側と同じ `Name` / `Prog.` のクリックソートを**新設**。ソート状態はプロジェクト側とは**独立**に持つ |
| Tree の並び | 現状の「dict の挿入順」をやめ、ソートに従う（現状の不具合の解消も兼ねる） |
| 2 列目 | `Prog.`（未分類 %）のみ。Tree 行には値が無い（プロジェクト側と同じ扱い、§5） |
| フォルダの折り畳み | **できる**。初期は両方展開。**永続化しない** |
| Identify でのスクロール | 畳んだフォルダは**自動で開いてから**上端までスクロールする（§5） |
| 「すべてアンロード」ボタン | 現状どおりスクロール領域の下に置く |
| `_section_label` | 使う場所が無くなるので**削除**する |
| 行の中身・操作 | 現行のまま（lock / eye / 色見本 / 名前クリックのハイライト / 右クリックメニュー / インライン改名） |
| テスト | 追加しない。オフスクリーンで実測して報告する |

### 変更前後の見た目

```
▼ 変更前                              ▼ 変更後
├ ▾ ロード済み ─────  [Advance] ┤    ├ ▾ ロード済み ─────  [Advance] ┤
│ ■ Source                      │    │ 🔒 👁 ■  Name          Prog. │ ← 共通ヘッダー1本
│  🔒 👁 ■ Name         Prog.   │    │ ────────────────────────────  │   （eyeは全表示トグル）
│  🔒 👁 ■ src_001      12.3%   │    │ ■ ▾ Source                 3 │ ← フォルダ
│ ══════ QSplitter ═════════    │    │   🔒 👁 ■ src_001    12.3%   │ ←   アイテム
│ ■ Tree                        │    │ ■ ▾ Tree                  12 │ ← フォルダ
│  🔒 👁 ■                      │    │   🔒 👁 ■ tree_001           │
│  🔒 👁 ■ tree_001             │    │   🔒 👁 ■ tree_002           │
│ [すべてアンロード]             │    │ [すべてアンロード]             │
└───────────────────────────────┘    └───────────────────────────────┘
```

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 「プロジェクト」側（実装済み・今回の手本）

`docs/project_panel_folder_plan.md` の実装が入っており、次の部品が既にある。
**今回はこれらを再利用する。**

- `_ITEM_INDENT = 14` / `_CONTENT_MARGIN = 2`（モジュール定数）
- `_FolderHeader(_ClickableRow)` … `▾`/`▸` ＋ SVG アイコン ＋ 太字ラベル ＋ 右端の件数。
  `set_expanded()` / `set_count()` を持つ。**そのまま流用できる**
- `RightPanel._set_folder_expanded(folder, items, expanded)` … `staticmethod`。
  `items.setVisible()` と `folder.set_expanded()` を呼ぶだけ。**そのまま流用できる**
- `_make_project_body` … スクロール領域を先に作り、そのスクロールバー幅を
  `_make_project_column_header` に渡してから列ヘッダーを組む、という順序
- `_make_project_column_header` … 左右マージンを
  `_CONTENT_MARGIN + 2 + _ITEM_INDENT` / `_CONTENT_MARGIN + 2 + scrollbar_width`
  で組み、`Qt.ScrollBarAlwaysOn` と組み合わせて列を 0px で揃えている
- `_sort_field` / `_sort_ascending` ＋ `_update_project_header_labels` /
  `_on_name_header_clicked` / `_on_metric_header_clicked` / `_resort_project_rows`

### 2.2 「ロード済み」側（未着手・今回の対象）

```
_make_loaded_group() → container
└ QVBoxLayout(margins 0, spacing 0)
   ├ _GroupHeader("ロード済み", right_widget=Advance)        ← self._loaded_header
   └ body(QWidget)  stretch=1                                ← self._loaded_body
      └ QVBoxLayout
         ├ inner = QSplitter(Qt.Vertical)  setSizes([200,200])     ★廃止する
         │  ├ _make_loaded_source_section()
         │  │   ├ _section_label("Source", "ti-cloud.svg")         ★_FolderHeaderへ
         │  │   ├ header(lock枠 / _source_eye_all / 色枠 / Name / Prog.)  ★共通化する
         │  │   ├ _make_separator()
         │  │   └ QScrollArea → _loaded_source_container / _loaded_source_layout
         │  │                   （self._loaded_source_scroll に保持）
         │  └ _make_loaded_tree_section()
         │      ├ _section_label("Tree", "ti-tree.svg")
         │      ├ header(lock枠 / _tree_eye_all / 色枠 / addStretch)
         │      ├ _make_separator()
         │      └ QScrollArea → _loaded_tree_container / _loaded_tree_layout
         │                      （self._loaded_tree_scroll に保持）
         └ btn_row（「すべてアンロード」）
```

押さえておくべき事実:

- 行は `ui/widgets.py` の `_make_list_row(lock_toggle, toggle, label_text, swatch,
  extra_text, on_name_click, on_name_change)`。`contentsMargins(0, 0, 0, 0)` で、
  中身は `lock(20px)` → `eye(20px)` → `swatch(14px)` → 名前 → 補足テキスト。
  **`grep` した結果、この関数の呼び出し元はロード済みパネルの 2 箇所だけ**
- `_section_label` の呼び出し元も**この 2 箇所だけ**。プロジェクト側は `_FolderHeader` に
  移行済みなので、今回の変更で**使う場所が無くなる**
- `update_loaded_sources` は名前順にソートしているが、
  **`update_loaded_trees` は `tree_names.items()` をそのまま回しており順序が不定**
  （dict の挿入順＝`TreeStore` が個体を持っている順）。今回のソート新設で一緒に直る
- ロード済み側は**引数を控えていない**（プロジェクト側の `_last_project_*_args` に相当する
  ものが無い）。ヘッダークリックで並べ替え直すには、これを足す必要がある
- `_update_loaded_buttons_enabled` は `_loaded_source_rows` / `_loaded_tree_rows` の
  大きさだけで判断しているので、レイアウトの形には依存しない。**変更不要**
- `set_highlight` → `_scroll_row_to_top(scroll, rows, obj_id)` が
  `docs/identify_scroll_plan.md` の実装。**「行は `scroll.widget()` の直接の子なので
  `row.y()` がそのまま使える」という前提（同 §2.3）が、今回の変更で崩れる**（§3.1）

---

## 3. オフスクリーンで実測して確かめた挙動

`QT_QPA_PLATFORM=offscreen` の PyQt5 で、提案どおりの構造（フォルダ見出し ＋
アイテム入れ物 ＋ 1 つのスクロール領域）を組んで測った。

### 3.1 `row.y()` はもう使えない ― Identify のスクロールが壊れる

いまの `_scroll_row_to_top` は `row.y()` を「スクロール領域のコンテナ内の縦オフセット」
として使っている。フォルダ化すると行は**フォルダの入れ物ウィジェットの子**になるので、
`row.y()` はその入れ物の中での位置しか返さなくなる。

Source 20 件 ＋ Tree 20 件で測った結果:

| 行 | `row.y()` | 実際のコンテナ内オフセット | 差 |
|---|---|---|---|
| Source の 6 行目 | 115 | 143 | 28px |
| Tree の 6 行目 | 115 | **629** | **514px** |

Source 側は「フォルダ見出し 1 本ぶん」だけずれ、Tree 側は「Source フォルダまるごと」ぶん
ずれる。**`row.mapTo(scroll.widget(), QPoint(0, 0)).y()` に置き換える必要がある**
（置き換え後は展開済みの行が上端から 2px ＝ レイアウトの上マージンぶんに収まることを実測で確認）。

### 3.2 畳んだフォルダを開いた直後はスクロールバーの range が古い

Identify のヒット行が畳んだフォルダの中にあったとき、
「開く → すぐスクロール」を素直に書くと**動かない**。

Tree フォルダを畳んだ状態から開き、直後に `setValue()` した結果:

| 時点 | `inner.height()` | `inner.sizeHint().height()` | `scrollbar.maximum()` |
|---|---|---|---|
| 畳んだ状態（イベント処理済み） | 514 | 514 | 214 |
| 開いた直後（何もしない） | 514 | **974** | **214** ← 古いまま |
| その後イベントを回した後 | 974 | 974 | 674 |

`setValue(420)` は古い `maximum` の **214 にクランプされ、しかもその後 range が
広がっても値は戻らない**（行は上端から 576px ずれた位置に残る）。
`QScrollArea` は `widgetResizable` のとき、子の `LayoutRequest` を**ポストされた
イベント経由**で受けてから中身をリサイズするため、同じ関数の中で続けて測っても間に合わない。

対策を 3 つ試した:

| 対策 | range が更新されるか | 結果 |
|---|---|---|
| A. `scroll.widget().adjustSize()` を挟む | **する**（max=674） | **採用**。同期的に効く |
| B. `QApplication.sendPostedEvents(inner, QEvent.LayoutRequest)` | しない（max=214 のまま） | 却下 |
| C. `QTimer.singleShot(0, ...)` でスクロールだけ次のループへ | する（max=674） | 動くが非同期になる（§6） |

**A を採る。** `adjustSize()` は展開済みのフォルダに対して呼んでも無害で、
通常時（畳んでいない行）の着地位置は従来どおり上端から 2px のままだった。

なお、末尾付近の行が上端まで来ない（`QScrollBar` が下端で丸める）のは
`docs/identify_scroll_plan.md` §6 に既にある既知の挙動で、今回も変わらない。

### 3.3 共通ヘッダーの列合わせ ― 行のマージンが 0 なので式が変わる

プロジェクト側の行（`_make_project_row`）は左右マージンが 2px だが、
ロード済み側の行（`_make_list_row`）は **0px** である。したがって列ヘッダーの
左右マージンは次になる（`Qt.ScrollBarAlwaysOn` でバー幅を固定するのは同じ）。

```
左 = _CONTENT_MARGIN + 0 + _ITEM_INDENT
右 = _CONTENT_MARGIN + 0 + スクロールバー幅
```

この式で組んだ結果、行が 3 件（バーが不要な量）でも 40 件（バーが要る量）でも、
**`Prog.` の右端・`Name` の左端・eye の左端すべてが 0px で揃った**。

ヘッダーと行でマージンの値が違うのは事故のもとなので、
**式そのものをモジュール関数に切り出し、プロジェクト側もそれを使うようにする**（§4.4）。

---

## 4. ファイル別の変更

### 4.1 `ui/widgets.py` — `_make_list_row` にインデントを足す

`_ITEM_INDENT` は `ui/right_panel.py` 側の定数なので、`widgets.py` には数値を持ち込まず
引数で受ける。既定値 0 なので既存の呼び出しは壊れない。

```python
def _make_list_row(lock_toggle: QWidget, toggle: QWidget, label_text: str, swatch: QWidget,
                   extra_text: str | None = None,
                   on_name_click: "Callable | None" = None,
                   on_name_change: "Callable | None" = None,
                   indent: int = 0) -> QWidget:
    row = _ClickableRow()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(indent, 0, 0, 0)   # フォルダの中に見えるよう字下げする
    ...
```

冒頭の関数一覧コメントの `_make_list_row` の行に、インデントを取ることを一言足す。

### 4.2 `ui/right_panel.py` — `_section_label` を削除する

`_FolderHeader` に完全に置き換わり、呼び出し元が 0 になる（§2.2 で確認済み）。
併せて `_FolderHeader` の docstring から
「`_section_label` は「ロード済み」パネルがそのまま使い続けるので残してある」の一文を消し、
**両パネル共通のフォルダ見出し**であることを書く。

### 4.3 ロード済みグループの組み立てを作り直す

`_make_loaded_source_section` / `_make_loaded_tree_section` を削除し、
`_make_loaded_body` / `_make_loaded_column_header` に置き換える。
`_make_loaded_group` は body の作り方と「すべてアンロード」ボタンの置き場所だけが変わる
（`_loaded_group` / `_loaded_body` / `_loaded_header` の 3 属性は残すので
`_set_group_expanded` は無変更）。

```python
    def _make_loaded_group(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        ...  # Advance ボタンと _GroupHeader は現行のまま
        v.addWidget(self._loaded_header)

        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.setSpacing(0)
        bv.addWidget(self._make_loaded_body(), stretch=1)   # ← 内側 QSplitter を廃止

        btn_row = QWidget()                                  # 「すべてアンロード」は現行のまま
        ...
        bv.addWidget(btn_row)
        v.addWidget(body, stretch=1)

        self._loaded_group = container
        self._loaded_body = body
        return container

    def _make_loaded_body(self) -> QWidget:
        """ロード済みグループの中身。共通の列ヘッダー1本と、Source/Treeの2フォルダを
        1つのスクロール領域に縦に流す（内側QSplitterは廃止、
        docs/loaded_panel_folder_plan.md §4.3）。"""
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)   # 列ズレ防止（§3.3）

        v.addWidget(self._make_loaded_column_header(
            scroll.verticalScrollBar().sizeHint().width()))
        v.addWidget(_make_separator())

        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(_CONTENT_MARGIN, 2, _CONTENT_MARGIN, 2)
        iv.setSpacing(2)

        self._loaded_source_folder = _FolderHeader("Source", "ti-cloud.svg")
        self._loaded_source_folder.clicked.connect(self._toggle_loaded_source_folder)
        self._loaded_source_items = QWidget()
        self._loaded_source_layout = QVBoxLayout(self._loaded_source_items)
        self._loaded_source_layout.setContentsMargins(0, 0, 0, 0)
        self._loaded_source_layout.setSpacing(2)

        self._loaded_tree_folder = _FolderHeader("Tree", "ti-tree.svg")
        self._loaded_tree_folder.clicked.connect(self._toggle_loaded_tree_folder)
        self._loaded_tree_items = QWidget()
        self._loaded_tree_layout = QVBoxLayout(self._loaded_tree_items)
        self._loaded_tree_layout.setContentsMargins(0, 0, 0, 0)
        self._loaded_tree_layout.setSpacing(2)

        iv.addWidget(self._loaded_source_folder)
        iv.addWidget(self._loaded_source_items)
        iv.addWidget(self._loaded_tree_folder)
        iv.addWidget(self._loaded_tree_items)
        iv.addStretch()

        scroll.setWidget(inner)
        v.addWidget(scroll, stretch=1)
        self._loaded_scroll = scroll   # Identifyで行を上端へ送るのに使う（§4.8）
        return container
```

**要点**:

- `_loaded_source_layout` / `_loaded_tree_layout` の**属性名を変えない**こと。
  `update_loaded_sources` / `update_loaded_trees` と `_clear_layout` がそのまま動く
- `_loaded_source_scroll` / `_loaded_tree_scroll`（2 本）は
  **`_loaded_scroll`（1 本）に置き換える**。参照しているのは `set_highlight` だけ

### 4.4 列ヘッダーのマージンを共通ヘルパーに切り出す

`_FolderHeader` の下あたりにモジュール関数を足し、**プロジェクト側の
`_make_project_column_header` もこれを使うように書き換える**（値は変わらないので
見た目は変わらない。式が 1 箇所になることが目的）。

```python
def _column_header_margins(row_margin: int, scrollbar_width: int) -> tuple[int, int]:
    """列ヘッダーの左右マージン（アイテム行の中身に0pxで揃えるための値）。

    ヘッダーはスクロール領域の外、行はその中にあるので、行側のマージンとインデント、
    それに常時表示の縦スクロールバーの幅を足し戻して初めて列が揃う
    （docs/project_panel_folder_plan.md §3.2、docs/loaded_panel_folder_plan.md §3.3）。
    `row_margin` は行のレイアウトの左右マージン ―`_make_project_row` は 2、
    `_make_list_row` は 0。
    """
    return (_CONTENT_MARGIN + row_margin + _ITEM_INDENT,
            _CONTENT_MARGIN + row_margin + scrollbar_width)
```

ロード済み側の列ヘッダー:

```python
    def _make_loaded_column_header(self, scrollbar_width: int) -> QWidget:
        """Source/Tree共通の列ヘッダー（スクロール領域の外・上端に固定）。

        左端の枠・eye・色見本の枠は、アイテム行のlock/eye/色見本の真上に来る
        （`_make_list_row` と同じ順・同じ大きさで並べる、§3.3）。
        eyeはSource/Treeをまとめて表示・非表示にする唯一のトグル（§4.7）。
        """
        header = QWidget()
        h = QHBoxLayout(header)
        left, right = _column_header_margins(0, scrollbar_width)   # 行マージンは0（§3.3）
        h.setContentsMargins(left, 0, right, 0)
        h.setSpacing(4)
        lock_ph = QWidget()
        lock_ph.setFixedSize(20, 20)
        h.addWidget(lock_ph)
        self._eye_all = _EyeToggle(checked=True)
        self._eye_all.toggled.connect(self.sig_all_visible.emit)
        h.addWidget(self._eye_all)
        swatch_ph = QWidget()
        swatch_ph.setFixedSize(14, 14)
        h.addWidget(swatch_ph)
        self._loaded_name_header = _ClickableLabel("Name")
        self._loaded_name_header.setStyleSheet("color: #ccc;")
        self._loaded_name_header.clicked.connect(self._on_loaded_name_header_clicked)
        h.addWidget(self._loaded_name_header, 1)
        self._loaded_metric_header = _ClickableLabel("Prog.")
        self._loaded_metric_header.setStyleSheet("color: #ccc; padding-right: 4px;")
        self._loaded_metric_header.clicked.connect(self._on_loaded_metric_header_clicked)
        h.addWidget(self._loaded_metric_header)
        self._update_loaded_header_labels()
        return header
```

`_source_eye_all` / `_tree_eye_all` は削除する。

### 4.5 ソート（新設）

`__init__` に 2 つ足す。**プロジェクト側の `_sort_field` / `_sort_ascending` とは
共有しない**（別パネルなので、片方を並べ替えたらもう片方も動く、という挙動は不自然）。

```python
        self._loaded_sort_field: str = "name"        # "name" / "metric"
        self._loaded_sort_ascending: bool = True
        self._last_loaded_source_args: tuple | None = None
        self._last_loaded_tree_args: tuple | None = None
```

メソッドはプロジェクト側（`_update_project_header_labels` /
`_on_name_header_clicked` / `_on_metric_header_clicked` / `_resort_project_rows`）と
同じ形で `_loaded_` 版を書く。

```python
    def _resort_loaded_rows(self):
        """ヘッダーのクリックで、Source/Tree両方のフォルダを並べ替え直す。"""
        self._update_loaded_header_labels()
        if self._last_loaded_source_args is not None:
            self.update_loaded_sources(*self._last_loaded_source_args)
        if self._last_loaded_tree_args is not None:
            self.update_loaded_trees(*self._last_loaded_tree_args)
```

ソートキーの決め方はプロジェクト側と同じ（§5）。

### 4.6 `update_loaded_sources` / `update_loaded_trees`

変えるのは 5 点だけで、行の中身・シグナルの配線・ハイライトは現行のまま。

1. 冒頭で引数を `_last_loaded_*_args` に控える
2. 並び順を `_loaded_sort_field` / `_loaded_sort_ascending` に従わせる
   （**Tree はこれで初めて順序が決まる**）
3. `_make_list_row(..., indent=_ITEM_INDENT)` を渡す
4. 末尾の `addStretch()` を**削除**する（ストレッチは `_make_loaded_body` に 1 本あれば足りる）
5. 末尾で `set_count(件数)` を呼ぶ

```python
    def update_loaded_sources(self, source_names, source_colors, unclassified_pct,
                              source_locked, source_visible=None):
        self._last_loaded_source_args = (source_names, source_colors, unclassified_pct,
                                          source_locked, source_visible)
        _clear_layout(self._loaded_source_layout)
        self._loaded_source_rows = {}
        if self._loaded_sort_field == "metric":
            ordered_ids = sorted(source_names.keys(),
                                  key=lambda sid: unclassified_pct.get(sid, 0),
                                  reverse=not self._loaded_sort_ascending)
        else:
            ordered_ids = sorted(source_names.keys(),
                                  key=lambda sid: Path(source_names[sid]).stem,
                                  reverse=not self._loaded_sort_ascending)
        for source_id in ordered_ids:
            ...                                         # 行の組み立ては現行のまま
            row = _make_list_row(lock, toggle, display_name, swatch, extra_text=metric_text,
                                  on_name_click=...,
                                  indent=_ITEM_INDENT)
            ...
        self._apply_row_highlight(self._loaded_source_rows, self._highlighted_source_id)
        self._loaded_source_folder.set_count(len(ordered_ids))   # addStretch() は置かない
        self._update_loaded_buttons_enabled()
```

`update_loaded_trees` も同様に、`for tree_id, name in tree_names.items()` を
名前キーのソート（向きは `_loaded_sort_ascending`）に差し替える。

### 4.7 全表示 eye を 1 本にする

`RightPanel` のシグナル定義:

```python
    # sig_source_all_visible / sig_tree_all_visible を統合（§4.7）
    sig_all_visible = pyqtSignal(bool)       # True=全表示, False=全非表示
```

`main.py` の `connect`（254〜255 行目付近）を 1 行にする。

```python
        rp.sig_all_visible.connect(self._on_all_visible)
```

`_on_source_all_visible` / `_on_tree_all_visible` を 1 本にまとめる。
**`_redraw()` は 1 回で済む**（2 本のままシグナルを両方発火させる案だと再描画が 2 回走る、§6）。

```python
    def _on_all_visible(self, visible: bool):
        """ロード済みパネルの共通ヘッダーのeyeで、全ソース・全個体をまとめて表示/非表示にする
        （docs/loaded_panel_folder_plan.md §4.7）。"""
        for source_id in self.store.meta.sources:
            self.store.set_source_visible(source_id, visible)
        for tree_id in self.store.meta.trees:
            self.store.set_tree_visible(tree_id, visible)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._refresh_source_panel()
        self._refresh_tree_panel()
        self._redraw()
```

`main.py` の変更はこの 3 箇所（`connect` 1 行、ハンドラ 2 本 → 1 本）だけ。

### 4.8 `_scroll_row_to_top` / `set_highlight`（Identify）

`QPoint` を `PyQt5.QtCore` から追加で import する。

```python
    def _scroll_row_to_top(self, rows: dict[int, QWidget], obj_id: int | None,
                           folder: _FolderHeader, items: QWidget) -> None:
        """`rows[obj_id]` の行がロード済みパネルのビューポート上端に来るまでスクロールする
        （docs/identify_scroll_plan.md、docs/loaded_panel_folder_plan.md §4.8）。

        Source/Treeが1つのスクロール領域に同居するようになったので、行は
        `scroll.widget()` の**孫**であり、`row.y()`（＝フォルダの入れ物の中での位置）は
        もう使えない。`mapTo` でコンテナ基準に直す（§3.1）。

        行が畳んだフォルダの中にあるときは先に開く。開いた直後は
        `QScrollArea` のスクロールバーのrangeがまだ古く、`setValue` が古い最大値に
        クランプされて**その後も戻らない**ので、`adjustSize()` でレイアウトを
        確定させてから測る（§3.2）。

        `obj_id` が None や、行が無いときは何もしない（従来どおり）。
        末尾付近の行は QScrollBar が値を下端で丸めるので上端までは来ない
        （docs/identify_scroll_plan.md §6）。
        """
        if obj_id is None:
            return
        row = rows.get(obj_id)
        if row is None:
            return
        if not items.isVisible():
            self._set_folder_expanded(folder, items, True)
        inner = self._loaded_scroll.widget()
        inner.adjustSize()
        top_margin = inner.layout().contentsMargins().top()
        self._loaded_scroll.verticalScrollBar().setValue(
            row.mapTo(inner, QPoint(0, 0)).y() - top_margin)

    def set_highlight(self, source_id: int | None, tree_id: int | None):
        ...
        self._scroll_row_to_top(self._loaded_source_rows, source_id,
                                 self._loaded_source_folder, self._loaded_source_items)
        self._scroll_row_to_top(self._loaded_tree_rows, tree_id,
                                 self._loaded_tree_folder, self._loaded_tree_items)
```

ヒットしなかった側は `obj_id` が `None` なので即 return し、
**フォルダを勝手に開かない**（`docs/identify_scroll_plan.md` §2.4 と同じ性質）。

### 4.9 フォルダの折り畳み

プロジェクト側の `_set_folder_expanded`（`staticmethod`）をそのまま使う。

```python
    def _toggle_loaded_source_folder(self):
        self._set_folder_expanded(self._loaded_source_folder, self._loaded_source_items,
                                  not self._loaded_source_items.isVisible())

    def _toggle_loaded_tree_folder(self):
        self._set_folder_expanded(self._loaded_tree_folder, self._loaded_tree_items,
                                  not self._loaded_tree_items.isVisible())
```

### 4.10 ファイル冒頭のコメント

`ui/right_panel.py` 冒頭の構成図と関数一覧はこのリポジトリの慣習なので必ず更新する。

- 箱図のロード済み側を「共通ヘッダー ＋ Source / Tree の 2 フォルダ」に描き直し、
  「2グループはQSplitter(縦)。…「ロード済み」の内側は従来どおり…QSplitter」の説明文を直す
  （**両グループとも内側は素の `QVBoxLayout` になる**）
- 関数一覧から `_make_loaded_source_section` / `_make_loaded_tree_section` を消し、
  `_make_loaded_body` / `_make_loaded_column_header` / `_toggle_loaded_source_folder` /
  `_toggle_loaded_tree_folder` / `_update_loaded_header_labels` /
  `_on_loaded_name_header_clicked` / `_on_loaded_metric_header_clicked` /
  `_resort_loaded_rows` を足す。`_column_header_margins` も足す
- シグナル欄の `sig_source_all_visible` / `sig_tree_all_visible` を
  `sig_all_visible` の 1 行にする
- `_scroll_row_to_top` の説明を新しい引数と挙動（自動展開・`mapTo`・`adjustSize`）に直す
- `ui/widgets.py` 冒頭の `_make_list_row` の行に indent 引数を反映する

### 4.11 ドキュメント

| ファイル | 変更 |
|---|---|
| `docs/loaded_panel_folder_plan.md` | 本書（新規） |
| `CLAUDE.md` の `right_panel.py` の項 | 「ロード済み」グループの記述を差し替え（フォルダ 2 つ＋共通ヘッダー、内側 QSplitter の廃止、eye の一本化、ソートの新設、`_loaded_scroll` 1 本化）。`widgets.py` の項の `_make_list_row` に indent を追記 |
| `docs/identify_scroll_plan.md` | **末尾に追記節を足す**。§2.3 の「行は `scroll.widget()` の直接の子なので `row.y()` がそのまま使える」という前提が崩れたこと、`mapTo` への置き換え、畳んだフォルダの自動展開と `adjustSize()` が要る理由（§3.1・§3.2 の実測値）を記す。`docs/panel_collapse_plan.md` §10 と同じ体裁で |
| `docs/data_structure.md` §11.1 / §11.2 | §11.1 の箱図のロード済み側を描き直す。§11.2 の「現行の Source / Tree セクションをそのまま流用」を実態に合わせる |
| `docs/project_panel_folder_plan.md` §8 | 「将来の余地」の「ロード済みグループも同じフォルダ構造に揃える」に、本書で実施した旨を 1 行追記 |
| `README.md` | **触らない** |

### 4.12 テスト

追加しない。`tests/` は `core/` 専用で Qt を import せず、今回の変更は `core/` に及ばない。
`pytest tests/ -q` が従来どおり通ることだけ確認する。

---

## 5. Identify・ソート・折り畳みの相互作用

### 5.1 ソートのキー

プロジェクト側（`docs/project_panel_folder_plan.md` §5）と同じ規則にする。

- ソートの状態は `(_loaded_sort_field, _loaded_sort_ascending)` の **1 組**。両フォルダで共有
- `Name` … 両フォルダとも名前キー。向きも共通
- `Prog.` … **Source** は未分類 % キー。**Tree** は値が無いので名前キーのまま、
  **向きだけ**共通の `_loaded_sort_ascending` に従う

### 5.2 Identify が畳んだフォルダを開く

Identify（`docs/identify_scroll_plan.md`）は「クリックした点がどのソース／個体に属するか」を
見せる機能なので、ヒットした行が畳まれていて何も起きないのが一番困る。
**自動で開く**ほうを採る。開いた状態はそのまま残る（元に戻さない）。

Esc でのハイライト解除やプロジェクトの開き直しでは `source_id` / `tree_id` が両方 `None` に
なるため、`_scroll_row_to_top` が即 return し、**フォルダは開かない**
（`docs/identify_scroll_plan.md` §3.4 の性質がそのまま残る）。

### 5.3 折り畳み中の更新

`update_loaded_*` は従来どおり呼ばれ、隠れたまま行を作り直す。
隠れた親に足したウィジェットは隠れたままなので、ロード／アンロードで
フォルダが勝手に開くことはない。件数ラベルは畳んでいても更新される。

---

## 6. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `sig_source_all_visible` / `sig_tree_all_visible` を残し、1 つの eye から両方を発火させる | `main.py` を触らずに済むが、ハンドラが 2 回走って `_redraw()` が 2 回、パネル再構築も 2 回走る。点群が大きいほど体感に出る。シグナルを 1 本にするほうが素直 |
| 全表示 eye をフォルダ見出しの中に残す（Source / Tree で 1 つずつ） | 見出しに三角・アイコン・名前・件数・eye が並んで詰まる。列としても、行の eye の真上ではなく左端の三角の隣に来るので揃わない。共通ヘッダーの eye 枠は行の eye の**真上**にあり、「この列の親スイッチ」に見える |
| `QTimer.singleShot(0)` でスクロールだけ次のイベントループへ遅らせる（§3.2 の対策 C） | 実測では動くが、Identify の処理が非同期にまたがる。`adjustSize()` なら同期的に 1 行で済み、挙動を追いやすい |
| `ensureWidgetVisible()` に置き換える | 「見える位置まで最小限」動かす関数なので、既に見えている行では動かない。上端へ送るという仕様を満たさない（`docs/identify_scroll_plan.md` §3.1 の既存判断のまま） |
| ソート状態をプロジェクト側と共有する | 片方のヘッダーを押すともう片方のパネルまで並べ替わる。役割の違う 2 パネルで、ユーザーが意図しない動きになる |
| 「ロード済み」を「ディスプレイ」にリネームする | 会話では「ディスプレイパネル」と呼ばれているが、`CLAUDE.md`・`docs/` 5 本・コード中の文字列とコメントに「ロード済み」が散在しており、レイアウト変更と同時にやると差分の見通しが悪くなる。やるなら別作業として単独で |
| 「すべてアンロード」ボタンをスクロール領域の中（末尾）に入れる | スクロールしないと押せなくなる。現状どおり下端に固定するほうが良い |

---

## 7. 意図的な妥協

- **Source / Tree の表示量を手で配分できなくなる**（内側 `QSplitter` の廃止）。
  代わりにフォルダの折り畳みで片方を畳める。プロジェクト側と同じ妥協
- **縦スクロールバーが常に出る**。行が少なくても 14px ぶんの帯が見える。
  列が 0px で揃うこととの引き換え（§3.3）。これでプロジェクト側と作法が揃う
- **全表示 eye が Source / Tree で分けられなくなる。** 片方だけ全非表示にしたい場合は、
  行の eye を個別に操作するか Advance テーブル（`docs/loaded_advance_table_plan.md`）を使う
- **Identify がフォルダを勝手に開く。** ユーザーが畳んだ状態を変えるが、
  Identify の目的を優先する（§5.2）
- **末尾付近の行は上端まで来ない。** `QScrollBar` の下端丸めによるもので、
  `docs/identify_scroll_plan.md` §6 の既知の挙動のまま
- **折り畳み状態はアプリ再起動で両方展開に戻る**（`QSettings` を使わない方針のまま）

---

## 8. 手動確認

プロジェクトを開き、ソースと個体をいくつかロードした状態で確かめる。

1. 「ロード済み」の中が `Source` / `Tree` の 2 フォルダになり、間にドラッグハンドルが無い
2. 列ヘッダーが上端に固定され、スクロールしても流れない。
   `lock枠 / eye / 色枠 / Name` が行の lock / eye / 色見本 / 名前の**真上**にあり、
   `Prog.` の右端が Source 行の `%` の右端と**ずれていない**（行を増やしても）
3. ヘッダーの eye を押すと**ソースと個体が同時に**全非表示になり、もう一度押すと全表示に戻る。
   3D ビューの再描画が 1 回で済んでいる（連打しても引っかからない）
4. `Name` / `Prog.` のクリックで**両フォルダ**が並べ替わり、`▴`/`▾` が移動する。
   **個体の並びが名前順になっている**（以前は不定だった）
5. 「プロジェクト」側のソートを動かしても「ロード済み」側は動かない（逆も同様）
6. フォルダ見出しをクリックすると中身だけが出入りし、もう片方は動かない
7. 「ロード済み」グループ見出し（`▾ ロード済み`）の折り畳みが従来どおり効く。
   `Advance` ボタンを押してもグループが畳まれない
8. 「すべてアンロード」ボタンが下端にあり、0 件のとき `Advance` ともども無効になる
9. 行の lock / eye / 色見本 / 名前クリックのハイライト / 右クリックメニュー /
   個体のインライン改名が従来どおり動く
10. **Identify（所属確認）**: 3D ビューで点をクリックしたとき、
    - 該当行がハイライトされ、スクロール領域の上端まで来る
    - 該当行が**畳んだフォルダの中**にあったとき、フォルダが開いてから上端まで来る
    - ヒットしなかった側のフォルダは開かない
    - Esc で解除したときにフォルダが開いたり動いたりしない
11. ロード／アンロードでフォルダの件数が正しく更新される。
    フォルダを畳んだままアンロードしてから開いても中身が正しい
12. 「プロジェクト」グループが**まったく変わっていない**（列ヘッダーのマージンを
    共通ヘルパーに差し替えた影響が見た目に出ていない）

加えて `QT_QPA_PLATFORM=offscreen` で `RightPanel` を描画し、次を実測して報告する。

- 共通ヘッダーと行の `Prog.` 右端 / `Name` 左端 / eye 左端のズレが、
  行が少ないときも多いときも **0px** であること
- `Tree` フォルダを畳んだ状態から `set_highlight` で個体を指定したとき、
  フォルダが開き、その行がビューポート上端（上マージンぶんの誤差内）に来ること

---

## 9. 将来の余地（今回はやらない）

- **「ロード済み」→「ディスプレイ」のリネーム**（§6 で見送り）。
  やるならコード・`CLAUDE.md`・`docs/` をまとめて置換する単独の作業として
- **フォルダ見出しの eye を復活させ、共通ヘッダーの eye と 3 段構えにする**。
  「Source だけ全部消す」が欲しくなったら検討する
- **Source フォルダの下にその個体をぶら下げる 2 階層化**
  （`docs/project_panel_folder_plan.md` §8 と同じ。データ側の整理が先）
- **フォルダ見出しへの検索欄**。並べ替えを付けた効果を見てから決める

---

## 10. 実装プロンプト

> 右パネル下段の「ロード済み」グループを、`Source` / `Tree` の 2 フォルダとその中に
> インデントして並ぶアイテム行の構造に組み替え、列ヘッダーを 1 本に共通化してください。
> 計画は `docs/loaded_panel_folder_plan.md` にあります。先に実装済みの
> `docs/project_panel_folder_plan.md`（プロジェクト側の同じ改修）と部品を共有します。
>
> 1. `ui/widgets.py` の `_make_list_row` に `indent: int = 0` 引数を足す（§4.1）。
>    既定値 0 なので既存の呼び出しを壊さないこと。
> 2. `ui/right_panel.py` の `_section_label` を**削除**し、`_FolderHeader` の docstring から
>    「ロード済みパネルが使い続ける」の一文を消す（§4.2）。
> 3. `_column_header_margins` をモジュール関数として足し、**既存の
>    `_make_project_column_header` もこれを使うように書き換える**（§4.4）。
>    値は変わらないので、プロジェクト側の見た目は 1px も変わらないこと。
> 4. `_make_loaded_source_section` / `_make_loaded_tree_section` を削除し、
>    `_make_loaded_body` / `_make_loaded_column_header` に置き換える（§4.3・§4.4）。
>    **内側の `QSplitter` は廃止**。`_loaded_source_layout` / `_loaded_tree_layout` の
>    **属性名は変えない**こと。`_loaded_source_scroll` / `_loaded_tree_scroll` は
>    `_loaded_scroll` 1 本にまとめること。「すべてアンロード」ボタンは下端のまま。
> 5. `sig_source_all_visible` / `sig_tree_all_visible` を `sig_all_visible(bool)` 1 本に統合し、
>    `main.py` の `connect` 1 行とハンドラ 2 本を 1 本にまとめる（§4.7）。
>    **`_redraw()` は 1 回で済ませること。**
> 6. ロード済み側のソート（`_loaded_sort_field` / `_loaded_sort_ascending` と
>    ヘッダーのクリック処理、`_resort_loaded_rows`）を新設する（§4.5）。
>    **プロジェクト側の `_sort_field` / `_sort_ascending` とは共有しないこと。**
>    `update_loaded_trees` の「dict の挿入順」もここで名前順に直る。
> 7. `update_loaded_sources` / `update_loaded_trees` を §4.6 の 5 点に従って直す
>    （引数を控える／ソートに従う／`indent=_ITEM_INDENT`／`addStretch()` を外す／`set_count`）。
> 8. `_scroll_row_to_top` を §4.8 のとおり書き換える。**`row.y()` は使えない**ので
>    `mapTo` に置き換え、畳んだフォルダは開き、開いた直後は `adjustSize()` を
>    挟んでから測ること（挟まないとスクロールバーの古い最大値にクランプされ、
>    その後も戻らない）。`QPoint` の import を足すこと。
>    `_toggle_loaded_source_folder` / `_toggle_loaded_tree_folder` も足す（§4.9）。
> 9. 「プロジェクト」グループのレイアウトには**触らないこと**（§4.4 のマージン
>    ヘルパー差し替えだけが例外）。
> 10. `ui/right_panel.py` と `ui/widgets.py` 冒頭の構成図・関数一覧を更新する（§4.10）。
>     `CLAUDE.md`、`docs/identify_scroll_plan.md`（末尾に追記節）、
>     `docs/data_structure.md` §11.1・§11.2、`docs/project_panel_folder_plan.md` §8 も
>     §4.11 の表に従って更新する。`README.md` は触らないこと。
> 11. テストは追加しない（§4.12）。`pytest tests/ -q` が従来どおり通ることを確認し、
>     さらに `QT_QPA_PLATFORM=offscreen` で §8 末尾の 2 点（列ズレ 0px、
>     畳んだフォルダからの Identify スクロール）を実測して報告すること。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加・削除・改名した
> メソッドを必ず反映すること。コミットはしないこと。
