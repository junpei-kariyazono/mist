"""
distance_table_dialog.py
=========================
「Target」セクションの「詳細」ボタンから開く、各Sourceの統計値（点数・未分類%・
ターゲットとの最近傍距離）をExcel風の表で一覧表示する読み取り専用ダイアログ。

関数一覧：
──────────────────────────────────────
DistanceTableDialog：　行データ (source_id, display_name, point_count, unclassified_pct,
                       distance_or_None) を受け取り、ソート可能なテーブルとして表示する
"""

from __future__ import annotations

from PyQt5.QtCore import Qt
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

    def __init__(self, parent, target_name: str | None,
                 rows: list[tuple[int, str, int, float, float | None]]):
        super().__init__(parent)
        title = "Source統計・距離一覧"
        if target_name is not None:
            title += f"（ターゲット: {target_name}）"
        self.setWindowTitle(title)
        self.resize(520, 400)

        layout = QVBoxLayout(self)

        table = QTableWidget(len(rows), 4, self)
        table.setHorizontalHeaderLabels(["Source", "点数", "未分類%", "ターゲットとの距離"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)

        # setSortingEnabled(True) は全行を埋め終えてから呼ぶこと。埋めている途中で
        # 有効にすると、行を追加するたびに再ソートが走り、まだ他の列を設定していない
        # 行がずれて空セルが残る（Qtの既知の挙動）。
        for r, (_source_id, name, points, pct, dist) in enumerate(rows):
            table.setItem(r, 0, QTableWidgetItem(name))
            table.setItem(r, 1, _NumericTableItem(points, f"{points:,}"))
            table.setItem(r, 2, _NumericTableItem(pct, f"{pct:.0f}%"))
            dist_value = dist if dist is not None else float("inf")
            dist_text = f"{dist:.2f}" if dist is not None else "-"
            table.setItem(r, 3, _NumericTableItem(dist_value, dist_text))

        table.setSortingEnabled(True)
        # setSortingEnabled(True) 直後はQtの既定でcolumn 0降順になるため、
        # 初期表示はSource名の昇順に明示し直す。
        table.sortByColumn(0, Qt.AscendingOrder)

        layout.addWidget(table)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
