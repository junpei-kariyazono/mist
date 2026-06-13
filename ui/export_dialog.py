"""
export_dialog.py
=================
個体出力時に出力対象の個体を選択するダイアログ。

関数一覧：
──────────────────────────────────────
TreeExportDialog.selected_tree_ids   ：　チェックされているtree_idの一覧を返す
TreeExportDialog.get_selected_tree_ids：　ダイアログを表示し、選択結果を返す（キャンセル時None）
"""

from __future__ import annotations

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QWidget, QCheckBox,
    QDialogButtonBox,
)

from ui.widgets import _ColorSwatch


class TreeExportDialog(QDialog):

    def __init__(self, parent, tree_names: dict[int, str], tree_colors: dict[int, list[float]]):
        super().__init__(parent)
        self.setWindowTitle("出力する個体を選択")

        self._checkboxes: dict[int, QCheckBox] = {}

        layout = QVBoxLayout(self)

        select_buttons = QHBoxLayout()
        btn_all = QPushButton("全選択")
        btn_none = QPushButton("全解除")
        btn_all.clicked.connect(lambda: self._set_all_checked(True))
        btn_none.clicked.connect(lambda: self._set_all_checked(False))
        select_buttons.addWidget(btn_all)
        select_buttons.addWidget(btn_none)
        select_buttons.addStretch()
        layout.addLayout(select_buttons)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        list_layout = QVBoxLayout(container)
        list_layout.setSpacing(2)
        list_layout.setContentsMargins(2, 2, 2, 2)
        for tree_id, name in tree_names.items():
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            checkbox = QCheckBox()
            checkbox.setChecked(True)
            row_layout.addWidget(checkbox)
            row_layout.addWidget(_ColorSwatch(tree_colors[tree_id]))
            row_layout.addWidget(QLabel(name))
            row_layout.addStretch()
            list_layout.addWidget(row)
            self._checkboxes[tree_id] = checkbox
        list_layout.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll, stretch=1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.resize(300, 400)

    def _set_all_checked(self, checked: bool):
        for checkbox in self._checkboxes.values():
            checkbox.setChecked(checked)

    def selected_tree_ids(self) -> list[int]:
        return [tree_id for tree_id, checkbox in self._checkboxes.items() if checkbox.isChecked()]

    @staticmethod
    def get_selected_tree_ids(parent, tree_names: dict[int, str], tree_colors: dict[int, list[float]]) -> list[int] | None:
        dialog = TreeExportDialog(parent, tree_names, tree_colors)
        if dialog.exec_() == QDialog.Accepted:
            return dialog.selected_tree_ids()
        return None
