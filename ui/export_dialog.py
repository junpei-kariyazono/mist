"""
export_dialog.py
=================
点群出力時に出力対象（上部：ソース、中段：個体、下段：remain）を選択するダイアログ。

関数一覧：
──────────────────────────────────────
ExportSelectionDialog.selected_source_ids       ：　チェックされているソースidの一覧を返す
ExportSelectionDialog.selected_tree_ids         ：　チェックされている個体idの一覧を返す
ExportSelectionDialog.selected_remain_source_ids：　チェックされているremainソースidの一覧を返す
ExportSelectionDialog.get_selected_ids          ：　ダイアログを表示し、選択結果を返す（キャンセル時None）
"""

from __future__ import annotations

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QWidget, QCheckBox,
    QDialogButtonBox,
)

from ui.widgets import _ColorSwatch, _make_separator
from ui.right_panel import _section_label


class ExportSelectionDialog(QDialog):

    def __init__(self, parent, source_names: dict[int, str], source_colors: dict[int, list[float]],
                 tree_names: dict[int, str], tree_colors: dict[int, list[float]],
                 remain_counts: dict[int, int]):
        super().__init__(parent)
        self.setWindowTitle("出力する点群を選択")

        self._source_checkboxes: dict[int, QCheckBox] = {}
        self._tree_checkboxes: dict[int, QCheckBox] = {}
        self._remain_checkboxes: dict[int, QCheckBox] = {}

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

        remain_sources = {sid: cnt for sid, cnt in remain_counts.items() if cnt > 0}

        if source_names:
            list_layout.addWidget(_section_label("Source (unclassified only)"))
            for source_id, name in source_names.items():
                row = QWidget()
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                checkbox = QCheckBox()
                checkbox.setChecked(True)
                row_layout.addWidget(checkbox)
                row_layout.addWidget(_ColorSwatch(source_colors[source_id]))
                row_layout.addWidget(QLabel(name))
                row_layout.addStretch()
                list_layout.addWidget(row)
                self._source_checkboxes[source_id] = checkbox

        if source_names and tree_names:
            list_layout.addWidget(_make_separator())

        if tree_names:
            list_layout.addWidget(_section_label("Tree"))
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
                self._tree_checkboxes[tree_id] = checkbox

        if (source_names or tree_names) and remain_sources:
            list_layout.addWidget(_make_separator())

        if remain_sources:
            list_layout.addWidget(_section_label("Remain"))
            for source_id in remain_sources:
                name = source_names.get(source_id, str(source_id))
                row = QWidget()
                row_layout = QHBoxLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                checkbox = QCheckBox()
                checkbox.setChecked(True)
                row_layout.addWidget(checkbox)
                row_layout.addWidget(QLabel(name))
                row_layout.addStretch()
                list_layout.addWidget(row)
                self._remain_checkboxes[source_id] = checkbox

        list_layout.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll, stretch=1)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.resize(300, 500)

    def _set_all_checked(self, checked: bool):
        for checkbox in self._source_checkboxes.values():
            checkbox.setChecked(checked)
        for checkbox in self._tree_checkboxes.values():
            checkbox.setChecked(checked)
        for checkbox in self._remain_checkboxes.values():
            checkbox.setChecked(checked)

    def selected_source_ids(self) -> list[int]:
        return [source_id for source_id, checkbox in self._source_checkboxes.items() if checkbox.isChecked()]

    def selected_tree_ids(self) -> list[int]:
        return [tree_id for tree_id, checkbox in self._tree_checkboxes.items() if checkbox.isChecked()]

    def selected_remain_source_ids(self) -> list[int]:
        return [source_id for source_id, checkbox in self._remain_checkboxes.items() if checkbox.isChecked()]

    @staticmethod
    def get_selected_ids(parent, source_names: dict[int, str], source_colors: dict[int, list[float]],
                          tree_names: dict[int, str], tree_colors: dict[int, list[float]],
                          remain_counts: dict[int, int]
                          ) -> tuple[list[int], list[int], list[int]] | None:
        dialog = ExportSelectionDialog(parent, source_names, source_colors, tree_names, tree_colors, remain_counts)
        if dialog.exec_() == QDialog.Accepted:
            return dialog.selected_source_ids(), dialog.selected_tree_ids(), dialog.selected_remain_source_ids()
        return None
