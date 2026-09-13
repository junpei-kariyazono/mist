"""
loaded_table_dialog.py
========================
「ロード済み」グループ見出しの「Advance」ボタンから開く、いまメモリにあるプール
（未分類プール・個体プール）の実測値を一覧するモーダルダイアログ
（docs/loaded_advance_table_plan.md §4.3）。

行データは `core/object_table.py` の `build_loaded_rows`（GUI非依存）がプールの
`xyz` から実測して組み立てる。永続層（`project.json` / `revs/` / `data/`）にも
`.npy` にも一切触らず、読むのは既にメモリにある配列だけである（§1.1）。
行の操作は表示 / 非表示（eye）のみで、実処理はここでは行わず
`sig_visibility_requested(kind, ident, visible)` を出して `main.py` の既存ハンドラ
（`_on_source_visibility` / `_on_tree_visibility`）へ委ねる（§1）。

コンストラクタは `TreeStore` を取らない。実測に時間がかかる（プール数本で1秒に
届きうる、§3.2）ため、行と表示フラグは `main.py` が busy ダイアログの中で組んで渡す。
モーダルなので開いている間はプールが変わらず、`store` を持ち続ける理由が無い。

数値列は `ui.advance_table_dialog` の `_NumItem` / `_TABLE_STYLE` をそのまま import
して使い、同じクラスを定義し直さない（計画§2.4）。eye セルは `ui.widgets._EyeToggle`
で、クロージャは行番号ではなく `source_id` / `tree_id` で束縛する（ソートで行が動く
ため、§3.5）。

関数一覧：
──────────────────────────────────────
LoadedTableDialog._build_tab        ：　Source/Tree共通のテーブルを1本構築する
LoadedTableDialog._make_eye_cell    ：　行左端のeyeセルを作る（クロージャはidentで束縛）
LoadedTableDialog._on_eye_toggled   ：　eye押下時、表示フラグの写しを更新しシグナルを出す
LoadedTableDialog._update_summary   ：　下部の要約ラベル（件数・表示数・点数・実メモリ）を更新する
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
    QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from core.format_utils import format_point_count
from core.object_table import (
    LoadedRow, SOURCE_BYTES_PER_POINT, TREE_BYTES_PER_POINT, format_bytes,
)
from ui.advance_table_dialog import _NumItem, _TABLE_STYLE
from ui.adjacent_load_dialog import _MEMORY_WARN_BYTES
from ui.widgets import _EyeToggle

_COLUMNS = ["", "Name", "点数", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y"]


class LoadedTableDialog(QDialog):

    sig_visibility_requested = pyqtSignal(str, int, bool)   # (kind, ident, 表示)

    def __init__(self, parent,
                 source_rows: list[LoadedRow], tree_rows: list[LoadedRow],
                 source_visible: dict[int, bool], tree_visible: dict[int, bool]):
        super().__init__(parent)
        self.setWindowTitle("Advance（ロード済み）")
        self._source_rows = source_rows
        self._tree_rows = tree_rows
        # 開いた時点の値を自分の写しとして持つ（以後どちらが真かで迷わない、§4.3）
        self._source_visible = dict(source_visible)
        self._tree_visible = dict(tree_visible)

        layout = QVBoxLayout(self)

        tabs = QTabWidget()
        self._source_table = self._build_tab("source", self._source_rows, self._source_visible)
        self._tree_table = self._build_tab("tree", self._tree_rows, self._tree_visible)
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

        self.resize(760, 520)

    # ──────────────────────────────────────

    def _build_tab(self, kind: str, rows: list[LoadedRow],
                    visible: dict[int, bool]) -> QTableWidget:
        table = QTableWidget(len(rows), len(_COLUMNS))
        table.setHorizontalHeaderLabels(_COLUMNS)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.setStyleSheet(_TABLE_STYLE)

        for row, r in enumerate(rows):
            cell = self._make_eye_cell(kind, r.ident, visible.get(r.ident, True))
            table.setCellWidget(row, 0, cell)

            name_text = Path(r.name).stem if kind == "source" else r.name
            table.setItem(row, 1, QTableWidgetItem(name_text))
            table.setItem(row, 2, _NumItem(format_point_count(r.n_points), r.n_points))
            table.setItem(row, 3, _NumItem(f"{r.size_x:.1f}", r.size_x))
            table.setItem(row, 4, _NumItem(f"{r.size_y:.1f}", r.size_y))
            table.setItem(row, 5, _NumItem(f"{r.size_z:.1f}", r.size_z))
            table.setItem(row, 6, _NumItem(f"{r.center_x:.1f}", r.center_x))
            table.setItem(row, 7, _NumItem(f"{r.center_y:.1f}", r.center_y))

        table.resizeColumnsToContents()
        table.resizeRowsToContents()
        table.horizontalHeader().setStretchLastSection(False)
        table.setSortingEnabled(True)  # 行を入れ終えてから立てる（Qtの定石、§4.3）
        return table

    def _make_eye_cell(self, kind: str, ident: int, visible: bool) -> QWidget:
        """行左端のeye。クロージャは行番号ではなくIDで束縛する（§3.5）。"""
        cell = QWidget()
        h = QHBoxLayout(cell)
        h.setContentsMargins(0, 0, 0, 0)
        eye = _EyeToggle(checked=visible)
        eye.setToolTip("表示 / 非表示")
        eye.toggled.connect(
            lambda checked, k=kind, i=ident: self._on_eye_toggled(k, i, checked))
        h.addWidget(eye, alignment=Qt.AlignCenter)
        return cell

    def _on_eye_toggled(self, kind: str, ident: int, visible: bool):
        (self._source_visible if kind == "source" else self._tree_visible)[ident] = visible
        self.sig_visibility_requested.emit(kind, ident, visible)
        self._update_summary()      # シグナルは直結なので戻った時点で反映済み

    def _update_summary(self):
        n_sources = len(self._source_rows)
        n_trees = len(self._tree_rows)
        n_sources_visible = sum(
            1 for r in self._source_rows if self._source_visible.get(r.ident, True))
        n_trees_visible = sum(
            1 for r in self._tree_rows if self._tree_visible.get(r.ident, True))
        total_points = (sum(r.n_points for r in self._source_rows)
                         + sum(r.n_points for r in self._tree_rows))
        total_bytes = (sum(r.n_points * SOURCE_BYTES_PER_POINT for r in self._source_rows)
                        + sum(r.n_points * TREE_BYTES_PER_POINT for r in self._tree_rows))
        self._summary_label.setText(
            f"ソース {n_sources} 件（表示 {n_sources_visible} 件）/ "
            f"個体 {n_trees} 件（表示 {n_trees_visible} 件） ・ "
            f"ロード済み点数 {format_point_count(total_points)} ・ "
            f"実メモリ 約 {format_bytes(total_bytes)}"
        )
        self._summary_label.setStyleSheet(
            "color: red;" if total_bytes > _MEMORY_WARN_BYTES else "")
