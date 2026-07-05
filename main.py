"""
main.py
=======
MIST メインウィンドウ（最小構成）。

関数一覧：
──────────────────────────────────────
[内部処理：UI構築・シーン更新（MistApp内部）]
MistApp._setup_ui             ：　UI構築・シグナル接続
MistApp._open_project         ：　プロジェクトフォルダを読み込みTreeStoreを再構築
MistApp._redraw                ：　visible_indices + 選択状態をレイヤーに反映

[LeftPanel / RightPanelのpyqtSignalスロット（panel.sig_* / right_panel.sig_*に接続）]
MistApp._on_open_project     ：　プロジェクトフォルダ選択ダイアログを開く
MistApp._on_save_project     ：　Tree情報をプロジェクトフォルダに保存
MistApp._on_export_points    ：　選択したソース(未分類点)・個体の点群をLASファイルとして出力
MistApp._on_import_las       ：　LASファイルをプロジェクトにインポート
MistApp._on_source_visibility：　ソース表示/非表示の切り替え
MistApp._on_start_polygon    ：　ポリゴン選択モード開始
MistApp._on_hide_selected    ：　選択点を非表示にする（Hide）
MistApp._on_invert_selection ：　選択範囲を反転する（Invert）
MistApp._on_create_tree      ：　選択範囲から個体を作成
MistApp._on_tree_visibility  ：　個体の表示/非表示の切り替え
MistApp._on_source_color_changed：　ソースの色見本クリックによる色変更
MistApp._on_tree_color_changed  ：　個体の色見本クリックによる色変更
MistApp._on_clip_undo        ：　クリップをUndo
MistApp._on_clip_reset       ：　クリップを全表示にリセット
MistApp._on_height_range_changed：　高さクリップを適用
MistApp._on_height_range_reset  ：　高さクリップを解除
MistApp._on_height_range_preview：　高さクリップスライダー操作中のプレビュー平面を表示
MistApp._on_start_center_pick：　回転中心ピックモード開始
MistApp._on_start_identify   ：　所属表示ピックモード開始
MistApp._on_source_transfer_remain：　ソースの未分類点をすべてremainへ変換
MistApp._on_remain_visibility：　remain（範囲外）点群の表示/非表示を一括切り替え
MistApp._on_remain_near_visibility：　remain（近傍）点群の表示/非表示を一括切り替え
MistApp._on_remain_revert    ：　ソースのremain点（近傍/範囲外）をすべて未分類に戻す
MistApp._on_remain_highlighted：　Remain行のハイライト対象を3Dビューに反映

[PointCloudSceneからのコールバック（scene生成時にon_*として渡す）]
MistApp._on_polygon_selected   ：　ポリゴン確定時に選択範囲を更新
MistApp._on_selection_cancelled：　ポリゴン選択ボタンの状態をリセット
MistApp._on_center_pick        ：　クリック位置に最も近い点を回転中心に設定
MistApp._on_identify_pick      ：　クリック位置に最も近い点の所属(source/tree)をラベル表示

[Qt組み込みイベントのオーバーライド]
MistApp.keyPressEvent：　Escでポリゴン/中心ピックをキャンセル

[モジュール関数（クラス外）]
_points_in_polygon：　Ray casting法によるポリゴン内判定
main              ：　アプリ起動エントリポイント
"""

from __future__ import annotations
import sys
from pathlib import Path
import numpy as np

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout,
    QSplitter, QFileDialog, QMessageBox, QInputDialog, QProgressDialog,
)
from PyQt5.QtCore import Qt

from core.tree_store import TreeStore, REMAIN_ID, REMAIN_NEAR_ID
from core.las_io import load_las, save_las
from core import project_io
from core.distance import nearest_neighbor_min_distances, classify_by_distance
from ui.distance_table_dialog import DistanceTableDialog
from ui.left_panel import LeftPanel
from ui.right_panel import RightPanel
from ui.export_dialog import ExportSelectionDialog
from ui.scene import PointCloudScene, SELECTED_COLOR


CENTER_PICK_RADIUS_PX = 20  # 回転中心ピックの許容ピクセル距離
POINT_SIZE = 1
HIGHLIGHT_COLOR = [1.0, 1.0, 1.0]  # ハイライト時の点群色（白）
REMAIN_COLOR = [0.5, 0.5, 0.5]  # remain（意図的に捨てた点）の固定色（グレー、範囲外）
REMAIN_NEAR_COLOR = [1.0, 0.55, 0.0]  # 抽出で近傍と判定されたremain点の色（オレンジ）
MAX_DISPLAY_POINTS = 2_000_000  # 3DViewに描画する点数の上限（常時間引きバジェット）


class MistApp(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MIST")
        self.resize(1400, 900)

        self.store = TreeStore()
        self._selected: dict[int, np.ndarray] = {}  # source_id -> 選択中インデックス
        self.project_folder: Path | None = None
        self._xy_bounds: tuple[float, float, float, float] | None = None  # (x_min, x_max, y_min, y_max)
        self._highlighted_source_id: int | None = None
        self._highlighted_tree_id: int | None = None
        self._highlighted_remain_source_id: int | None = None
        self._identify_active = False  # Identify由来のハイライト中か（Escで戻す対象）
        self._target_source_id: int | None = None
        self._source_distances: dict[int, float] = {}  # source_id -> ターゲットとの最小距離

        self._setup_ui()

    def _show_busy(self, message: str) -> QProgressDialog:
        dlg = QProgressDialog(message, None, 0, 0, self)
        dlg.setWindowTitle("処理中")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setCancelButton(None)
        dlg.show()
        QApplication.processEvents()
        return dlg

    # ──────────────────────────────────────
    # UI構築
    # ──────────────────────────────────────

    def _setup_ui(self):
        central = QWidget()
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.setCentralWidget(central)

        # 左パネルは固定幅。スプリッタの外に置き、可変に見えるハンドルを出さない
        self.panel = LeftPanel()
        h.addWidget(self.panel)

        # 3Dビューと右パネルだけをスプリッタに入れる（右パネルはリサイズ可能のまま）
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(4)
        splitter.setChildrenCollapsible(False)

        self.scene = PointCloudScene(
            on_polygon_selected=self._on_polygon_selected,
            on_selection_cancelled=self._on_selection_cancelled,
            on_center_pick=self._on_center_pick,
            on_identify_pick=self._on_identify_pick,
        )
        splitter.addWidget(self.scene.canvas.native)

        self.right_panel = RightPanel()
        splitter.addWidget(self.right_panel)

        splitter.setStretchFactor(0, 1)   # scene が伸縮
        splitter.setStretchFactor(1, 0)   # right_panel は維持
        splitter.setSizes([800, 220])

        h.addWidget(splitter, 1)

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
            QScrollArea { border: none; }
        """)

        # パネルの各ボタンに関数を設定する
        p = self.panel
        p.sig_open_project.connect(self._on_open_project)
        p.sig_save_project.connect(self._on_save_project)
        p.sig_import_las.connect(self._on_import_las)
        p.sig_export_las.connect(self._on_export_points)
        p.sig_polygon_select.connect(self._on_start_polygon)
        p.sig_clip_undo.connect(self._on_clip_undo)
        p.sig_clip_reset.connect(self._on_clip_reset)
        p.sig_hide_selected.connect(self._on_hide_selected)
        p.sig_invert_selection.connect(self._on_invert_selection)
        p.sig_create_tree.connect(self._on_create_tree)
        p.sig_clear_selection.connect(self._on_clear_selection)
        p.sig_center_pick.connect(self._on_start_center_pick)
        p.sig_identify_pick.connect(self._on_start_identify)
        p.sig_height_range_changed.connect(self._on_height_range_changed)
        p.sig_height_range_reset.connect(self._on_height_range_reset)
        p.sig_height_range_preview.connect(self._on_height_range_preview)

        rp = self.right_panel
        rp.sig_source_visibility.connect(self._on_source_visibility)
        rp.sig_source_color_changed.connect(self._on_source_color_changed)
        rp.sig_source_lock_changed.connect(self._on_source_lock_changed)
        rp.sig_source_highlighted.connect(self._on_source_highlighted)
        rp.sig_tree_visibility.connect(self._on_tree_visibility)
        rp.sig_tree_color_changed.connect(self._on_tree_color_changed)
        rp.sig_tree_lock_changed.connect(self._on_tree_lock_changed)
        rp.sig_tree_highlighted.connect(self._on_tree_highlighted)
        rp.sig_tree_renamed.connect(self._on_tree_renamed)
        rp.sig_source_all_visible.connect(self._on_source_all_visible)
        rp.sig_tree_all_visible.connect(self._on_tree_all_visible)
        rp.sig_source_transfer_remain.connect(self._on_source_transfer_remain)
        rp.sig_remain_visibility.connect(self._on_remain_visibility)
        rp.sig_remain_near_visibility.connect(self._on_remain_near_visibility)
        rp.sig_remain_revert.connect(self._on_remain_revert)
        rp.sig_remain_highlighted.connect(self._on_remain_highlighted)
        rp.sig_target_source_changed.connect(self._on_target_source_changed)
        rp.sig_show_distance_table_clicked.connect(self._on_show_distance_table_clicked)
        rp.sig_extract_remain_neighbors_clicked.connect(self._on_extract_remain_neighbors_clicked)

    # ──────────────────────────────────────
    # プロジェクト読み込み・LASインポート
    # ──────────────────────────────────────

    def _on_open_project(self):
        folder = QFileDialog.getExistingDirectory(self, "プロジェクトフォルダを選択")
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            self._open_project(Path(folder))

    def _open_project(self, folder: Path):
        source_names, tree_names = project_io.load_project_meta(folder)

        self.store = TreeStore()
        tree_assignments: dict[int, np.ndarray] = {}

        progress = QProgressDialog("プロジェクトを読み込み中...", None, 0, len(source_names), self)
        progress.setWindowTitle("読み込み中")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setCancelButton(None)

        try:
            for i, source_id in enumerate(sorted(source_names)):
                progress.setLabelText(f"読み込み中: {source_names[source_id]}")
                progress.setValue(i)
                QApplication.processEvents()
                xyz = project_io.load_source_xyz(folder, source_id)
                self.store.add_source(source_names[source_id], xyz)
                assignments = project_io.load_tree_assignments(folder, source_id)
                if assignments is not None:
                    tree_assignments[source_id] = assignments
            progress.setValue(len(source_names))
            progress.close()
        except Exception as e:
            progress.close()
            QMessageBox.critical(self, "エラー", str(e))
            return

        if tree_names:
            self.store.load_segmentation(tree_names, tree_assignments)

        self.project_folder = folder
        self._selected = {}
        self._target_source_id = None
        self._source_distances = {}
        self.right_panel.reset_target()
        self._redraw()
        self._refresh_source_panel()
        self.right_panel.update_tree_list(self.store.tree_names, self.store.tree_colors, self.store.view_state["tree_locked"])
        self._refresh_remain_panel()
        self.panel.set_hide_button_enabled(False)

        n_pts = sum(len(v) for v in self.store.sources.values())
        if self.store.sources:
            all_xyz = np.vstack(list(self.store.sources.values()))
            self.scene.reset_camera(all_xyz)
            self._xy_bounds = (
                float(all_xyz[:, 0].min()), float(all_xyz[:, 0].max()),
                float(all_xyz[:, 1].min()), float(all_xyz[:, 1].max()),
            )
            self.panel.set_height_bounds(float(all_xyz[:, 2].min()), float(all_xyz[:, 2].max()))

        self.setWindowTitle(
            f"MIST — {folder.name}  ({len(source_names)} source(s), {n_pts:,} pts)"
        )
        self.panel.set_status(f"プロジェクトを開きました: {len(source_names)} ソース")

    def _on_import_las(self):
        if self.project_folder is None:
            QMessageBox.warning(self, "警告", "先にプロジェクトを開いてください")
            return

        paths, _ = QFileDialog.getOpenFileNames(
            self, "LASファイルを選択", "", "LAS files (*.las *.laz)"
        )
        if not paths:
            return

        progress = QProgressDialog("LASファイルを読み込み中...", None, 0, len(paths), self)
        progress.setWindowTitle("読み込み中")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setCancelButton(None)

        try:
            for i, p in enumerate(paths):
                path = Path(p)
                progress.setValue(i)
                QApplication.processEvents()

                def _cb(done, total, _name=path.name):
                    pct = int(done / total * 100) if total else 0
                    progress.setLabelText(
                        f"読み込み中: {_name}\n{done:,} / {total:,} pts  ({pct}%)"
                    )
                    QApplication.processEvents()

                xyz = load_las(path, on_progress=_cb)
                source_id = self.store.add_source(path.name, xyz)
                progress.setLabelText(f"保存中: {path.name}")
                QApplication.processEvents()
                project_io.save_source_xyz(self.project_folder, source_id, xyz)
            progress.setValue(len(paths))
        except Exception as e:
            progress.close()
            QMessageBox.critical(self, "エラー", str(e))
            return

        project_io.save_project_meta(
            self.project_folder, self.store.source_names, self.store.tree_names,
        )

        self._selected = {}
        self._target_source_id = None
        self._source_distances = {}
        self.right_panel.reset_target()
        self._redraw()
        self._refresh_source_panel()
        self.right_panel.update_tree_list(self.store.tree_names, self.store.tree_colors, self.store.view_state["tree_locked"])
        self._refresh_remain_panel()
        self.panel.set_hide_button_enabled(False)

        all_xyz = np.vstack(list(self.store.sources.values()))
        self.scene.reset_camera(all_xyz)
        self._xy_bounds = (
            float(all_xyz[:, 0].min()), float(all_xyz[:, 0].max()),
            float(all_xyz[:, 1].min()), float(all_xyz[:, 1].max()),
        )
        self.panel.set_height_bounds(float(all_xyz[:, 2].min()), float(all_xyz[:, 2].max()))

        n_pts = sum(len(v) for v in self.store.sources.values())
        self.setWindowTitle(
            f"MIST — {self.project_folder.name}  "
            f"({len(self.store.source_names)} source(s), {n_pts:,} pts)"
        )
        self.panel.set_status(f"{len(paths)} ファイルをインポートしました")

    def _on_save_project(self):
        if self.project_folder is None:
            QMessageBox.warning(self, "警告", "先にプロジェクトを開いてください")
            return

        project_io.save_project_meta(
            self.project_folder, self.store.source_names, self.store.tree_names,
        )
        for source_id, assignments in self.store.tree_assignments.items():
            project_io.save_tree_assignments(self.project_folder, source_id, assignments)

        self.panel.set_status(f"プロジェクトを保存しました（{len(self.store.tree_names)} 個体）")

    def _on_export_points(self):
        if not self.store.source_names and not self.store.tree_names:
            QMessageBox.warning(self, "警告", "出力可能な点群がありません")
            return

        far_counts = self.store.remain_counts()
        near_counts = self.store.remain_near_counts()
        combined_remain_counts = {
            sid: far_counts.get(sid, 0) + near_counts.get(sid, 0)
            for sid in set(far_counts) | set(near_counts)
        }
        selection = ExportSelectionDialog.get_selected_ids(
            self, self.store.source_names, self.store.source_colors,
            self.store.tree_names, self.store.tree_colors,
            combined_remain_counts,
        )
        if selection is None:
            return
        selected_source_ids, selected_tree_ids, selected_remain_source_ids = selection
        if not selected_source_ids and not selected_tree_ids and not selected_remain_source_ids:
            QMessageBox.warning(self, "警告", "出力対象が選択されていません")
            return

        folder = QFileDialog.getExistingDirectory(self, "出力先フォルダを選択")
        if not folder:
            return
        folder = Path(folder)

        n_sources = 0
        if selected_source_ids:
            source_dir = folder / "sources"
            source_dir.mkdir(exist_ok=True)
            for source_id in selected_source_ids:
                name = self.store.source_names[source_id]
                idx = np.where(self.store.tree_assignments[source_id] == 0)[0]
                if len(idx) == 0:
                    continue
                save_las(source_dir / f"{Path(name).stem}.las", self.store.sources[source_id][idx])
                n_sources += 1

        n_trees = 0
        if selected_tree_ids:
            tree_dir = folder / "trees"
            tree_dir.mkdir(exist_ok=True)
            for tree_id in selected_tree_ids:
                name = self.store.tree_names[tree_id]
                parts = []
                for source_id, assignments in self.store.tree_assignments.items():
                    idx = np.where(assignments == tree_id)[0]
                    if len(idx) > 0:
                        parts.append(self.store.sources[source_id][idx])
                if not parts:
                    continue
                save_las(tree_dir / f"{name}.las", np.vstack(parts))
                n_trees += 1

        n_remain = 0
        n_remain_near = 0
        if selected_remain_source_ids:
            for source_id in selected_remain_source_ids:
                assignments = self.store.tree_assignments[source_id]
                name = Path(self.store.source_names[source_id]).stem
                far_idx = np.where(assignments == REMAIN_ID)[0]
                if len(far_idx) > 0:
                    remain_dir = folder / "remain"
                    remain_dir.mkdir(exist_ok=True)
                    save_las(remain_dir / f"{name}.las", self.store.sources[source_id][far_idx])
                    n_remain += 1
                near_idx = np.where(assignments == REMAIN_NEAR_ID)[0]
                if len(near_idx) > 0:
                    near_dir = folder / "remain_near"
                    near_dir.mkdir(exist_ok=True)
                    save_las(near_dir / f"{name}.las", self.store.sources[source_id][near_idx])
                    n_remain_near += 1

        self.panel.set_status(
            f"{n_sources} ソース・{n_trees} 個体・{n_remain} remain・{n_remain_near} remain(近傍)をLAS出力しました: {folder}"
        )

    # ──────────────────────────────────────
    # シーン更新
    # ──────────────────────────────────────

    def _redraw(self):
        """選択可能点の集合(visible_indices)を、選択状態(self._selected)に応じて描画する。

        - 未分類かつ非選択 → src:<name>（白）
        - 個体に属しかつ非選択 → tree:<tree_id>（個体色、ソース横断でまとめる）
        - remain(REMAIN_ID/REMAIN_NEAR_ID)かつ非選択・ハイライト中 → remain:<source_id>（白、近傍/範囲外まとめて）
        - remain かつ非選択・非ハイライト → tree_assignmentsの値で近傍/範囲外に分割し
          remain_near:<source_id>（REMAIN_NEAR_ID、オレンジ）/ remain_far:<source_id>（REMAIN_ID、グレー）
        - 選択中の点 → sel（赤、所属に関わらずまとめて1レイヤー）

        描画点数が MAX_DISPLAY_POINTS を超えるときは xyz をストライド間引きして常に上限以下に抑える
        （3DViewを軽くするための表示専用の間引き）。選択・クリップ・出力はフル解像度の
        store.sources を使うため、間引きは見た目だけに作用し、結果には影響しない。
        選択レイヤー(sel)は間引かない。
        """
        candidates = self.store.view_state["visible_indices"]
        self.scene.clear_all_layers()
        sel_parts = []
        tree_parts: dict[int, list[np.ndarray]] = {}
        remain_parts: dict[int, np.ndarray] = {}

        # 描画対象の総点数からストライド幅を算出（step==1 で実質間引き無し）
        total = sum(len(indices) for indices in candidates.values())
        step = 1 if total <= MAX_DISPLAY_POINTS else -(-total // MAX_DISPLAY_POINTS)  # ceil

        for source_id, indices in candidates.items():
            sel = self._selected.get(source_id, np.array([], dtype=np.int32))
            non_sel = np.setdiff1d(indices, sel, assume_unique=True)
            ids = self.store.tree_assignments[source_id]
            non_sel_ids = ids[non_sel]

            unclassified = non_sel[non_sel_ids == 0]
            if len(unclassified) > 0:
                color = HIGHLIGHT_COLOR if source_id == self._highlighted_source_id else self.store.source_colors[source_id]
                self.scene.set_layer(f"src:{source_id}", self.store.sources[source_id][unclassified][::step],
                                      color, point_size=POINT_SIZE)

            for tree_id in self.store.tree_names:
                idx = non_sel[non_sel_ids == tree_id]
                if len(idx) > 0:
                    tree_parts.setdefault(tree_id, []).append(self.store.sources[source_id][idx])

            remain_idx = non_sel[(non_sel_ids == REMAIN_ID) | (non_sel_ids == REMAIN_NEAR_ID)]
            if len(remain_idx) > 0:
                remain_parts[source_id] = remain_idx

            if len(sel) > 0:
                sel_parts.append(self.store.sources[source_id][sel])

        for tree_id, parts in tree_parts.items():
            color = HIGHLIGHT_COLOR if tree_id == self._highlighted_tree_id else self.store.tree_colors[tree_id]
            self.scene.set_layer(f"tree:{tree_id}", np.vstack(parts)[::step], color, point_size=POINT_SIZE)

        for source_id, remain_idx in remain_parts.items():
            src_xyz = self.store.sources[source_id]
            if source_id == self._highlighted_remain_source_id:
                self.scene.set_layer(f"remain:{source_id}", src_xyz[remain_idx][::step], HIGHLIGHT_COLOR, point_size=POINT_SIZE)
                continue
            sub_ids = self.store.tree_assignments[source_id][remain_idx]
            near_idx = remain_idx[sub_ids == REMAIN_NEAR_ID]
            far_idx = remain_idx[sub_ids == REMAIN_ID]
            if len(near_idx) > 0:
                self.scene.set_layer(f"remain_near:{source_id}", src_xyz[near_idx][::step], REMAIN_NEAR_COLOR, point_size=POINT_SIZE)
            if len(far_idx) > 0:
                self.scene.set_layer(f"remain_far:{source_id}", src_xyz[far_idx][::step], REMAIN_COLOR, point_size=POINT_SIZE)

        if sel_parts:
            self.scene.set_layer("sel", np.vstack(sel_parts), SELECTED_COLOR, point_size=POINT_SIZE)

    # ──────────────────────────────────────
    # ハンドラ
    # ──────────────────────────────────────

    def _on_source_visibility(self, source_id: int, visible: bool):
        self.store.set_source_visible(source_id, visible)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()

    def _on_source_all_visible(self, visible: bool):
        for source_id in self.store.sources:
            self.store.set_source_visible(source_id, visible)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._refresh_source_panel()
        self._redraw()

    def _on_tree_all_visible(self, visible: bool):
        for tree_id in self.store.tree_names:
            self.store.set_tree_visible(tree_id, visible)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self.right_panel.update_tree_list(
            self.store.tree_names,
            self.store.tree_colors,
            self.store.view_state["tree_locked"],
            self.store.view_state["tree_visible"],
        )
        self._redraw()

    def _refresh_source_panel(self):
        self.right_panel.update_sources(
            self.store.source_names,
            self.store.source_colors,
            self.store.unclassified_percent(),
            self.store.view_state["source_locked"],
            self.store.view_state["source_visible"],
        )

    def _refresh_remain_panel(self):
        self.right_panel.update_remain(
            self.store.remain_counts(),
            self.store.remain_near_counts(),
            self.store.source_names,
            self.store.view_state["remain_visible"],
            self.store.view_state["remain_near_visible"],
        )

    def _on_target_source_changed(self, source_id: int):
        self._target_source_id = source_id
        self._redraw()

    def _compute_target_distances(self, parent: QWidget) -> bool:
        """ターゲットSourceを基準に他の全Sourceとの最近傍距離を計算する。

        DistanceTableDialogの「計算」ボタンから呼ばれる。progressダイアログはdialog側に
        重ねて表示したいので、parentとしてダイアログを受け取る（モーダルの子として正しく
        前面に出す＆モーダルブロックするため、self(メインウィンドウ)ではなくdialogを渡す）。
        """
        if self._target_source_id is None:
            QMessageBox.warning(parent, "警告", "ターゲットSourceを選択してください")
            return False
        target_id = self._target_source_id
        others = {sid: xyz for sid, xyz in self.store.sources.items() if sid != target_id}
        if not others:
            QMessageBox.information(parent, "情報", "比較対象の他のSourceがありません")
            return False
        progress = QProgressDialog("距離を計算中...", None, 0, len(others), parent)
        progress.setWindowTitle("処理中")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setCancelButton(None)

        def _cb(done, total, source_id):
            name = self.store.source_names[source_id]
            progress.setLabelText(f"計算中: {name}  ({done + 1} / {total})")
            progress.setValue(done)
            QApplication.processEvents()

        self._source_distances = nearest_neighbor_min_distances(
            self.store.sources[target_id], others, on_progress=_cb
        )
        progress.setValue(len(others))
        progress.close()
        self._refresh_source_panel()
        name = self.store.source_names[target_id]
        self.panel.set_status(f"{name} を基準に {len(others)} 件のSourceとの距離を計算しました")
        return True

    def _build_distance_rows(self):
        """DistanceTableDialog用の行データと、タイトルに使うターゲット名を組み立てる。"""
        unclassified = self.store.unclassified_percent()
        rows = []
        for source_id, name in self.store.source_names.items():
            display_name = Path(name).stem
            if source_id == self._target_source_id:
                display_name = f"★ {display_name}"
            rows.append((
                source_id,
                display_name,
                len(self.store.sources[source_id]),
                unclassified.get(source_id, 0.0),
                self._source_distances.get(source_id),
            ))
        target_name = (
            Path(self.store.source_names[self._target_source_id]).stem
            if self._target_source_id is not None else None
        )
        return rows, target_name

    def _on_show_distance_table_clicked(self):
        if not self.store.sources:
            QMessageBox.information(self, "情報", "Sourceが読み込まれていません")
            return
        rows, target_name = self._build_distance_rows()
        dialog = DistanceTableDialog(self, target_name, rows)

        def _on_compute():
            if self._compute_target_distances(dialog):
                new_rows, _ = self._build_distance_rows()
                dialog.update_rows(new_rows)

        dialog.sig_compute_clicked.connect(_on_compute)
        dialog.exec_()

    def _on_extract_remain_neighbors_clicked(self, threshold: float):
        """ターゲットSourceの近傍○○m以内のRemain点を近傍(REMAIN_NEAR_ID)/範囲外(REMAIN_ID)に再分類する。

        判定対象は全ソース（ターゲット自身を含む）の現在のRemain点（範囲外・近傍を問わず
        tree_assignments が REMAIN_ID または REMAIN_NEAR_ID、可視/ロック状態は無視）。選択状態
        (self._selected)には触れない。TreeStore.apply_remain_near が tree_assignments を冪等に
        書き換える（しきい値変更のたびにRemainプール全体を再分類）。_redraw()がその値を見て
        remain_near:<source_id>（オレンジ）とremain_far:<source_id>（グレー）に分けて描画する。
        """
        if self._target_source_id is None:
            QMessageBox.warning(self, "警告", "ターゲットにSourceを選択してください")
            return
        target_id = self._target_source_id
        target_xyz = self.store.sources[target_id]

        remain_idx_by_source = {
            sid: np.where(
                (self.store.tree_assignments[sid] == REMAIN_ID)
                | (self.store.tree_assignments[sid] == REMAIN_NEAR_ID)
            )[0]
            for sid in self.store.sources
        }
        remain_xyz_by_source = {sid: self.store.sources[sid][idx] for sid, idx in remain_idx_by_source.items()}
        if not any(len(xyz) > 0 for xyz in remain_xyz_by_source.values()):
            QMessageBox.information(self, "情報", "Remain点がありません")
            return

        dlg = self._show_busy("Remainから抽出中...")
        near_mask_by_source = classify_by_distance(target_xyz, remain_xyz_by_source, threshold)

        full_near_mask_by_source: dict[int, np.ndarray] = {}
        n_near = 0
        n_far = 0
        for sid, mask in near_mask_by_source.items():
            idx = remain_idx_by_source[sid]
            n_near += int(mask.sum())
            n_far += len(idx) - int(mask.sum())
            full_mask = np.zeros(len(self.store.sources[sid]), dtype=bool)
            full_mask[idx] = mask
            full_near_mask_by_source[sid] = full_mask

        self.store.apply_remain_near(full_near_mask_by_source)
        self._refresh_remain_panel()
        self._redraw()
        dlg.close()

        source_name = Path(self.store.source_names[target_id]).stem
        self.panel.set_status(
            f"{source_name} から {threshold:g}m 以内のRemain点を近傍 {n_near:,} 点／範囲外 {n_far:,} 点に分類しました"
        )

    def _on_source_transfer_remain(self, source_id: int):
        count = self.store.transfer_unclassified_to_remain(source_id)
        self._redraw()
        self._refresh_source_panel()
        self._refresh_remain_panel()
        name = self.store.source_names[source_id]
        pct = self.store.unclassified_percent().get(source_id, 0.0)
        self.panel.set_status(f"{name}: {count:,} 点をRemainへ移動しました（未分類 残り{pct:.0f}%）")

    def _on_remain_visibility(self, visible: bool):
        self.store.set_remain_visible(visible)
        self._redraw()

    def _on_remain_near_visibility(self, visible: bool):
        self.store.set_remain_near_visible(visible)
        self._redraw()

    def _on_remain_revert(self, source_id: int):
        count = self.store.revert_remain_to_unclassified(source_id)
        self._redraw()
        self._refresh_source_panel()
        self._refresh_remain_panel()
        name = self.store.source_names[source_id]
        self.panel.set_status(f"{name}: {count:,} 点をRemainから未分類に戻しました")

    def _on_remain_highlighted(self, sid: int):
        self._highlighted_remain_source_id = sid if sid >= 1 else None
        self._redraw()

    def _on_start_polygon(self):
        if not self.store.sources:
            QMessageBox.warning(self, "警告", "LASファイルを先に読み込んでください")
            self.panel.reset_polygon_button()
            return
        self.scene.start_polygon_selection()

    def _on_polygon_selected(self, screen_pts: np.ndarray):
        """
        ポリゴン確定時のコールバック。

        旧実装: スクリーン座標 → ワールド座標に変換してから判定
                （カメラ角度・FOVの手計算ミスで選択がズレやすかった）

        新実装: 点群をスクリーン座標に投影し、
                スクリーン空間でポリゴン内判定
                → 「見えた通りに選択」が正確に実現できる
        """
        self.panel.reset_polygon_button()
        dlg = self._show_busy("選択範囲を計算中...")

        candidates = self.store.view_state["selectable_indices"]

        for source_id, indices in candidates.items():
            if len(indices) == 0:
                continue

            xyz = self.store.sources[source_id][indices]  # (M, 3) ワールド座標

            # ワールド座標 → スクリーン座標に投影（カメラ後方の点はvalid=Falseになる）
            projected, valid = self.scene.world_to_screen(xyz)  # (M, 2), (M,)

            # スクリーン空間でポリゴン内判定（カメラ後方の点は除外）
            inside = valid & _points_in_polygon(projected, screen_pts)

            if inside.any():
                new_sel = indices[inside].astype(np.int32)
                if source_id in self._selected:
                    self._selected[source_id] = np.union1d(self._selected[source_id], new_sel).astype(np.int32)
                else:
                    self._selected[source_id] = new_sel

        n_sel = sum(len(v) for v in self._selected.values())
        print(f"[MAIN] selected: {n_sel} pts")

        self._redraw()
        dlg.close()

        self.panel.set_status(f"選択: {n_sel:,} pts → 非表示ボタンで隠す")
        self.panel.set_hide_button_enabled(len(self._selected) > 0)

    def _on_selection_cancelled(self):
        self.panel.reset_polygon_button()

    def _on_hide_selected(self):
        if not self._selected:
            return
        dlg = self._show_busy("クリップ中...")
        self.store.clip_by_indices_exclude(self._selected)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()
        dlg.close()
        n = sum(len(v) for v in self.store.view_state["visible_indices"].values())
        self.panel.set_status(f"非表示にしました: 残り {n:,} pts")

    def _on_invert_selection(self):
        """選択範囲を反転する。selectable_indices（選択可能な点）を母集合とし、
        現在の選択を差し引いた残りを新しい選択にする。ロック点・非表示点・既選択点は
        母集合に含まれないため自動的に反転対象外になる。"""
        candidates = self.store.view_state["selectable_indices"]
        new_sel = {}
        for source_id, sel_idx in candidates.items():
            inv = np.setdiff1d(sel_idx, self._selected.get(source_id, np.array([], dtype=np.int32)))
            if len(inv) > 0:
                new_sel[source_id] = inv.astype(np.int32)
        self._selected = new_sel
        n = sum(len(v) for v in self._selected.values())
        self.panel.set_hide_button_enabled(len(self._selected) > 0)
        self._redraw()
        self.panel.set_status(f"選択を反転: {n:,} pts")

    def _on_create_tree(self):
        if not self._selected:
            return
        default_name = f"tree_{len(self.store.tree_names) + 1:03d}"
        name, ok = QInputDialog.getText(self, "個体を作成", "個体名:", text=default_name)
        if not ok:
            return
        name = name.strip() or default_name

        self.store.create_tree(name, self._selected)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()
        self.right_panel.update_tree_list(self.store.tree_names, self.store.tree_colors, self.store.view_state["tree_locked"])
        self._refresh_source_panel()
        self.panel.set_status(f"{name} を作成しました（計{len(self.store.tree_names)}個体）")

    def _on_clear_selection(self):
        if not self._selected:
            return
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()
        self.panel.set_status("選択を解除しました")

    def _on_tree_visibility(self, tree_id: int, visible: bool):
        self.store.set_tree_visible(tree_id, visible)
        # 表示中の選択範囲が見えなくなる組み合わせを避けるため選択をリセット
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()

    def _on_source_color_changed(self, source_id: int, color: list):
        self.store.set_source_color(source_id, color)
        self._refresh_source_panel()
        self._redraw()

    def _on_tree_color_changed(self, tree_id: int, color: list):
        self.store.set_tree_color(tree_id, color)
        self.right_panel.update_tree_list(self.store.tree_names, self.store.tree_colors, self.store.view_state["tree_locked"])
        self._redraw()

    def _on_source_lock_changed(self, source_id: int, locked: bool):
        self.store.set_source_locked(source_id, locked)

    def _on_tree_lock_changed(self, tree_id: int, locked: bool):
        self.store.set_tree_locked(tree_id, locked)

    def _on_source_highlighted(self, sid: int):
        self._identify_active = False  # パネル由来のハイライトに切替（Escでは消さない）
        self._highlighted_source_id = sid if sid >= 1 else None
        self._highlighted_tree_id = None
        self._redraw()

    def _on_tree_highlighted(self, tid: int):
        self._identify_active = False  # パネル由来のハイライトに切替（Escでは消さない）
        self._highlighted_tree_id = tid if tid >= 1 else None
        self._highlighted_source_id = None
        self._redraw()

    def _on_tree_renamed(self, tree_id: int, new_name: str):
        self.store.rename_tree(tree_id, new_name)
        if self.project_folder is not None:
            project_io.save_project_meta(
                self.project_folder, self.store.source_names, self.store.tree_names,
            )
        self.right_panel.update_tree_list(
            self.store.tree_names, self.store.tree_colors, self.store.view_state["tree_locked"],
        )

    def _on_height_range_changed(self, z_min: float, z_max: float):
        self.store.set_height_range((z_min, z_max))
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self.scene.hide_height_clip_preview()
        self._redraw()
        n = sum(len(v) for v in self.store.view_state["visible_indices"].values())
        self.panel.set_status(f"高さクリップを適用: Z={z_min:.2f}〜{z_max:.2f} ({n:,} pts)")

    def _on_height_range_reset(self):
        self.store.set_height_range(None)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self.scene.hide_height_clip_preview()
        self._redraw()
        n = sum(len(v) for v in self.store.view_state["visible_indices"].values())
        self.panel.set_status(f"高さクリップを解除しました: {n:,} pts")

    def _on_height_range_preview(self, z_min: float, z_max: float):
        if self._xy_bounds is None:
            return
        self.scene.set_height_clip_preview(z_min, z_max, self._xy_bounds)

    def _on_clip_undo(self):
        dlg = self._show_busy("処理中...")
        ok = self.store.undo_clip()
        if ok:
            self._redraw()
            dlg.close()
            self.panel.set_status("Undo しました")
        else:
            dlg.close()
            self.panel.set_status("履歴がありません")

    def _on_clip_reset(self):
        dlg = self._show_busy("処理中...")
        self.store.reset_clip()
        self._redraw()
        dlg.close()
        n = sum(len(v) for v in self.store.view_state["visible_indices"].values())
        self.panel.set_status(f"全表示に戻しました: {n:,} pts")

    def _on_start_center_pick(self):
        if not self.store.sources:
            QMessageBox.warning(self, "警告", "LASファイルを先に読み込んでください")
            self.panel.reset_center_pick_button()
            return
        self.scene.start_center_pick_mode()

    def _on_center_pick(self, screen_pt: list[float]):
        self.panel.reset_center_pick_button()
        screen_pt = np.array(screen_pt)

        best_xyz = None
        best_dist2 = None
        for source_id, indices in self.store.view_state["visible_indices"].items():
            if len(indices) == 0:
                continue
            xyz = self.store.sources[source_id][indices]
            projected, valid = self.scene.world_to_screen(xyz)
            if not valid.any():
                continue
            d2 = np.where(valid, np.sum((projected - screen_pt) ** 2, axis=1), np.inf)
            i = np.argmin(d2)
            if best_dist2 is None or d2[i] < best_dist2:
                best_dist2 = d2[i]
                best_xyz = xyz[i]

        if best_xyz is None or best_dist2 > CENTER_PICK_RADIUS_PX ** 2:
            self.panel.set_status("回転中心: 近くに点が見つかりませんでした")
            return

        self.scene.set_camera_center(best_xyz)
        self.panel.set_status(
            f"回転中心を移動: ({best_xyz[0]:.2f}, {best_xyz[1]:.2f}, {best_xyz[2]:.2f})"
        )

    def _on_start_identify(self):
        if not self.store.sources:
            QMessageBox.warning(self, "警告", "LASファイルを先に読み込んでください")
            self.panel.reset_identify_button()
            return
        self.scene.start_identify_mode()

    def _on_identify_pick(self, screen_pt: list[float]):
        self.panel.reset_identify_button()
        screen_pt = np.array(screen_pt)

        best_xyz = None
        best_dist2 = None
        best_source_id = None
        best_idx = None
        for source_id, indices in self.store.view_state["visible_indices"].items():
            if len(indices) == 0:
                continue
            xyz = self.store.sources[source_id][indices]
            projected, valid = self.scene.world_to_screen(xyz)
            if not valid.any():
                continue
            d2 = np.where(valid, np.sum((projected - screen_pt) ** 2, axis=1), np.inf)
            i = np.argmin(d2)
            if best_dist2 is None or d2[i] < best_dist2:
                best_dist2 = d2[i]
                best_xyz = xyz[i]
                best_source_id = source_id
                best_idx = int(indices[i])

        if best_xyz is None or best_dist2 > CENTER_PICK_RADIUS_PX ** 2:
            self.scene.hide_pick_label()
            self.panel.set_status("No point near the click")
            return

        aid = int(self.store.tree_assignments[best_source_id][best_idx])
        if aid == 0:
            text = f"source / {self.store.source_names[best_source_id]}"
            self._highlighted_source_id = best_source_id
            self._highlighted_tree_id = None
        elif aid == REMAIN_ID:
            text = f"remain / {self.store.source_names[best_source_id]}"
            self._highlighted_source_id = None
            self._highlighted_tree_id = None
        elif aid == REMAIN_NEAR_ID:
            text = f"remain(近傍) / {self.store.source_names[best_source_id]}"
            self._highlighted_source_id = None
            self._highlighted_tree_id = None
        else:
            text = f"tree / {self.store.tree_names[aid]}"
            self._highlighted_tree_id = aid
            self._highlighted_source_id = None

        self._identify_active = True
        self.right_panel.set_highlight(self._highlighted_source_id, self._highlighted_tree_id)
        self.scene.show_pick_label(text)
        self.panel.set_status(text)
        self._redraw()

    # ──────────────────────────────────────
    # キーボード
    # ──────────────────────────────────────

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.scene.cancel_polygon_selection()
            self.scene.cancel_center_pick_mode()
            self.scene.cancel_identify_mode()
            self.scene.hide_pick_label()
            self.panel.reset_center_pick_button()
            self.panel.reset_identify_button()
            if self._identify_active:
                self._identify_active = False
                self._highlighted_source_id = None
                self._highlighted_tree_id = None
                self.right_panel.set_highlight(None, None)
                self._redraw()
            event.accept()
            return

        # 押しっぱなしによる連続発火は無視（以降のショートカットのみ対象）
        if event.isAutoRepeat():
            super().keyPressEvent(event)
            return

        # Undo: Ctrl+Z
        if event.key() == Qt.Key_Z and event.modifiers() == Qt.ControlModifier:
            self._on_clip_undo()
            event.accept()
            return

        # Selection 操作のショートカット（修飾キー無しのときのみ）
        if event.modifiers() == Qt.NoModifier:
            key = event.key()
            if key == Qt.Key_Space:          # Start（ボタンと同じ挙動：赤ハイライト＋ガード）
                self.panel._btn_polygon.click()
                event.accept()
                return
            if key == Qt.Key_H:              # Hide（選択点を非表示）
                self._on_hide_selected()
                event.accept()
                return
            if key == Qt.Key_I:              # Invert（選択範囲を反転）
                self._on_invert_selection()
                event.accept()
                return
            if key == Qt.Key_D:              # Deselect（選択解除）
                self._on_clear_selection()
                event.accept()
                return
            if key == Qt.Key_R:              # Reset（クリップ全戻し）
                self._on_clip_reset()
                event.accept()
                return

        super().keyPressEvent(event)


def _points_in_polygon(points: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    """
    Ray casting法でポリゴン内判定。

    Parameters
    ----------
    points  : (N, 2)  判定したい点群（スクリーン座標）
    polygon : (M, 2)  ポリゴン頂点（スクリーン座標）

    Returns
    -------
    inside : (N,) bool配列
    """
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
            window._open_project(folder)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()