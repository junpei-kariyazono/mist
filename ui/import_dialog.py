"""
import_dialog.py
=================
「Import」で開く、インポート内容の確認ダイアログ（FreeFileSync風の左右対応表示）。

画面は3つに分かれる（Cyclone 3DRのImport画面を参考にした配置）:
左＝対応表（どのファイルがどの名前のSourceになるか）、右＝Import optionsパネル
（タイル分割の設定）、下＝横長のImportボタン。

対応表は1枚の`QTableWidget`を左右に分けて使う。左3列（Source file / Points / Size）が入力の
点群ファイル（LAS/LAZ・PLY）、中央の「→」をはさんで右2列（Name in project / Status）がインポート後に
プロジェクトへ入るSourceである。

- 表の上部には、既にプロジェクトにあるSourceを並べる（左側は空、右側はグレーで編集不可）。
  新しく入れるファイルの名前がどれとぶつかっているかを一目で見せるため
- 入力ファイルごとに親行が1行。右のNameセルだけ編集でき（既定はファイル名）、これが
  Sourceの名前（分割するファイルではタイル名の元）になる
- 「Split into tiles」がオンで、XY範囲が1タイルを超えるファイルは、親行の下にタイルごとの
  子行が並ぶ（左: 格子の位置、右: `<name>_01`…）。空のタイルはインポート時に作られない
  （番号は欠番）が、点を全部読むまで分からないので、表には格子の全タイルを出す
- 編集・設定変更のたびに全行を判定し直し、問題のある行はNameを赤字にしてStatusに理由を出す。
  問題が残っている間はImportを押せない
- Tile sizeの変更は「Recalculate」（またはTile size欄でEnter）を押すまで表に反映しない。
  表とインポート内容は常に適用済みのサイズ（`_applied_tile_size`）で作る。未反映の変更が
  ある間はImportを押せない（Enterで表を確かめないままインポートされないように）
- PLYはヘッダにXY範囲が無いので、分割がオンになったときに全点を1回読んで範囲を求める
  （`_ensure_bboxes`、待ちカーソル。結果はファイルごとに覚えるので1回だけ）
- 判定ロジック（ヘッダの読み込み・格子・同名の規則・ボタン可否・件数表示）はすべて
  `core/import_plan.py`と`core/tiling.py`の純関数で、このファイルはその結果を色と文言に写すだけ
- ダイアログは選択結果を返すだけで、インポートそのものは呼び出し側
  （`MistApp._on_import_las` → `TreeStore.import_las_files`）が行う

関数一覧：
──────────────────────────────────────
ImportDialog._build_options_panel：　右のImport options（Split into tiles・Tile size）を組み立てる
ImportDialog._on_add_files      ：　ファイル選択ダイアログで追加する（同じパスは二重に足さない）
ImportDialog.add_paths          ：　入力ファイルを末尾に足す
ImportDialog._on_remove         ：　選択中の行のファイルを取り除く（子行を選んでもファイルごと）
ImportDialog._on_split_toggled  ：　分割オン/オフの変更を受け、今のTile sizeも適用して表を作り直す
ImportDialog._on_tile_size_edited：　Tile sizeの入力を受け、未反映の状態（ボタン可否・案内）だけ更新する
ImportDialog._on_recalculate    ：　入力中のTile sizeを適用して表を作り直す（Recalculate・Enter）
ImportDialog.eventFilter        ：　Tile size欄のEnterをRecalculateにする（Importへ流さない）
ImportDialog._tile_size_pending ：　Tile sizeに未反映の変更があるか
ImportDialog._set_tile_enabled  ：　Tile sizeのラベルと入力欄を分割オン/オフに合わせて有効/無効にする
ImportDialog._ensure_bboxes     ：　分割オン時、XY範囲の無いファイル（PLY）の範囲を全点から求める
ImportDialog._items             ：　現在の入力・名前・設定から`ImportItem`の並びを作る
ImportDialog._rebuild_table     ：　表を作り直す（行の増減がある変更）。既存Sourceの行はそのまま残す
ImportDialog._build_existing_rows：　既存Sourceの行を作る（ダイアログを開いたときに1回だけ）
ImportDialog._refresh_status    ：　全行の名前・問題文・色、件数ラベル、Importボタンの可否を引き直す
ImportDialog._update_pending_state：　Recalculate/Importの可否と件数ラベル（未反映なら案内）を合わせる
ImportDialog.import_plan        ：　`ImportItem`の一覧を返す
ImportDialog.get_import_plan    ：　ダイアログを表示し、結果を返す（キャンセル時None）
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtGui import QBrush, QColor
from PyQt5.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QProgressDialog, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ui.widgets import _ASSETS_DIR, _load_svg_icon
from core.import_plan import (
    ImportItem, PointSummary, PlannedOutput, can_import, format_file_size, format_import_count,
    grid_for, needs_bbox_scan, plan_outputs, read_point_summary, with_scanned_bbox,
)
from core.point_reader import FILE_DIALOG_FILTER
from core.tiling import tile_position
from core.tree_store import default_source_name, source_display_name

_COL_FILE, _COL_POINTS, _COL_SIZE, _COL_ARROW, _COL_NAME, _COL_STATUS = range(6)
_HEADERS = ["Source file", "Points", "Size", "", "Name in project", "Status"]

_COLOR_TEXT = QColor("#ddd")
_COLOR_DIM = QColor("#888")       # 既存Sourceの行・子行の左側
_COLOR_OK = QColor("#7fc97f")
_COLOR_BAD = QColor("#f16163")
_COLOR_ARROW_BG = QColor("#252525")

_PROGRESS_MIN_FILES = 20
"""この件数以上を一度に追加するときは進捗ダイアログを出す（少なければ待ちカーソルだけ）。
ヘッダ読みは1件あたり約1 ms（ディスクのキャッシュに無い初回は10 ms前後、ネットワーク
ドライブではさらに遅い）なので、数百件を超えると数秒以上かかる。"""
_PROGRESS_INTERVAL_S = 0.05   # 進捗表示の更新間隔（毎件の描画で遅くならないように間引く）

_TILE_SIZE_MIN = 1.0
_TILE_SIZE_MAX = 10000.0

# QTableWidgetの既定パレットは明るい配色のままなので、アプリのダークテーマに合わせる
# （ui/advance_table_dialog.pyの_TABLE_STYLEと同系統）
_QSS = """
QTableWidget {
    background-color: #2b2b2b;
    color: #ddd;
    gridline-color: #444;
    selection-background-color: #3d5a80;
}
QHeaderView::section {
    background-color: #333;
    color: #ccc;
    padding: 4px;
    border: 1px solid #444;
}
QLineEdit { background-color: #1e1e1e; color: #ddd; border: 1px solid #4a9eff; }
QPushButton:disabled { color: #666; border-color: #3a3a3a; }
QFrame#optionsPanel { background-color: #252525; border: 1px solid #3a3a3a; }
QFrame#optionsPanel QLabel, QFrame#optionsPanel QCheckBox { background: transparent; border: none; }
QFrame#optionsPanel QLabel:disabled { color: #666; }
QFrame#optionsPanel QDoubleSpinBox { background-color: #1e1e1e; color: #ddd; border: 1px solid #555; }
QFrame#optionsPanel QDoubleSpinBox:disabled { color: #666; border-color: #3a3a3a; }
QLabel#optionsTitle { font-weight: bold; color: #ccc; }
QLabel#optionsNote { color: #888; }
QPushButton#importButton { padding: 8px; font-weight: bold; border-color: #4a9eff; }
QPushButton#importButton:hover { background-color: #2f4a6b; }
QPushButton#importButton:disabled { border-color: #3a3a3a; }
QPushButton#recalcButton:enabled { border-color: #4a9eff; }
QPushButton#recalcButton:enabled:hover { background-color: #2f4a6b; }
QSplitter::handle:horizontal { background-color: #333; width: 5px; }
QSplitter::handle:horizontal:hover { background-color: #4a9eff; }
"""

# 「Split into tiles」のチェック枠。アプリ全体のQSS（暗い背景）の下ではFusionの枠が暗い地に
# 暗い色で描かれてほとんど見えないので、枠・チェック時の塗り・チェックマークを明示する。
# SVGが読めない環境（qsvgプラグイン無し）でも、チェック時は青い塗りで状態が分かる
_CHECK_ICON = (_ASSETS_DIR / "ti-check.svg").as_posix()
_QSS += """
QFrame#optionsPanel QCheckBox { spacing: 8px; font-weight: bold; }
QFrame#optionsPanel QCheckBox::indicator {
    width: 14px; height: 14px;
    border: 1px solid #aaa; border-radius: 3px; background-color: #1e1e1e;
}
QFrame#optionsPanel QCheckBox::indicator:hover { border-color: #4a9eff; }
QFrame#optionsPanel QCheckBox::indicator:checked {
    border-color: #4a9eff; background-color: #4a9eff; image: url("%s");
}
""" % _CHECK_ICON


@dataclass
class _Entry:
    """入力ファイル1件。`name`はSourceの名前（分割時はタイル名の元）。
    `key`は重複判定用の`path.resolve()`（追加のたびに既存分を解決し直さないよう持っておく）。"""
    path: Path
    summary: PointSummary
    name: str
    key: Path


@dataclass(frozen=True)
class _Row:
    """表の1行が何を表すか。`entry`がNoneなら既存Sourceの行、`tile`がNoneなら親行。"""
    entry: int | None
    tile: int | None = None


def _item(text: str, *, editable: bool = False, selectable: bool = True,
          align: Qt.AlignmentFlag | None = None, color: QColor | None = None) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    flags = Qt.ItemIsEnabled
    if selectable:
        flags |= Qt.ItemIsSelectable
    if editable:
        flags |= Qt.ItemIsEditable
    item.setFlags(flags)
    if align is not None:
        item.setTextAlignment(int(align | Qt.AlignVCenter))
    if color is not None:
        item.setForeground(QBrush(color))
    return item


class ImportDialog(QDialog):

    # セッション内だけ覚える設定（永続化しない）
    _last_dir: str = ""          # ファイル選択の開始フォルダ
    _split: bool = False         # Split into tiles
    _tile_size: float = 20.0     # Tile size (m)

    def __init__(self, parent, source_names: dict[int, str]):
        super().__init__(parent)
        self.setWindowTitle("Import Point Clouds")
        self.setStyleSheet(_QSS)
        self._source_names = dict(source_names)
        self._existing = sorted((source_display_name(n) for n in self._source_names.values()),
                                key=str.casefold)
        self._entries: list[_Entry] = []
        self._rows: list[_Row] = []
        # 表とインポート内容に使っているTile size。入力欄の値はRecalculateまでここへ入らない
        self._applied_tile_size: float = ImportDialog._tile_size
        # 直近の_refresh_statusの結果（未反映の状態が変わっただけのときに計算し直さないため）
        self._can_import = False
        self._count_text = ""

        add_btn = QPushButton("Add files...")
        add_btn.clicked.connect(self._on_add_files)
        self._remove_btn = QPushButton("Remove")
        self._remove_btn.clicked.connect(self._on_remove)
        top = QHBoxLayout()
        top.addWidget(add_btn)
        top.addWidget(self._remove_btn)
        top.addStretch(1)

        self._hint = QLabel("Click Add files... to choose LAS/LAZ or PLY files.")
        self._hint.setStyleSheet("color: #888;")

        self._table = QTableWidget(0, len(_HEADERS))
        self._table.setHorizontalHeaderLabels(_HEADERS)
        # 行を詰めて一度に多く見せる（既定は約31 px）。行はどれも1行テキストなので、文字の高さ＋
        # 少しの余白で固定する。値をハードコードしないのはフォント設定やDPIで変わるため
        rows = self._table.verticalHeader()
        rows.setVisible(False)
        rows.setSectionResizeMode(QHeaderView.Fixed)
        row_h = self._table.fontMetrics().height() + 5
        rows.setMinimumSectionSize(row_h)
        rows.setDefaultSectionSize(row_h)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.DoubleClicked
                                    | QAbstractItemView.EditKeyPressed
                                    | QAbstractItemView.SelectedClicked)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(_COL_FILE, QHeaderView.Stretch)
        header.setSectionResizeMode(_COL_POINTS, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(_COL_SIZE, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(_COL_ARROW, QHeaderView.Fixed)
        header.setSectionResizeMode(_COL_NAME, QHeaderView.Stretch)
        header.setSectionResizeMode(_COL_STATUS, QHeaderView.ResizeToContents)
        self._table.setColumnWidth(_COL_ARROW, 28)
        self._table.itemChanged.connect(self._on_item_changed)
        self._table.itemSelectionChanged.connect(self._update_remove_button)

        self._count_label = QLabel()
        self._count_label.setStyleSheet("color: #aaa;")

        # 左：対応表
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addLayout(top)
        left_layout.addWidget(self._hint)
        left_layout.addWidget(self._table, 1)
        left_layout.addWidget(self._count_label)

        # 右：Import options
        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(left)
        splitter.addWidget(self._build_options_panel())
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([720, 260])

        # 下：横長のImportボタン。Cancelは脇に小さく（Escでも閉じる）
        self._import_btn = QPushButton("Import")
        self._import_btn.setObjectName("importButton")
        self._import_btn.setIcon(_load_svg_icon("ti-file-import.svg", _COLOR_TEXT, size=20))
        self._import_btn.setDefault(True)
        self._import_btn.clicked.connect(self.accept)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(self._import_btn, 1)
        bottom.addWidget(cancel_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(splitter, 1)
        layout.addLayout(bottom)

        self.resize(1040, 520)
        self._build_existing_rows()
        self._rebuild_table()

    def _build_options_panel(self) -> QFrame:
        """右側のImport options。タイル分割のオン/オフとタイルサイズ。"""
        panel = QFrame()
        panel.setObjectName("optionsPanel")
        panel.setMinimumWidth(220)
        title = QLabel("Import options")
        title.setObjectName("optionsTitle")

        self._split_check = QCheckBox("Split into tiles")
        self._split_check.setChecked(ImportDialog._split)
        self._split_check.setToolTip("Split files larger than one tile into square tiles")
        self._tile_spin = QDoubleSpinBox()
        self._tile_spin.setRange(_TILE_SIZE_MIN, _TILE_SIZE_MAX)
        self._tile_spin.setDecimals(1)
        self._tile_spin.setSingleStep(5.0)
        self._tile_spin.setSuffix(" m")
        self._tile_spin.setValue(ImportDialog._tile_size)
        # 打鍵ごとに未反映の状態にする（表の作り直しはRecalculateのときだけなので軽い）
        self._tile_spin.setKeyboardTracking(True)
        self._tile_spin.installEventFilter(self)      # Enter → Recalculate（Importへ流さない）
        self._recalc_btn = QPushButton("Recalculate")
        self._recalc_btn.setObjectName("recalcButton")
        self._recalc_btn.setAutoDefault(False)
        self._recalc_btn.setToolTip("Update the list for the new tile size (Enter)")
        self._recalc_btn.setEnabled(False)
        self._recalc_btn.clicked.connect(self._on_recalculate)
        # ラベルもスピンボックスと一緒にグレーにして、チェックに従う設定だと分かるようにする
        self._tile_label = QLabel("Tile size")
        self._set_tile_enabled(ImportDialog._split)
        self._split_check.toggled.connect(self._on_split_toggled)
        self._tile_spin.valueChanged.connect(self._on_tile_size_edited)
        tile_row = QHBoxLayout()
        tile_row.addWidget(self._tile_spin, 1)
        tile_row.addWidget(self._recalc_btn)
        form = QFormLayout()
        form.setContentsMargins(16, 0, 0, 0)
        form.addRow(self._tile_label, tile_row)

        note = QLabel("Files wider than one tile are split into square tiles starting at "
                      "their south-west corner, named name_01, name_02, … (west to east, "
                      "then south to north).\n\n"
                      "Files that fit in one tile keep their name. Empty tiles are not "
                      "created, so some numbers may be skipped.")
        note.setObjectName("optionsNote")
        note.setWordWrap(True)

        v = QVBoxLayout(panel)
        v.addWidget(title)
        v.addWidget(self._split_check)
        v.addLayout(form)
        v.addSpacing(8)
        v.addWidget(note)
        v.addStretch(1)
        return panel

    # ── 行の追加・削除・設定 ────────────────────────

    def _on_add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Select point cloud files", ImportDialog._last_dir, FILE_DIALOG_FILTER
        )
        if not paths:
            return
        ImportDialog._last_dir = str(Path(paths[0]).parent)
        self.add_paths(paths)

    def add_paths(self, paths: list[str | Path]):
        """入力ファイルを末尾に足す。既に並んでいるパス（`resolve`後に同じ）は無視する。

        各ファイルのヘッダを読むので、多数のファイルでは時間がかかる。`_PROGRESS_MIN_FILES`件以上は
        進捗ダイアログ（Cancel可）を出す。Cancelすると残りは読まず、それまでに読んだ分だけを足す。
        """
        todo = [Path(p) for p in paths]
        if not todo:
            return
        progress = self._make_progress(len(todo)) if len(todo) >= _PROGRESS_MIN_FILES else None
        if progress is None:
            QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            known = {e.key for e in self._entries}
            added = False
            last_update = 0.0
            for i, path in enumerate(todo):
                if progress is not None:
                    now = time.monotonic()
                    if now - last_update >= _PROGRESS_INTERVAL_S:
                        last_update = now
                        progress.setLabelText(f"Reading file headers... {i:,} / {len(todo):,}")
                        progress.setValue(i)          # モーダルなのでここでイベントも処理される
                        if progress.wasCanceled():
                            break
                key = path.resolve()
                if key in known:
                    continue
                known.add(key)
                self._entries.append(
                    _Entry(path, read_point_summary(path), default_source_name(path), key))
                added = True
            if added:
                if progress is not None:
                    progress.setLabelText("Updating list...")
                    progress.setCancelButton(None)    # 表の作成は途中で止めない
                    progress.setValue(len(todo))
                    QApplication.processEvents()
                self._rebuild_table()
        finally:
            if progress is not None:
                progress.close()
            else:
                QApplication.restoreOverrideCursor()

    def _make_progress(self, total: int) -> QProgressDialog:
        dlg = QProgressDialog(f"Reading file headers... 0 / {total:,}", "Cancel", 0, total, self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)   # closeだけでは窓が残る（main.pyの_show_busyと同じ）
        dlg.setWindowTitle("Add files")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoReset(False)                 # 最大値に達しても閉じず、"Updating list..."を出す
        dlg.setAutoClose(False)
        dlg.show()
        QApplication.processEvents()
        return dlg

    def _on_remove(self):
        rows = {i.row() for i in self._table.selectionModel().selectedRows()}
        drop = {self._rows[r].entry for r in rows if self._rows[r].entry is not None}
        if not drop:
            return
        self._entries = [e for i, e in enumerate(self._entries) if i not in drop]
        self._rebuild_table()

    def _apply_tile_size(self):
        self._tile_spin.interpretText()   # 打ちかけの文字も値として確定させる
        self._applied_tile_size = float(self._tile_spin.value())
        ImportDialog._tile_size = self._applied_tile_size

    def _on_split_toggled(self, checked: bool):
        ImportDialog._split = checked
        self._apply_tile_size()           # 入力中のサイズもここで反映し、未反映を残さない
        self._set_tile_enabled(checked)
        self._rebuild_table()

    def _on_tile_size_edited(self, *_args):
        self._update_pending_state()      # 表は作り直さない（Recalculateまで待つ）

    def _on_recalculate(self):
        self._tile_spin.interpretText()
        if not self._tile_size_pending():
            return
        self._apply_tile_size()
        self._rebuild_table()

    def eventFilter(self, obj, event):
        # QAbstractSpinBoxはEnterを確定後に親へ流すので、そのままだとImport（既定ボタン）が押される
        if (obj is self._tile_spin and event.type() == QEvent.KeyPress
                and event.key() in (Qt.Key_Return, Qt.Key_Enter)):
            self._on_recalculate()
            return True
        return super().eventFilter(obj, event)

    def _tile_size_pending(self) -> bool:
        return (self._split_check.isChecked()
                and float(self._tile_spin.value()) != self._applied_tile_size)

    def _set_tile_enabled(self, enabled: bool):
        self._tile_label.setEnabled(enabled)
        self._tile_spin.setEnabled(enabled)

    def _tile_size_or_none(self) -> float | None:
        return self._applied_tile_size if self._split_check.isChecked() else None

    def _items(self) -> list[ImportItem]:
        tile_size = self._tile_size_or_none()
        return [ImportItem(e.path, e.name, grid_for(e.summary, tile_size)) for e in self._entries]

    # ── 表の組み立て ────────────────────────

    def _ensure_bboxes(self):
        """分割オンのとき、XY範囲の分からないファイル（PLY）の範囲を全点から求めて覚える。"""
        if not self._split_check.isChecked():
            return
        todo = [e for e in self._entries if needs_bbox_scan(e.summary)]
        if not todo:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for e in todo:
                e.summary = with_scanned_bbox(e.path, e.summary)
        finally:
            QApplication.restoreOverrideCursor()

    def _rebuild_table(self):
        """表を作り直す（行の増減がある変更のとき）。名前・状態の文字と色は`_refresh_status`。"""
        self._ensure_bboxes()
        items = self._items()
        self._rows = [_Row(None)] * len(self._existing)
        for i, item in enumerate(items):
            self._rows.append(_Row(i))
            if item.grid is not None:
                self._rows.extend(_Row(i, k) for k in range(item.grid.n_tiles))
        # タイル数が多すぎるファイルは子行を出さない（plan_outputsが1件の問題行にする）
        outputs = plan_outputs(items, [e.summary for e in self._entries], self._source_names)
        tiled = {o.item for o in outputs if o.tile is not None}
        self._rows = [r for r in self._rows if r.tile is None or r.entry in tiled]

        right = Qt.AlignRight
        n_existing = len(self._existing)
        self._table.blockSignals(True)
        try:
            # 既存Sourceの行（先頭）は__init__で作ったまま残し、新規分の行だけ作り直す
            # （既存が数千件あると、毎回作り直すだけで切り替えが目に見えて遅くなる）
            self._table.setRowCount(n_existing)
            self._table.setRowCount(len(self._rows))
            for row in range(n_existing, len(self._rows)):
                r = self._rows[row]
                entry = self._entries[r.entry]
                if r.tile is None:
                    s = entry.summary
                    file_item = _item(entry.path.name)
                    file_item.setToolTip(str(entry.path))
                    self._table.setItem(row, _COL_FILE, file_item)
                    self._table.setItem(row, _COL_POINTS, _item(
                        "—" if s.n_points is None else f"{s.n_points:,}", align=right))
                    self._table.setItem(row, _COL_SIZE,
                                        _item(format_file_size(s.size_bytes), align=right))
                    self._table.setItem(row, _COL_ARROW, self._arrow_item())
                    self._table.setItem(row, _COL_NAME, _item(entry.name, editable=True))
                else:
                    col_no, row_no = tile_position(r.tile, items[r.entry].grid)
                    self._table.setItem(row, _COL_FILE, _item(
                        f"      col {col_no}, row {row_no}", color=_COLOR_DIM))
                    self._table.setItem(row, _COL_POINTS, _item(""))
                    self._table.setItem(row, _COL_SIZE, _item(""))
                    self._table.setItem(row, _COL_ARROW, self._arrow_item())
                    self._table.setItem(row, _COL_NAME, _item(""))
                self._table.setItem(row, _COL_STATUS, _item(""))
        finally:
            self._table.blockSignals(False)

        self._hint.setVisible(not self._entries)
        self._refresh_status(items, outputs)
        self._update_remove_button()

    def _build_existing_rows(self):
        """既存Sourceの行（表の先頭、グレーで編集・選択不可）を作る。ダイアログ中は変わらないので1回だけ。"""
        self._table.blockSignals(True)
        try:
            self._table.setRowCount(len(self._existing))
            for row, name in enumerate(self._existing):
                for col in (_COL_FILE, _COL_POINTS, _COL_SIZE):
                    self._table.setItem(row, col, _item("", selectable=False))
                # 入力が無い（対応元の無い）行なので矢印は出さない
                self._table.setItem(row, _COL_ARROW, self._arrow_item("", selectable=False))
                self._table.setItem(row, _COL_NAME, _item(name, selectable=False, color=_COLOR_DIM))
                self._table.setItem(row, _COL_STATUS,
                                    _item("in project", selectable=False, color=_COLOR_DIM))
        finally:
            self._table.blockSignals(False)

    @staticmethod
    def _arrow_item(text: str = "→", selectable: bool = True) -> QTableWidgetItem:
        item = _item(text, selectable=selectable, align=Qt.AlignHCenter, color=_COLOR_DIM)
        item.setBackground(QBrush(_COLOR_ARROW_BG))
        return item

    # ── 判定の反映 ────────────────────────

    def _on_item_changed(self, item: QTableWidgetItem):
        if item.column() != _COL_NAME:
            return
        r = self._rows[item.row()]
        if r.entry is not None and r.tile is None:
            self._entries[r.entry].name = item.text()
            self._refresh_status()   # 子行の数は名前で変わらないので、作り直さず文字だけ引き直す

    def _outputs(self) -> list[PlannedOutput]:
        return plan_outputs(self._items(), [e.summary for e in self._entries], self._source_names)

    def _refresh_status(self, items: list[ImportItem] | None = None,
                        outputs: list[PlannedOutput] | None = None):
        """全行の名前・問題文・色、件数ラベル、Importボタンの可否を引き直す。
        `_rebuild_table`は計算済みの`items`/`outputs`を渡す（同名判定を二重に回さない）。"""
        if items is None or outputs is None:
            items = self._items()
            outputs = self._outputs()
        by_key = {(o.item, o.tile): o for o in outputs}
        self._table.blockSignals(True)   # 文字・色の変更でitemChangedが再入しないように
        try:
            for row, r in enumerate(self._rows):
                if r.entry is None:
                    continue
                name_item = self._table.item(row, _COL_NAME)
                status_item = self._table.item(row, _COL_STATUS)
                if r.tile is None:
                    out = by_key.get((r.entry, None))
                    if out is not None:   # 分割しないファイル（またはファイルそのものの問題）
                        problem = out.problem
                        status = problem or "Ready"
                    else:                 # 分割するファイルの親行：子行の問題をまとめる
                        n_tiles = items[r.entry].grid.n_tiles
                        n_bad = sum(1 for o in outputs if o.item == r.entry and o.problem)
                        problem = (f"{n_bad} tile name problem{'s' if n_bad != 1 else ''}"
                                   if n_bad else None)
                        if not self._entries[r.entry].name.strip():
                            problem = "Name is empty"
                        status = problem or f"Split into up to {n_tiles} tiles"
                    name_item.setForeground(QBrush(_COLOR_BAD if problem else _COLOR_TEXT))
                    name_item.setToolTip(problem or "Double-click to rename (no '.')")
                else:
                    out = by_key[(r.entry, r.tile)]
                    problem = out.problem
                    status = problem or "Ready"
                    name_item.setText(out.name)
                    name_item.setForeground(QBrush(_COLOR_BAD if problem else _COLOR_TEXT))
                    name_item.setToolTip(problem or "")
                status_item.setText(status)
                status_item.setForeground(QBrush(_COLOR_BAD if problem else _COLOR_OK))
                status_item.setToolTip(problem or "")
        finally:
            self._table.blockSignals(False)
        problems = [o.problem for o in outputs]
        self._count_text = format_import_count(
            len(items), len(outputs), sum(p is not None for p in problems),
            any(it.grid is not None for it in items))
        self._can_import = can_import(problems)
        self._update_pending_state()

    def _update_pending_state(self):
        """Recalculate/Importの可否と件数ラベルを、Tile sizeの未反映の有無に合わせる。"""
        pending = self._tile_size_pending()
        self._recalc_btn.setEnabled(pending)
        self._import_btn.setEnabled(self._can_import and not pending)
        self._count_label.setText(
            "Tile size changed — press Recalculate to update the list." if pending
            else self._count_text)

    def _update_remove_button(self):
        self._remove_btn.setEnabled(any(
            self._rows[i.row()].entry is not None
            for i in self._table.selectionModel().selectedRows()))

    # ── 結果 ────────────────────────

    def import_plan(self) -> list[ImportItem]:
        """`ImportItem`の一覧を表の順に返す。名前は前後の空白を落とす。"""
        return [ImportItem(it.path, it.name.strip(), it.grid) for it in self._items()]

    def accept(self):
        # ボタンの有効/無効は編集の確定ごとに引き直しているが、念のため最後にもう一度確かめる
        if self._tile_size_pending():
            self._update_pending_state()
            return
        if not can_import([o.problem for o in self._outputs()]):
            self._refresh_status()
            return
        super().accept()

    @staticmethod
    def get_import_plan(parent, source_names: dict[int, str]) -> list[ImportItem] | None:
        dialog = ImportDialog(parent, source_names)
        try:
            if dialog.exec_() == QDialog.Accepted:
                return dialog.import_plan()
            return None
        finally:
            dialog.deleteLater()   # 親付きのままだと閉じても窓が残る（GDI/USERハンドルの消費）
