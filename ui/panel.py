"""
panel.py
========
左サイドパネル。
- 高さフィルタースライダー
- ソースファイル一覧（表示/非表示）
- 個体一覧（表示/非表示/ロック）
- 操作ボタン群
"""

from __future__ import annotations
from typing import Callable, Optional

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QSlider, QCheckBox, QScrollArea,
    QGroupBox, QLineEdit, QSizePolicy, QFrame,
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPalette


class SidePanel(QWidget):
    """左サイドパネル"""

    # シグナル
    sig_z_filter_changed = pyqtSignal(float, float)   # (z_lo, z_hi)
    sig_z_filter_cleared = pyqtSignal()
    sig_source_visibility = pyqtSignal(str, bool)     # (source_name, visible)
    sig_tree_visibility = pyqtSignal(str, bool)        # (tree_id, visible)
    sig_tree_lock = pyqtSignal(str, bool)              # (tree_id, locked)
    sig_tree_selected = pyqtSignal(str)                # アクティブ個体変更
    sig_polygon_select = pyqtSignal()                  # ポリゴン選択開始
    sig_clip_undo = pyqtSignal()
    sig_clip_reset = pyqtSignal()
    sig_new_tree = pyqtSignal(str)                     # (tree_id)
    sig_save_project = pyqtSignal()
    sig_export_all = pyqtSignal()
    sig_export_active = pyqtSignal()
    sig_top_view = pyqtSignal()
    sig_reset_camera = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(260)
        self._z_min = 0.0
        self._z_max = 50.0
        self._active_tree: Optional[str] = None

        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(4)
        layout.setContentsMargins(6, 6, 6, 6)

        # タイトル
        title = QLabel("MIST")
        title.setStyleSheet("font-size: 18px; font-weight: bold; color: #4a9eff;")
        layout.addWidget(title)

        sub = QLabel("Manual Individual tree\nSegmentation Tool")
        sub.setStyleSheet("font-size: 10px; color: #888;")
        layout.addWidget(sub)

        layout.addWidget(self._make_separator())

        # ── 高さフィルター ──
        layout.addWidget(self._make_z_filter_group())
        layout.addWidget(self._make_separator())

        # ── ポリゴン選択 ──
        layout.addWidget(self._make_selection_group())
        layout.addWidget(self._make_separator())

        # ── ソース一覧 ──
        layout.addWidget(QLabel("ソースファイル"))
        self._source_scroll = QScrollArea()
        self._source_scroll.setWidgetResizable(True)
        self._source_scroll.setMaximumHeight(120)
        self._source_container = QWidget()
        self._source_layout = QVBoxLayout(self._source_container)
        self._source_layout.setSpacing(2)
        self._source_layout.setContentsMargins(2, 2, 2, 2)
        self._source_scroll.setWidget(self._source_container)
        layout.addWidget(self._source_scroll)

        layout.addWidget(self._make_separator())

        # ── 個体一覧 ──
        layout.addWidget(QLabel("個体リスト"))
        self._tree_scroll = QScrollArea()
        self._tree_scroll.setWidgetResizable(True)
        self._tree_container = QWidget()
        self._tree_layout = QVBoxLayout(self._tree_container)
        self._tree_layout.setSpacing(2)
        self._tree_layout.setContentsMargins(2, 2, 2, 2)
        self._tree_scroll.setWidget(self._tree_container)
        layout.addWidget(self._tree_scroll)

        # 新規個体作成
        new_tree_row = QHBoxLayout()
        self._new_tree_edit = QLineEdit()
        self._new_tree_edit.setPlaceholderText("tree_id")
        new_tree_btn = QPushButton("+ 新規個体")
        new_tree_btn.clicked.connect(self._on_new_tree)
        new_tree_row.addWidget(self._new_tree_edit)
        new_tree_row.addWidget(new_tree_btn)
        layout.addLayout(new_tree_row)

        layout.addWidget(self._make_separator())

        # ── 保存・エクスポート ──
        layout.addWidget(self._make_export_group())

        layout.addStretch()

        # アクティブ個体表示
        self._lbl_active = QLabel("アクティブ: なし")
        self._lbl_active.setStyleSheet("color: #aaa; font-size: 10px;")
        layout.addWidget(self._lbl_active)

    # ── 高さフィルターグループ ──────────────────

    def _make_z_filter_group(self) -> QGroupBox:
        group = QGroupBox("高さフィルター")
        layout = QVBoxLayout(group)
        layout.setSpacing(4)

        # Lo スライダー
        lo_row = QHBoxLayout()
        lo_row.addWidget(QLabel("Lo"))
        self._slider_lo = QSlider(Qt.Horizontal)
        self._slider_lo.setRange(0, 1000)
        self._slider_lo.setValue(0)
        self._slider_lo.valueChanged.connect(self._on_slider_changed)
        lo_row.addWidget(self._slider_lo)
        self._lbl_lo = QLabel("0.0 m")
        self._lbl_lo.setFixedWidth(48)
        lo_row.addWidget(self._lbl_lo)
        layout.addLayout(lo_row)

        # Hi スライダー
        hi_row = QHBoxLayout()
        hi_row.addWidget(QLabel("Hi"))
        self._slider_hi = QSlider(Qt.Horizontal)
        self._slider_hi.setRange(0, 1000)
        self._slider_hi.setValue(1000)
        self._slider_hi.valueChanged.connect(self._on_slider_changed)
        hi_row.addWidget(self._slider_hi)
        self._lbl_hi = QLabel("50.0 m")
        self._lbl_hi.setFixedWidth(48)
        hi_row.addWidget(self._lbl_hi)
        layout.addLayout(hi_row)

        # ボタン
        btn_row = QHBoxLayout()
        btn_apply = QPushButton("適用")
        btn_apply.clicked.connect(self._on_z_apply)
        btn_clear = QPushButton("解除")
        btn_clear.clicked.connect(self.sig_z_filter_cleared.emit)
        btn_row.addWidget(btn_apply)
        btn_row.addWidget(btn_clear)
        layout.addLayout(btn_row)

        # カメラボタン
        cam_row = QHBoxLayout()
        btn_top = QPushButton("真上視点")
        btn_top.clicked.connect(self.sig_top_view.emit)
        btn_reset = QPushButton("カメラリセット")
        btn_reset.clicked.connect(self.sig_reset_camera.emit)
        cam_row.addWidget(btn_top)
        cam_row.addWidget(btn_reset)
        layout.addLayout(cam_row)

        return group

    # ── 選択グループ ──────────────────────────

    def _make_selection_group(self) -> QGroupBox:
        group = QGroupBox("選択・クリップ")
        layout = QVBoxLayout(group)
        layout.setSpacing(4)

        btn_polygon = QPushButton("ポリゴン選択開始")
        btn_polygon.setStyleSheet("background-color: #2a5a2a;")
        btn_polygon.clicked.connect(self.sig_polygon_select.emit)
        layout.addWidget(btn_polygon)

        btn_row = QHBoxLayout()
        btn_undo = QPushButton("クリップ戻す")
        btn_undo.clicked.connect(self.sig_clip_undo.emit)
        btn_reset = QPushButton("全表示に戻す")
        btn_reset.clicked.connect(self.sig_clip_reset.emit)
        btn_row.addWidget(btn_undo)
        btn_row.addWidget(btn_reset)
        layout.addLayout(btn_row)

        return group

    # ── エクスポートグループ ──────────────────

    def _make_export_group(self) -> QGroupBox:
        group = QGroupBox("保存・エクスポート")
        layout = QVBoxLayout(group)
        layout.setSpacing(4)

        btn_save = QPushButton("プロジェクト保存")
        btn_save.clicked.connect(self.sig_save_project.emit)
        layout.addWidget(btn_save)

        btn_exp_all = QPushButton("全個体エクスポート (_cor.las)")
        btn_exp_all.clicked.connect(self.sig_export_all.emit)
        layout.addWidget(btn_exp_all)

        btn_exp_one = QPushButton("アクティブ個体のみ保存")
        btn_exp_one.clicked.connect(self.sig_export_active.emit)
        layout.addWidget(btn_exp_one)

        return group

    # ── ソース・個体リスト更新 ─────────────────

    def update_sources(self, source_names: list[str]):
        """ソースファイル一覧を更新する"""
        _clear_layout(self._source_layout)
        for name in source_names:
            cb = QCheckBox(name)
            cb.setChecked(True)
            cb.stateChanged.connect(
                lambda state, n=name: self.sig_source_visibility.emit(n, state == Qt.Checked)
            )
            self._source_layout.addWidget(cb)
        self._source_layout.addStretch()

    def update_trees(self, tree_ids: list[str], locked: set[str]):
        """個体リストを更新する"""
        _clear_layout(self._tree_layout)
        for tree_id in tree_ids:
            row = QHBoxLayout()

            # 表示チェックボックス
            cb = QCheckBox(tree_id)
            cb.setChecked(True)
            cb.stateChanged.connect(
                lambda state, t=tree_id: self.sig_tree_visibility.emit(t, state == Qt.Checked)
            )

            # アクティブボタン
            btn_active = QPushButton("●")
            btn_active.setFixedWidth(28)
            btn_active.setToolTip("アクティブに設定")
            btn_active.clicked.connect(
                lambda _, t=tree_id: self._on_set_active(t)
            )

            # ロックボタン
            is_locked = tree_id in locked
            btn_lock = QPushButton("🔒" if is_locked else "🔓")
            btn_lock.setFixedWidth(32)
            btn_lock.setCheckable(True)
            btn_lock.setChecked(is_locked)
            btn_lock.clicked.connect(
                lambda checked, t=tree_id: self.sig_tree_lock.emit(t, checked)
            )

            row.addWidget(cb)
            row.addWidget(btn_active)
            row.addWidget(btn_lock)

            container = QWidget()
            container.setLayout(row)
            self._tree_layout.addWidget(container)

        self._tree_layout.addStretch()

    def set_z_range(self, z_min: float, z_max: float):
        """スライダーのZ範囲を設定する"""
        self._z_min = z_min
        self._z_max = z_max
        self._lbl_lo.setText(f"{z_min:.1f} m")
        self._lbl_hi.setText(f"{z_max:.1f} m")

    # ── 内部スロット ──────────────────────────

    def _on_slider_changed(self):
        lo_val = self._slider_to_z(self._slider_lo.value())
        hi_val = self._slider_to_z(self._slider_hi.value())
        self._lbl_lo.setText(f"{lo_val:.1f} m")
        self._lbl_hi.setText(f"{hi_val:.1f} m")

    def _on_z_apply(self):
        lo = self._slider_to_z(self._slider_lo.value())
        hi = self._slider_to_z(self._slider_hi.value())
        if lo < hi:
            self.sig_z_filter_changed.emit(lo, hi)

    def _on_set_active(self, tree_id: str):
        self._active_tree = tree_id
        self._lbl_active.setText(f"アクティブ: {tree_id}")
        self.sig_tree_selected.emit(tree_id)

    def _on_new_tree(self):
        tree_id = self._new_tree_edit.text().strip()
        if tree_id:
            self.sig_new_tree.emit(tree_id)
            self._new_tree_edit.clear()

    def _slider_to_z(self, val: int) -> float:
        return self._z_min + (self._z_max - self._z_min) * val / 1000.0

    def _make_separator(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: #444;")
        return line


def _clear_layout(layout):
    """レイアウト内の全ウィジェットを削除する"""
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()