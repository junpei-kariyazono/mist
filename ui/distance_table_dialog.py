"""
distance_table_dialog.py
=========================
Sourceセクションの「詳細」ボタンから開く、各Sourceの統計値（点数・未分類%・
ターゲットとの最近傍距離）をExcel風の表で一覧表示するダイアログ。
ターゲットSourceの選択もこのダイアログ下部のプルダウンで行う（旧・右パネルの
Targetセクションから移設）。「計算」ボタンもこのダイアログ側にあり、押すと
main.py側で距離計算を実行してもらい、その結果でテーブルを更新する
（ダイアログ自体は開いたまま）。

関数一覧：
──────────────────────────────────────
DistanceTableDialog：　行データ (source_id, display_name, point_count, unclassified_pct,
                       distance_or_None) を受け取り、ソート可能なテーブルとして表示する
DistanceTableDialog.update_rows：　「計算」後にmain.pyから呼ばれ、テーブルの内容を再構築する
DistanceTableDialog.update_target：　ターゲット変更後にmain.pyから呼ばれ、タイトル・
                                    計算ボタンの有効状態・テーブルをまとめて更新する

[シグナル]
sig_compute_clicked：　「計算」ボタン押下（実際の距離計算はmain.py側が行う）
sig_target_changed：　ターゲット選択プルダウンで新しい source_id を選んだ
sig_source_visibility：　表左端の目アイコン列で表示/非表示を切り替えた (source_id, visible)
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QTableWidget, QTableWidgetItem,
    QDialogButtonBox, QHeaderView, QAbstractItemView,
)

from ui.widgets import _EyeToggle


class _NumericTableItem(QTableWidgetItem):
    """表示は文字列、並べ替えは数値で行うテーブルセル。"""

    def __init__(self, value: float, text: str):
        super().__init__(text)
        self._value = value
        self.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def __lt__(self, other):
        if isinstance(other, _NumericTableItem):
            return self._value < other._value
        return super().__lt__(other)


class DistanceTableDialog(QDialog):

    sig_compute_clicked = pyqtSignal()  # 「計算」ボタン押下（実際の計算はmain.py側が行う）
    sig_target_changed = pyqtSignal(int)  # ターゲットに選んだ source_id
    sig_source_visibility = pyqtSignal(int, bool)  # (source_id, visible)

    def __init__(self, parent, source_names: dict[int, str], target_source_id: int | None,
                 target_name: str | None,
                 rows: list[tuple[int, str, int, float, float | None]],
                 source_visible: dict[int, bool]):
        super().__init__(parent)
        self._source_names = source_names
        self._target_source_id = target_source_id
        self._source_visible = dict(source_visible)
        self.setWindowTitle(self._title_for(target_name))
        self.resize(520, 400)

        layout = QVBoxLayout(self)

        self._table = QTableWidget(0, 5, self)
        self._table.setHorizontalHeaderLabels(["", "Source", "Point num.", "Progress", "Cloud to Cloud"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionMode(QAbstractItemView.NoSelection)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        self._table.setColumnWidth(0, 28)
        header.setSectionResizeMode(self._table.columnCount() - 1, QHeaderView.Stretch)
        header.sortIndicatorChanged.connect(self._reattach_visibility_widgets)
        self._populate(rows)
        layout.addWidget(self._table)

        target_row = QWidget()
        target_h = QHBoxLayout(target_row)
        target_h.setContentsMargins(0, 0, 0, 0)
        target_lbl = QLabel("Target (★):")
        target_h.addWidget(target_lbl)
        # プルダウンで target source を直接選択する（先頭は未選択プレースホルダ）。
        self._target_combo = QComboBox()
        self._target_combo.setCursor(Qt.PointingHandCursor)
        self._populate_target_combo()
        self._target_combo.activated.connect(self._on_target_combo_changed)
        target_h.addWidget(self._target_combo, stretch=1)
        layout.addWidget(target_row)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self._compute_btn = buttons.addButton("Calculate C2C", QDialogButtonBox.ActionRole)
        self._compute_btn.setEnabled(target_name is not None)
        self._compute_btn.clicked.connect(self.sig_compute_clicked.emit)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def _title_for(self, target_name: str | None) -> str:
        title = "Source Statistics / Distance Table"
        if target_name is not None:
            title += f" (Target: {target_name})"
        return title

    def _populate_target_combo(self):
        self._target_combo.blockSignals(True)
        self._target_combo.clear()
        self._target_combo.addItem("unselected", None)  # index 0 = 未選択
        for sid in sorted(self._source_names.keys(), key=lambda s: Path(self._source_names[s]).stem):
            self._target_combo.addItem(Path(self._source_names[sid]).stem, sid)
        idx = self._target_combo.findData(self._target_source_id)
        self._target_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._target_combo.blockSignals(False)

    def _on_target_combo_changed(self, index: int):
        source_id = self._target_combo.itemData(index)
        if source_id is None:  # unselected 項目を選んでも何もしない
            return
        self._target_source_id = source_id
        self.sig_target_changed.emit(source_id)

    def _set_visibility_widget(self, row: int, source_id: int):
        toggle = _EyeToggle(checked=self._source_visible.get(source_id, True))
        toggle.toggled.connect(
            lambda checked, sid=source_id: self.sig_source_visibility.emit(sid, checked)
        )
        # setCellWidgetはセル矩形の左上を原点に固定サイズのウィジェットを置くため、
        # 中央揃えのラッパーを挟んで縦方向の見た目を揃える。
        wrapper = QWidget()
        wrapper_layout = QHBoxLayout(wrapper)
        wrapper_layout.setContentsMargins(0, 0, 0, 0)
        wrapper_layout.addWidget(toggle, alignment=Qt.AlignCenter)
        self._table.setCellWidget(row, 0, wrapper)

    def _reattach_visibility_widgets(self, *_args):
        """ソート直後、setCellWidgetのウィジェットはビュー上の行位置に残ったままズレるため、
        列1(Source)に保持したsource_idを頼りに現在の行順で作り直す（Qtの既知の挙動対策）。"""
        for r in range(self._table.rowCount()):
            item = self._table.item(r, 1)
            if item is None:
                continue
            self._set_visibility_widget(r, item.data(Qt.UserRole))

    def _populate(self, rows: list[tuple[int, str, int, float, float | None]]):
        self._table.setSortingEnabled(False)
        self._table.setRowCount(len(rows))
        # setSortingEnabled(True) は全行を埋め終えてから呼ぶこと。埋めている途中で
        # 有効にすると、行を追加するたびに再ソートが走り、まだ他の列を設定していない
        # 行がずれて空セルが残る（Qtの既知の挙動）。
        for r, (source_id, name, points, pct, dist) in enumerate(rows):
            self._table.setItem(r, 0, QTableWidgetItem(""))  # ウィジェット埋め込み用プレースホルダ
            self._set_visibility_widget(r, source_id)
            name_item = QTableWidgetItem(name)
            name_item.setData(Qt.UserRole, source_id)  # ソート後にトグルを再紐付けするため保持
            self._table.setItem(r, 1, name_item)
            self._table.setItem(r, 2, _NumericTableItem(points, f"{points:,}"))
            self._table.setItem(r, 3, _NumericTableItem(pct, "Done" if pct == 0 else f"{pct:.1f}%"))
            dist_value = dist if dist is not None else float("inf")
            dist_text = f"{dist:.2f}" if dist is not None else "-"
            self._table.setItem(r, 4, _NumericTableItem(dist_value, dist_text))

        self._table.setSortingEnabled(True)
        # setSortingEnabled(True) 直後はQtの既定で列1降順になるため、
        # 初期表示はSource名の昇順に明示し直す。
        self._table.sortByColumn(1, Qt.AscendingOrder)

    def update_rows(self, rows: list[tuple[int, str, int, float, float | None]],
                     source_visible: dict[int, bool]):
        """「計算」実行後にmain.pyから呼ばれ、テーブルの内容を再構築する。"""
        self._source_visible = dict(source_visible)
        self._populate(rows)

    def update_target(self, target_name: str | None,
                       rows: list[tuple[int, str, int, float, float | None]],
                       source_visible: dict[int, bool]):
        """ターゲット変更後にmain.pyから呼ばれ、タイトル・計算ボタン・テーブルを更新する。"""
        self._source_visible = dict(source_visible)
        self.setWindowTitle(self._title_for(target_name))
        self._compute_btn.setEnabled(target_name is not None)
        self._populate(rows)
