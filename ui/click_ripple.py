"""
click_ripple.py
===============
クリックで点を検索するとき（`MistApp._identify_at`）にカーソル位置へ出す、短い波紋（輪）。

`canvas.native` の子Qtウィジェットとして重ね、QPainterで描く（`AxisCompass`・
`_pick_label` と同じ方式）。GLのシーンには入れないので、点群の深度や
`set_layer`/`commit_layers` の規約とは無関係。マウスは透過する。

関数一覧：
──────────────────────────────────────
ripple_frame          ：　進み具合t（0〜1）→（半径px, 不透明度0〜255）。Qtに依存しない純関数
ClickRipple.play      ：　指定位置（canvas.nativeのローカル座標）を中心に最初から再生する
ClickRipple.paintEvent：　ripple_frameの半径・不透明度で輪を1本描く
"""

from __future__ import annotations

from PyQt5.QtCore import QEasingCurve, QPoint, QPointF, Qt, QVariantAnimation
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import QWidget

RIPPLE_R0 = 3.0          # 開始時の半径（px）
RIPPLE_R1 = 16.0         # 終了時の半径（px）
RIPPLE_ALPHA0 = 230      # 開始時の不透明度
RIPPLE_MS = 300          # 再生時間（ms）
RIPPLE_PEN = 2.0         # 輪の太さ（px）
RIPPLE_COLOR = (255, 255, 0)   # 回転中心マーカー（scene.CENTER_MARKER_COLOR）と同じ黄色


def ripple_frame(t: float) -> tuple[float, int]:
    """進み具合 t（0〜1、範囲外は丸める）から (半径px, 不透明度) を返す。

    半径は ease-out（出だしで速く広がる）、不透明度は線形に 0 へ落とす。
    """
    t = min(max(float(t), 0.0), 1.0)
    eased = 1.0 - (1.0 - t) ** 2
    radius = RIPPLE_R0 + (RIPPLE_R1 - RIPPLE_R0) * eased
    alpha = int(round(RIPPLE_ALPHA0 * (1.0 - t)))
    return radius, alpha


class ClickRipple(QWidget):
    """カーソル位置に一瞬だけ出る輪。連打されたら最初から再生し直す。"""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        side = int(2 * (RIPPLE_R1 + RIPPLE_PEN))
        self.setFixedSize(side, side)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setVisible(False)

        self._t = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(RIPPLE_MS)
        self._anim.setEasingCurve(QEasingCurve.Linear)   # 緩急はripple_frameが持つ
        self._anim.valueChanged.connect(self._on_value)
        self._anim.finished.connect(self.hide)

    def play(self, center: QPoint):
        self._anim.stop()
        self._t = 0.0
        self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)
        self.show()
        self.raise_()
        self._anim.start()

    def _on_value(self, value):
        self._t = float(value)
        self.update()

    def paintEvent(self, event):
        radius, alpha = ripple_frame(self._t)
        if alpha <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(*RIPPLE_COLOR, alpha), RIPPLE_PEN))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(self.width() / 2.0, self.height() / 2.0), radius, radius)
