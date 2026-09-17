"""
export_dialog.py
=================
点群出力時に出力対象（上：Source、下：Tree）を選択するダイアログ。

`QSplitter`（縦）で上下2ペインに分け、各ペイン＝動かない見出しバー＋独立した
`QListView`にする（docs/export_select_header_plan_v02.md）。見出しバーは
`QListView`の**外**にある普通のレイアウト内ウィジェットなので、「スクロールに
追従させる」「クリップする」「ホイールを転送する」コードが1行も要らない——
これはv01（`QScrollArea`1本＋浮かせた見出し、docs/export_select_header_plan.md）で
見出しが黒く描かれた不具合を直すのではなく、見出しを浮かせる設計そのものを
やめたことによる（同v02 §2）。

このファイルは`QSplitter`の組み立てと初期配分、結果読みだけの薄い層。ペインの
中身（見出し・一覧・チェック状態）は`ui/select_pane.py: _GroupPane`が持つ。

一括選択は`[全選択]`/`[全解除]`ボタンではなく、各ペインの見出しバー左端の
チェックボックスで行う。押すと「そのグループの行が全部チェック済みなら
全解除、そうでなければ全選択」の2択になり、Source/Treeそれぞれ独立に効く。

関数一覧：
──────────────────────────────────────
_format_selection_count                   ：　[モジュール関数] 下部の選択件数ラベルの文字列を
                                             組み立てる純関数（`QApplication`不要）
ExportSelectionDialog.showEvent           ：　レイアウトが決まってから各ペインの見出しの
                                             左端を実測で合わせ、上下の初期配分を決める
                                             （`showEvent`は複数回来るので1回だけ、§5の5）
ExportSelectionDialog._on_splitter_moved  ：　ユーザーが動かした分割位置をセッション内だけ覚える
ExportSelectionDialog._update_count_label ：　各ペインの`checkedCountChanged`から呼ばれ、
                                             下部の選択件数ラベルを引き直す
ExportSelectionDialog.selected_source_ids ：　チェックされているソースidの一覧を返す
ExportSelectionDialog.selected_tree_ids   ：　チェックされている個体idの一覧を返す
ExportSelectionDialog.get_selected_ids    ：　ダイアログを表示し、選択結果を返す（キャンセル時None）
"""

from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QDialog, QDialogButtonBox, QLabel, QSplitter, QVBoxLayout

from ui.select_pane import GroupSpec, _GroupPane, _split_sizes

_COUNT_LABELS = {"source": "Source", "tree": "Tree"}


def _format_selection_count(pane_counts: list[tuple[str, int, int]]) -> str:
    """下部に出す選択件数の文字列を組み立てる（`QApplication`不要）。

    `pane_counts` は `(見出しラベル, チェック済み件数, 全件数)` のリストを
    表示順（Source→Tree）のまま渡す。片方のグループしか無ければその1つだけになり、
    空リストなら空文字列（`ExportSelectionDialog`は両方空のダイアログを作らないので
    実際には起こらないが、関数そのものは空でも壊れない）。
    """
    return "   ".join(f"{label}: {checked}/{total}" for label, checked, total in pane_counts)


# `main.py`の全体QSS（`QWidget { background-color: #1e1e1e; }`）がダイアログにも
# 降りてくるので、QListViewの背景は明示する（`ui/loaded_tree.py`/`ui/project_tree.py`と同じ）。
# ハンドルの色を付けないと、暗い背景では境界が見えず「動かせる」ことに気づけない。
_QSS = """
QListView { background-color: #1e1e1e; border: none; outline: none; }
QListView::item { padding: 1px 0; }
QSplitter::handle:vertical { background-color: #444; height: 5px; }
QSplitter::handle:vertical:hover { background-color: #4a9eff; }
"""


class ExportSelectionDialog(QDialog):

    _split_sizes_memo: list[int] | None = None   # 分割位置。セッション内だけ覚える、永続化しない

    def __init__(self, parent, source_names: dict[int, str], source_colors: dict[int, list[float]],
                 tree_names: dict[int, str], tree_colors: dict[int, list[float]]):
        super().__init__(parent)
        self.setWindowTitle("出力する点群を選択")
        self.setStyleSheet(_QSS)
        self._laid_out = False

        specs = []
        if source_names:
            specs.append(GroupSpec("source",
                                   f"Source ({len(source_names)}, unclassified only)",
                                   source_names, source_colors))
        if tree_names:
            specs.append(GroupSpec("tree", f"Tree ({len(tree_names)})", tree_names, tree_colors))

        self._panes: dict[str, _GroupPane] = {}
        self._splitter = QSplitter(Qt.Vertical)
        self._splitter.setChildrenCollapsible(False)   # 完全に消えるのは行き過ぎ（§5の2）
        self._splitter.setHandleWidth(5)
        for spec in specs:
            pane = _GroupPane(spec, self)
            self._panes[spec.key] = pane
            self._splitter.addWidget(pane)
            pane.checkedCountChanged.connect(self._update_count_label)
        # `showEvent`の中でconnectすると表示のたびに多重接続になるので、ここで1回だけ（§5の6）
        self._splitter.splitterMoved.connect(self._on_splitter_moved)

        layout = QVBoxLayout(self)
        layout.addWidget(self._splitter, 1)

        self._count_label = QLabel()
        layout.addWidget(self._count_label)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.resize(300, 500)
        self._update_count_label()   # 開いた直後（既定は全チェック）の件数を出す

    def _on_splitter_moved(self, *_args):
        ExportSelectionDialog._split_sizes_memo = self._splitter.sizes()

    def _update_count_label(self, *_args):
        """各ペインの`checkedCountChanged`から呼ばれ、下部の選択件数ラベルを引き直す。
        存在するペインだけ（Source/Treeどちらかしか無いプロジェクトもあるため）を
        表示順のまま`_format_selection_count`に渡す。"""
        pane_counts = [(_COUNT_LABELS[key], *self._panes[key].counts())
                       for key in ("source", "tree") if key in self._panes]
        self._count_label.setText(_format_selection_count(pane_counts))

    def showEvent(self, event):
        """`__init__`の時点ではスプリッタの高さも行の高さもまだ0のまま測れないので、
        レイアウトが決まる`showEvent`でやる（§5の12）。最小化からの復帰などで
        `showEvent`は複数回来るため、`_laid_out`フラグで1回だけにする（§5の5）——
        毎回やり直すとユーザーが動かした配分が戻ってしまう。"""
        super().showEvent(event)
        if self._laid_out:
            return
        self._laid_out = True
        for pane in self._panes.values():
            pane.align_header()
        memo = ExportSelectionDialog._split_sizes_memo
        if memo and len(memo) == self._splitter.count():
            self._splitter.setSizes(memo)
        else:
            panes = list(self._panes.values())
            self._splitter.setSizes(_split_sizes([p.ideal_height() for p in panes],
                                                 [p.floor_height() for p in panes],
                                                 self._splitter.height()))

    def selected_source_ids(self) -> list[int]:
        pane = self._panes.get("source")
        return pane.checked_ids() if pane else []

    def selected_tree_ids(self) -> list[int]:
        pane = self._panes.get("tree")
        return pane.checked_ids() if pane else []

    @staticmethod
    def get_selected_ids(parent, source_names: dict[int, str], source_colors: dict[int, list[float]],
                          tree_names: dict[int, str], tree_colors: dict[int, list[float]],
                          ) -> tuple[list[int], list[int]] | None:
        dialog = ExportSelectionDialog(parent, source_names, source_colors, tree_names, tree_colors)
        if dialog.exec_() == QDialog.Accepted:
            return dialog.selected_source_ids(), dialog.selected_tree_ids()
        return None
