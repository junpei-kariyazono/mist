"""
main.py
=======
MIST メインウィンドウ（最小構成）。
"""

from __future__ import annotations
import sys
from pathlib import Path
import numpy as np

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget,
    QHBoxLayout, QFileDialog, QMessageBox,
)
from PyQt5.QtCore import Qt

from core.tree_store import TreeStore
from core.las_io import load_folder
from ui.panel import SidePanel
from ui.scene import PointCloudScene, SOURCE_COLOR, SELECTED_COLOR


class MistApp(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MIST")
        self.resize(1400, 900)

        self.store = TreeStore()
        self._selected: dict[str, np.ndarray] = {}  # 選択中インデックス

        self._setup_ui()

    # ──────────────────────────────────────
    # UI構築
    # ──────────────────────────────────────

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        self.panel = SidePanel()
        layout.addWidget(self.panel)

        self.scene = PointCloudScene(
            on_polygon_selected=self._on_polygon_selected,
            on_selection_cancelled=self._on_selection_cancelled,
        )
        layout.addWidget(self.scene.canvas.native, stretch=1)

        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #1e1e1e;
                color: #ddd;
            }
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #555;
                padding: 4px 8px;
                border-radius: 3px;
                color: #ddd;
            }
            QPushButton:hover  { background-color: #3a3a3a; }
            QPushButton:pressed{ background-color: #444; }
            QGroupBox {
                border: 1px solid #444;
                border-radius: 4px;
                margin-top: 8px;
                padding-top: 4px;
                font-weight: bold;
            }
            QGroupBox::title { subcontrol-position: top left; left: 8px; }
            QScrollArea { border: none; }
        """)

        # シグナル接続
        p = self.panel
        p.sig_open_folder.connect(self._on_open_folder)
        p.sig_source_visibility.connect(self._on_source_visibility)
        p.sig_polygon_select.connect(self._on_start_polygon)
        p.sig_clip_undo.connect(self._on_clip_undo)
        p.sig_clip_reset.connect(self._on_clip_reset)
        p.sig_hide_selected.connect(self._on_hide_selected)

    # ──────────────────────────────────────
    # LAS読み込み
    # ──────────────────────────────────────

    def _on_open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "LASフォルダを選択")
        if folder:
            self._load_folder(Path(folder))

    def _load_folder(self, folder: Path):
        self.setWindowTitle("MIST - 読み込み中...")
        QApplication.processEvents()

        try:
            data = load_folder(str(folder))
        except Exception as e:
            QMessageBox.critical(self, "エラー", str(e))
            return

        self.store = TreeStore()
        for name, (xyz, _attrs) in data.items():
            self.store.add_source(name, xyz)

        self._refresh_scene()
        self.panel.update_sources(list(self.store.sources.keys()))

        all_xyz = np.vstack(list(self.store.sources.values()))
        self.scene.reset_camera(all_xyz)

        n_pts = sum(len(v) for v in self.store.sources.values())
        self.setWindowTitle(
            f"MIST — {folder.name}  ({len(data)} file(s), {n_pts:,} pts)"
        )
        self.panel.set_status(f"{len(data)} ファイル読み込み完了")

    # ──────────────────────────────────────
    # シーン更新
    # ──────────────────────────────────────

    def _refresh_scene(self):
        self.scene.clear_all_layers()
        for name, xyz in self.store.get_visible_xyz().items():
            self.scene.set_layer(f"src:{name}", xyz, SOURCE_COLOR, point_size=1.5)

    # ──────────────────────────────────────
    # ハンドラ
    # ──────────────────────────────────────

    def _on_source_visibility(self, name: str, visible: bool):
        self.scene.set_layer_visible(f"src:{name}", visible)

    def _on_start_polygon(self):
        if not self.store.sources:
            QMessageBox.warning(self, "警告", "LASファイルを先に読み込んでください")
            self.panel.reset_polygon_button()
            return
        self.scene.start_polygon_selection()

    def _on_polygon_selected(self, screen_pts: np.ndarray, screen_to_world_xy):
        self.panel.reset_polygon_button()

        # 全点群のZ中央値を取得してポリゴンを投影する平面を決める
        all_z = np.concatenate([
            self.store.sources[n][:, 2]
            for n in self.store.sources
        ])
        z_center = float(np.median(all_z))

        # スクリーン座標のポリゴン → ワールドXY座標に変換
        polygon_xy = screen_to_world_xy(screen_pts, z_center)
        print(f"[MAIN] polygon_xy: x={polygon_xy[:,0].min():.1f}~{polygon_xy[:,0].max():.1f} y={polygon_xy[:,1].min():.1f}~{polygon_xy[:,1].max():.1f}")

        self._selected = {}
        for name, indices in self.store.view_state["visible_indices"].items():
            if len(indices) == 0:
                continue
            xyz = self.store.sources[name][indices]
            # XY平面で判定
            inside = _points_in_screen_polygon(xyz[:, :2], polygon_xy)
            if inside.any():
                self._selected[name] = indices[inside].astype(np.int32)

        print(f"[MAIN] selected: {sum(len(v) for v in self._selected.values())} pts")

        # 選択点を赤く、非選択点を白で表示
        self.scene.clear_all_layers()
        for name, indices in self.store.view_state["visible_indices"].items():
            if len(indices) == 0:
                continue
            sel = self._selected.get(name, np.array([], dtype=np.int32))
            # 非選択点（白）
            non_sel = np.setdiff1d(indices, sel)
            xyz_non = self.store.sources[name][non_sel]
            self.scene.set_layer(f"src:{name}", xyz_non, SOURCE_COLOR, point_size=1.5)
            # 選択点（赤）
            if len(sel) > 0:
                xyz_sel = self.store.sources[name][sel]
                self.scene.set_layer(f"sel:{name}", xyz_sel, SELECTED_COLOR, point_size=2.0)

        n_sel = sum(len(v) for v in self._selected.values())
        self.panel.set_status(f"選択: {n_sel:,} pts → 非表示ボタンで隠す")
        self.panel.set_hide_button_enabled(len(self._selected) > 0)

    def _on_selection_cancelled(self):
        self.panel.reset_polygon_button()

    def _on_hide_selected(self):
        if not self._selected:
            return
        self.store.clip_by_indices_exclude(self._selected)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._refresh_scene()
        n = sum(len(v) for v in self.store.view_state["visible_indices"].values())
        self.panel.set_status(f"非表示にしました: 残り {n:,} pts")

    def _on_clip_undo(self):
        ok = self.store.undo_clip()
        if ok:
            self._refresh_scene()
            self.panel.set_status("Undo しました")
        else:
            self.panel.set_status("履歴がありません")

    def _on_clip_reset(self):
        self.store.reset_clip()
        self._refresh_scene()
        n = sum(len(v) for v in self.store.view_state["visible_indices"].values())
        self.panel.set_status(f"全表示に戻しました: {n:,} pts")
    # ──────────────────────────────────────
    # キーボード
    # ──────────────────────────────────────

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.scene.cancel_polygon_selection()
        super().keyPressEvent(event)


def _points_in_screen_polygon(points: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    """Ray casting法でスクリーン座標のポリゴン内判定。戻り値: bool配列 shape (N,)"""
    inside = np.zeros(len(points), dtype=bool)
    px, py = points[:, 0], points[:, 1]
    j = len(polygon) - 1
    for i in range(len(polygon)):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        cond1 = (yi > py) != (yj > py)
        x_intersect = (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi
        inside ^= cond1 & (px < x_intersect)
        j = i
    return inside


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MistApp()
    window.show()

    if len(sys.argv) > 1:
        folder = Path(sys.argv[1])
        if folder.is_dir():
            window._load_folder(folder)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()