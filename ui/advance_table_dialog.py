"""
advance_table_dialog.py
========================
プロジェクトパネル見出しの「Advance」ボタンから開く、ソース・個体の詳細を一覧する
モーダルダイアログ（docs/advance_table_plan.md §4.4）。

行データは `core/object_table.py`（GUI非依存）が目録から組み立てる。npyは開かないので
未ロードの行も同じ情報量で並ぶ（docs/data_structure.md §11.2）。ロード / アンロード /
隣接ロードの実処理はここには書かず、`sig_load_requested` / `sig_adjacent_load_requested`
を出して `main.py` の既存ハンドラへ委ねる（計画§4.5）。シグナルは直結（同期）なので
`emit()` から戻った時点でロードと右パネルの更新は完了しており、`_refresh_states` が
●・未保存・操作列の状態だけを貼り替える（行は作り直さない、目録は変わらないため、§4.4）。

数値列は `_NumItem` で生値を保持して比較する（`format_point_count` 等の表記文字列を
そのまま文字列比較すると壊れるため、計画§3.3）。行右端の2ボタンの識別子は
行番号ではなく `_IdentItem` が持つ `(kind, ident)`（`source_id` / `tree_id`）で
束縛する（ソートでアイテムごと動くため、計画§3.4）。

操作列は `_ActionDelegate` が描画する。実ウィジェット（`setCellWidget`）を1つも作らないので
構築時間が行数に比例しない（個体2000件で実測1.5秒→0.19秒、docs/advance_open_speed_plan.md）。
配色（背景・枠線・角丸・hover/pressed）は `main.py` の `_setup_ui` が張るアプリ全体
スタイルシートの値を `_BTN_*` 定数に写して自前で描く（デリゲートの描画にはスタイルシートが
効かないため、同計画§5.1）。行高は `resizeRowsToContents()` の代わりに先頭1行の実測値を
全行へ固定する（`_freeze_row_height`）。列幅は `resizeColumnsToContents()` を残すが
`setResizeContentsPrecision(_RESIZE_SAMPLE_ROWS)` で走査を先頭50行に絞る。

`_ActionDelegate` はボタンの本数を固定していない。ボタン1つぶんの仕様（アイコン・
ツールチップ・押されたときの処理）を `_ActionSpec` で渡し、その並びを左から描く。
アイコンはモジュール関数 `_action_icon(filename)` がファイル名でキャッシュして返す
（ダイアログクラスに依存しないので、デリゲートは他のダイアログからも呼べる）。
このデリゲートは `ui/loaded_table_dialog.py`（ロード済みAdvance、アンロード
1ボタンのみ）と共有している（docs/loaded_advance_unload_button_plan.md §4.1）。

列は目録の生フィールドを全部出すのではなく絞ってある：`ID`・`rev`（識別子だが日常の
判断には使わない）と `個体`（Sourceのみ。実質`n_trees`の再掲）は表示しない。
`ΔX/ΔY/ΔZ`はbboxの辺長（サイズ）、`X/Y`はbbox中心の座標で、意味が紛れないよう
見出しを分けている（`core.object_table.SourceRow/TreeRow`はどちらも保持したまま
なので、`ref`等はコードからは削っていない — 表示だけを絞っている）。

`QTabWidget`の上に検索欄を1本持ち（`ソース名・個体名の一部（空白区切りでAND）`）、
Source/Treeの両タブへ同じ語を同時に適用する（docs/advance_search_plan.md）。判定は
`core/text_match.py`（NFKC正規化 + casefold、空白区切りAND）へ委ね、一致しない行は
`setRowHidden`で隠すだけで行は作り直さない。Sourceタブの`Name`列は表示が拡張子なし
（`stem`）でも、検索は`_RAW_NAME_ROLE`に持たせた目録の生の名前（拡張子つき）に対して
行うので`.las`と打っても当たる（§3.4）。並べ替えで`setRowHidden`のフラグが行番号に
取り残されるため、`sortIndicatorChanged`のたびに絞り込みを貼り直す（§3.1）。タブ名は
絞り込み中だけ`Source (12/57)`のように分子/分母を出す。`閉じる`ボタンは
`setAutoDefault(False)`/`setDefault(False)`で既定ボタンから外してあり、検索欄で
Enterを押してもダイアログは閉じない（§3.2）。

関数一覧：
──────────────────────────────────────
AdvanceTableDialog._build_source_tab   ：　Sourceタブのテーブルを構築する
AdvanceTableDialog._build_tree_tab     ：　Treeタブのテーブルを構築する
AdvanceTableDialog._make_search_bar    ：　タブの上に置く検索バーを作る（両タブへ同じ語を適用）
AdvanceTableDialog._apply_filter       ：　検索語に一致しない行をsetRowHiddenで隠す
AdvanceTableDialog._update_tab_labels  ：　絞り込み中のヒット件数をタブ名に反映する
AdvanceTableDialog._make_action_delegate：　操作列の2ボタン（ロード/アンロード・隣接...）の`_ActionSpec`を組む
AdvanceTableDialog._on_load_clicked    ：　ロード/アンロードボタン押下（sig_load_requestedを出す）
AdvanceTableDialog._on_adjacent_clicked：　隣接…ボタン押下（sig_adjacent_load_requestedを出す）
AdvanceTableDialog._refresh_states     ：　●・未保存・操作列の状態だけを現在のstoreに合わせる
AdvanceTableDialog._update_summary     ：　下部の要約ラベル（件数・全点数・全ロード時メモリ）を更新する
_ActionSpec           ：　操作列のボタン1つぶんの仕様（アイコン・ツールチップ・on_click）
_action_icon          ：　操作列のアイコンをファイル名でキャッシュして返すモジュール関数
_IdentItem            ：　操作列のセル。(kind, ident)とロード状態だけを持つ（実ウィジェットなし）
_ActionDelegate       ：　操作列のボタン列（本数可変）を描画するQStyledItemDelegate。
                    ロード済みAdvance（ui/loaded_table_dialog.py）と共有する
_freeze_row_height    ：　全行を先頭1行の実測高さで固定する（resizeRowsToContentsの代わり）
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PyQt5.QtCore import QEvent, QModelIndex, QRect, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen
from PyQt5.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QTabWidget,
    QToolTip, QVBoxLayout, QWidget,
)

from core.format_utils import format_point_count
from core.object_table import build_source_rows, build_tree_rows, format_bytes
from core.text_match import matches_query
from core.tree_store import TreeStore
from ui.adjacent_load_dialog import _MEMORY_WARN_BYTES
from ui.widgets import _load_svg_icon

_LOADED_COLOR = QColor("#4caf50")
_UNLOADED_COLOR = QColor("#888")

# ID・rev（識別子）とSourceの個体数（n_treesの再掲）は表示しない。ΔX/ΔY/ΔZ=bboxの辺長、
# X/Y=bbox中心座標、と見出しで役割を分ける。
_SOURCE_COLUMNS = ["", "Name", "Points", "Unassigned", "Prog.",
                   "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "Memory", "Actions"]
_TREE_COLUMNS = ["", "Unsaved", "Name", "Points", "Sources", "Main Source",
                 "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "Memory", "Actions"]

_SOURCE_NAME_COL = _SOURCE_COLUMNS.index("Name")   # 1
_TREE_NAME_COL = _TREE_COLUMNS.index("Name")       # 2
_SOURCE_ACTION_COL = _SOURCE_COLUMNS.index("Actions")   # 11
_TREE_ACTION_COL = _TREE_COLUMNS.index("Actions")       # 12
# 目録の名前の生値（拡張子つき、§3.4）。Qt.UserRoleは避ける —
# ui/loaded_table_dialog.py がNameセルのUserRoleにident（別の意味）を入れているため
# （docs/advance_search_plan.md §3.4）。
_RAW_NAME_ROLE = Qt.UserRole + 1

# 操作列のアイテムが持つ値。_RAW_NAME_ROLE（=UserRole+1、検索用の名前）と衝突させない。
_IDENT_ROLE = Qt.UserRole + 2    # (kind, ident)。並べ替えでアイテムごと動く（advance_open_speed_plan.md §5.7）
_LOADED_ROLE = Qt.UserRole + 3   # bool。ロード/アンロードのアイコンを選ぶ

# ボタン1つぶんの寸法。現行の_make_action_cell（setFixedWidth(24)/setFixedHeight(18)、
# レイアウトのcontentsMargins(2,0,2,0)/spacing(2)）と同じ値にしてある。
_BTN_W, _BTN_H, _BTN_GAP, _BTN_PAD = 24, 18, 2, 2

# ボタンの配色。main.py の _setup_ui が張るアプリ全体スタイルシートの QPushButton 規則から
# 写した値である（デリゲートの描画にはスタイルシートが効かないため、docs/advance_open_speed_plan.md §5.1）。
# 片方を変えたらもう片方も変えること。
_BTN_BG = "#2d2d2d"
_BTN_BG_HOVER = "#3a3a3a"
_BTN_BG_PRESSED = "#444"
_BTN_BORDER = "#555"
_BTN_RADIUS = 3

# 列幅を決めるときに走査する行数。既定は1000行で、行数に比例して重くなる
# （docs/advance_open_speed_plan.md §2.2）。
_RESIZE_SAMPLE_ROWS = 50

# QTableWidgetの既定パレットは明るい配色のままなので、アプリのダークテーマ
# （main.pyのグローバルスタイル・right_panel.pyの_section_labelと同系統）に合わせる。
_TABLE_STYLE = """
    QTableWidget {
        background-color: #2b2b2b;
        alternate-background-color: #363636;
        color: #ddd;
        gridline-color: #444;
    }
    QHeaderView::section {
        background-color: #333;
        color: #ccc;
        padding: 4px;
        border: 1px solid #444;
    }
"""


_ACTION_ICONS: dict[str, QIcon] = {}


def _action_icon(filename: str) -> QIcon:
    """操作列のアイコンを遅延生成してキャッシュして返す。

    `_ActionDelegate.paint` は可視行ぶん繰り返し呼ばれるので、毎回SVGを
    レンダリングしないようファイル名で覚えておく（元は`AdvanceTableDialog`の
    クラス変数キャッシュだったものを、ロード済み側からも使えるようモジュール
    関数へ移した、docs/loaded_advance_unload_button_plan.md §4.1）。
    """
    icon = _ACTION_ICONS.get(filename)
    if icon is None:
        icon = _ACTION_ICONS[filename] = _load_svg_icon(filename, QColor("#ddd"))
    return icon


@dataclass(frozen=True)
class _ActionSpec:
    """操作列のボタン1つぶん（アイコン・ツールチップ・押されたときの処理）。

    アイコンとツールチップは行の状態（ロード済みかどうか等）で変わるので、
    固定値ではなく index を受け取る関数で渡す。`_ActionDelegate` はこの
    並び順で左から描く（docs/loaded_advance_unload_button_plan.md §4.1）。
    """
    icon: "Callable[[QModelIndex], QIcon]"
    tooltip: "Callable[[QModelIndex], str]"
    on_click: "Callable[[str, int], None]"   # (kind, ident)


class _NumItem(QTableWidgetItem):
    """表示は整形済みの文字列、並べ替えは生の数値で行うセル（§3.3）。"""

    def __init__(self, text: str, value: float):
        super().__init__(text)
        self._value = value
        self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def __lt__(self, other):
        if isinstance(other, _NumItem):
            return self._value < other._value
        return super().__lt__(other)


class _IdentItem(QTableWidgetItem):
    """操作列のセル。表示は空で、(kind, ident) とロード状態だけを持つ。

    実ウィジェットを置かない代わりに、行に紐づく識別子をここに持たせる
    （並べ替えでアイテムごと動くので、行番号に依存しない。
    docs/advance_open_speed_plan.md §5.7）。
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


class _ActionDelegate(QStyledItemDelegate):
    """操作列のボタン列を「描画」で済ませるデリゲート。ボタンの本数は可変（`_ActionSpec`
    の並びで渡される）で、プロジェクト側Advance（2ボタン）・ロード済みAdvance
    （1ボタン）で共有する（docs/loaded_advance_unload_button_plan.md §4.1）。

    行数ぶんの QPushButton を作ると、個体2000件で本物の子ウィジェットが6000個になり、
    さらに main.py のアプリ全体スタイルシートの QPushButton 規則がその1つ1つに
    解決される。実測でダイアログ構築の8割がここだった（docs/advance_open_speed_plan.md §2）。
    描画なら可視行ぶんしか走らないので、行数に比例しない。

    見た目・当たり判定・ツールチップ・hover/pressed は自前で持つ。スタイルシートは
    デリゲートの描画には効かないため、配色は _BTN_* 定数に写してある（同計画§5.1）。
    """

    def __init__(self, table: QTableWidget, actions: list[_ActionSpec]):
        super().__init__(table)
        self._table = table
        self._actions = actions
        self._hover: tuple[int, int] | None = None    # (row, ボタンのindex)
        self._pressed: tuple[int, int] | None = None
        table.setMouseTracking(True)              # ボタン非押下の MouseMove を受け取る
        table.viewport().installEventFilter(self)  # Leave で hover を落とす（§5.2）
        table.horizontalHeader().sortIndicatorChanged.connect(
            lambda *_: self.clear_hover())         # 並べ替えで行番号の意味が変わる

    # ── 幾何 ──────────────────────────────

    def _button_rects(self, rect: QRect) -> list[QRect]:
        """セルの矩形から、ボタンの矩形を左から順に作る。"""
        y = rect.y() + (rect.height() - _BTN_H) // 2
        x = rect.x() + _BTN_PAD
        return [QRect(x + i * (_BTN_W + _BTN_GAP), y, _BTN_W, _BTN_H)
                for i in range(len(self._actions))]

    def _hit(self, rect: QRect, pos) -> int | None:
        """pos がどのボタンの上か。どれでもなければ None。"""
        for i, r in enumerate(self._button_rects(rect)):
            if r.contains(pos):
                return i
        return None

    def sizeHint(self, option, index):
        n = len(self._actions)
        return QSize(_BTN_PAD * 2 + _BTN_W * n + _BTN_GAP * (n - 1), _BTN_H + 6)

    # ── 描画 ──────────────────────────────

    def paint(self, painter: QPainter, option, index):
        super().paint(painter, option, index)   # 背景・選択色・グリッドは既定のまま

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
            self._actions[i].icon(index).paint(painter, rect.adjusted(5, 2, -5, -2))
        painter.restore()

    # ── 入力 ──────────────────────────────

    def clear_hover(self):
        if self._hover is not None or self._pressed is not None:
            self._hover = self._pressed = None
            self._table.viewport().update()

    def eventFilter(self, obj, event):
        """テーブルの外へ抜けたときに hover を焼き付かせない（§5.2）。"""
        if event.type() in (QEvent.Leave, QEvent.WindowDeactivate):
            self.clear_hover()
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
            self._actions[hit].on_click(kind, ident)
            return True

        return False

    def helpEvent(self, event, view, option, index):
        """ボタンごとのツールチップ。セル単位の ToolTipRole では出し分けられない。"""
        if event.type() == QEvent.ToolTip:
            hit = self._hit(option.rect, event.pos())
            if hit is None:
                QToolTip.hideText()
            else:
                QToolTip.showText(event.globalPos(), self._actions[hit].tooltip(index), view)
            return True
        return super().helpEvent(event, view, option, index)


def _freeze_row_height(table: QTableWidget) -> None:
    """全行を「先頭1行を測った高さ」で固定する。

    resizeRowsToContents() は全行×全列の sizeHint を取るので行数に比例する
    （個体3000件で約240ms、docs/advance_open_speed_plan.md §2.2）。この表の行はどれも
    1行テキストで高さが揃っているので、1行だけ実測して既定の行高にすれば見た目は変わらない。
    値をハードコードしないのはフォント設定やDPIで変わるため（同計画§5.6）。
    """
    header = table.verticalHeader()
    height = (table.sizeHintForRow(0) if table.rowCount()
              else header.defaultSectionSize())
    header.setSectionResizeMode(QHeaderView.Fixed)
    header.setDefaultSectionSize(max(height, _BTN_H + 6))


class AdvanceTableDialog(QDialog):

    sig_load_requested = pyqtSignal(str, int, bool)     # (kind, ident, True=ロード)
    sig_adjacent_load_requested = pyqtSignal(str, int)  # (kind, ident)

    def __init__(self, parent, store: TreeStore):
        super().__init__(parent)
        self.setWindowTitle("Advance")
        self._store = store

        self._source_rows = build_source_rows(store.meta)
        self._tree_rows = build_tree_rows(store.meta)

        self._source_dot_items: dict[int, _NumItem] = {}
        self._source_action_items: dict[int, _IdentItem] = {}
        self._tree_dot_items: dict[int, _NumItem] = {}
        self._tree_dirty_items: dict[int, _NumItem] = {}
        self._tree_action_items: dict[int, _IdentItem] = {}

        layout = QVBoxLayout(self)

        self._tabs = QTabWidget()
        self._source_table = self._build_source_tab()
        self._tree_table = self._build_tree_tab()
        self._tabs.addTab(self._source_table, f"Source ({len(self._source_rows)})")
        self._tabs.addTab(self._tree_table, f"Tree ({len(self._tree_rows)})")

        layout.addWidget(self._make_search_bar())
        layout.addWidget(self._tabs, stretch=1)

        # 並べ替えでhiddenフラグが行番号に取り残されるため、貼り直す（§3.1）。
        for table in (self._source_table, self._tree_table):
            table.horizontalHeader().sortIndicatorChanged.connect(
                lambda *_: self._apply_filter())

        self._summary_label = QLabel("")
        layout.addWidget(self._summary_label)
        self._update_summary()

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        close_button = buttons.button(QDialogButtonBox.Close)
        close_button.setText("Close")
        close_button.setAutoDefault(False)  # 検索欄のEnterで閉じない（§3.2）
        close_button.setDefault(False)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.resize(1000, 600)
        self._search_edit.setFocus()

    # ──────────────────────────────────────

    def _build_source_tab(self) -> QTableWidget:
        table = QTableWidget(len(self._source_rows), len(_SOURCE_COLUMNS))
        table.setHorizontalHeaderLabels(_SOURCE_COLUMNS)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.setStyleSheet(_TABLE_STYLE)
        table.horizontalHeader().setResizeContentsPrecision(_RESIZE_SAMPLE_ROWS)  # §3
        table.setItemDelegateForColumn(_SOURCE_ACTION_COL, self._make_action_delegate(table))

        for row, r in enumerate(self._source_rows):
            loaded = self._store.is_source_loaded(r.source_id)
            dot = _NumItem("●", 1 if loaded else 0)
            dot.setForeground(_LOADED_COLOR if loaded else _UNLOADED_COLOR)
            dot.setToolTip("Loaded" if loaded else "Not loaded")
            table.setItem(row, 0, dot)
            self._source_dot_items[r.source_id] = dot

            name_item = QTableWidgetItem(Path(r.name).stem)
            name_item.setData(_RAW_NAME_ROLE, r.name)  # 拡張子つきでも当たるように（§3.4）
            table.setItem(row, _SOURCE_NAME_COL, name_item)
            table.setItem(row, 2, _NumItem(format_point_count(r.n_points), r.n_points))
            table.setItem(row, 3, _NumItem(format_point_count(r.n_unassigned), r.n_unassigned))
            pct_text = "Done" if r.unclassified_pct == 0 else f"{r.unclassified_pct:.1f}%"
            table.setItem(row, 4, _NumItem(pct_text, r.unclassified_pct))
            table.setItem(row, 5, _NumItem(f"{r.size_x:.1f}", r.size_x))
            table.setItem(row, 6, _NumItem(f"{r.size_y:.1f}", r.size_y))
            table.setItem(row, 7, _NumItem(f"{r.size_z:.1f}", r.size_z))
            table.setItem(row, 8, _NumItem(f"{r.center_x:.1f}", r.center_x))
            table.setItem(row, 9, _NumItem(f"{r.center_y:.1f}", r.center_y))
            table.setItem(row, 10, _NumItem(format_bytes(r.est_bytes), r.est_bytes))
            action = _IdentItem("source", r.source_id, loaded)
            table.setItem(row, _SOURCE_ACTION_COL, action)
            self._source_action_items[r.source_id] = action

        table.resizeColumnsToContents()
        _freeze_row_height(table)                 # resizeRowsToContents() の代わり（§6.4）
        table.horizontalHeader().setStretchLastSection(False)
        table.setSortingEnabled(True)  # 行を入れ終えてから立てる（Qtの定石、計画§4.4）
        return table

    def _build_tree_tab(self) -> QTableWidget:
        table = QTableWidget(len(self._tree_rows), len(_TREE_COLUMNS))
        table.setHorizontalHeaderLabels(_TREE_COLUMNS)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.setStyleSheet(_TABLE_STYLE)
        table.horizontalHeader().setResizeContentsPrecision(_RESIZE_SAMPLE_ROWS)  # §3
        table.setItemDelegateForColumn(_TREE_ACTION_COL, self._make_action_delegate(table))

        for row, r in enumerate(self._tree_rows):
            loaded = self._store.is_tree_loaded(r.tree_id)
            dirty = self._store.is_tree_dirty(r.tree_id)

            dot = _NumItem("●", 1 if loaded else 0)
            dot.setForeground(_LOADED_COLOR if loaded else _UNLOADED_COLOR)
            dot.setToolTip("Loaded" if loaded else "Not loaded")
            table.setItem(row, 0, dot)
            self._tree_dot_items[r.tree_id] = dot

            dirty_item = _NumItem("●" if dirty else "", 1 if dirty else 0)
            if dirty:
                dirty_item.setToolTip("Has unsaved changes — cannot be unloaded")
            table.setItem(row, 1, dirty_item)
            self._tree_dirty_items[r.tree_id] = dirty_item

            name_item = QTableWidgetItem(r.name)
            name_item.setData(_RAW_NAME_ROLE, r.name)
            table.setItem(row, _TREE_NAME_COL, name_item)
            table.setItem(row, 3, _NumItem(format_point_count(r.n_points), r.n_points))
            table.setItem(row, 4, _NumItem(str(r.n_source_ids), r.n_source_ids))
            main_text = (f"{r.main_source_name} ({r.main_source_pct:.0f}%)"
                         if r.main_source_name else "")
            table.setItem(row, 5, _NumItem(main_text, r.main_source_pct))
            table.setItem(row, 6, _NumItem(f"{r.size_x:.1f}", r.size_x))
            table.setItem(row, 7, _NumItem(f"{r.size_y:.1f}", r.size_y))
            table.setItem(row, 8, _NumItem(f"{r.size_z:.1f}", r.size_z))
            table.setItem(row, 9, _NumItem(f"{r.center_x:.1f}", r.center_x))
            table.setItem(row, 10, _NumItem(f"{r.center_y:.1f}", r.center_y))
            table.setItem(row, 11, _NumItem(format_bytes(r.est_bytes), r.est_bytes))
            action = _IdentItem("tree", r.tree_id, loaded)
            table.setItem(row, _TREE_ACTION_COL, action)
            self._tree_action_items[r.tree_id] = action

        table.resizeColumnsToContents()
        _freeze_row_height(table)                 # resizeRowsToContents() の代わり（§6.4）
        table.horizontalHeader().setStretchLastSection(False)
        table.setSortingEnabled(True)
        return table

    def _make_search_bar(self) -> QWidget:
        """タブの上に置く検索バー。両タブへ同じ語を適用する（§1）。"""
        bar = QWidget()
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel("Search:"))
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Part of a source or tree name (space-separated terms are ANDed)")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(lambda _text: self._apply_filter())
        h.addWidget(self._search_edit, stretch=1)
        return bar

    def _apply_filter(self):
        """検索語に一致しない行を隠す。行は作り直さない（§3.1）。

        判定は行番号ではなく「そのときのNameセルの中身」で行うので、並べ替えの後に
        呼んでも正しい行が隠れる（冪等）。
        """
        query = self._search_edit.text()
        for table, name_col in ((self._source_table, _SOURCE_NAME_COL),
                                 (self._tree_table, _TREE_NAME_COL)):
            for row in range(table.rowCount()):
                item = table.item(row, name_col)
                if item is None:
                    continue
                haystack = item.data(_RAW_NAME_ROLE) or item.text()
                table.setRowHidden(row, not matches_query(haystack, query))
        self._update_tab_labels()

    def _update_tab_labels(self):
        """絞り込み中はタブ名を `Source (12/57)` にする。空クエリでは従来どおり件数だけ。"""
        for index, (table, rows, title) in enumerate((
                (self._source_table, self._source_rows, "Source"),
                (self._tree_table, self._tree_rows, "Tree"))):
            total = len(rows)
            shown = sum(1 for row in range(table.rowCount())
                        if not table.isRowHidden(row))
            self._tabs.setTabText(
                index, f"{title} ({total})" if shown == total
                       else f"{title} ({shown}/{total})")

    def _make_action_delegate(self, table: QTableWidget) -> _ActionDelegate:
        """操作列の2ボタン（ロード/アンロード、隣接...）の仕様を組む。

        ロード済みAdvance（`ui/loaded_table_dialog.py`）とデリゲート本体を共有するため、
        ボタンの仕様だけを `_ActionSpec` の並びで渡す（docs/loaded_advance_unload_button_plan.md §4.2）。
        """
        return _ActionDelegate(table, [
            _ActionSpec(
                icon=lambda index: _action_icon(
                    "ti-arrow-back-up.svg" if index.data(_LOADED_ROLE)
                    else "ti-arrow-right.svg"),
                tooltip=lambda index: (
                    "Unload" if index.data(_LOADED_ROLE) else "Load"),
                on_click=self._on_load_clicked),
            _ActionSpec(
                icon=lambda index: _action_icon("ti-arrow-right-double.svg"),
                tooltip=lambda index: "Load Neighbors...",
                on_click=self._on_adjacent_clicked),
        ])

    # ──────────────────────────────────────
    # 押したあとの更新（シグナルは直結＝同期、§4.4）
    # ──────────────────────────────────────

    def _on_load_clicked(self, kind: str, ident: int):
        loaded = (self._store.is_source_loaded(ident) if kind == "source"
                  else self._store.is_tree_loaded(ident))
        self.sig_load_requested.emit(kind, ident, not loaded)
        self._refresh_states()      # 直結なので戻った時点で反映済み

    def _on_adjacent_clicked(self, kind: str, ident: int):
        self.sig_adjacent_load_requested.emit(kind, ident)
        self._refresh_states()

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
            dot.setToolTip("Loaded" if loaded else "Not loaded")
            self._source_action_items[sid].setData(_LOADED_ROLE, loaded)

        for tid, dot in self._tree_dot_items.items():
            loaded = self._store.is_tree_loaded(tid)
            dot._value = 1 if loaded else 0
            dot.setForeground(_LOADED_COLOR if loaded else _UNLOADED_COLOR)
            dot.setToolTip("Loaded" if loaded else "Not loaded")
            self._tree_action_items[tid].setData(_LOADED_ROLE, loaded)

            dirty = self._store.is_tree_dirty(tid)
            dirty_item = self._tree_dirty_items[tid]
            dirty_item.setText("●" if dirty else "")
            dirty_item._value = 1 if dirty else 0
            dirty_item.setToolTip("Has unsaved changes — cannot be unloaded" if dirty else "")

        self._source_table.viewport().update()
        self._tree_table.viewport().update()
        self._update_summary()

    def _update_summary(self):
        n_sources = len(self._source_rows)
        n_trees = len(self._tree_rows)
        total_points = (sum(r.n_points for r in self._source_rows)
                         + sum(r.n_points for r in self._tree_rows))
        total_bytes = (sum(r.est_bytes for r in self._source_rows)
                        + sum(r.est_bytes for r in self._tree_rows))
        self._summary_label.setText(
            f"{n_sources} source(s) / {n_trees} tree(s) · "
            f"{format_point_count(total_points)} total · "
            f"~{format_bytes(total_bytes)} if all loaded"
        )
        self._summary_label.setStyleSheet(
            "color: red;" if total_bytes > _MEMORY_WARN_BYTES else "")
