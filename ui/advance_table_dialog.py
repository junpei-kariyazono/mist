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
●・未保存・ボタンのアイコンだけを貼り替える（行は作り直さない、目録は変わらないため、§4.4）。

数値列は `_NumItem` で生値を保持して比較する（`format_point_count` 等の表記文字列を
そのまま文字列比較すると壊れるため、計画§3.3）。行右端の2ボタンのクロージャは
行番号ではなく `source_id` / `tree_id` で束縛する（ソートで行が動くため、計画§3.4）。

操作列のボタンは実ウィジェット（`setCellWidget`）なので、列/行境界のドラッグリサイズ中は
Qt内部の遅延更新のせいで位置がリアルタイムに追従しない（ドラッグが終わった瞬間に
スナップする）。`_build_source_tab`/`_build_tree_tab` の末尾で
`ui.widgets._keep_cell_widgets_positioned(table, col)` をヘッダーの `sectionResized`
に直結して回避している（同じ理由で `ui/loaded_table_dialog.py` のeyeセルにも使う）。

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
AdvanceTableDialog._action_icons       ：　ロード/アンロード/隣接ボタンのQIconをキャッシュして返す
AdvanceTableDialog._make_action_cell   ：　行右端のロード/アンロード・隣接…ボタンのセルを作る（アイコン表示）
AdvanceTableDialog._on_load_clicked    ：　ロード/アンロードボタン押下（sig_load_requestedを出す）
AdvanceTableDialog._on_adjacent_clicked：　隣接…ボタン押下（sig_adjacent_load_requestedを出す）
AdvanceTableDialog._refresh_states     ：　●・未保存・ボタンのアイコンだけを現在のstoreに合わせる
AdvanceTableDialog._update_summary     ：　下部の要約ラベル（件数・全点数・全ロード時メモリ）を更新する
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon
from PyQt5.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from core.format_utils import format_point_count
from core.object_table import build_source_rows, build_tree_rows, format_bytes
from core.text_match import matches_query
from core.tree_store import TreeStore
from ui.adjacent_load_dialog import _MEMORY_WARN_BYTES
from ui.widgets import _keep_cell_widgets_positioned, _load_svg_icon

_LOADED_COLOR = QColor("#4caf50")
_UNLOADED_COLOR = QColor("#888")

# ID・rev（識別子）とSourceの個体数（n_treesの再掲）は表示しない。ΔX/ΔY/ΔZ=bboxの辺長、
# X/Y=bbox中心座標、と見出しで役割を分ける。
_SOURCE_COLUMNS = ["", "Name", "点数", "未分類", "Prog.",
                   "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "メモリ", "操作"]
_TREE_COLUMNS = ["", "未保存", "Name", "点数", "由来", "主な由来",
                 "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "メモリ", "操作"]

_SOURCE_NAME_COL = _SOURCE_COLUMNS.index("Name")   # 1
_TREE_NAME_COL = _TREE_COLUMNS.index("Name")       # 2
# 目録の名前の生値（拡張子つき、§3.4）。Qt.UserRoleは避ける —
# ui/loaded_table_dialog.py がNameセルのUserRoleにident（別の意味）を入れているため
# （docs/advance_search_plan.md §3.4）。
_RAW_NAME_ROLE = Qt.UserRole + 1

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


class AdvanceTableDialog(QDialog):

    sig_load_requested = pyqtSignal(str, int, bool)     # (kind, ident, True=ロード)
    sig_adjacent_load_requested = pyqtSignal(str, int)  # (kind, ident)

    # 行数ぶん呼ばれる_make_action_cellで毎回SVGをレンダリングしないよう、
    # QIconはクラス変数に遅延生成してキャッシュする（widgets._EyeToggle等と同じパターン）。
    _ICON_LOAD: QIcon | None = None
    _ICON_UNLOAD: QIcon | None = None
    _ICON_ADJACENT: QIcon | None = None

    def __init__(self, parent, store: TreeStore):
        super().__init__(parent)
        self.setWindowTitle("Advance")
        self._store = store

        self._source_rows = build_source_rows(store.meta)
        self._tree_rows = build_tree_rows(store.meta)

        self._source_dot_items: dict[int, _NumItem] = {}
        self._source_action_cells: dict[int, QWidget] = {}
        self._tree_dot_items: dict[int, _NumItem] = {}
        self._tree_dirty_items: dict[int, _NumItem] = {}
        self._tree_action_cells: dict[int, QWidget] = {}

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
        close_button.setText("閉じる")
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

        for row, r in enumerate(self._source_rows):
            loaded = self._store.is_source_loaded(r.source_id)
            dot = _NumItem("●", 1 if loaded else 0)
            dot.setForeground(_LOADED_COLOR if loaded else _UNLOADED_COLOR)
            dot.setToolTip("ロード済み" if loaded else "未ロード")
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
            cell = self._make_action_cell("source", r.source_id, loaded)
            table.setCellWidget(row, 11, cell)
            self._source_action_cells[r.source_id] = cell

        table.resizeColumnsToContents()
        table.resizeRowsToContents()
        table.horizontalHeader().setStretchLastSection(False)
        table.setSortingEnabled(True)  # 行を入れ終えてから立てる（Qtの定石、計画§4.4）
        _keep_cell_widgets_positioned(table, 11)  # 操作列のボタンをドラッグ中も追従させる
        return table

    def _build_tree_tab(self) -> QTableWidget:
        table = QTableWidget(len(self._tree_rows), len(_TREE_COLUMNS))
        table.setHorizontalHeaderLabels(_TREE_COLUMNS)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.setStyleSheet(_TABLE_STYLE)

        for row, r in enumerate(self._tree_rows):
            loaded = self._store.is_tree_loaded(r.tree_id)
            dirty = self._store.is_tree_dirty(r.tree_id)

            dot = _NumItem("●", 1 if loaded else 0)
            dot.setForeground(_LOADED_COLOR if loaded else _UNLOADED_COLOR)
            dot.setToolTip("ロード済み" if loaded else "未ロード")
            table.setItem(row, 0, dot)
            self._tree_dot_items[r.tree_id] = dot

            dirty_item = _NumItem("●" if dirty else "", 1 if dirty else 0)
            if dirty:
                dirty_item.setToolTip("未保存の変更があるためアンロードできません")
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
            cell = self._make_action_cell("tree", r.tree_id, loaded)
            table.setCellWidget(row, 12, cell)
            self._tree_action_cells[r.tree_id] = cell

        table.resizeColumnsToContents()
        table.resizeRowsToContents()
        table.horizontalHeader().setStretchLastSection(False)
        table.setSortingEnabled(True)
        _keep_cell_widgets_positioned(table, 12)  # 操作列のボタンをドラッグ中も追従させる
        return table

    def _make_search_bar(self) -> QWidget:
        """タブの上に置く検索バー。両タブへ同じ語を適用する（§1）。"""
        bar = QWidget()
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel("検索:"))
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("ソース名・個体名の一部（空白区切りでAND）")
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

    @classmethod
    def _action_icons(cls) -> tuple[QIcon, QIcon, QIcon]:
        """(ロード, アンロード, 隣接) の3アイコンを遅延生成してキャッシュする。"""
        if cls._ICON_LOAD is None:
            color = QColor("#ddd")
            cls._ICON_LOAD = _load_svg_icon("ti-arrow-right.svg", color)
            cls._ICON_UNLOAD = _load_svg_icon("ti-arrow-back-up.svg", color)
            cls._ICON_ADJACENT = _load_svg_icon("ti-arrow-right-double.svg", color)
        return cls._ICON_LOAD, cls._ICON_UNLOAD, cls._ICON_ADJACENT

    def _make_action_cell(self, kind: str, ident: int, loaded: bool) -> QWidget:
        """行の右端のボタン2つ。クロージャは行番号ではなくIDで束縛する（§3.4）。"""
        icon_load, icon_unload, icon_adjacent = self._action_icons()

        cell = QWidget()
        h = QHBoxLayout(cell)
        h.setContentsMargins(2, 0, 2, 0)
        h.setSpacing(2)
        btn_load = QPushButton("")
        btn_load.setIcon(icon_unload if loaded else icon_load)
        btn_load.setIconSize(QSize(14, 14))
        btn_load.setFixedHeight(18)
        btn_load.setFixedWidth(24)
        btn_load.setToolTip("アンロード" if loaded else "ロード")
        btn_load.setFocusPolicy(Qt.NoFocus)
        btn_load.clicked.connect(lambda _=False, k=kind, i=ident: self._on_load_clicked(k, i))
        btn_adj = QPushButton("")
        btn_adj.setIcon(icon_adjacent)
        btn_adj.setIconSize(QSize(14, 14))
        btn_adj.setFixedHeight(18)
        btn_adj.setFixedWidth(24)
        btn_adj.setFocusPolicy(Qt.NoFocus)
        btn_adj.setToolTip("隣接ソース・個体も含めてロード...")
        btn_adj.clicked.connect(
            lambda _=False, k=kind, i=ident: self._on_adjacent_clicked(k, i))
        h.addWidget(btn_load)
        h.addWidget(btn_adj)
        cell.btn_load = btn_load        # ロード後にアイコンを貼り替えるため保持（§4.4）
        return cell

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
        """ロード状態の列・未保存の列・ボタンのアイコンだけを現在のstoreに合わせる。
        目録は変わらないので行の作り直し・並べ替え・スクロール位置の復元は要らない。
        検索の絞り込みも呼ばない — 名前は変わらないので絞り込み結果も変わらない
        （docs/advance_search_plan.md §4.4）。"""
        icon_load, icon_unload, _ = self._action_icons()

        for sid, dot in self._source_dot_items.items():
            loaded = self._store.is_source_loaded(sid)
            dot._value = 1 if loaded else 0
            dot.setForeground(_LOADED_COLOR if loaded else _UNLOADED_COLOR)
            dot.setToolTip("ロード済み" if loaded else "未ロード")
            btn_load = self._source_action_cells[sid].btn_load
            btn_load.setIcon(icon_unload if loaded else icon_load)
            btn_load.setToolTip("アンロード" if loaded else "ロード")

        for tid, dot in self._tree_dot_items.items():
            loaded = self._store.is_tree_loaded(tid)
            dot._value = 1 if loaded else 0
            dot.setForeground(_LOADED_COLOR if loaded else _UNLOADED_COLOR)
            dot.setToolTip("ロード済み" if loaded else "未ロード")
            btn_load = self._tree_action_cells[tid].btn_load
            btn_load.setIcon(icon_unload if loaded else icon_load)
            btn_load.setToolTip("アンロード" if loaded else "ロード")

            dirty = self._store.is_tree_dirty(tid)
            dirty_item = self._tree_dirty_items[tid]
            dirty_item.setText("●" if dirty else "")
            dirty_item._value = 1 if dirty else 0
            dirty_item.setToolTip("未保存の変更があるためアンロードできません" if dirty else "")

        self._update_summary()

    def _update_summary(self):
        n_sources = len(self._source_rows)
        n_trees = len(self._tree_rows)
        total_points = (sum(r.n_points for r in self._source_rows)
                         + sum(r.n_points for r in self._tree_rows))
        total_bytes = (sum(r.est_bytes for r in self._source_rows)
                        + sum(r.est_bytes for r in self._tree_rows))
        self._summary_label.setText(
            f"ソース {n_sources} 件 / 個体 {n_trees} 件 ・ "
            f"全点数 {format_point_count(total_points)} ・ "
            f"全ロードで約 {format_bytes(total_bytes)}"
        )
        self._summary_label.setStyleSheet(
            "color: red;" if total_bytes > _MEMORY_WARN_BYTES else "")
