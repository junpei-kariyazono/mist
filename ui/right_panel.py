"""
right_panel.py
===============
右サイドパネル（最小構成）。
- ソースファイル一覧（表示/非表示・色変更）
- 個体一覧（表示/非表示・色変更）
- Remain一覧（読み取り専用の内訳+一括表示トグル）

点群のLAS出力ボタンは ui/left_panel.py の LeftPanel（Import LASの下）にある。

ソースファイル一覧と個体一覧はQSplitterで区切られており、ドラッグで縦スペースの
配分を調整できる。

関数一覧：
──────────────────────────────────────
[内部処理：UI構築（RightPanel内部）]
RightPanel._setup_ui          ：　パネル全体のレイアウト構築
RightPanel._make_source_section：　ソースファイル一覧セクションの作成
RightPanel._make_tree_section ：　個体一覧セクションの作成
RightPanel._make_remain_section：　Remainセクション（読み取り専用の内訳一覧）の作成

[シグナル]
sig_source_visibility   ：　ソースの表示/非表示切り替え (source_id, visible)
sig_source_color_changed：　ソースの色見本クリックで色を変更 (source_id, color)
sig_source_lock_changed ：　ソースのロック状態切り替え (source_id, locked)
sig_tree_visibility     ：　個体の表示/非表示切り替え (tree_id, visible)
sig_tree_color_changed  ：　個体の色見本クリックで色を変更 (tree_id, color)
sig_tree_lock_changed   ：　個体のロック状態切り替え (tree_id, locked)
sig_source_transfer_remain：　ソース行の右クリックメニューから未分類点をremainへ移動 (source_id)
sig_remain_visibility   ：　remain（範囲外）点群の表示/非表示を一括切り替え (visible)
sig_remain_near_visibility：　remain（近傍）点群の表示/非表示を一括切り替え (visible)
sig_remain_revert       ：　Remain行の右クリックメニューからremain点を未分類に戻す (source_id)
sig_remain_highlighted  ：　Remain行のハイライト対象を3Dビューに伝える (≥1=ハイライト, -1=解除)
sig_target_source_changed：　Targetセクションでターゲットに選んだ source_id（Targetは常にSource）
sig_show_distance_table_clicked：　Sourceセクションの「詳細」ボタン押下（計算ボタンは
                                  DistanceTableDialog側にある。詳しくはmain.pyを参照）
sig_extract_remain_neighbors_clicked：　Remainセクションの「抽出」ボタン押下（しきい値[m]）

[公開API（MistAppから呼ばれる、状態更新用）]
RightPanel.update_sources  ：　ソースファイル一覧のロック/表示トグル（+色見本+未分類割合）を再構築
RightPanel.update_tree_list：　個体一覧のロック/表示トグル（+色見本）を再構築
RightPanel.update_remain   ：　Remainセクション（ソース別の近傍/範囲外件数の内訳+一括表示トグル×2）を再構築
RightPanel.set_highlight   ：　外部（Identify）からハイライト対象を設定し行背景を同期
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QScrollArea, QPushButton, QDoubleSpinBox,
    QSplitter, QFrame, QMenu, QComboBox,
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen

from ui.widgets import _make_separator, _ColorSwatch, _show_palette_popup, _make_list_row, _clear_layout, _EyeToggle, _LockToggle, _ClickableRow, _load_svg_icon, _stretch_name_label

REMAIN_COLOR = [0.5, 0.5, 0.5]  # remain（範囲外）の固定色（main.pyのREMAIN_COLORと一致させる）
REMAIN_NEAR_COLOR = [1.0, 0.55, 0.0]  # remain（近傍）の固定色（main.pyのREMAIN_NEAR_COLORと一致させる）


class _DiagonalSeparator(QWidget):
    """Remainヘッダーの凡例間に入れる斜めの区切り線。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(10, 16)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#666"), 1))
        w, h = self.width(), self.height()
        p.drawLine(w - 2, 2, 2, h - 2)  # 右上→左下


def _format_point_count(n: int) -> str:
    """点数を "pt" 単位で表示する。1,000以上はk、1,000,000以上はMで丸める（小数1桁）。"""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M pt"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k pt"
    return f"{n} pt"


def _section_label(text: str, icon_filename: str | None = None) -> QWidget:
    """セクション見出し用のウィジェット。アイコン（任意）＋テキストを横並びにし、
    背景色を付けて本文行と視覚的に区別する。"""
    container = QWidget()
    container.setStyleSheet("background-color: #333;")
    h = QHBoxLayout(container)
    h.setContentsMargins(6, 4, 6, 4)
    h.setSpacing(4)
    if icon_filename is not None:
        icon_lbl = QLabel()
        icon_lbl.setPixmap(_load_svg_icon(icon_filename, QColor("#ccc"), size=14).pixmap(14, 14))
        h.addWidget(icon_lbl)
    text_lbl = QLabel(text)
    text_lbl.setStyleSheet("font-weight: bold; color: #ccc;")
    h.addWidget(text_lbl)
    h.addStretch()
    return container


def _group_header(text: str, trailing: QWidget | None = None) -> QWidget:
    """セクション内のサブグループ見出し。薄色キャプション（＋任意で右寄せウィジェット）の
    行と区切り線を縦に並べ、グループ同士を上下に分ける。"""
    container = QWidget()
    v = QVBoxLayout(container)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(2)
    row = QWidget()
    h = QHBoxLayout(row)
    h.setContentsMargins(2, 0, 2, 0)
    h.setSpacing(4)
    caption = QLabel(text)
    caption.setStyleSheet("color: #888; font-size: 10px;")
    h.addWidget(caption)
    h.addStretch()
    if trailing is not None:
        h.addWidget(trailing)
    v.addWidget(row)
    v.addWidget(_make_separator())
    return container


class RightPanel(QWidget):

    # シグナル
    sig_source_visibility    = pyqtSignal(int, bool)   # (source_id, visible)
    sig_source_color_changed = pyqtSignal(int, list)   # (source_id, color[r,g,b])
    sig_source_lock_changed   = pyqtSignal(int, bool)  # (source_id, locked)
    sig_source_highlighted    = pyqtSignal(int)        # ≥1=ハイライト, -1=解除
    sig_tree_visibility       = pyqtSignal(int, bool)  # (tree_id, visible)
    sig_tree_color_changed    = pyqtSignal(int, list)  # (tree_id, color[r,g,b])
    sig_tree_lock_changed     = pyqtSignal(int, bool)  # (tree_id, locked)
    sig_tree_renamed          = pyqtSignal(int, str)   # (tree_id, new_name)
    sig_tree_highlighted      = pyqtSignal(int)        # ≥1=ハイライト, -1=解除
    sig_source_all_visible    = pyqtSignal(bool)       # True=全表示, False=全非表示
    sig_tree_all_visible      = pyqtSignal(bool)       # True=全表示, False=全非表示
    sig_source_transfer_remain = pyqtSignal(int)       # (source_id) 未分類点をremainへ移動
    sig_remain_visibility      = pyqtSignal(bool)      # remain（範囲外）点群の表示/非表示（一括）
    sig_remain_near_visibility = pyqtSignal(bool)      # remain（近傍）点群の表示/非表示（一括）
    sig_remain_revert          = pyqtSignal(int)       # (source_id) remain点を未分類に戻す
    sig_remain_highlighted     = pyqtSignal(int)       # ≥1=ハイライト, -1=解除
    sig_target_source_changed     = pyqtSignal(int)    # ターゲットに選んだ source_id
    sig_show_distance_table_clicked = pyqtSignal()     # 「詳細」ボタン押下
    sig_extract_remain_neighbors_clicked = pyqtSignal(float)  # 「抽出」ボタン押下（しきい値[m]）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(180)
        self.setMaximumWidth(500)
        self._highlighted_source_id: int | None = None
        self._highlighted_tree_id: int | None = None
        self._highlighted_remain_source_id: int | None = None
        self._target_source_id: int | None = None
        self._source_rows: dict[int, QWidget] = {}
        self._tree_rows: dict[int, QWidget] = {}
        self._remain_rows: dict[int, QWidget] = {}
        self._source_sort_mode: str = "name"  # "name" or "progress"
        self._last_source_args: tuple | None = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(8, 8, 8, 8)

        layout.addWidget(self._make_target_section())

        splitter = QSplitter(Qt.Vertical)
        splitter.addWidget(self._make_source_section())
        splitter.addWidget(self._make_remain_section())
        splitter.addWidget(self._make_tree_section())
        splitter.setSizes([400, 150, 400])
        layout.addWidget(splitter, stretch=1)

    def _make_target_section(self) -> QWidget:
        container = QWidget()
        container.setFixedHeight(48)
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)

        v.addWidget(_section_label("Target", "ti-target.svg"))

        select_row = QWidget()
        select_h = QHBoxLayout(select_row)
        select_h.setContentsMargins(2, 4, 2, 0)
        prefix_lbl = QLabel("Source:")
        prefix_lbl.setStyleSheet("color: #ccc;")
        select_h.addWidget(prefix_lbl)
        # プルダウンで source を直接選択する（先頭は未選択プレースホルダ）。
        self._target_combo = QComboBox()
        self._target_combo.setFocusPolicy(Qt.NoFocus)
        self._target_combo.setCursor(Qt.PointingHandCursor)
        self._target_combo.setStyleSheet(
            "QComboBox { background-color: #2a2a2a; color: #eee; border: 1px solid #555;"
            " border-radius: 3px; padding: 3px 8px; }"
            " QComboBox:focus { border: 1px solid #4a9eff; }"
            " QComboBox QAbstractItemView { background-color: #2a2a2a; color: #eee;"
            " selection-background-color: #4a9eff; }"
        )
        self._target_combo.addItem("unselected", None)  # index 0 = 未選択
        self._target_combo.setCurrentIndex(0)
        self._target_combo.activated.connect(self._on_target_combo_changed)
        select_h.addWidget(self._target_combo, stretch=1)
        v.addWidget(select_row)

        return container

    def _populate_target_combo(self):
        """source 一覧に合わせてプルダウンを再構築する（選択状態は維持）。"""
        source_names = self._last_source_args[0] if self._last_source_args else {}
        self._target_combo.blockSignals(True)
        self._target_combo.clear()
        self._target_combo.addItem("unselected", None)  # index 0 = 未選択
        for sid in sorted(source_names.keys(), key=lambda s: Path(source_names[s]).stem):
            self._target_combo.addItem(Path(source_names[sid]).stem, sid)
        idx = self._target_combo.findData(self._target_source_id)
        if idx < 0:
            idx = 0  # 対象が消えた場合は未選択（index 0）に戻す
            self._target_source_id = None
        self._target_combo.setCurrentIndex(idx)
        self._target_combo.blockSignals(False)

    def _on_target_combo_changed(self, index: int):
        source_id = self._target_combo.itemData(index)
        if source_id is None:  # unselected 項目を選んでも何もしない
            return
        self._target_source_id = source_id
        self.sig_target_source_changed.emit(source_id)

    def reset_target(self):
        """プロジェクト再読み込み/LASインポート時にターゲット選択をクリアする。"""
        self._target_source_id = None
        self._target_combo.blockSignals(True)
        self._target_combo.setCurrentIndex(0)  # unselected
        self._target_combo.blockSignals(False)

    def _make_source_section(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)

        title_row = QWidget()
        title_h = QHBoxLayout(title_row)
        title_h.setContentsMargins(0, 0, 0, 0)
        title_h.setSpacing(0)
        title_h.addWidget(_section_label("Source", "ti-cloud.svg"), stretch=1)
        self._details_btn = QPushButton()
        self._details_btn.setFlat(True)
        self._details_btn.setFixedSize(22, 22)
        self._details_btn.setIcon(_load_svg_icon("ti-table.svg", QColor("#ccc"), size=14))
        self._details_btn.setCursor(Qt.PointingHandCursor)
        self._details_btn.setStyleSheet("background-color: #333; border: none;")
        self._details_btn.setToolTip("詳細")
        self._details_btn.clicked.connect(self.sig_show_distance_table_clicked.emit)
        title_h.addWidget(self._details_btn)
        self._source_sort_btn = QPushButton()
        self._source_sort_btn.setFlat(True)
        self._source_sort_btn.setFixedSize(22, 22)
        self._source_sort_btn.setIcon(_load_svg_icon("ti-arrows-sort.svg", QColor("#ccc"), size=14))
        self._source_sort_btn.setCursor(Qt.PointingHandCursor)
        self._source_sort_btn.setStyleSheet("background-color: #333; border: none;")
        self._source_sort_btn.setToolTip("表示順を変更")
        self._source_sort_btn.clicked.connect(self._show_source_sort_menu)
        title_h.addWidget(self._source_sort_btn)
        v.addWidget(title_row)

        header = QWidget()
        h = QHBoxLayout(header)
        h.setContentsMargins(2, 0, 0, 0)
        h.setSpacing(4)
        lock_ph = QWidget()
        lock_ph.setFixedSize(20, 20)
        h.addWidget(lock_ph)
        self._source_eye_all = _EyeToggle(checked=True)
        self._source_eye_all.toggled.connect(self.sig_source_all_visible.emit)
        h.addWidget(self._source_eye_all)
        swatch_ph = QWidget()
        swatch_ph.setFixedSize(14, 14)
        h.addWidget(swatch_ph)
        h.addStretch()
        progress_lbl = QLabel("Prog.")
        progress_lbl.setStyleSheet("color: #ccc; padding-right: 4px;")
        h.addWidget(progress_lbl)
        v.addWidget(header)
        v.addWidget(_make_separator())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self._source_container = QWidget()
        self._source_layout = QVBoxLayout(self._source_container)
        self._source_layout.setSpacing(2)
        self._source_layout.setContentsMargins(2, 2, 2, 2)
        scroll.setWidget(self._source_container)
        v.addWidget(scroll)

        return container

    def _show_source_sort_menu(self):
        menu = QMenu(self)
        name_action = menu.addAction("Name")
        name_action.setCheckable(True)
        name_action.setChecked(self._source_sort_mode == "name")
        progress_action = menu.addAction("Prog.")
        progress_action.setCheckable(True)
        progress_action.setChecked(self._source_sort_mode == "progress")

        def _select(mode: str):
            if self._source_sort_mode != mode:
                self._source_sort_mode = mode
                if self._last_source_args is not None:
                    self.update_sources(*self._last_source_args)

        name_action.triggered.connect(lambda: _select("name"))
        progress_action.triggered.connect(lambda: _select("progress"))
        menu.exec_(self._source_sort_btn.mapToGlobal(self._source_sort_btn.rect().bottomLeft()))

    def _make_tree_section(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)

        v.addWidget(_section_label("Tree", "ti-tree.svg"))

        header = QWidget()
        h = QHBoxLayout(header)
        h.setContentsMargins(2, 0, 0, 0)
        h.setSpacing(4)
        lock_ph = QWidget()
        lock_ph.setFixedSize(20, 20)
        h.addWidget(lock_ph)
        self._tree_eye_all = _EyeToggle(checked=True)
        self._tree_eye_all.toggled.connect(self.sig_tree_all_visible.emit)
        h.addWidget(self._tree_eye_all)
        swatch_ph = QWidget()
        swatch_ph.setFixedSize(14, 14)
        h.addWidget(swatch_ph)
        h.addStretch()
        v.addWidget(header)
        v.addWidget(_make_separator())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self._tree_container = QWidget()
        self._tree_layout = QVBoxLayout(self._tree_container)
        self._tree_layout.setSpacing(2)
        self._tree_layout.setContentsMargins(2, 2, 2, 2)
        scroll.setWidget(self._tree_container)
        v.addWidget(scroll)

        return container

    def _make_remain_section(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)

        v.addWidget(_section_label("Remain", "ti-cloud-question.svg"))

        # ── content グループ: ソース別件数一覧（読み取り専用の表示）＋合計 ──
        self._remain_total_lbl = QLabel(_format_point_count(0))
        self._remain_total_lbl.setStyleSheet("color: #ccc; padding-right: 4px;")
        v.addWidget(_group_header("content", trailing=self._remain_total_lbl))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self._remain_container = QWidget()
        self._remain_layout = QVBoxLayout(self._remain_container)
        self._remain_layout.setSpacing(2)
        self._remain_layout.setContentsMargins(2, 2, 2, 2)
        scroll.setWidget(self._remain_container)
        v.addWidget(scroll)

        # ── range clip グループ: 表示/非表示トグル（2 段）＋範囲指定＋抽出 ──
        v.addWidget(_group_header("range clip"))

        # 近傍(-2)/範囲外(-1)それぞれに独立した表示トグルを 2 段（Near 上段 / Far 下段）で置く。
        self._remain_near_eye = _EyeToggle(checked=True)
        self._remain_near_eye.toggled.connect(self.sig_remain_near_visibility.emit)
        self._remain_eye = _EyeToggle(checked=True)
        self._remain_eye.toggled.connect(self.sig_remain_visibility.emit)
        for eye, color, label in (
            (self._remain_near_eye, REMAIN_NEAR_COLOR, "Near"),
            (self._remain_eye, REMAIN_COLOR, "Far"),
        ):
            toggle_row = QWidget()
            th = QHBoxLayout(toggle_row)
            th.setContentsMargins(2, 0, 0, 0)
            th.setSpacing(4)
            th.addWidget(eye)
            legend = QWidget()
            legend.setFixedSize(10, 10)
            r, g, b = (int(c * 255) for c in color)
            legend.setStyleSheet(f"background-color: rgb({r},{g},{b}); border-radius: 2px;")
            th.addWidget(legend)
            legend_lbl = QLabel(label)
            legend_lbl.setStyleSheet("color: #ccc;")
            th.addWidget(legend_lbl)
            th.addStretch()
            v.addWidget(toggle_row)

        # 範囲指定スピン＋抽出ボタンをグループ最下部の操作行にまとめる。
        self._remain_threshold_spin = QDoubleSpinBox()
        self._remain_threshold_spin.setRange(0.0, 1000.0)
        self._remain_threshold_spin.setDecimals(2)
        self._remain_threshold_spin.setSingleStep(0.1)
        self._remain_threshold_spin.setValue(1.0)
        self._remain_threshold_spin.setSuffix(" m")
        self._remain_threshold_spin.setFixedWidth(80)
        self._remain_threshold_spin.setStyleSheet(
            "background-color: #333; color: #ccc; border: none; padding: 2px;"
        )
        self._extract_btn = QPushButton("Extract")
        self._extract_btn.setFocusPolicy(Qt.NoFocus)  # 左パネルのApply等と同じデフォルトボタンスタイル
        self._extract_btn.clicked.connect(
            lambda: self.sig_extract_remain_neighbors_clicked.emit(self._remain_threshold_spin.value())
        )
        bottom_row = QWidget()
        bottom_h = QHBoxLayout(bottom_row)
        bottom_h.setContentsMargins(2, 2, 2, 0)
        bottom_h.setSpacing(4)
        range_lbl = QLabel("Range")
        range_lbl.setStyleSheet("color: #ccc;")
        bottom_h.addWidget(range_lbl)                     # 範囲指定の意味を示すラベル
        bottom_h.addWidget(self._remain_threshold_spin)   # 範囲指定
        bottom_h.addWidget(self._extract_btn, stretch=1)  # 抽出（残り幅いっぱい）
        v.addWidget(bottom_row)

        return container

    # ──────────────────────────────────────
    # 一覧の更新
    # ──────────────────────────────────────

    def update_sources(self, source_names: dict[int, str], source_colors: dict[int, list[float]],
                        unclassified_pct: dict[int, float], source_locked: dict[int, bool],
                        source_visible: dict[int, bool] | None = None):
        self._last_source_args = (source_names, source_colors, unclassified_pct, source_locked, source_visible)
        self._populate_target_combo()
        _clear_layout(self._source_layout)
        self._source_rows = {}
        if self._source_sort_mode == "progress":
            ordered_ids = sorted(
                source_names.keys(),
                key=lambda sid: unclassified_pct.get(sid, 0), reverse=True,
            )
        else:
            ordered_ids = sorted(source_names.keys(), key=lambda sid: Path(source_names[sid]).stem)
        for source_id in ordered_ids:
            name = source_names[source_id]
            lock = _LockToggle(checked=source_locked.get(source_id, False))
            lock.toggled.connect(
                lambda checked, sid=source_id: self.sig_source_lock_changed.emit(sid, checked)
            )
            vis = source_visible.get(source_id, True) if source_visible is not None else True
            toggle = _EyeToggle(checked=vis)
            toggle.toggled.connect(
                lambda checked, sid=source_id: self.sig_source_visibility.emit(sid, checked)
            )
            swatch = _ColorSwatch(source_colors[source_id])
            swatch.clicked.connect(
                lambda sid=source_id, sw=swatch, cur=source_colors[source_id]: _show_palette_popup(
                    sw, lambda c: self.sig_source_color_changed.emit(sid, c), current=cur
                )
            )
            pct = unclassified_pct.get(source_id, 0)
            pct_text = f"{pct:.0f}%"
            display_name = Path(name).stem
            row = _make_list_row(lock, toggle, display_name, swatch, extra_text=pct_text,
                                  on_name_click=lambda sid=source_id: self._on_source_name_clicked(sid))
            row.setContextMenuPolicy(Qt.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda pos, sid=source_id, r=row, p=pct: self._show_source_context_menu(r, pos, sid, p)
            )
            self._source_rows[source_id] = row
            self._source_layout.addWidget(row)
        self._apply_row_highlight(self._source_rows, self._highlighted_source_id)
        self._source_layout.addStretch()

    def update_tree_list(self, tree_names: dict[int, str], tree_colors: dict[int, list[float]],
                          tree_locked: dict[int, bool], tree_visible: dict[int, bool] | None = None):
        _clear_layout(self._tree_layout)
        self._tree_rows = {}
        for tree_id, name in tree_names.items():
            lock = _LockToggle(checked=tree_locked.get(tree_id, False))
            lock.toggled.connect(
                lambda checked, tid=tree_id: self.sig_tree_lock_changed.emit(tid, checked)
            )
            vis = tree_visible.get(tree_id, True) if tree_visible is not None else True
            toggle = _EyeToggle(checked=vis)
            toggle.toggled.connect(
                lambda checked, tid=tree_id: self.sig_tree_visibility.emit(tid, checked)
            )
            swatch = _ColorSwatch(tree_colors[tree_id])
            swatch.clicked.connect(
                lambda tid=tree_id, sw=swatch, cur=tree_colors[tree_id]: _show_palette_popup(
                    sw, lambda c: self.sig_tree_color_changed.emit(tid, c), current=cur
                )
            )
            row = _make_list_row(lock, toggle, name, swatch,
                                  on_name_click=lambda tid=tree_id: self._on_tree_name_clicked(tid),
                                  on_name_change=lambda new, tid=tree_id: self.sig_tree_renamed.emit(tid, new))
            self._tree_rows[tree_id] = row
            self._tree_layout.addWidget(row)
        self._apply_row_highlight(self._tree_rows, self._highlighted_tree_id)
        self._tree_layout.addStretch()

    def update_remain(self, remain_counts: dict[int, int], remain_near_counts: dict[int, int],
                      source_names: dict[int, str], visible: bool, near_visible: bool):
        """Remainセクション（ソース別の近傍/範囲外件数、クリックでハイライト+メニュー）を再構築する。"""
        _clear_layout(self._remain_layout)
        self._remain_rows = {}
        total = 0
        source_ids = sorted(set(remain_counts) | set(remain_near_counts))
        for source_id in source_ids:
            far = remain_counts.get(source_id, 0)
            near = remain_near_counts.get(source_id, 0)
            if far + near <= 0:
                continue
            total += far + near
            name = Path(source_names.get(source_id, str(source_id))).stem
            row = _ClickableRow()
            row_h = QHBoxLayout(row)
            row_h.setContentsMargins(0, 0, 0, 0)
            name_lbl = QLabel(name)
            _stretch_name_label(name_lbl, name)
            row_h.addWidget(name_lbl, 1)
            near_lbl = QLabel(_format_point_count(near))
            nr, ng, nb = (int(c * 255) for c in REMAIN_NEAR_COLOR)
            near_lbl.setStyleSheet(f"color: rgb({nr},{ng},{nb});")
            row_h.addWidget(near_lbl)
            slash_lbl = QLabel("/")
            slash_lbl.setStyleSheet("color: #777;")
            row_h.addWidget(slash_lbl)
            far_lbl = QLabel(_format_point_count(far))
            far_lbl.setStyleSheet("color: #ccc;")
            row_h.addWidget(far_lbl)
            row.clicked.connect(lambda sid=source_id: self._on_remain_row_clicked(sid))
            row.setContextMenuPolicy(Qt.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda pos, sid=source_id, r=row: self._show_remain_context_menu(r, pos, sid)
            )
            self._remain_rows[source_id] = row
            self._remain_layout.addWidget(row)
        self._remain_layout.addStretch()
        self._remain_total_lbl.setText(_format_point_count(total))
        self._apply_row_highlight(self._remain_rows, self._highlighted_remain_source_id)
        for eye, checked in ((self._remain_eye, visible), (self._remain_near_eye, near_visible)):
            eye.blockSignals(True)
            eye.setChecked(checked)
            eye.blockSignals(False)

    def _show_source_context_menu(self, row: QWidget, pos, source_id: int, unclassified_pct: float):
        # どのソースに対するメニューか分かるよう、開く前にハイライトをこの行へ移動する
        # （トグルではなく常にON — 既にハイライト中でも維持し、別ソースのハイライト残りを防ぐ）。
        if self._highlighted_source_id != source_id:
            self._highlighted_source_id = source_id
            self._highlighted_tree_id = None
            self.sig_source_highlighted.emit(source_id)
            self._apply_row_highlight(self._source_rows, self._highlighted_source_id)
            self._apply_row_highlight(self._tree_rows, self._highlighted_tree_id)
            self._clear_remain_highlight()

        menu = QMenu(self)
        action = menu.addAction("未分類点をRemainへ移動")
        action.setEnabled(unclassified_pct > 0)
        action.triggered.connect(lambda: self.sig_source_transfer_remain.emit(source_id))
        menu.exec_(row.mapToGlobal(pos))

    def _on_source_name_clicked(self, sid: int):
        if self._highlighted_source_id == sid:
            self._highlighted_source_id = None
            self.sig_source_highlighted.emit(-1)
        else:
            self._highlighted_source_id = sid
            self._highlighted_tree_id = None
            self.sig_source_highlighted.emit(sid)
        self._apply_row_highlight(self._source_rows, self._highlighted_source_id)
        self._apply_row_highlight(self._tree_rows, self._highlighted_tree_id)
        self._clear_remain_highlight()

    def _on_tree_name_clicked(self, tid: int):
        if self._highlighted_tree_id == tid:
            self._highlighted_tree_id = None
            self.sig_tree_highlighted.emit(-1)
        else:
            self._highlighted_tree_id = tid
            self._highlighted_source_id = None
            self.sig_tree_highlighted.emit(tid)
        self._apply_row_highlight(self._source_rows, self._highlighted_source_id)
        self._apply_row_highlight(self._tree_rows, self._highlighted_tree_id)
        self._clear_remain_highlight()

    def _on_remain_row_clicked(self, source_id: int):
        if self._highlighted_remain_source_id == source_id:
            self._highlighted_remain_source_id = None
            self.sig_remain_highlighted.emit(-1)
        else:
            self._highlighted_remain_source_id = source_id
            self._highlighted_source_id = None
            self._highlighted_tree_id = None
            self.sig_source_highlighted.emit(-1)
            self.sig_tree_highlighted.emit(-1)
            self.sig_remain_highlighted.emit(source_id)
            self._apply_row_highlight(self._source_rows, None)
            self._apply_row_highlight(self._tree_rows, None)
        self._apply_row_highlight(self._remain_rows, self._highlighted_remain_source_id)

    def _show_remain_context_menu(self, row: QWidget, pos, source_id: int):
        # どのソースに対するメニューか分かるよう、開く前にハイライトをこの行へ移動する
        # （_show_source_context_menuと同様、未ハイライトのときだけ強制ONにする）。
        if self._highlighted_remain_source_id != source_id:
            self._highlighted_remain_source_id = source_id
            self._highlighted_source_id = None
            self._highlighted_tree_id = None
            self.sig_source_highlighted.emit(-1)
            self.sig_tree_highlighted.emit(-1)
            self.sig_remain_highlighted.emit(source_id)
            self._apply_row_highlight(self._source_rows, None)
            self._apply_row_highlight(self._tree_rows, None)
            self._apply_row_highlight(self._remain_rows, self._highlighted_remain_source_id)

        menu = QMenu(self)
        action = menu.addAction("未分類に戻す")

        def _revert():
            self._highlighted_remain_source_id = None
            self.sig_remain_highlighted.emit(-1)
            self.sig_remain_revert.emit(source_id)

        action.triggered.connect(_revert)
        menu.exec_(row.mapToGlobal(pos))

    def _clear_remain_highlight(self):
        if self._highlighted_remain_source_id is not None:
            self._highlighted_remain_source_id = None
            self.sig_remain_highlighted.emit(-1)
        self._apply_row_highlight(self._remain_rows, None)

    def set_highlight(self, source_id: int | None, tree_id: int | None):
        """外部（Identify）からハイライト対象を設定し、両リストの行背景を同期する。

        source/tree は排他（同時に1つだけ）。名前クリックのトグル判定と整合させるため
        内部の _highlighted_source_id/_tree_id も更新する。Remainのハイライトも
        リスト表示上は解除する（3D側のRemainハイライト解除は呼び出し元のmain.pyが管理する）。
        """
        self._highlighted_source_id = source_id
        self._highlighted_tree_id = tree_id
        self._apply_row_highlight(self._source_rows, self._highlighted_source_id)
        self._apply_row_highlight(self._tree_rows, self._highlighted_tree_id)
        self._highlighted_remain_source_id = None
        self._apply_row_highlight(self._remain_rows, None)

    def _apply_row_highlight(self, rows: dict, highlighted_id: int | None):
        for rid, row in rows.items():
            row.setStyleSheet("background-color: #2d3d2d;" if rid == highlighted_id else "")
