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
ため、§3.5）。eyeセルは実ウィジェット（`setCellWidget`）なので、`_build_tab` の末尾で
`ui.widgets._keep_cell_widgets_positioned(table, 0)` をヘッダーの `sectionResized` に
直結し、列/行境界のドラッグリサイズ中も位置を追従させている（`ui/advance_table_dialog.py`
の操作列ボタンと同じ理由・同じ対処）。

タブと要約ラベルの間には C2C（点群間距離）の帯がある（`distance_fn` が渡されたときのみ、
docs/c2c_distance_plan.md §5.3）。対象を選んで「計算」を押すと `distance_fn(kind, ident)`
を呼び、返ってきた `{(kind, ident): float | None}` を `距離(m)` 列へ書き込んで両タブを
昇順に並べ替える。計算そのものはここでは行わない（コンストラクタで受け取った
コールバックに委ねるだけ、計画§6）。`TreeStore` は今回も受け取らない — 可変状態を
持ち込まず、`distance_fn` という「渡すと数値の dict が返る関数」だけを持つ。
実際の`distance_fn`（`MistApp._compute_c2c_distances`）は大きい点群を約10%に
ストライド間引きしてから計算する（計画§12）。このダイアログは間引きの有無を意識しない —
「計算」ボタンのツールチップで固定文言として案内するのみで、`distance_fn`の戻り値の
形は変えていない。

関数一覧：
──────────────────────────────────────
LoadedTableDialog._build_tab         ：　Source/Tree共通のテーブルを1本構築する
LoadedTableDialog._make_eye_cell     ：　行左端のeyeセルを作る（クロージャはidentで束縛）
LoadedTableDialog._on_eye_toggled    ：　eye押下時、表示フラグの写しを更新しシグナルを出す
LoadedTableDialog._update_summary    ：　下部の要約ラベル（件数・表示数・点数・実メモリ）を更新する
LoadedTableDialog._make_c2c_bar      ：　下部のC2C帯（対象コンボ・計算ボタン・状態ラベル）を作る
                          （docs/c2c_distance_plan.md §5.3）
LoadedTableDialog._on_c2c_clicked    ：　計算ボタン押下。distance_fnを呼び結果を両タブへ書き込む
LoadedTableDialog._apply_c2c_results ：　距離列を書き替えて昇順に並べ替える（IDはUserRoleから引く）
"""

from __future__ import annotations

import math
import time
from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from core.format_utils import format_point_count
from core.object_table import (
    LoadedRow, SOURCE_BYTES_PER_POINT, TREE_BYTES_PER_POINT, format_bytes,
)
from ui.advance_table_dialog import _NumItem, _TABLE_STYLE
from ui.adjacent_load_dialog import _MEMORY_WARN_BYTES
from ui.widgets import _EyeToggle, _keep_cell_widgets_positioned

_COLUMNS = ["", "Name", "点数", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "距離(m)"]
_DIST_COL = len(_COLUMNS) - 1


class LoadedTableDialog(QDialog):

    sig_visibility_requested = pyqtSignal(str, int, bool)   # (kind, ident, 表示)

    def __init__(self, parent,
                 source_rows: list[LoadedRow], tree_rows: list[LoadedRow],
                 source_visible: dict[int, bool], tree_visible: dict[int, bool],
                 distance_fn=None):     # (kind, ident) -> {(kind, ident): float | None}
        super().__init__(parent)
        self.setWindowTitle("Advance（ロード済み）")
        self._source_rows = source_rows
        self._tree_rows = tree_rows
        # 開いた時点の値を自分の写しとして持つ（以後どちらが真かで迷わない、§4.3）
        self._source_visible = dict(source_visible)
        self._tree_visible = dict(tree_visible)
        self._distance_fn = distance_fn

        layout = QVBoxLayout(self)

        tabs = QTabWidget()
        self._source_table = self._build_tab("source", self._source_rows, self._source_visible)
        self._tree_table = self._build_tab("tree", self._tree_rows, self._tree_visible)
        tabs.addTab(self._source_table, f"Source ({len(self._source_rows)})")
        tabs.addTab(self._tree_table, f"Tree ({len(self._tree_rows)})")
        layout.addWidget(tabs, stretch=1)

        if self._distance_fn is not None:
            layout.addWidget(self._make_c2c_bar())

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
            name_item = QTableWidgetItem(name_text)
            name_item.setData(Qt.UserRole, r.ident)   # ソートで行が動くのでIDはアイテムに持たせる
            table.setItem(row, 1, name_item)
            table.setItem(row, 2, _NumItem(format_point_count(r.n_points), r.n_points))
            table.setItem(row, 3, _NumItem(f"{r.size_x:.1f}", r.size_x))
            table.setItem(row, 4, _NumItem(f"{r.size_y:.1f}", r.size_y))
            table.setItem(row, 5, _NumItem(f"{r.size_z:.1f}", r.size_z))
            table.setItem(row, 6, _NumItem(f"{r.center_x:.1f}", r.center_x))
            table.setItem(row, 7, _NumItem(f"{r.center_y:.1f}", r.center_y))
            table.setItem(row, _DIST_COL, QTableWidgetItem(""))  # 列幅確保用。未実行の間は空

        table.resizeColumnsToContents()
        table.resizeRowsToContents()
        table.horizontalHeader().setStretchLastSection(False)
        table.setSortingEnabled(True)  # 行を入れ終えてから立てる（Qtの定石、§4.3）
        _keep_cell_widgets_positioned(table, 0)  # eyeセルをドラッグ中も追従させる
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

    # ──────────────────────────────────────
    # C2C（点群間距離、docs/c2c_distance_plan.md §5.3）
    # ──────────────────────────────────────

    def _make_c2c_bar(self) -> QWidget:
        """タブと要約ラベルの間に置くC2C帯。対象コンボ・計算ボタン・状態ラベル。"""
        bar = QWidget()
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)

        h.addWidget(QLabel("C2C 対象:"))
        self._c2c_combo = QComboBox()
        for r in self._source_rows:
            self._c2c_combo.addItem(f"ソース / {Path(r.name).stem}", ("source", r.ident))
        for r in self._tree_rows:
            self._c2c_combo.addItem(f"個体 / {r.name}", ("tree", r.ident))
        h.addWidget(self._c2c_combo, stretch=1)

        self._c2c_button = QPushButton("計算")
        self._c2c_button.setToolTip(
            "点数が多い点群は自動的に約10%に間引いてから計算します"
            "（結果は真の最短距離以上の安全側の近似値になることがあります）")
        self._c2c_button.clicked.connect(self._on_c2c_clicked)
        h.addWidget(self._c2c_button)

        self._c2c_status = QLabel("")
        h.addWidget(self._c2c_status, stretch=2)

        n_loaded = len(self._source_rows) + len(self._tree_rows)
        if n_loaded <= 1:
            self._c2c_button.setEnabled(False)
            self._c2c_combo.setEnabled(False)
            self._c2c_status.setText("比較する相手がありません（2 件以上ロードしてください）")

        return bar

    def _on_c2c_clicked(self):
        kind, ident = self._c2c_combo.currentData()
        target_row = next(
            r for r in (self._source_rows if kind == "source" else self._tree_rows)
            if r.ident == ident)

        start = time.perf_counter()
        results = self._distance_fn(kind, ident)
        elapsed = time.perf_counter() - start

        self._apply_c2c_results(results, (kind, ident))

        target_label = f"ソース / {Path(target_row.name).stem}" if kind == "source" \
            else f"個体 / {target_row.name}"
        self._c2c_status.setText(
            f"対象: {target_label}（{format_point_count(target_row.n_points)}） ・ "
            f"{elapsed:.1f} 秒")

    def _apply_c2c_results(self, results: dict, target_key: tuple[str, int]):
        for kind, table in (("source", self._source_table), ("tree", self._tree_table)):
            table.setSortingEnabled(False)          # 書き込みの前に必ず切る（§5.5の1）
            for row in range(table.rowCount()):
                ident = table.item(row, 1).data(Qt.UserRole)
                key = (kind, ident)
                if key == target_key:
                    item = _NumItem("対象", -math.inf)
                else:
                    d = results.get(key)
                    item = _NumItem("—", math.inf) if d is None else _NumItem(f"{d:.3f}", d)
                table.setItem(row, _DIST_COL, item)
            table.setSortingEnabled(True)
            table.sortItems(_DIST_COL, Qt.AscendingOrder)
