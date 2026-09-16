"""
project_tree.py
================
プロジェクトパネルの本体（Source/Treeの2フォルダ＋行）を1つの `QTreeView` で描く
（行ウィジェットの `QScrollArea` 方式から置き換え、2202行で6.4秒→数十ms
（Linuxでの計測は7ms、Windows実機は§10参照）、docs/project_panel_treeview_plan.md）。

`ProjectTreeView` は自分のデータ（直近の names/metrics/loaded 引数）・並び順・
表示プロパティ（⇅で選ぶ値）・展開状態・選択・スクロール位置を全部自分で持つ。
`ui/right_panel.py` はグループ見出し（`_GroupHeader`、Advance/⇅ボタン）とシグナルの
中継だけを行う（§4.1・§4.2）。

モデルは `QStandardItemModel`（2列: 名前 / 値）。Source・Treeはトップレベルの2項目
（「フォルダ」）、その子が実際の行。並び替えは `core.panel_metrics.sorted_ids` に
Python側で任せ、`QSortFilterProxyModel` も `view.setSortingEnabled` も使わない
（§1.2）。ソートの矢印は `QHeaderView` の標準インジケータ（`setSortIndicator`）を
自分で呼んで表示するだけで、クリックでの自動並べ替えには使わない。

行数が変わるたび（ロード/アンロード・個体作成・改名・プロパティ切替・ヘッダー
クリック）に `refresh()` でモデルを作り直す。フォルダ項目は**モデルに挿す前に
子を全部 `appendRow` する**（§4.7の1。逆順だと1行ごとにシグナルが飛び、7msが
出ない）。作り直しをまたいで、フォルダの展開状態・選択中の行・スクロール位置を
保つ（§4.7の6・7）。

ロード状態のドットは `__init__` で作った `QIcon` 2枚（緑/グレー）を子行の
`DecorationRole` に載せるだけで、行ごとの `setStyleSheet` は1回も呼ばない。
フォルダ行の三角（▾/▸）は `_FolderArrowDelegate` が左端の固定幅ガターに描く
（アイコン→三角→名前ではなく、三角→アイコン→名前の順にするため）。`expanded`/
`collapsed` シグナルは三角の状態そのものではなく再描画のトリガーとして使う
（§1.5）。

個体の改名は名前セル（Treeの行のみ編集可）のダブルクリック／右クリックメニューの
「名前を変更」（`edit_tree_name`）から `QTreeView` 標準のインライン編集で行う。
確定は `model.itemChanged` を拾うが、**モデルを作り直している最中
（`_building` フラグ）は無視する**（§4.7の3。忘れると作り直しのたびに全個体が
改名扱いになる）。確定シグナル（`sig_tree_renamed`）は `QTimer.singleShot(0, ...)`
でイベントループに戻してから出す（§4.7の4。呼び出し側がその場でパネルを作り直す
ため、`itemChanged` の処理中に再入させないための遅延）。

右クリックメニューの組み立て（項目・順序・出す条件）は `ui/right_panel.py` の
`_show_load_menu` にそのまま残す。ここでは行の識別（フォルダかどうか・
source/tree・id・ロード状態）と、メニューを出す前にその行を選択状態にする
（§1.3）ところまでを担当し、`sig_context_menu_requested` で右パネルへ委譲する。

クラス一覧：
──────────────────────────────────────
ProjectTreeView                    ：　プロジェクトパネルの本体（本ファイルで完結する唯一のクラス）
ProjectTreeView.set_sources        ：　Source側の描画引数を受け取って作り直す
ProjectTreeView.set_trees          ：　Tree側の描画引数を受け取って作り直す
ProjectTreeView.set_metric_key     ：　行の右端に出すプロパティ（既定Prog.）を切り替えて作り直す
ProjectTreeView.metric_key         ：　いまの表示プロパティ（プロパティ、読み取り専用）
ProjectTreeView.selected           ：　選択中の行を (kind, ident) で返す（無選択はNone）
ProjectTreeView.edit_tree_name     ：　指定した個体の名前セルの編集を開始する（右クリックメニュー用）
ProjectTreeView.refresh            ：　モデルを作り直す（展開状態・選択・スクロール位置を保ったまま）

[内部処理]
ProjectTreeView._build_folder      ：　1フォルダ分（Source or Tree）のQStandardItemツリーを組む。
                                      子を全部appendRowしてから返す（モデルへはまだ挿していない）
_FolderArrowDelegate               ：　フォルダ行だけ、左端の固定幅ガターに▾/▸を描いてから
                                      super().paint()する（モジュールレベルのクラス）
ProjectTreeView._restore_selection ：　refresh()前に控えた選択をモデル作り直し後に復元する
ProjectTreeView._on_row_clicked    ：　行クリック。フォルダ行ならどこをクリックしても開閉する
ProjectTreeView._on_expanded       ：　フォルダの展開シグナル → 三角の更新＋状態の記憶
ProjectTreeView._on_collapsed      ：　フォルダの折り畳みシグナル → 三角の更新＋状態の記憶
ProjectTreeView._on_header_clicked ：　列ヘッダーのクリックでソートfield/向きを切り替えて作り直す
ProjectTreeView._on_context_menu   ：　行の右クリック。その行を選択してからsig_context_menu_requestedを出す
ProjectTreeView._on_item_changed   ：　個体名セルの編集確定。作り直し中は無視する（_building）

[シグナル]
sig_source_load_requested   ：　(source_id, load: bool)
sig_tree_load_requested     ：　(tree_id, load: bool)
sig_adjacent_load_requested ：　(kind: "source"/"tree", ident)
sig_tree_renamed            ：　(tree_id, new_name)
sig_tree_unassign_requested ：　(tree_id)
sig_context_menu_requested  ：　(row_widget, pos, is_source, obj_id, loaded) ―
                               メニューの組み立ては呼び出し側（RightPanel._show_load_menu）
"""

from __future__ import annotations

import os.path

from PyQt5.QtCore import Qt, QItemSelectionModel, QRect, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPixmap, QStandardItem, QStandardItemModel
from PyQt5.QtWidgets import QHeaderView, QStyledItemDelegate, QStyleOptionViewItem, QTreeView

from core.panel_metrics import PROJECT_METRICS, format_metric, metric_spec, sorted_ids
from ui.widgets import _load_svg_icon

_ITEM_INDENT = 14   # ui/right_panel.py の _ITEM_INDENT と同じ値（子行の字下げ、§1.5）

_ROLE_KIND = Qt.UserRole + 1       # "source" / "tree" / _KIND_FOLDER
_ROLE_IDENT = Qt.UserRole + 2      # source_id / tree_id（フォルダ項目には無い）
_ROLE_LOADED = Qt.UserRole + 3     # bool（フォルダ項目には無い）
_ROLE_OLD_NAME = Qt.UserRole + 4   # 改名前の表示名（空入力を元に戻すため）

_KIND_FOLDER = "folder"

_FOLDER_BG = QColor("#333")
_FOLDER_FG = QColor("#ccc")
_COUNT_FG = QColor("#888")
_ITEM_FG = QColor("#ccc")

_QSS = """
QTreeView { background-color: #1e1e1e; border: none; outline: none; }
QTreeView::item { padding: 1px 0; }
/* 列ヘッダーの背景は Source/Tree のフォルダ行と同じグレー（_FOLDER_BG = #333）にする。
   列間の区切りは border-right（最後の列だけは右端に線が残らないよう外す）。 */
QHeaderView::section { background-color: #333; color: #ccc; border: none;
                        border-right: 1px solid #444;
                        border-bottom: 1px solid #444; padding: 2px 4px; }
QHeaderView::section:last, QHeaderView::section:only-one { border-right: none; }
"""


class _FolderArrowDelegate(QStyledItemDelegate):
    """フォルダ行だけ、三角（▾/▸）を左端の_ITEM_INDENT幅ガターに描いてから
    super().paint()する。ガターぶんの背景も_FOLDER_BGで塗る（setRootIsDecorated(False)
    の理由と同じく、ネイティブの余白が_FOLDER_BGの外に出ないようにするため、§1.5）。"""

    def paint(self, painter, option, index):
        if index.data(_ROLE_KIND) != _KIND_FOLDER or index.column() != 0:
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


class ProjectTreeView(QTreeView):
    """プロジェクトパネルの Source / Tree を1つの QTreeView で描く。"""

    sig_source_load_requested = pyqtSignal(int, bool)
    sig_tree_load_requested = pyqtSignal(int, bool)
    sig_adjacent_load_requested = pyqtSignal(str, int)
    sig_tree_renamed = pyqtSignal(int, str)
    sig_tree_unassign_requested = pyqtSignal(int)
    sig_context_menu_requested = pyqtSignal(object, object, bool, int, bool)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._source_args: tuple | None = None   # (names, metrics, loaded)
        self._tree_args: tuple | None = None      # (names, metrics, loaded)
        self._metric_key: str = PROJECT_METRICS[0].key   # 既定 Prog.（METRIC_PROG）
        self._sort_field: str = "name"     # "name" / "metric"
        self._sort_ascending: bool = True
        self._source_expanded: bool = True
        self._tree_expanded: bool = True
        self._building = False

        self._source_name_items: dict[int, QStandardItem] = {}
        self._tree_name_items: dict[int, QStandardItem] = {}
        self._source_folder_item: QStandardItem | None = None
        self._tree_folder_item: QStandardItem | None = None

        self._dot_loaded = self._make_dot_icon("#4caf50")
        self._dot_unloaded = self._make_dot_icon("#555")
        self._source_icon = _load_svg_icon("ti-cloud.svg", QColor("#ccc"), size=14)
        self._tree_icon = _load_svg_icon("ti-tree.svg", QColor("#ccc"), size=14)

        model = QStandardItemModel(self)
        model.setColumnCount(2)   # ヘッダーの列モード設定より前に列を確保しておく必要がある
        # （0列のままsetSectionResizeMode(0, ...)を呼ぶとQHeaderViewが範囲外アクセスで落ちる）
        model.itemChanged.connect(self._on_item_changed)
        self.setModel(model)

        self.setUniformRowHeights(True)        # 行高を一定にして描画を軽くする（§3.3）
        self.setRootIsDecorated(False)         # 三角はdelegateが左端ガターに描く（§1.5）
        self.setIndentation(_ITEM_INDENT)      # 子行の字下げは現行と同じ14px
        self.setSelectionMode(QTreeView.SingleSelection)
        self.setSelectionBehavior(QTreeView.SelectRows)
        self.setEditTriggers(QTreeView.DoubleClicked)   # 個体の名前セルだけ編集可
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setItemDelegate(_FolderArrowDelegate(self))
        self.setExpandsOnDoubleClick(False)    # フォルダはシングルクリックで開閉する

        header = self.header()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Interactive)   # ResizeToContentsは§4.7の5で禁止
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setStretchLastSection(False)
        header.sectionClicked.connect(self._on_header_clicked)

        self.clicked.connect(self._on_row_clicked)
        self.expanded.connect(self._on_expanded)
        self.collapsed.connect(self._on_collapsed)
        self.customContextMenuRequested.connect(self._on_context_menu)

        self.setStyleSheet(_QSS)

        # 起動直後（まだset_sources/set_treesが来ていない状態）でも、列ヘッダーと
        # 件数0のSource/Treeフォルダ行を出しておく。_source_args/_tree_argsがNoneでも
        # refresh()は空の辞書にフォールバックするので、プロジェクトを閉じた直後
        # （main.py: _close_current_project）とまったく同じ見た目になる
        self.refresh()

    @staticmethod
    def _make_dot_icon(color: str) -> QIcon:
        """ロード状態ドットのQIcon（10x10、塗りつぶし円）。"""
        pm = QPixmap(10, 10)
        pm.fill(Qt.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawEllipse(0, 0, 10, 10)
        painter.end()
        return QIcon(pm)

    # ──────────────────────────────────────
    # 公開API
    # ──────────────────────────────────────

    def set_sources(self, source_names: dict[int, str],
                     metrics: dict[int, dict[str, float | int | None]],
                     source_loaded: dict[int, bool]):
        self._source_args = (source_names, metrics, source_loaded)
        self.refresh()

    def set_trees(self, tree_names: dict[int, str],
                   metrics: dict[int, dict[str, float | int | None]],
                   tree_loaded: dict[int, bool]):
        self._tree_args = (tree_names, metrics, tree_loaded)
        self.refresh()

    def set_metric_key(self, key: str):
        self._metric_key = key
        self.refresh()

    @property
    def metric_key(self) -> str:
        return self._metric_key

    def selected(self) -> tuple[str, int] | None:
        """選択中の行を (kind, ident) で返す。フォルダ行や無選択ならNone。"""
        index = self.currentIndex()
        if not index.isValid():
            return None
        item = self.model().itemFromIndex(index.siblingAtColumn(0))
        if item is None:
            return None
        kind = item.data(_ROLE_KIND)
        if kind not in ("source", "tree"):
            return None
        return (kind, item.data(_ROLE_IDENT))

    def edit_tree_name(self, tree_id: int):
        """指定した個体の名前セルの編集を開始する（右クリックメニューの「名前を変更」用）。"""
        item = self._tree_name_items.get(tree_id)
        if item is None:
            return
        index = item.index()
        self.setCurrentIndex(index)
        self.edit(index)

    def refresh(self):
        """モデルを作り直す。展開状態・選択中の行・スクロール位置を保つ（§4.7の6・7）。"""
        self._building = True
        try:
            model = self.model()
            scroll_val = self.verticalScrollBar().value()
            sel = self.selected()

            model.clear()
            spec = metric_spec(PROJECT_METRICS, self._metric_key)
            model.setHorizontalHeaderLabels(["Name", spec.label])
            # model.clear()は列も消すので、列のリサイズモードもデフォルト（Interactive）に
            # 戻ってしまう。列を作り直した直後に必ず再設定する
            header = self.header()
            header.setSectionResizeMode(0, QHeaderView.Stretch)
            header.setSectionResizeMode(1, QHeaderView.Interactive)

            self._source_name_items = {}
            self._tree_name_items = {}
            root = model.invisibleRootItem()

            src_names, src_metrics, src_loaded = self._source_args or ({}, {}, {})
            tree_names, tree_metrics, tree_loaded = self._tree_args or ({}, {}, {})
            # Path(name).stemと同じ結果を、2202件規模でも軽いos.path.splitextで求める
            # （§3.3の計測で2202行の描画時間の1/4近くをPathオブジェクト構築が占めていた）
            src_display = {sid: os.path.splitext(name)[0] for sid, name in src_names.items()}

            # フォルダ項目はモデルに挿す前に子を全部appendRowする（§4.7の1）
            src_folder, src_count = self._build_folder(
                "source", "Source", self._source_icon,
                src_display, src_metrics, src_loaded, self._source_name_items)
            tree_folder, tree_count = self._build_folder(
                "tree", "Tree", self._tree_icon,
                tree_names, tree_metrics, tree_loaded, self._tree_name_items)
            root.appendRow([src_folder, src_count])
            root.appendRow([tree_folder, tree_count])

            self._source_folder_item = src_folder
            self._tree_folder_item = tree_folder
            self.setExpanded(src_folder.index(), self._source_expanded)
            self.setExpanded(tree_folder.index(), self._tree_expanded)

            self.header().setSortIndicator(
                0 if self._sort_field == "name" else 1,
                Qt.AscendingOrder if self._sort_ascending else Qt.DescendingOrder)

            self._restore_selection(sel)
            self.resizeColumnToContents(1)   # モデルを作り終えてから1回だけ（§4.7の5）

            self.updateGeometries()           # setValueの前にレイアウトを確定させる（§4.7の7）
            self.verticalScrollBar().setValue(scroll_val)
        finally:
            self._building = False

    # ──────────────────────────────────────
    # 内部処理
    # ──────────────────────────────────────

    def _build_folder(self, kind: str, label: str, icon: QIcon,
                       display_names: dict[int, str],
                       metrics: dict[int, dict[str, float | int | None]],
                       loaded_map: dict[int, bool],
                       name_items_out: dict[int, QStandardItem],
                       ) -> tuple[QStandardItem, QStandardItem]:
        """1フォルダ分（Source or Tree）のQStandardItemツリーを組み、
        (folder_item, count_item) を返す。まだどのモデルにも挿していない。"""
        folder_item = QStandardItem()
        folder_item.setFlags(Qt.ItemIsEnabled)      # 選択・編集不可（フォルダ行はクリックで開閉のみ）
        folder_item.setData(_KIND_FOLDER, _ROLE_KIND)
        folder_item.setBackground(_FOLDER_BG)
        folder_item.setForeground(_FOLDER_FG)
        font = folder_item.font()
        font.setBold(True)
        folder_item.setFont(font)
        folder_item.setIcon(icon)
        folder_item.setText(label)

        count_item = QStandardItem(str(len(display_names)))
        count_item.setFlags(Qt.ItemIsEnabled)
        count_item.setBackground(_FOLDER_BG)
        count_item.setForeground(_COUNT_FG)
        count_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

        ordered_ids = sorted_ids(display_names, metrics, self._metric_key,
                                  self._sort_field, self._sort_ascending)
        for ident in ordered_ids:
            display_name = display_names[ident]
            loaded = loaded_map.get(ident, False)

            name_item = QStandardItem(display_name)
            name_item.setData(kind, _ROLE_KIND)
            name_item.setData(ident, _ROLE_IDENT)
            name_item.setData(loaded, _ROLE_LOADED)
            name_item.setData(display_name, _ROLE_OLD_NAME)
            name_item.setToolTip(display_name)
            name_item.setIcon(self._dot_loaded if loaded else self._dot_unloaded)
            name_item.setEditable(kind == "tree")   # Sourceはダブルクリックしても編集できない
            name_item.setForeground(_ITEM_FG)

            metric_item = QStandardItem(format_metric(
                self._metric_key, metrics.get(ident, {}).get(self._metric_key)))
            metric_item.setEditable(False)
            metric_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            metric_item.setForeground(_ITEM_FG)

            folder_item.appendRow([name_item, metric_item])
            name_items_out[ident] = name_item

        return folder_item, count_item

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

    def _on_row_clicked(self, index):
        """フォルダ行はどこをクリックしても開閉する（`setExpandsOnDoubleClick(False)`なので
        ダブルクリックは個体の改名だけに効く、§4.7の8）。"""
        item = self.model().itemFromIndex(index.siblingAtColumn(0))
        if item is None or item.data(_ROLE_KIND) != _KIND_FOLDER:
            return
        self.setExpanded(index, not self.isExpanded(index))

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
        field = "name" if col == 0 else "metric"
        if self._sort_field == field:
            self._sort_ascending = not self._sort_ascending
        else:
            self._sort_field = field
            self._sort_ascending = True
        self.refresh()

    def _on_context_menu(self, pos):
        """行の右クリック。その行を選択状態にしてから`sig_context_menu_requested`を出す
        （§1.3。メニュー自体の組み立てはRightPanel._show_load_menuに任せる）。"""
        index = self.indexAt(pos)
        if not index.isValid():
            return
        name_index = index.siblingAtColumn(0)
        item = self.model().itemFromIndex(name_index)
        if item is None or item.data(_ROLE_KIND) == _KIND_FOLDER:
            return
        self.setCurrentIndex(name_index)
        self.selectionModel().select(
            name_index, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
        is_source = item.data(_ROLE_KIND) == "source"
        ident = item.data(_ROLE_IDENT)
        loaded = item.data(_ROLE_LOADED)
        self.sig_context_menu_requested.emit(self.viewport(), pos, is_source, ident, loaded)

    def _on_item_changed(self, item: QStandardItem):
        """個体名セルの編集確定。モデルを作り直している最中（`_building`）は無視する
        （§4.7の3。忘れると作り直しのたびに全個体ぶんのsig_tree_renamedが飛ぶ）。"""
        if self._building:
            return
        if item.column() != 0 or item.data(_ROLE_KIND) != "tree":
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
        # イベントループに戻してから出す（§4.7の4。呼び出し側がここでパネルを作り直すため）
        QTimer.singleShot(0, lambda tid=tree_id, name=new_name: self.sig_tree_renamed.emit(tid, name))
