"""
adjacent_load_dialog.py
========================
プロジェクトパネルの行の右クリック「隣接ソース・個体もロード...」から開く、
起点の周辺（XY水平距離）にあるソース・個体をまとめてロードするためのダイアログ
（docs/adjacent_load_plan.md §3.2）。

`ui/export_dialog.py` と同じ作り（QDialog + QScrollArea + QCheckBoxの行、staticな
取得メソッドで結果を返す）にそろえる。隣接判定そのものは core/adjacency.py の
純関数（find_adjacent）が行い、このダイアログはその結果を表示してチェック状態を
返すだけである（実点群は読まない）。

サーチを押すまで一覧は空でApplyは無効。検知距離を変えたら一覧を捨ててApplyを
無効に戻す（古い距離の結果を新しい距離の結果だと誤認してApplyする事故を防ぐ、
計画§3.2）。サーチはbbox比較だけなので同期・即時に行い、`_show_busy`は使わない。

一括選択は `[全選択]` / `[全解除]` ボタンではなく、`Source (n)` / `Tree (n)` という
グループ見出しの**左端のチェックボックス**で行う（docs/adjacent_select_header_plan.md）。
押すと「そのグループの操作できる行（ロード済みでない行）が全部チェック済みなら全解除、
そうでなければ全選択」の2択になり、Source/Treeそれぞれ独立に効く。見出しは3状態
（☑全部・■一部・☐なし）で行の実態に追従し、ロード済みの行は3状態の数にも一括操作にも
入らない。全部ロード済みのグループは見出し自体を無効化する。

関数一覧：
──────────────────────────────────────
_group_check_state                        ：　[モジュール関数] 操作できる行のチェック状態の
                                             並びから見出しの3状態を決める（QApplication不要）
_row_block_reason                         ：　[モジュール関数] 行を操作できない理由（ロード済み／
                                             残存0／None）を1か所で決める（QApplication不要、
                                             隣接スキップ計画§2.5, §3.2）
AdjacentLoadDialog._on_search             ：　検知距離でfind_adjacentを実行し一覧を作り直す
AdjacentLoadDialog._on_distance_changed   ：　検知距離が変わったら一覧を捨ててApplyを無効に戻す
AdjacentLoadDialog._build_rows            ：　検索結果から一覧の行（チェックボックス）を組み立てる
AdjacentLoadDialog._make_group_header     ：　グループ見出し（一括選択チェックボックス付き）を作る
AdjacentLoadDialog._make_row              ：　1行分のウィジェット（チェック・色・名前・点数・距離）を作る
AdjacentLoadDialog._checkboxes_of         ：　グループ名から行のチェックボックス辞書を引く
AdjacentLoadDialog._on_group_header_clicked：　見出しのチェックボックス押下時の一括選択/解除
AdjacentLoadDialog._on_row_toggled        ：　行のチェック変化後の後始末（メモリ見積もり＋見出し同期）
AdjacentLoadDialog._sync_group_headers    ：　見出しのチェックボックスを行の実態に合わせて同期する
AdjacentLoadDialog._update_memory_estimate：　選択中のソース・個体の追加メモリ見積もりを更新する
AdjacentLoadDialog.selected_source_ids    ：　チェックされているソースidの一覧を返す
AdjacentLoadDialog.selected_tree_ids      ：　チェックされている個体idの一覧を返す
AdjacentLoadDialog.get_selection          ：　ダイアログを表示し、(source_ids, tree_ids, distance)
                                             を返す（キャンセル時None）
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QWidget, QCheckBox,
    QDoubleSpinBox, QDialogButtonBox,
)

from core.adjacency import AdjacentItem, find_adjacent, source_remaining_points
from core.format_utils import format_point_count
from core.object_table import SOURCE_BYTES_PER_POINT, TREE_BYTES_PER_POINT
from core.tree_store import TreeStore
from ui.widgets import _ColorSwatch, _make_separator
from ui.right_panel import _section_label


# メモリ見積もりの係数は core/object_table.py へ移設した（docs/advance_table_plan.md §4.6。
# Advanceテーブルも同じ値を使うため、定義はcore/object_table.pyに1つだけ）。
_MEMORY_WARN_BYTES = 2 * 1024 ** 3  # 2 GBを超えたら赤字（ブロックはしない、計画§3.2）


def _group_check_state(flags: list[bool]) -> Qt.CheckState:
    """グループ見出しのチェックボックスの3状態を、そのグループの
    **操作できる行**のチェック状態の並びから決める
    （docs/adjacent_select_header_plan.md §4.2）。

    `flags` は「ロード済みでない＝チェックを変えられる行」のチェック状態だけを
    並べたもの。ロード済みの行は数に入れない（同§6）。空（全部ロード済み、または
    そのグループの行が無い）なら Unchecked を返し、呼び出し側でチェックボックスごと
    無効にする（同§3.6）。

    `QApplication` を立てずに呼べるので tests/ で検証できる
    （tests/test_action_delegate.py と同じ立ち位置）。
    """
    if not flags:
        return Qt.Unchecked
    if all(flags):
        return Qt.Checked
    if any(flags):
        return Qt.PartiallyChecked
    return Qt.Unchecked


def _row_block_reason(loaded: bool, remaining: int | None) -> str | None:
    """その行を操作できない理由。Noneなら操作できる（隣接スキップ計画§2.5）。

    `remaining` はソースの未分類点数、個体ならNone。`remaining == 0` と
    `remaining is None` は別物である（`if not remaining` と書くと個体の全行が止まる、
    同§8-2）。
    """
    if loaded:
        return "Loaded"
    if remaining == 0:
        return "Empty"
    return None


class AdjacentLoadDialog(QDialog):

    def __init__(self, parent, store: TreeStore, kind: str, ident: int, distance: float):
        super().__init__(parent)
        self.setWindowTitle("Load Neighbors")

        self._store = store
        self._kind = kind
        self._ident = ident
        self._result_distance = distance

        self._source_checkboxes: dict[int, QCheckBox] = {}
        self._tree_checkboxes: dict[int, QCheckBox] = {}
        self._group_checkboxes: dict[str, QCheckBox] = {}   # "source" / "tree" → 見出しの一括チェック
        self._suppress_row_sync = False                      # 見出しからの一括操作中（§3.2）

        layout = QVBoxLayout(self)

        if kind == "source":
            origin_name = Path(store.meta.sources[ident].name).stem
            origin_kind_label = "Source"
        else:
            origin_name = store.meta.trees[ident].name
            origin_kind_label = "Tree"
        layout.addWidget(QLabel(f"Origin: {origin_name} ({origin_kind_label})"))

        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("Search distance"))
        self._distance_spin = QDoubleSpinBox()
        self._distance_spin.setRange(0.0, 1000.0)
        self._distance_spin.setDecimals(2)
        self._distance_spin.setSuffix(" m")
        self._distance_spin.setValue(distance)
        self._distance_spin.valueChanged.connect(self._on_distance_changed)
        search_row.addWidget(self._distance_spin)
        btn_search = QPushButton("Search")
        btn_search.clicked.connect(self._on_search)
        search_row.addWidget(btn_search)
        search_row.addStretch()
        layout.addLayout(search_row)
        layout.addWidget(_make_separator())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._list_container = QWidget()
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setSpacing(2)
        self._list_layout.setContentsMargins(2, 2, 2, 2)
        scroll.setWidget(self._list_container)
        layout.addWidget(scroll, stretch=1)

        self._memory_label = QLabel("")
        layout.addWidget(self._memory_label)

        self._buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._buttons.button(QDialogButtonBox.Ok).setText("Apply")
        self._buttons.button(QDialogButtonBox.Cancel).setText("Close")
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)

        self.resize(420, 520)
        self._set_apply_enabled(False)
        self._show_placeholder("Press Search.")

    # ──────────────────────────────────────

    def _set_apply_enabled(self, enabled: bool):
        self._buttons.button(QDialogButtonBox.Ok).setEnabled(enabled)

    def _clear_list(self):
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._source_checkboxes = {}
        self._tree_checkboxes = {}
        # 見出しのQCheckBoxは_section_labelコンテナの子として上のdeleteLaterで
        # 一緒に消える。ここで空に戻し忘れると、次の_sync_group_headersが削除済みの
        # C++オブジェクトを触ってRuntimeErrorになる（§3.3）
        self._group_checkboxes = {}

    def _show_placeholder(self, text: str):
        self._clear_list()
        self._list_layout.addWidget(QLabel(text))
        self._list_layout.addStretch()
        self._memory_label.setText("")

    def _on_distance_changed(self, _value: float):
        """検知距離が変わったら一覧を捨てApplyを無効に戻す（計画§3.2:
        古い距離で出た一覧を新しい距離の結果だと誤認してApplyする事故の防止）。"""
        self._set_apply_enabled(False)
        self._show_placeholder("Press Search.")

    def _on_search(self):
        """bbox比較だけなので同期・即時に実行する（`_show_busy`は使わない）。"""
        distance = self._distance_spin.value()
        self._result_distance = distance
        items = find_adjacent(self._store.meta, self._kind, self._ident, distance)
        if not items:
            self._show_placeholder("No adjacent sources or trees.")
            self._set_apply_enabled(False)
            return
        self._build_rows(items)
        self._set_apply_enabled(True)

    def _build_rows(self, items: list[AdjacentItem]):
        self._clear_list()
        sources = [it for it in items if it.kind == "source"]
        trees = [it for it in items if it.kind == "tree"]

        if sources:
            self._list_layout.addWidget(self._make_group_header("source", f"Source ({len(sources)})"))
            for it in sources:
                self._list_layout.addWidget(self._make_row(it))
        if trees:
            self._list_layout.addWidget(self._make_group_header("tree", f"Tree ({len(trees)})"))
            for it in trees:
                self._list_layout.addWidget(self._make_row(it))
        self._list_layout.addStretch()
        self._sync_group_headers()     # 行が全部そろってから見出しの3状態を決める（§4.4）
        self._update_memory_estimate()

    def _make_row(self, item: AdjacentItem) -> QWidget:
        """1行 = チェック・色見本・名前・点数・(ソースのみ)未分類% ・距離/状態。

        既にロード済みの行、および未分類点が1点も残っていないソースの行は
        チェックボックスを無効化+既定オフにし、距離欄の代わりに遮断理由を出す
        （追加ロードなので何もすることがない、計画§3.2、隣接スキップ計画§2.5, §3.2）。
        """
        store = self._store
        is_source = item.kind == "source"
        loaded = (store.is_source_loaded(item.ident) if is_source
                  else store.is_tree_loaded(item.ident))
        entry = store.meta.sources[item.ident] if is_source else store.meta.trees[item.ident]
        remaining = source_remaining_points(entry) if is_source else None
        blocked = _row_block_reason(loaded, remaining)

        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)

        checkbox = QCheckBox()
        checkbox.setEnabled(blocked is None)
        checkbox.setChecked(blocked is None)
        checkbox.toggled.connect(self._on_row_toggled)
        h.addWidget(checkbox)
        if is_source:
            self._source_checkboxes[item.ident] = checkbox
        else:
            self._tree_checkboxes[item.ident] = checkbox

        color = store.source_colors[item.ident] if is_source else store.tree_colors[item.ident]
        h.addWidget(_ColorSwatch(color))

        name = Path(entry.name).stem if is_source else entry.name
        h.addWidget(QLabel(name), 1)
        h.addWidget(QLabel(format_point_count(entry.n_points)))

        if is_source:
            pct = store.unclassified_percent().get(item.ident, 0.0)
            pct_text = "Done" if pct == 0 else f"{pct:.1f}%"
            h.addWidget(QLabel(pct_text))

        if blocked is not None:
            status_text = blocked
        elif item.reason == "origin":
            status_text = "Origin"
        elif item.reason == "parent":
            status_text = "Parent"
        else:
            status_text = f"{item.gap:.2f} m"
        h.addWidget(QLabel(status_text))

        return row

    def _make_group_header(self, kind: str, text: str) -> QWidget:
        """グループ見出し（`Source (3)` / `Tree (12)`）。左端に一括選択のチェックボックスを
        置く（§4.1）。`_section_label` の `leading` として渡すので、下の行のチェックボックスと
        左端がそろう（§3.4）。"""
        checkbox = QCheckBox()
        checkbox.setTristate(True)   # 一部選択を■で表す。巡回は_on_group_header_clickedが潰す（§3.1）
        checkbox.setToolTip("Select or clear this whole group")
        # `clicked`は人の操作のときだけ出る。プログラムの`setCheckState`では出ないので、
        # `_sync_group_headers`からここへ戻る再入は起きない（§3.1）
        checkbox.clicked.connect(lambda _checked=False, k=kind: self._on_group_header_clicked(k))
        self._group_checkboxes[kind] = checkbox
        return _section_label(text, leading=checkbox)

    def _checkboxes_of(self, kind: str) -> dict[int, QCheckBox]:
        """グループ名から行のチェックボックスの辞書を引く（`AdjacentItem.kind` と同じ文字列）。"""
        return self._source_checkboxes if kind == "source" else self._tree_checkboxes

    def _on_group_header_clicked(self, kind: str):
        """見出しのチェックボックスが押されたときの一括操作。

        「そのグループの**操作できる行**が全部チェック済みなら全解除、そうでなければ全選択」。
        ■（一部選択）からは全選択に倒す。Qt既定の3状態巡回は使わず、押されたあとの状態は
        最後の `_sync_group_headers` が必ず上書きする（§3.1）。
        ロード済み（無効）の行は触らない（旧 `_set_all_checked` から引き継ぐ配慮、§2.1）。
        """
        boxes = [cb for cb in self._checkboxes_of(kind).values() if cb.isEnabled()]
        if not boxes:
            self._sync_group_headers()   # 押せないはずの見出し（§3.6）。念のため状態を戻す
            return
        target = not all(cb.isChecked() for cb in boxes)

        self._suppress_row_sync = True   # ループ中は行ごとの集計を止める（§3.2）
        try:
            for cb in boxes:
                cb.setChecked(target)
        finally:
            self._suppress_row_sync = False

        self._update_memory_estimate()
        self._sync_group_headers()

    def _on_row_toggled(self, _checked: bool):
        """行のチェックが変わったときの後始末（メモリ見積もり＋見出しの3状態）。
        見出しからの一括操作中は抑止し、ループのあとに1回だけやり直す（§3.2）。"""
        if self._suppress_row_sync:
            return
        self._update_memory_estimate()
        self._sync_group_headers()

    def _sync_group_headers(self):
        """見出しのチェックボックスを、そのグループの行の実態に合わせる。

        `setCheckState` は `clicked` を出さないので、ここから `_on_group_header_clicked` へ
        戻ることはない（§3.1）。操作できる行が1つも無いグループ（全部ロード済み）は
        チェックボックス自体を無効にする（§3.6）。
        """
        for kind, header in self._group_checkboxes.items():
            flags = [cb.isChecked() for cb in self._checkboxes_of(kind).values() if cb.isEnabled()]
            header.setEnabled(bool(flags))
            header.setCheckState(_group_check_state(flags))

    def _update_memory_estimate(self, *_args):
        total_bytes = 0
        total_points = 0
        n_selected = 0
        for sid, checkbox in self._source_checkboxes.items():
            if not checkbox.isChecked():
                continue
            entry = self._store.meta.sources[sid]
            n_points = entry.n_points - entry.n_assigned
            total_bytes += n_points * SOURCE_BYTES_PER_POINT
            total_points += n_points
            n_selected += 1
        for tid, checkbox in self._tree_checkboxes.items():
            if not checkbox.isChecked():
                continue
            entry = self._store.meta.trees[tid]
            total_bytes += entry.n_points * TREE_BYTES_PER_POINT
            total_points += entry.n_points
            n_selected += 1

        mb = total_bytes / (1024 ** 2)
        self._memory_label.setText(
            f"{n_selected} selected / {format_point_count(total_points)} to add (~{mb:.0f} MB)"
        )
        self._memory_label.setStyleSheet("color: red;" if total_bytes > _MEMORY_WARN_BYTES else "")

    def selected_source_ids(self) -> list[int]:
        return [sid for sid, cb in self._source_checkboxes.items() if cb.isChecked()]

    def selected_tree_ids(self) -> list[int]:
        return [tid for tid, cb in self._tree_checkboxes.items() if cb.isChecked()]

    @staticmethod
    def get_selection(parent, store: TreeStore, kind: str, ident: int, distance: float
                       ) -> tuple[list[int], list[int], float] | None:
        dialog = AdjacentLoadDialog(parent, store, kind, ident, distance)
        if dialog.exec_() == QDialog.Accepted:
            return dialog.selected_source_ids(), dialog.selected_tree_ids(), dialog._result_distance
        return None
