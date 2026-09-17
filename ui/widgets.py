"""
widgets.py
==========
左右サイドパネル共通のUIヘルパー。

関数一覧：
──────────────────────────────────────
_make_separator  ：　区切り線(QFrame)を生成
_group_check_state：　グループ見出しのチェックボックスの3状態を行の並びから決める純関数。
                  `ui/select_pane.py: _GroupPane` が使う（docs/export_select_header_plan_v02.md §4.5）
_ColorSwatch     ：　クリック可能な色見本(QLabel)。clickedシグナルを発火する
_show_palette_popup：　PALETTE_COLORSの色から選ぶポップアップを表示する。
                  `anchor_rect`を渡すと、その矩形の左下を基準に出す
                  （既定はNoneでanchor.rect()、`ui/loaded_tree.py`が
                  `visualRect(index)`を渡すために追加、
                  docs/loaded_panel_treeview_plan.md §4.5）
_load_icon       ：　assets/配下のPNGアイコンを読み込み、UIに合う色へ着色する
_load_svg_icon   ：　assets/配下のSVGアイコンを読み込み、指定色で塗ったQIconを返す
_EyeToggle       ：　目アイコンで表示/非表示を切り替えるトグルボタン(QPushButton)
_ClickableRow    ：　非操作領域のクリックで`clicked`を発火する行(QWidget)。
                  `right_panel._GroupHeader`が使う
_keep_cell_widgets_positioned：　setCellWidgetで置いた実ウィジェットを、ヘッダーの
                  ドラッグリサイズ中も現在位置に追従させる。
                  いまの利用者は`ui/loaded_table_dialog.py`のeye列だけ
                  （`ui/advance_table_dialog.py`の操作列はデリゲート描画に変わり
                  実ウィジェットが無くなったため呼ばなくなった、
                  docs/advance_open_speed_plan.md）
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PyQt5.QtWidgets import (
    QWidget, QLabel,
    QPushButton, QFrame,
    QMenu, QWidgetAction, QGridLayout,
    QTableWidget,
)
from PyQt5.QtCore import Qt, QSize, QRectF, pyqtSignal
from PyQt5.QtGui import QIcon, QPixmap, QPainter, QColor, QPen
from PyQt5.QtSvg import QSvgRenderer

from core.tree_store import PALETTE_COLORS

_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


def _make_separator() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setStyleSheet("color: #444;")
    return line


def _group_check_state(flags: list[bool]) -> Qt.CheckState:
    """グループ見出しのチェックボックスの3状態を、そのグループの行のチェック状態の
    並びから決める（docs/export_select_header_plan_v02.md §4.5）。

    空（そのグループの行が無い）なら Unchecked。全部 True なら Checked。
    混ざっていれば PartiallyChecked。

    `QApplication` を立てずに呼べるので tests/ で検証できる
    （tests/test_action_delegate.py と同じ立ち位置）。

    呼び出し側が「数に入れる行」を選んでから渡す。`ui/select_pane.py: _GroupPane` は
    無効な行が無いので全行を渡す。`ui/adjacent_load_dialog.py` は
    ロード済み（無効）の行を除いてから渡す独自の `_group_check_state` を
    今のところ別に持っている（docs/adjacent_select_header_plan.md §6）。
    """
    if not flags:
        return Qt.Unchecked
    if all(flags):
        return Qt.Checked
    if any(flags):
        return Qt.PartiallyChecked
    return Qt.Unchecked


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


def _same_color(a: list[float], b: list[float], tol: float = 1e-3) -> bool:
    """RGB各成分が許容誤差内で一致するか（float比較の安全策）。"""
    return all(abs(x - y) <= tol for x, y in zip(a[:3], b[:3]))


def _cross_icon(bg_color: list[float], size: int = 18) -> QIcon:
    """bg_color上に重ねる×印のQIconを返す。線色は背景の明暗で白/黒を切り替える。"""
    lum = 0.299 * bg_color[0] + 0.587 * bg_color[1] + 0.114 * bg_color[2]
    line = QColor("#000000") if lum > 0.5 else QColor("#ffffff")

    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(line)
    pen.setWidth(2)
    painter.setPen(pen)
    m = 3  # セル端からの余白
    painter.drawLine(m, m, size - m, size - m)
    painter.drawLine(size - m, m, m, size - m)
    painter.end()
    return QIcon(pm)


def _show_palette_popup(anchor: QWidget, on_pick: Callable[[list[float]], None],
                        current: list[float] | None = None,
                        anchor_rect=None):
    """PALETTE_COLORSの色を選択肢としたポップアップをanchorの下に表示する。
    currentを渡すと、それと一致する色のセルに×を重ねて現在色を識別する。
    anchor_rectを渡すと、anchor自身の矩形の代わりにその矩形の左下を基準にする
    （`ui/loaded_tree.py`が色見本セルの`visualRect(index)`を渡すため、
    docs/loaded_panel_treeview_plan.md §4.5）。"""
    menu = QMenu(anchor)
    menu.setStyleSheet("QMenu { background-color: #1e1e1e; border: 1px solid #555; }")

    grid_widget = QWidget()
    grid_widget.setObjectName("palettePopup")
    grid_widget.setStyleSheet("#palettePopup { background-color: #1e1e1e; }")
    grid = QGridLayout(grid_widget)
    grid.setContentsMargins(4, 4, 4, 4)
    grid.setSpacing(4)
    for i, color in enumerate(PALETTE_COLORS):
        r, g, b = (int(c * 255) for c in color[:3])
        btn = QPushButton()
        btn.setFixedSize(20, 20)
        btn.setStyleSheet(f"background-color: rgb({r}, {g}, {b}); border: 1px solid #555;")
        if current is not None and _same_color(color, current):
            btn.setIcon(_cross_icon(color))
            btn.setIconSize(QSize(18, 18))
        btn.clicked.connect(lambda _checked=False, c=color: (on_pick(c), menu.close()))
        grid.addWidget(btn, i // 5, i % 5)

    action = QWidgetAction(menu)
    action.setDefaultWidget(grid_widget)
    menu.addAction(action)
    rect = anchor.rect() if anchor_rect is None else anchor_rect
    menu.exec_(anchor.mapToGlobal(rect.bottomLeft()))


def _load_icon(filename: str, color: QColor) -> QIcon:
    """assets/<filename>を読み込み、不透明部分をcolorで塗り替えたQIconを返す。"""
    src = QPixmap(str(_ASSETS_DIR / filename))
    colored = QPixmap(src.size())
    colored.fill(Qt.transparent)

    painter = QPainter(colored)
    painter.drawPixmap(0, 0, src)
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(colored.rect(), color)
    painter.end()

    return QIcon(colored)


def _load_svg_icon(filename: str, color: QColor, size: int = 20) -> QIcon:
    """assets/<filename> (SVG) を読み込み、指定色で塗ったQIconを返す。"""
    renderer = QSvgRenderer(str(_ASSETS_DIR / filename))
    src = QPixmap(size, size)
    src.fill(Qt.transparent)
    painter = QPainter(src)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()

    colored = QPixmap(size, size)
    colored.fill(Qt.transparent)
    painter2 = QPainter(colored)
    painter2.drawPixmap(0, 0, src)
    painter2.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter2.fillRect(colored.rect(), color)
    painter2.end()

    return QIcon(colored)


class _EyeToggle(QPushButton):
    """目アイコンの色で表示・非表示を切り替えるトグルボタン（表示中=白、非表示=グレー）。"""

    _ICON_VISIBLE: QIcon | None = None
    _ICON_HIDDEN: QIcon | None = None

    def __init__(self, checked: bool = True):
        super().__init__()
        if _EyeToggle._ICON_VISIBLE is None:
            _EyeToggle._ICON_VISIBLE = _load_icon("eye.png", QColor("#eee"))
            _EyeToggle._ICON_HIDDEN = _load_icon("eye.png", QColor("#444"))

        self.setCheckable(True)
        self.setChecked(checked)
        self.setFlat(True)
        self.setFixedSize(20, 20)
        self.setIconSize(QSize(13, 13))
        self.setStyleSheet("border: none; background: transparent;")
        self.setCursor(Qt.PointingHandCursor)
        self.toggled.connect(self._update_icon)
        self._update_icon(checked)

    def _update_icon(self, checked: bool):
        self.setIcon(self._ICON_VISIBLE if checked else self._ICON_HIDDEN)


class _ClickableRow(QWidget):
    """非操作領域（名前ラベル以外の余白・extraテキスト）の左クリックで `clicked` を発火する行。
    ロック/表示トグル・色見本・名前ラベルは各自がクリックを消費するため、それ以外をクリック
    したときだけここに伝播してくる。"""

    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # カスタムQWidgetはWA_StyledBackgroundを付けないとスタイルシートの背景色を描画しない
        self.setAttribute(Qt.WA_StyledBackground, True)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


def _keep_cell_widgets_positioned(table: QTableWidget, col: int) -> None:
    """table の col 列に setCellWidget した実ウィジェットを、ヘッダーのドラッグ
    リサイズ中も現在位置に追従させる。

    QTableView内部のcolumnResized()/rowResized()は、リサイズ直後にセル/エディタの
    位置を再計算するupdateEditorGeometries()を即実行せず、対象列/行を貯めて
    startTimer(0)で次のイベントループへ遅延させる。ドラッグ中はマウス移動イベントが
    連続して同期処理され続けるため、この0msタイマーは実質ドラッグが止まるまで
    サービスされず、setCellWidgetで置いた実ウィジェット（本物の子QWidget）だけが
    ドラッグ終了の瞬間にスナップして見える（グリッド線やQTableWidgetItemの描画は
    デリゲート経由の同期パスなので影響しない）。ここでヘッダーのsectionResizedに
    直結し、対象列の実ウィジェットだけを即座にvisualRectへ再配置することで回避する。
    """
    def _reposition(*_args) -> None:
        model = table.model()
        for row in range(table.rowCount()):
            widget = table.cellWidget(row, col)
            if widget is not None:
                widget.setGeometry(table.visualRect(model.index(row, col)))

    table.horizontalHeader().sectionResized.connect(_reposition)
    table.verticalHeader().sectionResized.connect(_reposition)
