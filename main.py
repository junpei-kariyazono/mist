"""
main.py
=======
MIST メインウィンドウ（最小構成）。

永続層は `docs/developer_guide.md`（json_version: 3）に従う。点群は遅延ロードされる
（メモリモデルは  のまま）。プロジェクトを開いた直後は
**何もロードされていない**状態で、右パネルの行を右クリックしてロードすると
未分類プール（`src:<sid>`）／個体プール（`tree:<tid>`）としてシーンに現れる。
`self._selected` を含む選択・クリップ系のキーは `TreeStore` のプールキー
（`("src", sid)` / `("tree", tid)`）で統一されている。

関数一覧：
──────────────────────────────────────
[内部処理：UI構築・シーン更新（MistApp内部）]
MistApp._setup_ui             ：　UI構築・シグナル接続
MistApp._open_project         ：　プロジェクトフォルダを開く（json_version:3のみ。プールはロードしない。
                          `created=True` で新規作成時の文面にする）
MistApp._close_current_project ：　開いているプロジェクトを閉じて起動直後の状態に戻す
                          （New/Open/Closeの共通前段。保存が失敗したら閉じない）
MistApp._open_with_prev_generation：　目録の参照先が欠けていたとき「1つ前の世代で開く / 中止」を尋ねる
                          （developer_guide.md §5.1 手順4）
MistApp._regenerate_pointer   ：　project.jsonを失ったとき、連番最大の目録からの再生成を尋ねる（v3 §5.3）
MistApp._redraw                ：　visible_indices + 選択状態をレイヤーに反映し、
                          その場で1フレーム描き切る。
                          `_draw_cache` でgatherコピーの再実行を避ける。
                          Height ClipのEdit中
                          （`_height_edit_range is not None`）は`_redraw_height_edit`へ分岐する
MistApp._redraw_height_edit   ：　Height ClipのEdit中専用の描画。範囲外の点も暗い色の別レイヤ
                          （`<layer>:dim`）で描く。`_draw_cache`は使わない。
                          全内/全外のプールは`TreeStore.visible_pool_z_bounds`の実測Z範囲で
                          先に判定し、空側のgatherとset_layerに加えてzのgather・内外マスクの
                          生成自体も省く。末尾は`flush_to_screen`ではなく`request_update`（非同期）
MistApp._refresh_source_panel ：　右パネルのソース一覧を再構築（ロード状態を含む）。行の右端の値は
                          core.panel_metrics.catalog_source_metrics/pool_metricsで組む。
                          ロード済み側には
                          直近のC2C結果があれば「距離」も渡す。
                          実体は`_refresh_project_source_panel()`＋`_refresh_loaded_panel()`
MistApp._refresh_tree_panel   ：　右パネルの個体一覧を再構築（ロード状態を含む）。行の右端の値は
                          core.panel_metrics.catalog_tree_metrics/pool_metricsで組む。
                          ロード済み側には
                          直近のC2C結果があれば「距離」も渡す。
                          実体は`_refresh_project_tree_panel()`＋`_refresh_loaded_panel()`
MistApp._refresh_project_source_panel：　プロジェクトパネル側のSourceフォルダだけを再構築（ロード済み
                          パネルは触らない）。両方続けて更新する箇所は`_refresh_loaded_panel()`と
                          組み合わせる
MistApp._refresh_project_tree_panel：　プロジェクトパネル側のTreeフォルダだけを再構築（同上）
MistApp._refresh_loaded_panel ：　ロード済みパネル（Source/Tree共通の1つのQTreeView）を
                          `RightPanel.update_loaded`で1回だけ再構築する
MistApp._loaded_distances     ：　直近のC2C結果をkindで絞り(距離の辞書, 対象ident)にする
MistApp._invalidate_c2c       ：　プールの構成が変わったら直近のC2C結果を捨てる
MistApp._refresh_view_bounds  ：　カメラ・高さスライダー範囲をbboxから更新
MistApp._fit_bbox             ：　ビュー操作の対象bbox（visible→loaded→projectの順にフォールバック）
MistApp._tree_name_taken      ：　同名の個体が既にあるかの判定
MistApp._dialog_parent        ：　モーダル表示中はその上に重ねるための親を返す
MistApp._pick_nearest_visible ：　クリック位置に最も近い可視点を探す（Identify/Set Center共通）
MistApp._identify_at          ：　クリック位置の点の所属をハイライト＋パネル行選択＋ラベル表示
                          （Identifyモードと通常時クリックピック共通）

[LeftPanel / RightPanelのpyqtSignalスロット（panel.sig_* / right_panel.sig_*に接続）]
MistApp._on_open_project     ：　**既存の**プロジェクトフォルダ選択ダイアログを開く（プロジェクトでなければ断る）
MistApp._on_new_project      ：　新規プロジェクトを作るフォルダを選ぶ（既にプロジェクトなら断る）
MistApp._on_close_project    ：　プロジェクトを閉じる
MistApp._on_export_points    ：　選択したソース(未分類点)・個体の点群をLASファイルとして出力
MistApp._on_import_las       ：　LASファイルをプロジェクトにインポート（ロードはしない）。
                          対象と登録名はImportダイアログ（`ui/import_dialog.py`）で決める
MistApp._on_source_load_requested：　ソースのロード / アンロード
MistApp._on_tree_load_requested  ：　個体のロード / アンロード
MistApp._on_adjacent_load_requested：　隣接ソース・個体をまとめてロード
MistApp._on_unload_all_requested：　ロード済みを全てアンロード
MistApp._on_advance_requested ：　Advanceテーブルを開く。
                          構築中はbusyを被せる
MistApp._on_object_load_requested：　(kind, ident) をソース／個体のロードへ振り分ける
                          （Advanceテーブルからのロード要求）
MistApp._on_loaded_advance_requested：　ロード済みAdvanceテーブルを開く
MistApp._on_loaded_unload_requested：　ロード済みAdvanceテーブルの操作列のアンロードボタンから呼ばれる。
                          `_on_object_load_requested`に委ね、降りたかどうかを返す
MistApp._on_object_visibility_requested：　(kind, ident) を表示切替へ振り分けパネルも同期
                          （ロード済みAdvanceテーブルからの表示切替要求）
MistApp._compute_c2c_distances：　ロード済みAdvanceテーブルのC2C（点群間距離）を計算。
                          10%ストライド間引きしてから計算する。
                          結果を控えてパネルの「距離」列にも出す
MistApp._on_source_visibility：　ソース表示/非表示の切り替え
MistApp._on_start_polygon    ：　ポリゴン選択モード開始
MistApp._on_hide_selected    ：　選択点を非表示にする（Hide）
MistApp._confirm_selection_visible：　高さクリップ範囲外の選択点があればHide/Create Treeを止め、
                          高さクリップの解除を勧める
MistApp._on_invert_selection ：　選択範囲を反転する（Invert）
MistApp._on_create_tree      ：　選択範囲から個体を作成
MistApp._on_tree_visibility  ：　個体の表示/非表示の切り替え
MistApp._on_toggle_selected_visible：　Eキーでロード済みパネルの選択行のeyeを反転
MistApp._on_source_color_changed：　ソースの色見本クリックによる色変更
MistApp._on_tree_color_changed  ：　個体の色見本クリックによる色変更
MistApp._on_tree_renamed        ：　個体名の変更（同名は拒否）
MistApp._on_tree_unassign_requested：　個体を未分類に戻す
MistApp._on_source_delete_requested：　全点未分類のソースを削除する（v3 §4.6）
MistApp._on_clip_undo        ：　クリップをUndo
MistApp._on_clip_reset       ：　クリップを全表示にリセット（隠した点があれば確認ダイアログ）
MistApp._on_height_range_changed：　高さクリップを適用
MistApp._on_height_range_reset  ：　高さクリップを解除
MistApp._on_height_range_preview：　高さクリップバー操作中のプレビュー平面を毎ティック更新
MistApp._on_height_range_committed：　範囲外ダークアウトの組み直し（離した時/150ms後だけ）
MistApp._on_height_edit_toggled ：　高さクリップEditモードの開始/終了（表示中点群の実測XYZから
                          板の範囲とZスライダー範囲を確定）
MistApp._on_height_interaction_toggled：　下部バーの連続操作（ドラッグ/キー操作）中は
                          3DビューをLOD（間引き）表示にする唯一の入口
MistApp._on_start_center_pick：　回転中心ピックモード開始
MistApp._on_start_identify   ：　所属表示ピックモード開始
MistApp._cancel_pick_modes   ：　ポリゴン/中心ピック/所属ピックを畳んでボタンを戻す
                          （モードボタン再押下・Esc・Close Project 共通）
MistApp._on_view_preset      ：　ビュープリセット切替（向きのみ。距離は変えない）
MistApp._on_zoom_fit         ：　Zoom to Fit（_fit_bboxに合わせてカメラ調整）

[PointCloudSceneからのコールバック（scene生成時にon_*として渡す）]
MistApp._on_polygon_selected   ：　ポリゴン確定時に選択範囲を更新
MistApp._on_selection_cancelled：　ポリゴン選択ボタンの状態をリセット
MistApp._on_center_pick        ：　クリック位置に最も近い点を回転中心に設定
MistApp._on_identify_pick      ：　クリック位置に最も近い点の所属(source/tree)をラベル表示
MistApp._on_scene_click        ：　通常時の左クリック（ドラッグでない）で同じく所属を表示

[Qt組み込みイベントのオーバーライド]
MistApp.keyPressEvent：　Escでポリゴン/中心ピック/所属ピック/Height Clip Editをキャンセル

[モジュール関数（クラス外）]
_points_in_polygon：　Ray casting法によるポリゴン内判定
_count_selected_outside：　選択点のうち可視でない（高さクリップ範囲外の）点の数
main             ：　アプリ起動エントリポイント
"""

from __future__ import annotations
import sys
from pathlib import Path

import crash_log
from version import __version__

if __name__ == "__main__":
    # 配布版（exe）にはコンソールが無いので、print・例外・クラッシュをログファイルへ集める
    # （crash_log.py, docs/distribution.md）。重いimport（vispy等）の失敗も残るよう、
    # 他のimportより先に仕掛ける
    crash_log.install(__version__)
    crash_log.install_qt()
    # 重いimportの間も「起動中」の小窓を出しておく（ui/startup_splash.py）。
    # PyQt5だけを読む軽いモジュールなので、ここまでは1秒かからない
    from ui import startup_splash
    _app = startup_splash.create_app()   # 参照を持ち続ける（GCで消えないように）
    startup_splash.show_splash(_app)

import numpy as np

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout,
    QSplitter, QFileDialog, QMessageBox, QInputDialog, QProgressDialog,
)
from PyQt5.QtCore import Qt, QTimer

from ui import startup_splash
startup_splash.show_message("Loading modules…")   # スプラッシュが無い（テスト時）なら何もしない
from core.tree_store import (
    TreeStore, POOL_SOURCE, POOL_TREE, layer_id, source_display_name,
    ProjectPointerMissingError, ProjectRefsMissingError,
)
from core.las_io import save_las
from core.format_utils import clamp_height_range, height_slider_bounds, dim_color
from core.panel_metrics import catalog_source_metrics, catalog_tree_metrics, pool_metrics
from core import project_store as ps
from core import picking as pk
from ui.left_panel import LeftPanel
from ui.right_panel import RightPanel
from ui.new_project_dialog import NewProjectDialog
from ui.export_dialog import ExportSelectionDialog
from ui.import_dialog import ImportDialog
from ui.adjacent_load_dialog import AdjacentLoadDialog
from ui.advance_table_dialog import AdvanceTableDialog
from ui.loaded_table_dialog import LoadedTableDialog
from ui.properties_dialog import PropertiesDialog
startup_splash.show_message("Loading 3D engine…")
from core.object_table import build_loaded_rows
from core.object_properties import source_properties, tree_properties
from core.cloud_distance import min_distance_to_many, DEFAULT_DOWNSAMPLE_STEP
from ui.scene import PointCloudScene, SELECTED_COLOR, ProjectionMismatchError


CENTER_PICK_RADIUS_PX = 20  # 回転中心ピックの許容ピクセル距離
# 点の直径（画面上のpx）。ui/scene.py: commit_layers が edge_width=0 を渡すので
# この値がそのまま gl_PointSize になる（渡さないと vispy 既定の縁1.0pxで +4px される）
POINT_SIZE = 1.0
HIGHLIGHT_COLOR = [1.0, 1.0, 1.0]  # ハイライト時の点群色（白）
_EXPORT_CHUNK = 1_000_000  # エクスポート時にxyz.npyから拾うチャンクの点数
_EMPTY_XYZ = np.empty((0, 3), dtype=np.float32)  # Height Clip Edit中、空レイヤをset_layerへ渡す用
# 作業状態（session/、developer_guide.md §10）を書くまでの待ち。操作が続く間は延び、
# 止まってからこの時間後に1回だけ書く
SESSION_SAVE_DELAY_MS = 2000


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
        # layer_id -> (indices, sel_mask, pts, sel_pts) のキャッシュ（`_redraw`のgatherコピーを
        # 省く。不変条件Vの上でindices/sel_maskのオブジェクト同一性のみで判定する）
        self._draw_cache: dict[str, tuple] = {}
        self.project_folder: Path | None = None
        self._clip_xy_bounds: tuple[float, float, float, float] | None = None  # Edit開始時に確定する、表示中点群のXY範囲
        # Edit中の帯 (z_min, z_max)。Noneなら非Edit（_redrawの分岐に使う）
        self._height_edit_range: tuple[float, float] | None = None
        self._highlighted_source_id: int | None = None
        self._highlighted_tree_id: int | None = None
        self._identify_active = False  # Identify由来のハイライト中か（Escで戻す対象）
        self._adjacent_distance = 1.0  # 隣接検索の検知距離(m)。セッション中は覚える（プロジェクトには保存しない）
        self._c2c_results: dict[tuple[str, int], float | None] | None = None  # 直近のC2C結果
        self._c2c_target: tuple[str, int] | None = None                       # そのときの対象
                                        # （ロード構成が
                                        # 変わると_invalidate_c2cで捨てる）

        # 作業状態（session/）の書き出し。_schedule_session_saveがデバウンスする
        self._session_timer = QTimer(self)
        self._session_timer.setSingleShot(True)
        self._session_timer.setInterval(SESSION_SAVE_DELAY_MS)
        self._session_timer.timeout.connect(self._write_session_snapshot)
        # Trueの間は書かない。開いた直後に「再開するか」を聞く前・再開の途中で、
        # 前回の作業状態を空や途中の状態で上書きしないため
        self._session_hold = False

        self._setup_ui()

    def _selection_count(self) -> int:
        """現在選択中の総点数を返す。"""
        return sum(int(m.sum()) for m in self._selected.values())

    def _selected_as_indices(self) -> dict[tuple[str, int], np.ndarray]:
        """選択マスクを行番号配列に変換する（TreeStoreのAPI境界用）。"""
        return {key: np.flatnonzero(m).astype(np.int32) for key, m in self._selected.items()}

    def _show_busy(self, message: str) -> QProgressDialog:
        """操作中ダイアログを出す。呼び出し側は必ず`close()`し、その後は触らないこと。

        `WA_DeleteOnClose`は外せない。closeは隠すだけなので、無いと1操作ごとに
        親付きのトップレベル窓（Windowsで GDI 2 / USER 3 ハンドル）が溜まり、
        数千操作でプロセス上限（各10,000）に達して描画不能のまま落ちる。
        """
        dlg = QProgressDialog(message, None, 0, 0, self._dialog_parent())
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.setWindowTitle("Working")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setCancelButton(None)
        dlg.show()
        QApplication.processEvents()
        return dlg

    def _dialog_parent(self) -> QWidget:
        """モーダルダイアログ（Advanceテーブル等）の表示中は、その上に重ねるために
        現在のモーダルを親にする。何も出ていなければメインウィンドウ。
        """
        return QApplication.activeModalWidget() or self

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
            on_click_pick=self._on_scene_click,
            on_camera_settled=self._schedule_session_save,
        )
        splitter.addWidget(self.scene.canvas.native)
        self.scene.attach_bottom_overlay(self.panel.height_clip_bar)

        self.right_panel = RightPanel()
        splitter.addWidget(self.right_panel)

        # 何もロードされていない起動直後はHeight Clipを無効化しておく
        self.panel.set_height_clip_enabled(False)
        # 起動直後はプロジェクトが無いので Close Project を無効化しておく
        self.panel.set_project_open(False)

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
        p.sig_new_project.connect(self._on_new_project)
        p.sig_open_project.connect(self._on_open_project)
        p.sig_close_project.connect(self._on_close_project)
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
        p.sig_pick_mode_cancel.connect(self._cancel_pick_modes)
        p.sig_view_preset.connect(self._on_view_preset)
        p.sig_zoom_fit.connect(self._on_zoom_fit)
        p.sig_height_range_changed.connect(self._on_height_range_changed)
        p.sig_height_range_reset.connect(self._on_height_range_reset)
        p.sig_height_range_preview.connect(self._on_height_range_preview)
        p.sig_height_range_committed.connect(self._on_height_range_committed)
        p.sig_height_edit_toggled.connect(self._on_height_edit_toggled)
        p.sig_height_interaction_toggled.connect(self._on_height_interaction_toggled)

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
        rp.sig_tree_unassign_requested.connect(self._on_tree_unassign_requested)
        rp.sig_source_delete_requested.connect(self._on_source_delete_requested)
        rp.sig_properties_requested.connect(self._on_properties_requested)
        rp.sig_all_visible.connect(self._on_all_visible)
        rp.sig_source_load_requested.connect(self._on_source_load_requested)
        rp.sig_tree_load_requested.connect(self._on_tree_load_requested)
        rp.sig_adjacent_load_requested.connect(self._on_adjacent_load_requested)
        rp.sig_unload_all_requested.connect(self._on_unload_all_requested)
        rp.sig_advance_requested.connect(self._on_advance_requested)
        rp.sig_loaded_advance_requested.connect(self._on_loaded_advance_requested)

    # ──────────────────────────────────────
    # プロジェクト読み込み・LASインポート
    # ──────────────────────────────────────

    def _on_open_project(self):
        """「Open Project」から呼ばれる。**既存の**プロジェクトフォルダだけを開く。

        以前はここで `mkdir` し、目録が無いフォルダは `TreeStore.open` が黙って
        新規プロジェクトにしていた。
        フォルダを選び間違えたときにそのフォルダが静かにプロジェクトになるので、
        新規作成は `New Project` に分け、ここでは断るだけにする。

        プロジェクトを開いている間はボタン自体が無効なので通常は
        未オープンの状態からしか来ない。末尾の `_close_current_project()` は
        `_open_project` を呼ぶ他の経路に対する防御として残してある。
        """
        folder = QFileDialog.getExistingDirectory(self, "Select a project folder")
        if not folder:
            return
        folder = Path(folder)
        if not ps.looks_like_project(folder):
            QMessageBox.warning(
                self, "Not a project",
                f"{folder.name} has no project.json and no catalog under revs/.\n\n"
                "Use New Project to create one."
            )
            return
        if not self._close_current_project():
            return
        self._open_project(folder)

    def _on_new_project(self):
        """「New Project」から呼ばれる。`NewProjectDialog` でプロジェクト名と作成先を
        聞き、そのフォルダをアプリ自身が作ってから開く。

        以前は `QFileDialog.getExistingDirectory` 1つで済ませ、既存の空フォルダを
        選ぶかダイアログ内蔵の「新規フォルダ」ボタンで作るかをユーザーに委ねていたが、
        後者が見つけにくいという指摘を受けてこの形に変えた。

        `Open Project` との違いはここだけが「作る」ことである。既にプロジェクトの
        フォルダを選んだら**作らずに断る**。上書きの確認も出さない —— 既存のプロジェクトを
        壊す経路をアプリに持たせないため。名前が既存の（空でない）フォルダと
        衝突した場合だけ確認する。

        実際の初回コミットは `TreeStore.open` の「目録も無い＝新しいフォルダ」の枝が
        `empty_catalog` → `commit_catalog` で行う。ここはフォルダの用意と
        検査だけを担う。

        `Open Project` と同じく、プロジェクトを開いている間はボタン自体が無効なので
        通常は未オープンの状態からしか来ない。
        """
        folder = NewProjectDialog.get_new_project_folder(self)
        if folder is None:
            return

        if ps.looks_like_project(folder):
            QMessageBox.warning(
                self, "Already a project",
                f"{folder.name} is already a MIST project folder.\n\n"
                "Use Open Project to open it."
            )
            return

        if folder.exists():
            try:
                not_empty = any(folder.iterdir())
            except OSError:
                not_empty = True   # 読めないフォルダは「空ではない」側に寄せて確認を出す
            if not_empty:
                answer = QMessageBox.question(
                    self, "Folder is not empty",
                    f"{folder.name} is not empty.\n"
                    "Make this folder a new project?\n\n"
                    "project.json and revs/ will be created. Existing files are left alone.",
                    QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
                )
                if answer != QMessageBox.Yes:
                    return
        else:
            try:
                folder.mkdir(parents=True)
            except OSError as e:
                QMessageBox.critical(
                    self, "Could not create the folder", f"{folder}\n\n{e}"
                )
                return

        if not self._close_current_project():
            return
        self._open_project(folder, created=True)

    def _on_close_project(self):
        """「Close Project」から呼ばれる。閉じて起動直後の状態に戻す。
        """
        if self.project_folder is None:
            return                      # ボタンは無効なので通常は来ない
        name = self.project_folder.name
        if self._close_current_project():
            self.panel.set_status(f"Closed {name}")

    def _close_current_project(self) -> bool:
        """開いているプロジェクトを閉じ、閉じたか（＝呼び出し元が先へ進んでよいか）を返す。

        `New Project` / `Open Project` / `Close Project` の共通処理。
        開いていなければ何もせず True。

        未保存の変更があれば**確認せずに保存してから**閉じる。自動保存が効いているので
        普通は何も残っていないが、直前の自動保存が失敗していた場合はここが最後の保存機会
        になる。保存が失敗したら閉じずに False を返す（`store` を差し替えると
        `pending` / `dirty_trees` ごと編集が消えるため）。

        ロード済みプールがあるときだけ確認を出す（ロードのやり直しが高いため。
        「Unload All」と同じ判断）。

        閉じたあとの状態は `MistApp.__init__` 直後と同一にする。
        シーンは `clear_all_layers()` ではなく `discard_all_layers()` で捨てる ——
        前者は `Markers` と `_layer_cache` を再利用のために持ち続け、点群の配列が
        シーン側から参照されたままになるため。
        """
        if self.project_folder is None:
            return True

        if self.store.has_loaded_pools():
            n = len(self.store.loaded_sources) + len(self.store.loaded_trees)
            answer = QMessageBox.question(
                self, "Close project",
                f"Closing the project will unload {n} loaded item(s). Continue?\n"
                "You can resume this state the next time you open the project.",
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
            )
            if answer != QMessageBox.Yes:
                return False

        if self.store.has_unsaved_changes():
            dlg = self._show_busy("Saving...")
            try:
                self.store.save()
            except Exception as e:
                dlg.close()
                QMessageBox.critical(
                    self, "Error",
                    f"Not closed — saving failed:\n{e}"
                )
                return False
            dlg.close()

        self._write_session_snapshot(clean_exit=True)

        # __init__ と同じ初期状態に戻す
        self._session_timer.stop()
        self._session_hold = False
        self.store = TreeStore()
        self.project_folder = None
        self._selected = {}
        self._clip_xy_bounds = None              # _refresh_view_bounds は消してくれない
        self._highlighted_source_id = None
        self._highlighted_tree_id = None
        self._identify_active = False

        # 進行中のモードを畳む（Escと同じ後始末）
        self._cancel_pick_modes()
        self.panel.reset_polygon_button()       # ポリゴン外でも念のため（従来どおり）
        self.scene.hide_pick_label()
        self.scene.hide_height_clip_preview()
        self.panel.cancel_height_edit()        # Editを残さない（レイヤも一緒に消える）

        self.scene.discard_all_layers()         # Markersと_layer_cacheごと捨てる
        self._draw_cache.clear()                # プール配列への参照を残さない（discard_all_layers と同じ理由）
        self._invalidate_c2c()                  # プロジェクトを閉じるので距離も捨てる
        self.right_panel.set_highlight(None, None)
        self.panel.set_hide_button_enabled(False)
        self.panel.set_project_open(False)
        # プロジェクト側2つ＋ロード済み1回
        self._refresh_project_source_panel()
        self._refresh_project_tree_panel()
        self._refresh_loaded_panel()
        self._refresh_view_bounds()
        self._redraw()
        self._update_window_title()
        return True

    def _open_project(self, folder: Path, rev: str | None = None,
                      created: bool = False):
        """プロジェクトフォルダを開く（json_version:3 のみ、developer_guide.md §7.1）。

        点群は遅延ロードのため、ここで読むのは`project.json`と目録の2ファイルだけである。
        ソース・個体はすべて未ロードの状態で一覧に並び、右クリックメニューでロードすると
        描画される。旧形式（json_versionが3以外）はエラーダイアログを出して中止する。

        `TreeStore.open` が投げる2つの復旧可能なエラーは、それぞれ専用の確認ダイアログへ
        振り分ける（どちらも**自動では書き込まない**）:
          - 目録の参照先が欠けている → 「1つ前の世代で開く / 中止」（v3 §5.1 手順4）
          - project.json が無い（目録は残っている） → ポインタ再生成の可否（v3 §5.3）

        呼び出し元（`_on_open_project` / `_on_new_project`）が先に
        `_close_current_project()` を通しているので、ここに来る時点で前のプロジェクトは
        閉じている。したがって**この関数が途中で失敗すると「何も開いていない」状態で
        止まる**。`created` は
        `New Project` から来たときだけ True で、ステータス行と完了ダイアログの文面が
        変わるだけである（復旧経路の `_open_with_prev_generation` / `_regenerate_pointer`
        からの呼び直しは False のまま）。

        開けたときだけ最後に完了ダイアログ（OKのみ）を出す。ステータス行だけでは
        読み込みが終わったことに気づきにくいため。
        """
        try:
            store = TreeStore.open(folder, rev)
        except ps.UnsupportedProjectVersionError as e:
            QMessageBox.critical(self, "Unsupported project format", str(e))
            return
        except ProjectPointerMissingError as e:
            self._regenerate_pointer(folder, e.latest_rev)
            return
        except ProjectRefsMissingError as e:
            self._open_with_prev_generation(folder, e)
            return
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
            return

        self.store = store
        self.project_folder = folder
        # 再開するかを聞き終えるまで session/ を上書きしない（_offer_resume が解除する）
        self._session_hold = True
        self._selected = {}
        self._highlighted_source_id = None
        self._highlighted_tree_id = None
        self._identify_active = False
        self.right_panel.set_highlight(None, None)

        self._redraw()
        # プロジェクト側2つ＋ロード済み1回
        self._refresh_project_source_panel()
        self._refresh_project_tree_panel()
        self._refresh_loaded_panel()
        self.panel.set_hide_button_enabled(False)
        self._refresh_view_bounds(reset_camera=True)
        self._update_window_title()
        self.panel.set_project_open(True, folder.name)
        if created:
            self.panel.set_status(
                f"Created project {folder.name}"
                " — use Import to add point cloud files"
            )
            QMessageBox.information(
                self, "Project created",
                f"Created {folder.name}.\n\nUse Import to add point cloud files (LAS/LAZ/PLY).",
            )
        else:
            self.panel.set_status(
                f"Opened {len(self.store.meta.sources)} source(s) / "
                f"{len(self.store.meta.trees)} tree(s) (not loaded){self._orphan_raw_note()}"
            )
            if not self._offer_resume(folder):
                QMessageBox.information(
                    self, "Project opened",
                    f"Opened {folder.name}.\n\n"
                    f"{len(self.store.meta.sources)} source(s) / "
                    f"{len(self.store.meta.trees)} tree(s) (not loaded yet).",
                )
        self._session_hold = False

    def _orphan_raw_note(self) -> str:
        """ゴミ回収が見つけたraw/の孤児をステータスに一言添える（v3 §4.3）。

        `raw/`はプロジェクト内で唯一、失うと元のLASからの再インポートが必要になる
        データなので自動削除しない。中断したインポートの残骸である可能性が高いが、
        削除するかどうかはユーザーの判断に委ねる。
        """
        orphans = self.store.orphan_raw_source_ids
        if not orphans:
            return ""
        ids = ", ".join(f"{sid:04d}" for sid in orphans)
        return f" (raw/ still holds source(s) {ids} that the catalog does not reference)"

    # ──────────────────────────────────────
    # 作業状態（session/、developer_guide.md §10）
    # ──────────────────────────────────────

    def _schedule_session_save(self):
        """作業状態の書き出しを予約する（デバウンス）。状態が変わり得る所から気軽に呼んでよい。

        `_redraw`（Hide / Undo / ロード / eye / lock / 高さ / 選択 / Create Tree はすべて
        ここを通る）と、シーンのカメラ操作の終了（`on_camera_settled`）から呼ばれる。
        """
        if self.project_folder is None or self._session_hold:
            return
        self._session_timer.start()

    def _write_session_snapshot(self, clean_exit: bool = False):
        """作業状態を `session/` へ書く。失敗してもログに残すだけで作業は止めない。

        `clean_exit=True` は正常に閉じるときだけ（Close / Open / New Project、ウィンドウを
        閉じる）。次に開いたとき False のまま残っていれば、前回は異常終了だったとわかる。
        Height ClipのEdit中のプレビュー値は書かない（確定値の height_range だけ）。
        """
        self._session_timer.stop()
        if self.project_folder is None or self._session_hold:
            return
        try:
            info, masks = self.store.export_view_snapshot(self._selected)
            info["clean_exit"] = bool(clean_exit)
            info["saved_at"] = ps.utc_now_iso()
            info["camera"] = self.scene.camera_state()
            ps.write_session(self.project_folder, info, masks)
        except Exception as e:
            print(f"[Session] could not write the work state: {e!r}")

    def _offer_resume(self, folder: Path) -> bool:
        """前回の作業状態があれば再開するかを聞き、選ばれたら復元する。

        聞いたかどうか（＝「Project opened」の完了ダイアログを代わりに出したか）を返す。
        「再開しない」を選んでも session/ は消さない（次に何か操作すれば上書きされる）。
        """
        loaded = ps.load_session(folder)
        if loaded is None:
            return False
        info, masks = loaded
        n_src = len(info.get("sources", []))
        n_tree = len(info.get("trees", []))
        if n_src == 0 and n_tree == 0:
            return False

        when = str(info.get("saved_at", "")).replace("T", " ").replace("Z", " UTC")
        if info.get("clean_exit"):
            head = f"Opened {folder.name}.\n\nResume the work state from when it was last closed?"
        else:
            head = (f"Opened {folder.name}.\n\nMIST did not exit normally last time.\n"
                    "Resume the work state from just before that?")
        answer = QMessageBox.question(
            self, "Resume previous work",
            f"{head}\n\n"
            f"{n_src} source(s) / {n_tree} tree(s) loaded, with their hidden points, "
            f"eye / lock, height clip, selection and camera.\nSaved: {when}",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
        )
        if answer == QMessageBox.Yes:
            self._restore_session(info, masks)
        return True

    def _restore_session(self, info: dict, masks: dict):
        """作業状態を復元する。ロードは通常のロードと同じ TreeStore.load_* を順に呼ぶ。

        目録から消えたソース・個体は飛ばし、合わなかったマスクと合わせてステータスに出す。
        途中で失敗しても、そこまでにロードできたものはそのまま残す。
        """
        meta = self.store.meta
        try:
            sids = [int(e["id"]) for e in info.get("sources", [])]
            tids = [int(e["id"]) for e in info.get("trees", [])]
        except (TypeError, KeyError, ValueError):
            QMessageBox.warning(self, "Resume previous work", "The saved work state is unreadable.")
            return
        todo = [("source", sid) for sid in sids if sid in meta.sources] + \
               [("tree", tid) for tid in tids if tid in meta.trees]
        n_gone = len(sids) + len(tids) - len(todo)

        dlg = self._show_busy("Restoring...")
        selected: dict = {}
        skipped: list[str] = []
        try:
            for i, (kind, ident) in enumerate(todo, 1):
                name = (source_display_name(meta.sources[ident].name) if kind == "source"
                        else meta.trees[ident].name)
                dlg.setLabelText(f"Loading {kind} {i}/{len(todo)}: {name}")
                QApplication.processEvents()
                if kind == "source":
                    self.store.load_source(ident)
                else:
                    self.store.load_tree(ident)
            selected, skipped = self.store.restore_view_state(info, masks)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "Resume previous work",
                                 f"Could not restore the work state completely:\n{e}")
            dlg = self._show_busy("Updating view...")
        dlg.setLabelText("Updating view...")
        QApplication.processEvents()
        self._after_load_change(was_empty=True)   # 選択はここで一度捨てられる
        self._selected = selected
        self.panel.set_hide_button_enabled(bool(selected))
        camera = info.get("camera")
        if camera:
            try:
                self.scene.set_camera_state(camera)
            except (TypeError, KeyError, ValueError):
                pass
        self._redraw()
        dlg.close()
        # 復元できた状態を、異常終了の印（clean_exit=False）つきで書き直しておく
        self._session_hold = False
        self._schedule_session_save()

        note = ""
        dropped = n_gone + len([s for s in skipped if "(not loaded)" not in s])
        if dropped:
            note = f" ({dropped} item(s) could not be restored — the project changed since)"
        self.panel.set_status(
            f"Resumed {len(todo)} loaded item(s) — {self._visible_point_count():,} pts visible"
            + (f", {self._selection_count():,} selected" if selected else "") + note
        )

    def closeEvent(self, event):
        """ウィンドウを閉じる＝正常終了。作業状態を clean_exit=True で書いてから閉じる。"""
        self._write_session_snapshot(clean_exit=True)
        super().closeEvent(event)

    def _open_with_prev_generation(self, folder: Path, err: "ProjectRefsMissingError"):
        """目録の参照先が欠けているときの「1つ前の世代で開く / 中止」（v3 §5.1 手順4）。

        `prev_rev`が`null`の場合、またはそれで開くのも失敗した場合は中止する。
        「1つ前の世代で開く」を選んだ場合は`project.json`もその世代を指すように
        書き換える（v3 §6.2 の手動復旧と同じ状態にし、以後の世代の親を確定させるため）。
        """
        detail = "\n".join(err.missing[:10])
        if len(err.missing) > 10:
            detail += f"\n...and {len(err.missing) - 10} more"

        if err.prev_rev is None:
            QMessageBox.critical(
                self, "Cannot open project",
                f"{err}\n\n{detail}\n\nThere is no previous revision to fall back to."
            )
            return

        answer = QMessageBox.question(
            self, "Cannot open project",
            f"{err}\n\n{detail}\n\n"
            f"Open the previous revision ({err.prev_rev}) instead?\n"
            "project.json will be rewritten to point at that revision.",
            QMessageBox.Open | QMessageBox.Cancel, QMessageBox.Cancel,
        )
        if answer != QMessageBox.Open:
            return

        # 開き直すより先にポインタを移す。TreeStore.openはゴミ回収で「現在とその親」以外の
        # 世代を消すため、先に開いてしまうと壊れた世代の目録が消えたあとにポインタだけが
        # それを指したまま残る瞬間が生まれる
        try:
            prev_cat = ps.load_catalog(folder, err.prev_rev)
            still_missing = ps.check_refs(folder, prev_cat)
        except Exception as e:
            QMessageBox.critical(
                self, "Cannot open project",
                f"Could not read the previous revision's catalog: {e}"
            )
            return
        if still_missing:
            QMessageBox.critical(
                self, "Cannot open project",
                "The previous revision is missing files too."
            )
            return

        ps.write_pointer(folder, prev_cat.rev, prev_cat.parent)
        self._open_project(folder)

    def _regenerate_pointer(self, folder: Path, latest_rev: str):
        """project.jsonを失ったときのポインタ再生成（v3 §5.3）。

        連番が最大の目録を現在の世代とみなし、その`parent`を1つ前として扱う。
        **自動では書き込まず、再生成の可否をユーザーに確認する。**
        """
        answer = QMessageBox.question(
            self, "project.json not found",
            "project.json is missing. The current revision can be inferred from the catalog.\n\n"
            f"Revision to use: {latest_rev}\n\n"
            "Rebuild project.json and open?",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
        )
        if answer != QMessageBox.Yes:
            return

        try:
            cat = ps.load_catalog(folder, latest_rev)
            ps.write_pointer(folder, cat.rev, cat.parent)
        except Exception as e:
            QMessageBox.critical(self, "Rebuild failed", str(e))
            return
        self._open_project(folder)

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
        """カメラ・高さスライダー範囲を bbox から更新する。

        bbox は目録のキャッシュから合成するので npy を読む必要がない。
        高さクリップのスライダー範囲は「ロード済みソース＋ロード済み個体」のZ範囲にする。
        呼び出しはロード/アンロード/インポート直後のみ（eyeトグルでは呼ばない）。

        先頭でEditを畳む（`cancel_height_edit()`）。下部バーの板のXYとZ範囲はEdit開始時の
        実測に固定されているためロード構成が変わると
        前提が崩れる。
        """
        self.panel.cancel_height_edit()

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
        if reset_camera:
            self.scene.zoom_to_fit(loaded_bounds or bounds)

    def _fit_bbox(self) -> tuple[np.ndarray, np.ndarray] | None:
        """ビュープリセット/Zoom to Fitの対象bbox。

        表示中（ロード済み＋eye ON）→ ロード済み全体 → プロジェクト全体の順にフォールバックする。
        全部eye OFFのときにFitを押しても何も起きないと壊れて見えるための判断。
        """
        return (self.store.visible_bbox()
                or self.store.loaded_bbox()
                or self.store.project_bbox())

    def _on_import_las(self):
        """LASファイルをインポートする（developer_guide.md §8.1）。

        複数ファイルの一括インポートも**まとめて1つの世代**にする。世代の採番・目録の
        組み立て・コミットは`TreeStore.import_las_files`が行い、ここは進捗表示だけを担う。
        インポートは常にアンロード状態で完了するので、3Dビューには何も出ず、
        プロジェクトパネルに行が増えるだけである。
        """
        if self.project_folder is None:
            QMessageBox.warning(self, "Warning", "Open a project first.")
            return

        # 対象ファイル・登録名・タイル分割を決める。同名・空名・読めないヘッダはダイアログ内で
        # 行ごとに示し、解消するまでImportを押せない（進捗ダイアログを出す前に済ませる）。
        # TreeStore.import_las_files側のガードは他の呼び出し元・テストのための最後の砦
        plan = ImportDialog.get_import_plan(self, self.store.source_names)
        if not plan:
            return
        paths = [item.path for item in plan]
        names = [item.name for item in plan]
        grids = [item.grid for item in plan]

        progress = QProgressDialog("Reading point clouds...", None, 0, len(paths), self)
        progress.setAttribute(Qt.WA_DeleteOnClose)   # _show_busyと同じ理由（closeだけでは窓が残る）
        progress.setWindowTitle("Reading")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setCancelButton(None)

        current_name = ""
        phase = "Reading"   # タイル分割するファイルは Scanning → Splitting の2回読む

        def _on_file(index, path):
            nonlocal current_name
            current_name = path.name
            progress.setValue(index)
            QApplication.processEvents()

        def _on_phase(name):
            nonlocal phase
            phase = name

        def _on_progress(done, total):
            pct = int(done / total * 100) if total else 0
            progress.setLabelText(
                f"{phase}: {current_name}\n{done:,} / {total:,} pts  ({pct}%)"
            )
            QApplication.processEvents()

        try:
            added = self.store.import_las_files(paths, names=names, grids=grids,
                                                on_file=_on_file, on_progress=_on_progress,
                                                on_phase=_on_phase)
            progress.setValue(len(paths))
        except Exception as e:
            progress.close()
            QMessageBox.critical(self, "Error", str(e))
            # コミット点の前で失敗しているのでディスクは元のまま。メモリも
            # import_las_files が巻き戻すので、開き直す必要はない
            return

        progress.close()

        self._refresh_source_panel()
        self._refresh_view_bounds(reset_camera=not self.store.has_loaded_pools())
        self._update_window_title()
        files = f"{len(paths)} file(s)"
        if len(added) != len(paths):
            files += f" as {len(added)} sources"
        self.panel.set_status(
            f"Imported {files} — not loaded; right-click to load"
            + self._orphan_raw_note()
        )

    def _on_export_points(self):
        """ロード状態と無関係に、プロジェクトフォルダのnpyから直接読んで出力する。

        メモリモデル（ロード済みプール）には一切触れないので、未ロードのソースを
        開かずに個体をエクスポートできる（v3 §8.2）。自動保存下ではディスクが
        常に最新の状態なので、未保存の変更を気にする必要はない。v3で変わるのは
        パス解決が目録（`self.store.meta`）経由になった点だけである。
        """
        if not self.store.meta.sources and not self.store.meta.trees:
            QMessageBox.warning(self, "Warning", "No clouds available to export.")
            return
        if self.project_folder is None:
            QMessageBox.warning(self, "Warning", "Open a project first.")
            return

        selection = ExportSelectionDialog.get_selected_ids(
            self, {sid: source_display_name(n) for sid, n in self.store.source_names.items()},
            self.store.source_colors,
            self.store.tree_names, self.store.tree_colors,
        )
        if selection is None:
            return
        selected_source_ids, selected_tree_ids = selection
        if not selected_source_ids and not selected_tree_ids:
            QMessageBox.warning(self, "Warning", "Nothing selected to export.")
            return

        out_folder = QFileDialog.getExistingDirectory(self, "Select the output folder")
        if not out_folder:
            return
        out_folder = Path(out_folder)

        dlg = self._show_busy("Writing LAS...")
        try:
            n_sources = 0
            if selected_source_ids:
                source_out = out_folder / "sources"
                source_out.mkdir(exist_ok=True)
                for source_id in selected_source_ids:
                    # 現在の版の assignment.npy を読み、==0 の点だけを raw の xyz.npy から拾う
                    assignment = np.asarray(ps.load_source_assignment(
                        self.project_folder, self.store.meta, source_id))
                    idx = np.flatnonzero(assignment == 0)
                    if len(idx) == 0:
                        continue
                    mm = ps.load_source_xyz(self.project_folder, source_id, mmap=True)
                    xyz = np.empty((len(idx), 3), dtype=np.float64)
                    for s in range(0, len(idx), _EXPORT_CHUNK):
                        xyz[s:s + _EXPORT_CHUNK] = mm[idx[s:s + _EXPORT_CHUNK]]
                    del mm
                    stem = source_display_name(self.store.meta.sources[source_id].name)
                    save_las(source_out / f"{stem}.las", xyz)
                    n_sources += 1

            n_trees = 0
            if selected_tree_ids:
                tree_out = out_folder / "trees"
                tree_out.mkdir(exist_ok=True)
                for tree_id in selected_tree_ids:
                    # 個体は現在の版の xyz.npy をそのまま出す（ソースを開く必要がない）
                    xyz, _, _ = ps.load_tree_arrays(
                        self.project_folder, self.store.meta, tree_id)
                    if len(xyz) == 0:
                        continue
                    save_las(tree_out / f"{self.store.meta.trees[tree_id].name}.las",
                             np.asarray(xyz))
                    n_trees += 1
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "Error", str(e))
            return
        dlg.close()

        self.panel.set_status(
            f"Exported {n_sources} source(s) and {n_trees} tree(s) to LAS: {out_folder}"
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
        「所属idでのソート / np.unique / ソース横断のvstack」は不要。

        `_draw_cache`（layer_id -> (indices, sel_mask, pts, sel_pts)）が
        `indices`/`sel_mask` のオブジェクト同一性でgatherコピーの再実行を避ける
        （不変条件V）。クリップも高さ絞りも
        無ければ `pts` は `xyz` そのもの（コピー無し）。

        Height ClipのEdit中（`_height_edit_range is not None`）は`_redraw_height_edit`へ
        分岐する（範囲外の点も暗く描く）。
        """
        self._schedule_session_save()
        if self._height_edit_range is not None:
            self._redraw_height_edit()
            return

        candidates = self.store.view_state["visible_indices"]
        live = {layer_id(k) for k in candidates}
        for lid in list(self._draw_cache):
            if lid not in live:
                del self._draw_cache[lid]

        self.scene.clear_all_layers()
        sel_parts = []

        for key, indices in candidates.items():
            kind, ident = key
            xyz = self.store.pool_xyz(key)
            sel_mask = self._selected.get(key)
            lid = layer_id(key)

            c = self._draw_cache.get(lid)
            if c is not None and c[0] is indices and c[1] is sel_mask:
                pts, sel_pts = c[2], c[3]  # ヒット: 前回と同じオブジェクト
            else:
                sel_pts = None
                if sel_mask is None:
                    # clipも高さ絞りも無ければindicesは全行 → コピーせずxyzをそのまま渡す
                    pts = xyz if len(indices) == len(xyz) else xyz[indices]
                else:
                    hit = sel_mask[indices]
                    pts = xyz[indices[~hit]]
                    if hit.any():
                        sel_pts = xyz[indices[hit]]
                self._draw_cache[lid] = (indices, sel_mask, pts, sel_pts)

            if sel_pts is not None:
                sel_parts.append(sel_pts)

            if kind == POOL_SOURCE:
                color = (HIGHLIGHT_COLOR if ident == self._highlighted_source_id
                         else self.store.source_colors[ident])
            else:
                color = (HIGHLIGHT_COLOR if ident == self._highlighted_tree_id
                         else self.store.tree_colors[ident])
            self.scene.set_layer(lid, pts, color, point_size=POINT_SIZE)

        if sel_parts:
            self.scene.set_layer("sel", np.vstack(sel_parts), SELECTED_COLOR, point_size=POINT_SIZE)

        # 登録したレイヤーを静止用/LOD用バッファへ一括反映（操作中LODはscene側で完結）
        self.scene.commit_layers()
        # commit_layersは予約までで、実際のGPUアップロードは次のpaintGLの中で起きる。
        # 進行中ダイアログを閉じる前に画面を更新し終えるため、ここで同期的に1フレーム描く
        self.scene.flush_to_screen()

    def _redraw_height_edit(self):
        """Height ClipのEdit中の描画。帯の内側は通常どおり、外側は暗い色の別レイヤで描く。

        `height_range`を無視した候補（`visible_indices_ignoring_height`）を使うので、
        Hide・ポリゴンクリップ・eyeは従来どおり効いたまま、帯の外だけが暗く見える。

        `_draw_cache`は使わない（Edit開始/終了時にclearされる）。帯が動いても`indices`/
        `sel_mask`自体はオブジェクトとして変わらないため、素通しで使うと`is`判定の
        キャッシュが誤ってヒットし、古い分割のまま描き続けてしまう。

        帯がそのプールの点を**全部含む**（n_in == 全体）か**1点も含まない**（n_in == 0）
        ときは、空側のgatherとset_layerをまるごと省く（`clear_all_layers()`が先頭で
        全レイヤを非表示にしているので、呼ばないレイヤは自動的に非表示のまま）。
        全内かつclip/選択も無いプールは
        `xyz`をそのまま渡す（`_redraw`と同じゼロコピー）ので、`commit_layers`の
        `cached[0] is xyz`短絡が効いてGPUアップロードすら起きない。

        全内/全外の判定自体も`TreeStore.visible_pool_z_bounds()`の実測Z範囲で先に行い、
        帯がプールを丸ごと含む/丸ごと外すときは`xyz[idx,2]`のgatherと内外マスクの生成を
        まるごと省く。比較は
        `xyz.dtype.type()`へキャストした値で行う——float64のまま比べると通常経路との
        境界1点がずれうる。

        末尾は`flush_to_screen()`（同期repaint）ではなく`request_update()`（非同期）——
        Edit中のコミットにダイアログは無く、UIスレッドを止める理由が無いため。
        """
        z_min, z_max = self._height_edit_range
        candidates = self.store.visible_indices_ignoring_height()
        pool_z = self.store.visible_pool_z_bounds()
        self.scene.clear_all_layers()
        sel_in: list[np.ndarray] = []
        sel_out: list[np.ndarray] = []

        for key, idx in candidates.items():
            kind, ident = key
            xyz = self.store.pool_xyz(key)
            n_total = len(idx)

            # 帯がこのプールを丸ごと含む/丸ごと外すなら、zのgatherも内外マスクも作らない。
            zb = pool_z.get(key)
            zlo = xyz.dtype.type(z_min)
            zhi = xyz.dtype.type(z_max)
            if zb is not None and zlo <= zb[0] and zb[1] <= zhi:
                inside, n_in = None, n_total          # 全内
            elif zb is not None and (zb[1] < zlo or zb[0] > zhi):
                inside, n_in = None, 0                # 全外
            else:
                z = xyz[idx, 2]
                inside = (z >= z_min) & (z <= z_max)
                n_in = int(np.count_nonzero(inside))
            sel_mask = self._selected.get(key)
            hit = None if sel_mask is None else sel_mask[idx]

            if kind == POOL_SOURCE:
                color = (HIGHLIGHT_COLOR if ident == self._highlighted_source_id
                         else self.store.source_colors[ident])
            else:
                color = (HIGHLIGHT_COLOR if ident == self._highlighted_tree_id
                         else self.store.tree_colors[ident])

            lid = layer_id(key)

            if n_in:  # 内側があるときだけ本体側を作る
                if n_in == n_total:
                    in_rows, in_hit = idx, hit  # 全内: 帯でのふるい分けは不要
                else:
                    in_rows = idx[inside]
                    in_hit = None if hit is None else hit[inside]
                if in_hit is None:
                    pts = xyz if len(in_rows) == len(xyz) else xyz[in_rows]
                else:
                    rows = in_rows[~in_hit]
                    sel_rows = in_rows[in_hit]
                    if len(sel_rows):
                        sel_in.append(xyz[sel_rows])
                    pts = xyz[rows]
                self.scene.set_layer(lid, pts, color, point_size=POINT_SIZE)

            if n_in != n_total:  # 外側があるときだけ（全内なら丸ごと省略）
                if n_in == 0:
                    out_rows, out_hit = idx, hit  # 全外: 帯でのふるい分けは不要
                else:
                    out_rows = idx[~inside]
                    out_hit = None if hit is None else hit[~inside]
                if out_hit is None:
                    pts = xyz if len(out_rows) == len(xyz) else xyz[out_rows]
                else:
                    rows = out_rows[~out_hit]
                    sel_rows = out_rows[out_hit]
                    if len(sel_rows):
                        sel_out.append(xyz[sel_rows])
                    pts = xyz[rows]
                self.scene.set_layer(lid + ":dim", pts, dim_color(color), point_size=POINT_SIZE)

        self.scene.set_layer(
            "sel", np.vstack(sel_in) if sel_in else _EMPTY_XYZ, SELECTED_COLOR, point_size=POINT_SIZE)
        self.scene.set_layer(
            "sel:dim", np.vstack(sel_out) if sel_out else _EMPTY_XYZ, dim_color(SELECTED_COLOR),
            point_size=POINT_SIZE)

        self.scene.commit_layers()
        self.scene.request_update()

    def _visible_point_count(self) -> int:
        return sum(len(v) for v in self.store.view_state["visible_indices"].values())

    # ──────────────────────────────────────
    # ロード / アンロード
    # ──────────────────────────────────────

    def _on_source_load_requested(self, source_id: int, load: bool):
        """右パネル（プロジェクトパネル）のソース行の右クリックメニューから呼ばれる。

        自動保存下ではソースにpendingが残ったままアンロードされることはない
        （個体作成の直後に必ず保存されるため）。
        """
        was_empty = not self.store.has_loaded_pools()
        dlg = self._show_busy("Loading..." if load else "Unloading...")
        try:
            if load:
                self.store.load_source(source_id)
            else:
                self.store.unload_source(source_id)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self._dialog_parent(), "Error", str(e))
            return
        # ここから先（パネル再構築・GPUアップロード・最初の1フレーム）もダイアログで覆う
        # ―― 閉じてから表示されるまでの空白を無くす
        dlg.setLabelText("Updating view...")
        QApplication.processEvents()
        self._after_load_change(was_empty)
        dlg.close()
        name = source_display_name(self.store.meta.sources[source_id].name)
        self.panel.set_status(
            f"{'Loaded' if load else 'Unloaded'} source: {name}"
        )

    def _on_tree_load_requested(self, tree_id: int, load: bool):
        """右パネルの個体行の右クリックメニューから呼ばれる。

        個体プールはメモリが唯一の真値なので、未保存の変更がある個体のアンロードは
        TreeStore側で拒否される。
        """
        was_empty = not self.store.has_loaded_pools()
        dlg = self._show_busy("Loading..." if load else "Unloading...")
        try:
            if load:
                self.store.load_tree(tree_id)
            else:
                self.store.unload_tree(tree_id)
        except ValueError as e:
            dlg.close()
            QMessageBox.warning(self._dialog_parent(), "Unsaved changes", str(e))
            return
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self._dialog_parent(), "Error", str(e))
            return
        # ここから先（パネル再構築・GPUアップロード・最初の1フレーム）もダイアログで覆う
        # ―― 閉じてから表示されるまでの空白を無くす
        dlg.setLabelText("Updating view...")
        QApplication.processEvents()
        self._after_load_change(was_empty)
        dlg.close()
        name = self.store.meta.trees[tree_id].name
        self.panel.set_status(
            f"{'Loaded' if load else 'Unloaded'} tree: {name}"
        )

    def _on_adjacent_load_requested(self, kind: str, ident: int):
        """プロジェクトパネルの行の右クリック「隣接ソース・個体もロード...」から呼ばれる。

        隣接の検出は目録のbboxのみで行う。
        ロードは加算なので、途中で失敗しても既にロードできたものはそのまま残す。
        """
        result = AdjacentLoadDialog.get_selection(
            self._dialog_parent(), self.store, kind, ident, self._adjacent_distance)
        if result is None:
            return
        source_ids, tree_ids, self._adjacent_distance = result
        if not source_ids and not tree_ids:
            return

        was_empty = not self.store.has_loaded_pools()
        total = len(source_ids) + len(tree_ids)
        dlg = self._show_busy(f"Loading... (0/{total})")
        failed: list[str] = []
        done = 0
        for source_id in source_ids:
            done += 1
            dlg.setLabelText(f"Loading... ({done}/{total}) {source_display_name(self.store.meta.sources[source_id].name)}")
            QApplication.processEvents()
            try:
                self.store.load_source(source_id)
            except Exception as e:
                failed.append(f"{source_display_name(self.store.meta.sources[source_id].name)}: {e}")
        for tree_id in tree_ids:
            done += 1
            dlg.setLabelText(f"Loading... ({done}/{total}) {self.store.meta.trees[tree_id].name}")
            QApplication.processEvents()
            try:
                self.store.load_tree(tree_id)
            except Exception as e:
                failed.append(f"{self.store.meta.trees[tree_id].name}: {e}")
        # ここから先（パネル再構築・GPUアップロード・最初の1フレーム）もダイアログで覆う
        # ―― 閉じてから表示されるまでの空白を無くす
        dlg.setLabelText("Updating view...")
        QApplication.processEvents()
        self._after_load_change(was_empty)
        dlg.close()
        if failed:
            QMessageBox.warning(self._dialog_parent(), "Some items could not be loaded", "\n".join(failed))
        self.panel.set_status(f"Loaded {total - len(failed)} item(s)")

    def _on_unload_all_requested(self):
        """ロード済みパネル下部の「Unload All」から呼ばれる。

        ソース→個体の順に降ろす。未保存の個体は TreeStore 側で拒否されるので、
        その個体だけロード済みのまま残し、最後にまとめて警告する。
        """
        source_ids = list(self.store.loaded_sources)
        tree_ids = list(self.store.loaded_trees)
        total = len(source_ids) + len(tree_ids)
        if total == 0:
            return

        parts = []
        if source_ids:
            parts.append(f"{len(source_ids)} source(s)")
        if tree_ids:
            parts.append(f"{len(tree_ids)} tree(s)")
        answer = QMessageBox.question(
            self, "Unload All",
            f"Unload {' and '.join(parts)}?\n"
            "You will have to load them again.",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
        )
        if answer != QMessageBox.Yes:
            return

        was_empty = not self.store.has_loaded_pools()      # 常に False だが規約どおり渡す
        dlg = self._show_busy("Unloading...")
        failed: list[str] = []
        for source_id in source_ids:
            self.store.unload_source(source_id)
        for tree_id in tree_ids:
            try:
                self.store.unload_tree(tree_id)
            except ValueError as e:
                failed.append(str(e))
        # ここから先（パネル再構築・GPUアップロード・最初の1フレーム）もダイアログで覆う
        # ―― 閉じてから表示されるまでの空白を無くす
        dlg.setLabelText("Updating view...")
        QApplication.processEvents()
        self._after_load_change(was_empty)
        dlg.close()
        if failed:
            QMessageBox.warning(self, "Some items could not be unloaded", "\n".join(failed))
        done = total - len(failed)
        self.panel.set_status(
            f"Unloaded {done} item(s)"
            + (f" ({len(failed)} kept — unsaved changes)" if failed else "")
        )

    def _on_advance_requested(self):
        """プロジェクトパネル見出しの「Advance」から呼ばれる。

        ダイアログはロードを自分では行わず、シグナルで既存のハンドラへ委ねる。
        直結なので `emit()` が戻った時点でロードと `_after_load_change` は終わっている。

        目録が大きいとテーブルの構築に時間が要る（個体2000件で実測）。
        `_on_loaded_advance_requested` と同じく
        組み終えるまで busy を被せ、押してから何も起きない時間を作らない。
        """
        busy = self._show_busy("Collecting...")
        try:
            dlg = AdvanceTableDialog(self, self.store)
        finally:
            busy.close()
        dlg.sig_load_requested.connect(self._on_object_load_requested)
        dlg.sig_adjacent_load_requested.connect(self._on_adjacent_load_requested)
        dlg.exec_()
        dlg.deleteLater()   # 親付きのままだと閉じても窓とテーブルが残る（_show_busy参照）

    def _on_object_load_requested(self, kind: str, ident: int, load: bool):
        """(kind, ident) を既存のソース／個体のロードハンドラへ振り分ける。"""
        if kind == "source":
            self._on_source_load_requested(ident, load)
        else:
            self._on_tree_load_requested(ident, load)

    def _on_loaded_unload_requested(self, kind: str, ident: int) -> bool:
        """ロード済みAdvanceテーブルの操作列のアンロードボタンから呼ばれる。

        シグナルではなくコールバックなのは、**降りたかどうかを返す必要がある**ため
        （未保存の個体は `TreeStore` に拒否されるので、押しても降りないことがある。
        `_compute_c2c_distances` が返り値のためにコールバックなのと同じ事情）。

        実処理は既存の `_on_object_load_requested` に丸ごと委ねる ―
        busy ダイアログ・未保存個体の警告・`_after_load_change`
        （選択破棄・C2C破棄・両パネル再構築・再描画・タイトル更新）・
        ステータス表示はすべてその先で起きる。直結の同期呼び出しなので、
        戻った時点で `store` は最終状態になっている。
        """
        self._on_object_load_requested(kind, ident, False)
        return not (self.store.is_source_loaded(ident) if kind == "source"
                    else self.store.is_tree_loaded(ident))

    def _on_loaded_advance_requested(self):
        """ロード済みパネル見出しの「Advance」から呼ばれる。

        行の算出はプールのmin/maxなので500万点で約230ms要る。
        テーブルを開く前にbusyを出し、組み終えてから閉じる。
        """
        busy = self._show_busy("Collecting...")
        try:
            source_rows = build_loaded_rows(
                {sid: pool.xyz for sid, pool in self.store.loaded_sources.items()},
                self.store.source_names)
            tree_rows = build_loaded_rows(
                {tid: pool.xyz for tid, pool in self.store.loaded_trees.items()},
                self.store.tree_names)
        finally:
            busy.close()

        dlg = LoadedTableDialog(self, source_rows, tree_rows,
                                 self.store.view_state["source_visible"],
                                 self.store.view_state["tree_visible"],
                                 self._on_loaded_unload_requested,
                                 distance_fn=self._compute_c2c_distances)
        dlg.sig_visibility_requested.connect(self._on_object_visibility_requested)
        dlg.exec_()
        dlg.deleteLater()   # 親付きのままだと閉じても窓とテーブルが残る（_show_busy参照）
        if self._c2c_results is not None:      # ダイアログ内で計算した距離をパネルへ出す
                                                # （モーダルの裏では反映しない）
            # プロジェクト側2つ＋ロード済み1回
            self._refresh_project_source_panel()
            self._refresh_project_tree_panel()
            self._refresh_loaded_panel()

    def _compute_c2c_distances(self, kind: str, ident: int) -> dict[tuple[str, int], float | None]:
        """ロード済みAdvanceテーブルのC2C計算。

        シグナルではなくコールバックで呼ばれる（返り値が要るため）。
        モーダルの上に busy を重ねるのは `_dialog_parent()` が面倒を見る。
        `DEFAULT_DOWNSAMPLE_STEP`（10 ≒ 約10%）でストライド間引きしてから計算する —
        数百万点の点群だとKD木構築・箱マスクが実機で数秒かかることが分かったための
        高速化フォローアップ（間引きは点群の部分集合を作るだけなので、
        返る距離は真の最短距離以上にしかならない）。

        結果を `self._c2c_results`/`self._c2c_target` に控え、ロード済みパネルの
        「距離」列（⇅から選べる）にも出す。
        """
        target = (self.store.loaded_sources[ident].xyz if kind == "source"
                  else self.store.loaded_trees[ident].xyz)

        others: dict[tuple[str, int], np.ndarray] = {}
        for sid, pool in self.store.loaded_sources.items():
            if not (kind == "source" and sid == ident):
                others[("source", sid)] = pool.xyz
        for tid, pool in self.store.loaded_trees.items():
            if not (kind == "tree" and tid == ident):
                others[("tree", tid)] = pool.xyz

        total = len(others)
        busy = self._show_busy(f"Computing C2C... (0/{total})")   # KD木構築の前に出す
        try:
            def on_progress(done: int, tot: int):
                busy.setLabelText(f"Computing C2C... ({done}/{tot})")
                QApplication.processEvents()
            results = min_distance_to_many(target, others, on_progress=on_progress,
                                            step=DEFAULT_DOWNSAMPLE_STEP)
        finally:
            busy.close()
        self._c2c_results = results          # パネルの「距離」列の出所
        self._c2c_target = (kind, ident)
        return results

    def _on_object_visibility_requested(self, kind: str, ident: int, visible: bool):
        """(kind, ident) を既存の表示切替ハンドラへ振り分け、パネルのeyeも合わせる。

        パネル自身のeyeから来る経路（_on_source_visibility / _on_all_visible）はパネルを
        作り直さないが、テーブルから来た場合はパネルの行のeyeが古いままになるため、
        ここだけ再構築する（モーダルの裏なので
        作り直しのチラつきは見えない）。
        """
        if kind == "source":
            self._on_source_visibility(ident, visible)
            self._refresh_source_panel()
        else:
            self._on_tree_visibility(ident, visible)
            self._refresh_tree_panel()

    def _invalidate_c2c(self):
        """プールの構成が変わったらC2Cの結果を捨てる。

        残すと「どの時点の距離か」を説明できない値がパネルに出続ける。
        パネルを作り直す前に呼ぶこと（後だと1回ぶん古い値が出る）。
        """
        self._c2c_results = None
        self._c2c_target = None

    def _after_load_change(self, was_empty: bool):
        """ロード/アンロード後の共通処理。

        プールの構成が変わると行番号がずれるため選択は捨てる。
        何もロードされていない状態から最初の1つをロードしたときだけカメラを合わせる。
        プールの構成が変わるので直近のC2C結果も捨てる。
        """
        self._invalidate_c2c()
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        # プロジェクト側2つ＋ロード済み1回
        self._refresh_project_source_panel()
        self._refresh_project_tree_panel()
        self._refresh_loaded_panel()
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

    def _on_toggle_selected_visible(self):
        """Eキー。ロード済みパネルで選択中の行（クリックピック/Identify/パネルで選んだもの）の
        eyeを反転する。

        パネルのeyeクリックと同じ経路（`RightPanel.toggle_selected_visible` →
        `sig_*_visibility` → `_on_source_visibility` / `_on_tree_visibility`）なので、
        ここではステータスを出すだけ。選択が無ければその旨を出して何もしない。
        """
        res = self.right_panel.toggle_selected_visible()
        if res is None:
            self.panel.set_status("Eye: click a point or select a row first")
            return
        kind, ident, visible = res
        if kind == "source":                 # パネルのkindは"source"/"tree"（PoolKeyの"src"ではない）
            text = f"source / {source_display_name(self.store.meta.sources[ident].name)}"
        else:
            text = f"tree / {self.store.meta.trees[ident].name}"
        self.panel.set_status(f"{'Shown' if visible else 'Hidden'}: {text} — press E to toggle")

    def _on_all_visible(self, visible: bool):
        """ロード済みパネルの共通ヘッダーのeyeで、全ソース・全個体をまとめて表示/非表示にする
        （旧_on_source_all_visible/_on_tree_all_visibleを統合し、_redraw()を1回で済ませる）。
        

        対象は**ロード済みプールだけ**。eyeが効くのはロード済みプールに限られるうえ、
        未ロードのidへ書くとアンロード時にpopしたフラグが復活してしまう。

        **パネルは作り直さない**。行のeyeは`LoadedTreeView.set_all_visible`が
        シグナルを出す前に書き換えており、行ごとのeye（_on_source_visibility）と
        同じ経路になっている。
        """
        for source_id in self.store.loaded_sources:
            self.store.set_source_visible(source_id, visible)
        for tree_id in self.store.loaded_trees:
            self.store.set_tree_visible(tree_id, visible)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()

    def _loaded_distances(self, kind: str) -> tuple[dict[int, float | None] | None, int | None]:
        """直近のC2C結果を kind で絞り、(距離の辞書, 対象ident) にして返す。

        結果は (kind, ident) キーなので、必ずここで kind を落としてからパネルへ渡す ――
        ソースと個体はID空間が別で、素のidentでは衝突する。
        """
        if self._c2c_results is None:
            return None, None
        dists = {ident: d for (k, ident), d in self._c2c_results.items() if k == kind}
        target = self._c2c_target[1] if self._c2c_target[0] == kind else None
        return dists, target

    def _refresh_project_source_panel(self):
        """プロジェクトパネル側のSourceフォルダだけを再構築する（全件、未ロードも含む）。
        ロード済みパネル側は触らない ―― 両方まとめて更新したい呼び出し元は
        `_refresh_source_panel`（このメソッド＋`_refresh_loaded_panel()`）を使うこと。
        """
        pct = self.store.unclassified_percent()
        self.right_panel.update_project_sources(
            self.store.source_names,
            catalog_source_metrics(self.store.meta, pct),
            {sid: self.store.is_source_loaded(sid) for sid in self.store.meta.sources},
        )
        self.right_panel.set_advance_enabled(bool(self.store.meta.sources))

    def _refresh_project_tree_panel(self):
        """プロジェクトパネル側のTreeフォルダだけを再構築する（全件、未ロードも含む）。
        ロード済みパネル側は触らない ―― 両方まとめて更新したい呼び出し元は
        `_refresh_tree_panel`（このメソッド＋`_refresh_loaded_panel()`）を使うこと。
        """
        self.right_panel.update_project_trees(
            self.store.tree_names,
            catalog_tree_metrics(self.store.meta),
            {tid: self.store.is_tree_loaded(tid) for tid in self.store.meta.trees},
        )

    def _refresh_loaded_panel(self):
        """ロード済みパネル（Source/Tree共通の1つのQTreeView）を`refresh()`1回でまとめて
        再構築する。行の右端に出す値（既定Prog.、見出しの⇅で切替可）はプールの実測点数
        len(pool.xyz)から組む。直近のC2C結果が
        あれば「距離」も渡す。

        Source/Tree両方の5つ組を先に作ってから`RightPanel.update_loaded`を1回だけ呼ぶ ――
        `update_loaded_sources`→`update_loaded_trees`と2回呼ぶとモデルの全再構築が2回
        走ってしまう（`LoadedTreeView.refresh()`は毎回両フォルダを組み直すため）。
        """
        self.right_panel.set_loaded_distance_available(self._c2c_results is not None)

        # ロード済みパネルへ渡す5つの辞書は、必ず loaded_names のキー集合から作る。
        # TreeStore の辞書（source_colors/tree_colors・view_state）をそのまま渡すと、
        # 渡した後の pop がビューの保持している引数に遅れて効き、名前辞書とずれる。
        pct = self.store.unclassified_percent()          # 現行は同じものを2回呼んでいる
        src_loaded_ids = set(self.store.loaded_sources)
        src_dists, src_target = self._loaded_distances("source")
        src_loaded_names = {sid: name for sid, name in self.store.source_names.items()
                            if sid in src_loaded_ids}
        source_args = (
            src_loaded_names,
            {sid: self.store.source_colors[sid] for sid in src_loaded_names},
            pool_metrics({sid: len(p.xyz) for sid, p in self.store.loaded_sources.items()}, pct,
                         distances=src_dists, target_ident=src_target),
            {sid: self.store.view_state["source_locked"].get(sid, False) for sid in src_loaded_names},
            {sid: self.store.view_state["source_visible"].get(sid, True) for sid in src_loaded_names},
        )

        tree_loaded_ids = set(self.store.loaded_trees)
        tree_dists, tree_target = self._loaded_distances("tree")
        tree_loaded_names = {tid: name for tid, name in self.store.tree_names.items()
                             if tid in tree_loaded_ids}
        tree_args = (
            tree_loaded_names,
            {tid: self.store.tree_colors[tid] for tid in tree_loaded_names},
            pool_metrics({tid: len(p.xyz) for tid, p in self.store.loaded_trees.items()},
                         distances=tree_dists, target_ident=tree_target),
            {tid: self.store.view_state["tree_locked"].get(tid, False) for tid in tree_loaded_names},
            {tid: self.store.view_state["tree_visible"].get(tid, True) for tid in tree_loaded_names},
        )

        self.right_panel.update_loaded(source_args, tree_args)

    def _refresh_source_panel(self):
        """右パネルのソース一覧を再構築する（プロジェクトパネル=全件、ロード済みパネル=ロード分のみ）。
        行の右端に出す値（既定Prog.、見出しの⇅で切替可）は core.panel_metrics で組む ―
        プロジェクト側は目録（TreeStore.meta）とunclassified_percent()から、ロード済み側は
        プールの実測点数len(pool.xyz)から。
        ロード済み側には直近のC2C結果があれば「距離」も渡す
        （プロジェクト側は触らない）。

        プロジェクト側の更新＋ロード済みパネルの更新（Source/Treeまとめて1回）の組み合わせ。
        Source/Tree両方を続けて更新したい場合は、この2メソッドを両方呼ぶより
        `_refresh_project_source_panel()`＋`_refresh_project_tree_panel()`＋
        `_refresh_loaded_panel()` の順で呼ぶ方がロード済みパネルの再構築が1回で済む。
        """
        self._refresh_project_source_panel()
        self._refresh_loaded_panel()

    def _refresh_tree_panel(self):
        """右パネルの個体一覧を再構築する（プロジェクトパネル=全件、ロード済みパネル=ロード分のみ）。
        個体はProg.を持たないので、pool_metricsにunclassified_pctは渡さない。
        ロード済み側には直近のC2C結果があれば「距離」も渡す
        （プロジェクト側は触らない）。

        `_refresh_source_panel`と同様、Source/Tree両方を続けて更新する場合は
        `_refresh_project_source_panel()`＋`_refresh_project_tree_panel()`＋
        `_refresh_loaded_panel()` を使うこと。
        """
        self._refresh_project_tree_panel()
        self._refresh_loaded_panel()

    def _on_start_polygon(self):
        if not self.store.has_loaded_pools():
            QMessageBox.warning(self, "Warning", "Load a source or a tree first.")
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

        投影は合成行列(M)による単一matmulの一本道（チェーン変換へのフォールバックは
        廃止済み）。使用前に先頭プールのサンプル点でvispyチェーン変換との一致を検証し、
        不一致ならエラー表示のうえ選択を中止する（黙って別実装へ切り替えない）。
        """
        self.panel.reset_polygon_button()
        dlg = self._show_busy("Computing selection...")

        candidates = self.store.view_state["selectable_indices"]
        screen_pts = np.asarray(screen_pts, dtype=np.float64)

        M = self.scene.screen_projection_matrix()
        for key, indices in candidates.items():
            if len(indices) > 0:
                sample = self.store.pool_xyz(key)[indices[:1024]]
                if not self.scene.verify_projection_matrix(M, sample):
                    dlg.close()
                    QMessageBox.critical(
                        self, "Error",
                        "The projection matrix does not match vispy's chained transform. Selection cancelled."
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
                m = np.zeros(len(pool_xyz), dtype=bool) if m is None else m.copy()
                m[indices[inside]] = True
                self._selected[key] = m  # 不変条件V: in-placeで書き換えず差し替える

        n_sel = self._selection_count()
        print(f"[MAIN] selected: {n_sel} pts")

        self._redraw()
        dlg.close()

        self.panel.set_status(f"Selected: {n_sel:,} pts — press Hide to hide them")
        self.panel.set_hide_button_enabled(len(self._selected) > 0)

    def _on_selection_cancelled(self):
        self.panel.reset_polygon_button()

    def _confirm_selection_visible(self, action: str) -> bool:
        """選択点が全部見えているか確かめる（Hide / Create Tree の前）。

        高さクリップを変えても選択は残るので、範囲外（見えていない）選択点が
        あり得る。あれば警告して止め、高さクリップの解除だけを勧める。解除しても
        操作は実行しない——全体の選択を目で確かめてから押し直してもらうため。
        """
        n_out = _count_selected_outside(self._selected, self.store.view_state["visible_indices"])
        if n_out == 0:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Selection outside height clip")
        box.setText(
            f"{n_out:,} pts of the selection are outside the height clip and not shown.\n"
            f"Reset the height clip to review the whole selection before {action}."
        )
        btn_reset = box.addButton("Reset Height Clip", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(btn_reset)
        box.exec_()
        reset = box.clickedButton() is btn_reset
        box.deleteLater()
        if reset:
            self.panel.reset_height_clip()
        return False

    def _selection_status_suffix(self) -> str:
        """高さクリップ変更時のステータスに添える選択の状況（選択が無ければ空）。"""
        if not self._selected:
            return ""
        n_out = _count_selected_outside(self._selected, self.store.view_state["visible_indices"])
        s = f" — Selected: {self._selection_count():,} pts"
        return s + (f" ({n_out:,} outside the height clip)" if n_out else "")

    def _on_hide_selected(self):
        if not self._selected:
            return
        if not self._confirm_selection_visible("hiding"):
            return
        dlg = self._show_busy("Clipping...")
        self.store.clip_by_indices_exclude(self._selected_as_indices())
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()
        dlg.close()
        self.panel.set_status(f"Hidden — {self._visible_point_count():,} pts left")

    def _on_invert_selection(self):
        """選択範囲を反転する。高さクリップを無視した選択可能な点を母集合とし、
        現在の選択を差し引いた残りを新しい選択にする。ロック点・非表示点・既選択点は
        母集合に含まれないため自動的に反転対象外になる。

        高さクリップは一時的な表示窓なので、窓の外の点も反転の対象にする。"""
        dlg = self._show_busy("Working...")
        candidates = self.store.selectable_indices_ignoring_height()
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
        self.panel.set_status(f"Selection inverted: {n:,} pts")

    def _on_create_tree(self):
        """選択点を新しい個体へ移す。

        未分類プールから取った点も既存の個体プールから奪った点も同じように扱える。
        奪われた側の個体もTreeStore側でdirty_treesに入るため、保存時に書き直される。
        """
        if not self._selected:
            return
        if not self._confirm_selection_visible("creating a tree"):
            return
        default_name = f"tree_{self.store.meta.next_tree_id:03d}"
        name, ok = QInputDialog.getText(self, "Create Tree", "Tree name:", text=default_name)
        if not ok:
            return
        name = name.strip() or default_name

        dlg = self._show_busy("Creating tree...")
        self.store.create_tree(name, self._selected_as_indices())
        self._invalidate_c2c()   # 未分類プールから点が抜けるので距離も捨てる
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()
        # プロジェクト側2つ＋ロード済み1回
        self._refresh_project_tree_panel()
        self._refresh_project_source_panel()
        self._refresh_loaded_panel()
        self._update_window_title()

        dlg.setLabelText("Saving...")
        QApplication.processEvents()
        try:
            self.store.save()
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "Error", f"Auto-save failed:\n{e}")
            return
        dlg.close()
        self.panel.set_status(
            f"Created {name} ({len(self.store.meta.trees)} tree(s) total / revision {self.store.meta.rev})"
        )

    def _on_clear_selection(self):
        if not self._selected:
            return
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()
        self.panel.set_status("Selection cleared")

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
        self._schedule_session_save()   # 描画は変わらないので_redrawを通らない

    def _on_tree_lock_changed(self, tree_id: int, locked: bool):
        self.store.set_tree_locked(tree_id, locked)
        self._schedule_session_save()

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

    def _tree_name_taken(self, name: str, exclude_id: int | None = None) -> bool:
        """同名の個体が既にあるか。

        大文字小文字は区別する。ソース名を大小無視で弾いているのはLASのファイル名衝突を
        避けるためで個体名はファイルにならない。
        """
        return any(n == name for tid, n in self.store.tree_names.items() if tid != exclude_id)

    def _on_tree_renamed(self, tree_id: int, new_name: str):
        """個体名を変更する（v3 §4.4: 目録の1フィールド更新のみ、npyには触れない）。

        目録は不変なのでリネームの反映にも新しい世代が要るが、書くのは目録だけで
        データの書き込みはゼロである。未保存の変更があるときは世代を作らず次回の保存に
        相乗りさせる（目録のサマリがnpyより先に進むのを防ぐため）。この規則の実装は
        `TreeStore.rename_tree` にある。

        同名は受け付けない。`rename_tree` の戻り値は「その場で世代を作ったか」であって
        成否ではないため、検査は呼ぶ前にここで行う。
        拒否したときのラベルの復元は末尾の `_refresh_tree_panel()` に任せる。
        """
        if self._tree_name_taken(new_name, exclude_id=tree_id):
            QMessageBox.warning(
                self, "Cannot rename",
                f'A tree named "{new_name}" already exists.\nChoose a different name.',
            )
            self._refresh_tree_panel()
            return
        self.store.rename_tree(tree_id, new_name)
        self._refresh_tree_panel()

    def _on_tree_unassign_requested(self, tree_id: int):
        """個体行の右クリック「未分類に戻す」から呼ばれる。

        点数と由来ソースは目録から出るので、**ロードしていない個体でも確認ダイアログを
        出せる**。実行には local_id が要るため、TreeStore 側が必要に応じてロードする。
        """
        entry = self.store.meta.trees.get(tree_id)
        if entry is None:
            return
        name = entry.name
        n_points = entry.n_points
        hidden = sum(n for sid, n in entry.sources.items()
                     if not self.store.is_source_loaded(sid))

        answer = QMessageBox.question(
            self, "Return to Unassigned",
            f"Return {name} ({n_points:,} pts) to unassigned? The tree will be deleted.\n"
            "This can only be undone until the next save.",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
        )
        if answer != QMessageBox.Yes:
            return

        dlg = self._show_busy("Returning to unassigned...")
        try:
            self.store.unassign_tree(tree_id)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "Error", str(e))
            return

        if self._highlighted_tree_id == tree_id:
            self._highlighted_tree_id = None  # 消えた個体をハイライト対象にしたままにしない
        self._after_load_change(was_empty=False)

        dlg.setLabelText("Saving...")
        QApplication.processEvents()
        try:
            self.store.save()
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "Error", f"Auto-save failed:\n{e}")
            return
        dlg.close()
        self.panel.set_status(
            f"Returned {name} to unassigned ({n_points:,} pts / revision {self.store.meta.rev})"
            + (f" ({hidden:,} pts are not shown — they come from sources that are not loaded)"
               if hidden else "")
        )

    def _on_properties_requested(self, kind: str, ident: int):
        """行の右クリック「Properties...」から呼ばれる。いまの目録（未保存の個体なら
        メモリ上のサマリ）から詳細を組み立ててダイアログで見せるだけで、何も変えない。"""
        meta = self.store.meta
        if kind == "source":
            if ident not in meta.sources:
                return
            title = f"Source Properties - {source_display_name(meta.sources[ident].name)}"
            rows = source_properties(meta, ident)
        else:
            if ident not in meta.trees:
                return
            title = f"Tree Properties - {meta.trees[ident].name}"
            rows = tree_properties(meta, ident)
        PropertiesDialog.show_properties(title, rows, self)

    def _on_source_delete_requested(self, source_id: int):
        """ソース行の右クリック「Delete Source」から呼ばれる（v3 §4.6）。

        削除できるのは全点が未分類のソースだけ。判定は目録の`n_assigned`で行うので、
        ロードしていないソースでもその場で答えられる。条件を満たさなければ理由を
        案内して何もしない（TreeStore.delete_source も同じ条件で ValueError を出す）。
        """
        entry = self.store.meta.sources.get(source_id)
        if entry is None:
            return
        name = source_display_name(entry.name)
        if entry.n_assigned > 0:
            QMessageBox.information(
                self, "Delete Source",
                f"{name} cannot be deleted: {entry.n_assigned:,} pts are assigned to trees.\n"
                "Only sources whose points are all unassigned can be deleted.",
            )
            return
        if self.store.has_unsaved_changes():
            QMessageBox.information(
                self, "Delete Source",
                "There are unsaved changes. Save before deleting a source.",
            )
            return

        answer = QMessageBox.question(
            self, "Delete Source",
            f"Delete {name} ({entry.n_points:,} pts) from the project?\n"
            "Its imported data will be removed. This can only be undone until the next save.",
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
        )
        if answer != QMessageBox.Yes:
            return

        dlg = self._show_busy("Deleting source...")
        try:
            self.store.delete_source(source_id)
        except Exception as e:
            dlg.close()
            QMessageBox.critical(self, "Error", str(e))
            return
        dlg.close()

        if self._highlighted_source_id == source_id:
            self._highlighted_source_id = None  # 消えたソースをハイライト対象にしたままにしない
        self._after_load_change(was_empty=False)
        self.panel.set_status(
            f"Deleted source {name} (revision {self.store.meta.rev})"
            + self._orphan_raw_note()
        )

    def _on_height_range_changed(self, z_min: float, z_max: float):
        """高さクリップを適用する。選択は消さない（範囲外の選択点は見えないまま残る。
        Hide / Create Tree の前に `_confirm_selection_visible` が検査する）。"""
        self.store.set_height_range((z_min, z_max))
        self._height_edit_range = None  # Edit中なら通常描画へ戻す（Editはこの後toggled(False)で畳まれる）
        self.scene.hide_height_clip_preview()
        self._redraw()
        n = self._visible_point_count()
        self.panel.set_status(f"Height clip applied: Z={z_min:.2f}–{z_max:.2f} ({n:,} pts)"
                              + self._selection_status_suffix())

    def _on_height_range_reset(self):
        """高さクリップを解除する。選択は消さない（_on_height_range_changedと同じ）。"""
        self.store.set_height_range(None)
        self._height_edit_range = None  # Edit中なら通常描画へ戻す（Editはこの後toggled(False)で畳まれる）
        self.scene.hide_height_clip_preview()
        self._redraw()
        n = self._visible_point_count()
        self.panel.set_status(f"Height clip cleared: {n:,} pts" + self._selection_status_suffix())

    def _on_height_edit_toggled(self, active: bool):
        """Height Clip の Edit モード開始/終了。

        開始時に**実際に描かれている点**のXYZ範囲をここで1度だけ確定する。
        XYはプレビュー平面の大きさ、ZはZスライダーの
        範囲になる。`_fit_bbox()`/`visible_bbox()`/`loaded_bbox()`（目録bbox）を使わないのは、
        ソースが1本でもロード済みだと板がソース全体に広がり、Zスライダーも地面を含む
        ソース全体のZになってしまうため。`height_range` を測定に含めないのは、含めると
        Applyのたびに範囲が縮む自己参照になるため。

        ドラッグ中・eyeトグル時に取り直さないのは、操作中に板や握りの対応が変わると
        「暴れる」ように見えるのと、`_redraw()` の最短経路に点走査を足さないため。
        """
        if not active:
            # Apply/Resetは先に_on_height_range_changed/_resetが通常描画まで済ませて
            # _height_edit_rangeをNoneにしている。そのときは描き直さない（二重の全点gatherを省く）
            was_editing = self._height_edit_range is not None
            self.scene.end_overlay_interaction()  # 保険（冪等）。降ろし忘れるとLODが解けなくなる
            self._clip_xy_bounds = None
            self._height_edit_range = None
            self.scene.hide_height_clip_preview()
            if was_editing:
                self._draw_cache.clear()
                self._redraw()
            return

        b = self.store.visible_xyz_bounds()   # eye + clip_mask 実測。height_rangeは無視
        if b is None:
            self.panel.cancel_height_edit()   # 表示中0点ならEditに入らない（フォールバックしない）
            self.panel.set_status("No points are visible")
            return

        self._clip_xy_bounds = b[:4]

        # Zスライダーの範囲を実測へ張り替える。適用中の帯は必ず含める。
        # store は触らない（Editを押しただけで描画が変わらないようにする）。
        applied = self.store.view_state["height_range"]
        z_lo, z_hi = height_slider_bounds((b[4], b[5]), applied)
        self.panel.set_height_bounds(z_lo, z_hi, applied)

        # Edit中の描画（範囲外を暗く出す）へ切り替える。まずは適用中の帯があればそれを、
        # 無ければ実測の全域を初期の帯にする
        self._height_edit_range = applied if applied is not None else (z_lo, z_hi)
        self._draw_cache.clear()
        self._redraw()
        self.scene.place_bottom_overlay()

    def _on_height_interaction_toggled(self, active: bool):
        """下部バーの連続操作中はLOD（間引き）表示にする。

        バーはcanvas.nativeの子ウィジェットなので、その操作はvispyのmouse_pressに
        届かず、カメラ操作用のLODには入らない。ここが唯一の入口になる。
        """
        if active:
            self.scene.begin_overlay_interaction()
        else:
            self.scene.end_overlay_interaction()

    def _on_height_range_preview(self, z_min: float, z_max: float):
        self._height_edit_range = (z_min, z_max)
        if self._clip_xy_bounds is None:
            return
        self.scene.set_height_clip_preview(z_min, z_max, self._clip_xy_bounds)

    def _on_height_range_committed(self, z_min: float, z_max: float):
        """スライダーから手が離れた（または値が止まった）ときだけ、帯の内外を描き分け直す。
        """
        if self._height_edit_range is None:
            return
        self._height_edit_range = (z_min, z_max)
        self._redraw()

    def _on_clip_undo(self):
        dlg = self._show_busy("Working...")
        ok = self.store.undo_clip()
        if ok:
            self._redraw()
            dlg.close()
            self.panel.set_status("Undone")
        else:
            dlg.close()
            self.panel.set_status("Nothing to undo")

    def _on_clip_reset(self):
        # Resetは全Hideを戻しUndo履歴も消す（取り消せない）ので、隠した点があれば確認する
        n_hidden = sum(int(len(m) - np.count_nonzero(m))
                       for m in self.store.view_state["clip_mask"].values())
        if n_hidden > 0:
            answer = QMessageBox.question(
                self, "Reset All Clips",
                f"Show all {n_hidden:,} hidden pts again?\n"
                "All Hide operations will be cleared and cannot be undone.",
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
            )
            if answer != QMessageBox.Yes:
                return
        dlg = self._show_busy("Working...")
        self.store.reset_clip()
        self._redraw()
        dlg.close()
        self.panel.set_status(f"All points shown again: {self._visible_point_count():,} pts")

    def _on_start_center_pick(self):
        if not self.store.has_loaded_pools():
            QMessageBox.warning(self, "Warning", "Load a source or a tree first.")
            self.panel.reset_center_pick_button()
            return
        self.scene.start_center_pick_mode()

    def _pick_nearest_visible(self, screen_pt) -> tuple[PoolKey, np.ndarray, float] | None:
        """クリック位置から CENTER_PICK_RADIUS_PX 以内で最も近い可視点を返す。

        戻り値は (key, xyz(3,), 距離²) か、近くに点が無ければ None。
        Identify（所属表示）と Set Center（回転中心）で共有する。

        候補集合は`visible_indices`＝ポリゴン選択と同じ、eye・clip・高さ絞りを
        通った点だけ。投影行列はクリックごとに1回だけ取って全プールで使い回す
        （プールごとに取り直すと、途中でカメラが動いたとき別々の行列で投影される）。

        Raises
        ------
        ProjectionMismatchError
            合成行列がvispyのチェーン変換と一致しなかった場合。呼び出し側で
            エラー表示のうえピックを中止すること。
        """
        screen_pt = np.asarray(screen_pt, dtype=np.float64)
        candidates = self.store.view_state["visible_indices"]

        M = self.scene.screen_projection_matrix()
        for key, indices in candidates.items():          # 先頭の非空プールで1回だけ検証
            if len(indices) > 0:
                sample = self.store.pool_xyz(key)[indices[:1024]]
                if not self.scene.verify_projection_matrix(M, sample):
                    raise ProjectionMismatchError(
                        "The projection matrix does not match vispy's chained transform "
                        "(a non-linear transform may have entered the camera chain)."
                    )
                break

        a, c = pk.pick_planes(M, screen_pt, CENTER_PICK_RADIUS_PX)
        buf = np.empty((4, pk.PICK_CHUNK), dtype=np.float64)

        best_key = None
        best_xyz = None
        best_d2 = np.inf
        for key, indices in candidates.items():
            if len(indices) == 0:
                continue
            bbox = self.store.pool_bbox(key)
            if bbox is not None and pk.box_rejects(a, c, bbox):
                continue                                  # 1点も触らずに飛ばす
            xyz = self.store.pool_xyz(key)
            row, d2 = pk.nearest_on_screen(xyz, indices, M, a, c, screen_pt, buf=buf)
            if row is not None and d2 < best_d2:
                best_d2 = d2
                best_xyz = xyz[row]
                best_key = key

        if best_xyz is None or best_d2 > CENTER_PICK_RADIUS_PX ** 2:
            return None                                   # 正方形の角は半径より遠い
        return best_key, best_xyz, best_d2

    def _on_center_pick(self, screen_pt: list[float]):
        """クリック位置に最も近い可視点へ回転中心を移す。

        探索は`_on_identify_pick`と同じ`_pick_nearest_visible`。
        クリックした手応えとして、`_identify_at`と同じく検索の前にカーソル位置へ波紋を出す。
        """
        self.panel.reset_center_pick_button()
        self.scene.play_click_ripple()
        dlg = self._show_busy("Searching...")
        try:
            hit = self._pick_nearest_visible(screen_pt)
        except ProjectionMismatchError as e:
            dlg.close()
            QMessageBox.critical(self, "Error", str(e))
            return

        if hit is None:
            dlg.close()
            self.panel.set_status("Pivot: no point found nearby")
            return

        _key, best_xyz, _d2 = hit
        dlg.close()
        self.scene.set_camera_center(best_xyz)
        self.panel.set_status(
            f"Pivot moved to ({best_xyz[0]:.2f}, {best_xyz[1]:.2f}, {best_xyz[2]:.2f})"
        )

    def _on_start_identify(self):
        if not self.store.has_loaded_pools():
            QMessageBox.warning(self, "Warning", "Load a source or a tree first.")
            self.panel.reset_identify_button()
            return
        self.scene.start_identify_mode()

    def _cancel_pick_modes(self):
        """ポリゴン選択/回転中心ピック/所属ピックを畳み、モードボタンを戻す。

        モードボタンの再押下（`LeftPanel.sig_pick_mode_cancel`）・Esc・Close Project の共通部分。
        ポリゴンのボタンは `cancel_polygon_selection` → `_on_selection_cancelled` が戻す。
        pick label・Identifyハイライト・Height Clip Edit には触れない（それはEsc側の仕事）。
        """
        self.scene.cancel_polygon_selection()
        self.scene.cancel_center_pick_mode()
        self.scene.cancel_identify_mode()
        self.panel.reset_center_pick_button()
        self.panel.reset_identify_button()

    def _on_identify_pick(self, screen_pt: list[float]):
        """Identifyモードでのクリック。ボタンを戻して`_identify_at`へ。"""
        self.panel.reset_identify_button()
        self._identify_at(screen_pt)

    def _on_scene_click(self, screen_pt: list[float]):
        """通常時の左クリック（押下〜解放でほぼ動かなかったもの）。Identifyモードと同じ表示。

        何もロードしていなければ黙って無視する（回転のつもりのクリックで警告を出さない）。
        """
        if not self.store.has_loaded_pools():
            return
        self._identify_at(screen_pt)

    def _identify_at(self, screen_pt: list[float]):
        """クリック位置に最も近い可視点の所属を表示する。

        Loadedパネルの該当行を選択（置き換え）し、3Dでハイライトし、カーソル横にラベルを出す。
        点がどのプールにあるかが所属そのものなので、assignmentを引く必要はない。
        探索は`_pick_nearest_visible`。
        可視点が多いと待たされるのでビジーダイアログを出す。閉じるのは`_redraw()`の後
        ——ハイライト色の変更は、そのプールのレイヤーをGPUへ積み直させるので、
        大きいソースを当てたときはそちらも待ち時間のうち。
        クリックした手応えとして、検索の前にカーソル位置へ波紋を出す（最初のフレームは
        `_show_busy`の`processEvents`で描かれる）。
        """
        self.scene.play_click_ripple()
        dlg = self._show_busy("Searching...")
        try:
            hit = self._pick_nearest_visible(screen_pt)
        except ProjectionMismatchError as e:
            dlg.close()
            QMessageBox.critical(self, "Error", str(e))
            return

        if hit is None:
            dlg.close()
            self.scene.hide_pick_label()
            self.panel.set_status("No point near the click")
            return

        best_key, _best_xyz, _d2 = hit
        kind, ident = best_key
        if kind == POOL_SOURCE:
            text = f"source / {source_display_name(self.store.meta.sources[ident].name)}"
            self._highlighted_source_id = ident
            self._highlighted_tree_id = None
        else:
            text = f"tree / {self.store.meta.trees[ident].name}"
            self._highlighted_tree_id = ident
            self._highlighted_source_id = None

        self._identify_active = True
        self.right_panel.set_highlight(self._highlighted_source_id, self._highlighted_tree_id)
        self._redraw()
        dlg.close()
        self.scene.show_pick_label(text)
        self.panel.set_status(text)

    def _on_view_preset(self, name: str):
        """ビュープリセット切替。向きだけを変える（距離は変えない）。

        ポリゴン選択中にカメラが動くと頂点の画面座標と点群の対応が崩れるため、
        いずれかのモード中（ポリゴン選択/中心ピック/所属ピック）は無視する（Escで抜けてから）。
        """
        if self.scene.is_pick_mode_active:
            return
        self.scene.set_view_preset(name)

    def _on_zoom_fit(self):
        """Zoom to Fit。_fit_bboxに合わせてカメラのcenter/distanceを調整する。"""
        if self.scene.is_pick_mode_active:
            return
        self.scene.zoom_to_fit(self._fit_bbox())

    # ──────────────────────────────────────
    # キーボード
    # ──────────────────────────────────────

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._cancel_pick_modes()
            self.scene.hide_pick_label()
            self.panel.cancel_height_edit()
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
            if key == Qt.Key_E:              # Eye（選択中の行の表示/非表示）
                self._on_toggle_selected_visible()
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
        valid = w > 0  # カメラ後方の点を除外（w<=0をW除算すると符号反転して画面内に写るため）
        xy = h[:, :2] / np.where(valid, w, 1.0)[:, None]
        cand = valid & (xy[:, 0] >= bx0) & (xy[:, 0] <= bx1) \
                     & (xy[:, 1] >= by0) & (xy[:, 1] <= by1)
        if cand.any():
            sub = np.zeros(len(idx), dtype=bool)
            sub[cand] = _points_in_polygon(xy[cand], polygon)
            inside[s:s + len(idx)] = sub
    return inside


def _count_selected_outside(selected: dict, visible: dict) -> int:
    """選択点のうち `visible`（プールキー -> 可視行の配列）に含まれない点の数。

    高さクリップの範囲外に残った選択点を数えるのに使う。
    """
    n = 0
    for key, mask in selected.items():
        idx = visible.get(key)
        n_in = 0 if idx is None else int(np.count_nonzero(mask[idx]))
        n += int(np.count_nonzero(mask)) - n_in
    return n


def main():
    # crash_log.install()/install_qt()、QApplicationの生成とスプラッシュはモジュール先頭で済んでいる
    app = QApplication.instance() or startup_splash.create_app()
    startup_splash.show_message("Preparing 3D view…")
    window = MistApp()
    window.show()
    startup_splash.finish(window)
    # ここから先の例外は「起動後」扱い（作業を続けられるダイアログ）
    crash_log.mark_started()
    # GLコンテキストは初回描画までに作られるので、イベントループに入ってから問い合わせる
    QTimer.singleShot(0, lambda: crash_log.log_gl_info(window.scene.canvas))
    # GDI/USER ハンドル数の推移をログへ（破棄漏れで上限に達すると黙って落ちるため）
    gui_res_timer = QTimer(window)
    gui_res_timer.timeout.connect(crash_log.log_gui_resources)
    gui_res_timer.start(crash_log.GUI_RESOURCE_LOG_MS)
    QTimer.singleShot(0, crash_log.log_gui_resources)

    if len(sys.argv) > 1:
        folder = Path(sys.argv[1])
        if folder.is_dir() and ps.looks_like_project(folder):
            window._open_project(folder)
        elif folder.is_dir():
            # UIと同じ規則にする。引数で渡したフォルダが黙ってプロジェクトになる経路を
            # 残すと、New/Openを分けた意味が無い
            QMessageBox.warning(
                window, "Not a project",
                f"{folder} is not a MIST project folder.\n\n"
                "Use New Project to create one."
            )

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()