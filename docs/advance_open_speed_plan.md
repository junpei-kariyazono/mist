# Advance テーブルを開くときの遅延をなくす

プロジェクトパネル見出しの `Advance` を押してからテーブルが出るまでの待ちを消すための計画。
原因は目録の読み込みでもディスクI/Oでもなく、**行数ぶんの実ウィジェット生成**である
（§1 で特定、§2 で実測）。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）にも `TreeStore` にも `core/object_table.py` にも
  触らない。** 変えるのは「同じ行データをどう画面に載せるか」だけで、行の中身は 1 つも変わらない
- **列・並べ替え・検索（`docs/advance_search_plan.md`）・ロード/隣接の実処理は変えない。**
  見た目も操作も今のままで、作り方だけを変える
- **`ui/loaded_table_dialog.py` は今回触らない**（同じ構図の問題を抱えているが、
  あちらは「いまメモリにあるもの」だけなので行数が桁違いに少ない。§8）

---

## 1. 結論（原因）

`AdvanceTableDialog.__init__` は `exec_()` の前に **Source タブと Tree タブを両方とも
最後まで組み立てる**。その中で支配的なのは `_make_action_cell` である。

```python
cell = self._make_action_cell("tree", r.tree_id, loaded)
table.setCellWidget(row, 12, cell)
```

`_make_action_cell` は 1 行につき

| 生成物 | 個数/行 |
|---|---|
| `QWidget`（セルの器） | 1 |
| `QHBoxLayout` | 1 |
| `QPushButton`（ロード/アンロード・隣接…） | 2 |

を作る。**1 行あたり本物の子ウィジェット 3 個**である。個体 2000 件なら Tree タブだけで
**6000 個**のウィジェットが、ダイアログが表示される前に作られる。

さらに悪いことに、`main.py` の `_setup_ui` がメインウィンドウに

```python
QPushButton { background-color: #2d2d2d; border: 1px solid #555; padding: 4px 8px;
              border-radius: 3px; color: #ddd; }
QPushButton:hover  { ... }
QPushButton:pressed{ ... }
```

というアプリ全体のスタイルシートを張っている。`AdvanceTableDialog` は `MistApp` を親に持つ
子オブジェクトなのでこの規則が降りてきており、**4000 個の `QPushButton` 1 つ 1 つに対して
`QStyleSheetStyle` がセレクタを解決する**。実測で、このスタイルシートがある状態と無い状態で
セルウィジェット生成のコストは約 1.5 倍違う（§2.2）。

副次的な原因が 2 つある。

- **`resizeRowsToContents()`** は全行 × 全列の `sizeHint` を取るので行数に比例する
- **`resizeColumnsToContents()`** は既定で先頭 1000 行を走査する
  （`QHeaderView.resizeContentsPrecision` の既定値が 1000）

この 3 つで、Tree タブと Source タブの構築時間のほぼ全部が説明できる。
`build_source_rows` / `build_tree_rows`（`core/object_table.py`）は目録の dict を 1 周する
だけの純 Python で、`.npy` は開かない。`is_source_loaded` / `is_tree_loaded` /
`is_tree_dirty` も `in dict` 1 回である（`core/tree_store.py` L576-583）。
**ここは原因ではない。**

---

## 2. 実測

### 2.1 計測条件

`QT_QPA_PLATFORM=offscreen` の PyQt5 / Qt 5.15 上で、`_build_tree_tab` の構築手順を
そのまま再現したもの。`main.py` と同じアプリ全体スタイルシートを当て、Source タブ
（Tree の 1/40 件）と Tree タブの両方を組み、`show()` して最初の 1 フレームまでを測った。

**この数字は Linux のオフスクリーン実行なので、実機の Windows・実画面ではこれより遅くなる
（ウィジェットの生成には OS 側の下回りが絡む）。相対比較として読むこと。**
実機の絶対値は §9 の手順で測り直す。

### 2.2 段階別の内訳（Tree タブ単体、アプリSS無し）

| 行数 | アイテム生成 | **セルウィジェット** | resizeCols | resizeRows | ソート有効化 | 合計 |
|---|---|---|---|---|---|---|
| 500 | 31 ms | **97 ms** | 35 ms | 37 ms | 4 ms | 207 ms |
| 1000 | 61 ms | **192 ms** | 75 ms | 86 ms | 7 ms | 427 ms |
| 2000 | 135 ms | **408 ms** | 83 ms | 166 ms | 16 ms | 817 ms |
| 3000 | 264 ms | **635 ms** | 71 ms | 240 ms | 26 ms | 1243 ms |

切り分け（1000 行）:

| 条件 | 合計 |
|---|---|
| 現行のまま | 427 ms |
| セルウィジェットを作らない | 244 ms |
| `resize*ToContents` を呼ばない | 273 ms |
| **両方やめる** | **75 ms** |

### 2.3 ダイアログ全体（アプリ全体スタイルシート有り・両タブ・`show()` まで）

| 個体数 | 現行 | デリゲート化＋走査制限＋行高固定 | 短縮率 |
|---|---|---|---|
| 500 | 430 ms | 90 ms | **4.8×** |
| 1000 | 774 ms | 137 ms | **5.7×** |
| 2000 | **1501 ms** | **187 ms** | **8.0×** |
| 3000 | 2262 ms | 278 ms | 8.1× |

個体 2000 件で **1.5 秒 → 0.19 秒**。「ちょっと遅延してから開く」の正体はこの 1.5 秒である。

### 2.4 見た目は変わらない

デリゲート描画版と現行の実ウィジェット版を同条件でレンダリングして比較した
（`scratchpad/delegate.png` / `widget.png`）。ボタンの枠・角丸・背景色・アイコン位置は
見分けが付かない。スタイルシートの値（`#2d2d2d` / `#555` / 角丸 3px / hover `#3a3a3a` /
pressed `#444`）をデリゲート側に写すため（§5.1）。

---

## 3. 決定事項

| 項目 | 決定 |
|---|---|
| 主たる対策 | **操作列の 2 ボタンを `QStyledItemDelegate` の描画に置き換える**。`setCellWidget` をやめ、実ウィジェットを 1 つも作らない |
| ボタンの見た目 | **今と同じ**。`main.py` のスタイルシートの値をデリゲート内の定数に写して自前で描く（§5.1） |
| hover / pressed | **持つ**。デリゲートが自前で塗り分ける（`setMouseTracking(True)` ＋ viewport の `Leave` を拾う、§5.2） |
| ツールチップ | **持つ**。`helpEvent` でボタンごとに出す（`ロード` / `アンロード` / `隣接ソース・個体も含めてロード...`） |
| クリックで行が選択されるか | **されない**（今の `QPushButton` と同じ）。`MouseButtonPress` を `editorEvent` で握り潰す（§5.3 で実測確認済み） |
| ID の持ち方 | 操作列のアイテムに `(kind, ident)` を `_IDENT_ROLE` で持たせる。**並べ替えでアイテムごと動く**ので、行番号に依存しない（現行のクロージャ束縛と同じ保証） |
| 操作列の並べ替え | **`ident` 昇順**にする（`_IdentItem.__lt__`）。見出しをクリックすれば目録順＝ID順に戻せる。現行はセルウィジェットのみでアイテムが無く、押しても何も起きなかった |
| 行高 | `resizeRowsToContents()` をやめ、**先頭 1 行を測った高さで全行固定**する（`QHeaderView.Fixed` ＋ `setDefaultSectionSize`、§6.4） |
| 列幅 | `resizeColumnsToContents()` は残すが、`setResizeContentsPrecision(50)` で**走査を先頭 50 行に絞る**（§7 の妥協） |
| `_keep_cell_widgets_positioned` | **操作列からは外す**。実ウィジェットが無くなるので不要。ヘッダーのドラッグ中に毎回 O(N) で回っていたループも消える |
| ローディング表示 | **出す**。`main.py._on_advance_requested` で `_show_busy("集計中...")` を被せる。`_on_loaded_advance_requested` と同じ作法（§6.5） |
| タブの遅延構築 | **やらない**（§7 で却下）。デリゲート化で十分速く、分岐を増やす見返りが無い |
| `ui/loaded_table_dialog.py` | **今回触らない**（§8） |
| 検索（`docs/advance_search_plan.md`） | **1 行も変えない**。`_apply_filter` は `Name` 列しか見ないので影響しない |

---

## 4. 現状の構造（コードで確認した事実）

### 4.1 構築の流れ

`main.py._on_advance_requested`（L1043）:

```python
dlg = AdvanceTableDialog(self, self.store)   # ← ここで全部組み終わる
dlg.sig_load_requested.connect(self._on_object_load_requested)
dlg.sig_adjacent_load_requested.connect(self._on_adjacent_load_requested)
dlg.exec_()
```

`AdvanceTableDialog.__init__`（L134-177）は `_build_source_tab()` と `_build_tree_tab()` を
**両方**呼んでから `_tabs.addTab`、`resize(1000, 600)`、`_search_edit.setFocus()` と進む。
**ロードも I/O も無い。時間は全部この 2 つのタブ構築の中にある。**

なお `_on_loaded_advance_requested`（L1062）は**既に `_show_busy("集計中...")` を出している**。
こちらだけ出ていないのは、計画当時（`docs/advance_table_plan.md` §3.5）に
「1000 行 × 8 列の構築が 17 ms」と実測して「一括構築で足りる」と判断したためである。
**その実測はセルウィジェットも `resize*ToContents` も含んでいなかった**（アイテムを
並べるだけの時間だった）。§2.2 の「アイテム生成」列がそれに対応し、確かに 60 ms 程度で
収まっている。見積もりが外れたのはそこではなく、その外側である。

### 4.2 操作列に関わっている場所

| 場所 | 内容 |
|---|---|
| `_make_action_cell`（L322-350） | `QWidget` + `QHBoxLayout` + `QPushButton` × 2 を作る。`cell.btn_load` を属性で外に出している |
| `_build_source_tab` L210-212 | `setCellWidget(row, 11, cell)` ＋ `self._source_action_cells[sid] = cell` |
| `_build_tree_tab` L259-261 | `setCellWidget(row, 12, cell)` ＋ `self._tree_action_cells[tid] = cell` |
| `_refresh_states` L378-380 / L387-389 | `self._*_action_cells[ident].btn_load.setIcon(...)` でアイコンを貼り替える |
| `_build_*_tab` 末尾 | `_keep_cell_widgets_positioned(table, 11 / 12)` |
| `_action_icons`（L312-320） | `QIcon` 3 つをクラス変数にキャッシュ。**これは残す**（デリゲートが使う） |

`_source_action_cells` / `_tree_action_cells` の用途は `_refresh_states` の 1 箇所だけで、
「ident → 表示を更新する対象」という役割しか持っていない。**アイテムに置き換えても
役割は変わらない。**

### 4.3 `_keep_cell_widgets_positioned` は操作列専用ではない

`ui/widgets.py` L211-232。`ui/loaded_table_dialog.py` の eye セルでも使っているので、
**関数そのものは残す**。`advance_table_dialog.py` からの呼び出し 2 本と import だけを外す。

### 4.4 検索は `Name` 列しか見ていない

`_apply_filter`（L283-298）は `_SOURCE_NAME_COL` / `_TREE_NAME_COL` のアイテムしか読まない。
操作列の作り方を変えても影響しない。`_update_tab_labels` も `isRowHidden` を数えるだけ。

---

## 5. 危ないところ（実装前に押さえる）

### 5.1 スタイルシートはデリゲートの描画には効かない

`QPushButton` をやめるということは、`main.py` のスタイルシートの
`QPushButton { ... }` 規則が**もう適用されない**ということである。デリゲートの `paint` は
自分で塗らなければ何も出ない。

対策：スタイルシートと同じ値をモジュール定数に写し、`drawRoundedRect` で同じ見た目を描く。
**定数のところに「`main.py` の `_setup_ui` のスタイルシートから写した値である・
片方を変えたらもう片方も変える」とコメントを残すこと。** 値が 2 箇所になるのは承知の上の
妥協である（§7 で「`QStyle` 経由で描く」案を却下した理由と合わせて読むこと）。

### 5.2 hover を消す経路が要る

`editorEvent` の `MouseMove` は**セルの上にいる間しか来ない**。マウスがテーブルの外へ
抜けたときや、別ウィンドウが前に出たときにハイライトが焼き付いたまま残る。

対策：デリゲートを viewport のイベントフィルタにし、`QEvent.Leave` と
`QEvent.WindowDeactivate` で hover と pressed を落とす。実測で viewport の `Leave` が
イベントフィルタに届くことは確認済み。

```python
table.setMouseTracking(True)                 # MouseMove をボタン非押下でも受け取る
table.viewport().installEventFilter(self)
```

また、並べ替え・絞り込みで行番号と中身の対応が入れ替わるので、
`sortIndicatorChanged` でも hover を落とす（既に `_apply_filter` を繋いでいる信号に
相乗りさせず、デリゲート側で独立に繋ぐ）。

### 5.3 `MouseButtonPress` を握り潰さないと行が選択される

今は `QPushButton` がクリックを消費するので、ボタンを押しても行選択は動かない。
デリゲートにすると、何もしなければ `QAbstractItemView` が行を選択してしまう。

実測で確認した挙動（offscreen, Qt 5.15）:

| `editorEvent` が `MouseButtonPress` に返す値 | クリック後の選択行 |
|---|---|
| `False` | `[2]`（選択される） |
| `True` | `[]`（選択されない） |

対策：ボタンの矩形内での `MouseButtonPress` は `True` を返して握り潰す。
矩形の外（セルの余白）は `False` のまま通し、従来どおり行選択が効くようにする。

なお `editorEvent` は **`setEditTriggers(NoEditTriggers)` でも呼ばれる**ことを実測で確認した
（`NoEditTriggers` / `AllEditTriggers` / `SelectedClicked` のいずれでも Press と Release が届く）。
このテーブルは `NoEditTriggers` なので、そこは心配しなくてよい。

### 5.4 `_on_load_clicked` の中で入れ子のイベントループが回る

`_on_load_clicked` は `sig_load_requested.emit(...)` → `main.py._on_source_load_requested`
→ `_show_busy` ＋ `QApplication.processEvents()` と進む。つまり
**`editorEvent` から戻る前に別のイベントループが回り、その間にこのテーブルも再描画される**。

対策：
- `(kind, ident)` は**コールバックを呼ぶ前に** `index.data(_IDENT_ROLE)` から取り出しておく
  （呼んだあとの `index` を信用しない）
- `self._pressed = None` も**コールバックを呼ぶ前に**落とす。そうしないと、入れ子の
  ループ中に「押されっぱなし」の見た目で再描画される

### 5.5 `option.rect` はビューポート座標で、`event.pos()` と同じ系である

`editorEvent` に渡る `option.rect` は `visualRect(index)` と一致する（実測確認済み）。
`event.pos()` も viewport 座標なので、`rect.contains(event.pos())` で素直に当たり判定できる。
**スクロールしていても、列が画面外に出ていても、両方が同じようにずれるので成立する。**

### 5.6 `resizeRowsToContents` を外すと行高が変わりうる

固定値をハードコードすると、フォント設定や DPI が違う環境で文字が切れる。

対策：`table.sizeHintForRow(0)` で**実際に 1 行だけ測ってから**その値を全行に適用する
（`sizeHintForRow` は 1 行ぶんなので行数に比例しない）。行が 0 件のときは
`defaultSectionSize()` をそのまま使う。デリゲートの `sizeHint` が返す高さ
（`_BTN_H + 6`）を下回らないよう `max` を取る。

### 5.7 操作列にアイテムを置くと、その列でも並べ替えられるようになる

現行は操作列にアイテムが無いので、見出しをクリックしても何も起きない（実質無効）。
アイテムを置くと `QTableWidgetItem` の既定の文字列比較が働き、**全部空文字列なので
順序が不定になる**（Qt の sort は安定ではない）。

対策：`_IdentItem.__lt__` で `ident` を比較する。`Source`/`Tree` タブとも ID 昇順＝
目録の順に戻る動作になり、むしろ使える。**「無効にする」ではなく「意味を与える」で
解決すること**（QTableWidget には列単位で並べ替えを無効化する API が無い）。

### 5.8 `_refresh_states` はアイテムを更新したあと再描画を要求する

アイテムの `setData` はモデルの `dataChanged` を出すので、本来は自動で再描画される。
ただし `_refresh_states` は `dict` を回してまとめて更新するので、末尾で
`viewport().update()` を 1 回呼んで確実にしておく（コストは可視行ぶんだけ）。

---

## 6. 実装

### 6.1 `ui/advance_table_dialog.py` — 定数とロール

import を差し替える：

```python
from PyQt5.QtCore import QEvent, QRect, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen
from PyQt5.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget,
    QToolTip, QVBoxLayout, QWidget,
)
```

- `QPushButton` は**使わなくなる**（import から落とす）
- `from ui.widgets import _keep_cell_widgets_positioned, _load_svg_icon` は
  `_load_svg_icon` だけにする

列定数の隣に足す：

```python
_SOURCE_ACTION_COL = _SOURCE_COLUMNS.index("操作")   # 11
_TREE_ACTION_COL = _TREE_COLUMNS.index("操作")       # 12

# 操作列のアイテムが持つ値。_RAW_NAME_ROLE（=UserRole+1、検索用の名前）と衝突させない。
_IDENT_ROLE = Qt.UserRole + 2    # (kind, ident)。並べ替えでアイテムごと動く（§5.7）
_LOADED_ROLE = Qt.UserRole + 3   # bool。ロード/アンロードのアイコンを選ぶ

# ボタン1つぶんの寸法。現行の _make_action_cell（setFixedWidth(24)/setFixedHeight(18)、
# レイアウトの contentsMargins(2,0,2,0) / spacing(2)）と同じ値にしてある。
_BTN_W, _BTN_H, _BTN_GAP, _BTN_PAD = 24, 18, 2, 2

# ボタンの配色。main.py の _setup_ui が張るアプリ全体スタイルシートの QPushButton 規則から
# 写した値である（デリゲートの描画にはスタイルシートが効かないため、§5.1）。
# 片方を変えたらもう片方も変えること。
_BTN_BG = "#2d2d2d"
_BTN_BG_HOVER = "#3a3a3a"
_BTN_BG_PRESSED = "#444"
_BTN_BORDER = "#555"
_BTN_RADIUS = 3

# 列幅を決めるときに走査する行数。既定は 1000 行で、行数に比例して重くなる（§2.2）。
_RESIZE_SAMPLE_ROWS = 50
```

### 6.2 `_IdentItem`

`_NumItem` の隣に足す：

```python
class _IdentItem(QTableWidgetItem):
    """操作列のセル。表示は空で、(kind, ident) とロード状態だけを持つ。

    実ウィジェットを置かない代わりに、行に紐づく識別子をここに持たせる
    （並べ替えでアイテムごと動くので、行番号に依存しない。§5.7）。
    見出しクリックでの並べ替えは ident 昇順＝目録の順に戻す動きになる。
    """

    def __init__(self, kind: str, ident: int, loaded: bool):
        super().__init__("")
        self.setData(_IDENT_ROLE, (kind, ident))
        self.setData(_LOADED_ROLE, loaded)

    def __lt__(self, other):
        if isinstance(other, _IdentItem):
            return self.data(_IDENT_ROLE)[1] < other.data(_IDENT_ROLE)[1]
        return super().__lt__(other)
```

### 6.3 `_ActionDelegate`

`_IdentItem` の下、`AdvanceTableDialog` の上に置く：

```python
class _ActionDelegate(QStyledItemDelegate):
    """操作列の2ボタンを「描画」で済ませるデリゲート。

    行数ぶんの QPushButton を作ると、個体2000件で本物の子ウィジェットが6000個になり、
    さらに main.py のアプリ全体スタイルシートの QPushButton 規則がその1つ1つに
    解決される。実測でダイアログ構築の8割がここだった（docs/advance_open_speed_plan.md §2）。
    描画なら可視行ぶんしか走らないので、行数に比例しない。

    見た目・当たり判定・ツールチップ・hover/pressed は自前で持つ。スタイルシートは
    デリゲートの描画には効かないため、配色は _BTN_* 定数に写してある（§5.1）。
    """

    def __init__(self, table: QTableWidget, on_load, on_adjacent):
        super().__init__(table)
        self._table = table
        self._on_load = on_load
        self._on_adjacent = on_adjacent
        self._hover: tuple[int, int] | None = None    # (row, 0=ロード / 1=隣接)
        self._pressed: tuple[int, int] | None = None
        table.setMouseTracking(True)              # ボタン非押下の MouseMove を受け取る
        table.viewport().installEventFilter(self)  # Leave で hover を落とす（§5.2）
        table.horizontalHeader().sortIndicatorChanged.connect(
            lambda *_: self._clear_hover())        # 並べ替えで行番号の意味が変わる

    # ── 幾何 ──────────────────────────────

    @staticmethod
    def _button_rects(rect: QRect) -> tuple[QRect, QRect]:
        """セルの矩形から、2つのボタンの矩形を作る（左=ロード、右=隣接）。"""
        y = rect.y() + (rect.height() - _BTN_H) // 2
        x = rect.x() + _BTN_PAD
        return (QRect(x, y, _BTN_W, _BTN_H),
                QRect(x + _BTN_W + _BTN_GAP, y, _BTN_W, _BTN_H))

    def _hit(self, rect: QRect, pos) -> int | None:
        """pos がどちらのボタンの上か。どちらでもなければ None。"""
        for i, r in enumerate(self._button_rects(rect)):
            if r.contains(pos):
                return i
        return None

    def sizeHint(self, option, index):
        return QSize(_BTN_PAD * 2 + _BTN_W * 2 + _BTN_GAP, _BTN_H + 6)

    # ── 描画 ──────────────────────────────

    def paint(self, painter: QPainter, option, index):
        super().paint(painter, option, index)   # 背景・選択色・グリッドは既定のまま
        icon_load, icon_unload, icon_adjacent = AdvanceTableDialog._action_icons()
        icons = (icon_unload if index.data(_LOADED_ROLE) else icon_load, icon_adjacent)

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        for i, rect in enumerate(self._button_rects(option.rect)):
            key = (index.row(), i)
            bg = (_BTN_BG_PRESSED if self._pressed == key
                  else _BTN_BG_HOVER if self._hover == key
                  else _BTN_BG)
            painter.setPen(QPen(QColor(_BTN_BORDER)))
            painter.setBrush(QColor(bg))
            painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), _BTN_RADIUS, _BTN_RADIUS)
            icons[i].paint(painter, rect.adjusted(5, 2, -5, -2))
        painter.restore()

    # ── 入力 ──────────────────────────────

    def _clear_hover(self):
        if self._hover is not None or self._pressed is not None:
            self._hover = self._pressed = None
            self._table.viewport().update()

    def eventFilter(self, obj, event):
        """テーブルの外へ抜けたときに hover を焼き付かせない（§5.2）。"""
        if event.type() in (QEvent.Leave, QEvent.WindowDeactivate):
            self._clear_hover()
        return False

    def editorEvent(self, event, model, option, index):
        etype = event.type()

        if etype == QEvent.MouseMove:
            hit = self._hit(option.rect, event.pos())
            key = None if hit is None else (index.row(), hit)
            if key != self._hover:
                self._hover = key
                self._table.viewport().update()
            return False

        if etype == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            hit = self._hit(option.rect, event.pos())
            if hit is None:
                return False            # セルの余白は従来どおり行選択に通す
            self._pressed = (index.row(), hit)
            self._table.viewport().update()
            return True                 # ボタンの上は握り潰す＝行を選択しない（§5.3）

        if etype == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            pressed, self._pressed = self._pressed, None
            self._table.viewport().update()
            hit = self._hit(option.rect, event.pos())
            if hit is None or pressed != (index.row(), hit):
                return False            # 押した所と離した所が違う＝取り消し
            kind, ident = index.data(_IDENT_ROLE)   # 呼ぶ前に取り出す（§5.4）
            if hit == 0:
                self._on_load(kind, ident)
            else:
                self._on_adjacent(kind, ident)
            return True

        return False

    def helpEvent(self, event, view, option, index):
        """ボタンごとのツールチップ。セル単位の ToolTipRole では左右を出し分けられない。"""
        if event.type() == QEvent.ToolTip:
            hit = self._hit(option.rect, event.pos())
            if hit is None:
                QToolTip.hideText()
            elif hit == 0:
                QToolTip.showText(
                    event.globalPos(),
                    "アンロード" if index.data(_LOADED_ROLE) else "ロード", view)
            else:
                QToolTip.showText(
                    event.globalPos(), "隣接ソース・個体も含めてロード...", view)
            return True
        return super().helpEvent(event, view, option, index)
```

### 6.4 行高を固定するヘルパー

モジュール末尾（`_NumItem` の近く）に置く：

```python
def _freeze_row_height(table: QTableWidget) -> None:
    """全行を「先頭1行を測った高さ」で固定する。

    resizeRowsToContents() は全行×全列の sizeHint を取るので行数に比例する
    （個体3000件で約240ms、§2.2）。この表の行はどれも1行テキストで高さが揃っているので、
    1行だけ実測して既定の行高にすれば見た目は変わらない。値をハードコードしないのは
    フォント設定やDPIで変わるため（§5.6）。
    """
    header = table.verticalHeader()
    height = (table.sizeHintForRow(0) if table.rowCount()
              else header.defaultSectionSize())
    header.setSectionResizeMode(QHeaderView.Fixed)
    header.setDefaultSectionSize(max(height, _BTN_H + 6))
```

### 6.5 `_build_source_tab` / `_build_tree_tab` の差し替え

**テーブルを作った直後**（行を入れる前）に足す：

```python
table.setStyleSheet(_TABLE_STYLE)
table.horizontalHeader().setResizeContentsPrecision(_RESIZE_SAMPLE_ROWS)  # §3
table.setItemDelegateForColumn(
    _SOURCE_ACTION_COL,                       # Tree 側は _TREE_ACTION_COL
    _ActionDelegate(table, self._on_load_clicked, self._on_adjacent_clicked))
```

**行を入れるループの中**、`_make_action_cell` の 3 行を差し替える：

```python
# Source
action = _IdentItem("source", r.source_id, loaded)
table.setItem(row, _SOURCE_ACTION_COL, action)
self._source_action_items[r.source_id] = action

# Tree
action = _IdentItem("tree", r.tree_id, loaded)
table.setItem(row, _TREE_ACTION_COL, action)
self._tree_action_items[r.tree_id] = action
```

**ループのあと**：

```python
table.resizeColumnsToContents()
_freeze_row_height(table)                 # resizeRowsToContents() の代わり（§6.4）
table.horizontalHeader().setStretchLastSection(False)
table.setSortingEnabled(True)
return table                              # _keep_cell_widgets_positioned は呼ばない
```

`__init__` のフィールド名も変える：

```python
self._source_action_items: dict[int, _IdentItem] = {}
self._tree_action_items: dict[int, _IdentItem] = {}
```

`_make_action_cell` は**削除する**。`_action_icons` は残す（デリゲートが呼ぶ）。

### 6.6 `_refresh_states`

アイコンの貼り替えを、アイテムのデータ更新に置き換える：

```python
def _refresh_states(self):
    """ロード状態の列・未保存の列・操作列の状態だけを現在のstoreに合わせる。
    目録は変わらないので行の作り直し・並べ替え・スクロール位置の復元は要らない。
    検索の絞り込みも呼ばない — 名前は変わらないので絞り込み結果も変わらない
    （docs/advance_search_plan.md §4.4）。
    操作列はアイテムの _LOADED_ROLE を書き替えるだけで、デリゲートが次の描画で
    アイコンを選び直す（docs/advance_open_speed_plan.md §5.8）。"""
    for sid, dot in self._source_dot_items.items():
        loaded = self._store.is_source_loaded(sid)
        dot._value = 1 if loaded else 0
        dot.setForeground(_LOADED_COLOR if loaded else _UNLOADED_COLOR)
        dot.setToolTip("ロード済み" if loaded else "未ロード")
        self._source_action_items[sid].setData(_LOADED_ROLE, loaded)

    for tid, dot in self._tree_dot_items.items():
        loaded = self._store.is_tree_loaded(tid)
        dot._value = 1 if loaded else 0
        dot.setForeground(_LOADED_COLOR if loaded else _UNLOADED_COLOR)
        dot.setToolTip("ロード済み" if loaded else "未ロード")
        self._tree_action_items[tid].setData(_LOADED_ROLE, loaded)

        dirty = self._store.is_tree_dirty(tid)
        dirty_item = self._tree_dirty_items[tid]
        dirty_item.setText("●" if dirty else "")
        dirty_item._value = 1 if dirty else 0
        dirty_item.setToolTip("未保存の変更があるためアンロードできません" if dirty else "")

    self._source_table.viewport().update()
    self._tree_table.viewport().update()
    self._update_summary()
```

### 6.7 `main.py._on_advance_requested` にローディングを被せる

```python
    def _on_advance_requested(self):
        """プロジェクトパネル見出しの「Advance」から呼ばれる
        （docs/advance_table_plan.md §4.5）。

        ダイアログはロードを自分では行わず、シグナルで既存のハンドラへ委ねる。
        直結なので `emit()` が戻った時点でロードと `_after_load_change` は終わっている。

        目録が大きいとテーブルの構築に時間が要る（個体2000件で実測
        docs/advance_open_speed_plan.md §2.3）。`_on_loaded_advance_requested` と同じく
        組み終えるまで busy を被せ、押してから何も起きない時間を作らない。
        """
        busy = self._show_busy("集計中...")
        try:
            dlg = AdvanceTableDialog(self, self.store)
        finally:
            busy.close()
        dlg.sig_load_requested.connect(self._on_object_load_requested)
        dlg.sig_adjacent_load_requested.connect(self._on_adjacent_load_requested)
        dlg.exec_()
```

`_show_busy` は `_dialog_parent()`（このときはモーダルが出ていないのでメインウィンドウ）を
親にし、`show()` ＋ `processEvents()` まで済ませてから返るので、そのまま使える。

### 6.8 docstring と文書

- `ui/advance_table_dialog.py` のモジュール docstring
  - 「操作列のボタンは実ウィジェット（`setCellWidget`）なので〜
    `_keep_cell_widgets_positioned` で回避している」の段落（L18-22）は**事実でなくなる**ので
    削除し、代わりに「操作列は `_ActionDelegate` が描画する。実ウィジェットを作らないので
    行数に比例しない（`docs/advance_open_speed_plan.md`）。配色は `main.py` のスタイルシート
    から写してある」という段落を置く
  - `関数一覧` から `_make_action_cell` を削り、`_IdentItem` / `_ActionDelegate` /
    `_freeze_row_height` を足す
- `main.py` の `関数一覧` の `_on_advance_requested` の行に「（busy を被せる）」を足す
- `CLAUDE.md`
  - `advance_table_dialog.py` の段落から「操作列は `setCellWidget` の実ウィジェット」の
    記述を落とし、デリゲート描画である旨・`_IDENT_ROLE`/`_LOADED_ROLE` の役割・
    操作列の見出しクリックが ID 順の並べ替えになること・行高固定と
    `setResizeContentsPrecision(50)` を追記する
  - `ui/widgets.py` の `_keep_cell_widgets_positioned` の説明に
    「いまの利用者は `loaded_table_dialog.py` の eye 列だけ」と書き足す
- `docs/advance_table_plan.md` §3.5（行数と構築時間）に
  「この実測はセルウィジェットと `resize*ToContents` を含んでいない。
  実際の構築時間は `docs/advance_open_speed_plan.md` §2 を見ること」と 1 行追記する

---

## 7. 却下した案

| 案 | 却下の理由 |
|---|---|
| ローディングダイアログだけ出して構造は変えない | 一番安いが、個体2000件の1.5秒はそのまま残る。開くたびに1.5秒待つのは「直った」とは言えない。**busy は入れるが、それだけにはしない** |
| 可視行だけ `setCellWidget` し、スクロールで作り足す | `QTableWidget` には可視範囲の変更を通知する素直なフックが無く、スクロール・並べ替え・`setRowHidden` の 3 経路すべてで作り直しの面倒を見ることになる。デリゲートなら Qt が可視行ぶんしか `paint` を呼ばないので、同じ効果がタダで手に入る |
| `QTableWidget` を `QTableView` + `QAbstractTableModel` に置き換える | `docs/advance_table_plan.md` §5 と `docs/advance_search_plan.md` §5 で 2 度「モデル層を足すのは早すぎる」と判断している。今回の遅さはモデルの有無ではなくウィジェットの数が原因なので、モデル化しても `setCellWidget` を続ければ同じだけ遅い。**原因に対して過剰** |
| `QStyle.drawControl(CE_PushButton)` でボタンを描く | 見た目をスタイルシートと一致させるのが目的だが、`QApplication.style()` はスタイルシート適用時に `QStyleSheetStyle` になり、`QPushButton` ではないウィジェット（テーブル）を渡すと `QPushButton` の規則は解決されない。結局いまの配色にはならない。**手で塗る方が確実で、コードも短い**（配色の二重管理は §5.1 の妥協として受け入れる） |
| ボタンをやめて行の右クリックメニューにする | 一番速いが、右パネルの行と同じ操作に戻るだけで Advance テーブルの価値（一覧しながら直接押せる）が落ちる。`docs/advance_table_plan.md` §1 の決定を覆すことになる |
| Tree タブを初回の切り替えまで作らない（遅延構築） | デリゲート化後は 2000 件で 187ms しか掛かっておらず、`_apply_filter` / `_update_tab_labels` / `_refresh_states` の 3 箇所に「まだ作られていない」分岐が増える見返りが無い。**行数がさらに一桁増えたら再考する**（§10） |
| `resizeColumnsToContents()` そのものをやめて固定幅にする | 列幅が中身と合わなくなり、点数やメモリが切れて読めない。走査行数を絞るだけで §2.2 のとおり十分安くなる |
| ダイアログをモードレスにして裏で組む | `exec_()` を前提にした `main.py` 側のロードハンドラ（直結＝同期）と `_refresh_states` の設計が全部ひっくり返る。`docs/advance_table_plan.md` §1 の「モーダル」決定を覆す話で、遅延の解決とは別の議題 |
| 別スレッドで組む | `QWidget` / `QTableWidgetItem` はメインスレッド以外で触れない。行データ（`build_*_rows`）はスレッドに出せるが、そこは §1 のとおり原因ではない |

---

## 8. 意図的な妥協

- **配色の値が 2 箇所になる**（`main.py` のスタイルシートと `_BTN_*` 定数）。
  定数側にコメントで結び付ける（§5.1）
- **列幅は先頭 50 行しか見ない。** 51 行目以降にだけ極端に長い名前があると、その列が
  少し狭く出る。列境界のドラッグで広げられるし、名前は検索欄で引ける（`advance_search_plan.md`）
- **行高は先頭 1 行に合わせる。** 全行が 1 行テキストなので実質差は出ないが、
  将来セルに改行を入れたら見直しが要る
- **操作列の見出しクリックが ID 順の並べ替えになる。** 現行は「何も起きない」だった。
  無効化する API が無いので、無害で意味のある動きを与えた（§5.7）
- **ボタンのフォーカス・キーボード操作は持たない。** 現行の `QPushButton` も
  `setFocusPolicy(Qt.NoFocus)` で Tab 移動から外してあるので、失うものは無い
- **`ui/loaded_table_dialog.py` は遅いままにする。** eye セルが実ウィジェットで同じ構図だが、
  あちらは「いまメモリにあるもの」だけなので現実的な行数が二桁少ない。同じ手が要ると
  分かったときに、このデリゲートを `ui/widgets.py` へ引き上げる（§10）
- **ローディングは「集計中...」の不定プログレスのみ。** 何%まで進んだかは出さない
  （`_on_loaded_advance_requested` と揃える）

---

## 9. 実機で所要時間を測り直す手順

§2 の数字は Linux のオフスクリーン実行である。実機（Windows・実画面・実データ）で
before / after を取ること。

`ui/advance_table_dialog.py` の `__init__` に**一時的に**次を入れる（計測後に必ず戻す）：

```python
import os, time
_T = os.environ.get("MIST_PROFILE_ADVANCE")

...
        t0 = time.perf_counter()
        self._source_rows = build_source_rows(store.meta)
        self._tree_rows = build_tree_rows(store.meta)
        t1 = time.perf_counter()
        self._source_table = self._build_source_tab()
        t2 = time.perf_counter()
        self._tree_table = self._build_tree_tab()
        t3 = time.perf_counter()
        if _T:
            print(f"[advance] rows={len(self._source_rows)}/{len(self._tree_rows)} "
                  f"build_rows={(t1-t0)*1000:.0f}ms "
                  f"source_tab={(t2-t1)*1000:.0f}ms "
                  f"tree_tab={(t3-t2)*1000:.0f}ms")
```

`_build_tree_tab` の中も、行ループ・`resizeColumnsToContents` ・`resizeRowsToContents` ・
`setSortingEnabled` の 4 区間に分けて同じように測る。

実行：

```
set MIST_PROFILE_ADVANCE=1
.venv\Scripts\python.exe main.py
```

**確認したいこと**：`build_rows` が 1 桁 ms で、`tree_tab` が支配的であること。
もし `build_rows` の方が大きければ、この計画の前提（§1）が実機では違うということなので、
実装に入る前に相談すること。

---

## 10. テスト（`tests/test_action_delegate.py`・新規）

`_ActionDelegate._button_rects` は `QRect` しか使わない `@staticmethod`、
`_IdentItem` は `QTableWidgetItem` のサブクラスで、**どちらも `QApplication` を立てずに
生成・呼び出しできる**ことを確認済み。`tests/test_scene_flush.py` が
`MistApp._redraw` をダミーの self で呼ぶのと同じ作法で書ける。

| 確認 | 例 |
|---|---|
| ボタンは2つで重ならない | `_button_rects(QRect(0, 0, 60, 24))` の2矩形が `intersects` しない |
| 左右の順序と間隔 | 右の `x()` − 左の `right()` − 1 == `_BTN_GAP` |
| セルの左端からの余白 | 左の `x()` − rect の `x()` == `_BTN_PAD` |
| 上下中央 | 2矩形の `center().y()` が rect の `center().y()` と ±1 以内 |
| 寸法 | どちらも `width() == _BTN_W` / `height() == _BTN_H` |
| スクロールしても相対位置は同じ | `QRect(500, 300, 60, 24)` でも上の関係が全部成り立つ |
| `sizeHint` が2つ分入る幅を返す | `width() >= _BTN_PAD * 2 + _BTN_W * 2 + _BTN_GAP` |
| `_IdentItem` が値を持つ | `data(_IDENT_ROLE) == ("tree", 7)` / `data(_LOADED_ROLE) is True` |
| `_IdentItem.__lt__` は ident 比較 | `_IdentItem("tree", 3, False) < _IdentItem("tree", 10, False)` が True |
| 逆向き | `_IdentItem("tree", 10, ...) < _IdentItem("tree", 3, ...)` が False |
| `_IdentItem` 以外との比較で落ちない | `_IdentItem("tree", 3, False) < QTableWidgetItem("a")` が例外を出さない |

実行：

```
.venv\Scripts\python.exe -m pytest tests/ -q
```

既存テストは 1 件も変えない（`core/` に触らないため）。

---

## 11. 手動確認

1. 個体が多いプロジェクトを開き、見出しの `Advance` を押す →
   **「集計中...」が一瞬出て、テーブルが開く**。押してから何も起きない時間が無い
2. §9 の計測を実機で取り、before / after の `tree_tab` を記録する
3. 操作列のボタンが**今までと同じに見える**（枠・角丸・背景色・アイコン）。
   ロード済みの行は左が戻り矢印、未ロードの行は右矢印
4. ボタンの上にマウスを乗せる → **明るくなる**。外すと戻る
5. マウスをテーブルの外まで一気に抜く → **ハイライトが残らない**（§5.2）
6. 別のウィンドウをクリックして Advance に戻る → ハイライトが残っていない
7. ボタンの上で押したまま指を外側へずらして離す → **何も起きない**（取り消し、§5.4）
8. ボタンを押す → busy が出てロードされ、戻ると ● が緑・左のアイコンが戻り矢印に変わる
9. ボタンを押したとき **行が選択状態にならない**（§5.3）。
   セルの余白（ボタンの外側）をクリックしたときは従来どおり行が選択される
10. ボタンの上に留まる → **ツールチップが出る**（`ロード` / `アンロード` / `隣接ソース・個体も含めてロード...`）。
    左右で内容が違う
11. `点数` の見出しをクリックして並べ替える → **並べ替えたあとのボタンが、その行の個体に効く**
    （名前を控えてから押し、ステータスバーの名前が一致すること）
12. `操作` の見出しをクリックする → **ID 昇順（目録の順）に並ぶ**。落ちない（§5.7）
13. 検索欄で絞り込む → 行が減り、残った行のボタンが正しく効く。タブ名の `12/57` も従来どおり
14. 絞り込んだ状態で並べ替える → 隠れている行が入れ替わらない（`advance_search_plan.md` §3.1 の再確認）
15. 列境界をドラッグする → ボタンが**ドラッグ中もずれずに追従する**
    （`_keep_cell_widgets_positioned` を外したが、描画なので元から追従する）
16. 行の高さが今までと同じに見える（文字が切れていない、§5.6）
17. 列幅が今までとほぼ同じ。長い名前の列が狭すぎないか確認する（§8 の妥協）
18. Source タブでも 3〜12 を通す
19. ソース 0 件 / 個体 0 件のプロジェクトで `Advance` を開いても落ちない（§6.4 の `rowCount()==0`）
20. `隣接…` を押す → 隣接ロードのダイアログが出て、戻ると ● が更新されている
21. 未保存の個体をアンロードしようとする → 従来どおり警告が出る
22. ダイアログを閉じてメインウィンドウに戻り、3D ビューと右パネルにロード結果が出ている

---

## 12. 将来の余地（今回はやらない）

- `ui/loaded_table_dialog.py` の eye 列も同じデリゲート化（`_ActionDelegate` を
  `ui/widgets.py` へ引き上げて共有する）。行数が増えて実際に待たされてから
- 行数が一桁増えた場合のタブ遅延構築（§7 で却下したもの）
- `QTableView` + `QAbstractTableModel` への移行。行数が数万になり、
  `_apply_filter` の全行走査（`advance_search_plan.md` §3.5）も効かなくなったら
- 列幅・並べ替え・ウィンドウサイズの永続化（`QSettings` をこのリポジトリに入れるかの議論と一緒に）

---

## 13. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/advance_open_speed_plan.md` に沿って Advance テーブル
> （`ui/advance_table_dialog.py`）を開くときの遅延を解消してください。
> 永続層（`project.json` / `revs/` / `data/`）・`TreeStore`・`core/object_table.py`・
> `core/text_match.py`・`ui/right_panel.py`・`ui/loaded_table_dialog.py` には触らないこと。
> 列構成・並べ替え・検索の仕様・ロード/隣接の実処理は 1 つも変えないこと。
>
> 1. まず §9 の一時的な計測コードを入れて、実機で `build_rows` / `source_tab` / `tree_tab` の
>    所要時間を取り、結果を報告してください。`build_rows` が支配的だった場合は
>    **そこで止めて相談すること**（この計画の前提が崩れるため）。前提どおりなら計測コードを
>    外して 2. へ進む。
> 2. `ui/advance_table_dialog.py`：
>    - import を §6.1 のとおりに差し替える（`QPushButton` と
>      `_keep_cell_widgets_positioned` を落とし、`QEvent`/`QRect`/`QPainter`/`QPen`/
>      `QHeaderView`/`QStyledItemDelegate`/`QToolTip` を足す）
>    - §6.1 の定数群（`_SOURCE_ACTION_COL`・`_TREE_ACTION_COL`・`_IDENT_ROLE`・
>      `_LOADED_ROLE`・`_BTN_*`・`_RESIZE_SAMPLE_ROWS`）を足す。`_BTN_*` には
>      「`main.py` の `_setup_ui` のスタイルシートから写した値。片方を変えたらもう片方も」
>      というコメントを必ず残す（§5.1）
>    - `_IdentItem`（§6.2）・`_ActionDelegate`（§6.3）・`_freeze_row_height`（§6.4）を
>      コードのまま足す
>    - `_build_source_tab` / `_build_tree_tab` を §6.5 のとおりに差し替える。
>      `setCellWidget` と `_keep_cell_widgets_positioned` の呼び出しを消し、
>      `resizeRowsToContents()` を `_freeze_row_height(table)` に置き換え、
>      テーブル生成直後に `setResizeContentsPrecision(_RESIZE_SAMPLE_ROWS)` と
>      `setItemDelegateForColumn(...)` を入れる
>    - `__init__` の `_source_action_cells` / `_tree_action_cells` を
>      `_source_action_items` / `_tree_action_items`（`dict[int, _IdentItem]`）に変える
>    - `_make_action_cell` を**削除**する。`_action_icons` は残す
>    - `_refresh_states` を §6.6 のとおりに差し替える（末尾の `viewport().update()` 2 本を含む）
>    - **`_apply_filter` / `_update_tab_labels` / `_update_summary` / `_make_search_bar` /
>      `_on_load_clicked` / `_on_adjacent_clicked` は 1 行も変えない**
> 3. `main.py`：`_on_advance_requested` を §6.7 のとおりに差し替える（`_show_busy("集計中...")` を
>    `AdvanceTableDialog(...)` の生成だけに被せ、`try/finally` で必ず閉じる）。
>    他のハンドラには触らない
> 4. `tests/test_action_delegate.py` を新規作成し、§10 の表の 11 項目を pytest で書く。
>    `QApplication` は立てない（`_button_rects` は `QRect` だけ、`_IdentItem` は
>    `QApplication` 無しで生成できることを確認済み）。
>    `.venv\Scripts\python.exe -m pytest tests/ -q` が全部通ること。既存テストは変更しない
> 5. docstring と文書（§6.8）：
>    - `ui/advance_table_dialog.py` のモジュール docstring の
>      「操作列のボタンは実ウィジェット（`setCellWidget`）なので〜」の段落を**削除**し、
>      デリゲート描画である旨の段落に差し替える。`関数一覧` から `_make_action_cell` を削り、
>      `_IdentItem` / `_ActionDelegate` / `_freeze_row_height` を足す
>    - `main.py` の `関数一覧` の `_on_advance_requested` の行に busy のことを足す
>    - `CLAUDE.md` の `advance_table_dialog.py` の段落を §6.8 のとおり更新し、
>      `ui/widgets.py` の `_keep_cell_widgets_positioned` の説明に現在の利用者を書き足す
>    - `docs/advance_table_plan.md` §3.5 に、その実測が何を含んでいなかったかの 1 行を追記する
> 6. 最後に、変更したファイルの一覧・§9 の before/after の実測値・§11 の手動確認のうち
>    **コードだけでは確かめられない項目の番号**（1・3〜17・20〜22 など）を挙げてください。
>    **コミットはしないこと**（人間が行う）。

---

## 追記：ロード済みAdvanceとの共有に向けたボタン数の一般化（docs/loaded_advance_unload_button_plan.md）

`docs/loaded_advance_unload_button_plan.md` で「ロード済み」Advance（`ui/loaded_table_dialog.py`）
にもアンロード1ボタンの `操作` 列を足すことになり、`_ActionDelegate` を**ボタン2つ固定**から
**ボタン数可変**へ一般化して両ダイアログで共有した。

- ボタン1つぶんの仕様（アイコン・ツールチップ・`on_click`）を `_ActionSpec`（frozen
  dataclass）にまとめ、`_ActionDelegate.__init__` は `(table, actions: list[_ActionSpec])`
  を取るようになった（旧 `(table, on_load, on_adjacent)` から変更）。`_button_rects` は
  `self._actions` の長さを見る必要があるため `staticmethod` から通常のインスタンス
  メソッドに変わった。`sizeHint` の幅の式を
  `_BTN_PAD*2 + _BTN_W*n + _BTN_GAP*(n-1)`（`n = len(self._actions)`）に一般化した —
  **`n=2` で旧来の固定値 54px と完全に一致することをオフスクリーンで実測済み**（後述）。
- アイコンキャッシュは `AdvanceTableDialog._action_icons()`（クラス変数キャッシュ、
  ダイアログクラス名に依存）からモジュール関数 `_action_icon(filename)`（モジュール
  レベルの辞書キャッシュ）に移した。これでデリゲートがどのダイアログクラスにも依存せず、
  `ui/loaded_table_dialog.py` からもそのまま呼べる。
- `_clear_hover` は外部（`ui/loaded_table_dialog.py` の `_remove_row`）から呼ぶ必要が
  あるため、先頭の `_` を外して `clear_hover` に改名した（`_ActionDelegate` 内2箇所の
  呼び出し元も合わせて変更、ロード済み側は行削除のたびに呼ぶ）。
- プロジェクト側 `AdvanceTableDialog` の見た目・挙動は変えていない —
  `_make_action_delegate(table)` が2ボタン（ロード/アンロード・隣接...）ぶんの
  `_ActionSpec` をその場で組んで渡すだけで、`_on_load_clicked`/`_on_adjacent_clicked`/
  `_refresh_states` は無変更。

`QT_QPA_PLATFORM=offscreen` での実測（`docs/loaded_advance_unload_button_plan.md` §3.4・§8）：

| ボタン数 | `sizeHint().width()` |
|---|---|
| 2（プロジェクト側、現行と同じ値） | 54（旧来の固定値と一致） |
| 1（ロード済み側、今回追加） | 28 |

行の高さは `resizeRowsToContents()`（ロード済み側は `_freeze_row_height` を使わない）
のままで `_BTN_H + 6`（24px）を満たし25pxになることも確認済み。
