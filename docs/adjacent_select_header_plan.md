# 隣接ロード画面：全選択・全解除ボタンを見出しのチェックボックスに置き換える

プロジェクトパネルの行の右クリック「隣接ソース・個体もロード...」から開くダイアログ
（`ui/adjacent_load_dialog.py`、`docs/adjacent_load_plan.md` §3.2）の
**`[全選択]` / `[全解除]` ボタンを廃止**し、代わりに一覧の中の
**`Source (3)` / `Tree (12)` という見出しの左端にチェックボックスを置いて、
そのグループだけをまとめて選択・解除できるようにする**ための計画。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）にも `TreeStore` にも `core/adjacency.py` にも触らない。**
  今回の変更は「ダイアログの中のチェックボックスをどう操作させるか」だけで、
  隣接判定もロードの経路も 1 行も変えない
- ダイアログの**戻り値の形も変えない**（`(source_ids, tree_ids, distance)` か `None`）。
  `main.py` 側の `_on_adjacent_load_requested` は 1 行も変更しない
- **`ui/export_dialog.py` の `[全選択]` / `[全解除]` は今回触らない**（§5）
- 追記：この文書自体はすでに実装済み（`ui/adjacent_load_dialog.py` に見出しチェック・
  3状態・ピン留めなしの一括選択が入っている）。§4.1（`_section_label` の `leading`）は
  `docs/export_select_header_plan.md` の実装でも使われている（同一の引数）。§4.2 の
  `_group_check_state` は `ui/widgets.py` にも同名の純関数があるが（`export_dialog.py`
  用、無効な行の概念が無い）、このダイアログは「ロード済み行を数から除く」独自の版を
  `ui/adjacent_load_dialog.py` にローカル定義のまま持っており、統合はされていない

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 対象ダイアログ | **`AdjacentLoadDialog` のみ**。`ExportSelectionDialog` は今回対象外（§5） |
| 廃止するもの | `__init__` の `select_buttons`（`[全選択]` `[全解除]` の `QHBoxLayout`）と `_set_all_checked` メソッド |
| 新しい操作 | **グループ見出しの左端に `QCheckBox` を 1 つずつ**（`Source` に 1 つ、`Tree` に 1 つ）。押すとそのグループだけに効く |
| 押したときの動作 | **そのグループの「操作できる行」が全部チェック済みなら全解除、そうでなければ全選択**（2 択。§4.3） |
| 見出しの見た目 | **3 状態**。全部チェック=☑、一部=■（`PartiallyChecked`）、全部オフ=☐。行の操作に追従して自動で変わる |
| 3 状態の数え方 | **ロード済み（無効）の行は数に入れない。** 「このチェックボックスで動かせる行」だけを見る（§6） |
| 操作できる行が 0 のグループ | 見出しのチェックボックスを **`setEnabled(False)` ＋ ☐**（全部ロード済みのとき、§3.3） |
| 見出しウィジェットの作り方 | `ui.right_panel._section_label` に **省略可能な `leading` 引数**を足して、左端にウィジェットを差せるようにする（§4.1、§5） |
| 左端の位置 | `leading` を渡したときだけ見出しの**左余白を 0 にする**。下の行のチェックボックスと**左端が縦にそろう**（§3.4） |
| 3 状態への巡回 | **させない。** クリックは常に「全選択」か「全解除」の 2 択に倒す（Qt 既定の 3 状態巡回を `clicked` ハンドラで上書きする、§3.1） |
| 判定ロジックの置き場所 | 3 状態を決める部分だけ**モジュール関数 `_group_check_state`**（`QApplication` 不要 → `tests/` で検証できる。`tests/test_action_delegate.py` と同じ立ち位置） |
| 一括操作中の再入 | `_suppress_row_sync` フラグで抑止し、ループのあとに 1 回だけ集計し直す（§3.2） |
| メモリ見積もり | 従来どおり。見出しから一括操作したあとも 1 回だけ更新される（§3.2） |
| ダイアログの高さ | ボタン 1 段ぶん（約 30px）減る。`resize(420, 520)` は**変えない**（一覧が 1 行ぶん長く見えるだけ） |
| キーボード | 見出しのチェックボックスは Tab で到達でき、**Space でも同じ 2 択**が効く（`clicked` はキーボード操作でも出る） |

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 いまのボタン（`ui/adjacent_load_dialog.py` `__init__`）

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

- 区切り線（`_make_separator()`）の**下、`QScrollArea` の上**に置かれている
- `_set_all_checked` は **Source と Tree の両方**をまとめて動かす。グループ単位で
  選べないのが今回の動機

```python
def _set_all_checked(self, checked: bool):
    for checkbox in list(self._source_checkboxes.values()) + list(self._tree_checkboxes.values()):
        if checkbox.isEnabled():
            checkbox.setChecked(checked)
```

- **`isEnabled()` で無効な行（＝ロード済み）を飛ばしている。** この配慮は新しい実装でも
  そのまま引き継ぐ（§4.3）

### 2.2 一覧の組み立て（`_build_rows`）

```python
def _build_rows(self, items: list[AdjacentItem]):
    self._clear_list()
    sources = [it for it in items if it.kind == "source"]
    trees = [it for it in items if it.kind == "tree"]

    if sources:
        self._list_layout.addWidget(_section_label(f"Source ({len(sources)})"))
        for it in sources:
            self._list_layout.addWidget(self._make_row(it))
    if trees:
        self._list_layout.addWidget(_section_label(f"Tree ({len(trees)})"))
        for it in trees:
            self._list_layout.addWidget(self._make_row(it))
    self._list_layout.addStretch()
    self._update_memory_estimate()
```

- 見出しは `ui.right_panel._section_label` の**戻り値をその場で `addWidget` している**だけで、
  どこにも保持していない。チェックボックスを差すには**参照を持つ必要がある**（§4.2）
- 片方のグループが 0 件なら**その見出しごと出ない**。`Source` しか出ないことも、
  `Tree` しか出ないこともある（`_group_checkboxes` を `dict` にする理由、§4.2）

### 2.3 行のチェックボックス（`_make_row`）

```python
checkbox = QCheckBox()
checkbox.setEnabled(not loaded)
checkbox.setChecked(not loaded)
checkbox.toggled.connect(self._update_memory_estimate)
h.addWidget(checkbox)
```

- **`setChecked` は `connect` より前**に呼ばれている。組み立て中に `toggled` は飛ばない
  （新しく足す見出しの同期処理が、行の生成途中で走る心配がない、§3.2）
- 行のレイアウトは `h.setContentsMargins(0, 0, 0, 0)`。**チェックボックスが行の左端そのもの**
- ロード済みの行は `setEnabled(False)` ＋ `setChecked(False)`

### 2.4 一覧の作り直し（`_clear_list`）

```python
def _clear_list(self):
    while self._list_layout.count():
        item = self._list_layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()
    self._source_checkboxes = {}
    self._tree_checkboxes = {}
```

- サーチのたび・検知距離の変更のたびに**ウィジェットは全部 `deleteLater`**、
  辞書は空に戻る。**新しく持つ `_group_checkboxes` も同じ場所で空に戻さないと、
  削除済みの C++ オブジェクトを触って `RuntimeError` になる**（§3.3）

### 2.5 `_section_label`（`ui/right_panel.py`）

```python
def _section_label(text: str, icon_filename: str | None = None) -> QWidget:
    container = QWidget()
    container.setStyleSheet("background-color: #333;")
    h = QHBoxLayout(container)
    h.setContentsMargins(6, 4, 6, 4)
    h.setSpacing(4)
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

- **`right_panel.py` 自身からの呼び出しはもう無い。** 使っているのは
  `ui/adjacent_load_dialog.py` と `ui/export_dialog.py` の 2 つだけで、
  `CLAUDE.md` に「**消すな**」と明記されている（`right_panel.py` の docstring にも同じ注記）
- 左余白が **6px**。行側は 0px なので、**このままチェックボックスを足すと 6px ずれる**（§3.4）
- `icon_filename` は**両呼び出し元とも渡していない**（右パネル本体が使っていた名残）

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
そこにメモリ見積もり（全行走査）と見出し同期（全行走査）をぶら下げると
**O(n²)** になる。隣接の一覧はふつう数十〜数百行なので致命傷ではないが、
素直に潰しておく。

```python
self._suppress_row_sync = True
try:
    for cb in boxes:
        cb.setChecked(target)
finally:
    self._suppress_row_sync = False
self._update_memory_estimate()
self._sync_group_headers()
```

`_on_row_toggled` は先頭で `if self._suppress_row_sync: return`。
`try/finally` にするのは、途中で例外が出てもフラグが立ちっぱなしにならないようにするため
（立ちっぱなしになると、以後**行を押してもメモリ見積もりが更新されない**という
分かりにくい壊れ方をする）。

### 3.3 `_clear_list` で見出しの参照も捨てる

`_group_checkboxes` に入れた `QCheckBox` は、**見出しコンテナの子**として
`_clear_list` の `deleteLater` で一緒に消える。辞書を空に戻し忘れると、
次の `_sync_group_headers` が削除済みオブジェクトを触って

```
RuntimeError: wrapped C/C++ object of type QCheckBox has been deleted
```

で落ちる。**`_clear_list` に `self._group_checkboxes = {}` を必ず足す。**
`_show_placeholder` も `_clear_list` を通るので、
「サーチを押してください」「隣接するソース・個体はありません」の状態でも安全になる。

### 3.4 見出しと行のチェックボックスが 6px ずれる

見出し（`_section_label`）の左余白は 6px、行は 0px。一覧の
`QVBoxLayout` は両方に同じ `setContentsMargins(2, 2, 2, 2)` をかけるので、
**差はちょうど 6px**。そのままだと見出しのチェックだけ右に寄り、
「この列のチェックをまとめて操作するもの」に見えない。

対策：**`leading` を渡したときだけ左余白を 0 にする**（`_section_label` の中で分岐）。
`icon_filename` も `leading` も渡さない既存の呼び出し（`export_dialog.py`、
および `adjacent_load_dialog.py` は今回すべて `leading` を渡す）は
**1px も変わらない**。

見出しと行のチェックボックスはどちらも**テキストなしの素の `QCheckBox`** なので、
インジケータ幅は同じ。左余白をそろえれば左端が一致する。

### 3.5 グループが片方しか無い場合

`Source` だけ、`Tree` だけの結果は普通に起きる。`_group_checkboxes` は
**`dict[str, QCheckBox]`**（キーは `AdjacentItem.kind` と同じ `"source"` / `"tree"`）にし、
`_sync_group_headers` は**辞書にあるものだけ**を回す。存在しないグループを
`[None]` などで埋めない。

### 3.6 ロード済みばかりのグループ

`find_adjacent` の結果が全部ロード済みということはある（同じ起点で 2 回目のサーチなど）。
このとき行のチェックボックスは全部無効で、見出しを押しても動かせる行が無い。
**押せるのに何も起きないボタン**は不審なので、見出しのチェックボックス自体を
`setEnabled(False)` にして ☐ のままにする。

---

## 4. 実装

### 4.1 `ui/right_panel.py`：`_section_label` に `leading` を足す

**追加は省略可能な引数 1 つだけ。既存の呼び出しの見た目は変わらない。**

```python
def _section_label(text: str, icon_filename: str | None = None,
                   leading: QWidget | None = None) -> QWidget:
    """セクション見出し用のウィジェット。アイコン（任意）＋テキストを横並びにし、
    背景色を付けて本文行と視覚的に区別する。

    `leading` を渡すと、アイコン・テキストより前（左端）にそのウィジェットを置き、
    **左の余白を 0 にする**。`ui/adjacent_load_dialog.py` がグループ一括選択の
    チェックボックスを、下の行のチェックボックス（行の左余白は 0）と縦にそろえて
    置くために使う（docs/adjacent_select_header_plan.md §3.4）。既定は None で、
    そのときは従来どおり左余白 6px（`ui/export_dialog.py` 側は変わらない）。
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

### 4.2 `ui/adjacent_load_dialog.py`：import と 3 状態の純関数

import に `Qt` を足す（このファイルはまだ `QtCore` を import していない）：

```python
from PyQt5.QtCore import Qt
```

モジュール末尾の定数の近くに純関数を 1 つ置く：

```python
def _group_check_state(flags: list[bool]) -> Qt.CheckState:
    """グループ見出しのチェックボックスの3状態を、そのグループの
    **操作できる行**のチェック状態の並びから決める
    （docs/adjacent_select_header_plan.md §4.2）。

    `flags` は「ロード済みでない＝チェックを変えられる行」のチェック状態だけを
    並べたもの。ロード済みの行は数に入れない（同§6）。空（全部ロード済み、または
    そのグループの行が無い）なら Unchecked を返し、呼び出し側でチェックボックスごと
    無効にする（同§3.6）。

    `QApplication` を立てずに呼べるので tests/ で検証できる
    （tests/test_action_delegate.py と同じ立ち位置）。
    """
    if not flags:
        return Qt.Unchecked
    if all(flags):
        return Qt.Checked
    if any(flags):
        return Qt.PartiallyChecked
    return Qt.Unchecked
```

### 4.3 `__init__`：ボタンを消して状態を 2 つ持つ

`self._tree_checkboxes` の宣言のすぐ下に足す：

```python
self._group_checkboxes: dict[str, QCheckBox] = {}   # "source" / "tree" → 見出しの一括チェック
self._suppress_row_sync = False                      # 見出しからの一括操作中（§3.2）
```

`layout.addWidget(_make_separator())` と `scroll = QScrollArea()` の間にある
**`select_buttons` のブロック（9 行）をまるごと削除する**。
区切り線の直後が `QScrollArea` になる。

`QPushButton` の import は**残す**（`サーチ` ボタンが使っている）。
`QHBoxLayout` も残す（`search_row` と `_make_row` が使っている）。

### 4.4 見出しの生成と一括操作

```python
def _make_group_header(self, kind: str, text: str) -> QWidget:
    """グループ見出し（`Source (3)` / `Tree (12)`）。左端に一括選択のチェックボックスを
    置く（§4.1）。`_section_label` の `leading` として渡すので、下の行のチェックボックスと
    左端がそろう（§3.4）。"""
    checkbox = QCheckBox()
    checkbox.setTristate(True)   # 一部選択を ■ で表す。巡回は_on_group_header_clickedが潰す（§3.1）
    checkbox.setToolTip("このグループをまとめて選択 / 解除")
    # `clicked` は人の操作のときだけ出る。プログラムの `setCheckState` では出ないので、
    # `_sync_group_headers` からここへ戻る再入は起きない（§3.1）
    checkbox.clicked.connect(lambda _checked=False, k=kind: self._on_group_header_clicked(k))
    self._group_checkboxes[kind] = checkbox
    return _section_label(text, leading=checkbox)


def _checkboxes_of(self, kind: str) -> dict[int, QCheckBox]:
    """グループ名から行のチェックボックスの辞書を引く（`AdjacentItem.kind` と同じ文字列）。"""
    return self._source_checkboxes if kind == "source" else self._tree_checkboxes


def _on_group_header_clicked(self, kind: str):
    """見出しのチェックボックスが押されたときの一括操作。

    「そのグループの**操作できる行**が全部チェック済みなら全解除、そうでなければ全選択」。
    ■（一部選択）からは全選択に倒す。Qt 既定の3状態巡回は使わず、押されたあとの状態は
    最後の `_sync_group_headers` が必ず上書きする（§3.1）。
    ロード済み（無効）の行は触らない（旧 `_set_all_checked` から引き継ぐ配慮、§2.1）。
    """
    boxes = [cb for cb in self._checkboxes_of(kind).values() if cb.isEnabled()]
    if not boxes:
        self._sync_group_headers()   # 押せないはずの見出し（§3.6）。念のため状態を戻す
        return
    target = not all(cb.isChecked() for cb in boxes)

    self._suppress_row_sync = True   # ループ中は行ごとの集計を止める（§3.2）
    try:
        for cb in boxes:
            cb.setChecked(target)
    finally:
        self._suppress_row_sync = False

    self._update_memory_estimate()
    self._sync_group_headers()


def _on_row_toggled(self, _checked: bool):
    """行のチェックが変わったときの後始末（メモリ見積もり＋見出しの3状態）。
    見出しからの一括操作中は抑止し、ループのあとに1回だけやり直す（§3.2）。"""
    if self._suppress_row_sync:
        return
    self._update_memory_estimate()
    self._sync_group_headers()


def _sync_group_headers(self):
    """見出しのチェックボックスを、そのグループの行の実態に合わせる。

    `setCheckState` は `clicked` を出さないので、ここから `_on_group_header_clicked` へ
    戻ることはない（§3.1）。操作できる行が1つも無いグループ（全部ロード済み）は
    チェックボックス自体を無効にする（§3.6）。
    """
    for kind, header in self._group_checkboxes.items():
        flags = [cb.isChecked() for cb in self._checkboxes_of(kind).values() if cb.isEnabled()]
        header.setEnabled(bool(flags))
        header.setCheckState(_group_check_state(flags))
```

**`_set_all_checked` は削除する。**

### 4.5 `_build_rows` と `_make_row`

`_build_rows` の見出し生成を差し替え、末尾で見出しを同期する：

```python
if sources:
    self._list_layout.addWidget(self._make_group_header("source", f"Source ({len(sources)})"))
    for it in sources:
        self._list_layout.addWidget(self._make_row(it))
if trees:
    self._list_layout.addWidget(self._make_group_header("tree", f"Tree ({len(trees)})"))
    for it in trees:
        self._list_layout.addWidget(self._make_row(it))
self._list_layout.addStretch()
self._sync_group_headers()     # 行が全部そろってから見出しの3状態を決める（§4.4）
self._update_memory_estimate()
```

見出しは行より**先に**作られるが、3 状態を決めるのは**全部の行がそろったあと**である。
`_make_row` の `setChecked` は `connect` より前なので、組み立て中に
`_on_row_toggled` が飛ぶことはない（§2.3）。

`_make_row` の接続先を 1 行だけ変える：

```python
checkbox.toggled.connect(self._on_row_toggled)   # ← self._update_memory_estimate から変更
```

`_clear_list` に 1 行足す（§3.3）：

```python
self._source_checkboxes = {}
self._tree_checkboxes = {}
self._group_checkboxes = {}    # 見出しのチェックも一緒に消えている（§3.3）
```

### 4.6 新しい画面

```
┌ 隣接ソース・個体のロード ──────────────────┐
│ 起点: S0003.las (Source)                   │
│                                            │
│ 検知距離 [  5.00 ] m        [ サーチ ]     │
│ ─────────────────────────────────────────  │
│ ┌────────────────────────────────────────┐ │
│ │ ☑ Source (3)                           │ │
│ │ ☑ ● S0003.las  4.2M pt 31.0%   起点    │ │
│ │ ☑ ● S0004.las  3.8M pt 12.4%   0.00 m  │ │
│ │ ☐ ● S0007.las  5.1M pt  Done  ロード済み│ │
│ │ ■ Tree (12)                            │ │
│ │ ☑ ● tree_014   0.3M pt         1.42 m  │ │
│ │ ☐ ● tree_021   0.2M pt         2.10 m  │ │
│ │ …                                      │ │
│ └────────────────────────────────────────┘ │
│ 選択 9 件 / 追加 18.4M pt（約 520 MB）      │
│                      [ Apply ] [ 閉じる ]  │
└────────────────────────────────────────────┘
```

- `[全選択] [全解除]` の段が消え、区切り線の下がすぐ一覧になる
- `Source` の見出しが ☑ なのは、**☐ の `S0007.las` がロード済み（無効）で数に入らない**ため（§6）
- `Tree` の見出しが ■ なのは、操作できる行の一部だけがチェックされているため

### 4.7 docstring と文書

- `ui/adjacent_load_dialog.py` のモジュール docstring：
  - `[全選択]` / `[全解除]` に替わる段落を 1 つ足す（見出しの左端のチェック、
    グループ単位、3 状態、ロード済みは数に入れない）
  - `関数一覧` に `_group_check_state`（モジュール関数）、`_make_group_header`、
    `_checkboxes_of`、`_on_group_header_clicked`、`_on_row_toggled`、
    `_sync_group_headers` を足す
- `ui/right_panel.py` のモジュール docstring：`[モジュール関数]` の `_section_label` の説明に
  「`leading` を渡すと左端にウィジェットを置き、左余白を 0 にする（`adjacent_load_dialog.py` の
  グループ一括チェック用）」を 1 行足す。**コードは §4.1 の 4 行だけ**
- `CLAUDE.md`：
  - `adjacent_load_dialog.py` の段落の「Already-loaded rows show disabled/unchecked with
    ロード済み」のあとに、見出しチェックボックスの仕様を追記する
    （group-header checkbox per Source/Tree section, tri-state display, click is a 2-way
    select-all/clear-all over the *enabled* rows only, already-loaded rows excluded from the
    tri-state count, header disabled when a group has no enabled row）
  - `right_panel.py` の `_section_label` の注記（「do not delete it」の段落）に
    optional `leading` widget のことを 1 行足す
  - `export_dialog.py` の段落は**変えない**（あちらは `全選択`/`全解除` のまま、§5）
- `docs/adjacent_load_plan.md` §3.2：
  - ASCII の画面図から `│ [全選択] [全解除]                          │` の行を消し、
    見出し行を `☑ Source (3)` / `■ Tree (12)` に書き替える
  - 仕様の箇条書きに「一括選択は見出し左端のチェックボックス（グループ単位）。
    `docs/adjacent_select_header_plan.md` で置き換え済み」を 1 行足す

---

## 5. 却下した案

| 案 | 却下の理由 |
|---|---|
| `_section_label` は触らず、`adjacent_load_dialog.py` に見出しウィジェットを自前で組む | `#333` の背景・余白・太字 `#ccc` という見た目の定義が 2 か所に増える。テーマを変えるとき片方だけ直す事故が起きる。`leading=None` 既定の引数追加は既存 2 呼び出し元に 1px も影響しない |
| `[全選択]` `[全解除]` を残したまま見出しチェックも足す | 同じことをする操作が 2 つ並ぶ。ボタンは「両グループまとめて」、見出しは「グループ単位」で**効く範囲が違う**ので、押した人が範囲を取り違える |
| 見出しチェックを「全グループに効く」1 つだけにする | それは今のボタンと同じで、グループ単位に分けたいという動機に応えていない |
| 見出しを `QCheckBox`（テキスト付き）そのものにして `Source (3)` をラベルに入れる | 見出しの背景色・太字のスタイルが `QCheckBox` のテキストに当たり、`_section_label` の見た目と別物になる。既存の見出しの上に載せる方が差分が小さい |
| 3 状態をやめて 2 状態（☑/☐）にする | 「一部だけ選んだ」状態が ☐ と区別できず、押したときに全選択されるのか全解除されるのか予想できない。■ があれば「押せば全部入る」と読める |
| `setTristate(False)` のまま `setCheckState(PartiallyChecked)` で ■ を出す | Qt5 の `setCheckState` が **`tristate` を勝手に True にする**（§3.1）。狙った「巡回しない 2 状態クリック」にはならない。どのみち `clicked` で倒す必要がある |
| `stateChanged` / `toggled` で見出しのクリックを拾う | プログラムからの `setCheckState`（`_sync_group_headers`）でも飛ぶので、再入を止めるフラグがもう 1 本要る。`clicked` は人の操作のときだけ出るので、その必要が無い |
| 行の `toggled` を切って、見出しの同期をタイマーでまとめる | 一括操作は `_suppress_row_sync` で既に 1 回にまとまる（§3.2）。数百行のためにタイマーを足す理由が無い |
| ロード済みの行も 3 状態の数に入れる | 「押しても変えられない行」のせいで見出しが永久に ■ のままになる。何度押しても ☑ にならない見出しは壊れて見える（§6） |
| `ui/export_dialog.py` にも同時に入れる | あちらは「出力対象を選ぶ」画面で、行が無効になることも距離も無い。作りは似ているが今回の動機（グループ単位の一括操作）が無いまま形だけそろえると、確認の手間だけが増える。入れるなら単独で決める（§9） |

---

## 6. 意図的な妥協

- **ロード済みの行は 3 状態の数に入れない。** 画面上は ☐ の行が残っているのに見出しが ☑
  になることがある（§4.6 の図の `Source`）。見出しは「このチェックで動かせる行が
  全部入っているか」を表す、と割り切る
- **見出しをクリックしたときのスクロール位置は変えない。** グループの先頭へ飛ばしたりしない
- **`Source` と `Tree` をまとめて全選択する操作は無くなる。** 見出しを 2 回押す。
  隣接の結果はふつう片方が数件・もう片方が数十件で、「両方まとめて」の需要は薄いと判断した
- **一括操作は Undo できない。** もともと `[全選択]`/`[全解除]` も同じで、
  ダイアログを閉じれば全部消える
- **ダイアログの初期サイズ（420×520）は変えない。** ボタン 1 段ぶん一覧が伸びるだけ
- **メモリ見積もりのラベルは従来どおりグループを区別しない**（選択の合計だけ）

---

## 7. テスト（`tests/test_adjacent_group_check.py`・新規）

`_group_check_state` は `Qt.CheckState` を返すだけで `QApplication` を必要としない。
`tests/test_action_delegate.py` が `ui/advance_table_dialog.py` から
`_ActionDelegate._button_rects` を import して呼んでいるのと同じ作法でそのまま書ける
（`ui/adjacent_load_dialog.py` の import 連鎖は `ui.right_panel` → `ui.project_tree` /
`ui.loaded_tree` / `ui.widgets` まで伸びるが、いずれもモジュール読み込み時に
ウィジェットを作らないので `QApplication` は要らない）。

| 確認 | 例 |
|---|---|
| 行が無い（全部ロード済み） | `_group_check_state([])` → `Qt.Unchecked` |
| 全部チェック | `_group_check_state([True, True, True])` → `Qt.Checked` |
| 全部オフ | `_group_check_state([False, False])` → `Qt.Unchecked` |
| 一部だけ | `_group_check_state([True, False, True])` → `Qt.PartiallyChecked` |
| 先頭だけオフ | `_group_check_state([False, True])` → `Qt.PartiallyChecked` |
| 1 件だけ・オン | `_group_check_state([True])` → `Qt.Checked` |
| 1 件だけ・オフ | `_group_check_state([False])` → `Qt.Unchecked` |
| ☑ と ■ は別物 | `Qt.Checked != Qt.PartiallyChecked`（戻り値を取り違えていないことの押さえ） |

実行：

```
.venv/Scripts/python.exe -m pytest tests/ -q
```

既存テストは 1 件も変えない（`core/` にも `ui/advance_table_dialog.py` にも触らないため）。
`tests/test_adjacency.py`（`core/adjacency.py` の隣接判定）は今回の変更と無関係で、
そのまま通ること。

---

## 8. 手動確認

1. プロジェクトパネルの行を右クリック →「隣接ソース・個体もロード...」→
   **`[全選択]` `[全解除]` のボタンが無い**。区切り線の下がすぐ一覧（いまは
   「サーチを押してください」）
2. `サーチ` を押す → 一覧が出て、**`Source (n)` / `Tree (n)` の見出しの左端に
   チェックボックスがある**。既定は両方 ☑（ロード済み以外は全部チェック済みなので）
3. **見出しのチェックと行のチェックの左端が縦にそろっている**（§3.4）
4. `Source` の見出しを押す → **Source の行だけ**が全解除になる。**Tree の行は変わらない**。
   見出しは ☐、下のメモリ見積もりが Tree のぶんだけに減る
5. もう一度 `Source` の見出しを押す → Source の行が全選択に戻る（ロード済みの行は ☐ のまま）
6. Source の行を 1 つだけ外す → **見出しが ■（一部選択）になる**
7. ■ の状態で見出しを押す → **全選択（☑）になる**。☐ を経由しない（§3.1）
8. Source の行を全部手で外す → 見出しが ☐ になる。そこで見出しを押すと全選択
9. **ロード済みの行が混ざるケース**：一度ロードしてから同じ起点でもう一度サーチ →
   ロード済みの行は ☐ ＋無効のまま。見出しを押しても**そこは変わらない**。
   残りが全部チェック済みなら**見出しは ☑**（■ にならない、§6）
10. **グループが全部ロード済みのケース**：そのグループの見出しのチェックボックスが
    **グレーアウトして押せない**（§3.6）
11. 片方のグループしか出ない結果（Source だけ / Tree だけ）でも落ちない。
    出ているグループの見出しだけが効く（§3.5）
12. 見出しを押したあとの**メモリ見積もりが 1 回で正しい値になる**（2 GB 超なら赤字、§3.2）
13. **Tab キー**で見出しのチェックボックスへ移動でき、**Space で同じ 2 択**が効く
14. 検知距離を変える → 一覧が「サーチを押してください」に戻り、Apply が無効。
    ここでもう一度サーチ → **見出しのチェックが新しい一覧に対して正しく作り直されている**
    （前の見出しを触って落ちない、§3.3）
15. 結果 0 件（「隣接するソース・個体はありません」）でも落ちない。見出しは出ない
16. `Apply` → 選んだソース・個体だけがロードされ、右パネルと 3D ビューに出る。
    **戻り値の中身は従来と同じ**（`[全選択]` を押してから Apply していたときと同じ結果）
17. `閉じる` → 何もロードされない。検知距離だけはセッション中覚えている（従来どおり）
18. **`Export LAS`（`ui/export_dialog.py`）を開く → `[全選択]` `[全解除]` が従来どおり
    あり、見出しの見た目も変わっていない**（`_section_label` の既定引数の確認、§4.1）
19. 右パネルの「プロジェクト」「ロード済み」の見出しも変わっていない
    （`_section_label` は右パネル本体からは呼ばれていないが、念のため、§2.5）

---

## 9. 将来の余地（今回はやらない）

- `ui/export_dialog.py` にも同じ見出しチェックを入れる（`_make_group_header` 相当を
  共有部品として `ui/widgets.py` へ切り出す形になる）
- 見出しの右端に「選択 3 / 5」のような件数を出す（いまは下部の合計だけ）
- Shift クリックでの範囲選択（行と行のあいだ）
- 「未ロードだけ選ぶ」「点数の少ない順に n 件だけ選ぶ」といった条件付きの一括選択
- 一覧の絞り込み（名前の部分一致。`core/text_match.py` が既にあるので
  `docs/advance_search_plan.md` と同じ形で足せる）

---

## 10. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/adjacent_select_header_plan.md` に沿って、
> 隣接ロードダイアログ（`ui/adjacent_load_dialog.py`）の `[全選択]` / `[全解除]` ボタンを
> 廃止し、グループ見出しの左端のチェックボックスに置き換えてください。
> 永続層（`project.json` / `revs/` / `data/`）と `TreeStore`、`core/adjacency.py`、
> `main.py`、`ui/export_dialog.py` には触らないこと。ダイアログの戻り値の形
> （`(source_ids, tree_ids, distance)` / `None`）も変えないこと。
>
> 1. `ui/right_panel.py` の `_section_label` に省略可能な引数
>    `leading: QWidget | None = None` を足す（§4.1 のコードのまま）。
>    `leading` が `None` でないときだけ左余白を 0 にし、アイコン・テキストより前に
>    `addWidget` する。docstring に §3.4 の理由（下の行のチェックボックスと左端をそろえる）を
>    残す。**`right_panel.py` の他の行は 1 行も変えないこと**（`_section_label` を
>    `export_dialog.py` も import しているため、既定の見た目を変えない）。
> 2. `ui/adjacent_load_dialog.py`：
>    - import に `from PyQt5.QtCore import Qt` を足す
>    - モジュール関数 `_group_check_state(flags: list[bool]) -> Qt.CheckState` を
>      §4.2 のコードのまま足す（空 → `Unchecked`、全部 True → `Checked`、
>      一部 → `PartiallyChecked`）
>    - `__init__` から `select_buttons` のブロック（`[全選択]` / `[全解除]`）を削除し、
>      `self._group_checkboxes: dict[str, QCheckBox] = {}` と
>      `self._suppress_row_sync = False` を足す。`QPushButton` の import は
>      `サーチ` が使っているので残す
>    - `_set_all_checked` を削除する
>    - `_make_group_header` / `_checkboxes_of` / `_on_group_header_clicked` /
>      `_on_row_toggled` / `_sync_group_headers` を §4.4 のコードのまま足す。
>      見出しは `setTristate(True)` にし、**`clicked`**（`stateChanged` や `toggled` ではない）
>      に繋ぐこと。§3.1 の理由（`setCheckState(PartiallyChecked)` が tristate を勝手に True に
>      するので巡回はハンドラで潰す／`clicked` は人の操作のときだけ出るので再入しない）を
>      コメントで残す
>    - `_build_rows` の見出し生成を `self._make_group_header("source"/"tree", ...)` に替え、
>      `addStretch()` のあとに `self._sync_group_headers()` を呼んでから
>      `self._update_memory_estimate()` を呼ぶ（§4.5）
>    - `_make_row` の `checkbox.toggled.connect(self._update_memory_estimate)` を
>      `self._on_row_toggled` に替える
>    - `_clear_list` に `self._group_checkboxes = {}` を足す
>      （§3.3 の理由＝削除済みウィジェットを触って `RuntimeError` になるのを防ぐ、をコメントで残す）
>    - 一括操作は「操作できる行（`isEnabled()`）が全部チェック済みなら全解除、
>      そうでなければ全選択」の 2 択。**ロード済みの行は触らず、3 状態の数にも入れない**
> 3. `tests/test_adjacent_group_check.py` を新規作成し、§7 の表の 8 項目を pytest で書く。
>    `tests/test_action_delegate.py` と同じ作法（`QApplication` を立てずに import して呼ぶ）。
>    `.venv/Scripts/python.exe -m pytest tests/ -q` が全部通ること。既存テストは変更しない。
> 4. docstring と文書（§4.7）：
>    - `ui/adjacent_load_dialog.py` のモジュール docstring に見出しチェックの段落を足し、
>      `関数一覧` に新しい 6 つ（`_group_check_state` はモジュール関数として）を追加する
>    - `ui/right_panel.py` のモジュール docstring の `_section_label` の説明に
>      `leading` の 1 行を足す
>    - `CLAUDE.md` の `adjacent_load_dialog.py` の段落に見出しチェックの仕様を、
>      `right_panel.py` の `_section_label` の注記に optional `leading` を追記する。
>      `export_dialog.py` の段落は変えない
>    - `docs/adjacent_load_plan.md` §3.2 の ASCII 画面図から `[全選択] [全解除]` の行を消し、
>      見出しを `☑ Source (3)` / `■ Tree (12)` に書き替え、仕様の箇条書きに
>      `docs/adjacent_select_header_plan.md` で置き換え済みである旨を 1 行足す
> 5. 変更したファイルの一覧と、§8 の手動確認のうち**コードだけでは確かめられない項目の番号**
>    （3・4・5・6・7・9・10・12・13・14・18 など）を最後に挙げてください。
>    **コミットはしないこと**（人間が行う）。
