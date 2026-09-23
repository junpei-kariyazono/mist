"""
height_clip_bar.py
===================
Height Clip の編集用オーバーレイバー（3Dビュー中央下、docs/height_clip_bottom_bar_plan.md §3.2）。

座標計算（値⇔x座標、最近傍ハンドル判定、クランプ）はすべて core/format_utils.py の
純粋関数へ出しており、このファイルには算数を書かない（§5.1・§5.2）。

デバウンス（150ms）は「ドラッグ中は張らない。releaseでは必ずコミットする」
（docs/height_clip_slider_perf_plan.md §4.2）。**「連続ドラッグ中は一度も発火しない」は
事実ではなかった**（マウスを押したまま150ms止めれば発火してしまっていた）ので、
`RangeSlider.is_dragging()`を見て「ドラッグ中はタイマーを張らない」という条件付きの
規則に直した。タイマー本来の役目は、release の来ないキーボード操作（← → Home End）を
拾い上げることだけになる。`HeightClipBar.sig_interaction_started`/`sig_interaction_finished`
は、下部バーの操作中だけ3Dビューを間引き表示（LOD）に落とすための合図
（`ui/scene.py: begin_overlay_interaction`/`end_overlay_interaction`へ中継される）で、
release/timeout/hideEventの3口すべてから必ず`sig_interaction_finished`が出る（冪等）。

クラス一覧：
──────────────────────────────────────
RangeSlider   ：　デュアルハンドルのレンジスライダー（自作QWidget）。描画と入力だけを持ち、
              値の意味（height_range適用のタイミング等）は一切知らない。ドラッグ中かどうかは
              `is_dragging()`で公開する（HeightClipBarのデバウンス条件に使う）
HeightClipBar ：　Zラベル + RangeSlider + Apply/Cancel をまとめたバー本体。
              ドラッグ中の分割再計算を抑えるデバウンス（150ms、§4.2）もここが持つ
"""

from __future__ import annotations

from PyQt5.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QSizePolicy
from PyQt5.QtCore import Qt, QRectF, QTimer, pyqtSignal
from PyQt5.QtGui import QPainter, QColor, QFontMetrics

from core.format_utils import clamp_handles, nearest_handle, slider_value_at, slider_x_at

_DEBOUNCE_MS = 150

_GROOVE_COLOR = QColor("#2d2d2d")
_BAND_COLOR = QColor("#4a9eff")
_HANDLE_COLOR = QColor("#ddd")
_GROOVE_HEIGHT = 6
_HANDLE_WIDTH = 10
_TRACK_MARGIN = _HANDLE_WIDTH / 2.0 + 1.0  # ハンドルが端まで欠けずに描けるだけの余白


class RangeSlider(QWidget):
    """デュアルハンドルのレンジスライダー。描画と入力だけを持つ（§5.2）。

    値は float のまま持つ（HEIGHT_SLIDER_SCALE 相当の整数化はしない、§1.1）。
    """

    sig_moved = pyqtSignal(float, float)     # ドラッグ・クリック跳び・キー操作のたびに発火
    sig_pressed = pyqtSignal()               # マウスを押したとき（ドラッグ開始、キー操作では発火しない）
    sig_released = pyqtSignal()              # マウスを離したとき（キー操作では発火しない）

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bounds: tuple[float, float] = (0.0, 1.0)
        self._lo: float = 0.0
        self._hi: float = 1.0
        self._active: str | None = None  # "lo" / "hi"：直近に動かしたハンドル
        self._dragging: bool = False     # マウスボタンが下りている間か（§4.2のデバウンス条件用）

        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumWidth(200)
        self.setFixedHeight(20)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    # ── 公開API ──

    def set_bounds(self, lo: float, hi: float, values: tuple[float, float] | None = None):
        self._bounds = (lo, hi)
        v_lo, v_hi = values if values is not None else (lo, hi)
        self._lo, self._hi = clamp_handles(v_lo, v_hi, self._bounds)
        self.update()

    def values(self) -> tuple[float, float]:
        return self._lo, self._hi

    def is_dragging(self) -> bool:
        """マウスボタンが下りている間か（HeightClipBarがデバウンスの条件に使う、§4.2）。"""
        return self._dragging

    # ── 座標計算（§5.1の純粋関数を呼ぶだけ） ──

    def _track_geom(self) -> tuple[float, float]:
        x0 = _TRACK_MARGIN
        width = max(0.0, self.width() - 2 * _TRACK_MARGIN)
        return x0, width

    def _x_of(self, value: float) -> float:
        x0, width = self._track_geom()
        lo, hi = self._bounds
        return slider_x_at(value, lo, hi, x0, width)

    def _value_at(self, x: float) -> float:
        x0, width = self._track_geom()
        lo, hi = self._bounds
        return slider_value_at(x, lo, hi, x0, width)

    # ── 描画 ──

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)

        x0, width = self._track_geom()
        groove_y = (self.height() - _GROOVE_HEIGHT) / 2.0
        painter.setBrush(_GROOVE_COLOR)
        painter.drawRoundedRect(
            QRectF(x0, groove_y, width, _GROOVE_HEIGHT), _GROOVE_HEIGHT / 2, _GROOVE_HEIGHT / 2)

        x_lo, x_hi = self._x_of(self._lo), self._x_of(self._hi)
        painter.setBrush(_BAND_COLOR)
        painter.drawRoundedRect(
            QRectF(x_lo, groove_y, max(0.0, x_hi - x_lo), _GROOVE_HEIGHT),
            _GROOVE_HEIGHT / 2, _GROOVE_HEIGHT / 2)

        painter.setBrush(_HANDLE_COLOR)
        handle_h = self.height() - 2
        handle_y = (self.height() - handle_h) / 2.0
        for x in (x_lo, x_hi):
            painter.drawRoundedRect(
                QRectF(x - _HANDLE_WIDTH / 2, handle_y, _HANDLE_WIDTH, handle_h), 3, 3)

    # ── 入力 ──

    def _apply_drag(self, x: float):
        value = self._value_at(x)
        if self._active == "lo":
            new_lo, new_hi = min(value, self._hi), self._hi
        else:
            new_lo, new_hi = self._lo, max(value, self._lo)
        if new_lo == self._lo and new_hi == self._hi:
            return  # 端に張り付いている/1px未満の揺れ → 再描画もシグナルも出さない（§4.3）
        self._lo, self._hi = new_lo, new_hi
        self.update()
        self.sig_moved.emit(self._lo, self._hi)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self.setFocus()
        self._dragging = True
        self.sig_pressed.emit()
        x_lo, x_hi = self._x_of(self._lo), self._x_of(self._hi)
        self._active = nearest_handle(event.pos().x(), x_lo, x_hi)
        self._apply_drag(event.pos().x())

    def mouseMoveEvent(self, event):
        if self._active is None or not (event.buttons() & Qt.LeftButton):
            return
        self._apply_drag(event.pos().x())

    def mouseReleaseEvent(self, event):
        # _active が None のままボタンだけ離した場合もフラグが残らないよう、
        # 早期returnより前で_draggingを降ろす。
        self._dragging = False
        if event.button() != Qt.LeftButton or self._active is None:
            return
        self.sig_released.emit()

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key_Escape:
            event.ignore()  # メインウィンドウへ流す（Cancelと同じ扱い）
            return
        if self._active is None:
            event.ignore()
            return

        lo, hi = self._bounds
        step = (hi - lo) / 200.0 if hi > lo else 0.0
        if key == Qt.Key_Left:
            self._nudge(-step)
        elif key == Qt.Key_Right:
            self._nudge(step)
        elif key == Qt.Key_Home:
            self._nudge_to(lo)
        elif key == Qt.Key_End:
            self._nudge_to(hi)
        else:
            event.ignore()
            return
        event.accept()

    def _nudge(self, delta: float):
        target = (self._lo if self._active == "lo" else self._hi) + delta
        self._nudge_to(target)

    def _nudge_to(self, target: float):
        lo, hi = self._bounds
        target = min(max(target, lo), hi)
        if self._active == "lo":
            new_lo, new_hi = min(target, self._hi), self._hi
        else:
            new_lo, new_hi = self._lo, max(target, self._lo)
        if new_lo == self._lo and new_hi == self._hi:
            return  # 端に着いた後、Home/Endを押しっぱなしにしても何もしない（§4.3）
        self._lo, self._hi = new_lo, new_hi
        self.update()
        self.sig_moved.emit(self._lo, self._hi)

    def wheelEvent(self, event):
        event.ignore()  # 3Dビューのズームを奪わない（§3.2）


class HeightClipBar(QWidget):
    """Z ラベル + RangeSlider + Apply/Cancel をまとめたバー（§3.2）。

    ドラッグ中の再分割はしない。ハンドルを離したとき（sig_released）と、
    値が止まって150ms後（このクラスのQTimer）の2つだけでsig_committedを出す（§4.2）。
    """

    sig_preview = pyqtSignal(float, float)    # 毎ティック（プレビュー平面の追従用）
    sig_committed = pyqtSignal(float, float)  # 離した時 / 150ms停止後（ダークアウトの組み直し用）
    sig_apply = pyqtSignal()
    sig_cancel = pyqtSignal()
    sig_interaction_started = pyqtSignal()    # 連続操作の開始（LODへ落とす、§4.1）
    sig_interaction_finished = pyqtSignal()   # 連続操作の終了（静止用へ戻す）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "HeightClipBar {"
            "  background-color: rgba(20, 20, 20, 220);"
            "  border: 1px solid #555;"
            "  border-radius: 6px;"
            "}"
            "QLabel { color: #ddd; font-size: 9pt; }"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        layout.addWidget(QLabel("Z"))

        mono_style = "font-family: 'Consolas', 'DejaVu Sans Mono', monospace;"
        self._lbl_lo = QLabel("0.00")
        self._lbl_lo.setStyleSheet(mono_style)
        self._lbl_lo.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        fm = QFontMetrics(self._lbl_lo.font())
        digit_w = fm.horizontalAdvance("0" * 6)
        self._lbl_lo.setMinimumWidth(digit_w)
        layout.addWidget(self._lbl_lo)

        self._slider = RangeSlider()
        layout.addWidget(self._slider, 1)

        self._lbl_hi = QLabel("0.00")
        self._lbl_hi.setStyleSheet(mono_style)
        self._lbl_hi.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._lbl_hi.setMinimumWidth(digit_w)
        layout.addWidget(self._lbl_hi)

        self._btn_apply = QPushButton("Apply")
        self._btn_apply.setFocusPolicy(Qt.NoFocus)
        self._btn_apply.clicked.connect(self.sig_apply.emit)
        layout.addWidget(self._btn_apply)

        self._btn_cancel = QPushButton("Cancel")
        self._btn_cancel.setFocusPolicy(Qt.NoFocus)
        self._btn_cancel.clicked.connect(self.sig_cancel.emit)
        layout.addWidget(self._btn_cancel)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_DEBOUNCE_MS)
        self._timer.timeout.connect(self._on_timeout)

        self._interacting = False  # "overlay"がLOD保持者集合に入っているかと1対1（§4.1の不変条件）

        self._slider.sig_pressed.connect(self._begin_interaction)
        self._slider.sig_moved.connect(self._on_slider_moved)
        self._slider.sig_released.connect(self._on_slider_released)

    def set_bounds(self, lo: float, hi: float, values: tuple[float, float] | None = None):
        self._slider.set_bounds(lo, hi, values)
        self._update_labels(*self._slider.values())

    def values(self) -> tuple[float, float]:
        return self._slider.values()

    def _update_labels(self, lo: float, hi: float):
        self._lbl_lo.setText(f"{lo:.2f}")
        self._lbl_hi.setText(f"{hi:.2f}")

    def _begin_interaction(self):
        if self._interacting:
            return
        self._interacting = True
        self.sig_interaction_started.emit()

    def _end_interaction(self):
        if not self._interacting:
            return
        self._interacting = False
        self.sig_interaction_finished.emit()

    def _on_slider_moved(self, lo: float, hi: float):
        self._begin_interaction()  # キーボード操作もここでinteractionに入る
        self._update_labels(lo, hi)
        self.sig_preview.emit(lo, hi)
        if not self._slider.is_dragging():
            self._timer.start()  # ドラッグ中は張らない（release で必ずコミットする、§4.2）

    def _on_slider_released(self):
        self._timer.stop()
        self.sig_committed.emit(*self._slider.values())
        self._end_interaction()

    def _on_timeout(self):
        self.sig_committed.emit(*self._slider.values())
        self._end_interaction()

    def hideEvent(self, event):
        """Apply/Cancel/Esc/アンロードでEditが畳まれると`_apply_height_edit_state()`が
        `setVisible(False)`を呼ぶので、ここが「どの出口を通っても必ず降りる」保証になる（§4.1）。"""
        self._timer.stop()
        self._end_interaction()
        super().hideEvent(event)

    def wheelEvent(self, event):
        event.ignore()  # 3Dビューのズームを奪わない（§3.2）
