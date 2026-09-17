# LAS出力ダイアログ：全選択・全解除ボタンを見出しのチェックボックスに置き換え、見出しを上下にピン留めする

**この計画は実装したが v02 で置き換えた。現行の設計は
`docs/export_select_header_plan_v02.md` を見ること。**

左パネルの `Export LAS` から開くダイアログ（`ui/export_dialog.py`、`ExportSelectionDialog`）について、

1. **`[全選択]` / `[全解除]` ボタンを廃止**し、代わりに
   `Source (...)` / `Tree (n)` という**見出しの左端にチェックボックス**を置いて、
   そのグループだけをまとめて選択・解除できるようにする
2. **見出しをスクロール領域に浮かせ、上端・下端にピン留めする**。
   ソースが何十件あっても **`Tree` の見出しが常に一覧の最下部に見えている**ようにし、
   スクロールせずに `Tree` の一括選択に手が届くようにする

ための計画。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **`core/` にも永続層（`project.json` / `revs/` / `data/`）にも `TreeStore` にも触らない。**
  今回の変更は「ダイアログの中でチェックボックスをどう見せて、どう操作させるか」だけ
- ダイアログの**戻り値の形も変えない**（`(source_ids, tree_ids)` か `None`）。
  `main.py` 側の `MistApp._on_export_points` は 1 行も変更しない
- `ui/adjacent_load_dialog.py` は**今回触らない**。
  `docs/adjacent_select_header_plan.md`（未実装）はそのまま生かす（§5・§9）

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 対象ダイアログ | **`ExportSelectionDialog` のみ**。`AdjacentLoadDialog` は今回対象外（§5） |
| 廃止するもの | `__init__` の `select_buttons`（`[全選択]` `[全解除]` の `QHBoxLayout`）と `_set_all_checked` メソッド |
| 新しい操作 | **グループ見出しの左端に `QCheckBox` を 1 つずつ**（`Source` に 1 つ、`Tree` に 1 つ）。押すとそのグループだけに効く |
| 押したときの動作 | **そのグループの行が全部チェック済みなら全解除、そうでなければ全選択**（2 択。§4.5） |
| 見出しの見た目 | **3 状態**。全部チェック=☑、一部=■（`PartiallyChecked`）、全部オフ=☐。行の操作に追従して自動で変わる |
| 3 状態の数え方 | **そのグループの全行**。このダイアログには無効な行が無い（§2.2・§6） |
| 3 状態への巡回 | **させない。** クリックは常に「全選択」か「全解除」の 2 択に倒す（Qt 既定の 3 状態巡回を `clicked` ハンドラで上書きする、§3.1） |
| 見出しの位置 | **`QScrollArea` の viewport の子として浮かせる**。流し込み側には同じ高さの空きウィジェット（スペーサ）を置いて場所だけ確保する（§3.3・§4.6） |
| ピン留めの規則 | 自然位置を `0`（上端）と `viewport高 − 見出し高`（下端）で挟む。後ろのセクションの見出しが前の見出しを押し上げる（§4.4） |
| 出したい効果 | ソースが多くても **`Tree` の見出しが下端に貼り付いて見えている**。`Tree` までスクロールすると自然位置へ戻り、`Source` の見出しは押し上げられて消える |
| 見出しウィジェットの作り方 | `ui.right_panel._section_label` に**省略可能な `leading` 引数**を足して、左端にウィジェットを差せるようにする（§4.1。`docs/adjacent_select_header_plan.md` §4.1 と**同一の変更**） |
| 左端の位置 | 浮かせた見出しの `x` と `width` は**スペーサの実測値をそのまま使う**。行と同じレイアウトに並んでいるので、行のチェックボックスと左端が必ずそろう（§3.4） |
| 3 状態の判定 | **純関数 `_group_check_state`** を `ui/widgets.py` に置く（`QApplication` 不要 → `tests/` で検証できる）。将来 `adjacent_load_dialog.py` からも使う（§9） |
| ピン留めの計算 | **純関数 `_sticky_positions`** を `ui/export_dialog.py` のモジュール関数にする（同じく `QApplication` 不要、§4.4） |
| 見出しの件数表示 | `Source (12, unclassified only)` / `Tree (34)`。従来の `Source (unclassified only)` / `Tree` に件数を足す |
| セクション間の区切り線 | **廃止する。** `#333` の見出しバー自体が区切りになるうえ、下端にピン留めした `Tree` 見出しのすぐ下に線が来て汚い（§5） |
| ダイアログの初期サイズ | `resize(300, 500)` は**変えない**（ボタン 1 段ぶん一覧が伸びるだけ、§6） |
| 再描画のきっかけ | 垂直スクロールバーの `valueChanged` ＋ viewport / 一覧コンテナの `Resize`（`eventFilter`）＋ `showEvent`（§4.7） |
| 一括操作中の再入 | `_suppress_row_sync` フラグで抑止し、ループのあとに 1 回だけ集計し直す（§3.2） |
| キーボード | 見出しのチェックボックスは Tab で到達でき、**Space でも同じ 2 択**が効く（`clicked` はキーボード操作でも出る）。ただし**タブ順は行より後ろ**になる（§6） |

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 いまのボタン（`ui/export_dialog.py` `__init__`）

```python
select_buttons = QHBoxLayout()
btn_all = QPushButton("全選択")
btn_none = QPushButton("全解除")
btn_all.clicked.connect(lambda: self._set_all_checked(True))
btn_none.clicked.connect(lambda: self._set_all_checked(False))
select_buttons.addWidget(btn_all)
select_buttons.addWidget(btn_none)
select_buttons.addStretch()
layout.addLayout(select_buttons)
```

- `QVBoxLayout` の**先頭**（`QScrollArea` の上）に置かれている
- `_set_all_checked` は **Source と Tree の両方**をまとめて動かす。グループ単位で
  選べないのが今回の動機

```python
def _set_all_checked(self, checked: bool):
    for checkbox in self._source_checkboxes.values():
        checkbox.setChecked(checked)
    for checkbox in self._tree_checkboxes.values():
        checkbox.setChecked(checked)
```

### 2.2 `AdjacentLoadDialog` との違い（ここが今回の実装を軽くする）

`docs/adjacent_select_header_plan.md` は隣接ロードダイアログ向けの計画で、作りはよく似ているが
**3 つの前提が違う**。そのぶん今回は簡単になる。

| 論点 | `AdjacentLoadDialog` | `ExportSelectionDialog`（今回） |
|---|---|---|
| 行の無効化 | ロード済みの行は `setEnabled(False)`。3 状態の数から除く配慮が要る | **無効な行が無い。** 全行がそのまま数に入る（同計画 §6 は不要） |
| 一覧の作り直し | `サーチ`・距離変更のたびに `_clear_list` → `deleteLater`。辞書のリセット忘れで `RuntimeError` | **`__init__` で一度組み立てるだけ。** 作り直しが無いので同計画 §3.3 の事故が起きない |
| 一覧が空の状態 | 「サーチを押してください」のプレースホルダがある | **無い。** 呼び出し側（`MistApp._on_export_points`）が `meta.sources` と `meta.trees` が両方空のときに警告して返すので、行が 0 件のダイアログは開かない |

したがって今回は**`isEnabled()` での絞り込みも、見出しの `setEnabled(False)` も、
`_clear_list` への追記も要らない**。新しく増えるのは見出しの生成・同期・
ピン留めの 3 つだけである。

### 2.3 行の組み立て（`__init__` の中）

```python
if source_names:
    list_layout.addWidget(_section_label("Source (unclassified only)"))
    for source_id, name in source_names.items():
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        checkbox = QCheckBox()
        checkbox.setChecked(True)
        row_layout.addWidget(checkbox)
        row_layout.addWidget(_ColorSwatch(source_colors[source_id]))
        row_layout.addWidget(QLabel(name))
        row_layout.addStretch()
        list_layout.addWidget(row)
        self._source_checkboxes[source_id] = checkbox

if source_names and tree_names:
    list_layout.addWidget(_make_separator())

if tree_names:
    list_layout.addWidget(_section_label("Tree"))
    ...
```

- 見出しは `_section_label` の**戻り値をその場で `addWidget` している**だけで、どこにも
  保持していない。チェックボックスを差してピン留めするには**参照を持つ必要がある**（§4.3）
- **`checkbox.toggled` はどこにも繋がっていない。** いまは行を押しても何も起きない
  （隣接ダイアログはメモリ見積もりに繋いでいる）。見出しの 3 状態を追従させるために
  ここに繋ぐ（§4.5）
- `setChecked(True)` は `addWidget` より前。接続を**その後ろ**に足せば、
  組み立て中に `_on_row_toggled` が飛ぶ心配は無い（§4.3）
- 行のレイアウトは `setContentsMargins(0, 0, 0, 0)`。**チェックボックスが行の左端そのもの**
- 片方のグループが 0 件なら**その見出しごと出ない**（`_group_checkboxes` を `dict` にする理由、§3.5）
- `source_names` は「未分類点が残っているソース」だけを渡される。見出しの
  `(unclassified only)` はその注記なので**残す**（§1 の件数表示）

### 2.4 スクロール領域（`__init__` の中）

```python
scroll = QScrollArea()
scroll.setWidgetResizable(True)
container = QWidget()
list_layout = QVBoxLayout(container)
list_layout.setSpacing(2)
list_layout.setContentsMargins(2, 2, 2, 2)
...
list_layout.addStretch()
scroll.setWidget(container)
layout.addWidget(scroll, stretch=1)
```

- `scroll` も `container` も**ローカル変数**。ピン留めにはスクロール量と viewport の大きさが
  要るので、**`self._scroll` / `self._list_container` として持ち直す**（§4.3）
- `setWidget(container)` により `container` は **`scroll.viewport()` の子**になる。
  見出しを同じ viewport の子にして `raise_()` すれば、行の上に重なって描かれ、
  **viewport の外にはみ出したぶんは自動でクリップされる**（§4.6）
- `setWidgetResizable(True)` ＋ 横方向の最小幅を張る要素が無いので、**水平スクロールバーは出ない**

### 2.5 `_section_label`（`ui/right_panel.py`）

```python
def _section_label(text: str, icon_filename: str | None = None) -> QWidget:
    container = QWidget()
    container.setStyleSheet("background-color: #333;")
    h = QHBoxLayout(container)
    h.setContentsMargins(6, 4, 6, 4)
    h.setSpacing(4)
    if icon_filename is not None:
        ...
    text_lbl = QLabel(text)
    text_lbl.setStyleSheet("font-weight: bold; color: #ccc;")
    h.addWidget(text_lbl)
    h.addStretch()
    return container
```

- **`right_panel.py` 自身からの呼び出しはもう無い。** 使っているのは
  `ui/adjacent_load_dialog.py` と `ui/export_dialog.py` の 2 つだけで、
  `CLAUDE.md` に「**消すな**」と明記されている（`right_panel.py` の docstring にも同じ注記）
- 左余白が **6px**。行側は 0px なので、**このままチェックボックスを足すと 6px ずれる**（§3.4）
- `icon_filename` は**両呼び出し元とも渡していない**

### 2.6 `docs/adjacent_select_header_plan.md` の実装状況

**未実装。** `ui/adjacent_load_dialog.py` には `[全選択]` / `[全解除]` が残っており、
`_section_label` に `leading` も入っていない。つまり **§4.1（`leading` の追加）は
今回が初回**であり、隣接側の計画の §4.1 は今回で満たされることになる（§9）。

---

## 3. 危ないところ（実装前に押さえる）

### 3.1 `setCheckState(PartiallyChecked)` は tristate を**勝手に True にする**

Qt5 の `QCheckBox::setCheckState` は、渡された状態が `Qt::PartiallyChecked` のとき
内部で `tristate = true` を立てる。つまり
**「`setTristate(False)` のままプログラムからだけ ■ を出す」逃げ道は無い。**
一度でも ■ になった見出しは、以後ユーザーのクリックで
**☐ → ■ → ☑ → ☐ と 3 状態を巡回する**ようになる。

「一部選択」をユーザーが自分で作れてしまうのは意味が無い（行を直接いじればよい）ので、
**クリックの結果は必ずこちらで上書きする**：

- 見出しは `setTristate(True)` を明示する（どうせ True になるので隠さない）
- 繋ぐのは **`clicked`**。`clicked` は**人の操作（マウス・Space）のときだけ**出て、
  プログラムの `setCheckState` では出ない。だから `_sync_group_headers` から
  ハンドラへ戻る再入を考えなくてよい
- ハンドラは Qt が設定した途中状態を**読まない**。行の実態から目標値を決め、
  最後に `_sync_group_headers` が見出しを正しい 3 状態に置き直す

同じスロットの中で同期的に上書きするので、途中状態が画面に見えることはない。

### 3.2 一括操作で行の `toggled` が N 回飛ぶ

`_on_group_header_clicked` が `setChecked` をループで呼ぶと、行ごとに `toggled` が飛ぶ。
そこに見出し同期（全行走査）をぶら下げると **O(n²)** になる。出力対象の一覧は
ソース数十・個体数百になりうるので、素直に潰しておく。

```python
self._suppress_row_sync = True
try:
    for cb in boxes:
        cb.setChecked(target)
finally:
    self._suppress_row_sync = False
self._sync_group_headers()
```

`_on_row_toggled` は先頭で `if self._suppress_row_sync: return`。
`try/finally` にするのは、途中で例外が出てもフラグが立ちっぱなしにならないようにするため
（立ちっぱなしになると、以後**行を押しても見出しの 3 状態が変わらない**という
分かりにくい壊れ方をする）。

### 3.3 浮かせた見出しは**レイアウトの高さを持たない**

見出しを `scroll.viewport()` の子にすると、`list_layout` からは見えなくなる。
何も置かなければ**セクションの先頭に見出し 1 段ぶんの隙間が空かず、
自然位置（＝ピン留めしていないときの位置）に見出しが行を覆いかぶさる。**

そこで**流し込み側に同じ高さの空きウィジェット（スペーサ）を置く**。

- スペーサは `QWidget()` を `setFixedHeight(見出しの高さ)` にしただけのもの。
  背景も枠も無いので**見えない**
- 高さは**必ず見出しの実測値**（`header.sizeHint().height()` を
  `setFixedHeight` してからの `header.height()`）を使う。定数を書かない。
  ずれると、ピン留めが外れる瞬間に見出しが 1〜2px 飛んで見える
- スペーサは行と**同じレイアウトに同じ順で**並ぶので、その `x` / `width` / `y` が
  そのまま「見出しがあるべき場所」になる（§3.4・§4.4）

### 3.4 見出しと行のチェックボックスの左端をそろえる

2 段構えで対処する。

1. **`_section_label` 側**：`leading` を渡したときだけ**左余白を 0 にする**
   （`_section_label` の中で分岐）。`icon_filename` も `leading` も渡さない既存の呼び出し
   （`adjacent_load_dialog.py`）は **1px も変わらない**
2. **ピン留め側**：浮かせた見出しの `setGeometry` に、**スペーサの実測 `x` と `width`**
   をそのまま渡す。`list_layout` の `contentsMargins(2, 2, 2, 2)` を式に書き写さずに済み、
   将来マージンを変えても自動で追従する

見出しと行のチェックボックスはどちらも**テキストなしの素の `QCheckBox`** なので、
インジケータ幅は同じ。左端をそろえれば縦に一直線になる。

### 3.5 グループが片方しか無い場合

`Source` だけ（全個体が既に分類済みでない＝未分類点が残っているソースのみ）、
あるいは `Tree` だけ（未分類点がもう無い）という結果は普通に起きる。

- `_group_checkboxes` は **`dict[str, QCheckBox]`**（キーは `"source"` / `"tree"`）にし、
  `_sync_group_headers` は**辞書にあるものだけ**を回す
- ピン留めの対象は `self._sections`（**表示順のリスト**）で持つ。
  1 件でも 0 件でも `_sticky_positions` はそのまま動く（§4.4 の表）

### 3.6 浮かせた見出しは**不透明でなければならない**

`_section_label` の背景は `container.setStyleSheet("background-color: #333;")` で入っている。
いまは行と重ならないので問題になっていないが、**行の上に浮かせると、
背景が塗られていない場合に下の行が透けて見える。**

Qt では、スタイルシートの背景は**カスタム `QWidget` サブクラスだと
`WA_StyledBackground` を付けないと描かれない**（`ui/widgets.py` の `_ClickableRow` の
コメントにあるとおり）。`_section_label` が返すのは素の `QWidget` なので現状は描かれているが、
**浮かせるときは明示的に `setAttribute(Qt.WA_StyledBackground, True)` を付ける**。
`_section_label` 本体は変えず、`ui/export_dialog.py` の側で 1 行付けるだけにする
（隣接ダイアログの見え方に影響させないため）。

### 3.7 `__init__` の時点では**まだ大きさが決まっていない**

`self._scroll.viewport().height()` も `spacer.y()` も、ウィジェットが表示されて
レイアウトが走るまで正しい値にならない。`__init__` の末尾で `_reposition_headers()` を
呼んでも、そこで得られるのは仮の値である。

そこで**きっかけを 3 つ**用意する（§4.7）：

- `verticalScrollBar().valueChanged` … スクロールしたとき
- `eventFilter` で `QEvent.Resize` … viewport と一覧コンテナの大きさが変わったとき
  （初回表示時とダイアログのリサイズ時の両方でここを通る）
- `showEvent` … 表示直後の 1 回（＋ `QTimer.singleShot(0, ...)` で
  レイアウト確定後にもう 1 回）

`eventFilter` は **`return super().eventFilter(obj, event)`** で必ず素通しにする。
`True` を返すと viewport のリサイズ処理そのものを食い止めてしまう。

### 3.8 `setGeometry` から再入しない

`_reposition_headers` が呼ぶのは**浮かせた見出しの `setGeometry` だけ**で、
viewport も `_list_container` も動かさない。だから `Resize` の `eventFilter` から
`_reposition_headers` を呼んでも**無限ループにはならない**。
逆に言えば、ここで `_list_container` のサイズや `list_layout` を触ってはいけない。

### 3.9 使わなくなる import

- `_make_separator`：セクション間の区切り線を廃止する（§1）ので、
  このファイルでの**使い道が無くなる**。`from ui.widgets import _ColorSwatch, _make_separator` から外す
- `QPushButton`：`[全選択]` `[全解除]` を消すと**このファイルでは 1 か所も使わなくなる**
  （OK/Cancel は `QDialogButtonBox`）。import から外す
- `QHBoxLayout` は**残す**（行のレイアウトが使っている）

---

## 4. 実装

### 4.1 `ui/right_panel.py`：`_section_label` に `leading` を足す

**追加は省略可能な引数 1 つだけ。既存の呼び出しの見た目は変わらない。**
（`docs/adjacent_select_header_plan.md` §4.1 と**同一の変更**。あちらより先に入る、§9）

```python
def _section_label(text: str, icon_filename: str | None = None,
                   leading: QWidget | None = None) -> QWidget:
    """セクション見出し用のウィジェット。アイコン（任意）＋テキストを横並びにし、
    背景色を付けて本文行と視覚的に区別する。

    `leading` を渡すと、アイコン・テキストより前（左端）にそのウィジェットを置き、
    **左の余白を 0 にする**。`ui/export_dialog.py` がグループ一括選択の
    チェックボックスを、下の行のチェックボックス（行の左余白は 0）と縦にそろえて
    置くために使う（docs/export_select_header_plan.md §3.4）。既定は None で、
    そのときは従来どおり左余白 6px（`ui/adjacent_load_dialog.py` 側は変わらない）。
    """
    container = QWidget()
    container.setStyleSheet("background-color: #333;")
    h = QHBoxLayout(container)
    h.setContentsMargins(0 if leading is not None else 6, 4, 6, 4)
    h.setSpacing(4)
    if leading is not None:
        h.addWidget(leading)
    if icon_filename is not None:
        icon_lbl = QLabel()
        icon_lbl.setPixmap(_load_svg_icon(icon_filename, QColor("#ccc"), size=14).pixmap(14, 14))
        h.addWidget(icon_lbl)
    text_lbl = QLabel(text)
    text_lbl.setStyleSheet("font-weight: bold; color: #ccc;")
    h.addWidget(text_lbl)
    h.addStretch()
    return container
```

`right_panel.py` の**それ以外は 1 行も変えない**（`QWidget` は既に import 済み）。

### 4.2 `ui/widgets.py`：3 状態を決める純関数を足す

**置き場所は `ui/widgets.py`。** `ui/export_dialog.py` の中ではなく共通ヘルパー側に置くのは、
`docs/adjacent_select_header_plan.md` が**同じ関数を必要としている**ためで、
あちらを実装するときに**定義をもう 1 つ書くのではなく import させる**ためである（§9）。

`Qt` は既に `PyQt5.QtCore` から import 済みなので、import の追加は無い。
`_make_separator` の下あたりに置く：

```python
def _group_check_state(flags: list[bool]) -> Qt.CheckState:
    """グループ見出しのチェックボックスの3状態を、そのグループの行のチェック状態の
    並びから決める（docs/export_select_header_plan.md §4.2）。

    空（そのグループの行が無い）なら Unchecked。全部 True なら Checked。
    混ざっていれば PartiallyChecked。

    `QApplication` を立てずに呼べるので tests/ で検証できる
    （tests/test_action_delegate.py と同じ立ち位置）。

    呼び出し側が「数に入れる行」を選んでから渡す。`ui/export_dialog.py` は
    無効な行が無いので全行を渡す（同 §2.2）。将来 `ui/adjacent_load_dialog.py` が
    使うときは、ロード済み（無効）の行を除いてから渡すことになる
    （docs/adjacent_select_header_plan.md §6）。
    """
    if not flags:
        return Qt.Unchecked
    if all(flags):
        return Qt.Checked
    if any(flags):
        return Qt.PartiallyChecked
    return Qt.Unchecked
```

### 4.3 `ui/export_dialog.py`：import と `__init__`

import を差し替える（`QPushButton` と `_make_separator` を外し、`QtCore` 系と
`_group_check_state` を足す、§3.9）：

```python
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QScrollArea, QWidget, QCheckBox,
    QDialogButtonBox,
)
from PyQt5.QtCore import Qt, QEvent, QPoint, QTimer

from ui.widgets import _ColorSwatch, _group_check_state
from ui.right_panel import _section_label
```

`__init__` は次の形になる（変更点にコメントを付けた）：

```python
def __init__(self, parent, source_names: dict[int, str], source_colors: dict[int, list[float]],
             tree_names: dict[int, str], tree_colors: dict[int, list[float]]):
    super().__init__(parent)
    self.setWindowTitle("出力する点群を選択")

    self._source_checkboxes: dict[int, QCheckBox] = {}
    self._tree_checkboxes: dict[int, QCheckBox] = {}
    self._group_checkboxes: dict[str, QCheckBox] = {}   # "source" / "tree" → 見出しの一括チェック
    self._sections: list[tuple[QWidget, QWidget]] = []  # (スペーサ, 浮かせた見出し) を表示順に（§4.4）
    self._suppress_row_sync = False                     # 見出しからの一括操作中（§3.2）

    layout = QVBoxLayout(self)

    # `[全選択]` / `[全解除]` の段はここにあった。見出しのチェックボックスに置き換えた（§4.5）

    self._scroll = QScrollArea()                 # ピン留めにスクロール量が要るので self で持つ（§2.4）
    self._scroll.setWidgetResizable(True)
    self._list_container = QWidget()
    list_layout = QVBoxLayout(self._list_container)
    list_layout.setSpacing(2)
    list_layout.setContentsMargins(2, 2, 2, 2)

    if source_names:
        self._add_group_header(list_layout, "source",
                               f"Source ({len(source_names)}, unclassified only)")
        for source_id, name in source_names.items():
            list_layout.addWidget(
                self._make_row("source", source_id, name, source_colors[source_id]))

    # セクション間の `_make_separator()` は廃止した（§5：見出しバー自体が区切りになる）

    if tree_names:
        self._add_group_header(list_layout, "tree", f"Tree ({len(tree_names)})")
        for tree_id, name in tree_names.items():
            list_layout.addWidget(
                self._make_row("tree", tree_id, name, tree_colors[tree_id]))

    list_layout.addStretch()
    self._scroll.setWidget(self._list_container)
    layout.addWidget(self._scroll, stretch=1)

    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(self.accept)
    buttons.rejected.connect(self.reject)
    layout.addWidget(buttons)

    self.resize(300, 500)

    self._sync_group_headers()   # 行が全部そろってから見出しの3状態を決める（§4.5）
    self._scroll.verticalScrollBar().valueChanged.connect(self._reposition_headers)
    self._scroll.viewport().installEventFilter(self)      # 大きさが変わったら置き直す（§4.7）
    self._list_container.installEventFilter(self)
```

行の生成は重複していたので `_make_row` に切り出す（中身は従来と同じ。
`toggled` の接続だけが新しい）：

```python
def _make_row(self, kind: str, ident: int, name: str, color: list[float]) -> QWidget:
    """1行 = チェック・色見本・名前。従来 `__init__` に2回書かれていた同じコードを
    1つにまとめただけで、見た目は変わらない。"""
    row = QWidget()
    row_layout = QHBoxLayout(row)
    row_layout.setContentsMargins(0, 0, 0, 0)
    checkbox = QCheckBox()
    checkbox.setChecked(True)
    # `setChecked` の**後ろ**で繋ぐ。組み立て中に `_on_row_toggled` が飛ばない（§2.3）
    checkbox.toggled.connect(self._on_row_toggled)
    row_layout.addWidget(checkbox)
    row_layout.addWidget(_ColorSwatch(color))
    row_layout.addWidget(QLabel(name))
    row_layout.addStretch()
    self._checkboxes_of(kind)[ident] = checkbox
    return row
```

### 4.4 ピン留めの計算（純関数）

モジュール関数として `ui/export_dialog.py` の先頭（クラスの前）に置く。

```python
def _sticky_positions(raw_ys: list[int], header_h: int, viewport_h: int) -> list[int]:
    """セクション見出しの viewport 内 y 座標を決める（docs/export_select_header_plan.md §4.4）。

    `raw_ys` は各セクションの**自然位置**（流し込み側スペーサの viewport 内 y）を
    **表示順**に並べたもの。戻り値は同じ順の、実際に置くべき y。

    規則：
      * 上端 `0` より上へは行かない  → 自分のセクションを見ている間は上に貼り付く
      * 下端 `viewport_h - header_h` より下へは行かない
        → **まだ下にあるセクションの見出しが最下部に見えている**（今回の主目的）
      * ただし**後ろのセクションの見出しを押しのけない**。後ろから前へ決めていき、
        直前に決めた y から見出し1段ぶん上を上限にする
        → 次のセクションが上端に達すると、前の見出しが押し上げられて消える

    負の y（＝上へはみ出す）を返すことがある。見出しは viewport の子なので
    はみ出したぶんは Qt が勝手にクリップする（§4.6）。
    `viewport_h < header_h` のような極端な場合も式は破綻せず、単に負の y を返す。

    `QApplication` を立てずに呼べるので tests/ で検証できる。
    """
    out = [0] * len(raw_ys)
    limit = viewport_h - header_h
    for i in range(len(raw_ys) - 1, -1, -1):
        y = min(max(raw_ys[i], 0), limit)
        out[i] = y
        limit = y - header_h
    return out
```

動きの見取り図（`header_h = 28`、`viewport_h = 400`、Source と Tree の 2 セクション）：

| 状況 | `raw_ys` | 戻り値 | 画面 |
|---|---|---|---|
| 先頭にいる・一覧が短い | `[0, 200]` | `[0, 200]` | どちらも自然位置。ピン留めなし |
| 先頭にいる・ソースが多い | `[0, 900]` | `[0, 372]` | **`Tree` が下端に貼り付く** |
| ソースの途中 | `[-300, 600]` | `[0, 372]` | `Source` は上端、`Tree` は下端 |
| `Tree` が見えてきた | `[-700, 200]` | `[0, 200]` | `Source` は上端、`Tree` は自然位置 |
| `Tree` が上端に迫る | `[-880, 20]` | `[-8, 20]` | **`Source` が押し上げられ欠け始める** |
| `Tree` の中 | `[-1100, -200]` | `[-28, 0]` | `Source` は完全に隠れ、`Tree` が上端 |
| `Tree` だけの一覧 | `[500]` | `[372]` | 下端に貼り付く |
| セクション無し | `[]` | `[]` | 何もしない |

### 4.5 見出しの生成・一括操作・同期

```python
def _add_group_header(self, list_layout: QVBoxLayout, kind: str, text: str) -> None:
    """グループ見出しを作り、**スクロール領域に浮かせて**置く（§3.3・§4.6）。

    流し込み側（`list_layout`）には同じ高さの空きウィジェットだけを入れて場所を確保し、
    見出し本体は `QScrollArea` の viewport の子にして `_reposition_headers` が
    毎回 `setGeometry` する。これにより、ソースが何十件あっても `Tree` の見出しが
    一覧の最下部に貼り付いて見える。
    """
    checkbox = QCheckBox()
    checkbox.setTristate(True)   # 一部選択を ■ で表す。巡回は_on_group_header_clickedが潰す（§3.1）
    checkbox.setToolTip("このグループをまとめて選択 / 解除")
    # `clicked` は人の操作（マウス・Space）のときだけ出る。プログラムの `setCheckState` では
    # 出ないので、`_sync_group_headers` からここへ戻る再入は起きない（§3.1）
    checkbox.clicked.connect(lambda _checked=False, k=kind: self._on_group_header_clicked(k))
    self._group_checkboxes[kind] = checkbox

    header = _section_label(text, leading=checkbox)
    header.setParent(self._scroll.viewport())
    # 行の上に浮かせるので、背景を確実に塗らせる（§3.6）
    header.setAttribute(Qt.WA_StyledBackground, True)
    header.setFixedHeight(header.sizeHint().height())
    header.raise_()
    header.show()

    spacer = QWidget()                        # 見えないが高さだけ持つ（§3.3）
    spacer.setFixedHeight(header.height())
    list_layout.addWidget(spacer)

    self._sections.append((spacer, header))


def _checkboxes_of(self, kind: str) -> dict[int, QCheckBox]:
    """グループ名から行のチェックボックスの辞書を引く。"""
    return self._source_checkboxes if kind == "source" else self._tree_checkboxes


def _on_group_header_clicked(self, kind: str):
    """見出しのチェックボックスが押されたときの一括操作。

    「そのグループの行が全部チェック済みなら全解除、そうでなければ全選択」。
    ■（一部選択）からは全選択に倒す。Qt 既定の3状態巡回は使わず、押されたあとの状態は
    最後の `_sync_group_headers` が必ず上書きする（§3.1）。
    """
    boxes = list(self._checkboxes_of(kind).values())
    if not boxes:
        return
    target = not all(cb.isChecked() for cb in boxes)

    self._suppress_row_sync = True   # ループ中は行ごとの集計を止める（§3.2）
    try:
        for cb in boxes:
            cb.setChecked(target)
    finally:
        self._suppress_row_sync = False

    self._sync_group_headers()


def _on_row_toggled(self, _checked: bool):
    """行のチェックが変わったら見出しの3状態を追従させる。
    見出しからの一括操作中は抑止し、ループのあとに1回だけやり直す（§3.2）。"""
    if self._suppress_row_sync:
        return
    self._sync_group_headers()


def _sync_group_headers(self):
    """見出しのチェックボックスを、そのグループの行の実態に合わせる。

    `setCheckState` は `clicked` を出さないので、ここから `_on_group_header_clicked` へ
    戻ることはない（§3.1）。このダイアログには無効な行が無いので全行を数える（§2.2）。
    """
    for kind, header_cb in self._group_checkboxes.items():
        flags = [cb.isChecked() for cb in self._checkboxes_of(kind).values()]
        header_cb.setCheckState(_group_check_state(flags))
```

**`_set_all_checked` は削除する。**

### 4.6 見出しの置き直し

```python
def _reposition_headers(self, *_args):
    """浮かせた見出しを、いまのスクロール位置に合わせて置き直す（§4.4）。

    `x` と `width` は**スペーサの実測値**をそのまま使う。スペーサは行と同じレイアウトに
    並んでいるので、これだけで行のチェックボックスと左端がそろい、`list_layout` の
    マージンを式に書き写さずに済む（§3.4）。

    `mapTo(viewport, ...)` はスクロール量を織り込んだ viewport 内の座標を返すので、
    スクロールバーの値を自分で引き算しなくてよい。

    ここで触るのは見出しの `setGeometry` だけ。viewport も一覧コンテナも動かさないので、
    `Resize` の eventFilter から呼んでも再入しない（§3.8）。
    """
    if not self._sections:
        return
    viewport = self._scroll.viewport()
    header_h = self._sections[0][1].height()   # 見出しは全部同じ作り＝同じ高さ
    origins = [spacer.mapTo(viewport, QPoint(0, 0)) for spacer, _header in self._sections]
    ys = _sticky_positions([p.y() for p in origins], header_h, viewport.height())
    for (spacer, header), origin, y in zip(self._sections, origins, ys):
        header.setGeometry(origin.x(), y, spacer.width(), header_h)
```

### 4.7 置き直しのきっかけ

```python
def eventFilter(self, obj, event):
    """viewport と一覧コンテナの大きさが変わったら見出しを置き直す（§3.7）。
    初回表示・ダイアログのリサイズの両方がここを通る。
    **必ず素通しにする**（True を返すとリサイズ処理そのものを止めてしまう、§3.7）。"""
    if event.type() == QEvent.Resize and obj in (self._scroll.viewport(), self._list_container):
        self._reposition_headers()
    return super().eventFilter(obj, event)


def showEvent(self, event):
    """表示直後にもう一度置き直す。`__init__` の時点ではまだ大きさが決まっていない（§3.7）。
    `singleShot(0)` は、表示に伴うレイアウトが全部走り終えたあとの最終確認。"""
    super().showEvent(event)
    self._reposition_headers()
    QTimer.singleShot(0, self._reposition_headers)
```

### 4.8 新しい画面

```
┌ 出力する点群を選択 ─────────────────┐
│ ┌─────────────────────────────────┐ │
│ │■ Source (24, unclassified only) │ │ ← 上端にピン留め（一部選択なので ■）
│ │ ☑ ● S0007.las                   │ │
│ │ ☐ ● S0008.las                   │ │
│ │ ☑ ● S0009.las                   │ │
│ │ ☑ ● S0010.las                   │ │
│ │ ☑ ● S0011.las                   │ │
│ │ ☑ ● S0012.las                   │ │
│ │ ☑ ● S0013.las                   │ │
│ │☑ Tree (137)                     │ │ ← 下端にピン留め（まだ下にある）
│ └─────────────────────────────────┘ │
│                      [ OK ] [ Cancel ]│
└──────────────────────────────────────┘
```

- `[全選択] [全解除]` の段が消え、ダイアログの一番上がすぐ一覧になる
- ソースを最後までスクロールすると `Tree` の見出しは自然位置へ戻り、
  さらにスクロールすると今度は `Tree` が上端に貼り付き、`Source` は押し上げられて消える
- 見出しのチェックと行のチェックの左端は縦にそろっている

### 4.9 docstring と文書

- `ui/export_dialog.py` のモジュール docstring：
  - `[全選択]` / `[全解除]` に替わる段落を 1 つ足す（見出しの左端のチェック、
    グループ単位、3 状態）
  - 見出しをスクロール領域に浮かせて上下にピン留めする段落を 1 つ足す
    （ソースが多くても `Tree` の見出しが最下部に見える、という目的も書く）
  - `関数一覧` に `_sticky_positions`（モジュール関数）、`_add_group_header`、
    `_make_row`、`_checkboxes_of`、`_on_group_header_clicked`、`_on_row_toggled`、
    `_sync_group_headers`、`_reposition_headers`、`eventFilter`、`showEvent` を足す
- `ui/widgets.py` のモジュール docstring：`関数一覧` に `_group_check_state` を足す
  （「グループ見出しのチェックボックスの3状態を行の並びから決める純関数。
  `ui/export_dialog.py` が使う」）
- `ui/right_panel.py` のモジュール docstring：`[モジュール関数]` の `_section_label` の説明に
  「`leading` を渡すと左端にウィジェットを置き、左余白を 0 にする（`export_dialog.py` の
  グループ一括チェック用）」を 1 行足す。**コードは §4.1 の 4 行だけ**
- `CLAUDE.md`：
  - `export_dialog.py` の段落（`listing every source and individual with checkboxes +
    color swatches and "全選択"/"全解除" buttons`）を書き替える。
    group-header checkbox per Source/Tree section, tri-state display, click is a 2-way
    select-all/clear-all over that group only, headers float over the `QScrollArea`
    viewport and are pinned to the top/bottom edges so the `Tree` header stays visible
    at the bottom when the source list is long
  - `widgets.py` の段落に `_group_check_state`（pure, no `QApplication`）を 1 行足す
  - `right_panel.py` の `_section_label` の注記（「do not delete it」の段落）に
    optional `leading` widget のことを 1 行足す
  - `Export` の節（`ExportSelectionDialog.get_selected_ids` の説明）の
    「plus "全選択"/"全解除" buttons」を「plus a tri-state select-all checkbox on each
    section header」に書き替える。**戻り値の説明は変えない**
  - `adjacent_load_dialog.py` の段落は**変えない**（§5）
- `docs/adjacent_select_header_plan.md`：**書き直さない。** 冒頭の箇条書きに
  **2 行だけ**追記する（§9）：
  - §4.1（`_section_label` の `leading`）は `docs/export_select_header_plan.md` で
    **実装済み**。あちらの手順 1 は不要になった
  - §4.2 の `_group_check_state` は `ui/widgets.py` に**もうある**ので、
    定義し直さず `from ui.widgets import _group_check_state` で使うこと

---

## 5. 却下した案

| 案 | 却下の理由 |
|---|---|
| セクションを折り畳めるようにして、`Source` を畳めば `Tree` の見出しが見えるようにする | 「常に最下部に見えている」という要望に届かない。畳む操作が 1 つ増えるうえ、畳んだまま OK を押して「選んだつもりの行が見えていない」事故が起きる。右パネルの折り畳みと違い、ここは**選択のための一覧**である |
| `QSplitter` で Source 用・Tree 用のスクロール領域を上下に分け、見出しを領域の外（常時表示）に置く | 座標計算は不要になるが、スクロールバーが 2 本になり、片方が 2 件でも領域を食う。1 つの一覧という見え方が壊れる |
| 一覧の上に「☑ Source (24)　☑ Tree (137)」の常時表示行を 1 段置き、一覧の中の見出しは今のまま | 最小変更だが、「見出しの上にチェックを置く」という当初の狙いから外れる。チェックが見出しから離れるので、どのグループに効くのかが一段分かりにくい |
| `QTreeWidget` に作り替え、Qt の `ItemIsAutoTristate` で 3 状態を自動化する | 3 状態は無料で手に入るが、色見本のために `setItemWidget` かデリゲートが要り、行の作りが全部変わる。見出しは畳まないかぎりスクロールで消えるので、**今回の主目的（最下部に見える）は解決しない** |
| 見出しは流し込みに残したまま、ピン留め用の**複製**を別に浮かせる | 見出しのチェックボックスが 2 つになり、状態を同期する処理がもう 1 本要る。さらに、ピン留めが外れる瞬間に複製を隠す／流し込みを見せるの切り替えが起きるので、**動きが飛んで見える**。スペーサ＋本体 1 つなら連続的に動く |
| スペーサの高さを定数（例：28px）で書く | フォントやスタイルが変わると見出しの高さが変わり、ピン留めが外れる瞬間に 1〜2px 飛ぶ。`header.sizeHint().height()` の実測で持てば追従する（§3.3） |
| 浮かせた見出しの `x` / `width` を `list_layout` のマージン（2px）から計算する | マージンを変えたときに直し忘れる。スペーサの実測をそのまま使えば式が 1 つ減る（§3.4） |
| `_section_label` は触らず、`export_dialog.py` に見出しウィジェットを自前で組む | `#333` の背景・余白・太字 `#ccc` という見た目の定義が 2 か所に増える。テーマを変えるとき片方だけ直す事故が起きる。`leading=None` 既定の引数追加は既存の呼び出し元に 1px も影響しない |
| `[全選択]` `[全解除]` を残したまま見出しチェックも足す | 同じことをする操作が 2 つ並ぶ。ボタンは「両グループまとめて」、見出しは「グループ単位」で**効く範囲が違う**ので、押した人が範囲を取り違える |
| 3 状態をやめて 2 状態（☑/☐）にする | 「一部だけ選んだ」状態が ☐ と区別できず、押したときに全選択されるのか全解除されるのか予想できない。■ があれば「押せば全部入る」と読める |
| `setTristate(False)` のまま `setCheckState(PartiallyChecked)` で ■ を出す | Qt5 の `setCheckState` が **`tristate` を勝手に True にする**（§3.1）。狙った「巡回しない 2 状態クリック」にはならない |
| `stateChanged` / `toggled` で見出しのクリックを拾う | プログラムからの `setCheckState`（`_sync_group_headers`）でも飛ぶので、再入を止めるフラグがもう 1 本要る。`clicked` は人の操作のときだけ出るので、その必要が無い |
| セクション間の `_make_separator()` を残す | `#333` の見出しバーが既に区切りとして効いている。さらに、`Tree` の見出しが下端にピン留めされているとき、その真下（スクロールの続き）に線が来て見た目が濁る |
| 今回から `ui/widgets.py` に「見出しチェック＋ピン留め」の共通部品を切り出し、`adjacent_load_dialog.py` の計画も書き直す | 2 つのダイアログは**前提が違う**（無効な行の有無、一覧の作り直しの有無、§2.2）。両方の都合を 1 つの部品に押し込むと引数が増えて、どちらの確認も重くなる。まず `export_dialog.py` で 1 つ動かし、隣接側を実装するときに**実物 2 つを見てから**共通部分を決める（§9）。ただし 6 行で済む `_group_check_state` だけは先に `ui/widgets.py` へ置く（§4.2） |
| `ui/adjacent_load_dialog.py` にも同時にピン留めを入れる | あちらは `サーチ` のたびに一覧を作り直すので、**浮かせた見出しの後始末**（`deleteLater` と `self._sections` のリセット）という別の論点が増える。形をそろえるのは隣接側を実装するときで足りる（§9） |

---

## 6. 意図的な妥協

- **下端にピン留めした `Tree` の見出しは、その裏のソース行を 1 行ぶん隠す。**
  iOS のリストと同じ割り切り。なお**一覧の一番下までスクロールした状態では
  ピン留めが外れている**（`Tree` セクションは見出し 1 段より必ず高いため）ので、
  **最後の行が隠れたままになることは無い**
- **`Source` と `Tree` をまとめて全選択する操作は無くなる。** 見出しを 2 回押す
- **一括操作は Undo できない。** もともと `[全選択]`/`[全解除]` も同じで、
  ダイアログを閉じれば全部消える
- **タブ順は行より後ろになる。** 浮かせた見出しは viewport の子として行より後に作られるので、
  Tab は「行 → 見出し」の順に回る。見出しへは Tab で到達でき Space も効くが、
  「見出し → その下の行」の自然な順にはならない。`setTabOrder` で直すことはできるが、
  行数ぶんの呼び出しが要るので今回は入れない
- **ダイアログの初期サイズ（300×500）は変えない。** ボタン 1 段ぶん一覧が伸びるだけ。
  見出しに件数が増えるが、`Source (24, unclassified only)` は 300px に収まる
- **見出しをクリックしてもスクロール位置は変えない。** そのグループの先頭へ飛ばしたりしない
- **ソートも絞り込みも足さない。** 並びは `source_names` / `tree_names` が渡してきた順のまま
- **`ui/adjacent_load_dialog.py` は 1 行も変わらない。** 2 つのダイアログの見え方は
  一時的に食い違う（あちらはボタンのまま）

---

## 7. テスト（`tests/test_export_group_check.py`・新規）

`_group_check_state` も `_sticky_positions` も `QApplication` を必要としない。
`tests/test_action_delegate.py` が `ui/advance_table_dialog.py` から
`_ActionDelegate._button_rects` を import して呼んでいるのと同じ作法でそのまま書ける
（`ui/export_dialog.py` の import 連鎖は `ui.right_panel` → `ui.project_tree` /
`ui.loaded_tree` / `ui.widgets` まで伸びるが、いずれもモジュール読み込み時に
ウィジェットを作らないので `QApplication` は要らない）。

### 7.1 `_group_check_state`（`ui/widgets.py`）

| 確認 | 例 |
|---|---|
| 行が無い | `_group_check_state([])` → `Qt.Unchecked` |
| 全部チェック | `_group_check_state([True, True, True])` → `Qt.Checked` |
| 全部オフ | `_group_check_state([False, False])` → `Qt.Unchecked` |
| 一部だけ | `_group_check_state([True, False, True])` → `Qt.PartiallyChecked` |
| 先頭だけオフ | `_group_check_state([False, True])` → `Qt.PartiallyChecked` |
| 1 件だけ・オン | `_group_check_state([True])` → `Qt.Checked` |
| 1 件だけ・オフ | `_group_check_state([False])` → `Qt.Unchecked` |
| ☑ と ■ は別物 | `Qt.Checked != Qt.PartiallyChecked`（戻り値を取り違えていないことの押さえ） |

### 7.2 `_sticky_positions`（`ui/export_dialog.py`）

`header_h = 28`、`viewport_h = 400`（下端 = `372`）で §4.4 の表をそのまま検証する。

| 確認 | 例 |
|---|---|
| セクション無し | `_sticky_positions([], 28, 400)` → `[]` |
| 一覧が短く両方自然位置 | `([0, 200], 28, 400)` → `[0, 200]` |
| **`Tree` が下端に貼り付く**（主目的） | `([0, 900], 28, 400)` → `[0, 372]` |
| 上端と下端に同時にピン留め | `([-300, 600], 28, 400)` → `[0, 372]` |
| `Tree` が視界に入れば自然位置 | `([-700, 200], 28, 400)` → `[0, 200]` |
| `Source` が押し上げられる | `([-880, 20], 28, 400)` → `[-8, 20]` |
| `Source` が完全に隠れる | `([-1100, -200], 28, 400)` → `[-28, 0]` |
| セクション 1 つ・下端 | `([500], 28, 400)` → `[372]` |
| セクション 1 つ・上端 | `([-500], 28, 400)` → `[0]` |
| セクション 1 つ・自然位置 | `([100], 28, 400)` → `[100]` |
| viewport が見出しより低くても落ちない | `([0], 28, 20)` → `[-8]` |
| 戻り値の長さは入力と同じ | 任意の入力で `len(out) == len(raw_ys)` |
| 見出しどうしが重ならない | 任意の入力で `out[i] + header_h <= out[i + 1]` |

実行：

```
.venv/Scripts/python.exe -m pytest tests/ -q
```

既存テストは 1 件も変えない（`core/` にも他の `ui/` にも触らないため）。

---

## 8. 手動確認

1. プロジェクトを開いて左パネルの `Export LAS` → **`[全選択]` `[全解除]` のボタンが無い**。
   ダイアログの一番上がすぐ一覧
2. 見出しが `Source (n, unclassified only)` / `Tree (n)` になっていて、
   **左端にチェックボックスがある**。既定は両方 ☑
3. **見出しのチェックと行のチェックの左端が縦にそろっている**（§3.4）
4. **見出しの背景（`#333`）が不透明で、下の行が透けていない**（§3.6）
5. `Source` の見出しを押す → **Source の行だけ**が全解除になる。**Tree の行は変わらない**。
   見出しは ☐
6. もう一度 `Source` の見出しを押す → Source の行が全選択に戻る
7. Source の行を 1 つだけ外す → **見出しが ■（一部選択）になる**
8. ■ の状態で見出しを押す → **全選択（☑）になる**。☐ を経由しない（§3.1）
9. **ソースが十数件以上あるプロジェクトで開く** → 先頭にいる時点で
   **`Tree` の見出しが一覧の最下部に貼り付いて見えている**（今回の主目的）
10. その状態で **下端の `Tree` 見出しのチェックを押す** → スクロールせずに
    Tree の行が全解除／全選択できる。**Source の行は変わらない**
11. ゆっくりスクロールする → `Source` の見出しが上端に貼り付き、`Tree` の見出しが
    下端から**自然位置へ滑らかに戻る**（飛ばない）。さらに進めると
    `Tree` が上端に貼り付き、`Source` が押し上げられて消える
12. 一番下までスクロールする → **最後の Tree の行が見出しに隠れていない**（§6）
13. ダイアログの端をドラッグして**大きさを変える** → 見出しのピン留めが即座に追従する
    （横幅も行に合わせて伸び縮みする、§4.7）
14. **マウスホイールを見出しの上で回す** → 一覧が普通にスクロールする
    （見出しがホイールを食わない）
15. **`Tree` しか無いプロジェクト**（未分類点が残るソースが無い）で開く →
    `Tree` の見出しだけが出て、ピン留めも効く。落ちない（§3.5）
16. **`Source` しか無いプロジェクト**（個体が 1 つも無い）でも同じ
17. 行が数件だけで**スクロールが要らない**とき → 見出しはどちらも自然位置のまま。
    下端に貼り付いたりしない
18. **Tab キー**で見出しのチェックボックスへ移動でき、**Space で同じ 2 択**が効く
    （タブ順が行の後ろになるのは想定どおり、§6）
19. `OK` → 選んだソース・個体だけが出力される。
    **結果は従来と同じ**（`[全選択]` を押してから OK していたときと同じファイル群）
20. `Cancel` → 何も出力されない
21. **`隣接ソース・個体もロード...`（`ui/adjacent_load_dialog.py`）を開く →
    `[全選択]` `[全解除]` が従来どおりあり、見出しの見た目も変わっていない**
    （`_section_label` の既定引数の確認、§4.1）
22. 右パネルの「プロジェクト」「ロード済み」の見出しも変わっていない
    （`_section_label` は右パネル本体からは呼ばれていないが、念のため、§2.5）

---

## 9. 将来の余地（今回はやらない）

- **`docs/adjacent_select_header_plan.md` の実装**。今回で
  **§4.1（`_section_label` の `leading`）は済み**、**§4.2 の `_group_check_state` は
  `ui/widgets.py` にある**ので、あちらは残りだけを実装すればよい。
  （§4.9 のとおり、あの文書の冒頭に 2 行だけ追記する）
- 隣接ロードダイアログにも見出しのピン留めを入れて見え方をそろえる。
  そのときは `サーチ` のたびの作り直しで、浮かせた見出しも `deleteLater` して
  `self._sections` を空に戻す必要がある（隣接側 §3.3 と同じ論点）
- **実物が 2 つそろってから**、「見出しチェック＋ピン留め」を `ui/widgets.py` の
  共通部品（`_StickySectionList` のようなもの）へ抽出する
- 見出しの右端に「選択 3 / 24」のような件数を出す
- 一覧の絞り込み（名前の部分一致。`core/text_match.py` が既にあるので
  `docs/advance_search_plan.md` と同じ形で足せる）
- 出力対象の並び替え（点数順・名前順）
- `setTabOrder` で「見出し → その下の行」の順に直す（§6）

---

## 10. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/export_select_header_plan.md` に沿って、
> LAS 出力ダイアログ（`ui/export_dialog.py`）の `[全選択]` / `[全解除]` ボタンを
> 廃止してグループ見出しの左端のチェックボックスに置き換え、さらに見出しを
> スクロール領域に浮かせて上端・下端にピン留めしてください。
> `core/`、永続層（`project.json` / `revs/` / `data/`）、`TreeStore`、`main.py`、
> `ui/adjacent_load_dialog.py` には触らないこと。ダイアログの戻り値の形
> （`(source_ids, tree_ids)` / `None`）も変えないこと。
>
> 1. `ui/right_panel.py` の `_section_label` に省略可能な引数
>    `leading: QWidget | None = None` を足す（§4.1 のコードのまま）。
>    `leading` が `None` でないときだけ左余白を 0 にし、アイコン・テキストより前に
>    `addWidget` する。docstring に §3.4 の理由（下の行のチェックボックスと左端をそろえる）を
>    残す。**`right_panel.py` の他の行は 1 行も変えないこと**（`_section_label` を
>    `adjacent_load_dialog.py` も import しているため、既定の見た目を変えない）。
> 2. `ui/widgets.py` に純関数 `_group_check_state(flags: list[bool]) -> Qt.CheckState` を
>    §4.2 のコードのまま足す（空 → `Unchecked`、全部 True → `Checked`、
>    一部 → `PartiallyChecked`）。`Qt` は既に import 済み。
> 3. `ui/export_dialog.py`：
>    - import から `QPushButton` と `_make_separator` を外し（§3.9）、
>      `from PyQt5.QtCore import Qt, QEvent, QPoint, QTimer` と
>      `_group_check_state` を足す
>    - モジュール関数 `_sticky_positions(raw_ys, header_h, viewport_h)` を
>      §4.4 のコードのまま足す（**後ろのセクションから前へ**決めていき、
>      `min(max(y, 0), limit)` のあと `limit = y - header_h`）
>    - `__init__` から `select_buttons` のブロック（`[全選択]` / `[全解除]`）と
>      セクション間の `_make_separator()` を削除する
>    - `self._group_checkboxes: dict[str, QCheckBox] = {}`、
>      `self._sections: list[tuple[QWidget, QWidget]] = []`、
>      `self._suppress_row_sync = False` を足す
>    - `scroll` / `container` のローカル変数を `self._scroll` / `self._list_container` にする
>    - 2 回書かれていた行の生成を `_make_row(kind, ident, name, color)` に切り出す。
>      `checkbox.setChecked(True)` の**後ろ**で `toggled` を `self._on_row_toggled` に繋ぐ
>    - `_set_all_checked` を削除する
>    - `_add_group_header` / `_checkboxes_of` / `_on_group_header_clicked` /
>      `_on_row_toggled` / `_sync_group_headers` / `_reposition_headers` /
>      `eventFilter` / `showEvent` を §4.5〜§4.7 のコードのまま足す
>    - 見出しは `setTristate(True)` にし、**`clicked`**（`stateChanged` や `toggled` ではない）
>      に繋ぐこと。§3.1 の理由（`setCheckState(PartiallyChecked)` が tristate を勝手に True に
>      するので巡回はハンドラで潰す／`clicked` は人の操作のときだけ出るので再入しない）を
>      コメントで残す
>    - 見出しは `self._scroll.viewport()` の子にし、`setAttribute(Qt.WA_StyledBackground, True)`
>      （§3.6）と `setFixedHeight(header.sizeHint().height())` と `raise_()` と `show()` を呼ぶ。
>      流し込み側には**同じ高さの空きウィジェット（スペーサ）**だけを入れる（§3.3）。
>      **高さを定数で書かないこと**
>    - `_reposition_headers` は `spacer.mapTo(viewport, QPoint(0, 0))` で自然位置を取り、
>      `x` と `width` は**スペーサの実測値**を使う（§3.4）。viewport も一覧コンテナも
>      触らないこと（§3.8）
>    - `eventFilter` は `return super().eventFilter(obj, event)` で**必ず素通し**にする（§3.7）
>    - `__init__` の末尾で `_sync_group_headers()` を呼び、
>      `verticalScrollBar().valueChanged` を `_reposition_headers` に繋ぎ、
>      viewport と `_list_container` に `installEventFilter(self)` する
> 4. `tests/test_export_group_check.py` を新規作成し、§7.1（8 項目）と §7.2（13 項目）を
>    pytest で書く。`tests/test_action_delegate.py` と同じ作法
>    （`QApplication` を立てずに import して呼ぶ）。
>    `.venv/Scripts/python.exe -m pytest tests/ -q` が全部通ること。既存テストは変更しない。
> 5. docstring と文書（§4.9）：
>    - `ui/export_dialog.py` のモジュール docstring に見出しチェックの段落とピン留めの段落を
>      足し、`関数一覧` に新しいものを追加する
>    - `ui/widgets.py` の `関数一覧` に `_group_check_state` を足す
>    - `ui/right_panel.py` のモジュール docstring の `_section_label` の説明に
>      `leading` の 1 行を足す
>    - `CLAUDE.md` の `export_dialog.py` の段落、`widgets.py` の段落、
>      `right_panel.py` の `_section_label` の注記、`Export` の節を §4.9 のとおり書き替える。
>      `adjacent_load_dialog.py` の段落は変えない
>    - `docs/adjacent_select_header_plan.md` の冒頭の箇条書きに、§4.1 は実装済み・
>      `_group_check_state` は `ui/widgets.py` から import すること、の 2 行だけ追記する
>      （**それ以外は書き替えない**）
> 6. 変更したファイルの一覧と、§8 の手動確認のうち**コードだけでは確かめられない項目の番号**
>    （3・4・5・6・7・8・9・10・11・12・13・14・17・18・21・22 など）を最後に挙げてください。
>    **コミットはしないこと**（人間が行う）。
