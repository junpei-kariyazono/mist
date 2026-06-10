"""
app.py
======
MISTのメインウィンドウ。
SidePanelとPointCloudSceneを統合し、
TreeStore・las_io・projectと接続する。
"""

from __future__ import annotations
import sys
import numpy as np
from pathlib import Path

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget,
    QHBoxLayout, QFileDialog, QMessageBox,
    QInputDialog,
)
from PyQt5.QtCore import Qt

# core
sys.path.insert(0, str(Path(__file__).parent.parent))
from core.tree_store import TreeStore
from core.las_io import load_folder, export_tree, export_all_trees
from core.project import save_project, load_project

# ui
from ui.panel import SidePanel
from ui.scene import PointCloudScene, TREE_COLORS, SOURCE_COLOR


class MistApp(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MIST - Manual Individual tree Segmentation Tool")
        self.resize(1400, 900)

        # データ
        self.store = TreeStore()
        self.sources_attrs: dict = {}
        self.sources_meta: dict = {}
        self.project_dir: Path | None = None
        self.active_tree: str | None = None
        self._source_folder: Path | None = None

        self._setup_ui()
        self._setup_menu()

    # ══════════════════════════════════════════
    # UI構築
    # ══════════════════════════════════════════

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        # 左パネル
        self.panel = SidePanel()
        layout.addWidget(self.panel)

        # 3Dビュー
        self.scene = PointCloudScene(
            on_polygon_selected=self._on_polygon_selected
        )
        layout.addWidget(self.scene.canvas.native, stretch=1)

        # ダークテーマ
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
            QPushButton:hover { background-color: #3a3a3a; }
            QPushButton:pressed { background-color: #444; }
            QGroupBox {
                border: 1px solid #444;
                border-radius: 4px;
                margin-top: 8px;
                padding-top: 4px;
                font-weight: bold;
            }
            QGroupBox::title { subcontrol-position: top left; left: 8px; }
            QSlider::groove:horizontal {
                height: 4px; background: #444; border-radius: 2px;
            }
            QSlider::handle:horizontal {
                width: 12px; height: 12px;
                background: #4a9eff; border-radius: 6px;
                margin: -4px 0;
            }
            QScrollArea { border: none; }
            QLineEdit {
                background-color: #2d2d2d;
                border: 1px solid #555;
                padding: 3px;
                border-radius: 3px;
            }
        """)

        self._connect_signals()

    def _setup_menu(self):
        menubar = self.menuBar()

        # ファイルメニュー
        file_menu = menubar.addMenu("ファイル")

        act_open = file_menu.addAction("LASフォルダを開く")
        act_open.triggered.connect(self._on_open_folder)

        act_proj_save = file_menu.addAction("プロジェクト保存")
        act_proj_save.triggered.connect(self._on_save_project)

        act_proj_load = file_menu.addAction("プロジェクトを開く")
        act_proj_load.triggered.connect(self._on_load_project)

        file_menu.addSeparator()

        act_export_all = file_menu.addAction("全個体エクスポート")
        act_export_all.triggered.connect(self._on_export_all)

    def _connect_signals(self):
        p = self.panel

        p.sig_z_filter_changed.connect(self._on_z_filter)
        p.sig_z_filter_cleared.connect(self._on_z_clear)
        p.sig_source_visibility.connect(self._on_source_visibility)
        p.sig_tree_visibility.connect(self._on_tree_visibility)
        p.sig_tree_lock.connect(self._on_tree_lock)
        p.sig_tree_selected.connect(self._on_tree_selected)
        p.sig_polygon_select.connect(self._on_start_polygon)
        p.sig_clip_undo.connect(self._on_clip_undo)
        p.sig_clip_reset.connect(self._on_clip_reset)
        p.sig_new_tree.connect(self._on_new_tree)
        p.sig_save_project.connect(self._on_save_project)
        p.sig_export_all.connect(self._on_export_all)
        p.sig_export_active.connect(self._on_export_active)
        p.sig_top_view.connect(self.scene.set_top_view)
        p.sig_reset_camera.connect(self._on_reset_camera)

    # ══════════════════════════════════════════
    # データ読み込み
    # ══════════════════════════════════════════

    def _on_open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "LASファイルのフォルダを選択")
        if not folder:
            return
        self._load_folder(Path(folder))

    def _load_folder(self, folder: Path):
        self.setWindowTitle(f"MIST - 読み込み中...")
        QApplication.processEvents()

        try:
            data = load_folder(str(folder))
        except Exception as e:
            QMessageBox.critical(self, "エラー", str(e))
            return

        self._source_folder = folder
        self.store = TreeStore()
        self.sources_attrs = {}
        self.sources_meta = {}

        for name, (xyz, attrs, header, fmt) in data.items():
            self.store.add_source(name, xyz)
            self.sources_attrs[name] = attrs
            self.sources_meta[name] = (header, fmt)

        self._refresh_scene()
        self._refresh_panel()

        # Z範囲をパネルに設定
        all_z = np.concatenate([
            self.store.get_source_xyz(n)[:, 2]
            for n in self.store.sources
        ])
        self.panel.set_z_range(float(all_z.min()), float(all_z.max()))

        # カメラリセット
        all_xyz = np.vstack(list(self.store.sources.values()))
        self.scene.reset_camera(all_xyz)

        self.setWindowTitle(
            f"MIST - {folder.name}  ({len(data)} files loaded)"
        )

    # ══════════════════════════════════════════
    # シーン・パネル更新
    # ══════════════════════════════════════════

    def _refresh_scene(self):
        """TreeStoreの状態をシーンに反映する"""
        self.scene.clear_all_layers()

        # ソース点群を表示（グレー）
        visible = self.store.get_visible_xyz()
        for name, xyz in visible.items():
            if len(xyz) > 0:
                self.scene.set_layer(f"src:{name}", xyz, SOURCE_COLOR, point_size=1.5)

        # 個体点群を表示（カラー）
        for i, tree_id in enumerate(self.store.list_trees()):
            xyz = self.store.get_tree_xyz(tree_id)
            if len(xyz) > 0:
                color = TREE_COLORS[i % len(TREE_COLORS)]
                self.scene.set_layer(f"tree:{tree_id}", xyz, color, point_size=3.0)

    def _refresh_panel(self):
        """パネルのリストを更新する"""
        self.panel.update_sources(list(self.store.sources.keys()))
        self.panel.update_trees(
            self.store.list_trees(),
            self.store.view_state["locked_trees"]
        )

    # ══════════════════════════════════════════
    # パネルシグナルのハンドラ
    # ══════════════════════════════════════════

    def _on_z_filter(self, z_lo: float, z_hi: float):
        self.store.set_z_filter(z_lo, z_hi)
        self._refresh_scene()

    def _on_z_clear(self):
        self.store.clear_z_filter()
        self._refresh_scene()

    def _on_source_visibility(self, name: str, visible: bool):
        self.scene.set_layer_visible(f"src:{name}", visible)

    def _on_tree_visibility(self, tree_id: str, visible: bool):
        self.scene.set_layer_visible(f"tree:{tree_id}", visible)

    def _on_tree_lock(self, tree_id: str, locked: bool):
        if locked:
            self.store.lock_tree(tree_id)
        else:
            self.store.unlock_tree(tree_id)

    def _on_tree_selected(self, tree_id: str):
        self.active_tree = tree_id

    def _on_start_polygon(self):
        if not self.store.sources:
            QMessageBox.warning(self, "警告", "LASファイルを先に読み込んでください")
            return
        self.scene.start_polygon_selection()

    def _on_polygon_selected(self, polygon_xy: np.ndarray):
        """ポリゴン選択完了時のコールバック"""
        self.store.clip_by_polygon(polygon_xy)
        self._refresh_scene()

    def _on_clip_undo(self):
        ok = self.store.undo_clip()
        if ok:
            self._refresh_scene()
        else:
            self.statusBar().showMessage("クリップ履歴がありません", 2000)

    def _on_clip_reset(self):
        self.store.reset_clip()
        self._refresh_scene()

    def _on_new_tree(self, tree_id: str):
        if tree_id in self.store.trees:
            QMessageBox.warning(self, "警告", f"'{tree_id}' はすでに存在します")
            return
        self.store.create_tree(tree_id)
        self._refresh_panel()
        self.statusBar().showMessage(f"個体 '{tree_id}' を作成しました", 2000)

    def _on_reset_camera(self):
        if self.store.sources:
            all_xyz = np.vstack(list(self.store.sources.values()))
            self.scene.reset_camera(all_xyz)

    # ══════════════════════════════════════════
    # プロジェクト保存・読み込み
    # ══════════════════════════════════════════

    def _on_save_project(self):
        if not self.store.sources:
            QMessageBox.warning(self, "警告", "LASファイルを先に読み込んでください")
            return

        if self.project_dir is None:
            folder = QFileDialog.getExistingDirectory(self, "保存先フォルダを選択")
            if not folder:
                return
            self.project_dir = Path(folder) / "mist_project"

        try:
            save_project(self.store, self.sources_meta, self.project_dir)
            self.statusBar().showMessage(
                f"保存しました: {self.project_dir}", 3000
            )
        except Exception as e:
            QMessageBox.critical(self, "保存エラー", str(e))

    def _on_load_project(self):
        folder = QFileDialog.getExistingDirectory(self, "プロジェクトフォルダを選択")
        if not folder:
            return

        # LASフォルダも選択
        if not self.store.sources:
            las_folder = QFileDialog.getExistingDirectory(
                self, "LASファイルのフォルダを選択（ソースデータ）"
            )
            if las_folder:
                self._load_folder(Path(las_folder))
            else:
                return

        try:
            load_project(Path(folder), self.store)
            self.project_dir = Path(folder)
            self._refresh_scene()
            self._refresh_panel()
            self.statusBar().showMessage(
                f"読み込みました: {folder}", 3000
            )
        except Exception as e:
            QMessageBox.critical(self, "読み込みエラー", str(e))

    # ══════════════════════════════════════════
    # エクスポート
    # ══════════════════════════════════════════

    def _on_export_all(self):
        if not self.store.trees:
            QMessageBox.warning(self, "警告", "個体がありません")
            return

        out_dir = QFileDialog.getExistingDirectory(self, "出力先フォルダを選択")
        if not out_dir:
            return

        try:
            results = export_all_trees(
                self.store.trees,
                self.store.sources,
                self.sources_attrs,
                self.sources_meta,
                Path(out_dir) / "corrected",
            )
            ok = sum(1 for r in results.values() if r["status"] == "ok")
            ng = len(results) - ok
            QMessageBox.information(
                self, "完了",
                f"エクスポート完了\n成功: {ok}  失敗: {ng}\n出力先: {out_dir}/corrected"
            )
        except Exception as e:
            QMessageBox.critical(self, "エクスポートエラー", str(e))

    def _on_export_active(self):
        if self.active_tree is None:
            QMessageBox.warning(self, "警告", "アクティブ個体を選択してください")
            return

        out_dir = QFileDialog.getExistingDirectory(self, "出力先フォルダを選択")
        if not out_dir:
            return

        out_path = Path(out_dir) / f"{self.active_tree}_cor.las"
        try:
            export_tree(
                self.active_tree, self.store.trees,
                self.store.sources, self.sources_attrs, self.sources_meta,
                out_path
            )
            QMessageBox.information(self, "完了", f"保存しました:\n{out_path}")
        except Exception as e:
            QMessageBox.critical(self, "エクスポートエラー", str(e))

    # ══════════════════════════════════════════
    # キーボード
    # ══════════════════════════════════════════

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.scene.cancel_polygon_selection()
        super().keyPressEvent(event)


# ══════════════════════════════════════════
# エントリポイント
# ══════════════════════════════════════════

def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MistApp()
    window.show()

    # コマンドライン引数でフォルダ指定
    if len(sys.argv) > 1:
        folder = Path(sys.argv[1])
        if folder.is_dir():
            window._load_folder(folder)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()