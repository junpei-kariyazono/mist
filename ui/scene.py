"""
scene.py
========
vispyを使った3D点群ビューア。

操作:
    左ドラッグ  : 回転
    右ドラッグ  : パン（水平移動）
    スクロール  : ズーム
    選択モード  : 右クリックで頂点追加 / ダブルクリックで確定 / Escでキャンセル
"""

from __future__ import annotations
import numpy as np
from typing import Callable, Optional

from vispy import scene
from vispy.app import use_app
use_app('pyqt5')

from vispy.scene import SceneCanvas
from vispy.scene.visuals import Markers, Line


SOURCE_COLOR = [1.0, 1.0, 1.0]


class PointCloudScene:

    def __init__(self, on_polygon_selected: Optional[Callable] = None,
                 on_selection_cancelled: Optional[Callable] = None):
        self.on_polygon_selected = on_polygon_selected
        self.on_selection_cancelled = on_selection_cancelled

        self.canvas = SceneCanvas(
            keys='interactive',
            bgcolor='#1a1a1a',
            show=False,
        )
        self.view = self.canvas.central_widget.add_view()
        self.view.camera = _PanRightCamera(fov=45, distance=50, elevation=30, azimuth=45)

        self._markers: dict[str, Markers] = {}

        self._polygon_mode = False
        self._polygon_pts: list[list[float]] = []
        self._polygon_line: Optional[Line] = None

        self.canvas.events.mouse_press.connect(self._on_mouse_press)
        self.canvas.events.mouse_double_click.connect(self._on_double_click)
        self.canvas.events.mouse_move.connect(self._on_mouse_move)

    # ──────────────────────────────────────
    # 点群レイヤー管理
    # ──────────────────────────────────────

    def set_layer(self, layer_id: str, xyz: np.ndarray,
                  color: list = None, point_size: float = 2.0):
        if len(xyz) == 0:
            self.remove_layer(layer_id)
            return

        if color is None:
            color = SOURCE_COLOR
        rgba = color + [1.0] if len(color) == 3 else color

        if layer_id in self._markers:
            self._markers[layer_id].set_data(
                xyz, face_color=rgba, edge_color=rgba, size=point_size
            )
        else:
            m = Markers(parent=self.view.scene)
            m.set_data(xyz, face_color=rgba, edge_color=rgba, size=point_size)
            m.antialias = 1
            self._markers[layer_id] = m

    def remove_layer(self, layer_id: str):
        if layer_id in self._markers:
            self._markers[layer_id].parent = None
            del self._markers[layer_id]

    def clear_all_layers(self):
        for lid in list(self._markers.keys()):
            self.remove_layer(lid)

    def set_layer_visible(self, layer_id: str, visible: bool):
        if layer_id in self._markers:
            self._markers[layer_id].visible = visible

    # ──────────────────────────────────────
    # カメラ
    # ──────────────────────────────────────

    def reset_camera(self, xyz_all: Optional[np.ndarray] = None):
        if xyz_all is not None and len(xyz_all) > 0:
            center = xyz_all.mean(axis=0)
            extent = (xyz_all.max(axis=0) - xyz_all.min(axis=0)).max()
            self.view.camera.center = center
            self.view.camera.distance = float(extent) * 1.5
        else:
            self.view.camera.reset()

    # ──────────────────────────────────────
    # ポリゴン選択
    # ──────────────────────────────────────

    def start_polygon_selection(self):
        self._polygon_mode = True
        self._polygon_pts = []
        self.view.camera.interactive = False
        print("[SCENE] ポリゴン選択モード ON")
        print("  右クリック: 頂点追加 / ダブルクリック: 確定 / Esc: キャンセル")

    def cancel_polygon_selection(self):
        was_active = self._polygon_mode
        self._polygon_mode = False
        self._polygon_pts = []
        self._clear_polygon_line()
        self.view.camera.interactive = True
        if was_active:
            print("[SCENE] ポリゴン選択 キャンセル")
            if self.on_selection_cancelled:
                self.on_selection_cancelled()

    def _on_mouse_press(self, event):
        if not self._polygon_mode:
            return
        if event.button == 2:
            self._polygon_pts.append(list(event.pos))
            self._draw_polygon_line(self._polygon_pts)
            print(f"  頂点追加 {len(self._polygon_pts)}点目: {event.pos}")

    def _on_double_click(self, event):
        if not self._polygon_mode:
            return
        if len(self._polygon_pts) < 3:
            print("[SCENE] 3点以上必要です")
            return
        screen_pts = np.array(self._polygon_pts)
        self.cancel_polygon_selection()
        polygon_xy = self._screen_to_world_xy(screen_pts)
        if polygon_xy is not None and self.on_polygon_selected:
            self.on_polygon_selected(polygon_xy)

    def _on_mouse_move(self, event):
        if not self._polygon_mode or len(self._polygon_pts) == 0:
            return
        self._draw_polygon_line(self._polygon_pts + [list(event.pos)])

    def _draw_polygon_line(self, pts: list):
        if len(pts) < 2:
            return
        self._clear_polygon_line()
        arr = np.array(pts + [pts[0]], dtype=np.float32)
        pos3d = np.column_stack([arr[:, 0], arr[:, 1],
                                 np.zeros(len(arr), dtype=np.float32)])
        self._polygon_line = Line(
            pos=pos3d,
            color=[1.0, 1.0, 0.0, 1.0],
            width=2,
            parent=self.canvas.scene,
            method='gl',
        )

    def _clear_polygon_line(self):
        if self._polygon_line is not None:
            self._polygon_line.parent = None
            self._polygon_line = None

    def _screen_to_world_xy(self, screen_pts: np.ndarray) -> Optional[np.ndarray]:
        try:
            tr = self.view.camera.transform
            world_pts = []
            for sx, sy in screen_pts:
                near = tr.imap([sx, sy, 0, 1])
                far  = tr.imap([sx, sy, 1, 1])
                dz = far[2] - near[2]
                if abs(dz) < 1e-10:
                    world_pts.append([near[0], near[1]])
                else:
                    t = -near[2] / dz
                    x = near[0] + t * (far[0] - near[0])
                    y = near[1] + t * (far[1] - near[1])
                    world_pts.append([x, y])
            return np.array(world_pts)
        except Exception as e:
            print(f"[SCENE] screen_to_world error: {e}")
            return None


# ──────────────────────────────────────
# 右ドラッグをパンに割り当てたカメラ
# ──────────────────────────────────────

class _PanRightCamera(scene.cameras.TurntableCamera):

    def viewbox_mouse_event(self, event):
        if event.type == 'mouse_move' and 2 in event.buttons:
            if event.last_event is not None:
                self._update_pan(event.last_event.pos[:2], event.pos[:2])
            event.handled = True
            return
        if event.type in ('mouse_press', 'mouse_release') and event.button == 2:
            event.handled = True
            return
        super().viewbox_mouse_event(event)

    def _update_pan(self, p1, p2):
        w, h = self._viewbox.size
        d = self.distance or 1.0
        scale = 2.0 * d * np.tan(np.radians(self.fov) / 2.0) / h

        dx = (p2[0] - p1[0]) * scale
        dy = (p2[1] - p1[1]) * scale

        az = np.radians(self.azimuth)
        el = np.radians(self.elevation)

        right = np.array([np.cos(az), np.sin(az), 0.0])
        up = np.array([
            -np.sin(az) * np.sin(el),
             np.cos(az) * np.sin(el),
             np.cos(el)
        ])

        c = np.array(self.center, dtype=float)
        c -= right * dx
        c += up * dy
        self.center = tuple(c)