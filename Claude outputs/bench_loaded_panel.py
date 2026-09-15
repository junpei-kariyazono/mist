"""ロード済みパネル: 現行の行ウィジェット方式 vs QTreeView(5列) の構築時間を測る。

mist/ui/right_panel.py の update_loaded_sources と同じ構成を再現する:
  _ClickableRow + QHBoxLayout + _LockToggle(QPushButton) + _EyeToggle(QPushButton)
  + _ColorSwatch(QLabel, setStyleSheet) + 名前ラベル + 値ラベル(setStyleSheet)
個体行は名前が _InlineEditLabel (QWidget + QLabel + QLineEdit)。
アプリ全体QSS (QMainWindow, QWidget {...}) も main.py と同じものを当てる。
"""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QSize, Qt, QRect
from PyQt5.QtGui import QColor, QIcon, QPainter, QPixmap, QStandardItem, QStandardItemModel
from PyQt5.QtWidgets import (
    QApplication, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSizePolicy, QTreeView, QVBoxLayout, QWidget,
)

APP_QSS = """
QMainWindow, QWidget { background-color: #1e1e1e; color: #ddd; }
QPushButton { background-color: #2d2d2d; border: 1px solid #555; padding: 4px 8px;
              border-radius: 3px; color: #ddd; }
QPushButton:hover  { background-color: #3a3a3a; }
QPushButton:pressed{ background-color: #444; }
QScrollArea { border: none; }
"""

_ICON_CACHE = {}


def dot_icon(color, size=14):
    key = (color, size)
    if key not in _ICON_CACHE:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(0, 0, size - 1, size - 1)
        p.end()
        _ICON_CACHE[key] = QIcon(pm)
    return _ICON_CACHE[key]


def swatch_icon(rgb, size=14):
    key = (rgb, size, "sw")
    if key not in _ICON_CACHE:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setPen(QColor("#555"))
        p.setBrush(QColor(*rgb))
        p.drawRoundedRect(QRect(0, 0, size - 1, size - 1), 2, 2)
        p.end()
        _ICON_CACHE[key] = QIcon(pm)
    return _ICON_CACHE[key]


class Toggle(QPushButton):
    def __init__(self, checked):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFlat(True)
        self.setFixedSize(20, 20)
        self.setIconSize(QSize(13, 13))
        self.setStyleSheet("border: none; background: transparent;")
        self.setCursor(Qt.PointingHandCursor)
        self.setIcon(dot_icon("#eee" if checked else "#444"))


class Swatch(QLabel):
    def __init__(self, rgb):
        super().__init__()
        self.setFixedSize(14, 14)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            f"background-color: rgb{rgb}; border: 1px solid #555; border-radius: 2px;")


class ClickableRow(QWidget):
    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_StyledBackground, True)


class InlineEditLabel(QWidget):
    def __init__(self, text):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._label = QLabel(text)
        self._edit = QLineEdit(text)
        self._edit.hide()
        lay.addWidget(self._label, 1)
        lay.addWidget(self._edit, 1)


def make_row(name, rgb, metric, editable):
    row = ClickableRow()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(14, 0, 0, 0)
    lay.setSpacing(4)
    lay.addWidget(Toggle(False))
    lay.addWidget(Toggle(True))
    lay.addWidget(Swatch(rgb))
    label = InlineEditLabel(name) if editable else QLabel(name)
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    label.setToolTip(name)
    lay.addWidget(label, 1)
    extra = QLabel(metric)
    extra.setStyleSheet("color: #ccc; padding-right: 4px;")
    lay.addWidget(extra)
    return row


def bench_rows(n, editable):
    host = QWidget()
    host.setStyleSheet(APP_QSS)
    outer = QVBoxLayout(host)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
    inner = QWidget()
    iv = QVBoxLayout(inner)
    iv.setContentsMargins(2, 2, 2, 2)
    iv.setSpacing(2)
    scroll.setWidget(inner)
    outer.addWidget(scroll)
    host.resize(260, 700)
    host.show()
    app.processEvents()

    t0 = time.perf_counter()
    for i in range(n):
        r = make_row(f"src_{i:05d}", (200, 120, 90), "12.3%", editable)
        iv.addWidget(r)
    app.processEvents()
    dt = time.perf_counter() - t0
    host.hide()
    host.deleteLater()
    return dt * 1000


TREE_QSS_DEFAULT = """
QTreeView { background-color: #1e1e1e; border: none; outline: none; }
QTreeView::item { padding: 1px 0; }
QHeaderView::section { background-color: #1e1e1e; color: #ccc; border: none;
                       border-bottom: 1px solid #444; padding: 2px 4px; }
"""

COL_LOCK, COL_EYE, COL_SWATCH, COL_NAME, COL_METRIC = range(5)


def build_view():
    view = QTreeView()
    model = QStandardItemModel(view)
    model.setColumnCount(5)
    view.setModel(model)
    view.setUniformRowHeights(True)
    view.setRootIsDecorated(False)
    view.setIndentation(14)
    view.setSelectionMode(QTreeView.SingleSelection)
    view.setSelectionBehavior(QTreeView.SelectRows)
    view.setTextElideMode(Qt.ElideRight)
    h = view.header()
    for c in (COL_LOCK, COL_EYE, COL_SWATCH):
        h.setSectionResizeMode(c, QHeaderView.Fixed)
        h.resizeSection(c, 20)
    h.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
    h.setSectionResizeMode(COL_METRIC, QHeaderView.Interactive)
    h.setStretchLastSection(False)
    view.setStyleSheet(TREE_QSS_DEFAULT)
    return view, model


def make_items(name, rgb, metric, editable):
    lock = QStandardItem()
    lock.setIcon(dot_icon("#444"))
    lock.setEditable(False)
    eye = QStandardItem()
    eye.setIcon(dot_icon("#eee"))
    eye.setEditable(False)
    sw = QStandardItem()
    sw.setIcon(swatch_icon(rgb))
    sw.setEditable(False)
    nm = QStandardItem(name)
    nm.setToolTip(name)
    nm.setEditable(editable)
    mt = QStandardItem(metric)
    mt.setEditable(False)
    mt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    return [lock, eye, sw, nm, mt]


def bench_tree(n, editable):
    view, model = build_view()
    view.resize(260, 700)
    view.show()
    app.processEvents()

    t0 = time.perf_counter()
    model.clear()
    model.setColumnCount(5)
    model.setHorizontalHeaderLabels(["", "", "", "Name", "Prog."])
    h = view.header()
    for c in (COL_LOCK, COL_EYE, COL_SWATCH):
        h.setSectionResizeMode(c, QHeaderView.Fixed)
        h.resizeSection(c, 20)
    h.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
    folder = QStandardItem("▾ Source")
    folder.setFlags(Qt.ItemIsEnabled)
    for i in range(n):
        folder.appendRow(make_items(f"src_{i:05d}", (200, 120, 90), "12.3%", editable))
    pad = [QStandardItem() for _ in range(4)]
    model.invisibleRootItem().appendRow([folder] + pad)
    view.setExpanded(folder.index(), True)
    view.resizeColumnToContents(COL_METRIC)
    app.processEvents()
    dt = time.perf_counter() - t0
    view.hide()
    view.deleteLater()
    return dt * 1000


app = QApplication([])
app.setStyle("Fusion")

pal = app.palette()
print("Fusion Highlight (Active)  :", pal.color(pal.Active, pal.Highlight).name())
print("Fusion Highlight (Inactive):", pal.color(pal.Inactive, pal.Highlight).name())
print("Fusion HighlightedText     :", pal.color(pal.Active, pal.HighlightedText).name())
print()

print(f"{'rows':>6} | {'row widgets (Source)':>20} | {'row widgets (Tree)':>18} | {'QTreeView 5col':>14}")
for n in (50, 200, 500, 1000):
    a = bench_rows(n, False)
    b = bench_rows(n, True)
    c = bench_tree(n, True)
    print(f"{n:>6} | {a:>17.1f} ms | {b:>15.1f} ms | {c:>11.1f} ms")
