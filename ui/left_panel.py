"""
left_panel.py
=============
左サイドパネル（最小構成）。
- New Project / Open Project / Close Project / Import LAS / Export LAS
- Camera: Set Pivot
- Selection & Clip: polygon selection, clip in/out, create tree, clear selection, undo, reset
- Height Clip: Edit toggle + Z min/max sliders with Apply/Reset

ソースファイル一覧・個体一覧・個体出力は ui/right_panel.py の RightPanel に分離されている。

関数一覧：
──────────────────────────────────────
[内部処理：UI構築（LeftPanel内部）]
LeftPanel._setup_ui         ：　パネル全体のレイアウト構築
LeftPanel._make_clip_group  ：　ポリゴン選択・クリップ操作のグループ作成
LeftPanel._make_view_group  ：　ビュー操作（プリセット・Fit・回転中心設定・所属表示）のグループ作成
LeftPanel._make_view_preset_grid：　ビュープリセット7個+Fitボタンを2行×4列で並べる（§5.4）
_view_icon（モジュール関数）：　assets/view-<name>.svg をUI色で塗ったQIconを返す（ビュープリセット用の自作アイコン）
LeftPanel._make_height_clip_group：　高さクリップ（Z範囲指定）のグループ作成

[シグナル]
sig_new_project         ：　プロジェクトを新規作成
sig_close_project       ：　プロジェクトを閉じる
sig_export_las          ：　点群をLAS出力（ExportSelectionDialogを開く）
sig_identify_pick       ：　点をクリックして所属（source/tree）を表示
sig_view_preset         ：　ビュープリセット切替 ("top"/"bottom"/"front"/"back"/"left"/"right"/"iso")
sig_zoom_fit            ：　Zoom to Fit（表示中の点群に合わせてカメラを調整）
sig_height_range_changed：　高さクリップを適用 (z_min, z_max)
sig_height_range_reset  ：　高さクリップを解除
sig_height_range_preview：　高さクリップスライダー操作中のプレビュー (z_min, z_max)
sig_height_edit_toggled ：　Height ClipのEditモード開始/終了 (bool)

[公開API（MistAppから呼ばれる、状態更新用）]
LeftPanel.set_project_open         ：　プロジェクトを開いているかを反映（Close Projectを有効化し、New/Open Projectを無効化）
LeftPanel.set_height_bounds        ：　高さクリップのスライダーの範囲をデータのZ範囲に合わせる（currentで現在値を指定可）
LeftPanel.set_height_clip_enabled ：　Height Clipグループの有効/無効を切替（ロード済みプールが無ければFalse、§11.4）
LeftPanel.cancel_height_edit      ：　Edit中なら取り消して抜ける（Esc・Close Projectからmain.pyが呼ぶ）
LeftPanel.set_status              ：　ステータスラベルを更新
LeftPanel.set_hide_button_enabled ：　非表示/選択範囲外を非表示/個体作成/選択解除ボタンの有効・無効を切替
LeftPanel.reset_polygon_button    ：　ポリゴン選択ボタンを通常表示に戻す
LeftPanel.reset_center_pick_button：　回転中心設定ボタンを通常表示に戻す
LeftPanel.reset_identify_button   ：　所属表示ピックボタンを通常表示に戻す

[内部スロット：ボタンクリック→見た目変更＋シグナル発火]
LeftPanel._on_polygon_clicked    ：　ポリゴン選択ボタン押下時の見た目変更＋シグナル発火
LeftPanel._on_center_pick_clicked：　回転中心設定ボタン押下時の見た目変更＋シグナル発火
LeftPanel._on_identify_clicked   ：　所属表示ピックボタン押下時の見た目変更＋シグナル発火

[内部処理：Height Clip Editモード（docs/height_clip_edit_plan.md）]
LeftPanel._apply_height_edit_state：　_height_editをウィジェットの見た目・有効状態へ反映する（唯一の反映点）
LeftPanel._on_height_edit_clicked ：　Editボタン押下時の分岐（開始/cancel_height_edit）
LeftPanel._begin_height_edit      ：　Editモード開始。sig_height_edit_toggled(True)を発火
LeftPanel._end_height_edit        ：　Editモードを抜ける唯一の出口。sig_height_edit_toggled(False)を発火
LeftPanel._on_height_apply_clicked：　Apply押下。適用してEdit終了
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QPushButton, QToolButton, QSlider, QSizePolicy,
)
from PyQt5.QtCore import Qt, QSize, pyqtSignal
from PyQt5.QtGui import QIcon, QColor

from ui.widgets import _make_separator, _load_svg_icon

# 高さクリップスライダーの整数値変換係数（小数点2桁相当）
HEIGHT_SLIDER_SCALE = 100

_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
_ICON_COLOR = QColor("#ddd")  # Tabler SVG アイコン用のUI基調色

# 3つのモード開始ボタン（Start/Set Center/Identify）共通の無効時スタイル。
# ウィジェット直書きの背景色は祖先(グループ)の :disabled では上書きできないため、
# 各ボタン自身の stylesheet に :disabled ルールを含めて確実にグレーアウトさせる。
_DISABLED_QSS = " QToolButton:disabled, QPushButton:disabled { background-color: #2a2a2a; color: #555; }"
# Set Center / Identify ボタン（QPushButton）共通のレイアウト指定
_VIEW_BTN_LAYOUT = "text-align: left; padding-left: 8px; spacing: 6px;"


def _svg_icon(name: str) -> QIcon:
    """assets/ti-<name>.svg を _ICON_COLOR で塗ったQIconを返す。"""
    return _load_svg_icon(f"ti-{name}.svg", _ICON_COLOR, size=20)


def _png_icon(name: str) -> QIcon:
    """assets/<name>.png を元色のままQIconで返す。"""
    return QIcon(str(_ASSETS_DIR / f"{name}.png"))


def _view_icon(name: str) -> QIcon:
    """assets/view-<name>.svg を _ICON_COLOR で塗ったQIconを返す。

    ビュープリセット用の自作アイコン（Tablerではない）。等角の立方体の
    「その向きから見える面」を塗ったもので、手前の面は不透明、奥の面は
    半透明にしてある（docs/view_preset_plan.md §3 の面と対応する）。
    """
    return _load_svg_icon(f"view-{name}.svg", _ICON_COLOR, size=20)


class LeftPanel(QWidget):

    # シグナル
    sig_new_project       = pyqtSignal()            # プロジェクトを新規作成
    sig_open_project      = pyqtSignal()            # プロジェクトを開く
    sig_close_project     = pyqtSignal()            # プロジェクトを閉じる
    sig_import_las        = pyqtSignal()            # LASをインポート
    sig_export_las        = pyqtSignal()            # 点群をLAS出力
    sig_polygon_select    = pyqtSignal()            # ポリゴン選択開始
    sig_clip_undo         = pyqtSignal()
    sig_clip_reset        = pyqtSignal()
    sig_hide_selected     = pyqtSignal()            # 選択点を非表示（Hide）
    sig_invert_selection  = pyqtSignal()            # 選択範囲を反転（Invert）
    sig_create_tree       = pyqtSignal()            # 選択範囲から個体を作成
    sig_clear_selection   = pyqtSignal()            # 選択を解除
    sig_center_pick       = pyqtSignal()            # 回転中心をクリックで設定
    sig_identify_pick     = pyqtSignal()            # 点をクリックして所属(source/tree)を表示
    sig_view_preset       = pyqtSignal(str)         # ビュープリセット切替
    sig_zoom_fit          = pyqtSignal()            # Zoom to Fit
    sig_height_range_changed = pyqtSignal(float, float)  # 高さクリップを適用 (z_min, z_max)
    sig_height_range_reset   = pyqtSignal()              # 高さクリップを解除
    sig_height_range_preview = pyqtSignal(float, float)  # スライダー操作中のプレビュー (z_min, z_max)
    sig_height_edit_toggled  = pyqtSignal(bool)          # Height ClipのEditモード開始/終了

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
        title.setStyleSheet("font-size: 14pt; font-weight: bold; color: #4a9eff;")
        layout.addWidget(title)

        sub = QLabel("Manual Individual tree\nSegmentation Tool")
        sub.setStyleSheet("font-size: 8pt; color: #888;")
        layout.addWidget(sub)

        layout.addWidget(_make_separator())

        # ── プロジェクト ──
        def _project_btn(text: str, icon_name: str) -> QPushButton:
            btn = QPushButton(text)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setIcon(_svg_icon(icon_name))
            btn.setIconSize(QSize(20, 20))
            # QPushButton{} で包むのは、宣言列のままでは :disabled を連結できないため（§3.9）
            btn.setStyleSheet(
                "QPushButton { text-align: left; padding-left: 8px; spacing: 6px; }"
                + _DISABLED_QSS)
            return btn

        # New / Open はプロジェクトを開いている間は無効になる（set_project_open）。
        # 乗り換えは必ず Close Project を経由させるため、理由をツールチップに書く。
        self._btn_new_project = _project_btn("New Project", "folder-plus")
        self._btn_new_project.setToolTip("プロジェクトを閉じてから使えます")
        self._btn_new_project.clicked.connect(self.sig_new_project.emit)
        layout.addWidget(self._btn_new_project)

        self._btn_open_project = _project_btn("Open Project", "folder-open")
        self._btn_open_project.setToolTip("プロジェクトを閉じてから使えます")
        self._btn_open_project.clicked.connect(self.sig_open_project.emit)
        layout.addWidget(self._btn_open_project)

        self._btn_close_project = _project_btn("Close Project", "folder-x")
        self._btn_close_project.clicked.connect(self.sig_close_project.emit)
        layout.addWidget(self._btn_close_project)

        layout.addWidget(_make_separator())

        # ── LASの入出力 ──
        btn_import = _project_btn("Import LAS", "file-import")
        btn_import.clicked.connect(self.sig_import_las.emit)
        layout.addWidget(btn_import)

        btn_export = _project_btn("Export LAS", "file-export")
        btn_export.clicked.connect(self.sig_export_las.emit)
        layout.addWidget(btn_export)

        layout.addWidget(_make_separator())

        # ── ビュー操作（回転中心・所属表示） ──
        layout.addWidget(self._make_view_group())

        layout.addWidget(_make_separator())

        # ── ポリゴン選択・クリップ ──
        layout.addWidget(self._make_clip_group())

        layout.addWidget(_make_separator())

        # ── 高さクリップ ──
        layout.addWidget(self._make_height_clip_group())

        layout.addWidget(_make_separator())

        layout.addStretch()

        # ステータス表示
        self._lbl_status = QLabel("")
        self._lbl_status.setStyleSheet("color: #aaa; font-size: 8pt;")
        self._lbl_status.setWordWrap(True)
        layout.addWidget(self._lbl_status)

    def _make_clip_group(self) -> QWidget:
        group = QWidget()
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        lbl = QLabel("Selection")
        lbl.setStyleSheet("font-weight: bold; color: #aaa; font-size: 8pt;")
        layout.addWidget(lbl)

        def _clip_tool_btn() -> QToolButton:
            btn = QToolButton()
            btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            btn.setIconSize(QSize(24, 24))
            btn.setFixedHeight(54)
            btn.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            # Space などのショートカットがフォーカスされたボタンに吸われて
            # 二重発火するのを防ぐため、キーボードフォーカスを取らせない
            btn.setFocusPolicy(Qt.NoFocus)
            return btn

        self._btn_polygon = _clip_tool_btn()
        self._btn_polygon.setText("Start (Space)")
        self._btn_polygon.setToolTip("選択開始 (Space)")
        self._btn_polygon.setIcon(_png_icon("start_selection"))
        self._btn_polygon.setStyleSheet(
            "QToolButton { background-color: #1e4d1e; }" + _DISABLED_QSS
        )
        self._btn_polygon.clicked.connect(self._on_polygon_clicked)

        self._btn_clear_selection = _clip_tool_btn()
        self._btn_clear_selection.setText("Deselect (D)")
        self._btn_clear_selection.setToolTip("選択解除 (D)")
        self._btn_clear_selection.setIcon(_png_icon("cancel_selection"))
        self._btn_clear_selection.setEnabled(False)
        self._btn_clear_selection.clicked.connect(self.sig_clear_selection.emit)

        row_start_clear = QHBoxLayout()
        row_start_clear.addWidget(self._btn_polygon, 1)
        row_start_clear.addWidget(self._btn_clear_selection, 1)
        layout.addLayout(row_start_clear)

        # Hide=選択点を非表示、Invert=選択範囲を反転。
        # 「選択範囲だけ残す」は Invert→Hide の2手で行う。
        self._btn_hide = _clip_tool_btn()
        self._btn_hide.setText("Hide (H)")
        self._btn_hide.setToolTip("選択点を非表示 (H)")
        self._btn_hide.setIcon(_png_icon("hide"))
        self._btn_hide.setEnabled(False)
        self._btn_hide.clicked.connect(self.sig_hide_selected.emit)

        self._btn_invert = _clip_tool_btn()
        self._btn_invert.setText("Invert (I)")
        self._btn_invert.setToolTip("選択範囲を反転 (I)")
        self._btn_invert.setIcon(_png_icon("invert"))
        self._btn_invert.setEnabled(False)
        self._btn_invert.clicked.connect(self.sig_invert_selection.emit)

        row_clip = QHBoxLayout()
        row_clip.addWidget(self._btn_hide, 1)
        row_clip.addWidget(self._btn_invert, 1)
        layout.addLayout(row_clip)

        btn_undo = _clip_tool_btn()
        btn_undo.setText("Undo (Ctrl+Z)")
        btn_undo.setToolTip("クリップを1手戻す (Ctrl+Z)")
        btn_undo.setIcon(_svg_icon("arrow-back-up"))
        btn_undo.clicked.connect(self.sig_clip_undo.emit)

        btn_reset = _clip_tool_btn()
        btn_reset.setText("Reset (R)")
        btn_reset.setToolTip("クリップを全て戻す (R)")
        btn_reset.setIcon(_svg_icon("refresh"))
        btn_reset.clicked.connect(self.sig_clip_reset.emit)

        row_undo_reset = QHBoxLayout()
        row_undo_reset.addWidget(btn_undo, 1)
        row_undo_reset.addWidget(btn_reset, 1)
        layout.addLayout(row_undo_reset)

        self._btn_create_tree = _clip_tool_btn()
        self._btn_create_tree.setText("Create Tree")
        self._btn_create_tree.setIcon(_png_icon("export_tree"))
        self._btn_create_tree.setEnabled(False)
        self._btn_create_tree.clicked.connect(self.sig_create_tree.emit)
        layout.addWidget(self._btn_create_tree)

        group.setStyleSheet("""
            QToolButton {
                background-color: #2d2d2d;
                border: 1px solid #555;
                border-radius: 3px;
                color: #ddd;
                padding: 4px 2px;
                font-size: 8pt;
            }
            QToolButton:hover   { background-color: #3a3a3a; }
            QToolButton:pressed { background-color: #444; }
            QToolButton:disabled { color: #555; border-color: #444; }
        """)

        return group

    # 表示名 / ツールチップ(軸併記) / グリッド上の位置(row, col)。LiDAR座標系に絶対的な
    # 「正面」は無いため、ツールチップに視線の軸を併記する（docs/view_preset_plan.md §3）。
    _VIEW_PRESET_BUTTONS = [
        ("top",    "Top",    "Top (−Z → 中心)",    0, 0),
        ("bottom", "Bottom", "Bottom (+Z → 中心)", 0, 1),
        ("front",  "Front",  "Front (−Y → +Y)",    0, 2),
        ("back",   "Back",   "Back (+Y → −Y)",     0, 3),
        ("left",   "Left",   "Left (+X → −X)",      1, 0),
        ("right",  "Right",  "Right (−X → +X)",     1, 1),
        ("iso",    "Iso",    "Iso（等角）",          1, 2),
    ]

    def _make_view_preset_grid(self) -> QGridLayout:
        """ビュープリセット7個 + Fitを2行×4列で並べる（§5.4）。"""
        grid = QGridLayout()
        grid.setSpacing(4)

        def _preset_btn(icon_name: str, text: str, tooltip: str) -> QPushButton:
            # ラベルはツールチップに逃がし、ボタンはアイコンのみにする（220pxの
            # パネル幅に4列を収めるため）。名前も視線の軸もツールチップで読める。
            btn = QPushButton()
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setIcon(_view_icon(icon_name))
            btn.setIconSize(QSize(20, 20))
            btn.setToolTip(f"{text} — {tooltip}")
            btn.setStyleSheet("QPushButton { padding: 3px; }")
            return btn

        for name, text, tooltip, row, col in self._VIEW_PRESET_BUTTONS:
            btn = _preset_btn(name, text, tooltip)
            btn.clicked.connect(lambda _checked=False, n=name: self.sig_view_preset.emit(n))
            grid.addWidget(btn, row, col)

        btn_fit = _preset_btn("fit", "Fit", "Zoom to Fit（表示中の点群に合わせる）")
        btn_fit.clicked.connect(self.sig_zoom_fit.emit)
        grid.addWidget(btn_fit, 1, 3)

        for col in range(4):
            grid.setColumnStretch(col, 1)

        return grid

    def _make_view_group(self) -> QWidget:
        group = QWidget()
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        lbl = QLabel("View")
        lbl.setStyleSheet("font-weight: bold; color: #aaa; font-size: 8pt;")
        layout.addWidget(lbl)

        layout.addLayout(self._make_view_preset_grid())

        self._btn_center_pick = QPushButton("Set Center")
        self._btn_center_pick.setFocusPolicy(Qt.NoFocus)
        self._btn_center_pick.setIcon(_svg_icon("focus-2"))
        self._btn_center_pick.setIconSize(QSize(20, 20))
        self._btn_center_pick.setStyleSheet(
            f"QPushButton {{ background-color: #1e3a4d; {_VIEW_BTN_LAYOUT} }}" + _DISABLED_QSS
        )
        self._btn_center_pick.clicked.connect(self._on_center_pick_clicked)
        layout.addWidget(self._btn_center_pick)

        self._btn_identify = QPushButton("Identify Point")
        self._btn_identify.setFocusPolicy(Qt.NoFocus)
        self._btn_identify.setIcon(_svg_icon("pointer"))
        self._btn_identify.setIconSize(QSize(20, 20))
        self._btn_identify.setStyleSheet(
            f"QPushButton {{ background-color: #1e3a4d; {_VIEW_BTN_LAYOUT} }}" + _DISABLED_QSS
        )
        self._btn_identify.clicked.connect(self._on_identify_clicked)
        layout.addWidget(self._btn_identify)

        return group

    _HEIGHT_EDIT_QSS_OFF = "QPushButton { background-color: #1e3a4d; font-size: 8pt; }"
    _HEIGHT_EDIT_QSS_ON  = "QPushButton { background-color: #4d1e1e; font-size: 8pt; }"

    def _make_height_clip_group(self) -> QWidget:
        group = QWidget()
        self._height_clip_group = group
        layout = QVBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self._height_edit = False
        self._applied_range: tuple[float, float] | None = None
        self._z_bounds = (0.0, 0.0)

        header = QHBoxLayout()
        header.setSpacing(6)
        lbl = QLabel("Height Clip")
        lbl.setStyleSheet("font-weight: bold; color: #aaa; font-size: 8pt;")
        header.addWidget(lbl)
        header.addStretch()
        self._btn_height_edit = QPushButton("Edit")
        self._btn_height_edit.setFocusPolicy(Qt.NoFocus)
        self._btn_height_edit.setFixedSize(56, 20)
        self._btn_height_edit.setToolTip("高さクリップを編集（上下のレイヤを表示）")
        self._btn_height_edit.clicked.connect(self._on_height_edit_clicked)
        header.addWidget(self._btn_height_edit)
        layout.addLayout(header)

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
        self._btn_height_apply = QPushButton("Apply")
        self._btn_height_apply.setFocusPolicy(Qt.NoFocus)
        self._btn_height_apply.clicked.connect(self._on_height_apply_clicked)
        self._btn_height_reset = QPushButton("Reset")
        self._btn_height_reset.setFocusPolicy(Qt.NoFocus)
        self._btn_height_reset.clicked.connect(self._on_height_reset_clicked)
        btn_row.addWidget(self._btn_height_apply)
        btn_row.addWidget(self._btn_height_reset)
        layout.addLayout(btn_row)

        self._apply_height_edit_state()

        return group

    def _apply_height_edit_state(self):
        """_height_edit をウィジェットの見た目・有効状態へ反映する（唯一の反映点）。"""
        on = self._height_edit
        self._slider_z_min.setEnabled(on)
        self._slider_z_max.setEnabled(on)
        self._btn_height_apply.setEnabled(on)
        self._btn_height_reset.setEnabled(on)
        self._btn_height_edit.setText("Cancel" if on else "Edit")
        self._btn_height_edit.setStyleSheet(
            self._HEIGHT_EDIT_QSS_ON if on else self._HEIGHT_EDIT_QSS_OFF)

    def _on_height_edit_clicked(self):
        if self._height_edit:
            self.cancel_height_edit()
        else:
            self._begin_height_edit()

    def _begin_height_edit(self):
        self._height_edit = True
        self._apply_height_edit_state()
        # 先に toggled を出す。main側がここでXY範囲を確定してからpreviewを受ける
        self.sig_height_edit_toggled.emit(True)
        if self._height_edit:        # mainが範囲を取れずにcancelした場合に備える
            self.sig_height_range_preview.emit(
                self._slider_z_min.value() / HEIGHT_SLIDER_SCALE,
                self._slider_z_max.value() / HEIGHT_SLIDER_SCALE,
            )

    def _end_height_edit(self, restore: bool):
        """Editを抜ける唯一の出口。restore=Trueなら適用中の値へスライダーを戻す。"""
        if not self._height_edit:
            return
        self._height_edit = False
        if restore:
            self.set_height_bounds(*self._z_bounds, self._applied_range)
        self._apply_height_edit_state()
        self.sig_height_edit_toggled.emit(False)

    def cancel_height_edit(self):
        """Edit中なら取り消して抜ける（Esc・Close Projectからmain.pyが呼ぶ公開API）。"""
        self._end_height_edit(restore=True)

    def _on_z_min_slider_changed(self, value: int):
        if value > self._slider_z_max.value():
            self._slider_z_max.blockSignals(True)
            self._slider_z_max.setValue(value)
            self._slider_z_max.blockSignals(False)
            self._lbl_z_max.setText(f"Z max: {value / HEIGHT_SLIDER_SCALE:.2f}")
        self._lbl_z_min.setText(f"Z min: {value / HEIGHT_SLIDER_SCALE:.2f}")
        if self._height_edit:
            self.sig_height_range_preview.emit(
                self._slider_z_min.value() / HEIGHT_SLIDER_SCALE,
                self._slider_z_max.value() / HEIGHT_SLIDER_SCALE,
            )

    def _on_z_max_slider_changed(self, value: int):
        if value < self._slider_z_min.value():
            self._slider_z_min.blockSignals(True)
            self._slider_z_min.setValue(value)
            self._slider_z_min.blockSignals(False)
            self._lbl_z_min.setText(f"Z min: {value / HEIGHT_SLIDER_SCALE:.2f}")
        self._lbl_z_max.setText(f"Z max: {value / HEIGHT_SLIDER_SCALE:.2f}")
        if self._height_edit:
            self.sig_height_range_preview.emit(
                self._slider_z_min.value() / HEIGHT_SLIDER_SCALE,
                self._slider_z_max.value() / HEIGHT_SLIDER_SCALE,
            )

    def _on_height_apply_clicked(self):
        z_min = self._slider_z_min.value() / HEIGHT_SLIDER_SCALE
        z_max = self._slider_z_max.value() / HEIGHT_SLIDER_SCALE
        self._applied_range = (z_min, z_max)
        self._end_height_edit(restore=False)     # 値は確定済みなので戻さない
        self.sig_height_range_changed.emit(z_min, z_max)

    def _on_height_reset_clicked(self):
        self._applied_range = None
        self._end_height_edit(restore=False)
        self.sig_height_range_reset.emit()
        self.set_height_bounds(*self._z_bounds)  # スライダーを全開に戻す（従来どおり）

    def set_height_bounds(self, z_min: float, z_max: float,
                           current: tuple[float, float] | None = None):
        """高さクリップのスライダーの範囲をデータのZ範囲(z_min, z_max)に合わせる（§11.4）。

        current を渡すと、スライダーの現在値をその範囲に設定する（クランプ後のheight_range適用中の
        値を渡す想定）。Noneなら現在値も全範囲(z_min, z_max)にする（フィルタ未適用のとき）。
        Cancelの戻し先として使う _applied_range もここで更新する。
        """
        self._applied_range = current
        self._z_bounds = (z_min, z_max)
        lo = round(z_min * HEIGHT_SLIDER_SCALE)
        hi = round(z_max * HEIGHT_SLIDER_SCALE)
        val_min, val_max = current if current is not None else (z_min, z_max)
        val_lo = round(val_min * HEIGHT_SLIDER_SCALE)
        val_hi = round(val_max * HEIGHT_SLIDER_SCALE)
        for slider in (self._slider_z_min, self._slider_z_max):
            slider.blockSignals(True)
            slider.setRange(lo, hi)
        self._slider_z_min.setValue(val_lo)
        self._slider_z_max.setValue(val_hi)
        for slider in (self._slider_z_min, self._slider_z_max):
            slider.blockSignals(False)
        self._lbl_z_min.setText(f"Z min: {val_lo / HEIGHT_SLIDER_SCALE:.2f}")
        self._lbl_z_max.setText(f"Z max: {val_hi / HEIGHT_SLIDER_SCALE:.2f}")

    def set_height_clip_enabled(self, enabled: bool):
        """Height Clipグループ全体の有効/無効を切り替える（§11.4: 何もロードされていない場合）。"""
        if not enabled:
            # 全アンロード等でグループが死ぬとき、Editを残すとレイヤが空中に残る（§2.1）
            self._end_height_edit(restore=False)
        self._height_clip_group.setEnabled(enabled)
        self._apply_height_edit_state()   # 再有効化後もスライダーは非Editのまま無効に保つ

    def set_project_open(self, is_open: bool):
        """プロジェクトが開いているかをプロジェクト3ボタンに反映する
        （docs/project_open_close_plan.md §4.3・§12）。

        `Close Project` は開いているときだけ押せる。`New Project` / `Open Project`
        はその逆で、**開いている間は押せない** —— 乗り換えを必ず `Close Project`
        経由にして、ロード済みプールの破棄と未保存分の保存が、ユーザーの意図しない
        タイミングで暗黙に走らないようにするため（§12）。
        起動直後と Close 直後は False で、`MistApp._open_project` が成功したときに
        True になる。
        `Import LAS` / `Export LAS` は従来どおり押せて、押したときに
        警告ダイアログで断る（§1）。
        """
        self._btn_close_project.setEnabled(is_open)
        self._btn_new_project.setEnabled(not is_open)
        self._btn_open_project.setEnabled(not is_open)

    def set_status(self, text: str):
        self._lbl_status.setText(text)

    def set_hide_button_enabled(self, enabled: bool):
        self._btn_hide.setEnabled(enabled)
        self._btn_invert.setEnabled(enabled)
        self._btn_create_tree.setEnabled(enabled)
        self._btn_clear_selection.setEnabled(enabled)

    # ──────────────────────────────────────
    # 内部スロット
    # ──────────────────────────────────────

    def _set_mode_buttons(self, active: str | None):
        """active('polygon'|'center'|'identify'|None) のボタンだけ有効、他は無効化する。

        3つのモード(ポリゴン選択/回転中心ピック/所属表示ピック)は同時に1つしか
        アクティブにできないため、いずれかが開始したら残り2つを押下不可にする。
        active=None で全ボタンを再有効化する。
        """
        self._btn_polygon.setEnabled(active in (None, "polygon"))
        self._btn_center_pick.setEnabled(active in (None, "center"))
        self._btn_identify.setEnabled(active in (None, "identify"))

    def _on_polygon_clicked(self):
        self._btn_polygon.setStyleSheet(
            "QToolButton { background-color: #4d1e1e; }" + _DISABLED_QSS
        )
        self._set_mode_buttons("polygon")
        self.sig_polygon_select.emit()

    def reset_polygon_button(self):
        """選択終了・キャンセル後にボタンを戻す"""
        self._btn_polygon.setStyleSheet(
            "QToolButton { background-color: #1e4d1e; }" + _DISABLED_QSS
        )
        self._set_mode_buttons(None)

    def _on_center_pick_clicked(self):
        self._btn_center_pick.setStyleSheet(
            f"QPushButton {{ background-color: #4d1e1e; {_VIEW_BTN_LAYOUT} }}" + _DISABLED_QSS
        )
        self._btn_center_pick.setText("Pick point... (Esc to cancel)")
        self._set_mode_buttons("center")
        self.sig_center_pick.emit()

    def reset_center_pick_button(self):
        """ピック終了・キャンセル後にボタンを戻す"""
        self._btn_center_pick.setStyleSheet(
            f"QPushButton {{ background-color: #1e3a4d; {_VIEW_BTN_LAYOUT} }}" + _DISABLED_QSS
        )
        self._btn_center_pick.setText("Set Pivot")
        self._set_mode_buttons(None)

    def _on_identify_clicked(self):
        self._btn_identify.setStyleSheet(
            f"QPushButton {{ background-color: #4d1e1e; {_VIEW_BTN_LAYOUT} }}" + _DISABLED_QSS
        )
        self._btn_identify.setText("Pick point... (Esc to cancel)")
        self._set_mode_buttons("identify")
        self.sig_identify_pick.emit()

    def reset_identify_button(self):
        """所属表示ピック終了・キャンセル後にボタンを戻す"""
        self._btn_identify.setStyleSheet(
            f"QPushButton {{ background-color: #1e3a4d; {_VIEW_BTN_LAYOUT} }}" + _DISABLED_QSS
        )
        self._btn_identify.setText("Identify Point")
        self._set_mode_buttons(None)
