"""
loaded_table_dialog.py
========================
「ロード済み」グループ見出しの「Advance」ボタンから開く、いまメモリにあるプール
（未分類プール・個体プール）の実測値を一覧するモーダルダイアログ
（docs/loaded_advance_table_plan.md §4.3）。

行データは `core/object_table.py` の `build_loaded_rows`（GUI非依存）がプールの
`xyz` から実測して組み立てる。永続層（`project.json` / `revs/` / `data/`）にも
`.npy` にも一切触らず、読むのは既にメモリにある配列だけである（§1.1）。
行の操作は表示 / 非表示（eye）と、行右端の**操作**列のアンロードボタンの2つ
（後者は docs/loaded_advance_unload_button_plan.md で追加）。eyeの実処理はここでは
行わず `sig_visibility_requested(kind, ident, visible)` を出して `main.py` の既存
ハンドラ（`_on_source_visibility` / `_on_tree_visibility`）へ委ねる（§1）。アンロードは
シグナルではなく**コールバック** `unload_fn(kind, ident) -> bool`（コンストラクタ引数、
省略不可）— 降りたかどうかを呼び出し側が知る必要があるため、`distance_fn` と同じ理由
（同計画§3.1・§6）。

コンストラクタは `TreeStore` を取らない。実測に時間がかかる（プール数本で1秒に
届きうる、§3.2）ため、行と表示フラグは `main.py` が busy ダイアログの中で組んで渡す。
「開いている間プールは変わらない」という前提は、アンロードボタンを足したことで崩れた
― が、その崩れた前提を可変の `store` を抱え込む形で埋めるのではなく、`unload_fn` と
いう「呼ぶと降りたかどうかを返す関数」を1本持つだけにしてある
（`store`を持たせる案はdocs/loaded_advance_unload_button_plan.md §6で検討して却下）。
**アンロードに成功した行はテーブルから消える**（`_remove_row`）― この表は「いま
メモリにあるプール」の一覧で、降りた対象の実測値は何も指さない数字になるため。

数値列は `ui.advance_table_dialog` の `_NumItem` / `_TABLE_STYLE` をそのまま import
して使い、同じクラスを定義し直さない（計画§2.4）。**操作列のボタン描画
（`_ActionDelegate` / `_ActionSpec`）とそのアイコンキャッシュ（`_action_icon`）、
識別子アイテム（`_IdentItem`）もプロジェクト側 `ui/advance_table_dialog.py` と共有
している** — あちらは2ボタン（ロード/アンロード・隣接...）、こちらは1ボタン
（アンロードのみ）で、`_ActionDelegate` はボタン本数を可変に持てるよう一般化されている
（docs/loaded_advance_unload_button_plan.md §4.1）。
eye セルは `ui.widgets._EyeToggle` で、クロージャは行番号ではなく `source_id` /
`tree_id` で束縛する（ソートで行が動くため、§3.5）。eyeセルは実ウィジェット
（`setCellWidget`）なので、`_build_tab` の末尾で
`ui.widgets._keep_cell_widgets_positioned(table, 0)` をヘッダーの `sectionResized` に
直結し、列/行境界のドラッグリサイズ中も位置を追従させている（`ui/advance_table_dialog.py`
の操作列ボタンと同じ理由・同じ対処）。行を消しても`_keep_cell_widgets_positioned`の
クロージャは毎回`rowCount()`を読み直すので壊れない（実測済み、同計画§3.3）。

タブと要約ラベルの間には C2C（点群間距離）の帯がある（`distance_fn` が渡されたときのみ、
docs/c2c_distance_plan.md §5.3）。対象を選んで「計算」を押すと `distance_fn(kind, ident)`
を呼び、返ってきた `{(kind, ident): float | None}` を `距離(m)` 列へ書き込んで両タブを
昇順に並べ替える。計算そのものはここでは行わない（コンストラクタで受け取った
コールバックに委ねるだけ、計画§6）。`TreeStore` は今回も受け取らない — 可変状態を
持ち込まず、`distance_fn` という「渡すと数値の dict が返る関数」だけを持つ。
実際の`distance_fn`（`MistApp._compute_c2c_distances`）は大きい点群を約10%に
ストライド間引きしてから計算する（計画§12）。このダイアログは間引きの有無を意識しない —
「計算」ボタンのツールチップで固定文言として案内するのみで、`distance_fn`の戻り値の
形は変えていない。**アンロードが1件でも成功すると距離(m)列は両タブとも空に戻り、
対象コンボも組み直される**（`_clear_c2c`）― プールの構成が変わった以上「どの時点の
距離か」を説明できないため（docs/loaded_advance_unload_button_plan.md §3.3）。

関数一覧：
──────────────────────────────────────
LoadedTableDialog._build_tab         ：　Source/Tree共通のテーブルを1本構築する（eye・操作列を含む）
LoadedTableDialog._make_eye_cell     ：　行左端のeyeセルを作る（クロージャはidentで束縛）
LoadedTableDialog._on_eye_toggled    ：　eye押下時、表示フラグの写しを更新しシグナルを出す
LoadedTableDialog._on_unload_clicked ：　操作列のアンロードボタン押下。unload_fnに委ね、降りたら行を消す
LoadedTableDialog._remove_row        ：　identの行をテーブルと行リストから取り除きタブ名を直す
LoadedTableDialog._update_tab_labels ：　タブ名の件数を現在の行リストに合わせる
LoadedTableDialog._update_summary    ：　下部の要約ラベル（件数・表示数・点数・実メモリ）を更新する
LoadedTableDialog._make_c2c_bar      ：　下部のC2C帯（対象コンボ・計算ボタン・状態ラベル）を作る
                          （docs/c2c_distance_plan.md §5.3）
LoadedTableDialog._on_c2c_clicked    ：　計算ボタン押下。distance_fnを呼び結果を両タブへ書き込む
LoadedTableDialog._apply_c2c_results ：　距離列を書き替えて昇順に並べ替える（IDはUserRoleから引く）
LoadedTableDialog._clear_c2c         ：　アンロードで構成が変わったとき距離(m)列と対象コンボを捨てる
LoadedTableDialog._rebuild_c2c_combo ：　対象コンボを現在の行リストから組み直す（2件未満なら無効化）
"""

from __future__ import annotations

import math
import time
from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from core.format_utils import format_point_count
from core.object_table import (
    LoadedRow, SOURCE_BYTES_PER_POINT, TREE_BYTES_PER_POINT, format_bytes,
)
from ui.advance_table_dialog import (
    _ActionDelegate, _ActionSpec, _IdentItem, _NumItem, _TABLE_STYLE, _action_icon,
)
from ui.adjacent_load_dialog import _MEMORY_WARN_BYTES
from ui.widgets import _EyeToggle, _keep_cell_widgets_positioned

_COLUMNS = ["", "Name", "Points", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y", "C2C (m)", "Actions"]
_NAME_COL = _COLUMNS.index("Name")
_DIST_COL = _COLUMNS.index("C2C (m)")
_ACTION_COL = _COLUMNS.index("Actions")


class LoadedTableDialog(QDialog):

    sig_visibility_requested = pyqtSignal(str, int, bool)   # (kind, ident, 表示)

    def __init__(self, parent,
                 source_rows: list[LoadedRow], tree_rows: list[LoadedRow],
                 source_visible: dict[int, bool], tree_visible: dict[int, bool],
                 unload_fn,             # (kind, ident) -> bool。Trueなら実際に降りた
                 distance_fn=None):     # (kind, ident) -> {(kind, ident): float | None}
        super().__init__(parent)
        self.setWindowTitle("Advance (Loaded)")
        self._source_rows = source_rows
        self._tree_rows = tree_rows
        # 開いた時点の値を自分の写しとして持つ（以後どちらが真かで迷わない、§4.3）
        self._source_visible = dict(source_visible)
        self._tree_visible = dict(tree_visible)
        self._unload_fn = unload_fn
        self._distance_fn = distance_fn
        self._delegates: dict[str, _ActionDelegate] = {}
        self._c2c_combo = None   # distance_fnが無ければ帯自体を作らない（_clear_c2cのguard）

        layout = QVBoxLayout(self)

        self._tabs = QTabWidget()
        self._source_table = self._build_tab("source", self._source_rows, self._source_visible)
        self._tree_table = self._build_tab("tree", self._tree_rows, self._tree_visible)
        self._tabs.addTab(self._source_table, "")
        self._tabs.addTab(self._tree_table, "")
        self._update_tab_labels()
        layout.addWidget(self._tabs, stretch=1)

        if self._distance_fn is not None:
            layout.addWidget(self._make_c2c_bar())

        self._summary_label = QLabel("")
        layout.addWidget(self._summary_label)
        self._update_summary()

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Close")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.resize(760, 520)

    # ──────────────────────────────────────

    def _build_tab(self, kind: str, rows: list[LoadedRow],
                    visible: dict[int, bool]) -> QTableWidget:
        table = QTableWidget(len(rows), len(_COLUMNS))
        table.setHorizontalHeaderLabels(_COLUMNS)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.setStyleSheet(_TABLE_STYLE)

        delegate = _ActionDelegate(table, [
            _ActionSpec(
                icon=lambda index: _action_icon("ti-arrow-back-up.svg"),
                tooltip=lambda index: "Unload",
                on_click=self._on_unload_clicked),
        ])
        table.setItemDelegateForColumn(_ACTION_COL, delegate)
        self._delegates[kind] = delegate  # 行を消したあとhoverを落とすのに要る（§3.2）

        for row, r in enumerate(rows):
            cell = self._make_eye_cell(kind, r.ident, visible.get(r.ident, True))
            table.setCellWidget(row, 0, cell)

            name_text = Path(r.name).stem if kind == "source" else r.name
            name_item = QTableWidgetItem(name_text)
            name_item.setData(Qt.UserRole, r.ident)   # ソートで行が動くのでIDはアイテムに持たせる
            table.setItem(row, _NAME_COL, name_item)
            table.setItem(row, 2, _NumItem(format_point_count(r.n_points), r.n_points))
            table.setItem(row, 3, _NumItem(f"{r.size_x:.1f}", r.size_x))
            table.setItem(row, 4, _NumItem(f"{r.size_y:.1f}", r.size_y))
            table.setItem(row, 5, _NumItem(f"{r.size_z:.1f}", r.size_z))
            table.setItem(row, 6, _NumItem(f"{r.center_x:.1f}", r.center_x))
            table.setItem(row, 7, _NumItem(f"{r.center_y:.1f}", r.center_y))
            table.setItem(row, _DIST_COL, QTableWidgetItem(""))  # 列幅確保用。未実行の間は空
            # この表はロード済みしか載らないので loaded は常に True
            table.setItem(row, _ACTION_COL, _IdentItem(kind, r.ident, True))

        table.resizeColumnsToContents()
        table.resizeRowsToContents()
        table.horizontalHeader().setStretchLastSection(False)
        table.setSortingEnabled(True)  # 行を入れ終えてから立てる（Qtの定石、§4.3）
        _keep_cell_widgets_positioned(table, 0)  # eyeセルをドラッグ中も追従させる
        return table

    def _make_eye_cell(self, kind: str, ident: int, visible: bool) -> QWidget:
        """行左端のeye。クロージャは行番号ではなくIDで束縛する（§3.5）。"""
        cell = QWidget()
        h = QHBoxLayout(cell)
        h.setContentsMargins(0, 0, 0, 0)
        eye = _EyeToggle(checked=visible)
        eye.setToolTip("Show / hide")
        eye.toggled.connect(
            lambda checked, k=kind, i=ident: self._on_eye_toggled(k, i, checked))
        h.addWidget(eye, alignment=Qt.AlignCenter)
        return cell

    def _on_eye_toggled(self, kind: str, ident: int, visible: bool):
        (self._source_visible if kind == "source" else self._tree_visible)[ident] = visible
        self.sig_visibility_requested.emit(kind, ident, visible)
        self._update_summary()      # シグナルは直結なので戻った時点で反映済み

    def _on_unload_clicked(self, kind: str, ident: int):
        """操作列のアンロードボタン。

        実処理は `unload_fn`（＝`MistApp._on_loaded_unload_requested`）に委ねる。
        busy・未保存個体の警告・パネル再構築・再描画はすべてそちらの既存経路に乗る
        （docs/loaded_advance_unload_button_plan.md §4.5）。**降りたときだけ**行を消す
        ― 未保存の個体は `TreeStore` に拒否されて降りないため、押した＝消えた、
        とは限らない（同計画§3.1）。
        """
        if not self._unload_fn(kind, ident):
            return                      # 警告はmain.py側が出している
        self._remove_row(kind, ident)
        self._clear_c2c()               # プールの構成が変わった＝距離は捨てる（§3.3）
        self._update_summary()

    def _remove_row(self, kind: str, ident: int):
        """`ident` の行をテーブルと行リストから取り除き、タブ名の件数を直す。

        行は `Name` セルの `Qt.UserRole` から引く ― 並べ替えで行番号は動くため
        （`_apply_c2c_results` と同じ理由）。`editorEvent` の中から同期的に
        `removeRow` してよいことは実測済み（同計画§3.1）。消したあとはデリゲートの
        hover を落とす ― 消えた行番号に焼き付いたまま残るため（同計画§3.2）。
        """
        table = self._source_table if kind == "source" else self._tree_table
        for row in range(table.rowCount()):
            if table.item(row, _NAME_COL).data(Qt.UserRole) == ident:
                table.removeRow(row)
                break
        if kind == "source":
            self._source_rows = [r for r in self._source_rows if r.ident != ident]
            self._source_visible.pop(ident, None)
        else:
            self._tree_rows = [r for r in self._tree_rows if r.ident != ident]
            self._tree_visible.pop(ident, None)
        self._delegates[kind].clear_hover()
        self._update_tab_labels()

    def _update_tab_labels(self):
        """タブ名の件数を現在の行リストに合わせる。"""
        self._tabs.setTabText(0, f"Source ({len(self._source_rows)})")
        self._tabs.setTabText(1, f"Tree ({len(self._tree_rows)})")

    def _update_summary(self):
        n_sources = len(self._source_rows)
        n_trees = len(self._tree_rows)
        n_sources_visible = sum(
            1 for r in self._source_rows if self._source_visible.get(r.ident, True))
        n_trees_visible = sum(
            1 for r in self._tree_rows if self._tree_visible.get(r.ident, True))
        total_points = (sum(r.n_points for r in self._source_rows)
                         + sum(r.n_points for r in self._tree_rows))
        total_bytes = (sum(r.n_points * SOURCE_BYTES_PER_POINT for r in self._source_rows)
                        + sum(r.n_points * TREE_BYTES_PER_POINT for r in self._tree_rows))
        self._summary_label.setText(
            f"{n_sources} source(s) ({n_sources_visible} shown) / "
            f"{n_trees} tree(s) ({n_trees_visible} shown) · "
            f"{format_point_count(total_points)} loaded · "
            f"~{format_bytes(total_bytes)} in memory"
        )
        self._summary_label.setStyleSheet(
            "color: red;" if total_bytes > _MEMORY_WARN_BYTES else "")

    # ──────────────────────────────────────
    # C2C（点群間距離、docs/c2c_distance_plan.md §5.3）
    # ──────────────────────────────────────

    def _make_c2c_bar(self) -> QWidget:
        """タブと要約ラベルの間に置くC2C帯。対象コンボ・計算ボタン・状態ラベル。"""
        bar = QWidget()
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)

        h.addWidget(QLabel("C2C target:"))
        self._c2c_combo = QComboBox()
        h.addWidget(self._c2c_combo, stretch=1)

        self._c2c_button = QPushButton("Compute")
        self._c2c_button.setToolTip(
            "Clouds with many points are thinned to about 10% before the calculation "
            "(the result can be a safe over-estimate of the true shortest distance).")
        self._c2c_button.clicked.connect(self._on_c2c_clicked)
        h.addWidget(self._c2c_button)

        self._c2c_status = QLabel("")
        h.addWidget(self._c2c_status, stretch=2)

        self._rebuild_c2c_combo()
        return bar

    def _rebuild_c2c_combo(self):
        """対象コンボを現在の行リストから組み直す（アンロードで候補が減るため）。"""
        self._c2c_combo.clear()
        for r in self._source_rows:
            self._c2c_combo.addItem(f"Source / {Path(r.name).stem}", ("source", r.ident))
        for r in self._tree_rows:
            self._c2c_combo.addItem(f"Tree / {r.name}", ("tree", r.ident))
        enough = len(self._source_rows) + len(self._tree_rows) > 1
        self._c2c_button.setEnabled(enough)
        self._c2c_combo.setEnabled(enough)
        if not enough:
            self._c2c_status.setText("Nothing to compare against (load at least 2).")

    def _on_c2c_clicked(self):
        kind, ident = self._c2c_combo.currentData()
        target_row = next(
            r for r in (self._source_rows if kind == "source" else self._tree_rows)
            if r.ident == ident)

        start = time.perf_counter()
        results = self._distance_fn(kind, ident)
        elapsed = time.perf_counter() - start

        self._apply_c2c_results(results, (kind, ident))

        target_label = f"Source / {Path(target_row.name).stem}" if kind == "source" \
            else f"Tree / {target_row.name}"
        self._c2c_status.setText(
            f"Target: {target_label} ({format_point_count(target_row.n_points)}) · "
            f"{elapsed:.1f} s")

    def _apply_c2c_results(self, results: dict, target_key: tuple[str, int]):
        for kind, table in (("source", self._source_table), ("tree", self._tree_table)):
            table.setSortingEnabled(False)          # 書き込みの前に必ず切る（§5.5の1）
            for row in range(table.rowCount()):
                ident = table.item(row, _NAME_COL).data(Qt.UserRole)
                key = (kind, ident)
                if key == target_key:
                    item = _NumItem("Target", -math.inf)
                else:
                    d = results.get(key)
                    item = _NumItem("—", math.inf) if d is None else _NumItem(f"{d:.3f}", d)
                table.setItem(row, _DIST_COL, item)
            table.setSortingEnabled(True)
            table.sortItems(_DIST_COL, Qt.AscendingOrder)

    def _clear_c2c(self):
        """距離(m)列を空に戻し、対象コンボを組み直す。

        プールの構成が変わった以上「どの時点の距離か」を説明できないため捨てる。
        `main.py` も `_after_load_change` → `_invalidate_c2c` で同じ判断をしている
        （docs/c2c_panel_metric_plan.md §1.1・§2.5）ので、放っておくと表だけが
        古い数字を出し続けることになる（docs/loaded_advance_unload_button_plan.md §4.4）。
        """
        if self._c2c_combo is None:     # distance_fnが無い＝帯を作っていない
            return
        for table in (self._source_table, self._tree_table):
            table.setSortingEnabled(False)      # 書き込みの前に必ず切る（既存の作法）
            for row in range(table.rowCount()):
                table.setItem(row, _DIST_COL, QTableWidgetItem(""))
            table.setSortingEnabled(True)
        self._c2c_status.setText("")
        self._rebuild_c2c_combo()
