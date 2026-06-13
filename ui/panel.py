"""
panel.py
========
左サイドパネル（最小構成）。
- プロジェクトを開く
- LASをインポート
- ソースファイル一覧（表示/非表示）
- ポリゴン選択ボタン
- クリップ操作（Undo / リセット）

関数一覧：
──────────────────────────────────────
[内部処理：UI構築（SidePanel内部）]
SidePanel._setup_ui         ：　パネル全体のレイアウト構築
SidePanel._make_clip_group  ：　ポリゴン選択・クリップ操作のグループ作成
SidePanel._make_camera_group：　カメラ操作（回転中心設定）のグループ作成
SidePanel._make_height_clip_group：　高さクリップ（Z範囲指定）のグループ作成
SidePanel._make_export_group：　個体出力のグループ作成

[シグナル]
sig_save_project        ：　プロジェクトを保存
sig_height_range_changed：　高さクリップを適用 (z_min, z_max)
sig_height_range_reset  ：　高さクリップを解除
sig_export_trees        ：　個体ごとにLAS出力
sig_source_color_changed：　ソースの色見本クリックで色を変更 (source_id, color)
sig_tree_color_changed  ：　個体の色見本クリックで色を変更 (tree_id, color)

[公開API（MistAppから呼ばれる、状態更新用）]
SidePanel.update_sources          ：　ソースファイル一覧チェックボックス（+色見本）を再構築
SidePanel.update_tree_list        ：　個体一覧チェックボックス（+色見本）を再構築
SidePanel.set_height_bounds        ：　高さクリップのスライダーの範囲・初期値をデータのZ範囲に合わせる
SidePanel.set_status              ：　ステータスラベルを更新
SidePanel.set_hide_button_enabled ：　非表示/選択範囲外を非表示/個体作成ボタンの有効・無効を切替
SidePanel.reset_polygon_button    ：　ポリゴン選択ボタンを通常表示に戻す
SidePanel.reset_center_pick_button：　回転中心設定ボタンを通常表示に戻す

[内部スロット：ボタンクリック→見た目変更＋シグナル発火]
SidePanel._on_polygon_clicked    ：　ポリゴン選択ボタン押下時の見た目変更＋シグナル発火
SidePanel._on_center_pick_clicked：　回転中心設定ボタン押下時の見た目変更＋シグナル発火

[モジュール関数・クラス（クラス外）]
_make_separator  ：　区切り線(QFrame)を生成
_ColorSwatch     ：　クリック可能な色見本(QLabel)。clickedシグナルを発火する
_show_palette_popup：　PALETTE_COLORSの10色から選ぶポップアップを表示する
_make_list_row   ：　チェックボックス＋ラベル＋色見本を横並びにした行(QWidget)を生成
_clear_layout    ：　レイアウト内の全ウィジェットを削除
"""

from __future__ import annotations

from typing import Callable

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QCheckBox, QScrollArea,
    QGroupBox, QFrame, QSlider,
    QMenu, QWidgetAction, QGridLayout,
)
from PyQt5.QtCore import Qt, pyqtSignal

from core.tree_store import PALETTE_COLORS

# 高さクリップスライダーの整数値変換係数（小数点2桁相当）
HEIGHT_SLIDER_SCALE = 100


class SidePanel(QWidget):

    # シグナル
    sig_open_project      = pyqtSignal()            # プロジェクトを開く
    sig_save_project      = pyqtSignal()            # プロジェクトを保存
    sig_import_las        = pyqtSignal()            # LASをインポート
    sig_source_visibility = pyqtSignal(int, bool)   # (source_id, visible)
    sig_polygon_select    = pyqtSignal()            # ポリゴン選択開始
    sig_clip_undo         = pyqtSignal()
    sig_clip_reset        = pyqtSignal()
    sig_hide_selected     = pyqtSignal()            # 選択範囲を非表示
    sig_hide_outside_selection = pyqtSignal()       # 選択範囲外を非表示
    sig_create_tree       = pyqtSignal()            # 選択範囲から個体を作成
    sig_tree_visibility   = pyqtSignal(int, bool)   # (tree_id, visible)
    sig_source_color_changed = pyqtSignal(int, list)  # (source_id, color[r,g,b])
    sig_tree_color_changed   = pyqtSignal(int, list)  # (tree_id, color[r,g,b])
    sig_center_pick       = pyqtSignal()            # 回転中心をクリックで設定
    sig_height_range_changed = pyqtSignal(float, float)  # 高さクリップを適用 (z_min, z_max)
    sig_height_range_reset   = pyqtSignal()              # 高さクリップを解除
    sig_export_trees      = pyqtSignal()            # 個体ごとにLAS出力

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

        # ── プロジェクト ──
        btn_open = QPushButton("プロジェクトを開く")
        btn_open.clicked.connect(self.sig_open_project.emit)
        layout.addWidget(btn_open)

        btn_save = QPushButton("プロジェクトを保存")
        btn_save.clicked.connect(self.sig_save_project.emit)
        layout.addWidget(btn_save)

        btn_import = QPushButton("LASをインポート")
        btn_import.clicked.connect(self.sig_import_las.emit)
        layout.addWidget(btn_import)

        layout.addWidget(_make_separator())

        # ── ポリゴン選択・クリップ ──
        layout.addWidget(self._make_clip_group())

        layout.addWidget(_make_separator())

        # ── カメラ操作 ──
        layout.addWidget(self._make_camera_group())

        layout.addWidget(_make_separator())

        # ── 高さクリップ ──
        layout.addWidget(self._make_height_clip_group())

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

        layout.addWidget(_make_separator())

        # ── 個体一覧 ──
        layout.addWidget(QLabel("個体一覧"))
        tree_scroll = QScrollArea()
        tree_scroll.setWidgetResizable(True)
        tree_scroll.setMaximumHeight(150)
        self._tree_container = QWidget()
        self._tree_layout = QVBoxLayout(self._tree_container)
        self._tree_layout.setSpacing(2)
        self._tree_layout.setContentsMargins(2, 2, 2, 2)
        tree_scroll.setWidget(self._tree_container)
        layout.addWidget(tree_scroll)

        layout.addWidget(_make_separator())

        # ── 個体出力 ──
        layout.addWidget(self._make_export_group())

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

        self._btn_hide_outside = QPushButton("選択範囲外を非表示")
        self._btn_hide_outside.setEnabled(False)
        self._btn_hide_outside.clicked.connect(self.sig_hide_outside_selection.emit)
        layout.addWidget(self._btn_hide_outside)

        self._btn_create_tree = QPushButton("個体を作成")
        self._btn_create_tree.setEnabled(False)
        self._btn_create_tree.clicked.connect(self.sig_create_tree.emit)
        layout.addWidget(self._btn_create_tree)

        btn_row = QHBoxLayout()
        btn_undo = QPushButton("← Undo")
        btn_undo.clicked.connect(self.sig_clip_undo.emit)
        btn_reset = QPushButton("全表示に戻す")
        btn_reset.clicked.connect(self.sig_clip_reset.emit)
        btn_row.addWidget(btn_undo)
        btn_row.addWidget(btn_reset)
        layout.addLayout(btn_row)

        return group

    def _make_camera_group(self) -> QGroupBox:
        group = QGroupBox("カメラ")
        layout = QVBoxLayout(group)

        self._btn_center_pick = QPushButton("回転中心を設定")
        self._btn_center_pick.setStyleSheet(
            "background-color: #1e3a4d; font-weight: bold;"
        )
        self._btn_center_pick.clicked.connect(self._on_center_pick_clicked)
        layout.addWidget(self._btn_center_pick)

        return group

    def _make_height_clip_group(self) -> QGroupBox:
        group = QGroupBox("高さクリップ")
        layout = QVBoxLayout(group)
        layout.setSpacing(6)

        self._z_bounds = (0.0, 0.0)

        self._lbl_z_min = QLabel("Z min: -")
        self._slider_z_min = QSlider(Qt.Horizontal)
        layout.addWidget(self._lbl_z_min)
        layout.addWidget(self._slider_z_min)

        self._lbl_z_max = QLabel("Z max: -")
        self._slider_z_max = QSlider(Qt.Horizontal)
        layout.addWidget(self._lbl_z_max)
        layout.addWidget(self._slider_z_max)

        self._slider_z_min.valueChanged.connect(self._on_z_min_slider_changed)
        self._slider_z_max.valueChanged.connect(self._on_z_max_slider_changed)

        btn_row = QHBoxLayout()
        btn_apply = QPushButton("適用")
        btn_apply.clicked.connect(
            lambda: self.sig_height_range_changed.emit(
                self._slider_z_min.value() / HEIGHT_SLIDER_SCALE,
                self._slider_z_max.value() / HEIGHT_SLIDER_SCALE,
            )
        )
        btn_reset = QPushButton("解除")
        btn_reset.clicked.connect(self._on_height_reset_clicked)
        btn_row.addWidget(btn_apply)
        btn_row.addWidget(btn_reset)
        layout.addLayout(btn_row)

        return group

    def _on_z_min_slider_changed(self, value: int):
        if value > self._slider_z_max.value():
            self._slider_z_max.blockSignals(True)
            self._slider_z_max.setValue(value)
            self._slider_z_max.blockSignals(False)
            self._lbl_z_max.setText(f"Z max: {value / HEIGHT_SLIDER_SCALE:.2f}")
        self._lbl_z_min.setText(f"Z min: {value / HEIGHT_SLIDER_SCALE:.2f}")

    def _on_z_max_slider_changed(self, value: int):
        if value < self._slider_z_min.value():
            self._slider_z_min.blockSignals(True)
            self._slider_z_min.setValue(value)
            self._slider_z_min.blockSignals(False)
            self._lbl_z_min.setText(f"Z min: {value / HEIGHT_SLIDER_SCALE:.2f}")
        self._lbl_z_max.setText(f"Z max: {value / HEIGHT_SLIDER_SCALE:.2f}")

    def _on_height_reset_clicked(self):
        self.sig_height_range_reset.emit()
        self.set_height_bounds(*self._z_bounds)

    def _make_export_group(self) -> QGroupBox:
        group = QGroupBox("個体出力")
        layout = QVBoxLayout(group)

        btn_export = QPushButton("個体ごとにLAS出力")
        btn_export.clicked.connect(self.sig_export_trees.emit)
        layout.addWidget(btn_export)

        return group

    # ──────────────────────────────────────
    # ソース一覧の更新
    # ──────────────────────────────────────

    def update_sources(self, source_names: dict[int, str], source_colors: dict[int, list[float]]):
        _clear_layout(self._source_layout)
        for source_id, name in source_names.items():
            cb = QCheckBox()
            cb.setChecked(True)
            cb.stateChanged.connect(
                lambda state, sid=source_id: self.sig_source_visibility.emit(sid, state == Qt.Checked)
            )
            swatch = _ColorSwatch(source_colors[source_id])
            swatch.clicked.connect(
                lambda sid=source_id, sw=swatch: _show_palette_popup(
                    sw, lambda c: self.sig_source_color_changed.emit(sid, c)
                )
            )
            self._source_layout.addWidget(_make_list_row(cb, name, swatch))
        self._source_layout.addStretch()

    def update_tree_list(self, tree_names: dict[int, str], tree_colors: dict[int, list[float]]):
        _clear_layout(self._tree_layout)
        for tree_id, name in tree_names.items():
            cb = QCheckBox()
            cb.setChecked(True)
            cb.stateChanged.connect(
                lambda state, tid=tree_id: self.sig_tree_visibility.emit(tid, state == Qt.Checked)
            )
            swatch = _ColorSwatch(tree_colors[tree_id])
            swatch.clicked.connect(
                lambda tid=tree_id, sw=swatch: _show_palette_popup(
                    sw, lambda c: self.sig_tree_color_changed.emit(tid, c)
                )
            )
            self._tree_layout.addWidget(_make_list_row(cb, name, swatch))
        self._tree_layout.addStretch()

    def set_height_bounds(self, z_min: float, z_max: float):
        """高さクリップのスライダーの範囲・初期値をデータのZ範囲に合わせる。"""
        self._z_bounds = (z_min, z_max)
        lo = round(z_min * HEIGHT_SLIDER_SCALE)
        hi = round(z_max * HEIGHT_SLIDER_SCALE)
        for slider in (self._slider_z_min, self._slider_z_max):
            slider.setRange(lo, hi)
        self._slider_z_min.setValue(lo)
        self._slider_z_max.setValue(hi)
        self._lbl_z_min.setText(f"Z min: {z_min:.2f}")
        self._lbl_z_max.setText(f"Z max: {z_max:.2f}")

    def set_status(self, text: str):
        self._lbl_status.setText(text)

    def set_hide_button_enabled(self, enabled: bool):
        self._btn_hide.setEnabled(enabled)
        self._btn_hide_outside.setEnabled(enabled)
        self._btn_create_tree.setEnabled(enabled)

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

    def _on_center_pick_clicked(self):
        self._btn_center_pick.setStyleSheet(
            "background-color: #4d1e1e; font-weight: bold;"
        )
        self._btn_center_pick.setText("点をクリック... (Escでキャンセル)")
        self.sig_center_pick.emit()

    def reset_center_pick_button(self):
        """ピック終了・キャンセル後にボタンを戻す"""
        self._btn_center_pick.setStyleSheet(
            "background-color: #1e3a4d; font-weight: bold;"
        )
        self._btn_center_pick.setText("回転中心を設定")


# ──────────────────────────────────────
# ユーティリティ
# ──────────────────────────────────────

def _make_separator() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setStyleSheet("color: #444;")
    return line


class _ColorSwatch(QLabel):
    """クリックすると `clicked` を発火する色見本。"""

    clicked = pyqtSignal()

    def __init__(self, color: list[float]):
        super().__init__()
        self.setFixedSize(14, 14)
        self.setCursor(Qt.PointingHandCursor)
        self.set_color(color)

    def set_color(self, color: list[float]):
        r, g, b = (int(c * 255) for c in color[:3])
        self.setStyleSheet(
            f"background-color: rgb({r}, {g}, {b}); border: 1px solid #555; border-radius: 2px;"
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()


def _show_palette_popup(anchor: QWidget, on_pick: Callable[[list[float]], None]):
    """PALETTE_COLORSの10色を選択肢としたポップアップをanchorの下に表示する。"""
    menu = QMenu(anchor)

    grid_widget = QWidget()
    grid = QGridLayout(grid_widget)
    grid.setContentsMargins(4, 4, 4, 4)
    grid.setSpacing(4)
    for i, color in enumerate(PALETTE_COLORS):
        r, g, b = (int(c * 255) for c in color[:3])
        btn = QPushButton()
        btn.setFixedSize(20, 20)
        btn.setStyleSheet(f"background-color: rgb({r}, {g}, {b}); border: 1px solid #555;")
        btn.clicked.connect(lambda _checked=False, c=color: (on_pick(c), menu.close()))
        grid.addWidget(btn, i // 5, i % 5)

    action = QWidgetAction(menu)
    action.setDefaultWidget(grid_widget)
    menu.addAction(action)
    menu.exec_(anchor.mapToGlobal(anchor.rect().bottomLeft()))


def _make_list_row(cb: QCheckBox, label_text: str, swatch: QWidget) -> QWidget:
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(cb)
    layout.addWidget(QLabel(label_text))
    layout.addStretch()
    layout.addWidget(swatch)
    return row


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()