"""
select_pane.py
===============
`ui/export_dialog.py: ExportSelectionDialog` の Source / Tree 各ペイン
（見出しバー＋一括チェック＋独立スクロールする一覧）を切り出したもの
（docs/export_select_header_plan_v02.md）。

v01（`docs/export_select_header_plan.md`）は `QScrollArea` 1本の viewport に
見出しウィジェットを浮かせ、スクロールのたびに `setGeometry` で追従させていたが、
見出しが真っ黒に描かれる不具合が出た。原因候補は4つあり得るが、**全部「見出しを
viewport の子として浮かせたこと」に由来する**（同v02 §2.1）。ここでは見出しを
普通のレイアウトの中の普通のウィジェットとして置く——`QListView` の**外**に
置くので、スクロール追従・クリッピング・ホイール転送・状態同期はどれも
レイアウトの帰結になり、書くコードが無い（同v02 §2.2）。

クラス・関数一覧：
──────────────────────────────────────
GroupSpec        ：　1ペインぶんの入力（key / title / names / colors）をまとめたdataclass
_split_sizes     ：　[モジュール関数] `QSplitter.setSizes` に渡す初期の高さを決める純関数
                    （`QApplication`不要、tests/test_export_group_check.pyで検証）
_GroupPane       ：　見出しバー（`QWidget`）＋`QListView`＋`QStandardItemModel`の1ペイン

[_GroupPaneの公開API]
_GroupPane.align_header   ：　見出しのチェックボックスの左端を、行のチェックボックスの
                             実測位置に合わせる（レイアウトが決まってから、showEventで呼ぶ）
_GroupPane.ideal_height   ：　全行が入りきる高さ（見出し＋全行ぶん）
_GroupPane.floor_height   ：　最低限見せたい高さ（見出し＋3行ぶん）
_GroupPane.checked_ids    ：　チェックされている行のidentのリストを返す
_GroupPane.counts         ：　(チェック済み件数, 全件数)。ExportSelectionDialog下部の
                             選択件数表示が使う
_GroupPane.checkedCountChanged：　[シグナル] チェック状態が変わるたびに発火（行の個別
                             トグル・見出しの一括トグルの両方から、`_sync_header`経由で）

[_GroupPaneの内部処理]
_GroupPane._swatch_icon      ：　色見本のQIcon（色ごとにキャッシュ、
                                ui/loaded_tree.py: _swatch_icon と同じ手）
_GroupPane._on_item_changed  ：　行のチェックが変わったら見出しの3状態を引き直す
_GroupPane._sync_header      ：　見出しの3状態を、行の実態（モデルのCheckStateRole）から引き直す
_GroupPane._on_header_clicked：　見出しのチェック押下時の一括選択/解除（全部チェック済みなら
                                全解除、そうでなければ全選択。3状態への巡回はしない）。
                                `_syncing`は`dataChanged`の`emit`が終わるまで維持する
                                （`QStandardItemModel`が範囲`dataChanged`を行数ぶんの
                                `itemChanged`に展開し直すため。
                                docs/export_select_all_speed_plan.md）

チェック状態の置き場所は**モデルの `CheckStateRole` ただ1つ**（v01の
`_source_checkboxes`/`_tree_checkboxes`/`_group_checkboxes`という3つの辞書は無い）。
行あたり `QStandardItem` 1個（チェック・アイコン・テキストを1個に載せる）で、
個体1000件でもウィジェットを1つも作らない（`ui/loaded_tree.py` と同じ理由＝速度）。
"""

from __future__ import annotations

from dataclasses import dataclass

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPixmap, QStandardItem, QStandardItemModel
from PyQt5.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QListView, QSizePolicy, QStyle,
    QStyleOptionViewItem, QVBoxLayout, QWidget,
)

from ui.widgets import _group_check_state

_HEADER_BG = "#333"      # ui/loaded_tree.py: _FOLDER_BG と同色
_HEADER_FG = "#ccc"

_ROLE_IDENT = Qt.UserRole + 1


@dataclass
class GroupSpec:
    """1ペインぶんの入力。"""
    key: str
    title: str
    names: dict[int, str]
    colors: dict[int, list[float]]


def _split_sizes(ideals: list[int], floors: list[int], total: int) -> list[int]:
    """`QSplitter.setSizes` に渡す初期の高さを決める（`QApplication` 不要）。

    `ideals` : そのペインの中身が全部入りきる高さ（見出し＋全行）
    `floors` : そのペインに最低限渡したい高さ（見出し＋3行）
    `total`  : スプリッタの高さ

    規則：
      * 全部入りきるなら**必要なだけ**渡し、余りは `ideals` が最大のペインへ。
        ソースが3件・個体が500件のとき、件数比で機械的に割ると
        ソース側が1行しか見えないという残念な初期状態になるのを避ける
      * 入りきらないなら `ideals` の比で割り、`floors` を下回らせない
        （`QSplitter` 側で総和が合わなければ Qt が調整する）
    """
    if not ideals:
        return []
    if sum(ideals) <= total:
        sizes = list(ideals)
        sizes[ideals.index(max(ideals))] += total - sum(ideals)
        return sizes
    s = sum(ideals) or 1
    return [max(total * v // s, f) for v, f in zip(ideals, floors)]


class _GroupPane(QWidget):
    """見出しバー（動かない）＋`QListView`（ここだけスクロールする）の1ペイン。"""

    checkedCountChanged = pyqtSignal()   # チェック状態が変わるたびに発火（_sync_header経由）

    def __init__(self, spec: GroupSpec, parent=None):
        super().__init__(parent)
        self._swatch_icon_cache: dict[tuple[int, int, int], QIcon] = {}
        self._syncing = False   # _on_header_clickedの一括setCheckState中はitemChangedを無視する

        self._check = QCheckBox()
        self._check.setTristate(True)      # ■（一部選択）を出すため
        self._check.setToolTip("このグループをまとめて選択 / 解除")
        # `clicked` は人の操作（マウス・Space）のときだけ出る。`_sync_header`の`setCheckState`
        # では出ないので、そこから戻ってくる再入は起きない
        self._check.clicked.connect(self._on_header_clicked)

        label = QLabel(spec.title)
        label.setStyleSheet(f"font-weight: bold; color: {_HEADER_FG};")

        self._header = QWidget()
        self._header.setStyleSheet(f"background-color: {_HEADER_BG};")
        h = QHBoxLayout(self._header)
        h.setContentsMargins(6, 4, 6, 4)   # 左は align_header() が実測値に差し替える
        h.setSpacing(4)
        h.addWidget(self._check)
        h.addWidget(label)
        h.addStretch()
        self._header.setFixedHeight(self._header.sizeHint().height())

        model = QStandardItemModel(self)
        for ident, name in spec.names.items():
            it = QStandardItem(name)
            it.setEditable(False)
            it.setCheckable(True)
            it.setCheckState(Qt.Checked)                       # 既定は全部チェック（v01と同じ）
            it.setIcon(self._swatch_icon(spec.colors[ident]))
            it.setData(ident, _ROLE_IDENT)
            model.appendRow(it)
        model.itemChanged.connect(self._on_item_changed)

        self._view = QListView()
        self._view.setModel(model)
        self._view.setUniformItemSizes(True)                   # 行数が多いときの描画コスト
        self._view.setIconSize(QSize(12, 12))
        self._view.setTextElideMode(Qt.ElideRight)
        self._view.setSelectionMode(QListView.NoSelection)
        self._view.setEditTriggers(QListView.NoEditTriggers)
        self._view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setVerticalScrollMode(QListView.ScrollPerPixel)
        # 縦をIgnoredにして、一覧が「最低1行ぶん」を主張しないようにする。これが無いと、
        # ペインを見出しの高さまで畳んだとき一覧が見出しに重なる
        # （実測：見出し(0,0,278,29)に対し一覧(0,15,278,14)、docs/export_select_header_plan_v02.md §5の1）
        self._view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self._view.setMinimumHeight(0)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._header)
        lay.addWidget(self._view, 1)
        # `setChildrenCollapsible(False)`とセットで、見出しバーだけ残してペインを畳める
        # （後者だけだとQtがハンドルを端まで持っていったときにペインごと消える、同§5の2）
        self.setMinimumHeight(self._header.height())

        self._sync_header()   # 行が全部そろってから見出しの3状態を決める

    def _swatch_icon(self, color: list[float]) -> QIcon:
        """色見本のQIcon。色ごとにキャッシュする（`ui/loaded_tree.py: _swatch_icon` と同じ）。"""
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

    def _on_item_changed(self, _item):
        """行のチェックが変わったら見出しの3状態を引き直す。"""
        if self._syncing:
            return
        self._sync_header()

    def _sync_header(self):
        """見出しの3状態を行の実態から引き直す。行の個別トグル（`_on_item_changed`）と
        見出しの一括トグル（`_on_header_clicked`）の両方から呼ばれる唯一の集約点なので、
        「チェック状態が変わった」の通知（`checkedCountChanged`）もここでまとめて出す。"""
        model = self._view.model()
        flags = [model.item(r).checkState() == Qt.Checked for r in range(model.rowCount())]
        self._check.setCheckState(_group_check_state(flags))
        self.checkedCountChanged.emit()

    def _on_header_clicked(self, _checked=False):
        """全部チェック済みなら全解除、そうでなければ全選択（3状態への巡回はしない）。

        `blockSignals`はループ中の行ごとの通知を止めるため、`_syncing`は
        そのあとの`dataChanged`を`_on_item_changed`に拾わせないため——
        **止めたい時間の長さが違うので、戻す場所も分ける**
        （docs/export_select_all_speed_plan.md §3.2）。

        `QStandardItemModel`は範囲`dataChanged`を**行数ぶんの`itemChanged`に
        展開し直す**（同 §2.3）。`_syncing`を`emit`の前に下ろすと、そのn本が
        すべて`_sync_header()`（`O(n)`）を呼んでしまい、一括選択が`O(n²)`になる
        （個体1000件で約2秒、5000件で約52秒フリーズしていた、同 §3.5）。

        どちらも`finally`で必ず戻す——モデルの信号が止まったままだと画面が
        更新されなくなり、`_syncing`が立ったままだと見出しと件数ラベルが
        固まる。どちらも落ちも例外も出ない「静かな死に方」をする（同 §4.2）。
        """
        model = self._view.model()
        n = model.rowCount()
        if n == 0:
            return
        target = Qt.Unchecked if all(model.item(r).checkState() == Qt.Checked
                                     for r in range(n)) else Qt.Checked
        self._syncing = True
        try:
            model.blockSignals(True)
            try:
                for r in range(n):
                    model.item(r).setCheckState(target)
            finally:
                model.blockSignals(False)
            model.dataChanged.emit(model.index(0, 0), model.index(n - 1, 0),
                                   [Qt.CheckStateRole])
        finally:
            self._syncing = False
        self._sync_header()

    def align_header(self):
        """見出しのチェックボックスの左端を、一覧の行のチェックボックスに合わせる。
        行のインジケータ位置はスタイル依存（Fusionでは3px）なので**実測する**。
        ダイアログの`showEvent`から呼ぶこと（レイアウトが決まってからでないと測れない）。"""
        model = self._view.model()
        if model.rowCount() == 0:
            return
        opt = QStyleOptionViewItem()
        opt.initFrom(self._view)
        opt.rect = self._view.visualRect(model.index(0, 0))
        opt.features = QStyleOptionViewItem.HasCheckIndicator
        x = self._view.style().subElementRect(
            QStyle.SE_ItemViewItemCheckIndicator, opt, self._view).left()
        lay = self._header.layout()
        m = lay.contentsMargins()
        lay.setContentsMargins(max(x, 0), m.top(), m.right(), m.bottom())

    def ideal_height(self) -> int:
        """このペインの中身が全部入りきる高さ（見出し＋全行）。呼び出し元が
        `_GroupPane`を空のグループでは作らないので、行は必ず1件以上ある。"""
        model = self._view.model()
        return self._header.height() + self._view.sizeHintForRow(0) * model.rowCount()

    def floor_height(self) -> int:
        """このペインに最低限渡したい高さ（見出し＋最大3行）。"""
        model = self._view.model()
        return self._header.height() + self._view.sizeHintForRow(0) * min(3, model.rowCount())

    def checked_ids(self) -> list[int]:
        model = self._view.model()
        return [model.item(r).data(_ROLE_IDENT) for r in range(model.rowCount())
                if model.item(r).checkState() == Qt.Checked]

    def counts(self) -> tuple[int, int]:
        """(チェック済み件数, 全件数)。ダイアログ下部の選択件数表示が使う。"""
        return len(self.checked_ids()), self._view.model().rowCount()
