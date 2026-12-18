"""
properties_dialog.py
====================
プロジェクトパネル・ロード済みパネルの行の右クリック「Properties...」から開く、
ソース・個体1件の詳細を見るだけのダイアログ。

中身は `core/object_properties.py` の (項目名, 値) の一覧をそのまま2列に並べる。
値はマウスで選択・コピーできる（元ファイルのパスを貼り付けたい場面のため）。
何も書き換えないので、閉じるボタンだけを持つ。

関数一覧：
──────────────────────────────────────
PropertiesDialog.show_properties ：　ダイアログをモーダルで表示する
"""

from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout,
)


class PropertiesDialog(QDialog):

    def __init__(self, title: str, rows: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignTop)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        for key, value in rows:
            label = QLabel(key)
            label.setStyleSheet("color: #888;")
            field = QLabel(value)
            field.setTextInteractionFlags(Qt.TextSelectableByMouse)
            field.setWordWrap(True)
            form.addRow(label, field)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    @staticmethod
    def show_properties(title: str, rows: list[tuple[str, str]], parent=None) -> None:
        dlg = PropertiesDialog(title, rows, parent)
        dlg.exec_()
        dlg.deleteLater()
