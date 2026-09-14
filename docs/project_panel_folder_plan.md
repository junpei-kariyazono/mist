# プロジェクトパネルを「フォルダ＋アイテム」構造に変える

「プロジェクト」グループの中身を、`Source` / `Tree` という **2 つのフォルダ**と、その中に
インデントして並ぶ**アイテム行**（ソース／個体）に組み替え、列ヘッダーを 2 つのフォルダで
**1 本に共通化**するための計画。

- 対象ブランチ: 作業ツリーで直接編集し、コミットは人間が行う
- **データ構造・永続層には一切触らない。** 変更は `ui/right_panel.py` 1 本と、
  `main.py` の 1 箇所（`update_project_trees` の引数が 1 つ減るのに追従するだけ）、
  それとドキュメント 3 本
- **シグナルの増減は無い。** 配線（`main.py` の `connect` 群）は変更しない
- **「ロード済み」グループには触らない。** `_section_label` / `_make_list_row` /
  `_scroll_row_to_top` / Identify のスクロール（`docs/identify_scroll_plan.md`）は現行のまま

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 対象 | 「プロジェクト」グループのみ。「ロード済み」グループは**現行のまま** |
| `Source` / `Tree` の位置づけ | **フォルダ見出し行**（`▾`/`▸` ＋ アイコン ＋ 名前 ＋ 件数） |
| ソース・個体 | フォルダ見出しの下に **14px インデント**して並ぶアイテム行 |
| 内側の `QSplitter` | **廃止**。2 フォルダを 1 つの `QScrollArea` に縦に流す |
| 列ヘッダー | **Source / Tree 共通で 1 本**。スクロール領域の外・上端に固定（スクロールしない） |
| 2 列目 | **`Prog.` のみ**。Tree の点数列は**廃止**（点数は Advance テーブルで見る） |
| ソートのキー | 共通ヘッダーのクリックで**両フォルダに同時に効く**。`Prog.` は Tree に値が無いので、Tree は名前キーのまま**昇降の向きだけ**従う（§5） |
| フォルダの折り畳み | **できる**。初期は両方展開。**永続化しない**（アプリ再起動で両方展開に戻る） |
| 件数表示 | フォルダ見出しの右端に件数（例 `57`） |
| 縦スクロールバー | **常時表示**（`Qt.ScrollBarAlwaysOn`）。列ヘッダーとの列ズレを消すため（§3.2） |
| 行の中身・操作 | **現行のまま**。ロード状態ドット・右クリックメニュー・インライン改名・右クリック時のハイライトは流用 |
| シグナル | **増減なし** |
| 公開 API | `update_project_trees` から `n_points` 引数を落とす（`main.py` 1 箇所が追従） |
| 空フォルダ | プレースホルダ行は出さない。見出しの件数が `0` になるだけ |
| テスト | 追加しない（`tests/` は `core/` 専用で GUI を触らない）。オフスクリーンで実測して報告する |

### 変更前後の見た目

```
▼ 変更前                              ▼ 変更後
┌ ▾ プロジェクト ──── [Advance] ┐    ┌ ▾ プロジェクト ──── [Advance] ┐
│ ■ Source                      │    │      Name                Prog.│ ← 共通ヘッダー1本（固定）
│   Name              Prog.     │    │ ─────────────────────────────  │
│  ● src_001          12.3%     │    │ ■ ▾ Source                 57 │ ← フォルダ
│  ○ src_002          Done      │    │    ● src_001          12.3%   │ ←   アイテム（インデント）
│ ══════ QSplitter ═════════    │    │    ○ src_002          Done    │
│ ■ Tree                        │    │ ■ ▾ Tree                  248 │ ← フォルダ
│  ● tree_001         5.2M pt   │    │    ● tree_001                 │ ←   点数列は無くなる
│  ○ tree_002         1.1M pt   │    │    ○ tree_002                 │
└───────────────────────────────┘    └───────────────────────────────┘
```

---

## 2. 現状の構造（コードで確認した事実）

`ui/right_panel.py` の「プロジェクト」グループは次のように組まれている。

```
RightPanel._setup_ui
└ outer = QSplitter(Qt.Vertical)                      setSizes([400, 400])
  ├ _make_project_group()  → container(QWidget)
  │   └ QVBoxLayout(margins 0, spacing 0)
  │      ├ _GroupHeader("プロジェクト", right_widget=Advance)   ← self._project_header
  │      └ body(QWidget)  stretch=1                             ← self._project_body
  │         └ QVBoxLayout
  │            └ inner = QSplitter(Qt.Vertical)   setSizes([200, 200])   ★ここを廃止する
  │               ├ _make_project_source_section()
  │               │   ├ _section_label("Source", "ti-cloud.svg")
  │               │   ├ header(Name / Prog. ＝クリックでソート)  ★共通化する
  │               │   ├ _make_separator()
  │               │   └ QScrollArea → _project_source_container / _project_source_layout
  │               └ _make_project_tree_section()
  │                   ├ _section_label("Tree", "ti-tree.svg")
  │                   ├ _make_separator()
  │                   └ QScrollArea → _project_tree_container / _project_tree_layout
  └ _make_loaded_group()   ← 今回は触らない
```

押さえておくべき事実:

- `_section_label(text, icon_filename)` は**モジュール関数**で、`#333` の帯の上に
  SVG アイコンと太字ラベルを置くだけ。**「ロード済み」パネルの 2 セクションも同じ関数を
  使っている**ので、この関数自体は残して、プロジェクト側だけ新クラスに差し替える
- ソートの状態は `_source_sort_field`（`"name"` / `"metric"`）と `_source_sort_ascending`
  の 2 つ。ヘッダーは `_ClickableLabel` で、`▴` / `▾` を**文字で**付ける
  （`_update_project_source_header_labels`）。三角を文字で出すのはこのパネルの既存の作法
- 再描画は `update_project_sources` / `update_project_trees` の 2 本。どちらも
  `_clear_layout` してから行を作り直し、**最後に `addStretch()` を足している**。
  引数は `_last_project_source_args` / `_last_project_tree_args` に控えてあり、
  ソートのやり直しはこれを使って同じ関数を呼び直している
- 行は `_make_project_row(loaded, label, name, extra_texts)`（モジュール関数、
  プロジェクトパネル専用）。`contentsMargins(2, 0, 2, 0)`、先頭に `_load_status_dot`、
  名前ラベル（Source は `QLabel`、Tree は `_InlineEditLabel`）、右端に補足テキスト列
- Tree の点数は `format_point_count(n_points[tid])` で出している。
  **`format_point_count` の import はこの 1 箇所のためだけにある**
- 行のハイライト（右クリック選択）は `_project_source_rows` / `_project_tree_rows` の
  dict と `_apply_row_highlight` で完結していて、レイアウトの形には依存しない
- `_set_group_expanded` は**グループ見出し**（「プロジェクト」「ロード済み」）の折り畳み用で、
  外側 `QSplitter` のために `maximumHeight` を固定する必要がある
  （`docs/panel_collapse_plan.md` §3）。今回足す**フォルダの**折り畳みとは別物
- `main.py` から呼ばれるのは `_refresh_source_panel` / `_refresh_tree_panel` の 2 箇所だけ
  （`main.py:947` / `main.py:964`）

---

## 3. オフスクリーンで実測して確かめた挙動

`QT_QPA_PLATFORM=offscreen` の PyQt5 で提案どおりの構造を組んで測った。

### 3.1 フォルダの折り畳みは `QVBoxLayout` なら小細工が要らない

`QSplitter` は子を隠しただけでは縮まず、`maximumHeight` の固定とセットにしないと
意図どおりに動かない（`docs/panel_collapse_plan.md` §3）。**内側 `QSplitter` を廃して
素の `QVBoxLayout` にすると、この問題がそもそも起きない。**

パネル高 400px、Source 4 件 ＋ Tree 30 件で、スクロール領域のコンテナの高さを測った結果:

| 操作 | コンテナの `sizeHint().height()` | フォルダ見出しの y 座標 |
|---|---|---|
| 両方展開 | 846 | Source=2, Tree=125 |
| Tree だけ折り畳み | 156 | Source=2, Tree=125 |
| 両方折り畳み | 64 | Source=2, **Tree=33** |
| 両方展開に戻す | 846 | Source=2, Tree=125 |

`items.setVisible(False)` の 1 手だけで素直に縮み、**展開し直せば元に戻る**
（`setSizes` による配分の復元も不要）。両方折り畳んでも見出し 2 本が上端に張り付くのは、
スクロール領域内のレイアウト末尾に `addStretch()` を置いているため
（`_setup_ui` 末尾の `addStretch()` と同じ役割、`docs/panel_collapse_plan.md` §10）。

### 3.2 共通ヘッダーの列合わせ ― スクロールバーが列をずらす

列ヘッダーはスクロール領域の**外**に置く（スクロールで流れては列ヘッダーの意味が無い）。
ところが行はスクロール領域の**中**にあるため、**縦スクロールバーが出た瞬間に行だけが
スクロールバーの幅ぶん左へ寄り、`Prog.` の右端がヘッダーとずれる**。

パネル幅 260px で `Prog.` の右端 x 座標を測った結果:

| 状態 | ヘッダーの右端 | 行の右端 | ズレ |
|---|---|---|---|
| スクロールバー無し | 259 | 255 | 4px |
| スクロールバー有り | 259 | 241 | **18px** |

4px は左右マージンの取り違え（ヘッダーの右マージン 0 に対し、行側は
コンテナの右マージン 2 ＋ 行の右マージン 2）で、マージンを合わせれば消える。
残る 14px がスクロールバーの幅である。**これは現行の Source ヘッダーにも既にある
ズレだが、ヘッダーを 1 本に共通化する以上は直す。**

対処を 2 案つくって実測で比較した。

| 案 | 4 行（バー無し） | 40 行（バー有り） | 4 行に戻す |
|---|---|---|---|
| A. `ScrollBarAlwaysOn` ＋ 右マージンにバー幅を常時加算 | **0px** | **0px** | **0px** |
| B. `verticalScrollBar().rangeChanged` で右マージンを追従 | 0px | 14px | 14px |

**案 B は使えない。** `rangeChanged` はスクロールバーの `isVisible()` が更新される
**前**に飛ぶので 1 フレーム遅れ、行が減ってバーが消える側では復帰もしない
（`Show` / `Hide` イベントを `eventFilter` で拾う版でも同じ結果だった）。

よって**案 A を採る**。スクロールバーを常時表示にして幅を一定にし、
ヘッダーの右マージンにその幅を足しておけば、行数によらず 0px で揃う。
幅はハードコードせず `scroll.verticalScrollBar().sizeHint().width()` から取る
（スタイル・DPI で変わるため）。

同様に、ヘッダーの左マージンは
`コンテナ左マージン(2) + 行の左マージン(2) + インデント(14)` で組み立てると、
`Name` の左端が**アイテム行の名前ラベルの左端**とぴったり揃う（実測 0px）。
フォルダ見出しの文字ではなく**アイテムの名前**に揃えるのが、列ヘッダーとして正しい。

---

## 4. ファイル別の変更

### 4.1 `ui/right_panel.py` — `_FolderHeader` クラスを足す

`_GroupHeader` の下（`_make_project_row` の上）に新設する。`_section_label` は
**削除しない**（「ロード済み」パネルの 2 セクションが使い続ける）。
既に import 済みの `_ClickableRow` / `_load_svg_icon` / `QColor` で足りるので import 行の変更は不要。

```python
_ITEM_INDENT = 14      # アイテム行の字下げ。フォルダ見出しの三角ぶんに合わせる（§3.2）
_CONTENT_MARGIN = 2    # スクロール領域のコンテナの左右マージン（§3.2 の列合わせで使う）


class _FolderHeader(_ClickableRow):
    """プロジェクトパネルのフォルダ見出し（`Source` / `Tree`）。

    `_section_label` と同じ配色・アイコンに、展開状態を表す三角と件数を足したもの。
    見出しのどこをクリックしても `clicked` が飛び、そのフォルダの中身を開閉する（§4.5）。
    `_section_label` は「ロード済み」パネルがそのまま使い続けるので残してある。
    """

    def __init__(self, text: str, icon_filename: str, expanded: bool = True):
        super().__init__()          # _ClickableRow が WA_StyledBackground を立てる
        self.setStyleSheet("background-color: #333;")
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 4, 6, 4)
        h.setSpacing(4)
        self._arrow = QLabel()
        self._arrow.setFixedWidth(12)      # ▾ と ▸ で字幅が違う（_GroupHeader と同じ作法）
        self._arrow.setAlignment(Qt.AlignCenter)
        self._arrow.setStyleSheet("color: #ccc;")
        h.addWidget(self._arrow)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(_load_svg_icon(icon_filename, QColor("#ccc"), size=14).pixmap(14, 14))
        h.addWidget(icon_lbl)
        text_lbl = QLabel(text)
        text_lbl.setStyleSheet("font-weight: bold; color: #ccc;")
        h.addWidget(text_lbl)
        h.addStretch()
        self._count_lbl = QLabel()
        self._count_lbl.setStyleSheet("color: #888;")
        h.addWidget(self._count_lbl)
        self.set_expanded(expanded)

    def set_expanded(self, expanded: bool):
        self._arrow.setText("▾" if expanded else "▸")

    def set_count(self, n: int):
        self._count_lbl.setText(str(n))
```

### 4.2 `_make_project_row` にインデントを入れる

左マージンだけ変える。行の中身（ドット・名前・補足テキスト）は一切いじらない。

```python
    layout.setContentsMargins(2 + _ITEM_INDENT, 0, 2, 0)   # フォルダの中に見えるよう字下げ
```

`extra_texts` は空リストも受け付ける形なので、Tree 行が `[]` を渡すようになっても
シグネチャの変更は要らない。

### 4.3 プロジェクトグループの組み立てを作り直す

`_make_project_source_section` / `_make_project_tree_section` の 2 メソッドを削除し、
`_make_project_body` と `_make_project_column_header` の 2 本に置き換える。
`_make_project_group` は `body` の作り方だけが変わる（`_project_group` /
`_project_body` / `_project_header` の 3 属性はそのまま残すので `_set_group_expanded`
は無変更）。

```python
    def _make_project_group(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        ...  # Advance ボタンと _GroupHeader は現行のまま
        v.addWidget(self._project_header)

        body = self._make_project_body()          # ← 内側 QSplitter を廃止（§4.3）
        v.addWidget(body, stretch=1)

        self._project_group = container
        self._project_body = body
        return container

    def _make_project_body(self) -> QWidget:
        """プロジェクトグループの中身。共通の列ヘッダー 1 本と、Source / Tree の 2 フォルダを
        1 つのスクロール領域に縦に流す（内側 QSplitter は廃止、§4.3）。"""
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # 列ヘッダーとの列ズレを消すためバー幅を一定にする（§3.2）
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)

        # ヘッダーはスクロール領域の外・上端に固定する。右マージンにバー幅を足すので
        # スクロール領域を先に作ってから組む（§3.2）
        v.addWidget(self._make_project_column_header(
            scroll.verticalScrollBar().sizeHint().width()))
        v.addWidget(_make_separator())

        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(_CONTENT_MARGIN, 2, _CONTENT_MARGIN, 2)
        iv.setSpacing(2)

        self._project_source_folder = _FolderHeader("Source", "ti-cloud.svg")
        self._project_source_folder.clicked.connect(self._toggle_source_folder)
        self._project_source_items = QWidget()
        self._project_source_layout = QVBoxLayout(self._project_source_items)
        self._project_source_layout.setContentsMargins(0, 0, 0, 0)
        self._project_source_layout.setSpacing(2)

        self._project_tree_folder = _FolderHeader("Tree", "ti-tree.svg")
        self._project_tree_folder.clicked.connect(self._toggle_tree_folder)
        self._project_tree_items = QWidget()
        self._project_tree_layout = QVBoxLayout(self._project_tree_items)
        self._project_tree_layout.setContentsMargins(0, 0, 0, 0)
        self._project_tree_layout.setSpacing(2)

        iv.addWidget(self._project_source_folder)
        iv.addWidget(self._project_source_items)
        iv.addWidget(self._project_tree_folder)
        iv.addWidget(self._project_tree_items)
        iv.addStretch()          # 行が少ないときフォルダを上端へ寄せる（§3.1）

        scroll.setWidget(inner)
        v.addWidget(scroll, stretch=1)
        return container
```

**要点**: `_project_source_layout` / `_project_tree_layout` という**属性名を変えない**こと。
`update_project_sources` / `_render_project_trees` / `_clear_layout` がそのまま動く。
アイテムを「フォルダごとの入れ物ウィジェット」に分けるのは、片方だけ作り直しても
もう片方が壊れないようにするため。

### 4.4 共通の列ヘッダー

```python
    def _make_project_column_header(self, scrollbar_width: int) -> QWidget:
        """Source / Tree 共通の列ヘッダー（スクロール領域の外・上端に固定）。

        左右のマージンは、アイテム行の名前ラベル／`Prog.` ラベルの端に 0px で揃うよう
        行側の実測値から組み立てる（§3.2）。右端はスクロールバーの幅ぶん内側へ寄せる
        （バーは常時表示なので幅は変わらない）。
        """
        header = QWidget()
        h = QHBoxLayout(header)
        h.setContentsMargins(_CONTENT_MARGIN + 2 + _ITEM_INDENT, 0,
                             _CONTENT_MARGIN + 2 + scrollbar_width, 0)
        h.setSpacing(4)
        dot_ph = QWidget()
        dot_ph.setFixedSize(10, 10)      # ロード状態ドットの位置
        h.addWidget(dot_ph)
        self._project_name_header = _ClickableLabel("Name")
        self._project_name_header.setStyleSheet("color: #ccc;")
        self._project_name_header.clicked.connect(self._on_name_header_clicked)
        h.addWidget(self._project_name_header, 1)
        self._project_metric_header = _ClickableLabel("Prog.")
        self._project_metric_header.setStyleSheet("color: #ccc; padding-right: 4px;")
        self._project_metric_header.clicked.connect(self._on_metric_header_clicked)
        h.addWidget(self._project_metric_header)
        self._update_project_header_labels()
        return header
```

ソート関連は「Source 専用」ではなくなるので名前から `source` を落とす。
すべて `ui/right_panel.py` 内でしか使われていないことを `grep` で確認済み。

| 変更前 | 変更後 |
|---|---|
| `self._source_sort_field` | `self._sort_field` |
| `self._source_sort_ascending` | `self._sort_ascending` |
| `self._project_source_name_header` | `self._project_name_header` |
| `self._project_source_metric_header` | `self._project_metric_header` |
| `_update_project_source_header_labels` | `_update_project_header_labels` |
| `_on_source_name_header_clicked` | `_on_name_header_clicked` |
| `_on_source_metric_header_clicked` | `_on_metric_header_clicked` |
| `_resort_project_sources` | `_resort_project_rows` |

`_resort_project_rows` は**両フォルダ**を作り直す。

```python
    def _resort_project_rows(self):
        """ヘッダーのクリックで、Source / Tree 両方のフォルダを並べ替え直す。"""
        self._update_project_header_labels()
        if self._last_project_source_args is not None:
            self.update_project_sources(*self._last_project_source_args)
        self._render_project_trees()
```

### 4.5 フォルダの折り畳み

```python
    def _toggle_source_folder(self):
        self._set_folder_expanded(self._project_source_folder, self._project_source_items,
                                  not self._project_source_items.isVisible())

    def _toggle_tree_folder(self):
        self._set_folder_expanded(self._project_tree_folder, self._project_tree_items,
                                  not self._project_tree_items.isVisible())

    @staticmethod
    def _set_folder_expanded(folder: _FolderHeader, items: QWidget, expanded: bool):
        """フォルダの中身を出し入れする。

        グループ見出しの折り畳み（`_set_group_expanded`）と違い、`maximumHeight` の固定は
        要らない ― 親が QSplitter ではなく素の QVBoxLayout なので、子を隠せばその分だけ
        素直に縮む（§3.1 で実測）。
        """
        items.setVisible(expanded)
        folder.set_expanded(expanded)
```

折り畳み中も `update_project_*` は従来どおり呼ばれ、隠れたまま行を作り直す
（隠れた親に追加したウィジェットは隠れたままなので、勝手に開くことはない）。
これは `docs/panel_collapse_plan.md` の方針と同じ。

### 4.6 `update_project_sources` / `update_project_trees`

変えるのは 3 点だけで、行の作り方・右クリックの配線・ハイライトは現行のまま。

1. 各レイアウト末尾の **`addStretch()` を削除する**。
   ストレッチは `_make_project_body` の外側レイアウト末尾に 1 本あれば足りる。
   フォルダごとの入れ物の中に置くと、入れ物が中身以上に伸びてフォルダ間に空白が空く
2. 末尾で **`set_count(件数)`** を呼ぶ
3. Tree 行から**点数列を落とす**

```python
    def update_project_trees(self, tree_names: dict[int, str],
                              tree_loaded: dict[int, bool]):     # ← n_points を削除
        """プロジェクトパネルのTreeフォルダを再構築する。"""
        self._last_project_tree_args = (tree_names, tree_loaded)
        self._render_project_trees()

    def _render_project_trees(self):
        if self._last_project_tree_args is None:
            return
        tree_names, tree_loaded = self._last_project_tree_args
        ids = sorted(tree_names.keys(), key=lambda tid: tree_names[tid],
                     reverse=not self._sort_ascending)      # 向きは共通ヘッダーに従う（§5）

        _clear_layout(self._project_tree_layout)
        self._project_tree_rows = {}
        for tree_id in ids:
            name = tree_names[tree_id]
            loaded = tree_loaded.get(tree_id, False)
            label = _InlineEditLabel(name)
            label.name_changed.connect(lambda new, tid=tree_id: self.sig_tree_renamed.emit(tid, new))
            row = _make_project_row(loaded, label, name, [])   # ← 点数を出さない
            ...                                                #    （以下は現行のまま）
        self._project_tree_folder.set_count(len(ids))          # addStretch() は置かない
        self._refresh_project_row_styles()
```

`format_point_count` を使う箇所が無くなるので、**ファイル先頭の
`from core.format_utils import format_point_count` を削除する**
（`core/format_utils.py` 自体は他から使われているので残す）。

### 4.7 `main.py` — 引数が 1 つ減るのに追従する

`_refresh_tree_panel`（`main.py:964` 付近）の 1 箇所だけ。

```python
        self.right_panel.update_project_trees(
            self.store.tree_names,
            {tid: self.store.is_tree_loaded(tid) for tid in self.store.meta.trees},
        )
```

`{tid: t.n_points ...}` の dict を作らなくなるぶん、個体が数百件あるプロジェクトでは
再描画のたびの辞書構築が 1 本減る（誤差の範囲だが、少なくとも増えはしない）。
`main.py` の変更はこれだけ。**シグナルの `connect` には一切触らない。**

### 4.8 ファイル冒頭のコメント

`ui/right_panel.py` 冒頭の構成図と関数一覧はこのリポジトリの慣習なので必ず更新する。

- 冒頭の箱図を、プロジェクト側が「共通ヘッダー＋ Source / Tree の 2 フォルダ」に
  なったことが分かる形に描き直す
- 関数一覧から `_make_project_source_section` / `_make_project_tree_section` を消し、
  `_make_project_body` / `_make_project_column_header` / `_toggle_source_folder` /
  `_toggle_tree_folder` / `_set_folder_expanded` を足す。§4.4 の改名も反映する
- 公開 API の欄で `update_project_trees` の引数が変わったことに触れる
- `_FolderHeader` と `_GroupHeader`、`_set_folder_expanded` と `_set_group_expanded` は
  **名前が似ていて役割が違う**ので、一言ずつ区別を書いておく

### 4.9 ドキュメント

| ファイル | 変更 |
|---|---|
| `docs/project_panel_folder_plan.md` | 本書（新規） |
| `CLAUDE.md` の `right_panel.py` の項 | 「プロジェクト」グループの記述を差し替え。内側 QSplitter が無くなったこと、フォルダ 2 つと共通ヘッダーになったこと、Tree 行の点数が消えたこと（Advance テーブルへ）、`ScrollBarAlwaysOn` の理由。「ロード済み」側の記述は**変えない** |
| `docs/data_structure.md` §11.1 / §11.2 | §11.1 の箱図をプロジェクト側だけ描き直し、§11.2 の「未ロードでも未分類 %・個体の点数を表示できる」から**個体の点数を外す** |
| `README.md` | **触らない**（右パネルの構造には踏み込んでいない） |

### 4.10 テスト

追加しない。`tests/` は `core/` 専用で Qt を import しない方針で、今回の変更は
`core/` に一切及ばない。`pytest tests/ -q` が従来どおり通ることだけ確認する。

---

## 5. ソートの扱い（共通ヘッダーの帰結）

`Prog.` は Source にしか値が無いのに、ヘッダーは 1 本になる。挙動を次のように決める。

- ソートの状態は `(_sort_field, _sort_ascending)` の **1 組だけ**。両フォルダで共有する
- `Name` … 両フォルダとも名前キー。向きも共通
- `Prog.` … **Source** は未分類 % キー。**Tree** は値が無いので名前キーのまま、
  **向きだけ**共通の `_sort_ascending` に従う

つまり「並べ替えの**向き**はパネル全体で 1 つ、**キー**はその列に値がある方にだけ効く」。
`Prog. ▾` を押したとき Tree の名前順が降順に反転するが、これは**そういう仕様**として扱う。

却下した代案:

| 案 | 却下理由 |
|---|---|
| `Prog.` は Source にだけ効かせ、Tree は常に名前昇順で固定 | ヘッダーの `▴`/`▾` が Tree に対して嘘になる。「向きの指示だけは全体に効く」ほうが、共通ヘッダーとしての説明がつく |
| フォルダごとにソート状態を持ち、フォルダ見出しをクリックで並べ替え | 折り畳みのクリックと衝突する。状態が 2 組に増え、ヘッダーを共通化した意味が薄れる |
| Tree にも `Prog.` 相当の値（例: 点数）を出して両方ソート可能にする | 今回「Tree の点数はパネルから外し Advance で見る」と決めた方針と矛盾する |

---

## 6. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `QTreeWidget` に全面的に置き換える | 展開折り畳み・列ヘッダー・ソートが標準機能で手に入る代わりに、行の中身（`_load_status_dot`・`_InlineEditLabel` のインライン改名・`_ClickableRow` の右クリック選択ハイライト）をすべて `setItemWidget` で載せ替える必要があり、`ui/widgets.py` の既存部品との噛み合わせを作り直すことになる。しかも「ロード済み」パネルは手組みの行のまま残るので、右パネルの中に 2 つの流儀が同居する。将来 Source の下に Tree をぶら下げる（§8）ところまで行くなら再検討に値するが、今回の変更だけのために払うコストではない |
| 列ヘッダーをスクロール領域の**中**（フォルダの上）に置く | スクロールで流れてしまい、下のほうを見ているときに列の意味が分からなくなる。共通ヘッダーにする目的と真逆 |
| スクロールバーの出入りに合わせてヘッダーの右マージンを動的に追従させる | §3.2 で実測。`rangeChanged` も `Show`/`Hide` の `eventFilter` も 1 フレーム遅れ、行が減ってバーが消える側では復帰しない。常時表示のほうが確実で、コードも 1 行で済む |
| `Name` / `Prog.` / `点数` の 3 列にして該当しない欄を空にする | 幅 180〜500px のパネルで 3 列は窮屈で、名前が真っ先に潰れる。空欄が並ぶ見た目も良くない |
| 内側の `QSplitter` を残したまま、各セクションの中だけフォルダ風にする | 「1 本のツリー」に見せたいのに、真ん中にドラッグハンドルが残って分断される。共通ヘッダーも 2 つのスクロール領域にまたがることになり、§3.2 の列合わせが 2 箇所ぶん必要になる |
| フォルダの折り畳み状態を `QSettings` で永続化する | このリポジトリは `QSettings` を一切使っておらず（`grep` で 0 件）、ウィンドウ位置も `QSplitter` の配分も保存していない。ここだけ保存し始めるのは一貫性を欠く（`docs/panel_collapse_plan.md` と同じ判断） |

---

## 7. 意図的な妥協

- **縦スクロールバーが常に出る。** 行が少なくても 14px ぶんの帯が見える。
  列が 0px で揃うこととの引き換え（§3.2）。「ロード済み」パネルは従来どおり自動表示なので、
  2 つのグループでバーの出方が違って見える
- **Source / Tree の表示量を手で配分できなくなる。** 内側 `QSplitter` のドラッグハンドルが
  無くなるため。代わりにフォルダの折り畳みで「片方を畳んでもう片方を広く見る」ができる
- **個体の点数がパネルから見えなくなる。** Advance テーブル（見出しの `Advance` ボタン）で
  見る。ソースの点数が既にそちらへ移っている（`docs/advance_table_plan.md` §4.1）ので、
  方向としては揃う
- **空のフォルダは見出しだけが残る。** 「（なし）」のようなプレースホルダ行は出さない。
  件数 `0` と三角で判断できる
- **折り畳み状態はアプリ再起動で両方展開に戻る**（§6 の最終行と同じ理由）

---

## 8. 将来の余地（今回はやらない）

- **Source フォルダの下に、そのソースから作った個体をぶら下げる**（2 階層のツリー）。
  「フォルダ」という比喩を最後まで推すならここが本命だが、個体は複数ソースにまたがりうるか、
  未分類に戻した個体（`docs/unassign_tree_plan.md`）をどこに置くか、といったデータ側の
  整理が先に要る。そこまで行くなら `QTreeWidget` への移行（§6）も同時に再検討する
- ~~**「ロード済み」グループも同じフォルダ構造に揃える。** Identify のスクロール
  （`docs/identify_scroll_plan.md` の `_scroll_row_to_top`）がセクションごとの
  `QScrollArea` を前提にしているので、そこを 1 本のスクロール領域向けに書き直す必要がある~~
  → **実施済み**（`docs/loaded_panel_folder_plan.md`、20260914）。`_scroll_row_to_top` は
  `docs/identify_scroll_plan.md` §11 のとおり `mapTo` ベースに書き直した。
- **フォルダ見出しへの検索欄・フィルタ**。現状 `Advance` テーブル側に検索がある
  （`docs/advance_search_plan.md`）ので、パネル側にも要るかは使ってみてから決める

---

## 9. 手動確認

プロジェクトを開いた状態で、次を目で確かめる。

1. `Source` / `Tree` の 2 フォルダが 1 つのスクロール領域に縦に並び、間にドラッグ
   ハンドルが無い
2. 列ヘッダーが上端に固定され、スクロールしても流れない。
   `Name` の左端がアイテム行の名前の左端と、`Prog.` の右端が Source 行の `%` の右端と
   **ずれていない**（ソースを大量にインポートしてスクロールバーが動く状態でも）
3. フォルダ見出しをクリックすると `▾`/`▸` が変わり、その中のアイテムだけが出入りする。
   もう片方のフォルダは動かない。両方畳むと見出し 2 本が上端に張り付く
4. 「プロジェクト」グループ見出し（`▾ プロジェクト`）の折り畳みが従来どおり効く。
   `Advance` ボタンを押してもグループが畳まれない
5. アイテム行が字下げされ、フォルダの中にあるように見える
6. `Name` / `Prog.` のクリックで**両フォルダ**が並べ替わり、`▴`/`▾` が移動する
7. Tree 行に点数が出ない。Advance テーブルには従来どおり点数が出る
8. 行の右クリックメニュー（ロード / アンロード / 隣接 / 名前を変更 / 未分類に戻す）が
   従来どおり出て、右クリックした行がハイライトされる
9. 個体のダブルクリックと右クリック「名前を変更」でインライン編集が始まり、確定できる
10. ロード／アンロード後に件数と `●`/`○` が正しく更新される。
    フォルダを畳んだ状態でロードしてから開いても、中身が正しい
11. 個体が 0 件のプロジェクトで `Tree` フォルダの件数が `0` になり、落ちない
12. 「ロード済み」グループが**まったく変わっていない**。Identify で該当行が
    ロード済みパネルの上端までスクロールする挙動も従来どおり

加えて `QT_QPA_PLATFORM=offscreen` で `RightPanel` を描画し、
フォルダ展開・片方折り畳み・両方折り畳みの各状態で、
共通ヘッダーと行の `Prog.` 右端 / `Name` 左端の x 座標のズレが 0px であることを報告する。

---

## 10. 実装プロンプト

> `ui/right_panel.py` の「プロジェクト」グループを、`Source` / `Tree` の 2 フォルダと
> その中にインデントして並ぶアイテム行の構造に組み替え、列ヘッダーを 1 本に共通化してください。
> 計画は `docs/project_panel_folder_plan.md` にあります。
>
> 1. `_FolderHeader(_ClickableRow)` クラスと `_ITEM_INDENT` / `_CONTENT_MARGIN` 定数を
>    足す（§4.1）。**`_section_label` は削除しないこと** ―「ロード済み」パネルが使い続ける。
> 2. `_make_project_row` の左マージンにインデントを足す（§4.2）。行の中身は変えないこと。
> 3. `_make_project_source_section` / `_make_project_tree_section` を削除し、
>    `_make_project_body` / `_make_project_column_header` に置き換える（§4.3・§4.4）。
>    **内側の `QSplitter` は廃止**。`_project_source_layout` / `_project_tree_layout` の
>    **属性名は変えない**こと。スクロール領域は `Qt.ScrollBarAlwaysOn` にし、
>    ヘッダーの左右マージンは §4.4 の式どおりに組むこと（ハードコードしない）。
> 4. `_toggle_source_folder` / `_toggle_tree_folder` / `_set_folder_expanded` を足す（§4.5）。
>    フォルダの折り畳みに `maximumHeight` の固定は**不要**（`_set_group_expanded` とは別物）。
> 5. ソート関連の属性・メソッドから `source` を落として共通化し、`_resort_project_rows` が
>    両フォルダを作り直すようにする（§4.4）。`Prog.` のときの Tree の扱いは §5 のとおり。
> 6. `update_project_sources` / `_render_project_trees` から末尾の `addStretch()` を外し、
>    `set_count` を呼び、Tree 行の点数列を落とす（§4.6）。
>    `update_project_trees` から `n_points` 引数を削除し、
>    `from core.format_utils import format_point_count` の import も消すこと。
> 7. `main.py` の `_refresh_tree_panel` を新しい引数に合わせる（§4.7）。
>    **`main.py` の変更はこの 1 箇所だけ**。シグナルの増減・`connect` の変更はしないこと。
> 8. 「ロード済み」グループのコード（`_make_loaded_*` / `update_loaded_*` /
>    `_scroll_row_to_top` / `set_highlight`）には**一切触らないこと**。
> 9. `ui/right_panel.py` 冒頭の構成図と関数一覧を更新する（§4.8）。
>    `CLAUDE.md` の `right_panel.py` の項と `docs/data_structure.md` §11.1・§11.2 も
>    更新する（§4.9）。`README.md` は触らないこと。
> 10. テストは追加しない（§4.10）。`pytest tests/ -q` が従来どおり通ることを確認し、
>     さらに `QT_QPA_PLATFORM=offscreen` で `RightPanel` を描画して、§9 末尾の
>     列ズレ（`Prog.` 右端 / `Name` 左端）が 0px であることを実測して報告すること。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加・削除・改名した
> メソッドを必ず反映すること。コミットはしないこと。
