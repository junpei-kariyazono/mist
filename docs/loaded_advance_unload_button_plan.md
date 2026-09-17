# ロード済み（ディスプレイ）Advanceテーブルの各行にUnloadボタンを置く

「ロード済み」グループ見出しの `Advance` から開くテーブル（`ui/loaded_table_dialog.py`、
会話では「ディスプレイパネルのアドバンス」）の各行に、**アンロードボタン**を1つ置く。

置き方はプロジェクトパネル（会話では「プロファイル」）の Advance テーブル
（`ui/advance_table_dialog.py` の `操作` 列）に倣う。あちらは行の右端に
`ロード/アンロード` と `隣接...` の2ボタンを **実ウィジェットではなくデリゲート描画**で
持っている（`docs/advance_open_speed_plan.md`）。今回はその `_ActionDelegate` を
**ボタン数を可変にして共有**し、ロード済み側は1ボタンで使う。

- 対象ブランチ: 作業ツリーで直接編集し、コミットは人間が行う
- **データ構造・永続層・`core/` には一切触らない。**
- 変更は `ui/advance_table_dialog.py` / `ui/loaded_table_dialog.py` / `main.py` の3本と
  ドキュメント4本
- **プロジェクト側の Advance テーブルの見た目・挙動は1pxも変えない。**
  触るのは `_ActionDelegate` の内部構造とアイコンキャッシュの置き場所だけ（§4.1・§4.2）
- アンロードの実処理は書かない。既存の `MistApp._on_source_load_requested` /
  `_on_tree_load_requested` にそのまま委ねる

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 置く場所 | 行の**右端**に `操作` 列を新設。プロジェクト側と同じ位置・同じ見た目 |
| ボタンの数 | **1つだけ**（アンロード）。ロード・隣接はこの表の守備範囲外（この表はロード済みしか載らない） |
| アイコン | `ti-arrow-back-up.svg`。プロジェクト側のアンロードと**同じ絵** |
| ツールチップ | `アンロード` |
| 描画方式 | `ui.advance_table_dialog._ActionDelegate` を**ボタン数可変に一般化して共有**（§4.1）。実ウィジェット（`setCellWidget`）は作らない |
| セルの中身 | `_IdentItem("source"/"tree", ident, True)`。識別子は行番号ではなくアイテムに持たせる（ソートで動くため） |
| 列の順序 | `["", "Name", "点数", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "距離(m)", "操作"]`。`距離(m)` の**右**に足す |
| 押したあと | **その行をテーブルから消す。** この表は「いまメモリにあるプール」の一覧なので、降りた対象の行は意味を持たない |
| 実処理の委ね方 | シグナルではなく**コールバック** `unload_fn(kind, ident) -> bool`（`distance_fn` と同じ理由＝返り値が要る、§3.1） |
| 未保存の個体 | 押しても降りない。`TreeStore` が拒否し `main.py` が警告を出す。`unload_fn` が `False` を返し、**行は残る**（§3.1） |
| 確認ダイアログ | **出さない。** 行の右クリックアンロード・プロジェクト側 Advance と揃える（出すのは `Unload All` だけ、§6） |
| 距離(m) 列 | アンロードが1件でも成功したら**両タブとも空に戻す**。`main.py` 側も `_after_load_change` → `_invalidate_c2c` で同じことをしている（§3.3） |
| C2C の対象コンボ | 行を消すのに合わせて組み直す。残り1件以下になったら帯ごと無効化（既存の規則をそのまま再利用） |
| 要約ラベル・タブ名 | 行を消すたびに更新する（件数・点数・実メモリ・`Source (n)`） |
| 0件になったら | ダイアログは**閉じない**。空のタブと `0 件` の要約を出したままにする（§6） |
| 行の高さ | `resizeRowsToContents()` のまま。デリゲートの `sizeHint`（高さ24px）を見て25pxになることを実測済み（§3.4）。`_freeze_row_height` には**しない**（行のドラッグリサイズを殺すため） |
| テスト | 追加しない。`core/` に変更が及ばないため。オフスクリーンで実測して報告する |

### 変更前後の見た目

```
▼ 変更前                                      ▼ 変更後
┌─────────────────────────────────┐  ┌──────────────────────────────────────┐
│ Source (3) │ Tree (12)          │  │ Source (3) │ Tree (12)               │
├─────────────────────────────────┤  ├──────────────────────────────────────┤
│ 👁 Name    点数   ΔX  …  距離(m) │  │ 👁 Name   点数  ΔX … 距離(m) │ 操作 │
│ 👁 src_001 5.2M   12.3 …    —    │  │ 👁 src_001 5.2M 12.3 …   —   │ [↩] │
│ 👁 src_002 3.1M   10.0 …    —    │  │ 👁 src_002 3.1M 10.0 …   —   │ [↩] │
├─────────────────────────────────┤  ├──────────────────────────────────────┤
│ C2C 対象: [___] [計算]           │  │ C2C 対象: [___] [計算]               │
│ ソース 3 件（表示 3 件）…        │  │ ソース 3 件（表示 3 件）…            │
└─────────────────────────────────┘  └──────────────────────────────────────┘
```

---

## 2. 現状の構造（コードを読んで確かめた事実）

### 2.1 プロジェクト側（`ui/advance_table_dialog.py`）＝ 今回の手本

- `操作` 列は `setItemDelegateForColumn(_SOURCE_ACTION_COL, _ActionDelegate(table, on_load, on_adjacent))`
- `_ActionDelegate` が持っているもの（**そのまま共有したい部分**）
  - `_button_rects(rect)` … セル矩形から2ボタンの矩形を作る `staticmethod`
  - `_hit(rect, pos)` … どちらのボタンの上か
  - `sizeHint` … `_BTN_PAD*2 + _BTN_W*2 + _BTN_GAP` × `_BTN_H + 6`
  - `paint` … 背景・枠・角丸・hover/pressed を `_BTN_*` 定数で自前描画し、アイコンを載せる
  - `editorEvent` … press/release を握り潰して行選択させない、押した所と離した所が違えば取り消し
  - `helpEvent` … ボタンごとのツールチップ
  - `_clear_hover()` … `Leave` / `WindowDeactivate` / 並べ替えで hover を落とす
- **ボタンが2つであることが `_button_rects` / `sizeHint` / `paint` / `helpEvent` /
  `editorEvent` の5箇所にベタ書きされている。** ここを可変にするのが今回の要
- アイコンは `AdvanceTableDialog._action_icons()`（`classmethod` ＋ クラス変数キャッシュ）で
  `(ロード, アンロード, 隣接)` の3つを返す。`_ActionDelegate.paint` がそれを呼んでいるので、
  **デリゲートがダイアログクラスを名前で参照している**（共有の邪魔になる）
- `_IdentItem` は `_IDENT_ROLE = Qt.UserRole + 2` に `(kind, ident)`、
  `_LOADED_ROLE = Qt.UserRole + 3` に `bool` を持つ
- 押したあとは `_refresh_states()` が `●`・`未保存`・`_LOADED_ROLE` を**貼り替えるだけ**。
  行は作り直さない（目録は変わらないため）

### 2.2 ロード済み側（`ui/loaded_table_dialog.py`）＝ 今回の対象

```
LoadedTableDialog.__init__(parent, source_rows, tree_rows,
                           source_visible, tree_visible, distance_fn=None)
├ _COLUMNS = ["", "Name", "点数", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "距離(m)"]
│  _DIST_COL = len(_COLUMNS) - 1
├ tabs = QTabWidget()  … addTab(table, f"Source ({len(rows)})") で件数を焼き込んでいる
│  └ _build_tab(kind, rows, visible) → QTableWidget
│      ├ 0列目: _make_eye_cell（_EyeToggle の実ウィジェット。setCellWidget）
│      ├ 1列目: Name。**Qt.UserRole に ident** を入れてある
│      ├ 2〜7列: _NumItem
│      ├ _DIST_COL: 空の QTableWidgetItem（列幅確保用）
│      ├ resizeColumnsToContents() / resizeRowsToContents()
│      ├ setSortingEnabled(True)
│      └ _keep_cell_widgets_positioned(table, 0)
├ _make_c2c_bar()（distance_fn があるときだけ）
│  └ _c2c_combo / _c2c_button / _c2c_status。ロード済みが1件以下なら無効化
└ _summary_label … _update_summary() が _source_rows / _tree_rows から組む
```

押さえておくべき事実:

- **`_NumItem` と `_TABLE_STYLE` は既に `ui.advance_table_dialog` から import して共有している。**
  同じ流儀で `_ActionDelegate` / `_ActionSpec` / `_IdentItem` を借りられる
- `Name` セルの `Qt.UserRole` に `ident` が入っている。**行番号ではなくこれで行を引ける**
  （`_apply_c2c_results` が既にそうしている）
- タブ名は `addTab` のときの文字列で固定。**件数を更新する仕組みが無い**ので足す必要がある
- `self._tabs` を属性に持っていない（ローカル変数 `tabs`）。足す必要がある
- `_source_rows` / `_tree_rows` はコンストラクタ引数をそのまま参照している。
  `main.py` 側はローカル変数なので破壊しても実害は無いが、**入れ替え（再代入）で扱う**
- `_update_summary()` は `_source_rows` / `_tree_rows` の中身だけで計算するので、
  リストから消せば自動的に正しくなる
- 名前列の番号 `1` が `_build_tab` と `_apply_c2c_results` に**ベタ書き**されている

### 2.3 `main.py` 側

- `_on_loaded_advance_requested()` が `build_loaded_rows` で行を組み、
  `LoadedTableDialog(...)` を作って `exec_()` する
- 既に `_on_object_load_requested(kind, ident, load)` があり、
  `_on_source_load_requested` / `_on_tree_load_requested` へ振り分けている
  （プロジェクト側 Advance の `sig_load_requested` の受け口）。**今回もこれを使う**
- `_on_source_load_requested` / `_on_tree_load_requested` は
  busy ダイアログ・未保存個体の警告（`ValueError` → `QMessageBox.warning`）・
  `_after_load_change`（選択破棄・C2C破棄・両パネル再構築・再描画・タイトル更新）・
  ステータス表示まで**全部やってくれる**。今回の新しいハンドラは薄い殻でよい
- `_dialog_parent()` が `QApplication.activeModalWidget() or self` を返すので、
  busy も警告もモーダルな Advance テーブルの**上に**出る。追加の配慮は要らない
- `_after_load_change` → `_invalidate_c2c()` で `self._c2c_results` / `_c2c_target` が
  `None` になる。つまり**アンロードすると、アプリ側の距離の記憶は必ず捨てられる**

---

## 3. オフスクリーンで実測して確かめた挙動

`QT_QPA_PLATFORM=offscreen` の PyQt5 で、本番と同じ形（`QStyledItemDelegate` の
`editorEvent` の中で `removeRow`、ソート有効、`setCellWidget` あり、
`QProgressDialog` ＋ `processEvents()` を挟む）を組んで測った。

### 3.1 `editorEvent` の中で同期的に `removeRow` してよい

一番の懸念は「イベント配送の途中で、いま配送先になっている行を消してよいのか」だった。
`QAbstractItemView` は `editorEvent` から戻ったあとも `QModelIndex` を持っている。

`QProgressDialog` を出して `QApplication.processEvents()` を回してから
`removeRow` するところまで本番どおりに再現し、5行のテーブルを**1行ずつ空になるまで**
押し続けた結果:

| 操作 | 結果 |
|---|---|
| 真ん中の行を押して消す | 正常。残り4行 |
| 並べ替えたあとの行を押して消す | 正常。ident で引いているので正しい行が消える |
| 最後の1行を押して消す | 正常。`rowCount() == 0` になっても落ちない |
| 消したあとに `processEvents()` | 正常 |

**同期で消して問題ない。** `QTimer.singleShot(0, ...)` で次のイベントループへ
回す必要は無かった（回すと押してから消えるまでが非同期にまたがり、
`unload_fn` の返り値を待てなくなるので、そもそも避けたかった）。

### 3.2 hover は消した行番号に焼き付く

同じ実測で、行を消したあと `_hover` に相当する状態が **消える前の行番号のまま残った**
（行2を消したあとも `hover == 2`。そこには別の行が繰り上がっている）。

マウスを動かせば次の `MouseMove` で直るが、押した直後の1フレームだけ
「押していない行が押されたように光る」。**`removeRow` のあとに `_clear_hover()` 相当を
必ず呼ぶ**（`_ActionDelegate` は既に並べ替えのときに同じことをしている）。

### 3.3 `setCellWidget` した eye は、並べ替えでも行削除でも行についてくる

`_EyeToggle` は実ウィジェットなので「行が動いたら置いて行かれるのでは」を確かめた。

| 操作 | `(Name, eyeの中身)` の対応 |
|---|---|
| 初期 | 崩れなし |
| `sortItems` 昇順 | 崩れなし（`setIndexWidget` は `QPersistentModelIndex` で追従する） |
| `removeRow(2)` | 崩れなし。消えた行の eye も一緒に破棄される |
| さらに `sortItems` 降順 | 崩れなし |

**eye 列に対する追加の手当ては要らない。** `_keep_cell_widgets_positioned` の
クロージャも毎回 `rowCount()` を読み直すので、行が減っても壊れない。

### 3.4 1ボタンにしたときの列幅と行の高さ

`sizeHint` を `_BTN_PAD*2 + _BTN_W*n + _BTN_GAP*(n-1)` × `_BTN_H + 6` に一般化して測った。

| ボタン数 | `sizeHint` の幅 | `resizeColumnsToContents()` 後の列幅 | 行の高さ |
|---|---|---|---|
| 2（プロジェクト側、現行と同じ値） | 54 | 55 | 25 |
| 1（ロード済み側、今回） | 28 | 36 | 25 |

- `n=2` の値は現行式（`_BTN_PAD*2 + _BTN_W*2 + _BTN_GAP` = 54）と**完全に一致**する。
  プロジェクト側の見た目は変わらない
- 行の高さは `resizeRowsToContents()` のままで **25px**。ボタンの必要高（`_BTN_H + 6` = 24）を
  満たすので、`_freeze_row_height` を持ち込む必要は無い
  （持ち込むと `QHeaderView.Fixed` になり、行境界のドラッグリサイズが死ぬ）

---

## 4. ファイル別の変更

### 4.1 `ui/advance_table_dialog.py` — `_ActionDelegate` をボタン数可変にする

**見た目・挙動は変えない。** ボタンの仕様を `_ActionSpec` の並びで受け取る形に直すだけ。

```python
@dataclass(frozen=True)
class _ActionSpec:
    """操作列のボタン1つぶん（アイコン・ツールチップ・押されたときの処理）。

    アイコンとツールチップは行の状態（ロード済みかどうか等）で変わるので、
    固定値ではなく `index` を受け取る関数で渡す。`_ActionDelegate` はこの
    並び順で左から描く（docs/loaded_advance_unload_button_plan.md §4.1）。
    """
    icon: "Callable[[QModelIndex], QIcon]"
    tooltip: "Callable[[QModelIndex], str]"
    on_click: "Callable[[str, int], None]"   # (kind, ident)
```

`_ActionDelegate` の直すところ:

```python
    def __init__(self, table: QTableWidget, actions: list[_ActionSpec]):
        super().__init__(table)
        self._table = table
        self._actions = actions          # on_load / on_adjacent の2引数から差し替え
        ...                              # 以下（hover/pressed・イベントフィルタ）は現行のまま

    def _button_rects(self, rect: QRect) -> list[QRect]:
        """セルの矩形から、ボタンの矩形を左から順に作る。"""
        y = rect.y() + (rect.height() - _BTN_H) // 2
        x = rect.x() + _BTN_PAD
        return [QRect(x + i * (_BTN_W + _BTN_GAP), y, _BTN_W, _BTN_H)
                for i in range(len(self._actions))]

    def sizeHint(self, option, index):
        n = len(self._actions)
        return QSize(_BTN_PAD * 2 + _BTN_W * n + _BTN_GAP * (n - 1), _BTN_H + 6)
```

- `_button_rects` は `staticmethod` をやめて**インスタンスメソッド**にする
  （`self._actions` の長さが要るため）。`_hit` は既にインスタンスメソッドなので
  呼び出し側の変更は不要
- `paint` の `AdvanceTableDialog._action_icons()` 呼び出しを
  `self._actions[i].icon(index)` に置き換える。**これでデリゲートが
  `AdvanceTableDialog` を名前で参照しなくなる**
- `editorEvent` の `if hit == 0: self._on_load(...) else: self._on_adjacent(...)` を
  `self._actions[hit].on_click(kind, ident)` にする
- `helpEvent` の `if hit == 0: ... else: ...` を
  `QToolTip.showText(event.globalPos(), self._actions[hit].tooltip(index), view)` にする
- `_clear_hover` を **`clear_hover`（先頭の `_` を外す）** に改名する。
  ロード済み側が行を消したあとに外から呼ぶため（§3.2・§4.4）。
  同ファイル内の呼び出し2箇所（`eventFilter` と `sortIndicatorChanged` のラムダ）も直す

アイコンキャッシュをモジュール関数に移す（デリゲートから見て
ダイアログクラスに依存しなくするため。値は変わらない）:

```python
_ACTION_ICONS: dict[str, QIcon] = {}


def _action_icon(filename: str) -> QIcon:
    """操作列のアイコンを遅延生成してキャッシュして返す。

    `_ActionDelegate.paint` は可視行ぶん繰り返し呼ばれるので、毎回SVGを
    レンダリングしないようファイル名で覚えておく
    （`AdvanceTableDialog._action_icons` のクラス変数キャッシュを、
    ロード済み側からも使えるようモジュール関数へ移したもの）。
    """
    icon = _ACTION_ICONS.get(filename)
    if icon is None:
        icon = _ACTION_ICONS[filename] = _load_svg_icon(filename, QColor("#ddd"))
    return icon
```

`AdvanceTableDialog._action_icons()` とクラス変数 `_ICON_LOAD` / `_ICON_UNLOAD` /
`_ICON_ADJACENT` は**削除**する（呼び出し元は `paint` だけだったため）。

### 4.2 `ui/advance_table_dialog.py` — 呼び出し側を新しい形に直す

`_build_source_tab` / `_build_tree_tab` の `setItemDelegateForColumn` を差し替える。
**2つのタブで同じ並びなので、組み立てを1本のヘルパーにまとめる。**

```python
    def _make_action_delegate(self, table: QTableWidget) -> _ActionDelegate:
        """操作列の2ボタン（ロード/アンロード、隣接...）の仕様を組む。"""
        return _ActionDelegate(table, [
            _ActionSpec(
                icon=lambda index: _action_icon(
                    "ti-arrow-back-up.svg" if index.data(_LOADED_ROLE)
                    else "ti-arrow-right.svg"),
                tooltip=lambda index: (
                    "アンロード" if index.data(_LOADED_ROLE) else "ロード"),
                on_click=self._on_load_clicked),
            _ActionSpec(
                icon=lambda index: _action_icon("ti-arrow-right-double.svg"),
                tooltip=lambda index: "隣接ソース・個体も含めてロード...",
                on_click=self._on_adjacent_clicked),
        ])
```

```python
        table.setItemDelegateForColumn(_SOURCE_ACTION_COL,
                                       self._make_action_delegate(table))
```

`_on_load_clicked` / `_on_adjacent_clicked` / `_refresh_states` は**無変更**。

### 4.3 `ui/loaded_table_dialog.py` — 列と `操作` 列の組み立て

```python
from ui.advance_table_dialog import (
    _ActionDelegate, _ActionSpec, _IdentItem, _NumItem, _TABLE_STYLE, _action_icon,
)

_COLUMNS = ["", "Name", "点数", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "距離(m)", "操作"]
_NAME_COL = _COLUMNS.index("Name")      # 1。ベタ書きの 1 を置き換える
_DIST_COL = _COLUMNS.index("距離(m)")   # 8。len(_COLUMNS) - 1 ではなくなる
_ACTION_COL = _COLUMNS.index("操作")    # 9
```

コンストラクタに `unload_fn` を足す。**`distance_fn` と違って省略可にしない** ―
C2C帯は後付けの飾りだが、`操作` 列は表の一部なので「渡されないことがある」形にすると
列だけあってボタンが無い状態を作れてしまう。

```python
    def __init__(self, parent,
                 source_rows: list[LoadedRow], tree_rows: list[LoadedRow],
                 source_visible: dict[int, bool], tree_visible: dict[int, bool],
                 unload_fn,            # (kind, ident) -> bool。Trueなら実際に降りた
                 distance_fn=None):    # (kind, ident) -> {(kind, ident): float | None}
        ...
        self._unload_fn = unload_fn
        self._delegates: dict[str, _ActionDelegate] = {}
        self._c2c_combo = None          # distance_fn が無いときは帯ごと作らない（§4.4の guard 用）
        ...
        self._tabs = QTabWidget()       # ローカル変数 tabs をやめて属性にする
        self._source_table = self._build_tab("source", self._source_rows, self._source_visible)
        self._tree_table = self._build_tab("tree", self._tree_rows, self._tree_visible)
        self._tabs.addTab(self._source_table, "")
        self._tabs.addTab(self._tree_table, "")
        self._update_tab_labels()       # 件数はここで入れる（行を消すたびに呼び直す）
        layout.addWidget(self._tabs, stretch=1)
```

`_build_tab` に足すのは3点だけ:

```python
    def _build_tab(self, kind, rows, visible) -> QTableWidget:
        ...
        delegate = _ActionDelegate(table, [
            _ActionSpec(
                icon=lambda index: _action_icon("ti-arrow-back-up.svg"),
                tooltip=lambda index: "アンロード",
                on_click=self._on_unload_clicked),
        ])
        table.setItemDelegateForColumn(_ACTION_COL, delegate)
        self._delegates[kind] = delegate          # 行を消したあと hover を落とすのに要る

        for row, r in enumerate(rows):
            ...
            name_item.setData(Qt.UserRole, r.ident)
            table.setItem(row, _NAME_COL, name_item)     # ベタ書きの 1 をやめる
            ...
            table.setItem(row, _DIST_COL, QTableWidgetItem(""))
            # この表はロード済みしか載らないので loaded は常に True
            table.setItem(row, _ACTION_COL, _IdentItem(kind, r.ident, True))

        table.resizeColumnsToContents()
        table.resizeRowsToContents()        # そのまま。デリゲートのsizeHintで25pxになる（§3.4）
        ...
```

`_apply_c2c_results` の `table.item(row, 1)` も `_NAME_COL` に直す。

### 4.4 `ui/loaded_table_dialog.py` — 押されたあと

```python
    def _on_unload_clicked(self, kind: str, ident: int):
        """操作列のアンロードボタン。

        実処理は `unload_fn`（＝`MistApp._on_loaded_unload_requested`）に委ねる。
        busy・未保存個体の警告・パネル再構築・再描画はすべてそちらの既存経路に乗る
        （§4.5）。**降りたときだけ**行を消す ― 未保存の個体は `TreeStore` に
        拒否されて降りないため、押した＝消えた、とは限らない（§3.1）。
        """
        if not self._unload_fn(kind, ident):
            return                      # 警告は main.py 側が出している
        self._remove_row(kind, ident)
        self._clear_c2c()               # プールの構成が変わった＝距離は捨てる（§3.3）
        self._update_summary()

    def _remove_row(self, kind: str, ident: int):
        """`ident` の行をテーブルと行リストから取り除き、タブ名の件数を直す。

        行は `Name` セルの `Qt.UserRole` から引く ― 並べ替えで行番号は動くため
        （`_apply_c2c_results` と同じ理由）。`editorEvent` の中から同期的に
        `removeRow` してよいことは実測済み（§3.1）。消したあとはデリゲートの
        hover を落とす ― 消えた行番号に焼き付いたまま残るため（§3.2）。
        """
        table = self._source_table if kind == "source" else self._tree_table
        for row in range(table.rowCount()):
            if table.item(row, _NAME_COL).data(Qt.UserRole) == ident:
                table.removeRow(row)
                break
        if kind == "source":
            self._source_rows = [r for r in self._source_rows if r.ident != ident]
            self._source_visible.pop(ident, None)
        else:
            self._tree_rows = [r for r in self._tree_rows if r.ident != ident]
            self._tree_visible.pop(ident, None)
        self._delegates[kind].clear_hover()
        self._update_tab_labels()

    def _update_tab_labels(self):
        """タブ名の件数を現在の行リストに合わせる。"""
        self._tabs.setTabText(0, f"Source ({len(self._source_rows)})")
        self._tabs.setTabText(1, f"Tree ({len(self._tree_rows)})")
```

C2C 側:

```python
    def _clear_c2c(self):
        """距離(m)列を空に戻し、対象コンボを組み直す。

        プールの構成が変わった以上「どの時点の距離か」を説明できないため捨てる。
        `main.py` も `_after_load_change` → `_invalidate_c2c` で同じ判断をしている
        （docs/c2c_panel_metric_plan.md §1.1・§2.5）ので、放っておくと表だけが
        古い数字を出し続けることになる。
        """
        if self._c2c_combo is None:     # distance_fn が無い＝帯を作っていない
            return
        for table in (self._source_table, self._tree_table):
            table.setSortingEnabled(False)      # 書き込みの前に必ず切る（既存の作法）
            for row in range(table.rowCount()):
                table.setItem(row, _DIST_COL, QTableWidgetItem(""))
            table.setSortingEnabled(True)
        self._c2c_status.setText("")
        self._rebuild_c2c_combo()
```

`_make_c2c_bar` の後半（コンボへの詰め込みと「2件未満なら無効」の判定）を
`_rebuild_c2c_combo()` に切り出し、`_make_c2c_bar` からもそれを呼ぶ。
**規則を2箇所に書かない**ためで、初期表示の挙動は現行のまま。

```python
    def _rebuild_c2c_combo(self):
        """対象コンボを現在の行リストから組み直す（アンロードで候補が減るため）。"""
        self._c2c_combo.clear()
        for r in self._source_rows:
            self._c2c_combo.addItem(f"ソース / {Path(r.name).stem}", ("source", r.ident))
        for r in self._tree_rows:
            self._c2c_combo.addItem(f"個体 / {r.name}", ("tree", r.ident))
        enough = len(self._source_rows) + len(self._tree_rows) > 1
        self._c2c_button.setEnabled(enough)
        self._c2c_combo.setEnabled(enough)
        if not enough:
            self._c2c_status.setText("比較する相手がありません（2 件以上ロードしてください）")
```

### 4.5 `main.py` — コールバックを1本足す

```python
    def _on_loaded_unload_requested(self, kind: str, ident: int) -> bool:
        """ロード済みAdvanceテーブルの操作列のアンロードボタンから呼ばれる
        （docs/loaded_advance_unload_button_plan.md §4.5）。

        シグナルではなくコールバックなのは、**降りたかどうかを返す必要がある**ため
        （未保存の個体は `TreeStore` に拒否されるので、押しても降りないことがある。
        `_compute_c2c_distances` が返り値のためにコールバックなのと同じ事情）。

        実処理は既存の `_on_object_load_requested` に丸ごと委ねる ―
        busy ダイアログ・未保存個体の警告・`_after_load_change`
        （選択破棄・C2C破棄・両パネル再構築・再描画・タイトル更新）・
        ステータス表示はすべてその先で起きる。直結の同期呼び出しなので、
        戻った時点で `store` は最終状態になっている。
        """
        self._on_object_load_requested(kind, ident, False)
        return not (self.store.is_source_loaded(ident) if kind == "source"
                    else self.store.is_tree_loaded(ident))
```

`_on_loaded_advance_requested` のダイアログ生成に1引数足すだけ:

```python
        dlg = LoadedTableDialog(self, source_rows, tree_rows,
                                 self.store.view_state["source_visible"],
                                 self.store.view_state["tree_visible"],
                                 self._on_loaded_unload_requested,
                                 distance_fn=self._compute_c2c_distances)
```

**`exec_()` のあとの `if self._c2c_results is not None:` は触らない。**
アンロードすると `_after_load_change` が `_c2c_results` を `None` にするので
この分岐は通らなくなるが、その `_after_load_change` が既に両パネルを
作り直しているので、結果として過不足が無い。

### 4.6 各ファイル冒頭の docstring・関数一覧

このリポジトリの慣習なので必ず更新する。

- `ui/advance_table_dialog.py`
  - 「操作列は `_ActionDelegate` が描画する」の段落に、**ボタンの仕様は `_ActionSpec` の
    並びで渡す**こと、**ロード済み側（1ボタン）と共有している**ことを足す
  - 関数一覧から `AdvanceTableDialog._action_icons` を消し、
    `AdvanceTableDialog._make_action_delegate` と `_ActionSpec` / `_action_icon` を足す
- `ui/loaded_table_dialog.py`
  - 冒頭の「**行の操作は表示 / 非表示（eye）のみ**」を書き替える。
    `操作` 列（アンロード）を足したこと、`_ActionDelegate` / `_ActionSpec` / `_IdentItem` /
    `_action_icon` も `ui.advance_table_dialog` から import して使い回すこと、
    `unload_fn` は `distance_fn` と同じ「返り値が要るのでコールバック」であること、
    **降りた行はテーブルから消えること**、そのとき距離列を捨てること
  - 関数一覧に `_on_unload_clicked` / `_remove_row` / `_update_tab_labels` /
    `_clear_c2c` / `_rebuild_c2c_combo` を足す
- `main.py` の関数一覧に `MistApp._on_loaded_unload_requested` を足す
  （`_on_loaded_advance_requested` の隣）

### 4.7 ドキュメント

| ファイル | 変更 |
|---|---|
| `docs/loaded_advance_unload_button_plan.md` | 本書（新規） |
| `CLAUDE.md` の `advance_table_dialog.py` の項 | `_ActionDelegate` が `_ActionSpec` のリストを取り、ボタン数が可変になったこと／アイコンキャッシュがモジュール関数 `_action_icon` になったこと／このデリゲートをロード済み側と共有していることを追記 |
| `CLAUDE.md` の `loaded_table_dialog.py` の項 | 「The only row action is an `_EyeToggle` cell」を書き替え、`操作` 列・`unload_fn`・行の削除・距離列の破棄・タブ名の更新を追記 |
| `docs/loaded_advance_table_plan.md` | **末尾に追記節**を足す。「行の操作は eye のみ」「`TreeStore` を持たない（開いている間プールは変わらない）」という前提が崩れたこと、代わりに `unload_fn` の返り値で結果を知ること、行を消す判断（§1）を記す。`docs/panel_collapse_plan.md` §10 と同じ体裁で |
| `docs/advance_open_speed_plan.md` | **末尾に追記節**を足す。`_ActionDelegate` を `_ActionSpec` のリストで一般化し、ロード済みAdvanceの1ボタン列と共有したこと。`sizeHint` の一般化した式が `n=2` で現行値（54px）に一致することの実測（§3.4） |
| `docs/unload_plan.md` | 末尾に1行。アンロードの入口に「ロード済みAdvanceテーブルの操作列」が増えたこと（実処理は §4.4 の既存経路に乗る） |
| `README.md` | **触らない** |

### 4.8 テスト

追加しない。`tests/` は `core/` 専用で Qt を import せず、今回の変更は `core/` に及ばない。
`pytest tests/ -q` が従来どおり通ることだけ確認する。

---

## 5. 押したあとに何が起きるか（通しの流れ）

```
[操作列のボタンを押す]
  └ _ActionDelegate.editorEvent (MouseButtonRelease)
     └ _ActionSpec.on_click = LoadedTableDialog._on_unload_clicked(kind, ident)
        ├ unload_fn = MistApp._on_loaded_unload_requested(kind, ident)
        │   └ _on_object_load_requested(kind, ident, False)
        │      └ _on_source_load_requested / _on_tree_load_requested
        │         ├ _show_busy("アンロード中...")        ← モーダルの上に出る
        │         ├ store.unload_source / unload_tree
        │         │    └ 未保存の個体なら ValueError → QMessageBox.warning → return
        │         ├ _after_load_change(was_empty=False)
        │         │    ├ _invalidate_c2c()               ← アプリ側の距離を捨てる
        │         │    ├ _refresh_source_panel / _refresh_tree_panel
        │         │    └ _refresh_view_bounds(reset_camera=False) → _redraw()
        │         └ panel.set_status("ソースをアンロードしました: ...")
        │   └ return not store.is_*_loaded(ident)
        ├ False なら何もしない（行は残る）
        └ True なら
           ├ _remove_row  … 行を消す / 行リストから消す / 表示フラグの写しを消す
           │                 / hover を落とす / タブ名の件数を直す
           ├ _clear_c2c   … 距離列を空に / 状態ラベルを消す / 対象コンボを組み直す
           └ _update_summary … 件数・表示数・点数・実メモリを組み直す
```

押している間に `editorEvent` の中で busy ダイアログと `processEvents()` が走り、
その先で右パネルが作り直され 3D ビューが再描画される ―
このネストした状態から戻ってきてから行を消すことになるが、実測で問題ないことを
確かめてある（§3.1）。

---

## 6. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| シグナル `sig_unload_requested(kind, ident)` にする（プロジェクト側の `sig_load_requested` と揃える） | シグナルは値を返せない。あちらは `store` を持っているので `emit()` の後に `is_*_loaded()` を自分で聞き直せるが、ロード済みテーブルは**意図的に `store` を持っていない**（`docs/loaded_advance_table_plan.md`）。`distance_fn` が「返り値が要るからコールバック」なのと同じ理由で揃える |
| ダイアログに `TreeStore` を持たせて `is_*_loaded()` を自分で聞く | 「開いている間プールは変わらない」という前提でこの表は書かれていて、`store` を持たないことがその表明だった。アンロードでプールが変わる以上、前提は崩れる ― が、崩れた前提を「可変の `store` を抱え込む」方向で埋めると、行データ（構築時の実測値）と `store`（いまの値）のどちらが真かが毎行あいまいになる。**関数1本**だけ持つほうが説明できる |
| 降りた行を消さず、`●` を灰色にして残す（プロジェクト側と同じ「貼り替えるだけ」） | あちらの行は**目録**なので未ロードでも意味がある。こちらの行は**プールの実測値**で、降りた瞬間に何も指さない数字になる。要約ラベルの「ロード済み点数・実メモリ」とも矛盾する |
| 消さずに `setRowHidden` で隠す | 並べ替えると隠すフラグが行番号に取り残される（`docs/advance_search_plan.md` §3.1 と同じ罠）。`sortIndicatorChanged` で貼り直す仕掛けが要る一方、得られるものが無い |
| `QTimer.singleShot(0, ...)` で行の削除を次のイベントループへ回す | 実測では同期で消して問題なかった（§3.1）。回すと `unload_fn` の返り値を待てず、「降りたときだけ消す」が書けなくなる |
| アンロード前に確認ダイアログを出す | 行の右クリックアンロードもプロジェクト側 Advance のアンロードボタンも確認しない。`Unload All`（一度に全部・取り返しがつきにくい）だけが確認するのが現行の線引きで、1件ずつのアンロードはそこに入らない |
| 未保存の個体の行ではボタンを無効化して描く | `LoadedRow` は未保存フラグを持たない（`core/object_table.py` はプールの実測だけを畳む）。持たせるには `TreeStore` か dirty の辞書を追加で渡すことになる。押したら既存の警告が出る、で十分 |
| `隣接...` ボタンも一緒に置く | ロード済みの対象から隣接をロードする操作はプロジェクト側 Advance と行の右クリックに既にある。この表は「いまメモリにあるものを見る」ための表で、載っていない対象をロードする導線を増やす場所ではない |
| 行が0件になったらダイアログを自動で閉じる | 「全部降ろしたら勝手に閉じた」は驚きになる。要約ラベルが `0 件` になるので状況は読めるし、閉じるのはユーザーの操作でよい |
| `_freeze_row_height` をロード済み側にも入れる | 行数は**ロード済みプールの数**で頭打ちなので O(行数) は問題にならない。一方 `QHeaderView.Fixed` になって行境界のドラッグリサイズが死ぬ（`_keep_cell_widgets_positioned` がわざわざ `verticalHeader().sectionResized` に繋いでいる操作） |
| `_ActionDelegate` をロード済み側にコピーして1ボタン版を書く | hover/pressed・当たり判定・ツールチップ・配色の同期で約100行。`_NumItem` / `_TABLE_STYLE` を既に import で共有しているこのファイルで、そこだけ複製する理由が無い |

---

## 7. 意図的な妥協

- **未保存の個体は押しても降りない。** 見た目では区別できず、押して初めて警告が出る。
  プロジェクト側 Advance には `未保存` 列があるが、こちらには足さない（§6）
- **アンロードすると距離(m)列が全部消える。** 対象そのものを降ろしていなくても消える。
  「プールの構成が変わったら距離は捨てる」というアプリ全体の判断
  （`docs/c2c_panel_metric_plan.md` §1.1）に合わせたもので、
  降ろしてから測り直すぶんには何も失わない
- **C2Cを計算したあとにアンロードすると、右パネルの「距離」列も同時に消える。**
  `_after_load_change` → `_invalidate_c2c` の既存の挙動で、今回増やしたものではない
- **行を消しても、他の行の実測値（点数・ΔX/ΔY/ΔZ・X/Y）は開いた時点のまま。**
  アンロードは他のプールを変えないので実害は無い
- **`操作` 列の見出しをクリックすると ident 昇順で並ぶ**（`_IdentItem.__lt__`）。
  プロジェクト側と同じ挙動で、意味のある並びではないが害も無い

---

## 8. 手動確認

プロジェクトを開き、ソースと個体を数件ずつロードした状態で確かめる。

1. 「ロード済み」見出しの `Advance` を開くと、両タブの行の**右端**に
   アンロードボタンが1つ並ぶ。プロジェクト側 Advance の左ボタンと同じ絵・同じ大きさ
2. ボタンに hover すると背景が明るくなり、押している間はさらに暗くなる。
   マウスをテーブルの外へ出すと hover が消える
3. ボタンの上でツールチップが `アンロード` になる。**セルの余白**（ボタンの外）を
   クリックしたときは従来どおり行が選択され、ボタンの上では選択されない
4. Source タブのボタンを押す → busy が Advance テーブルの**上**に出る →
   その行が消える → タブ名が `Source (n-1)` になる → 要約ラベルの件数・点数・
   実メモリが減る → 背後の 3D ビューと右パネルからもその点群が消えている
5. **並べ替えたあと**（`点数` 見出しをクリックするなど）に押しても、
   押した行が消える（別の行が消えない）
6. **未保存の個体**（個体を新規作成した直後など）のボタンを押すと
   「未保存の変更があります」の警告が出て、**行は残る**。タブ名も要約も変わらない
7. `計算` でC2Cを出したあとにどれか1件アンロードすると、
   **両タブの距離(m)列が空に戻り**、状態ラベルも消え、対象コンボから
   降ろした対象が消える。閉じたあと右パネルの ⇅ から「距離」が選べなくなっている
8. アンロードを繰り返して残り1件にすると、C2C の `計算` ボタンとコンボが無効になり
   「比較する相手がありません」が出る
9. **両タブを空にしても落ちない。** 要約が `ソース 0 件 / 個体 0 件` になり、
   `閉じる` で普通に閉じられる
10. eye トグルが従来どおり効く。行を消したあとも、残った行の eye が**正しい行**に付いている
    （並べ替えてから消す → さらに並べ替える、で崩れない）
11. 列の境界・行の境界をドラッグしてリサイズできる（行の高さが固定になっていない）。
    ドラッグ中も eye が行からずれない
12. **プロジェクトパネル側の `Advance` がまったく変わっていない。**
    ロード/アンロード・隣接...の2ボタンの位置・大きさ・アイコン・ツールチップ・
    hover/pressed、押したあとの `●` と `未保存` の貼り替え、検索、並べ替えのすべて
13. 個体2000件規模のプロジェクトで、プロジェクト側 `Advance` を開く速さが
    変わっていない（`_action_icon` のキャッシュが効いている）

加えて `QT_QPA_PLATFORM=offscreen` で次を実測して報告する。

- `_ActionDelegate` の `sizeHint().width()` が、ボタン2つで **54**（現行と同値）、
  ボタン1つで **28** になること
- ロード済みテーブルの行の高さが `resizeRowsToContents()` のままで
  `_BTN_H + 6`（24）以上になること
- `_remove_row` を全行に対して繰り返し、`rowCount() == 0` にしても落ちないこと

---

## 9. 将来の余地（今回はやらない）

- **`未保存` 列をロード済みテーブルにも足す。** 押す前に降ろせないと分かるようにする。
  `LoadedRow` にフラグを足すか、dirty の辞書を `main.py` から渡す
- **複数行を選んでまとめてアンロードする。** 行選択は既に `SelectRows` なので、
  下部にボタンを1つ置けば載る。`Unload All` との関係を整理してから
- **`ロック` 列。** 右パネルにはあるがこの表には無い。eye と同じ形で足せる
- **`_ActionSpec` に `enabled` を足す。** 条件付きでボタンを灰色に描けるようにする。
  上の「未保存列」と同時にやるなら意味がある

---

## 10. 実装プロンプト

> 「ロード済み」グループ見出しの `Advance` から開くテーブル（`ui/loaded_table_dialog.py`）の
> 各行の右端に、アンロードボタンを1つ置いてください。置き方はプロジェクトパネルの
> Advance テーブル（`ui/advance_table_dialog.py` の `操作` 列）に倣い、そこの
> `_ActionDelegate` をボタン数可変に一般化して共有します。計画は
> `docs/loaded_advance_unload_button_plan.md` にあります。
>
> 1. `ui/advance_table_dialog.py` に `_ActionSpec`（`icon` / `tooltip` / `on_click` を持つ
>    frozen dataclass）とモジュール関数 `_action_icon(filename)` を足し、
>    `_ActionDelegate.__init__` を `(table, actions: list[_ActionSpec])` に変える（§4.1）。
>    `_button_rects` は `staticmethod` をやめてインスタンスメソッドにし、
>    `sizeHint` の幅を `_BTN_PAD*2 + _BTN_W*n + _BTN_GAP*(n-1)` にする
>    （**n=2 で現行の 54px と一致すること**）。`paint` / `editorEvent` / `helpEvent` の
>    「hit==0 なら…、else…」をすべて `self._actions[hit]` 経由にし、
>    `_clear_hover` を `clear_hover` に改名する（同ファイル内の呼び出し2箇所も直す）。
>    `AdvanceTableDialog._action_icons` とクラス変数 `_ICON_*` は削除する。
> 2. `AdvanceTableDialog` に `_make_action_delegate(table)` を足し、両タブの
>    `setItemDelegateForColumn` をそれに差し替える（§4.2）。
>    **プロジェクト側の見た目・挙動は1pxも変えないこと。**
>    `_on_load_clicked` / `_on_adjacent_clicked` / `_refresh_states` は無変更。
> 3. `ui/loaded_table_dialog.py` の `_COLUMNS` の末尾に `"操作"` を足し、
>    `_NAME_COL` / `_DIST_COL` / `_ACTION_COL` を `index()` で定義し直す。
>    ベタ書きの `1`（`_build_tab` と `_apply_c2c_results`）を `_NAME_COL` に置き換える（§4.3）。
> 4. コンストラクタに **省略不可の** `unload_fn`（`distance_fn` の直前）を足す。
>    `_build_tab` で 1 ボタンの `_ActionDelegate` を作って `_ACTION_COL` に設定し、
>    `self._delegates[kind]` に控え、各行に `_IdentItem(kind, r.ident, True)` を入れる。
>    `resizeRowsToContents()` はそのまま（`_freeze_row_height` にはしない）。
>    ローカル変数 `tabs` を `self._tabs` にし、タブ名は `_update_tab_labels()` で入れる（§4.3）。
> 5. `_on_unload_clicked` / `_remove_row` / `_update_tab_labels` / `_clear_c2c` /
>    `_rebuild_c2c_combo` を §4.4 のとおり足す。**`unload_fn` が `True` を返したときだけ
>    行を消すこと**（未保存の個体は降りない）。行は `Name` セルの `Qt.UserRole` から引き、
>    消したあとに `clear_hover()` を呼ぶこと。`_make_c2c_bar` の後半は
>    `_rebuild_c2c_combo()` に切り出して共有すること。
> 6. `main.py` に `_on_loaded_unload_requested(kind, ident) -> bool` を足し
>    （中身は `_on_object_load_requested(kind, ident, False)` と `is_*_loaded` の否定）、
>    `_on_loaded_advance_requested` の `LoadedTableDialog(...)` に渡す（§4.5）。
>    `exec_()` のあとの `if self._c2c_results is not None:` は**触らないこと**。
> 7. 3ファイル冒頭の docstring と関数一覧を §4.6 に従って更新する
>    （特に `ui/loaded_table_dialog.py` の「行の操作は表示/非表示（eye）のみ」と
>    「`store` を持たない」の説明）。`CLAUDE.md`、`docs/loaded_advance_table_plan.md`（末尾に追記節）、
>    `docs/advance_open_speed_plan.md`（末尾に追記節）、`docs/unload_plan.md`（1行）も
>    §4.7 の表に従って更新する。`README.md` は触らないこと。
> 8. テストは追加しない（§4.8）。`pytest tests/ -q` が従来どおり通ることを確認し、
>    さらに `QT_QPA_PLATFORM=offscreen` で §8 末尾の3点を実測して報告すること。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加・削除・改名した
> メソッドを必ず反映すること。コミットはしないこと。
