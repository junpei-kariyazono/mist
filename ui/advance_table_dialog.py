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

関数一覧：
──────────────────────────────────────
AdvanceTableDialog._build_source_tab   ：　Sourceタブのテーブルを構築する
AdvanceTableDialog._build_tree_tab     ：　Treeタブのテーブルを構築する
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
    QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from core.format_utils import format_point_count
from core.object_table import build_source_rows, build_tree_rows, format_bytes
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

        tabs = QTabWidget()
        self._source_table = self._build_source_tab()
        self._tree_table = self._build_tree_tab()
        tabs.addTab(self._source_table, f"Source ({len(self._source_rows)})")
        tabs.addTab(self._tree_table, f"Tree ({len(self._tree_rows)})")
        layout.addWidget(tabs, stretch=1)

        self._summary_label = QLabel("")
        layout.addWidget(self._summary_label)
        self._update_summary()

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("閉じる")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.resize(1000, 600)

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

            table.setItem(row, 1, QTableWidgetItem(Path(r.name).stem))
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

            table.setItem(row, 2, QTableWidgetItem(r.name))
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
        目録は変わらないので行の作り直し・並べ替え・スクロール位置の復元は要らない。"""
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
