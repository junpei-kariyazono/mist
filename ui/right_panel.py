"""
right_panel.py
===============
右サイドパネル（最小構成）。
- ソースファイル一覧（表示/非表示・色変更）
- 個体一覧（表示/非表示・色変更）
- 出力（個体ごと／ソースごと）

ソースファイル一覧と個体一覧はQSplitterで区切られており、ドラッグで縦スペースの
配分を調整できる。

関数一覧：
──────────────────────────────────────
[内部処理：UI構築（RightPanel内部）]
RightPanel._setup_ui          ：　パネル全体のレイアウト構築
RightPanel._make_source_section：　ソースファイル一覧セクションの作成
RightPanel._make_tree_section ：　個体一覧セクションの作成
RightPanel._make_export_group ：　出力グループの作成

[シグナル]
sig_source_visibility   ：　ソースの表示/非表示切り替え (source_id, visible)
sig_source_color_changed：　ソースの色見本クリックで色を変更 (source_id, color)
sig_source_lock_changed ：　ソースのロック状態切り替え (source_id, locked)
sig_tree_visibility     ：　個体の表示/非表示切り替え (tree_id, visible)
sig_tree_color_changed  ：　個体の色見本クリックで色を変更 (tree_id, color)
sig_tree_lock_changed   ：　個体のロック状態切り替え (tree_id, locked)
sig_export_points       ：　ソース(未分類点ID=0)・個体の点群をLAS出力

[公開API（MistAppから呼ばれる、状態更新用）]
RightPanel.update_sources  ：　ソースファイル一覧のロック/表示トグル（+色見本+未分類割合）を再構築
RightPanel.update_tree_list：　個体一覧のロック/表示トグル（+色見本）を再構築
RightPanel.set_highlight   ：　外部（Identify）からハイライト対象を設定し行背景を同期
"""

from __future__ import annotations

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea,
    QSplitter, QFrame,
)
from PyQt5.QtCore import Qt, pyqtSignal

from ui.widgets import _make_separator, _ColorSwatch, _show_palette_popup, _make_list_row, _clear_layout, _EyeToggle, _LockToggle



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
    sig_export_points         = pyqtSignal()           # ソース(未分類点)・個体をLAS出力
    sig_source_all_visible    = pyqtSignal(bool)       # True=全表示, False=全非表示
    sig_tree_all_visible      = pyqtSignal(bool)       # True=全表示, False=全非表示

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(220)
        self._highlighted_source_id: int | None = None
        self._highlighted_tree_id: int | None = None
        self._source_rows: dict[int, QWidget] = {}
        self._tree_rows: dict[int, QWidget] = {}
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

        layout.addWidget(_make_separator())

        # ── 個体出力 ──
        layout.addWidget(self._make_export_group())

    def _make_source_section(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)

        v.addWidget(QLabel("ソースファイル"))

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
        progress_lbl = QLabel("Progress")
        progress_lbl.setStyleSheet("color: #888; padding-right: 4px;")
        h.addWidget(progress_lbl)
        v.addWidget(header)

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

    def _make_tree_section(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)

        v.addWidget(QLabel("個体一覧"))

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

    def _make_export_group(self) -> QWidget:
        group = QWidget()
        layout = QVBoxLayout(group)
        lbl = QLabel("出力")
        lbl.setStyleSheet("font-weight: bold; color: #aaa; font-size: 10px;")
        layout.addWidget(lbl)

        btn_export = QPushButton("点群をLAS出力")
        btn_export.clicked.connect(self.sig_export_points.emit)
        layout.addWidget(btn_export)

        return group

    # ──────────────────────────────────────
    # 一覧の更新
    # ──────────────────────────────────────

    def update_sources(self, source_names: dict[int, str], source_colors: dict[int, list[float]],
                        unclassified_pct: dict[int, float], source_locked: dict[int, bool],
                        source_visible: dict[int, bool] | None = None):
        _clear_layout(self._source_layout)
        self._source_rows = {}
        for source_id, name in source_names.items():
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
            pct_text = f"{unclassified_pct.get(source_id, 0):.0f}%"
            row = _make_list_row(lock, toggle, name, swatch, extra_text=pct_text,
                                  on_name_click=lambda sid=source_id: self._on_source_name_clicked(sid))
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

    def set_highlight(self, source_id: int | None, tree_id: int | None):
        """外部（Identify）からハイライト対象を設定し、両リストの行背景を同期する。

        source/tree は排他（同時に1つだけ）。名前クリックのトグル判定と整合させるため
        内部の _highlighted_source_id/_tree_id も更新する。
        """
        self._highlighted_source_id = source_id
        self._highlighted_tree_id = tree_id
        self._apply_row_highlight(self._source_rows, self._highlighted_source_id)
        self._apply_row_highlight(self._tree_rows, self._highlighted_tree_id)

    def _apply_row_highlight(self, rows: dict, highlighted_id: int | None):
        for rid, row in rows.items():
            row.setStyleSheet("background-color: #2d3d2d;" if rid == highlighted_id else "")
