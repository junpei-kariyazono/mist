"""
main.py
=======
MIST メインウィンドウ（最小構成）。

点群は遅延ロードされる（docs/data_structure.md §6）。プロジェクトを開いた直後は
**何もロードされていない**状態で、右パネルの行を右クリックしてロードすると
未分類プール（`src:<sid>`）／個体プール（`tree:<tid>`）としてシーンに現れる。
`self._selected` を含む選択・クリップ系のキーは `TreeStore` のプールキー
（`("src", sid)` / `("tree", tid)`）で統一されている。

関数一覧：
──────────────────────────────────────
[内部処理：UI構築・シーン更新（MistApp内部）]
MistApp._setup_ui             ：　UI構築・シグナル接続
MistApp._open_project         ：　プロジェクトフォルダを開く（新形式のみ。プールはロードしない）
MistApp._verify_project_on_open：　開いた直後に軽量検証（§5不変条件1〜4,6,9,10）を自動実行し、
                          サマリのキャッシュ不整合だけなら自動修復、npy自体の矛盾なら警告する（§7.6）
MistApp._format_validation_issues：　ValidationIssueのリストを警告ダイアログ用テキストへ整形する
MistApp._redraw                ：　visible_indices + 選択状態をレイヤーに反映
MistApp._refresh_source_panel ：　右パネルのソース一覧を再構築（ロード状態を含む）
MistApp._refresh_tree_panel   ：　右パネルの個体一覧を再構築（ロード状態を含む）
MistApp._refresh_view_bounds  ：　カメラ・XY範囲・高さスライダー範囲をbboxから更新

[LeftPanel / RightPanelのpyqtSignalスロット（panel.sig_* / right_panel.sig_*に接続）]
MistApp._on_open_project     ：　プロジェクトフォルダ選択ダイアログを開く
MistApp._on_save_project     ：　pending / dirty_trees をプロジェクトフォルダへ書き出す
MistApp._on_repair_requested ：　「Verify / Repair」ボタン。深い検証→リペア方向の選択→実行（§7.6）
MistApp._on_export_points    ：　選択したソース(未分類点)・個体の点群をLASファイルとして出力
MistApp._on_import_las       ：　LASファイルをプロジェクトにインポート（ロードはしない）
MistApp._on_source_load_requested：　ソースのロード / アンロード
MistApp._on_tree_load_requested  ：　個体のロード / アンロード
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

from core.tree_store import TreeStore, POOL_SOURCE, POOL_TREE, layer_id
from core.las_io import save_las
from core.format_utils import clamp_height_range
from core import project_store as ps
from ui.left_panel import LeftPanel
from ui.right_panel import RightPanel
from ui.export_dialog import ExportSelectionDialog
from ui.scene import PointCloudScene, SELECTED_COLOR, ProjectionMismatchError


CENTER_PICK_RADIUS_PX = 20  # 回転中心ピックの許容ピクセル距離
POINT_SIZE = 0.5
HIGHLIGHT_COLOR = [1.0, 1.0, 1.0]  # ハイライト時の点群色（白）
_EXPORT_CHUNK = 1_000_000  # エクスポート時にxyz.npyから拾うチャンクの点数


class MistApp(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MIST")
        self.resize(1400, 900)

        self.store = TreeStore()
        # PoolKey -> そのプール全長のboolマスク（選択中の点がTrue）。
        # True が1つ以上あるマスクだけを格納する（空マスクは格納しない）ので、
        # `if not self._selected:` で「選択なし」を判定できる。
        self._selected: dict[tuple[str, int], np.ndarray] = {}
        self.project_folder: Path | None = None
        self._xy_bounds: tuple[float, float, float, float] | None = None  # (x_min, x_max, y_min, y_max)
        self._highlighted_source_id: int | None = None
        self._highlighted_tree_id: int | None = None
        self._identify_active = False  # Identify由来のハイライト中か（Escで戻す対象）

        self._setup_ui()

    def _selection_count(self) -> int:
        """現在選択中の総点数を返す。"""
        return sum(int(m.sum()) for m in self._selected.values())

    def _selected_as_indices(self) -> dict[tuple[str, int], np.ndarray]:
        """選択マスクを行番号配列に変換する（TreeStoreのAPI境界用）。"""
        return {key: np.flatnonzero(m).astype(np.int32) for key, m in self._selected.items()}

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

        # 何もロードされていない起動直後はHeight Clipを無効化しておく（§11.4）
        self.panel.set_height_clip_enabled(False)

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
        p.sig_repair_requested.connect(self._on_repair_requested)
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
        rp.sig_source_load_requested.connect(self._on_source_load_requested)
        rp.sig_tree_load_requested.connect(self._on_tree_load_requested)

    # ──────────────────────────────────────
    # プロジェクト読み込み・LASインポート
    # ──────────────────────────────────────

    def _on_open_project(self):
        folder = QFileDialog.getExistingDirectory(self, "プロジェクトフォルダを選択")
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            self._open_project(Path(folder))

    def _open_project(self, folder: Path):
        """プロジェクトフォルダを開く（新形式 json_version:2 のみ、§9）。

        点群は遅延ロードのため、ここでは project.json しか読まない。ソース・個体は
        すべて未ロードの状態で一覧に並び、右クリックメニューでロードすると描画される。
        旧形式（json_versionキーを持たないプロジェクト）はエラーダイアログを出して中止する。
        """
        try:
            store = TreeStore.open(folder)
        except ps.UnsupportedProjectVersionError as e:
            QMessageBox.critical(self, "対応していないプロジェクト形式", str(e))
            return
        except Exception as e:
            QMessageBox.critical(self, "エラー", str(e))
            return

        self.store = store
        self.project_folder = folder
        self._selected = {}
        self._highlighted_source_id = None
        self._highlighted_tree_id = None
        self._identify_active = False
        self.right_panel.set_highlight(None, None)

        verify_note = self._verify_project_on_open(folder)

        self._redraw()
        self._refresh_source_panel()
        self._refresh_tree_panel()
        self.panel.set_hide_button_enabled(False)
        self._refresh_view_bounds(reset_camera=True)
        self._update_window_title()
        self.panel.set_status(
            f"プロジェクトを開きました: {len(self.store.meta.sources)} ソース / "
            f"{len(self.store.meta.trees)} 個体（未ロード）{verify_note}"
        )

    def _verify_project_on_open(self, folder: Path) -> str:
        """プロジェクトを開いた直後に軽量な検証（§5 不変条件1〜4,6,9,10）を自動実行する（§7.6）。

        検証結果がすべて「サマリのキャッシュが古いだけ」（fixable_by_summary）であれば
        npyの実データからproject.jsonを自動で作り直し、ステータスに一言出すだけにする。
        npy自体の矛盾（fixable_by_summary=False）が1件でもあれば、データはそのまま触らず
        警告ダイアログを出し、「検証・リペア」ボタンからの明示操作に委ねる。

        戻り値はステータスバー末尾に付け足す短い注記文字列（問題なければ空文字）。
        """
        try:
            result = ps.validate_light(folder, self.store.meta)
        except Exception as e:
            QMessageBox.warning(self, "検証エラー", f"整合性検証中にエラーが発生しました: {e}")
            return ""
        if result.ok:
            return ""

        structural = [i for i in result.issues if not i.fixable_by_summary]
        if not structural:
            try:
                self.store.meta = ps.recompute_summary(folder, self.store.meta)
                ps.save_project_json(folder, self.store.meta)
            except Exception as e:
                QMessageBox.warning(self, "サマリの自動修復に失敗しました", str(e))
                return "（要検証）"
            return "（サマリの不整合を自動修復しました）"

        QMessageBox.warning(
            self, "プロジェクトの不整合を検出しました",
            self._format_validation_issues(structural) +
            "\n\nデータの再構築が必要です。左パネルの「Verify / Repair」から"
            "リペア方向を選んで修復してください（自動では修復しません）。"
        )
        return "（要リペア）"

    @staticmethod
    def _format_validation_issues(issues: list[ps.ValidationIssue], limit: int = 15) -> str:
        lines = []
        for issue in issues[:limit]:
            where = []
            if issue.source_id is not None:
                where.append(f"source={issue.source_id}")
            if issue.tree_id is not None:
                where.append(f"tree={issue.tree_id}")
            prefix = f"[不変条件{issue.invariant}]" if issue.invariant is not None else "[構造]"
            loc = f" ({', '.join(where)})" if where else ""
            lines.append(f"{prefix}{loc} {issue.message}")
        if len(issues) > limit:
            lines.append(f"...ほか {len(issues) - limit} 件")
        return "\n".join(lines)

    def _update_window_title(self):
        if self.project_folder is None:
            self.setWindowTitle("MIST")
            return
        loaded = sum(len(p.xyz) for p in self.store.loaded_sources.values()) \
            + sum(len(p.xyz) for p in self.store.loaded_trees.values())
        self.setWindowTitle(
            f"MIST — {self.project_folder.name}  "
            f"({len(self.store.meta.sources)} source(s) / {len(self.store.meta.trees)} tree(s), "
            f"loaded {loaded:,} pts)"
        )

    def _refresh_view_bounds(self, reset_camera: bool = False):
        """カメラ・XY範囲・高さスライダー範囲を bbox から更新する。

        bbox は project.json のキャッシュから合成するので npy を読む必要がない（§11.4）。
        高さクリップのスライダー範囲は「ロード済みソース＋ロード済み個体」のZ範囲にする。
        呼び出しはロード/アンロード/インポート直後のみ（eyeトグルでは呼ばない）。
        """
        bounds = self.store.project_bbox()
        loaded_bounds = self.store.loaded_bbox()

        if loaded_bounds is None:
            # 何もロードされていない: Height Clipグループごと無効化し、フィルタを解除する
            self.store.set_height_range(None)
            self.panel.set_height_clip_enabled(False)
            self.panel.set_height_bounds(0.0, 0.0)
        else:
            llo, lhi = loaded_bounds
            z_lo, z_hi = float(llo[2]), float(lhi[2])
            current = self.store.view_state["height_range"]
            new_range = clamp_height_range(current, (z_lo, z_hi))
            if new_range != current:
                self.store.set_height_range(new_range)
            self.panel.set_height_clip_enabled(True)
            self.panel.set_height_bounds(z_lo, z_hi, new_range)

        if bounds is None:
            return
        lo, hi = bounds
        self._xy_bounds = (float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1]))
        if reset_camera:
            target = loaded_bounds or bounds
            self.scene.reset_camera(np.vstack([target[0], target[1]]))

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

        # 複数ファイル分のxyz.npy/assignment.npyとproject.jsonの更新を1回のマニフェスト
        # コミット（§7.4）にまとめる。中断してもロールバックされ、project.jsonに載らない
        # 孤児ディレクトリが残らない（§11.3）
        ctx = ps.begin_commit(self.project_folder)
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

                # 出力先ディレクトリ名にidが要るので、発行前のidを先に見る。
                # add_source が同じidを発行することを確認してから使う
                source_id = self.store.meta.next_source_id
                info = ps.import_las_to_npy(
                    path, ps.source_dir(self.project_folder, source_id), on_progress=_cb, ctx=ctx,
                )
                assigned = self.store.add_source(path.name, info["n_points"], info["bbox"])
                assert assigned == source_id
            progress.setValue(len(paths))
            # インポートは常にアンロード状態で完了する（§11.3）。3Dビューには何も出ない
            ps.save_project_json(self.project_folder, self.store.meta, ctx=ctx)
            ps.commit(ctx)
        except Exception as e:
            progress.close()
            QMessageBox.critical(self, "エラー", str(e))
            # ctxがコミットされていない（失敗前に登録された分もロールバックされる）ため、
            # 成功していたファイル分だけメモリのmetaが先行してしまっている。ディスクの
            # 状態（＝失敗前の状態）に合わせてプロジェクトを開き直し、メモリを作り直す
            self._open_project(self.project_folder)
            return

        progress.close()

        self._refresh_source_panel()
        self._refresh_view_bounds(reset_camera=not self.store.has_loaded_pools())
        self._update_window_title()
        self.panel.set_status(
            f"{len(paths)} ファイルをインポートしました（未ロード。右クリックでロード）"
        )

    def _on_save_project(self):
        if self.project_folder is None:
            QMessageBox.warning(self, "警告", "先にプロジェクトを開いてください")
            return

        dlg = self._show_busy("保存中...")
        try:
            self.store.save()
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "エラー", str(e))
            return
        dlg.close()

        self._refresh_source_panel()
        self._refresh_tree_panel()
        self.panel.set_status(
            f"プロジェクトを保存しました（{len(self.store.meta.trees)} 個体）"
        )

    def _on_repair_requested(self):
        """「Verify / Repair」ボタン → 明示的な検証・リペア操作（§7.6）。

        軽量検証だけでなく不変条件5・8（全点の相互照合）も含めた深い検証を行い、
        不整合があれば「assignment.npyを真とする」「Trees/を真とする」のどちらでリペア
        するかをユーザーに選ばせる（自動判定はしない）。リペアはディスクを直接書き換える
        純粋なファイル操作なので、実行後はプロジェクトを開き直してメモリを同期する。
        """
        if self.project_folder is None:
            QMessageBox.warning(self, "警告", "先にプロジェクトを開いてください")
            return
        if self.store.has_unsaved_changes():
            QMessageBox.warning(
                self, "未保存の変更があります",
                "検証・リペアの前に保存するか、プロジェクトを開き直して未保存の変更を"
                "破棄してください。"
            )
            return

        dlg = self._show_busy("検証中...")
        try:
            result = ps.validate_project(self.project_folder, self.store.meta, deep=True)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "エラー", str(e))
            return
        dlg.close()

        if result.ok:
            QMessageBox.information(self, "検証・リペア", "不整合は見つかりませんでした。")
            return

        choice = QMessageBox(self)
        choice.setIcon(QMessageBox.Warning)
        choice.setWindowTitle("プロジェクトの不整合が見つかりました")
        choice.setText(
            self._format_validation_issues(result.issues, limit=20) +
            "\n\nどちらを正としてリペアしますか？この操作は元に戻せません。"
        )
        btn_assignment = choice.addButton("assignment.npyを正とする", QMessageBox.AcceptRole)
        btn_trees = choice.addButton("Trees/を正とする", QMessageBox.AcceptRole)
        choice.addButton("キャンセル", QMessageBox.RejectRole)
        choice.exec_()
        clicked = choice.clickedButton()
        if clicked not in (btn_assignment, btn_trees):
            return

        dlg = self._show_busy("リペア中...")
        try:
            if clicked is btn_assignment:
                ps.repair_trees_from_assignment(self.project_folder, self.store.meta)
            else:
                ps.repair_assignment_from_trees(self.project_folder, self.store.meta)
        except ps.RepairConflictError as e:
            dlg.close()
            QMessageBox.critical(self, "リペアできませんでした", str(e))
            return
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "エラー", str(e))
            return
        dlg.close()

        QMessageBox.information(
            self, "リペア完了", "リペアが完了しました。プロジェクトを開き直します。"
        )
        self._open_project(self.project_folder)

    def _on_export_points(self):
        """ロード状態と無関係に、プロジェクトフォルダのnpyから直接読んで出力する。

        メモリモデル（ロード済みプール）には一切触れないので、未ロードのソースを
        開かずに個体をエクスポートできる（§1）。ディスクの内容を出すため、
        未保存の変更がある場合は先に確認する。
        """
        if not self.store.meta.sources and not self.store.meta.trees:
            QMessageBox.warning(self, "警告", "出力可能な点群がありません")
            return
        if self.project_folder is None:
            QMessageBox.warning(self, "警告", "先にプロジェクトを開いてください")
            return

        if self.store.has_unsaved_changes():
            answer = QMessageBox.question(
                self, "未保存の変更があります",
                "未保存の変更があります。エクスポートはディスク上の内容を出力するため、"
                "未保存の変更は反映されません。\n続行しますか？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return

        selection = ExportSelectionDialog.get_selected_ids(
            self, self.store.source_names, self.store.source_colors,
            self.store.tree_names, self.store.tree_colors,
        )
        if selection is None:
            return
        selected_source_ids, selected_tree_ids = selection
        if not selected_source_ids and not selected_tree_ids:
            QMessageBox.warning(self, "警告", "出力対象が選択されていません")
            return

        out_folder = QFileDialog.getExistingDirectory(self, "出力先フォルダを選択")
        if not out_folder:
            return
        out_folder = Path(out_folder)

        dlg = self._show_busy("LASを書き出し中...")
        try:
            n_sources = 0
            if selected_source_ids:
                source_out = out_folder / "sources"
                source_out.mkdir(exist_ok=True)
                for source_id in selected_source_ids:
                    # Sources/<sid>/assignment.npy を読み、==0 の点だけを xyz.npy から拾う
                    assignment = np.asarray(
                        ps.load_source_assignment(self.project_folder, source_id))
                    idx = np.flatnonzero(assignment == 0)
                    if len(idx) == 0:
                        continue
                    mm = ps.load_source_xyz(self.project_folder, source_id, mmap=True)
                    xyz = np.empty((len(idx), 3), dtype=np.float64)
                    for s in range(0, len(idx), _EXPORT_CHUNK):
                        xyz[s:s + _EXPORT_CHUNK] = mm[idx[s:s + _EXPORT_CHUNK]]
                    del mm
                    stem = Path(self.store.meta.sources[source_id].name).stem
                    save_las(source_out / f"{stem}.las", xyz)
                    n_sources += 1

            n_trees = 0
            if selected_tree_ids:
                tree_out = out_folder / "trees"
                tree_out.mkdir(exist_ok=True)
                for tree_id in selected_tree_ids:
                    # 個体は Trees/<tid>/xyz.npy をそのまま出す（ソースを開く必要がない）
                    xyz, _, _ = ps.load_tree_arrays(self.project_folder, tree_id)
                    if len(xyz) == 0:
                        continue
                    save_las(tree_out / f"{self.store.meta.trees[tree_id].name}.las",
                             np.asarray(xyz))
                    n_trees += 1
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "エラー", str(e))
            return
        dlg.close()

        self.panel.set_status(
            f"{n_sources} ソース・{n_trees} 個体をLAS出力しました: {out_folder}"
        )

    # ──────────────────────────────────────
    # シーン更新
    # ──────────────────────────────────────

    def _redraw(self):
        """可視点の集合(visible_indices)を、選択状態(self._selected)に応じて描画する。

        - 未分類プールの非選択点 → src:<source_id>（ソース色）
        - 個体プールの非選択点   → tree:<tree_id>（個体色）
        - 選択中の点             → sel（赤、所属に関わらずまとめて1レイヤー）

        プールが最初からレイヤーの単位になっているため、旧実装のような
        「所属idでのソート / np.unique / ソース横断のvstack」は不要（§12.1）。
        """
        candidates = self.store.view_state["visible_indices"]
        self.scene.clear_all_layers()
        sel_parts = []

        for key, indices in candidates.items():
            kind, ident = key
            xyz = self.store.pool_xyz(key)
            sel_mask = self._selected.get(key)
            if sel_mask is None:
                non_sel = indices
            else:
                hit = sel_mask[indices]
                non_sel = indices[~hit]
                if hit.any():
                    sel_parts.append(xyz[indices[hit]])

            if kind == POOL_SOURCE:
                color = (HIGHLIGHT_COLOR if ident == self._highlighted_source_id
                         else self.store.source_colors[ident])
            else:
                color = (HIGHLIGHT_COLOR if ident == self._highlighted_tree_id
                         else self.store.tree_colors[ident])
            self.scene.set_layer(layer_id(key), xyz[non_sel], color, point_size=POINT_SIZE)

        if sel_parts:
            self.scene.set_layer("sel", np.vstack(sel_parts), SELECTED_COLOR, point_size=POINT_SIZE)

        # 登録したレイヤーを静止用/LOD用バッファへ一括反映（操作中LODはscene側で完結）
        self.scene.commit_layers()

    def _visible_point_count(self) -> int:
        return sum(len(v) for v in self.store.view_state["visible_indices"].values())

    # ──────────────────────────────────────
    # ロード / アンロード
    # ──────────────────────────────────────

    def _on_source_load_requested(self, source_id: int, load: bool):
        """右パネル（プロジェクトパネル）のソース行の右クリックメニューから呼ばれる（§6.2, §11.5）。

        アンロードしてもそのソースのpendingは失われない（次回の保存で書き戻される）ため
        データ消失は起きないが、未保存の変更が残っていることには気づけるよう確認する（§11.5）。
        """
        if not load and source_id in self.store.pending:
            answer = QMessageBox.question(
                self, "未保存の変更があります",
                "このソースには未保存の変更（分類のやり直し）があります。"
                "アンロードしても変更は失われず次回の保存時に書き戻されますが、続行しますか？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        was_empty = not self.store.has_loaded_pools()
        dlg = self._show_busy("ロード中..." if load else "アンロード中...")
        try:
            if load:
                self.store.load_source(source_id)
            else:
                self.store.unload_source(source_id)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "エラー", str(e))
            return
        dlg.close()
        self._after_load_change(was_empty)
        name = self.store.meta.sources[source_id].name
        self.panel.set_status(
            f"ソースを{'ロード' if load else 'アンロード'}しました: {name}"
        )

    def _on_tree_load_requested(self, tree_id: int, load: bool):
        """右パネルの個体行の右クリックメニューから呼ばれる（§6.2）。

        個体プールはメモリが唯一の真値なので、未保存の変更がある個体のアンロードは
        TreeStore側で拒否される（§11.5）。
        """
        was_empty = not self.store.has_loaded_pools()
        dlg = self._show_busy("ロード中..." if load else "アンロード中...")
        try:
            if load:
                self.store.load_tree(tree_id)
            else:
                self.store.unload_tree(tree_id)
        except ValueError as e:
            dlg.close()
            QMessageBox.warning(self, "未保存の変更があります", str(e))
            return
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "エラー", str(e))
            return
        dlg.close()
        self._after_load_change(was_empty)
        name = self.store.meta.trees[tree_id].name
        self.panel.set_status(
            f"個体を{'ロード' if load else 'アンロード'}しました: {name}"
        )

    def _after_load_change(self, was_empty: bool):
        """ロード/アンロード後の共通処理。

        プールの構成が変わると行番号がずれるため選択は捨てる（§11.5）。
        何もロードされていない状態から最初の1つをロードしたときだけカメラを合わせる。
        """
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._refresh_source_panel()
        self._refresh_tree_panel()
        self._refresh_view_bounds(reset_camera=was_empty and self.store.has_loaded_pools())
        self._redraw()
        self._update_window_title()

    # ──────────────────────────────────────
    # ハンドラ
    # ──────────────────────────────────────

    def _on_source_visibility(self, source_id: int, visible: bool):
        self.store.set_source_visible(source_id, visible)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()

    def _on_source_all_visible(self, visible: bool):
        for source_id in self.store.meta.sources:
            self.store.set_source_visible(source_id, visible)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._refresh_source_panel()
        self._redraw()

    def _on_tree_all_visible(self, visible: bool):
        for tree_id in self.store.meta.trees:
            self.store.set_tree_visible(tree_id, visible)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._refresh_tree_panel()
        self._redraw()

    def _refresh_source_panel(self):
        """右パネルのソース一覧を再構築する（プロジェクトパネル=全件、ロード済みパネル=ロード分のみ）。"""
        self.right_panel.update_project_sources(
            self.store.source_names,
            self.store.unclassified_percent(),
            {sid: s.n_points for sid, s in self.store.meta.sources.items()},
            {sid: self.store.is_source_loaded(sid) for sid in self.store.meta.sources},
        )
        loaded_ids = set(self.store.loaded_sources)
        self.right_panel.update_loaded_sources(
            {sid: name for sid, name in self.store.source_names.items() if sid in loaded_ids},
            self.store.source_colors,
            self.store.unclassified_percent(),
            self.store.view_state["source_locked"],
            self.store.view_state["source_visible"],
        )

    def _refresh_tree_panel(self):
        """右パネルの個体一覧を再構築する（プロジェクトパネル=全件、ロード済みパネル=ロード分のみ）。"""
        self.right_panel.update_project_trees(
            self.store.tree_names,
            {tid: t.n_points for tid, t in self.store.meta.trees.items()},
            {tid: self.store.is_tree_loaded(tid) for tid in self.store.meta.trees},
        )
        loaded_ids = set(self.store.loaded_trees)
        self.right_panel.update_loaded_trees(
            {tid: name for tid, name in self.store.tree_names.items() if tid in loaded_ids},
            self.store.tree_colors,
            self.store.view_state["tree_locked"],
            self.store.view_state["tree_visible"],
        )

    def _on_start_polygon(self):
        if not self.store.has_loaded_pools():
            QMessageBox.warning(self, "警告", "先にソースまたは個体をロードしてください")
            self.panel.reset_polygon_button()
            return
        self.scene.start_polygon_selection()

    def _on_polygon_selected(self, screen_pts: np.ndarray):
        """
        ポリゴン確定時のコールバック。

        点群をスクリーン座標に投影し、スクリーン空間でポリゴン内判定を行うことで
        「見えた通りに選択」が実現できる。

        候補（selectable_indices）は未分類プールと個体プールの両方を含む。
        どちらも同じ扱いで、プール内の行番号のマスクとして self._selected に溜める。

        投影は合成行列(M)による単一matmulの一本道（§12.3、チェーン変換へのフォールバックは
        廃止済み）。使用前に先頭プールのサンプル点でvispyチェーン変換との一致を検証し、
        不一致ならエラー表示のうえ選択を中止する（黙って別実装へ切り替えない）。
        """
        self.panel.reset_polygon_button()
        dlg = self._show_busy("選択範囲を計算中...")

        candidates = self.store.view_state["selectable_indices"]
        screen_pts = np.asarray(screen_pts, dtype=np.float64)

        M = self.scene.screen_projection_matrix()
        for key, indices in candidates.items():
            if len(indices) > 0:
                sample = self.store.pool_xyz(key)[indices[:1024]]
                if not self.scene.verify_projection_matrix(M, sample):
                    dlg.close()
                    QMessageBox.critical(
                        self, "エラー",
                        "投影行列がvispyのチェーン変換と一致しません。選択を中止しました。"
                    )
                    return
                break

        for key, indices in candidates.items():
            if len(indices) == 0:
                continue
            pool_xyz = self.store.pool_xyz(key)

            # チャンク投影 + スクリーンbbox絞り込み（カメラ後方の点は除外）
            inside = _select_in_polygon(pool_xyz, indices, M, screen_pts)

            if inside.any():
                m = self._selected.get(key)
                if m is None:
                    m = np.zeros(len(pool_xyz), dtype=bool)
                    self._selected[key] = m
                m[indices[inside]] = True

        n_sel = self._selection_count()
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
        self.store.clip_by_indices_exclude(self._selected_as_indices())
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()
        dlg.close()
        self.panel.set_status(f"非表示にしました: 残り {self._visible_point_count():,} pts")

    def _on_invert_selection(self):
        """選択範囲を反転する。selectable_indices（選択可能な点）を母集合とし、
        現在の選択を差し引いた残りを新しい選択にする。ロック点・非表示点・既選択点は
        母集合に含まれないため自動的に反転対象外になる。"""
        dlg = self._show_busy("処理中...")
        candidates = self.store.view_state["selectable_indices"]
        new_sel = {}
        for key, sel_idx in candidates.items():
            m = np.zeros(self.store.pool_len(key), dtype=bool)
            m[sel_idx] = True
            old = self._selected.get(key)
            if old is not None:
                m &= ~old
            if m.any():
                new_sel[key] = m
        self._selected = new_sel
        n = self._selection_count()
        self.panel.set_hide_button_enabled(len(self._selected) > 0)
        self._redraw()
        dlg.close()
        self.panel.set_status(f"選択を反転: {n:,} pts")

    def _on_create_tree(self):
        """選択点を新しい個体へ移す。

        未分類プールから取った点も既存の個体プールから奪った点も同じように扱える（§6.4）。
        奪われた側の個体もTreeStore側でdirty_treesに入るため、保存時に書き直される。
        """
        if not self._selected:
            return
        default_name = f"tree_{self.store.meta.next_tree_id:03d}"
        name, ok = QInputDialog.getText(self, "個体を作成", "個体名:", text=default_name)
        if not ok:
            return
        name = name.strip() or default_name

        dlg = self._show_busy("個体を作成中...")
        self.store.create_tree(name, self._selected_as_indices())
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()
        self._refresh_tree_panel()
        self._refresh_source_panel()
        self._update_window_title()
        dlg.close()
        self.panel.set_status(f"{name} を作成しました（計{len(self.store.meta.trees)}個体）")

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
        self._refresh_tree_panel()
        self._redraw()

    def _on_source_lock_changed(self, source_id: int, locked: bool):
        self.store.set_source_locked(source_id, locked)

    def _on_tree_lock_changed(self, tree_id: int, locked: bool):
        self.store.set_tree_locked(tree_id, locked)

    def _on_source_highlighted(self, sid: int | None):
        self._identify_active = False  # パネル由来のハイライトに切替（Escでは消さない）
        self._highlighted_source_id = sid
        self._highlighted_tree_id = None
        self._redraw()

    def _on_tree_highlighted(self, tid: int | None):
        self._identify_active = False  # パネル由来のハイライトに切替（Escでは消さない）
        self._highlighted_tree_id = tid
        self._highlighted_source_id = None
        self._redraw()

    def _on_tree_renamed(self, tree_id: int, new_name: str):
        """個体名を変更する（§7.5: jsonの1フィールド更新のみ、npyには触れない）。

        未保存の変更が無いときだけ即座にproject.jsonへ書く。未保存の変更があるときに
        jsonだけ書くと、npyより先にn_assigned等のサマリが進んで
        「npy -> json」の書き込み順序（§7.3）が崩れるため、次回の保存に載せる。
        """
        self.store.rename_tree(tree_id, new_name)
        if self.project_folder is not None and not self.store.has_unsaved_changes():
            ps.save_project_json(self.project_folder, self.store.meta)
        self._refresh_tree_panel()

    def _on_height_range_changed(self, z_min: float, z_max: float):
        self.store.set_height_range((z_min, z_max))
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self.scene.hide_height_clip_preview()
        self._redraw()
        n = self._visible_point_count()
        self.panel.set_status(f"高さクリップを適用: Z={z_min:.2f}〜{z_max:.2f} ({n:,} pts)")

    def _on_height_range_reset(self):
        self.store.set_height_range(None)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self.scene.hide_height_clip_preview()
        self._redraw()
        n = self._visible_point_count()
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
        self.panel.set_status(f"全表示に戻しました: {self._visible_point_count():,} pts")

    def _on_start_center_pick(self):
        if not self.store.has_loaded_pools():
            QMessageBox.warning(self, "警告", "先にソースまたは個体をロードしてください")
            self.panel.reset_center_pick_button()
            return
        self.scene.start_center_pick_mode()

    def _on_center_pick(self, screen_pt: list[float]):
        self.panel.reset_center_pick_button()
        screen_pt = np.array(screen_pt)

        best_xyz = None
        best_dist2 = None
        for key, indices in self.store.view_state["visible_indices"].items():
            if len(indices) == 0:
                continue
            xyz = self.store.pool_xyz(key)[indices]
            try:
                projected, valid = self.scene.world_to_screen(xyz)
            except ProjectionMismatchError as e:
                QMessageBox.critical(self, "エラー", str(e))
                return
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
        if not self.store.has_loaded_pools():
            QMessageBox.warning(self, "警告", "先にソースまたは個体をロードしてください")
            self.panel.reset_identify_button()
            return
        self.scene.start_identify_mode()

    def _on_identify_pick(self, screen_pt: list[float]):
        """クリック位置に最も近い可視点の所属を表示する。

        点がどのプールにあるかが所属そのものなので、assignmentを引く必要はない（§6.1）。
        """
        self.panel.reset_identify_button()
        screen_pt = np.array(screen_pt)

        best_xyz = None
        best_dist2 = None
        best_key = None
        for key, indices in self.store.view_state["visible_indices"].items():
            if len(indices) == 0:
                continue
            xyz = self.store.pool_xyz(key)[indices]
            try:
                projected, valid = self.scene.world_to_screen(xyz)
            except ProjectionMismatchError as e:
                QMessageBox.critical(self, "エラー", str(e))
                return
            if not valid.any():
                continue
            d2 = np.where(valid, np.sum((projected - screen_pt) ** 2, axis=1), np.inf)
            i = np.argmin(d2)
            if best_dist2 is None or d2[i] < best_dist2:
                best_dist2 = d2[i]
                best_xyz = xyz[i]
                best_key = key

        if best_xyz is None or best_dist2 > CENTER_PICK_RADIUS_PX ** 2:
            self.scene.hide_pick_label()
            self.panel.set_status("No point near the click")
            return

        kind, ident = best_key
        if kind == POOL_SOURCE:
            text = f"source / {self.store.meta.sources[ident].name}"
            self._highlighted_source_id = ident
            self._highlighted_tree_id = None
        else:
            text = f"tree / {self.store.meta.trees[ident].name}"
            self._highlighted_tree_id = ident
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


_PROJECT_CHUNK = 2_000_000  # _select_in_polygonの1チャンクあたりの点数


def _select_in_polygon(src_xyz: np.ndarray, indices: np.ndarray,
                       M: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    """
    候補点のうちスクリーン上のポリゴン内に投影される点を返す。

    数千万点規模でも破綻しないよう、
    - チャンク単位で gather → 投影するので、全候補分の (N,3) コピーを作らない
    - 投影は合成行列 M の単一matmul（呼び出し側で verify_projection_matrix 済みであること）
    - ポリゴンのスクリーンbboxで絞り込んでから、生存点のみレイキャスト判定にかける

    Parameters
    ----------
    src_xyz : (N, 3)  ソース全点のxyz
    indices : (K,)    候補点のインデックス（src_xyzへの添字）
    M       : (4, 4)  scene→canvasの合成同次変換行列（行ベクトル規約）
    polygon : (P, 2)  ポリゴン頂点（スクリーン座標）

    Returns
    -------
    inside : (K,) bool配列（indicesと同じ並び）
    """
    bx0, by0 = polygon.min(axis=0)
    bx1, by1 = polygon.max(axis=0)
    A = M[:3, :]
    b = M[3, :]  # 同次w=1の展開: pts_h @ M == xyz @ A + b
    inside = np.zeros(len(indices), dtype=bool)
    for s in range(0, len(indices), _PROJECT_CHUNK):
        idx = indices[s:s + _PROJECT_CHUNK]
        h = src_xyz[idx] @ A + b  # (C, 4) 同次canvas座標
        w = h[:, 3]
        valid = w > 0  # カメラ後方の点を除外（world_to_screenと同じセマンティクス）
        xy = h[:, :2] / np.where(valid, w, 1.0)[:, None]
        cand = valid & (xy[:, 0] >= bx0) & (xy[:, 0] <= bx1) \
                     & (xy[:, 1] >= by0) & (xy[:, 1] <= by1)
        if cand.any():
            sub = np.zeros(len(idx), dtype=bool)
            sub[cand] = _points_in_polygon(xy[cand], polygon)
            inside[s:s + len(idx)] = sub
    return inside


def main():
    # High-DPIスケーリングを有効化（QApplication生成前に設定する必要がある）。
    # 環境ごとのディスプレイ拡大率の違いによるフォントサイズのばらつきを揃える。
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    # 既定フォントのポイントサイズを底上げ（フォント種類は環境の既定を維持）。
    # px指定と違いptは論理DPI基準なので、環境間で物理サイズが揃う。
    _font = app.font()
    _font.setPointSize(10)   # 従来の既定(約9pt)より一段大きく
    app.setFont(_font)
    window = MistApp()
    window.show()

    if len(sys.argv) > 1:
        folder = Path(sys.argv[1])
        if folder.is_dir():
            window._open_project(folder)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()