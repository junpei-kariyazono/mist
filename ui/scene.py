"""
scene.py
========
vispyを使った3D点群ビューア。
PyQt5のQWidgetとして埋め込める。

機能:
    - 点群の表示・更新
    - マウスで回転・ズーム・パン
    - ポリゴン選択モード（右クリックで頂点追加、ダブルクリックで確定）
    - 選択完了時にコールバックで polygon_xy を返す
"""

from __future__ import annotations
import numpy as np
from typing import Callable, Optional

from vispy import scene
from vispy.app import use_app
use_app('pyqt5')

from vispy.scene import SceneCanvas
from vispy.scene.visuals import Markers, Line
from vispy.visuals.transforms import STTransform


# 木ごとの色（RGB 0-1）
TREE_COLORS = [
    [1.0, 0.3, 0.3],
    [0.3, 0.9, 0.3],
    [0.3, 0.5, 1.0],
    [1.0, 0.85, 0.1],
    [1.0, 0.5, 0.1],
    [0.8, 0.3, 1.0],
    [0.1, 0.9, 0.9],
    [1.0, 0.5, 0.8],
    [0.5, 1.0, 0.5],
    [0.4, 0.8, 1.0],
]

SOURCE_COLOR = [0.6, 0.6, 0.6]   # 未割当点群の色（グレー）
SELECT_COLOR = [1.0, 1.0, 0.0]   # 選択中ポリゴンの色（黄）


class PointCloudScene:
    """
    vispyベースの3D点群ビューア。
    PyQt5への埋め込みは app.py で canvas.native を使う。
    """

    def __init__(self, on_polygon_selected: Optional[Callable] = None):
        """
        Parameters
        ----------
        on_polygon_selected : callback(polygon_xy: np.ndarray)
            ポリゴン選択確定時に呼ばれる。polygon_xy shape (K, 2)
        """
        self.on_polygon_selected = on_polygon_selected

        # キャンバス
        self.canvas = SceneCanvas(
            keys='interactive',
            bgcolor='#1a1a1a',
            show=False,
        )
        self.view = self.canvas.central_widget.add_view()
        self.view.camera = scene.cameras.TurntableCamera(
            fov=45, distance=50, elevation=30, azimuth=45
        )

        # 点群ビジュアル管理
        # {layer_id: Markers}
        self._markers: dict[str, Markers] = {}

        # ポリゴン選択
        self._polygon_mode = False
        self._polygon_pts: list[list[float]] = []   # スクリーン座標
        self._polygon_line: Optional[Line] = None

        # マウスイベント
        self.canvas.events.mouse_press.connect(self._on_mouse_press)
        self.canvas.events.mouse_double_click.connect(self._on_double_click)
        self.canvas.events.mouse_move.connect(self._on_mouse_move)

    # ══════════════════════════════════════════
    # 点群の表示
    # ══════════════════════════════════════════

    def set_layer(self, layer_id: str, xyz: np.ndarray,
                  color: Optional[list] = None, point_size: float = 2.0):
        if len(xyz) == 0:
            self.remove_layer(layer_id)
            return

        if color is None:
            idx = len(self._markers) % len(TREE_COLORS)
            color = TREE_COLORS[idx]

        rgba = color + [1.0] if len(color) == 3 else color

        if layer_id in self._markers:
            self._markers[layer_id].set_data(
                xyz, face_color=rgba, size=point_size
            )
        else:
            markers = Markers(parent=self.view.scene)
            markers.set_data(xyz, face_color=rgba, size=point_size)
            markers.antialias = 0
            self._markers[layer_id] = markers

    def remove_layer(self, layer_id: str):
        if layer_id in self._markers:
            self._markers[layer_id].parent = None
            del self._markers[layer_id]

    def clear_all_layers(self):
        for layer_id in list(self._markers.keys()):
            self.remove_layer(layer_id)

    def set_layer_visible(self, layer_id: str, visible: bool):
        if layer_id in self._markers:
            self._markers[layer_id].visible = visible

    # ══════════════════════════════════════════
    # カメラ操作
    # ══════════════════════════════════════════

    def reset_camera(self, xyz_all: Optional[np.ndarray] = None):
        if xyz_all is not None and len(xyz_all) > 0:
            center = xyz_all.mean(axis=0)
            extent = (xyz_all.max(axis=0) - xyz_all.min(axis=0)).max()
            self.view.camera.center = center
            self.view.camera.distance = extent * 1.5
        else:
            self.view.camera.reset()

    def set_top_view(self):
        self.view.camera.elevation = 90
        self.view.camera.azimuth = 0

    # ══════════════════════════════════════════
    # ポリゴン選択モード
    # ══════════════════════════════════════════

    def start_polygon_selection(self):
        self._polygon_mode = True
        self._polygon_pts = []
        self.view.camera.interactive = False
        print("[SCENE] Polygon selection mode ON")
        print("  右クリック: 頂点追加 / ダブルクリック: 確定 / Esc: キャンセル")

    def cancel_polygon_selection(self):
        self._polygon_mode = False
        self._polygon_pts = []
        self._clear_polygon_visual()
        self.view.camera.interactive = True
        print("[SCENE] Polygon selection cancelled")

    def _on_mouse_press(self, event):
        if not self._polygon_mode:
            return
        if event.button == 2:   # 右クリック
            self._polygon_pts.append(list(event.pos))
            self._update_polygon_visual()

    def _on_double_click(self, event):
        if not self._polygon_mode:
            return
        if len(self._polygon_pts) < 3:
            print("[SCENE] 3点以上必要です")
            return
        polygon_screen = np.array(self._polygon_pts)
        self.cancel_polygon_selection()
        polygon_xy = self._screen_to_world_xy(polygon_screen)
        if polygon_xy is not None and self.on_polygon_selected:
            self.on_polygon_selected(polygon_xy)

    def _on_mouse_move(self, event):
        if not self._polygon_mode or len(self._polygon_pts) == 0:
            return
        pts = self._polygon_pts + [list(event.pos)]
        self._update_polygon_visual(pts)

    def _update_polygon_visual(self, pts: Optional[list] = None):
        if pts is None:
            pts = self._polygon_pts
        if len(pts) < 2:
            return

        self._clear_polygon_visual()

        screen_pts = np.array(pts + [pts[0]], dtype=np.float32)
        pts_3d = np.column_stack([
            screen_pts[:, 0],
            screen_pts[:, 1],
            np.zeros(len(screen_pts))
        ]).astype(np.float32)

        self._polygon_line = Line(
            pos=pts_3d,
            color=SELECT_COLOR,
            width=2,
            parent=self.canvas.scene,
        )
        self._polygon_line.transform = STTransform()

    def _clear_polygon_visual(self):
        if self._polygon_line is not None:
            self._polygon_line.parent = None
            self._polygon_line = None

    def _screen_to_world_xy(self, screen_pts: np.ndarray) -> Optional[np.ndarray]:
        try:
            world_pts = []
            for sx, sy in screen_pts:
                pos_near = self.view.camera.transform.imap([sx, sy, 0, 1])
                pos_far  = self.view.camera.transform.imap([sx, sy, 1, 1])
                if abs(pos_far[2] - pos_near[2]) < 1e-10:
                    return None
                t = -pos_near[2] / (pos_far[2] - pos_near[2])
                x = pos_near[0] + t * (pos_far[0] - pos_near[0])
                y = pos_near[1] + t * (pos_far[1] - pos_near[1])
                world_pts.append([x, y])
            return np.array(world_pts)
        except Exception as e:
            print(f"[SCENE] screen_to_world error: {e}")
            return screen_pts