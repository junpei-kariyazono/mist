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

関数一覧：
──────────────────────────────────────
AdjacentLoadDialog._on_search             ：　検知距離でfind_adjacentを実行し一覧を作り直す
AdjacentLoadDialog._on_distance_changed   ：　検知距離が変わったら一覧を捨ててApplyを無効に戻す
AdjacentLoadDialog._build_rows            ：　検索結果から一覧の行（チェックボックス）を組み立てる
AdjacentLoadDialog._make_row              ：　1行分のウィジェット（チェック・色・名前・点数・距離）を作る
AdjacentLoadDialog._update_memory_estimate：　選択中のソース・個体の追加メモリ見積もりを更新する
AdjacentLoadDialog.selected_source_ids    ：　チェックされているソースidの一覧を返す
AdjacentLoadDialog.selected_tree_ids      ：　チェックされている個体idの一覧を返す
AdjacentLoadDialog.get_selection          ：　ダイアログを表示し、(source_ids, tree_ids, distance)
                                             を返す（キャンセル時None）
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QWidget, QCheckBox,
    QDoubleSpinBox, QDialogButtonBox,
)

from core.adjacency import AdjacentItem, find_adjacent
from core.format_utils import format_point_count
from core.tree_store import TreeStore
from ui.widgets import _ColorSwatch, _make_separator
from ui.right_panel import _section_label


# メモリ見積もりの係数（docs/data_structure.md §10、TreeStoreのSourcePool/TreePoolのdtype）。
# 推測ではなく実際のdtypeサイズから: xyz float64=24B, local_id int32=4B, source_id uint16=2B
_SOURCE_BYTES_PER_POINT = 28  # 未分類点: xyz(24) + local_id(4)
_TREE_BYTES_PER_POINT = 30    # 個体点  : xyz(24) + source_id(2) + local_id(4)
_MEMORY_WARN_BYTES = 2 * 1024 ** 3  # 2 GBを超えたら赤字（ブロックはしない、計画§3.2）


class AdjacentLoadDialog(QDialog):

    def __init__(self, parent, store: TreeStore, kind: str, ident: int, distance: float):
        super().__init__(parent)
        self.setWindowTitle("隣接ソース・個体のロード")

        self._store = store
        self._kind = kind
        self._ident = ident
        self._result_distance = distance

        self._source_checkboxes: dict[int, QCheckBox] = {}
        self._tree_checkboxes: dict[int, QCheckBox] = {}

        layout = QVBoxLayout(self)

        if kind == "source":
            origin_name = Path(store.meta.sources[ident].name).stem
            origin_kind_label = "Source"
        else:
            origin_name = store.meta.trees[ident].name
            origin_kind_label = "Tree"
        layout.addWidget(QLabel(f"起点: {origin_name} ({origin_kind_label})"))

        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("検知距離"))
        self._distance_spin = QDoubleSpinBox()
        self._distance_spin.setRange(0.0, 1000.0)
        self._distance_spin.setDecimals(2)
        self._distance_spin.setSuffix(" m")
        self._distance_spin.setValue(distance)
        self._distance_spin.valueChanged.connect(self._on_distance_changed)
        search_row.addWidget(self._distance_spin)
        btn_search = QPushButton("サーチ")
        btn_search.clicked.connect(self._on_search)
        search_row.addWidget(btn_search)
        search_row.addStretch()
        layout.addLayout(search_row)
        layout.addWidget(_make_separator())

        select_buttons = QHBoxLayout()
        btn_all = QPushButton("全選択")
        btn_none = QPushButton("全解除")
        btn_all.clicked.connect(lambda: self._set_all_checked(True))
        btn_none.clicked.connect(lambda: self._set_all_checked(False))
        select_buttons.addWidget(btn_all)
        select_buttons.addWidget(btn_none)
        select_buttons.addStretch()
        layout.addLayout(select_buttons)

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
        self._buttons.button(QDialogButtonBox.Cancel).setText("閉じる")
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)

        self.resize(420, 520)
        self._set_apply_enabled(False)
        self._show_placeholder("サーチを押してください")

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

    def _show_placeholder(self, text: str):
        self._clear_list()
        self._list_layout.addWidget(QLabel(text))
        self._list_layout.addStretch()
        self._memory_label.setText("")

    def _on_distance_changed(self, _value: float):
        """検知距離が変わったら一覧を捨てApplyを無効に戻す（計画§3.2:
        古い距離で出た一覧を新しい距離の結果だと誤認してApplyする事故の防止）。"""
        self._set_apply_enabled(False)
        self._show_placeholder("サーチを押してください")

    def _on_search(self):
        """bbox比較だけなので同期・即時に実行する（`_show_busy`は使わない）。"""
        distance = self._distance_spin.value()
        self._result_distance = distance
        items = find_adjacent(self._store.meta, self._kind, self._ident, distance)
        if not items:
            self._show_placeholder("隣接するソース・個体はありません")
            self._set_apply_enabled(False)
            return
        self._build_rows(items)
        self._set_apply_enabled(True)

    def _build_rows(self, items: list[AdjacentItem]):
        self._clear_list()
        sources = [it for it in items if it.kind == "source"]
        trees = [it for it in items if it.kind == "tree"]

        if sources:
            self._list_layout.addWidget(_section_label(f"Source ({len(sources)})"))
            for it in sources:
                self._list_layout.addWidget(self._make_row(it))
        if trees:
            self._list_layout.addWidget(_section_label(f"Tree ({len(trees)})"))
            for it in trees:
                self._list_layout.addWidget(self._make_row(it))
        self._list_layout.addStretch()
        self._update_memory_estimate()

    def _make_row(self, item: AdjacentItem) -> QWidget:
        """1行 = チェック・色見本・名前・点数・(ソースのみ)未分類% ・距離/状態。

        既にロード済みの行はチェックボックスを無効化+既定オフにし、距離欄の代わりに
        「ロード済み」を出す（追加ロードなので何もすることがない、計画§3.2）。
        """
        store = self._store
        is_source = item.kind == "source"
        loaded = (store.is_source_loaded(item.ident) if is_source
                  else store.is_tree_loaded(item.ident))

        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)

        checkbox = QCheckBox()
        checkbox.setEnabled(not loaded)
        checkbox.setChecked(not loaded)
        checkbox.toggled.connect(self._update_memory_estimate)
        h.addWidget(checkbox)
        if is_source:
            self._source_checkboxes[item.ident] = checkbox
        else:
            self._tree_checkboxes[item.ident] = checkbox

        color = store.source_colors[item.ident] if is_source else store.tree_colors[item.ident]
        h.addWidget(_ColorSwatch(color))

        if is_source:
            entry = store.meta.sources[item.ident]
            name = Path(entry.name).stem
        else:
            entry = store.meta.trees[item.ident]
            name = entry.name
        h.addWidget(QLabel(name), 1)
        h.addWidget(QLabel(format_point_count(entry.n_points)))

        if is_source:
            pct = store.unclassified_percent().get(item.ident, 0.0)
            pct_text = "Done" if pct == 0 else f"{pct:.1f}%"
            h.addWidget(QLabel(pct_text))

        if loaded:
            status_text = "ロード済み"
        elif item.reason == "origin":
            status_text = "起点"
        elif item.reason == "parent":
            status_text = "所属"
        else:
            status_text = f"{item.gap:.2f} m"
        h.addWidget(QLabel(status_text))

        return row

    def _set_all_checked(self, checked: bool):
        for checkbox in list(self._source_checkboxes.values()) + list(self._tree_checkboxes.values()):
            if checkbox.isEnabled():
                checkbox.setChecked(checked)

    def _update_memory_estimate(self, *_args):
        total_bytes = 0
        total_points = 0
        n_selected = 0
        for sid, checkbox in self._source_checkboxes.items():
            if not checkbox.isChecked():
                continue
            entry = self._store.meta.sources[sid]
            n_points = entry.n_points - entry.n_assigned
            total_bytes += n_points * _SOURCE_BYTES_PER_POINT
            total_points += n_points
            n_selected += 1
        for tid, checkbox in self._tree_checkboxes.items():
            if not checkbox.isChecked():
                continue
            entry = self._store.meta.trees[tid]
            total_bytes += entry.n_points * _TREE_BYTES_PER_POINT
            total_points += entry.n_points
            n_selected += 1

        mb = total_bytes / (1024 ** 2)
        self._memory_label.setText(
            f"選択 {n_selected} 件 / 追加 {format_point_count(total_points)}（約 {mb:.0f} MB）"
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
