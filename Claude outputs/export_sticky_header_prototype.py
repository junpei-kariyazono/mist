import sys
from dataclasses import dataclass
from PyQt5.QtCore import Qt, QPoint, QRect, QSize, QModelIndex
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QBrush, QPalette, QPainter,
                         QIcon, QPixmap, QStandardItem, QStandardItemModel)
from PyQt5.QtWidgets import (QApplication, QTreeView, QStyledItemDelegate,
                             QStyleOptionViewItem, QStyle, QDialog, QVBoxLayout,
                             QDialogButtonBox)

_ITEM_INDENT = 14
_ROLE_KIND = Qt.UserRole + 1
_ROLE_IDENT = Qt.UserRole + 2
_ROLE_GROUP = Qt.UserRole + 3
_KIND_GROUP = "group"
_KIND_ITEM = "item"
_HEADER_BG = QColor("#333")
_HEADER_FG = QColor("#ccc")
_QSS = """
QTreeView { background-color: #1e1e1e; border: none; outline: none; }
QTreeView::item { padding: 1px 0; }
"""

def _group_check_state(flags):
    if not flags:
        return Qt.Unchecked
    if all(flags):
        return Qt.Checked
    if any(flags):
        return Qt.PartiallyChecked
    return Qt.Unchecked

def _sticky_y(group_top, next_top, header_h):
    if group_top is None or group_top > 0:
        return None
    if next_top is None:
        return 0
    return min(max(next_top, 0), header_h) - header_h

def content_rect(row_rect):
    return row_rect.adjusted(_ITEM_INDENT, 0, 0, 0)

@dataclass(frozen=True)
class GroupSpec:
    key: str
    title: str
    names: dict
    colors: dict

class _GroupRowDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if index.data(_ROLE_KIND) != _KIND_GROUP:
            return
        font = QFont(option.font); font.setBold(True)
        option.font = font
        option.fontMetrics = QFontMetrics(font)
        pal = QPalette(option.palette)
        pal.setColor(QPalette.Text, _HEADER_FG)
        pal.setColor(QPalette.WindowText, _HEADER_FG)
        option.palette = pal
        option.backgroundBrush = QBrush(_HEADER_BG)
        option.state &= ~QStyle.State_Selected

    def paint(self, painter, option, index):
        if index.data(_ROLE_KIND) != _KIND_GROUP:
            super().paint(painter, option, index)
            return
        painter.save()
        painter.fillRect(option.rect, _HEADER_BG)
        painter.setPen(_HEADER_FG)
        arrow = QRect(option.rect.left(), option.rect.top(), _ITEM_INDENT, option.rect.height())
        painter.drawText(arrow, Qt.AlignCenter, "v" if self.parent().isExpanded(index) else ">")
        painter.restore()
        opt = QStyleOptionViewItem(option)
        opt.rect = content_rect(option.rect)
        super().paint(painter, opt, index)

class GroupSelectTreeView(QTreeView):
    def __init__(self, groups, parent=None):
        super().__init__(parent)
        self._group_items = {}
        self._swatch_cache = {}
        self._syncing = False
        self._row_h = None
        model = QStandardItemModel(self)
        for spec in groups:
            if not spec.names:
                continue
            g = QStandardItem(spec.title)
            g.setEditable(False); g.setSelectable(False); g.setCheckable(True)
            g.setFlags(g.flags() & ~Qt.ItemIsUserCheckable)
            g.setData(_KIND_GROUP, _ROLE_KIND); g.setData(spec.key, _ROLE_GROUP)
            for ident, name in spec.names.items():
                it = QStandardItem(name)
                it.setEditable(False); it.setCheckable(True); it.setCheckState(Qt.Checked)
                it.setIcon(self._swatch_icon(spec.colors[ident]))
                it.setData(_KIND_ITEM, _ROLE_KIND); it.setData(ident, _ROLE_IDENT)
                it.setData(spec.key, _ROLE_GROUP)
                g.appendRow(it)
            model.appendRow(g)
            self._group_items[spec.key] = g
        model.itemChanged.connect(self._on_item_changed)
        self.setModel(model)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(_ITEM_INDENT)
        self.setUniformRowHeights(True)
        self.setVerticalScrollMode(QTreeView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setIconSize(QSize(12, 12))
        self.setTextElideMode(Qt.ElideRight)
        self.setSelectionMode(QTreeView.NoSelection)
        self.setEditTriggers(QTreeView.NoEditTriggers)
        self.setExpandsOnDoubleClick(False)
        self.setItemDelegate(_GroupRowDelegate(self))
        self.setStyleSheet(_QSS)
        self.expandAll()
        for key in self._group_items:
            self._sync_group(key)

    def _swatch_icon(self, color):
        key = tuple(int(c * 255) for c in color[:3])
        icon = self._swatch_cache.get(key)
        if icon is None:
            pm = QPixmap(12, 12); pm.fill(QColor(*key))
            icon = QIcon(pm); self._swatch_cache[key] = icon
        return icon

    def _row_height(self):
        """見出し 1 段の高さ。uniformRowHeights なので全行同じ。
        sizeHintForRow(0) は delegate の太字ぶん実際の行高と食い違うことがある
        （実測: sizeHintForRow=23 / 実際の行高=21）ので visualRect から採る。"""
        if self._row_h is None:
            rect = self.visualRect(self.model().index(0, 0))
            if not rect.isValid():
                return self.sizeHintForRow(0)     # まだレイアウト前。キャッシュしない
            self._row_h = rect.height()
        return self._row_h

    def _sticky(self):
        model = self.model()
        if model.rowCount() == 0:
            return None
        top = self.indexAt(QPoint(0, 0))
        if not top.isValid():
            return None
        group = top if not top.parent().isValid() else top.parent()
        grect = self.visualRect(group)
        if not grect.isValid():
            return None
        nxt = model.index(group.row() + 1, 0)
        nrect = self.visualRect(nxt) if nxt.isValid() else QRect()
        h = self._row_height()
        y = _sticky_y(grect.top(), nrect.top() if nrect.isValid() else None, h)
        if y is None:
            return None
        return group, QRect(0, y, self.viewport().width(), h)

    def _is_on_sticky(self, pos):
        st = self._sticky()
        return st is not None and st[1].contains(pos)

    def paintEvent(self, event):
        super().paintEvent(event)
        st = self._sticky()
        if st is None:
            return
        index, rect = st
        painter = QPainter(self.viewport())
        option = self.viewOptions()
        option.rect = rect
        option.showDecorationSelected = False
        option.state &= ~(QStyle.State_MouseOver | QStyle.State_Selected | QStyle.State_HasFocus)
        self.itemDelegate().paint(painter, option, index)

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.viewport().update()

    def _check_rect(self, index, row_rect):
        option = self.viewOptions()
        r = content_rect(row_rect) if index.data(_ROLE_KIND) == _KIND_GROUP else row_rect
        option.rect = r
        self.itemDelegate().initStyleOption(option, index)
        option.rect = r
        return self.style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator, option, self)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event); return
        st = self._sticky()
        if st is not None and st[1].contains(event.pos()):
            index, rect = st
            if self._check_rect(index, rect).contains(event.pos()):
                self._toggle_group(index.data(_ROLE_GROUP))
            return
        index = self.indexAt(event.pos())
        if index.isValid() and index.data(_ROLE_KIND) == _KIND_GROUP:
            if self._check_rect(index, self.visualRect(index)).contains(event.pos()):
                self._toggle_group(index.data(_ROLE_GROUP))
            else:
                self.setExpanded(index, not self.isExpanded(index))
            return
        super().mousePressEvent(event)

    def _on_item_changed(self, item):
        if self._syncing or item.data(_ROLE_KIND) != _KIND_ITEM:
            return
        self._sync_group(item.data(_ROLE_GROUP))

    def _sync_group(self, key):
        g = self._group_items[key]
        flags = [g.child(r).checkState() == Qt.Checked for r in range(g.rowCount())]
        state = _group_check_state(flags)
        if g.checkState() != state:
            self._syncing = True
            try:
                g.setCheckState(state)
            finally:
                self._syncing = False

    def _toggle_group(self, key):
        g = self._group_items[key]
        n = g.rowCount()
        if n == 0:
            return
        target = Qt.Unchecked if all(g.child(r).checkState() == Qt.Checked for r in range(n)) else Qt.Checked
        model = self.model()
        model.blockSignals(True)
        try:
            for r in range(n):
                g.child(r).setCheckState(target)
        finally:
            model.blockSignals(False)
        model.dataChanged.emit(model.indexFromItem(g.child(0)),
                               model.indexFromItem(g.child(n - 1)), [Qt.CheckStateRole])
        self._sync_group(key)
        self.viewport().update()

    def checked_ids(self, key):
        g = self._group_items.get(key)
        if g is None:
            return []
        return [g.child(r).data(_ROLE_IDENT) for r in range(g.rowCount())
                if g.child(r).checkState() == Qt.Checked]


app = QApplication(sys.argv)
app.setStyle("Fusion")
src = {i: f"src_{i:03d}" for i in range(1, 15)}
trees = {100 + i: f"tree_{i:03d}" for i in range(1, 41)}
cols = {i: [0.2, 0.6, 0.9] for i in src}
tcols = {i: [0.9, 0.5, 0.2] for i in trees}
dlg = QDialog()
dlg.setStyleSheet("QMainWindow, QWidget { background-color: #1e1e1e; color: #ddd; }")
view = GroupSelectTreeView([GroupSpec("source", f"Source ({len(src)}, unclassified only)", src, cols),
                            GroupSpec("tree", f"Tree ({len(trees)})", trees, tcols)], dlg)
lay = QVBoxLayout(dlg); lay.addWidget(view, 1)
bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel); lay.addWidget(bb)
dlg.resize(300, 500)
dlg.show()
app.processEvents()

dlg.show()
app.processEvents()
dlg.setFixedSize(300, 500)    # offscreen ではレイアウトが落ち着くまで固定する
view.setFixedHeight(440)      # 同上（offscreen では viewport 高が sizeHint に引っぱられる）
app.processEvents()
app.processEvents()

# 貼り付き・押し上げ・入れ替わりの確認
# （表示後でないとスクロールバーの range が 0 のままで setValue が丸められる）
bar = view.verticalScrollBar()
rh = view._row_height()
bar.setValue(0); app.processEvents()
tree_top = view.visualRect(view.model().index(1, 0)).top()   # Tree 見出しの自然位置（実測）
print(f"sizeHintForRow(0)={rh}  visualRect(0).height()={view.visualRect(view.model().index(0,0)).height()}  visualRect(child).height()={view.visualRect(view.model().index(0,0).child(0,0)).height()}  tree header natural top={tree_top}  scroll max={bar.maximum()}")
for value, name in ((0, "a_top"),
                    (rh * 3, "b_pinned"),
                    (tree_top - rh // 2, "c_pushed"),
                    (tree_top - 5, "c2_pushed"),
                    (tree_top, "d_swapped")):
    bar.setValue(value)
    app.processEvents()
    st = view._sticky()
    print(f"{name}: scroll={bar.value()} "
          f"sticky={'None' if st is None else (st[0].data(Qt.DisplayRole), st[1].y())}")
    dlg.grab().save(f"{name}.png")

if "--gui" in sys.argv:
    sys.exit(app.exec_())
