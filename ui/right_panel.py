"""
right_panel.py
===============
右サイドパネル（最小構成）。
- ソースファイル一覧（表示/非表示・色変更・ロード/アンロード）
- 個体一覧（表示/非表示・色変更・ロード/アンロード）

一覧には project.json に載っている**全ての**ソース・個体が並ぶ（未ロードのものも含む）。
未ロードの行は文字色を落として区別し、行の右クリックメニューからロード/アンロードする。
（プロジェクトパネルとロード済みパネルの2グループ構成はフェーズ3、設計書 §11.1）

点群のLAS出力ボタンは ui/left_panel.py の LeftPanel（Import LASの下）にある。

ソースファイル一覧と個体一覧はQSplitterで区切られており、ドラッグで縦スペースの
配分を調整できる。

関数一覧：
──────────────────────────────────────
[内部処理：UI構築（RightPanel内部）]
RightPanel._setup_ui          ：　パネル全体のレイアウト構築
RightPanel._make_source_section：　ソースファイル一覧セクションの作成
RightPanel._make_tree_section ：　個体一覧セクションの作成

[シグナル]
sig_source_visibility   ：　ソースの表示/非表示切り替え (source_id, visible)
sig_source_color_changed：　ソースの色見本クリックで色を変更 (source_id, color)
sig_source_lock_changed ：　ソースのロック状態切り替え (source_id, locked)
sig_tree_visibility     ：　個体の表示/非表示切り替え (tree_id, visible)
sig_tree_color_changed  ：　個体の色見本クリックで色を変更 (tree_id, color)
sig_tree_lock_changed   ：　個体のロック状態切り替え (tree_id, locked)
sig_source_load_requested：　ソースのロード/アンロード要求 (source_id, load)
sig_tree_load_requested  ：　個体のロード/アンロード要求 (tree_id, load)

[公開API（MistAppから呼ばれる、状態更新用）]
RightPanel.update_sources  ：　ソースファイル一覧のロック/表示トグル（+色見本+未分類割合）を再構築
RightPanel.update_tree_list：　個体一覧のロック/表示トグル（+色見本）を再構築
RightPanel.set_highlight   ：　外部（Identify）からハイライト対象を設定し行背景を同期
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QScrollArea,
    QSplitter, QFrame, QMenu,
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor

from ui.widgets import _make_separator, _ColorSwatch, _show_palette_popup, _make_list_row, _clear_layout, _EyeToggle, _LockToggle, _ClickableLabel, _load_svg_icon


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
    sig_source_load_requested = pyqtSignal(int, bool)  # (source_id, True=ロード/False=アンロード)
    sig_tree_load_requested   = pyqtSignal(int, bool)  # (tree_id,   True=ロード/False=アンロード)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(180)
        self.setMaximumWidth(500)
        self._highlighted_source_id: int | None = None
        self._highlighted_tree_id: int | None = None
        self._source_rows: dict[int, QWidget] = {}
        self._tree_rows: dict[int, QWidget] = {}
        self._source_loaded: dict[int, bool] = {}   # 未ロード行の淡色表示とメニュー内容に使う
        self._tree_loaded: dict[int, bool] = {}
        self._source_sort_field: str = "name"  # "name" / "metric"
        self._source_sort_ascending: bool = True
        self._last_source_args: tuple | None = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(8, 8, 8, 8)

        splitter = QSplitter(Qt.Vertical)
        splitter.addWidget(self._make_source_section())
        splitter.addWidget(self._make_tree_section())
        splitter.setSizes([400, 400])
        layout.addWidget(splitter, stretch=1)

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
        self._source_name_header = _ClickableLabel("Name")
        self._source_name_header.setStyleSheet("color: #ccc;")
        self._source_name_header.clicked.connect(self._on_source_name_header_clicked)
        h.addWidget(self._source_name_header, 1)
        self._source_metric_header = _ClickableLabel("Prog.")
        self._source_metric_header.setStyleSheet("color: #ccc; padding-right: 4px;")
        self._source_metric_header.clicked.connect(self._on_source_metric_header_clicked)
        h.addWidget(self._source_metric_header)
        v.addWidget(header)
        v.addWidget(_make_separator())
        self._update_source_header_labels()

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

    def _update_source_header_labels(self):
        arrow = " ▴" if self._source_sort_ascending else " ▾"
        name_text = "Name" + (arrow if self._source_sort_field == "name" else "")
        metric_text = "Prog." + (arrow if self._source_sort_field == "metric" else "")
        self._source_name_header.setText(name_text)
        self._source_metric_header.setText(metric_text)

    def _on_source_name_header_clicked(self):
        if self._source_sort_field == "name":
            self._source_sort_ascending = not self._source_sort_ascending
        else:
            self._source_sort_field = "name"
            self._source_sort_ascending = True
        self._resort_sources()

    def _on_source_metric_header_clicked(self):
        if self._source_sort_field == "metric":
            self._source_sort_ascending = not self._source_sort_ascending
        else:
            self._source_sort_field = "metric"
            self._source_sort_ascending = True
        self._resort_sources()

    def _resort_sources(self):
        self._update_source_header_labels()
        if self._last_source_args is not None:
            self.update_sources(*self._last_source_args)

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

    # ──────────────────────────────────────
    # 一覧の更新
    # ──────────────────────────────────────

    def update_sources(self, source_names: dict[int, str], source_colors: dict[int, list[float]],
                        unclassified_pct: dict[int, float], source_locked: dict[int, bool],
                        source_visible: dict[int, bool] | None = None,
                        source_loaded: dict[int, bool] | None = None):
        """ソース一覧を再構築する。

        source_names には project.json 上の全ソースが入る（未ロードのものも含む）。
        source_loaded が未ロードを示す行は淡色で表示し、右クリックメニューの項目も切り替える。
        """
        self._last_source_args = (source_names, source_colors, unclassified_pct, source_locked,
                                   source_visible, source_loaded)
        self._source_loaded = dict(source_loaded) if source_loaded is not None else {}
        _clear_layout(self._source_layout)
        self._source_rows = {}
        if self._source_sort_field == "metric":
            metric_key = lambda sid: unclassified_pct.get(sid, 0)
            ordered_ids = sorted(source_names.keys(), key=metric_key,
                                  reverse=not self._source_sort_ascending)
        else:
            ordered_ids = sorted(source_names.keys(), key=lambda sid: Path(source_names[sid]).stem,
                                  reverse=not self._source_sort_ascending)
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
            metric_text = "Done" if pct == 0 else f"{pct:.1f}%"
            display_name = Path(name).stem
            row = _make_list_row(lock, toggle, display_name, swatch, extra_text=metric_text,
                                  on_name_click=lambda sid=source_id: self._on_source_name_clicked(sid))
            row.setContextMenuPolicy(Qt.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda pos, sid=source_id, r=row: self._show_load_menu(
                    r, pos, self._source_loaded.get(sid, False),
                    lambda load: self.sig_source_load_requested.emit(sid, load),
                )
            )
            self._source_rows[source_id] = row
            self._source_layout.addWidget(row)
        self._apply_row_highlight(self._source_rows, self._highlighted_source_id,
                                   self._source_loaded)
        self._source_layout.addStretch()

    def update_tree_list(self, tree_names: dict[int, str], tree_colors: dict[int, list[float]],
                          tree_locked: dict[int, bool], tree_visible: dict[int, bool] | None = None,
                          tree_loaded: dict[int, bool] | None = None):
        """個体一覧を再構築する。

        tree_names には project.json 上の全個体が入る（未ロードのものも含む）。
        tree_loaded が未ロードを示す行は淡色で表示し、右クリックメニューの項目も切り替える。
        """
        self._tree_loaded = dict(tree_loaded) if tree_loaded is not None else {}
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
            row.setContextMenuPolicy(Qt.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda pos, tid=tree_id, r=row: self._show_load_menu(
                    r, pos, self._tree_loaded.get(tid, False),
                    lambda load: self.sig_tree_load_requested.emit(tid, load),
                )
            )
            self._tree_rows[tree_id] = row
            self._tree_layout.addWidget(row)
        self._apply_row_highlight(self._tree_rows, self._highlighted_tree_id, self._tree_loaded)
        self._tree_layout.addStretch()

    def _show_load_menu(self, row: QWidget, pos, loaded: bool, on_chosen):
        """行の右クリックメニュー（ロード / アンロード）。

        作り込みはフェーズ3（設計書 §11.2 のプロジェクトパネル）で行う。ここでは
        遅延ロードの動作確認ができる最小限の導線だけを用意する。
        """
        menu = QMenu(self)
        action = menu.addAction("アンロード" if loaded else "ロード")
        if menu.exec_(row.mapToGlobal(pos)) is action:
            on_chosen(not loaded)

    def _on_source_name_clicked(self, sid: int):
        if self._highlighted_source_id == sid:
            self._highlighted_source_id = None
            self.sig_source_highlighted.emit(-1)
        else:
            self._highlighted_source_id = sid
            self._highlighted_tree_id = None
            self.sig_source_highlighted.emit(sid)
        self._refresh_row_styles()

    def _on_tree_name_clicked(self, tid: int):
        if self._highlighted_tree_id == tid:
            self._highlighted_tree_id = None
            self.sig_tree_highlighted.emit(-1)
        else:
            self._highlighted_tree_id = tid
            self._highlighted_source_id = None
            self.sig_tree_highlighted.emit(tid)
        self._refresh_row_styles()

    def set_highlight(self, source_id: int | None, tree_id: int | None):
        """外部（Identify）からハイライト対象を設定し、両リストの行背景を同期する。

        source/tree は排他（同時に1つだけ）。名前クリックのトグル判定と整合させるため
        内部の _highlighted_source_id/_tree_id も更新する。
        """
        self._highlighted_source_id = source_id
        self._highlighted_tree_id = tree_id
        self._refresh_row_styles()

    def _refresh_row_styles(self):
        self._apply_row_highlight(self._source_rows, self._highlighted_source_id,
                                   self._source_loaded)
        self._apply_row_highlight(self._tree_rows, self._highlighted_tree_id, self._tree_loaded)

    def _apply_row_highlight(self, rows: dict, highlighted_id: int | None,
                              loaded: dict[int, bool] | None = None):
        """行のスタイル（ハイライト背景・未ロードの淡色）を1箇所で組み立てる。"""
        for rid, row in rows.items():
            style = "background-color: #2d3d2d;" if rid == highlighted_id else ""
            if loaded is not None and not loaded.get(rid, True):
                style += "color: #777;"
            row.setStyleSheet(style)
