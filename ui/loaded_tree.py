"""
loaded_tree.py
==============
ロード済みパネルの本体（共通の列ヘッダー＋Source/Treeの2フォルダ＋行）を1つの
`QTreeView` で描く（行ウィジェット＋`QScrollArea`方式から置き換え）。
`ui/project_tree.py: ProjectTreeView` と
同じ作りだが、共通の基底クラスは作らない（列の数・役割、選択の意味（見た目だけ／
3Dビュー連動）、右クリックが選択を動かすかどうか、トグル列の有無、span と
delegate の有無が全部違うため）。

列は5つ（`COL_LOCK`〜`COL_METRIC`）:

```
┌────┬────┬────┬──────────────┬────────┐
│lock│eye │色  │ Name         │ Prog.  │
├────┴────┴────┴──────────────┴────────┤
│ ▾ Source                          3  │  ← フォルダ行（setFirstColumnSpanned）
│ 🔒 👁 ■ src_001              12.3%  │
├────────────────────────────────────────┤
│ ▾ Tree                           12  │
│ 🔒 👁 ■ tree_001                     │
└────────────────────────────────────────┘
```

eye/lock/色見本は**独立した3列にDecorationRoleのQIconを置くだけ**（`QStyledItemDelegate`
も`setIndexWidget`も使わない）。アイコンは`__init__`で4枚（lock/eye×on/off）
作って使い回し、色見本のQIconは色ごとにキャッシュする ―― 行ごとの`setStyleSheet`も
`QPixmap`の生成も1回も行わない。

ハイライトは`QTreeView`の標準選択そのもの（`SingleSelection`/`SelectRows`）にする。
プロジェクトパネルの選択が見た目だけなのに対し、ここは**3Dビューの強調とIdentifyに
連動する状態**なので以下の3経路だけは選択を動かしてはいけない：
eye/lock/色見本のクリック（`mousePressEvent`が`super()`を呼ばずに処理する）、
右クリック（`_on_context_menu`は`indexAt`を読むだけで選択しない、プロジェクト側と
逆なので注意）、`set_highlight`とモデル作り直し後の選択復元（`_syncing`
フラグで`sig_*_highlighted`を出さない）。

`_build_folder`に渡される`colors`は呼び出し側（`main.py`）が`display_names`と
同じキー集合から作った複製であるのが正だが、それが崩れていても（渡された
`colors`にキーが欠けていても）パレット既定色に落ちて描画は止まらない保険を持つ。

クラス一覧：
──────────────────────────────────────
LoadedTreeView                     ：　ロード済みパネルの本体（本ファイルで完結する唯一のクラス）
LoadedTreeView.set_sources         ：　Source側の描画引数（names/colors/metrics/locked/visible）を控えて作り直す
LoadedTreeView.set_trees           ：　Tree側の描画引数を控えて作り直す
LoadedTreeView.set_pools           ：　Source/Tree両方の描画引数を控えてrefresh()を1回だけ呼ぶ
                                      （set_sources+set_trees だと全再構築が2回走る）
LoadedTreeView.set_metric_key      ：　行の右端に出すプロパティ（既定Prog.）を切り替えて作り直す
LoadedTreeView.metric_key          ：　いまの表示プロパティ（読み取り専用）
LoadedTreeView.set_distance_available：　C2Cの有無で⇅候補に「距離」を足す/外す
                                      （無くなったのに選択中ならProg.に戻す）
LoadedTreeView.metric_specs        ：　いまの⇅候補（`RightPanel`がメニューを組むのに読む）
LoadedTreeView.set_highlight       ：　外部（Identify）からの選択。シグナルは出さない
LoadedTreeView.edit_tree_name      ：　指定した個体の名前セルの編集を開始する（右クリックメニュー用）
LoadedTreeView.row_count           ：　Source＋Treeの行数（`RightPanel`のボタン有効化に使う）
LoadedTreeView.set_all_visible     ：　全行のeye列をその場で書き換える（モデルは作り直さない）
LoadedTreeView.toggle_selected_visible：　選択中の行のeyeを反転する（Eキー。eyeクリックと同じ経路）
LoadedTreeView.refresh             ：　モデルを作り直す（展開状態・選択・スクロール位置を保ったまま）

[内部処理]
LoadedTreeView._build_folder       ：　1フォルダ分（Source or Tree）のQStandardItemツリーを組む
LoadedTreeView._swatch_icon        ：　色見本のQIcon（色ごとにキャッシュ）
LoadedTreeView._restore_selection  ：　refresh()前に控えた選択をモデル作り直し後に復元する（_syncing）
LoadedTreeView._all_rows_visible   ：　いま並んでいる行が全て表示中か（記憶変数を持たず毎回モデルから
                                      数える）
LoadedTreeView._update_header_eye_icon：　列1（eye）のヘッダーアイコンを`_all_rows_visible()`に合わせて描き直す
LoadedTreeView._apply_sort_indicator：　ソートの矢印をName/値のうち`_sort_field`の列へ置き直す
                                      （Qtがクリックした列へ勝手に移すのを戻す）
LoadedTreeView.mousePressEvent     ：　フォルダ開閉→トグル列→選択解除→標準選択、の順で判定する
LoadedTreeView.mouseDoubleClickEvent：　2回目の押下もmousePressEventへ回す（連打で選択トグルが
                                      飲まれないように。ダブルクリックでの改名はしない）
LoadedTreeView.keyPressEvent       ：　Eキーは先頭文字検索に使わず親（MistApp）へ流す
LoadedTreeView._handle_toggle_click：　lock/eye/色見本クリックの処理（選択は動かさない）
LoadedTreeView._on_selection_changed：　選択変更→sig_source_highlighted/sig_tree_highlighted
LoadedTreeView._on_expanded        ：　フォルダの展開シグナル→三角の更新＋状態の記憶
LoadedTreeView._on_collapsed       ：　フォルダの折り畳みシグナル→三角の更新＋状態の記憶
LoadedTreeView._on_header_clicked  ：　列1＝全表示トグル、列3/4＝ソートfield/向きの切り替え。
                                      それ以外の列では矢印を元へ戻すだけ
LoadedTreeView._on_context_menu    ：　行の右クリック。選択は動かさずsig_context_menu_requestedを出す
LoadedTreeView._on_item_changed    ：　個体名セルの編集確定。作り直し中は無視する（_building）

_FolderCountDelegate                ：　フォルダ行だけ左端のガターに▾/▸を描いてからsuper().paint()し、
                                      さらに`option.rect`の右端に件数を右寄せで描く

[シグナル]（`RightPanel`の同名シグナルへそのまま中継される）
sig_source_visibility       ：　(source_id, visible)
sig_tree_visibility         ：　(tree_id, visible)
sig_source_lock_changed     ：　(source_id, locked)
sig_tree_lock_changed       ：　(tree_id, locked)
sig_source_color_changed    ：　(source_id, color[r,g,b])
sig_tree_color_changed      ：　(tree_id, color[r,g,b])
sig_source_highlighted      ：　source_id(int) | None
sig_tree_highlighted        ：　tree_id(int) | None
sig_all_visible             ：　bool（ヘッダーのeye列クリック）
sig_tree_renamed            ：　(tree_id, new_name)
sig_context_menu_requested  ：　(viewport, pos, is_source, ident) ―
                               メニューの組み立ては呼び出し側（RightPanel._show_load_menu）
"""

from __future__ import annotations


from PyQt5.QtCore import Qt, QModelIndex, QItemSelectionModel, QRect, QSize, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPixmap, QStandardItem, QStandardItemModel
from PyQt5.QtWidgets import (
    QHeaderView, QStyledItemDelegate, QStyleOptionViewItem, QTreeView,
)

from core.panel_metrics import (
    METRIC_DISTANCE, METRIC_PROG, MetricSpec, format_metric, loaded_metrics, metric_spec,
    sorted_ids,
)
from core.tree_store import PALETTE_COLORS, source_display_name
from ui.widgets import _load_icon, _load_svg_icon, _show_palette_popup

_ITEM_INDENT = 14          # 子行の字下げ（旧 right_panel._ITEM_INDENT と同じ値）
_TOGGLE_COL_WIDTH = 22
COL_LOCK, COL_EYE, COL_SWATCH, COL_NAME, COL_METRIC = range(5)
_TOGGLE_COLS = (COL_LOCK, COL_EYE, COL_SWATCH)
_SORTABLE_COLS = (COL_NAME, COL_METRIC)   # 並べ替えできる列＝ソート矢印を出してよい列

_ROLE_KIND = Qt.UserRole + 1      # "source" / "tree" / _KIND_FOLDER
_ROLE_IDENT = Qt.UserRole + 2
_ROLE_OLD_NAME = Qt.UserRole + 3  # 改名前の表示名（空入力を元に戻すため）
_ROLE_COUNT = Qt.UserRole + 5     # フォルダの件数（delegateが右端に描く）
_ROLE_LOCKED = Qt.UserRole + 6    # lock列の現在状態（bool）
_ROLE_VISIBLE = Qt.UserRole + 7   # eye列の現在状態（bool）
_ROLE_COLOR = Qt.UserRole + 8     # 色見本の現在色（list[float]、パレットポップアップのcurrent用）

_KIND_FOLDER = "folder"

_FOLDER_BG = QColor("#333")
_FOLDER_FG = QColor("#ccc")
_COUNT_FG = QColor("#888")
_ITEM_FG = QColor("#ccc")

# 選択のハイライト色はQt（Fusion）の既定（#308cc6、Active/Inactive同値）のまま。
# QTreeView::item:selected は書かない。
_QSS = """
QTreeView { background-color: #1e1e1e; border: 1px solid #444; outline: none; }
QTreeView::item { padding: 1px 0; }
/* 列ヘッダーの背景は Source/Tree のフォルダ行と同じグレー（_FOLDER_BG = #333）にする。
   列間の区切りは border-right（最後の列だけは右端に線が残らないよう外す）。
   横paddingを4px→3pxに詰めているのは、22px幅のlock/eye/色見本列で
   14pxのアイコンが border-right のぶん欠けないようにするため。 */
QHeaderView::section { background-color: #333; color: #ccc; border: none;
                        border-right: 1px solid #444;
                        border-bottom: 1px solid #444; padding: 2px 3px; }
QHeaderView::section:last, QHeaderView::section:only-one { border-right: none; }
"""


class _FolderCountDelegate(QStyledItemDelegate):
    """フォルダ行だけ、三角（▾/▸）を左端の_ITEM_INDENT幅ガターに描いてから
    `super().paint()`し、最後に`option.rect`の右端へ件数を右寄せで描く
    （span中はフォルダの項目だけが描画されるので、他の行では`_ROLE_KIND`/`_ROLE_COUNT`が
    フォルダを示さない・Noneのままなので、どちらの追加描画もしない）。"""

    def paint(self, painter, option, index):
        if index.data(_ROLE_KIND) != _KIND_FOLDER:
            super().paint(painter, option, index)
            return

        painter.save()
        painter.fillRect(option.rect, _FOLDER_BG)
        expanded = self.parent().isExpanded(index)
        arrow_rect = QRect(option.rect.left(), option.rect.top(),
                            _ITEM_INDENT, option.rect.height())
        painter.setPen(_FOLDER_FG)
        painter.drawText(arrow_rect, Qt.AlignCenter, "▾" if expanded else "▸")
        painter.restore()

        opt = QStyleOptionViewItem(option)
        opt.rect = option.rect.adjusted(_ITEM_INDENT, 0, 0, 0)
        super().paint(painter, opt, index)

        count = index.data(_ROLE_COUNT)
        if count is None:
            return
        painter.save()
        painter.setPen(_COUNT_FG)
        painter.drawText(option.rect.adjusted(0, 0, -6, 0),
                          Qt.AlignRight | Qt.AlignVCenter, str(count))
        painter.restore()


class LoadedTreeView(QTreeView):
    """ロード済みパネルの Source / Tree を1つの QTreeView で描く。"""

    sig_source_visibility = pyqtSignal(int, bool)
    sig_tree_visibility = pyqtSignal(int, bool)
    sig_source_lock_changed = pyqtSignal(int, bool)
    sig_tree_lock_changed = pyqtSignal(int, bool)
    sig_source_color_changed = pyqtSignal(int, list)
    sig_tree_color_changed = pyqtSignal(int, list)
    sig_source_highlighted = pyqtSignal(object)
    sig_tree_highlighted = pyqtSignal(object)
    sig_all_visible = pyqtSignal(bool)
    sig_tree_renamed = pyqtSignal(int, str)
    sig_context_menu_requested = pyqtSignal(object, object, bool, int)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._source_args: tuple | None = None   # (names, colors, metrics, locked, visible)
        self._tree_args: tuple | None = None
        self._metric_key: str = METRIC_PROG
        self._distance_available: bool = False
        self._sort_field: str = "name"
        self._sort_ascending: bool = True
        self._source_expanded: bool = True
        self._tree_expanded: bool = True
        self._building = False
        self._syncing = False     # True の間はsig_*_highlightedを出さない

        self._source_name_items: dict[int, QStandardItem] = {}
        self._tree_name_items: dict[int, QStandardItem] = {}
        self._source_folder_item: QStandardItem | None = None
        self._tree_folder_item: QStandardItem | None = None

        self._icon_lock_on = _load_icon("lock.png", QColor("#eee"))
        self._icon_lock_off = _load_icon("lock.png", QColor("#444"))
        self._icon_eye_on = _load_icon("eye.png", QColor("#eee"))
        self._icon_eye_off = _load_icon("eye.png", QColor("#444"))
        self._source_icon = _load_svg_icon("ti-cloud.svg", QColor("#ccc"), size=14)
        self._tree_icon = _load_svg_icon("ti-tree.svg", QColor("#ccc"), size=14)
        self._swatch_icon_cache: dict[tuple[int, int, int], QIcon] = {}

        model = QStandardItemModel(self)
        model.setColumnCount(5)   # ヘッダーの列モード設定より前に列を確保しておく必要がある
        model.itemChanged.connect(self._on_item_changed)
        self.setModel(model)
        self.selectionModel().selectionChanged.connect(self._on_selection_changed)

        self.setUniformRowHeights(True)
        self.setRootIsDecorated(False)
        self.setIndentation(_ITEM_INDENT)
        self.setIconSize(QSize(14, 14))
        self.setTextElideMode(Qt.ElideRight)
        self.setSelectionMode(QTreeView.SingleSelection)
        self.setSelectionBehavior(QTreeView.SelectRows)
        # 改名は右クリックメニューの「名前を変更」（edit_tree_name）だけ。
        # ダブルクリックは選択トグルの連打に使うので編集を始めない（mouseDoubleClickEvent）
        self.setEditTriggers(QTreeView.NoEditTriggers)
        self.setExpandsOnDoubleClick(False)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setItemDelegate(_FolderCountDelegate(self))

        header = self.header()
        header.setMinimumSectionSize(20)      # 既定36pxのままだと22px列が作れない
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setStretchLastSection(False)
        header.sectionClicked.connect(self._on_header_clicked)

        self.expanded.connect(self._on_expanded)
        self.collapsed.connect(self._on_collapsed)
        self.customContextMenuRequested.connect(self._on_context_menu)

        self.setStyleSheet(_QSS)

        # 起動直後（まだset_sources/set_treesが来ていない状態）でも、列ヘッダー
        # （lock/eye/色＋Name/値）と件数0のSource/Treeフォルダ行を出しておく。
        # refresh()は全体を_syncingで挟むのでsig_*_highlightedは飛ばない
        # （プロジェクトを閉じた直後とまったく同じ見た目になる）
        self.refresh()

    def _swatch_icon(self, color: list[float]) -> QIcon:
        """色見本のQIcon。PALETTE_COLORSは有限なので色ごとにキャッシュする
        （毎行QPixmapを描くとの速度が出ない）。"""
        key = tuple(int(c * 255) for c in color[:3])
        icon = self._swatch_icon_cache.get(key)
        if icon is None:
            pm = QPixmap(14, 14)
            pm.fill(QColor(*key))
            painter = QPainter(pm)
            painter.setPen(QColor("#555"))
            painter.drawRect(0, 0, 13, 13)
            painter.end()
            icon = QIcon(pm)
            self._swatch_icon_cache[key] = icon
        return icon

    # ──────────────────────────────────────
    # 公開API
    # ──────────────────────────────────────

    def set_sources(self, source_names: dict[int, str], source_colors: dict[int, list[float]],
                     metrics: dict[int, dict[str, float | int | None]],
                     source_locked: dict[int, bool],
                     source_visible: dict[int, bool] | None = None):
        self._source_args = (source_names, source_colors, metrics, source_locked, source_visible)
        self.refresh()

    def set_trees(self, tree_names: dict[int, str], tree_colors: dict[int, list[float]],
                   metrics: dict[int, dict[str, float | int | None]],
                   tree_locked: dict[int, bool],
                   tree_visible: dict[int, bool] | None = None):
        self._tree_args = (tree_names, tree_colors, metrics, tree_locked, tree_visible)
        self.refresh()

    def set_pools(self, source_args: tuple, tree_args: tuple):
        """SourceとTreeの引数を両方差し替えてから`refresh()`を1回だけ呼ぶ。

        `set_sources`→`set_trees`と2回呼ぶとモデルの全再構築が2回走る
        （`refresh()`は毎回Source/Treeの両フォルダを組み直すため）。呼び出し元が
        両方を続けて更新するときはこちらを使う。
        `set_sources`/`set_trees`は片方だけ更新する呼び出し元のために残す。
        """
        self._source_args = source_args
        self._tree_args = tree_args
        self.refresh()

    def set_metric_key(self, key: str):
        if key == self._metric_key:
            return
        self._metric_key = key
        self.refresh()

    @property
    def metric_key(self) -> str:
        return self._metric_key

    def set_distance_available(self, available: bool):
        """C2Cの有無で⇅候補に「距離」を足す/外す。無くなったのに選択中ならProg.に戻す。

        値が変わらなければ何もしない（`main.py`がパネル更新のたびに無条件で呼ぶため、
        そのままだと`refresh()`の完全な空振りになる）。
        """
        if available == self._distance_available:
            return
        self._distance_available = available
        if not available and self._metric_key == METRIC_DISTANCE:
            self._metric_key = METRIC_PROG
        self.refresh()

    @property
    def metric_specs(self) -> tuple[MetricSpec, ...]:
        return loaded_metrics(self._distance_available)

    def row_count(self) -> int:
        return len(self._source_name_items) + len(self._tree_name_items)

    def edit_tree_name(self, tree_id: int):
        """指定した個体の名前セルの編集を開始する（右クリックメニューの「名前を変更」用）。"""
        item = self._tree_name_items.get(tree_id)
        if item is None:
            return
        index = item.index()
        self.setCurrentIndex(index)
        self.edit(index)

    def set_highlight(self, source_id: int | None, tree_id: int | None):
        """外部（Identify）からの選択。シグナルは出さない（`_syncing`）。
        該当行が畳んだフォルダの中にあるときは先に開き、上端までスクロールする
        （`scrollTo(PositionAtTop)`、末尾付近は現行の`_scroll_row_to_top`と同じく
        スクロールバーの丸めで上端までは来ない）。"""
        self._syncing = True
        try:
            item = None
            if source_id is not None:
                item = self._source_name_items.get(source_id)
            if tree_id is not None:
                item = self._tree_name_items.get(tree_id)
            if item is None:
                self.selectionModel().clearSelection()
                self.setCurrentIndex(QModelIndex())
                return
            parent = item.parent()
            if parent is not None and not self.isExpanded(parent.index()):
                self.setExpanded(parent.index(), True)
                if parent is self._source_folder_item:
                    self._source_expanded = True
                elif parent is self._tree_folder_item:
                    self._tree_expanded = True
            index = item.index()
            self.setCurrentIndex(index)
            self.selectionModel().select(
                index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
            self.scrollTo(index, QTreeView.PositionAtTop)
        finally:
            self._syncing = False

    def refresh(self):
        """モデルを作り直す。展開状態・選択（＝ハイライト）・スクロール位置を保つ。
        `_syncing`で丸ごと挟むので、`model.clear()`や選択の復元が
        `sig_*_highlighted`を誤って出すことはない。

        作り直しの途中は列幅が既定値へ一度戻る（`model.clear()`で列ごと消えるため）ので、
        全体を`setUpdatesEnabled(False)`で囲んで中間状態を描かせない。
        """
        self._building = True
        self._syncing = True
        self.setUpdatesEnabled(False)
        try:
            model = self.model()
            scroll_val = self.verticalScrollBar().value()
            sel = self.selected()

            model.clear()
            model.setColumnCount(5)
            spec = metric_spec(self.metric_specs, self._metric_key)
            model.setHorizontalHeaderLabels(["", "", "", "Name", spec.label])
            model.horizontalHeaderItem(COL_METRIC).setToolTip(spec.tooltip)
            model.setHorizontalHeaderItem(COL_EYE, QStandardItem())

            header = self.header()
            header.setSectionResizeMode(COL_LOCK, QHeaderView.Fixed)
            header.resizeSection(COL_LOCK, _ITEM_INDENT + _TOGGLE_COL_WIDTH)
            for c in (COL_EYE, COL_SWATCH):
                header.setSectionResizeMode(c, QHeaderView.Fixed)
                header.resizeSection(c, _TOGGLE_COL_WIDTH)
            header.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
            header.setSectionResizeMode(COL_METRIC, QHeaderView.Interactive)

            self._source_name_items = {}
            self._tree_name_items = {}
            root = model.invisibleRootItem()

            src_names, src_colors, src_metrics, src_locked, src_visible = (
                self._source_args or ({}, {}, {}, {}, None))
            tree_names, tree_colors, tree_metrics, tree_locked, tree_visible = (
                self._tree_args or ({}, {}, {}, {}, None))
            src_display = {sid: source_display_name(name) for sid, name in src_names.items()}

            src_folder, src_blanks = self._build_folder(
                "source", "Source", self._source_icon,
                src_display, src_colors, src_metrics, src_locked, src_visible,
                self._source_name_items)
            tree_folder, tree_blanks = self._build_folder(
                "tree", "Tree", self._tree_icon,
                tree_names, tree_colors, tree_metrics, tree_locked, tree_visible,
                self._tree_name_items)
            root.appendRow([src_folder] + src_blanks)
            root.appendRow([tree_folder] + tree_blanks)
            self._update_header_eye_icon()   # 行がモデルに入ってからでないと数えられない
            self.setFirstColumnSpanned(0, QModelIndex(), True)   # フォルダ名クリップ対策
            self.setFirstColumnSpanned(1, QModelIndex(), True)

            self._source_folder_item = src_folder
            self._tree_folder_item = tree_folder
            self.setExpanded(src_folder.index(), self._source_expanded)
            self.setExpanded(tree_folder.index(), self._tree_expanded)

            self._apply_sort_indicator()

            self._restore_selection(sel)
            self.resizeColumnToContents(COL_METRIC)

            self.updateGeometries()
            self.verticalScrollBar().setValue(scroll_val)
        finally:
            self._building = False
            self._syncing = False
            self.setUpdatesEnabled(True)

    # ──────────────────────────────────────
    # 内部処理
    # ──────────────────────────────────────

    def _build_folder(self, kind: str, label: str, icon: QIcon,
                       display_names: dict[int, str], colors: dict[int, list[float]],
                       metrics: dict[int, dict[str, float | int | None]],
                       locked_map: dict[int, bool], visible_map: dict[int, bool] | None,
                       name_items_out: dict[int, QStandardItem],
                       ) -> tuple[QStandardItem, list[QStandardItem]]:
        """1フォルダ分（Source or Tree）のQStandardItemツリーを組み、
        (folder_item, blank_sibling_items) を返す。5列ぶんappendRowできるよう、
        フォルダ項目には空の同背景アイテムを4つ添える（span中は描かれない）。"""
        folder_item = QStandardItem()
        folder_item.setFlags(Qt.ItemIsEnabled)
        folder_item.setData(_KIND_FOLDER, _ROLE_KIND)
        folder_item.setData(len(display_names), _ROLE_COUNT)
        folder_item.setBackground(_FOLDER_BG)
        folder_item.setForeground(_FOLDER_FG)
        font = folder_item.font()
        font.setBold(True)
        folder_item.setFont(font)
        folder_item.setIcon(icon)
        folder_item.setText(label)

        blanks = []
        for _ in range(4):
            blank = QStandardItem()
            blank.setFlags(Qt.ItemIsEnabled)
            blank.setBackground(_FOLDER_BG)
            blanks.append(blank)

        ordered_ids = sorted_ids(display_names, metrics, self._metric_key,
                                  self._sort_field, self._sort_ascending)
        for ident in ordered_ids:
            display_name = display_names[ident]
            locked = locked_map.get(ident, False)
            visible = visible_map.get(ident, True) if visible_map is not None else True
            # 色だけは欠けると KeyError になるので、eye/lock と同じく落ちない形にする。
            # 呼び出し側が names と同じキー集合を渡すのが正（main.py 側）で、
            # ここは保険。既定値の式は TreeStore._init_source_state/_init_tree_state の
            # 「色は目録IDから PALETTE_COLORS を割り当て直す」と揃えてあるので、
            # 保険が発動しても表示される色が化けない。
            color = colors.get(ident) or PALETTE_COLORS[(ident - 1) % len(PALETTE_COLORS)]

            lock_item = QStandardItem()
            lock_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            lock_item.setIcon(self._icon_lock_on if locked else self._icon_lock_off)
            lock_item.setData(locked, _ROLE_LOCKED)

            eye_item = QStandardItem()
            eye_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            eye_item.setIcon(self._icon_eye_on if visible else self._icon_eye_off)
            eye_item.setData(visible, _ROLE_VISIBLE)

            swatch_item = QStandardItem()
            swatch_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            swatch_item.setIcon(self._swatch_icon(color))
            swatch_item.setData(list(color), _ROLE_COLOR)

            name_item = QStandardItem(display_name)
            name_item.setToolTip(display_name)
            name_item.setForeground(_ITEM_FG)
            name_item.setData(display_name, _ROLE_OLD_NAME)
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable
            if kind == "tree":
                flags |= Qt.ItemIsEditable   # Treeの名前だけedit_tree_name（右クリック「名前を変更」）で編集できる
            name_item.setFlags(flags)

            metric_item = QStandardItem(format_metric(
                self._metric_key, metrics.get(ident, {}).get(self._metric_key)))
            metric_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            metric_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            metric_item.setForeground(_ITEM_FG)

            for it in (lock_item, eye_item, swatch_item, name_item, metric_item):
                it.setData(kind, _ROLE_KIND)
                it.setData(ident, _ROLE_IDENT)

            folder_item.appendRow([lock_item, eye_item, swatch_item, name_item, metric_item])
            name_items_out[ident] = name_item

        return folder_item, blanks

    def _restore_selection(self, sel: tuple[str, int] | None):
        if sel is None:
            return
        kind, ident = sel
        items = self._source_name_items if kind == "source" else self._tree_name_items
        item = items.get(ident)
        if item is None:
            return
        index = item.index()
        self.setCurrentIndex(index)
        self.selectionModel().select(
            index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)

    def selected(self) -> tuple[str, int] | None:
        """選択中の行を (kind, ident) で返す。フォルダ行や無選択ならNone。"""
        sel_model = self.selectionModel()
        if sel_model is None:
            return None
        rows = sel_model.selectedRows(COL_NAME)
        if not rows:
            return None
        item = self.model().itemFromIndex(rows[0])
        if item is None:
            return None
        kind = item.data(_ROLE_KIND)
        if kind not in ("source", "tree"):
            return None
        return (kind, item.data(_ROLE_IDENT))

    def _all_rows_visible(self) -> bool:
        """いま並んでいる行が全て表示中か。**行が0件ならTrue**（ロード済み0件＝起動直後の姿）。

        記憶変数を持たず毎回モデルから数える。
        行数はロード済みの件数なので、数えるコストは無視できる。
        """
        model = self.model()
        for items in (self._source_name_items, self._tree_name_items):
            for name_item in items.values():
                eye = model.itemFromIndex(name_item.index().siblingAtColumn(COL_EYE))
                if eye is not None and not eye.data(_ROLE_VISIBLE):
                    return False
        return True

    def _update_header_eye_icon(self):
        item = self.model().horizontalHeaderItem(COL_EYE)
        if item is not None:
            item.setIcon(self._icon_eye_on if self._all_rows_visible() else self._icon_eye_off)

    def _apply_sort_indicator(self):
        """ソートの矢印を`_sort_field`/`_sort_ascending`どおりの列へ置き直す。

        `QHeaderView`は**クリックされたセクションへ矢印を自分で移してから**
        `sectionClicked`を出す（Qt5 `QHeaderViewPrivate::flipSortIndicator`）。
        lock/eye/色見本の3列は並べ替えの対象ではないので、`_on_header_clicked`の
        冒頭でこれを呼んで戻す。
        `setSortIndicator`はC++側で仮想関数ではなく、継承して上書きしても
        この内部呼び出しは捕まえられない。"""
        self.header().setSortIndicator(
            COL_NAME if self._sort_field == "name" else COL_METRIC,
            Qt.AscendingOrder if self._sort_ascending else Qt.DescendingOrder)

    def set_all_visible(self, visible: bool):
        """全行のeye列をまとめて書き換える（**モデルは作り直さない**）。

        行ごとのeye（`_handle_toggle_click`のCOL_EYE分岐）をn行に広げただけのもの。
        `refresh()`を通すと`model.clear()`のたびに列幅が動くため、表示切替では
        作り直さない。

        `_source_args`/`_tree_args`が抱えるvisible辞書は`TreeStore.view_state`の
        実体そのものなので、ここで控えを直す必要はない。
        """
        model = self.model()
        icon = self._icon_eye_on if visible else self._icon_eye_off
        for items in (self._source_name_items, self._tree_name_items):
            for name_item in items.values():
                eye = model.itemFromIndex(name_item.index().siblingAtColumn(COL_EYE))
                if eye is None:
                    continue
                eye.setData(visible, _ROLE_VISIBLE)
                eye.setIcon(icon)
        self._update_header_eye_icon()

    def toggle_selected_visible(self) -> tuple[str, int, bool] | None:
        """選択中の行のeyeを反転する（MistAppのEキー）。

        行のeyeクリック（`_handle_toggle_click`のCOL_EYE分岐）をそのまま通すので、
        アイコン・ヘッダー・`sig_*_visibility`の順も同じ。モデルは作り直さず、選択も動かさない
        （非表示にした行は選ばれたままなので、もう一度押せば戻る）。
        戻り値は (kind, ident, 反転後のvisible)。選択が無ければ None。
        """
        sel = self.selected()
        if sel is None:
            return None
        kind, ident = sel
        items = self._source_name_items if kind == "source" else self._tree_name_items
        name_item = items.get(ident)
        if name_item is None:
            return None
        eye_index = name_item.index().siblingAtColumn(COL_EYE)
        self._handle_toggle_click(eye_index)
        eye = self.model().itemFromIndex(eye_index)
        return kind, ident, bool(eye.data(_ROLE_VISIBLE))

    def keyPressEvent(self, event):
        """Eキー（修飾なし）は`QTreeView`の先頭文字検索に食わせず、親へ流す。

        パネルで行を選んだ直後はフォーカスがここにあり、そのままだとEが
        `keyboardSearch`に消費されて`MistApp.keyPressEvent`（表示切替）へ届かない。
        """
        if event.key() == Qt.Key_E and event.modifiers() == Qt.NoModifier:
            event.ignore()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        """段階の順で判定する。フォルダ判定をトグル列の判定より先に行う
        （span中の`indexAt`は常に列0を返すため）。"""
        index = self.indexAt(event.pos())
        if not index.isValid() or event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        kind_item = self.model().itemFromIndex(index.siblingAtColumn(0))
        if kind_item is None:
            super().mousePressEvent(event)
            return
        kind = kind_item.data(_ROLE_KIND)
        if kind == _KIND_FOLDER:
            self.setExpanded(index, not self.isExpanded(index))
            return
        if index.column() in _TOGGLE_COLS:
            self._handle_toggle_click(index)
            return
        if self.selectionModel().isRowSelected(index.row(), index.parent()):
            self.selectionModel().clearSelection()
            self.setCurrentIndex(QModelIndex())
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        """ダブルクリックも普通の押下として扱う（`super()`は呼ばない）。

        Qtはダブルクリック間隔内の2回目の押下を`mousePressEvent`ではなくここへ届け、
        標準の`QTreeView`は押した位置が`pressedIndex`と同じだと押下として扱わない。
        `pressedIndex`は`super().mousePressEvent`を通ったときにしか更新されず、
        `mousePressEvent`の選択解除の経路は`super()`を呼ばないので、選択→解除→すぐ選択の
        3回目（や選択→すぐ解除の2回目）が飲まれて、間隔が過ぎるまで押せなくなっていた。
        ここでは改名も始めない（`NoEditTriggers`。改名は`edit_tree_name`だけ）。"""
        self.mousePressEvent(event)

    def _handle_toggle_click(self, index):
        """lock/eye/色見本クリックの処理。選択（＝3Dのハイライト）は動かさない
        （呼び出し元の`mousePressEvent`が`super()`を呼ばないことで保証される）。"""
        kind_item = self.model().itemFromIndex(index.siblingAtColumn(0))
        kind = kind_item.data(_ROLE_KIND)
        ident = kind_item.data(_ROLE_IDENT)
        item = self.model().itemFromIndex(index)
        col = index.column()
        if col == COL_LOCK:
            locked = not item.data(_ROLE_LOCKED)
            item.setData(locked, _ROLE_LOCKED)
            item.setIcon(self._icon_lock_on if locked else self._icon_lock_off)
            sig = self.sig_source_lock_changed if kind == "source" else self.sig_tree_lock_changed
            sig.emit(ident, locked)
        elif col == COL_EYE:
            visible = not item.data(_ROLE_VISIBLE)
            item.setData(visible, _ROLE_VISIBLE)
            item.setIcon(self._icon_eye_on if visible else self._icon_eye_off)
            self._update_header_eye_icon()
            sig = self.sig_source_visibility if kind == "source" else self.sig_tree_visibility
            sig.emit(ident, visible)
        elif col == COL_SWATCH:
            current = item.data(_ROLE_COLOR)
            sig = self.sig_source_color_changed if kind == "source" else self.sig_tree_color_changed
            _show_palette_popup(
                self.viewport(), lambda c, i=ident, s=sig: s.emit(i, c),
                current=current, anchor_rect=self.visualRect(index))

    def _on_selection_changed(self, *_args):
        if self._syncing:
            return
        sel = self.selected()
        if sel is None:
            self.sig_source_highlighted.emit(None)   # main.py側でtree側も一緒にNoneになる
            return
        kind, ident = sel
        if kind == "source":
            self.sig_source_highlighted.emit(ident)
        else:
            self.sig_tree_highlighted.emit(ident)

    def _on_expanded(self, index):
        self._on_folder_toggled(index, True)

    def _on_collapsed(self, index):
        self._on_folder_toggled(index, False)

    def _on_folder_toggled(self, index, expanded: bool):
        item = self.model().itemFromIndex(index.siblingAtColumn(0))
        if item is None or item.data(_ROLE_KIND) != _KIND_FOLDER:
            return
        self.viewport().update()   # delegateが描く三角を新しい開閉状態で塗り直す
        if item is self._source_folder_item:
            self._source_expanded = expanded
        elif item is self._tree_folder_item:
            self._tree_expanded = expanded

    def _on_header_clicked(self, col: int):
        """列1＝全表示トグル、列3/4＝ソートfield/向きの切り替え。

        ソート対象外の列（lock/eye/色見本）では、Qtがこのスロットを呼ぶ前に
        矢印をその列へ移してしまっているので、まず元の列へ戻す。
        """
        if col not in _SORTABLE_COLS:
            self._apply_sort_indicator()
        if col == COL_EYE:
            visible = not self._all_rows_visible()
            self.set_all_visible(visible)      # 先に自分の行を直す（行ごとのeyeと同じ順序）
            self.sig_all_visible.emit(visible)
            return
        if col == COL_NAME:
            field = "name"
        elif col == COL_METRIC:
            field = "metric"
        else:
            return
        if self._sort_field == field:
            self._sort_ascending = not self._sort_ascending
        else:
            self._sort_field = field
            self._sort_ascending = True
        self.refresh()

    def _on_context_menu(self, pos):
        """行の右クリック。選択は動かさない（
        プロジェクト側は逆に選択するので、そちらのコードをコピーしてくるときの
        落とし穴になる）。"""
        index = self.indexAt(pos)
        if not index.isValid():
            return
        item = self.model().itemFromIndex(index.siblingAtColumn(0))
        if item is None or item.data(_ROLE_KIND) not in ("source", "tree"):
            return
        is_source = item.data(_ROLE_KIND) == "source"
        ident = item.data(_ROLE_IDENT)
        self.sig_context_menu_requested.emit(self.viewport(), pos, is_source, ident)

    def _on_item_changed(self, item: QStandardItem):
        """個体名セルの編集確定。モデルを作り直している最中（`_building`）は無視する
        （忘れると作り直しのたびに全個体ぶんのsig_tree_renamedが飛ぶ）。"""
        if self._building:
            return
        if item.column() != COL_NAME or item.data(_ROLE_KIND) != "tree":
            return
        tree_id = item.data(_ROLE_IDENT)
        old_name = item.data(_ROLE_OLD_NAME)
        new_name = item.text().strip()
        if not new_name:
            self._building = True
            item.setText(old_name)
            self._building = False
            return
        if new_name == old_name:
            return
        item.setData(new_name, _ROLE_OLD_NAME)
        item.setToolTip(new_name)
        # イベントループに戻してから出す（呼び出し側がここでパネルを作り直すため）
        QTimer.singleShot(0, lambda tid=tree_id, name=new_name: self.sig_tree_renamed.emit(tid, name))
