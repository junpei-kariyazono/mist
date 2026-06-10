"""
panel.py
========
左サイドパネル（最小構成）。
- LASフォルダを開く
- ソースファイル一覧（表示/非表示）
- ポリゴン選択ボタン
- クリップ操作（Undo / リセット）
"""

from __future__ import annotations

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QCheckBox, QScrollArea,
    QGroupBox, QFrame,
)
from PyQt5.QtCore import Qt, pyqtSignal


class SidePanel(QWidget):

    # シグナル
    sig_open_folder       = pyqtSignal()            # LASフォルダを開く
    sig_source_visibility = pyqtSignal(str, bool)   # (source_name, visible)
    sig_polygon_select    = pyqtSignal()            # ポリゴン選択開始
    sig_clip_undo         = pyqtSignal()
    sig_clip_reset        = pyqtSignal()
    sig_hide_selected     = pyqtSignal()            # 選択範囲を非表示

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(220)
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(8, 8, 8, 8)

        # タイトル
        title = QLabel("MIST")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #4a9eff;")
        layout.addWidget(title)

        sub = QLabel("Manual Individual tree\nSegmentation Tool")
        sub.setStyleSheet("font-size: 10px; color: #888;")
        layout.addWidget(sub)

        layout.addWidget(_make_separator())

        # ── LAS読み込み ──
        btn_open = QPushButton("LASフォルダを開く")
        btn_open.clicked.connect(self.sig_open_folder.emit)
        layout.addWidget(btn_open)

        layout.addWidget(_make_separator())

        # ── ポリゴン選択・クリップ ──
        layout.addWidget(self._make_clip_group())

        layout.addWidget(_make_separator())

        # ── ソース一覧 ──
        layout.addWidget(QLabel("ソースファイル"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMaximumHeight(200)
        self._source_container = QWidget()
        self._source_layout = QVBoxLayout(self._source_container)
        self._source_layout.setSpacing(2)
        self._source_layout.setContentsMargins(2, 2, 2, 2)
        scroll.setWidget(self._source_container)
        layout.addWidget(scroll)

        layout.addStretch()

        # ステータス表示
        self._lbl_status = QLabel("")
        self._lbl_status.setStyleSheet("color: #aaa; font-size: 10px;")
        self._lbl_status.setWordWrap(True)
        layout.addWidget(self._lbl_status)

    def _make_clip_group(self) -> QGroupBox:
        group = QGroupBox("ポリゴン選択・クリップ")
        layout = QVBoxLayout(group)
        layout.setSpacing(6)

        self._btn_polygon = QPushButton("ポリゴン選択開始")
        self._btn_polygon.setStyleSheet(
            "background-color: #1e4d1e; font-weight: bold;"
        )
        self._btn_polygon.clicked.connect(self._on_polygon_clicked)
        layout.addWidget(self._btn_polygon)

        self._btn_hide = QPushButton("選択範囲を非表示")
        self._btn_hide.setEnabled(False)
        self._btn_hide.clicked.connect(self.sig_hide_selected.emit)
        layout.addWidget(self._btn_hide)

        btn_row = QHBoxLayout()
        btn_undo = QPushButton("← Undo")
        btn_undo.clicked.connect(self.sig_clip_undo.emit)
        btn_reset = QPushButton("全表示に戻す")
        btn_reset.clicked.connect(self.sig_clip_reset.emit)
        btn_row.addWidget(btn_undo)
        btn_row.addWidget(btn_reset)
        layout.addLayout(btn_row)

        return group

    # ──────────────────────────────────────
    # ソース一覧の更新
    # ──────────────────────────────────────

    def update_sources(self, source_names: list[str]):
        _clear_layout(self._source_layout)
        for name in source_names:
            cb = QCheckBox(name)
            cb.setChecked(True)
            cb.stateChanged.connect(
                lambda state, n=name: self.sig_source_visibility.emit(n, state == Qt.Checked)
            )
            self._source_layout.addWidget(cb)
        self._source_layout.addStretch()

    def set_status(self, text: str):
        self._lbl_status.setText(text)

    def set_hide_button_enabled(self, enabled: bool):
        self._btn_hide.setEnabled(enabled)

    # ──────────────────────────────────────
    # 内部スロット
    # ──────────────────────────────────────

    def _on_polygon_clicked(self):
        self._btn_polygon.setStyleSheet(
            "background-color: #4d1e1e; font-weight: bold;"
        )
        self._btn_polygon.setText("選択中... (Escでキャンセル)")
        self.sig_polygon_select.emit()

    def reset_polygon_button(self):
        """選択終了・キャンセル後にボタンを戻す"""
        self._btn_polygon.setStyleSheet(
            "background-color: #1e4d1e; font-weight: bold;"
        )
        self._btn_polygon.setText("ポリゴン選択開始")


# ──────────────────────────────────────
# ユーティリティ
# ──────────────────────────────────────

def _make_separator() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setStyleSheet("color: #444;")
    return line


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()