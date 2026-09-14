"""
widgets.py
==========
左右サイドパネル共通のUIヘルパー。

関数一覧：
──────────────────────────────────────
_make_separator  ：　区切り線(QFrame)を生成
_ColorSwatch     ：　クリック可能な色見本(QLabel)。clickedシグナルを発火する
_show_palette_popup：　PALETTE_COLORSの色から選ぶポップアップを表示する
_load_icon       ：　assets/配下のPNGアイコンを読み込み、UIに合う色へ着色する
_load_svg_icon   ：　assets/配下のSVGアイコンを読み込み、指定色で塗ったQIconを返す
_EyeToggle       ：　目アイコンで表示/非表示を切り替えるトグルボタン(QPushButton)
_LockToggle      ：　鍵アイコンでロック状態を切り替えるトグルボタン(QPushButton)
_load_status_dot ：　ロード状態を示す丸インジケータ(QLabel)。プロジェクトパネルの行頭に使う
_stretch_name_label：　名前ラベルを行幅に合わせて伸縮させ、フル名をツールチップに出す
_make_list_row   ：　ロックトグル＋表示トグル＋ラベル＋色見本を横並びにした行(QWidget)を生成
                  （indent引数で左マージンを字下げできる。既定0、
                  docs/loaded_panel_folder_plan.md §4.1）
_clear_layout    ：　レイアウト内の全ウィジェットを削除
_keep_cell_widgets_positioned：　setCellWidgetで置いた実ウィジェットを、ヘッダーの
                  ドラッグリサイズ中も現在位置に追従させる
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PyQt5.QtWidgets import (
    QWidget, QHBoxLayout, QLabel,
    QPushButton, QFrame,
    QMenu, QWidgetAction, QGridLayout,
    QLineEdit, QSizePolicy, QTableWidget,
)
from PyQt5.QtCore import Qt, QSize, QEvent, QRectF, pyqtSignal
from PyQt5.QtGui import QIcon, QPixmap, QPainter, QColor, QPen
from PyQt5.QtSvg import QSvgRenderer

from core.tree_store import PALETTE_COLORS

_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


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
                        current: list[float] | None = None):
    """PALETTE_COLORSの色を選択肢としたポップアップをanchorの下に表示する。
    currentを渡すと、それと一致する色のセルに×を重ねて現在色を識別する。"""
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
    menu.exec_(anchor.mapToGlobal(anchor.rect().bottomLeft()))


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


class _LockToggle(QPushButton):
    """鍵アイコンの色でロック状態を切り替えるトグルボタン（ロック中=白、未ロック=グレー）。"""

    _ICON_LOCKED: QIcon | None = None
    _ICON_UNLOCKED: QIcon | None = None

    def __init__(self, checked: bool = False):
        super().__init__()
        if _LockToggle._ICON_LOCKED is None:
            _LockToggle._ICON_LOCKED = _load_icon("lock.png", QColor("#eee"))
            _LockToggle._ICON_UNLOCKED = _load_icon("lock.png", QColor("#444"))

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
        self.setIcon(self._ICON_LOCKED if checked else self._ICON_UNLOCKED)


class _ClickableLabel(QLabel):
    """クリックすると `clicked`、ダブルクリックすると `double_clicked` を発火するラベル。"""

    clicked = pyqtSignal()
    double_clicked = pyqtSignal()

    def __init__(self, text: str):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()


class _InlineEditLabel(QWidget):
    """シングルクリックで `clicked`、ダブルクリックでインライン編集を開始するラベル。
    Enter またはフォーカス外れで確定（`name_changed` を発火）、ESC でキャンセル。
    行の右クリックメニューの「名前を変更」からも `start_edit()` で編集を開始できる
    （docs/rename_tree_plan.md §4.1a）。"""

    clicked = pyqtSignal()
    name_changed = pyqtSignal(str)

    def __init__(self, text: str):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._text = text
        self._cancelled = False

        self._label = _ClickableLabel(text)
        self._edit = QLineEdit(text)
        self._edit.hide()

        layout.addWidget(self._label, 1)
        layout.addWidget(self._edit, 1)

        self._label.clicked.connect(self.clicked.emit)
        self._label.double_clicked.connect(self.start_edit)
        self._edit.returnPressed.connect(self._confirm_edit)
        self._edit.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self._edit:
            if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self._cancel_edit()
                return True
            if event.type() == QEvent.FocusOut:
                self._confirm_edit()
        return super().eventFilter(obj, event)

    def start_edit(self):
        """インライン編集を開始する。ダブルクリックと、行の右クリックメニューの
        「名前を変更」（docs/rename_tree_plan.md §4.3）から呼ばれる。"""
        self._cancelled = False
        self._edit.setText(self._text)
        self._edit.selectAll()
        self._label.hide()
        self._edit.show()
        self._edit.setFocus()

    def _confirm_edit(self):
        if self._cancelled or not self._edit.isVisible():
            return
        new_name = self._edit.text().strip()
        self._edit.hide()
        self._label.show()
        if new_name and new_name != self._text:
            self._text = new_name
            self._label.setText(new_name)
            self.name_changed.emit(new_name)

    def _cancel_edit(self):
        self._cancelled = True
        self._edit.hide()
        self._label.show()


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


def _load_status_dot(loaded: bool) -> QLabel:
    """ロード状態を示す小さな丸インジケータ（プロジェクトパネルの行頭、§11.2）。
    ロード済み=緑の塗りつぶし、未ロード=グレー。"""
    dot = QLabel()
    dot.setFixedSize(10, 10)
    color = "#4caf50" if loaded else "#555"
    dot.setStyleSheet(f"background-color: {color}; border-radius: 5px;")
    dot.setToolTip("ロード済み" if loaded else "未ロード")
    return dot


def _stretch_name_label(label: QWidget, full_text: str):
    """名前ラベルを行幅に合わせて伸縮させ、フル名をツールチップに出す。

    水平サイズポリシーを Ignored にすることで、パネルが狭い時は0付近まで縮んで
    (横スクロールバーを出さずに末尾をクリップ)、広い時はストレッチで伸びて全体が見える。
    """
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    label.setToolTip(full_text)


def _make_list_row(lock_toggle: QWidget, toggle: QWidget, label_text: str, swatch: QWidget,
                   extra_text: str | None = None,
                   on_name_click: "Callable | None" = None,
                   on_name_change: "Callable | None" = None,
                   indent: int = 0) -> QWidget:
    row = _ClickableRow()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(indent, 0, 0, 0)   # フォルダの中に見えるよう字下げする（既定0）
    layout.setSpacing(4)
    layout.addWidget(lock_toggle)
    layout.addWidget(toggle)
    layout.addWidget(swatch)
    if on_name_change is not None:
        name_label = _InlineEditLabel(label_text)
        if on_name_click is not None:
            name_label.clicked.connect(on_name_click)
        name_label.name_changed.connect(on_name_change)
    elif on_name_click is not None:
        name_label = _ClickableLabel(label_text)
        name_label.clicked.connect(on_name_click)
    else:
        name_label = QLabel(label_text)
    _stretch_name_label(name_label, label_text)
    layout.addWidget(name_label, 1)
    if extra_text is not None:
        extra_label = QLabel(extra_text)
        extra_label.setStyleSheet("color: #ccc; padding-right: 4px;")
        layout.addWidget(extra_label)
    if on_name_click is not None:
        row.clicked.connect(on_name_click)
    row.name_label = name_label   # 右クリックメニューからの改名で使う（§4.3）
    return row


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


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
