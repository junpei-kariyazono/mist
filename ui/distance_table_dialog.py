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
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QTableWidget, QTableWidgetItem,
    QDialogButtonBox, QHeaderView, QAbstractItemView,
)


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

    def __init__(self, parent, source_names: dict[int, str], target_source_id: int | None,
                 target_name: str | None,
                 rows: list[tuple[int, str, int, float, float | None]]):
        super().__init__(parent)
        self._source_names = source_names
        self._target_source_id = target_source_id
        self.setWindowTitle(self._title_for(target_name))
        self.resize(520, 400)

        layout = QVBoxLayout(self)

        self._table = QTableWidget(0, 4, self)
        self._table.setHorizontalHeaderLabels(["Source", "点数", "未分類%", "ターゲットとの距離"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(
            self._table.columnCount() - 1, QHeaderView.Stretch
        )
        self._populate(rows)
        layout.addWidget(self._table)

        target_row = QWidget()
        target_h = QHBoxLayout(target_row)
        target_h.setContentsMargins(0, 0, 0, 0)
        target_lbl = QLabel("Target:")
        target_h.addWidget(target_lbl)
        # プルダウンで target source を直接選択する（先頭は未選択プレースホルダ）。
        self._target_combo = QComboBox()
        self._target_combo.setCursor(Qt.PointingHandCursor)
        self._populate_target_combo()
        self._target_combo.activated.connect(self._on_target_combo_changed)
        target_h.addWidget(self._target_combo, stretch=1)
        layout.addWidget(target_row)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self._compute_btn = buttons.addButton("計算", QDialogButtonBox.ActionRole)
        self._compute_btn.setEnabled(target_name is not None)
        self._compute_btn.clicked.connect(self.sig_compute_clicked.emit)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def _title_for(self, target_name: str | None) -> str:
        title = "Source統計・距離一覧"
        if target_name is not None:
            title += f"（ターゲット: {target_name}）"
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

    def _populate(self, rows: list[tuple[int, str, int, float, float | None]]):
        self._table.setSortingEnabled(False)
        self._table.setRowCount(len(rows))
        # setSortingEnabled(True) は全行を埋め終えてから呼ぶこと。埋めている途中で
        # 有効にすると、行を追加するたびに再ソートが走り、まだ他の列を設定していない
        # 行がずれて空セルが残る（Qtの既知の挙動）。
        for r, (_source_id, name, points, pct, dist) in enumerate(rows):
            self._table.setItem(r, 0, QTableWidgetItem(name))
            self._table.setItem(r, 1, _NumericTableItem(points, f"{points:,}"))
            self._table.setItem(r, 2, _NumericTableItem(pct, f"{pct:.0f}%"))
            dist_value = dist if dist is not None else float("inf")
            dist_text = f"{dist:.2f}" if dist is not None else "-"
            self._table.setItem(r, 3, _NumericTableItem(dist_value, dist_text))

        self._table.setSortingEnabled(True)
        # setSortingEnabled(True) 直後はQtの既定でcolumn 0降順になるため、
        # 初期表示はSource名の昇順に明示し直す。
        self._table.sortByColumn(0, Qt.AscendingOrder)

    def update_rows(self, rows: list[tuple[int, str, int, float, float | None]]):
        """「計算」実行後にmain.pyから呼ばれ、テーブルの内容を再構築する。"""
        self._populate(rows)

    def update_target(self, target_name: str | None,
                       rows: list[tuple[int, str, int, float, float | None]]):
        """ターゲット変更後にmain.pyから呼ばれ、タイトル・計算ボタン・テーブルを更新する。"""
        self.setWindowTitle(self._title_for(target_name))
        self._compute_btn.setEnabled(target_name is not None)
        self._populate(rows)
