"""
distance_table_dialog.py
=========================
Sourceセクションの「詳細」ボタンから開く、各Sourceの統計値（点数・未分類%・
ターゲットとの最近傍距離）をExcel風の表で一覧表示するダイアログ。
「計算」ボタンもこのダイアログ側にあり、押すとmain.py側で距離計算を実行してもらい、
その結果でテーブルを更新する（ダイアログ自体は開いたまま）。

関数一覧：
──────────────────────────────────────
DistanceTableDialog：　行データ (source_id, display_name, point_count, unclassified_pct,
                       distance_or_None) を受け取り、ソート可能なテーブルとして表示する
DistanceTableDialog.update_rows：　「計算」後にmain.pyから呼ばれ、テーブルの内容を再構築する

[シグナル]
sig_compute_clicked：　「計算」ボタン押下（実際の距離計算はmain.py側が行う）
"""

from __future__ import annotations

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QTableWidget, QTableWidgetItem,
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

    def __init__(self, parent, target_name: str | None,
                 rows: list[tuple[int, str, int, float, float | None]]):
        super().__init__(parent)
        title = "Source統計・距離一覧"
        if target_name is not None:
            title += f"（ターゲット: {target_name}）"
        self.setWindowTitle(title)
        self.resize(520, 400)

        layout = QVBoxLayout(self)

        self._table = QTableWidget(0, 4, self)
        self._table.setHorizontalHeaderLabels(["Source", "点数", "未分類%", "ターゲットとの距離"])
        self._table.verticalHeader().setVisible(False)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self._populate(rows)
        layout.addWidget(self._table)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self._compute_btn = buttons.addButton("計算", QDialogButtonBox.ActionRole)
        self._compute_btn.setEnabled(target_name is not None)
        self._compute_btn.clicked.connect(self.sig_compute_clicked.emit)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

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
