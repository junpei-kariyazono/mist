"""
scene.py
========
vispyを使った3D点群ビューア。

操作（通常時）:
    左ドラッグ  : 回転
    右ドラッグ  : パン
    スクロール  : ズーム

操作（ポリゴン選択中）:
    左クリック  : 頂点追加
    右クリック  : 確定
    Esc        : キャンセル
"""

from __future__ import annotations
import numpy as np
from typing import Callable, Optional

from vispy import scene
from vispy.app import use_app
use_app('pyqt5')

from vispy.scene import SceneCanvas
from vispy.scene.visuals import Markers, Line


SOURCE_COLOR   = [1.0, 1.0, 1.0]
SELECTED_COLOR = [1.0, 0.2, 0.2]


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
        self.canvas.events.mouse_move.connect(self._on_mouse_move)

    # ──────────────────────────────────────
    # 点群レイヤー管理
    # ──────────────────────────────────────

    def set_layer(self, layer_id: str, xyz: np.ndarray,
                  color: list = None, point_size: float = 2.0):
        if color is None:
            color = SOURCE_COLOR
        rgba = color + [1.0] if len(color) == 3 else color

        if layer_id in self._markers:
            m = self._markers[layer_id]
        else:
            m = Markers(parent=self.view.scene)
            m.antialias = 1
            self._markers[layer_id] = m

        if len(xyz) == 0:
            m.visible = False
        else:
            m.set_data(xyz, face_color=rgba, edge_color=rgba, size=point_size)
            m.visible = True

    def remove_layer(self, layer_id: str):
        if layer_id in self._markers:
            self._markers[layer_id].visible = False
            del self._markers[layer_id]

    def clear_all_layers(self):
        for lid in list(self._markers.keys()):
            self._markers[lid].visible = False
        self._markers.clear()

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
        print("  左クリック: 頂点追加 / 右クリック: 確定 / Esc: キャンセル")

    def cancel_polygon_selection(self):
        if not self._polygon_mode:
            return
        self._reset_polygon_state()
        print("[SCENE] ポリゴン選択 キャンセル")
        if self.on_selection_cancelled:
            self.on_selection_cancelled()

    def _reset_polygon_state(self):
        self._polygon_mode = False
        self._polygon_pts = []
        self._clear_polygon_line()
        self.view.camera.interactive = True

    def _on_mouse_press(self, event):
        if not self._polygon_mode:
            return

        if event.button == 1:
            self._polygon_pts.append(list(event.pos))
            self._draw_polygon_line(self._polygon_pts)
            print(f"  頂点追加 {len(self._polygon_pts)}点目: {event.pos}")

        elif event.button == 2:
            if len(self._polygon_pts) < 3:
                print("[SCENE] 3点以上必要です")
                return
            screen_pts = np.array(self._polygon_pts)
            self._reset_polygon_state()
            if self.on_polygon_selected:
                self.on_polygon_selected(screen_pts, self.screen_to_world_xy)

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
            self._polygon_line.visible = False
            self._polygon_line.parent = None
            self._polygon_line = None

    # ──────────────────────────────────────
    # スクリーン→ワールド変換
    # ──────────────────────────────────────

    def screen_to_world_xy(self, screen_pts: np.ndarray, z_center: float) -> np.ndarray:
        """
        スクリーン座標(N,2) → ワールドXY座標。
        カメラパラメータから視線レイを計算してz_center平面と交差させる。
        """
        cam = self.view.camera
        w, h = self.canvas.size

        # カメラパラメータ
        # vispyのTurntableCamera: azimuth=0のとき+Y方向を向く
        az  = np.radians(cam.azimuth)
        el  = np.radians(cam.elevation)
        cx, cy, cz = cam.center
        d   = float(cam.distance)
        fov = np.radians(float(cam.fov))

        print(f"[CAM] center=({cx:.2f},{cy:.2f},{cz:.2f}) dist={d:.2f} az={cam.azimuth:.1f} el={cam.elevation:.1f} fov={cam.fov:.1f} size={w}x{h}")

        # カメラ位置（eye）: az=0のとき-Y方向にいて+Yを向く
        eye = np.array([
            cx + d * np.cos(el) * (-np.sin(az)),
            cy + d * np.cos(el) * ( np.cos(az)),
            cz + d * np.sin(el),
        ])

        # カメラ座標軸
        forward = np.array([cx, cy, cz]) - eye
        forward /= np.linalg.norm(forward)

        # up候補（真上を向いているときはforwardと平行になるので別のupを使う）
        world_up = np.array([0.0, 0.0, 1.0])
        if abs(np.dot(forward, world_up)) > 0.999:
            world_up = np.array([0.0, 1.0, 0.0])

        right = np.cross(world_up, forward)  # 符号反転
        right /= np.linalg.norm(right)
        up = np.cross(right, forward)
        up /= np.linalg.norm(up)

        # 透視投影のスケール（画面高さ方向）
        tan_half_fov = np.tan(fov / 2.0)
        aspect = w / h

        world_pts = []
        for sx, sy in screen_pts:
            # ピクセル座標 → NDC（-1〜1）
            nx = (sx / w) * 2.0 - 1.0   # 右が正
            ny = 1.0 - (sy / h) * 2.0   # 上が正（Y軸反転）

            # スクリーン上の点に対応するレイ方向
            # スクリーンX→right方向, スクリーンY→up方向
            ray_dir = forward + nx * aspect * tan_half_fov * right + ny * tan_half_fov * up
            # 90度ずれるなら↓に変える: right↔forwardをswap
            # ray_dir = right + nx * aspect * tan_half_fov * (-forward) + ny * tan_half_fov * up
            ray_dir /= np.linalg.norm(ray_dir)

            # z_center平面との交差
            dz = ray_dir[2]
            if abs(dz) < 1e-10:
                world_pts.append([eye[0] + ray_dir[0], eye[1] + ray_dir[1]])
            else:
                t = (z_center - eye[2]) / dz
                x = eye[0] + t * ray_dir[0]
                y = eye[1] + t * ray_dir[1]
                world_pts.append([x, y])

        return np.array(world_pts)


# ──────────────────────────────────────
# 右ドラッグをパンに割り当てたカメラ
# ──────────────────────────────────────

class _PanRightCamera(scene.cameras.TurntableCamera):

    def viewbox_mouse_event(self, event):
        if not self.interactive:
            return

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