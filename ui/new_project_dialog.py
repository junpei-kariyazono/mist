"""
new_project_dialog.py
======================
「New Project」で作成先のフォルダを決めるダイアログ（docs/project_open_close_plan.md §11）。

プロジェクト名（フォルダ名になる）と作成先の場所を1画面で入力させる。実際の
`mkdir` はこのダイアログの責務ではなく、呼び出し側（`MistApp._on_new_project`）が
既存プロジェクトを踏まないかの確認（`core.project_store.looks_like_project`）を
済ませたあとに行う（ui/export_dialog.pyと同様、ダイアログは選択結果を返すだけ）。

関数一覧：
──────────────────────────────────────
NewProjectDialog.folder            ：　入力中の場所+名前を結合したPathを返す
NewProjectDialog.get_new_project_folder：　ダイアログを表示し、作成先Pathを返す（キャンセル時None）
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QFileDialog, QMessageBox, QDialogButtonBox,
)

from core import project_store as ps


class NewProjectDialog(QDialog):

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("New Project")

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Project name:"))
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("e.g. forest_plot_01")
        self._name_edit.textChanged.connect(self._on_input_changed)
        layout.addWidget(self._name_edit)

        layout.addWidget(QLabel("Location:"))
        location_row = QHBoxLayout()
        self._location_edit = QLineEdit(str(Path.home()))
        self._location_edit.setReadOnly(True)
        self._location_edit.textChanged.connect(self._on_input_changed)
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._on_browse_clicked)
        location_row.addWidget(self._location_edit, stretch=1)
        location_row.addWidget(btn_browse)
        layout.addLayout(location_row)

        self._preview_label = QLabel("")
        self._preview_label.setStyleSheet("color: #888; font-size: 8pt;")
        self._preview_label.setWordWrap(True)
        layout.addWidget(self._preview_label)

        self._buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)

        self.resize(420, 180)
        self._on_input_changed()

    def _on_browse_clicked(self):
        chosen = QFileDialog.getExistingDirectory(
            self, "Select the parent folder", self._location_edit.text()
        )
        if chosen:
            self._location_edit.setText(chosen)

    def _on_input_changed(self):
        name = self._name_edit.text().strip()
        ok_button = self._buttons.button(QDialogButtonBox.Ok)
        ok_button.setEnabled(bool(name) and bool(self._location_edit.text()))
        self._preview_label.setText(
            f"Will create: {self.folder()}" if name else ""
        )

    def folder(self) -> Path:
        """入力中の場所+名前を結合したPathを返す（末尾の空白は含めない）。"""
        return Path(self._location_edit.text()) / self._name_edit.text().strip()

    def accept(self):
        """OK押下時の検証。不正な名前なら閉じずに警告する（§11）。"""
        name = self._name_edit.text().strip()
        if not ps.is_valid_project_name(name):
            QMessageBox.warning(
                self, "Invalid project name",
                f'"{name}" cannot be used as a folder name.\n\n'
                "It must not be empty, must not contain "
                '\\ / : * ? " < > | , '
                "and must not end with a space or a period."
            )
            return
        super().accept()

    @staticmethod
    def get_new_project_folder(parent) -> Path | None:
        dialog = NewProjectDialog(parent)
        if dialog.exec_() == QDialog.Accepted:
            return dialog.folder()
        return None
