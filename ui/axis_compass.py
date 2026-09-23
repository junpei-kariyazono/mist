"""
axis_compass.py
===============
3Dビュー右下に浮かべるXYZコンパス（CloudCompareのトライヘドロン相当）。

`canvas.native` の子Qtウィジェットとして重ね、QPainterで描く（HeightClipBar・
`_pick_label` と同じ方式）。GLのシーンには入れないので、点群の深度や
depth_mask の規約とは無関係。向きは `ui/camera_fit.py: compass_axes` の正射影。

関数一覧：
──────────────────────────────────────
AxisCompass.set_orientation：　カメラの azimuth/elevation を渡す。変化したときだけ描き直す
AxisCompass.paintEvent     ：　下地の円 → 奥の軸から順に線とラベル（奥向きの軸は薄く）
"""

from __future__ import annotations

from PyQt5.QtCore import Qt, QPointF, QRectF
from PyQt5.QtGui import QColor, QFont, QPainter, QPen
from PyQt5.QtWidgets import QWidget

from ui.camera_fit import compass_axes

COMPASS_SIZE = 90             # ウィジェットの一辺（px）
COMPASS_AXIS_RATIO = 0.34     # 軸の長さ（一辺に対する比。先端のラベル分の余白を残す）
COMPASS_LABEL_GAP = 7         # 軸の先端からラベル中心までの距離（px）
COMPASS_BACK_ALPHA = 110      # 画面奥へ向かう軸の不透明度（手前は255）


class AxisCompass(QWidget):
    """カメラの向きに追従して回るXYZ軸表示。マウスは透過する（角でもドラッグ回転できる）。"""

    def __init__(self, parent: QWidget, colors: dict[str, list[float]]):
        super().__init__(parent)
        self._colors = {k: QColor.fromRgbF(*v[:3]) for k, v in colors.items()}
        self._orientation: tuple[float, float] | None = None
        self._axes: list[tuple[str, float, float, float]] = []
        self.setFixedSize(COMPASS_SIZE, COMPASS_SIZE)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)

    def set_orientation(self, azimuth: float, elevation: float):
        """向きが前回と同じなら何もしない（毎フレームのdrawから呼ばれるため）。"""
        orientation = (float(azimuth), float(elevation))
        if orientation == self._orientation:
            return
        self._orientation = orientation
        self._axes = compass_axes(*orientation)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        size = min(self.width(), self.height())
        c = QPointF(self.width() / 2.0, self.height() / 2.0)

        p.setPen(QPen(QColor(255, 255, 255, 45), 1))
        p.setBrush(QColor(45, 45, 45, 170))
        p.drawEllipse(c, size / 2.0 - 1, size / 2.0 - 1)

        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        p.setFont(font)

        length = size * COMPASS_AXIS_RATIO
        for name, sx, sy, depth in self._axes:  # 奥→手前の順（手前の軸が上に重なる）
            color = QColor(self._colors[name])
            if depth > 0:
                color.setAlpha(COMPASS_BACK_ALPHA)
            tip = QPointF(c.x() + sx * length, c.y() + sy * length)
            p.setPen(QPen(color, 2.5, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(c, tip)

            # ラベルは軸の延長上。軸が画面に垂直（射影が短い）なら先端＝中心付近に出る
            norm = (sx * sx + sy * sy) ** 0.5
            ux, uy = (sx / norm, sy / norm) if norm > 1e-6 else (0.0, 0.0)
            lx = tip.x() + ux * COMPASS_LABEL_GAP
            ly = tip.y() + uy * COMPASS_LABEL_GAP
            p.drawText(QRectF(lx - 8, ly - 8, 16, 16), Qt.AlignCenter, name.upper())
        p.end()
