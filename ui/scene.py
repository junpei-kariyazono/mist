"""
scene.py
========
vispyを使った3D点群ビューア。

操作（通常時）:
    左クリック  : 点の所属（source/tree）を特定（押下〜解放の移動がCLICK_SLOP_PX以内）
    左ドラッグ  : 回転
    右ドラッグ  : パン
    スクロール  : ズーム

操作（ポリゴン選択中）:
    左クリック  : 頂点追加
    右クリック  : 確定
    Esc        : キャンセル

関数一覧：
──────────────────────────────────────
[公開API：点群レイヤー管理（main.pyから呼ばれる）]
PointCloudScene.set_layer       ：　点群レイヤーの内容を登録する（登録のみ。反映はcommit_layers）
PointCloudScene.commit_layers   ：　登録済みレイヤーを静止用/LOD用の2組のMarkersへ反映
                                    （全set_layerの後に1回呼ぶ。同一内容ならアップロードをスキップ）
PointCloudScene.flush_to_screen ：　予約済みのGPUアップロードと1フレーム描画を同期実行
                                    （commit_layersは予約までで画面に出ない）
PointCloudScene.request_update  ：　次のイベントループで1フレーム描き直すよう予約する（非同期。
                                    flush_to_screenと違い同期repaintしない、進行中ダイアログの無い経路用）
PointCloudScene.remove_layer    ：　指定レイヤーを削除
PointCloudScene.clear_all_layers：　全レイヤーを非表示にする（再利用のためインスタンスは保持）
PointCloudScene.discard_all_layers：　全レイヤーを破棄する（Markersと_layer_cacheごと。
                          プロジェクトを閉じるとき）
PointCloudScene._recompute_strides：　`_stride_basis`を基準にstatic_step/lod_stepを決め直す
                          （粘着ストライド）
PointCloudScene._restart_stride_settle_timer / _on_stride_settle：
                          描画が止まって400ms後、ストライドを表示中の実点数まで
                          1回だけ下げ直す整定タイマー（ヒステリシス）

[操作中LOD（保持者集合で外からも保持できる）]
カメラ操作（回転/パン/ズーム/中心移動アニメ）中はINTERACTIVE_BUDGETに間引いたLODバッファを、
静止時はSTATIC_BUDGETに収めた静止用バッファを表示する。両バッファはcommit_layersで事前に
GPUへアップロード済みで、切替は_enter_lod/_exit_lodによるvisibleフラグの反転のみ（即時）。
表示専用の仕組みで、選択・クリップ・エクスポート（TreeStore側）には影響しない。
LODは真偽値1本ではなく**保持者の集合**`_lod_holders`（"camera"/"wheel"/"anim"/"overlay"）
で持つ。全員が離すまでLODを抜けない（例: カメラドラッグ中にホイールも動かした場合、
両方離すまでLOD）。`_lod_active`はその読み取り専用プロパティ（`bool(self._lod_holders)`）。
"overlay"だけは内部（回転/パン/ズーム/アニメ）ではなく`begin_overlay_interaction`/
`end_overlay_interaction`という公開APIから外（`MistApp`、Height Clipの下部バー用）が
握る――下部バーは`canvas.native`の子Qtウィジェットなので、その操作は他の3者と違い
vispyの`mouse_press`等に一度も届かず、このクラス内部だけでは検知できないため。
ストライド（static_step/lod_step）は粘着（sticky）――「今表示している総点数」ではなく
`_stride_basis`（前回ストライドを決めた基準点数）から決まり、予算を割るときだけ上げる
（commit_layers内の`_recompute_strides`）。下げるのは`_restart_stride_settle_timer`/
`_on_stride_settle`（描画が止まってSTRIDE_SETTLE_SEC後、表示中が基準の1/STRIDE_SETTLE_RATIO
以下になっていれば1回だけ組み直す）だけ。目トグルのような一部レイヤーの増減ではストライドが
動かないため、`_layer_cache`の`cached[0] is xyz`短絡と合わせて再アップロードが起きない。

[公開API：高さクリップ プレビュー平面（main.pyから呼ばれる）]
PointCloudScene.set_height_clip_preview ：　表示中の点群のXY範囲に合わせた正方形のZ min/max平面を表示・更新。
                          描画順は HEIGHT_PLANE_ORDER で常に最後に固定する。
                          板は
                          depth_mask=False（板同士が両方半透明に見えるように）、
                          他のvisual（gizmo・ポリゴン線・点レイヤ）は全てupdate_gl_state(
                          depth_mask=True)で明示的に戻す——gloo状態はグローバルで指定しな
                          かったキーは前のvisualの値が残るため、片方だけ入れてはならない。
                          さらに毎フレームのクリア前に _restore_depth_mask が
                          depth_mask=True へ戻す——glClearは書き込みマスクの影響を
                          受けるため、戻さないと深度バッファがクリアされず黒い残像が残る
PointCloudScene.hide_height_clip_preview：　プレビュー平面を非表示

[公開API：高さクリップ 下部オーバーレイバー（main.pyから呼ばれる）]
PointCloudScene.attach_bottom_overlay：　バーをcanvas.nativeの子として中央下へ配置し、
                                    以後ホストのリサイズに追従させる（一度だけ呼ぶ）
PointCloudScene.place_bottom_overlay ：　バーを現在のホストサイズに合わせて置き直す
                                    （バーをshow()した直後にmain.py側から呼ぶ）
PointCloudScene.begin_overlay_interaction：　下部バー操作中、LOD保持者集合に"overlay"を追加する
                                    （バーの操作はvispyのマウスイベントに届かないため、
                                    main.pyが明示的に呼ぶ入口。）
PointCloudScene.end_overlay_interaction  ：　begin_overlay_interactionを解除する（多重呼び出し無害）

[公開API：カメラ操作（main.pyから呼ばれる）]
PointCloudScene.set_view_preset  ：　azimuth/elevationをプリセット値にする（bbox指定時は続けてfit）
PointCloudScene.zoom_to_fit      ：　現在の向きのままbboxに合わせてcenter/distanceを調整
PointCloudScene.set_camera_center：　回転中心（カメラcenter）を設定
PointCloudScene.camera_state     ：　center/distance/azimuth/elevationをJSONにできるdictで返す（作業状態の保存用）
PointCloudScene.set_camera_state ：　camera_stateの結果を適用する（scale_factorはdistanceから再計算）
PointCloudScene.on_camera_settled：　カメラ操作（ドラッグ/ホイール/アニメ/プリセット/Fit）が
                                    落ち着いたときに呼ぶコールバック（引数なし、Noneなら呼ばない）
PointCloudScene.is_pick_mode_active：　ポリゴン選択/中心ピック/所属ピックのいずれかが
                                    モード中か（property。main.pyにprivate属性を触らせないため）
PointCloudScene.screen_projection_matrix：　ワールド→スクリーンの合成同次変換行列(4,4)を取得
PointCloudScene.verify_projection_matrix ：　合成行列とvispyチェーン変換の一致をサンプル検証
                                    （_map_via_chainは検証専用。もう投影のフォールバック経路には使わない）

[公開API：モード切替（main.pyから呼ばれる）]
PointCloudScene.start_center_pick_mode  ：　回転中心ピックモード開始
PointCloudScene.cancel_center_pick_mode ：　回転中心ピックモードをキャンセル
PointCloudScene.start_identify_mode     ：　所属表示ピックモード開始
PointCloudScene.cancel_identify_mode    ：　所属表示ピックモードをキャンセル
PointCloudScene.start_polygon_selection ：　ポリゴン選択モード開始
PointCloudScene.cancel_polygon_selection：　ポリゴン選択をキャンセル

[公開API：ピック所属ラベル（main.pyから呼ばれる）]
PointCloudScene.show_pick_label ：　カーソル位置付近に所属ラベル（source/tree）をQtオーバーレイ表示
PointCloudScene.hide_pick_label ：　所属ラベルを非表示
PointCloudScene.play_click_ripple：　カーソル位置に検索の波紋を一瞬出す（ui/click_ripple.py）

[右下XYZコンパス（ui/axis_compass.py、canvas.native上のQtオーバーレイ）]
PointCloudScene._sync_axis_compass：　毎フレームのdrawでカメラのazimuth/elevationをコンパスへ渡す
                                    （向きが変わったときだけコンパスが描き直す）

[内部メソッド（_prefix、vispy canvas.eventsに接続されたイベントハンドラ）]
PointCloudScene._on_mouse_press       ：　マウス押下イベント（頂点追加/確定/中心ピック/回転開始/
                                        クリックピックの押下位置記録）
PointCloudScene._on_mouse_release     ：　マウス解放イベント（中心マーカー非表示/クリックピック判定）
PointCloudScene._on_mouse_move        ：　マウス移動イベント（ポリゴン線/中心マーカー更新）

[内部メソッド（_prefix、ポリゴン選択状態の管理）]
PointCloudScene._reset_polygon_state：　ポリゴン選択の内部状態をリセット
PointCloudScene._draw_polygon_line  ：　ポリゴン選択中のガイド線を描画
PointCloudScene._clear_polygon_line ：　ポリゴンガイド線を削除

[内部メソッド（_prefix、回転中心ギズモ（点・XYZ軸・円）の表示管理）]
PointCloudScene._update_center_marker：　回転中心ギズモ（点・軸・円）の位置・サイズを更新
PointCloudScene._show_center_marker  ：　回転中心ギズモを表示
PointCloudScene._hide_center_marker  ：　回転中心ギズモを非表示

[_PanRightCamera：vispy TurntableCameraのオーバーライド]
_PanRightCamera.viewbox_mouse_event：　右ドラッグをパン操作として処理
_PanRightCamera._update_pan        ：　azimuth/elevationからパン移動量を計算してcenterを更新
"""

from __future__ import annotations
import time
import numpy as np
from typing import Callable, Optional

from vispy import scene
from vispy.app import use_app, Timer
use_app('pyqt5')

from PyQt5.QtWidgets import QLabel, QWidget
from PyQt5.QtGui import QCursor
from PyQt5.QtCore import Qt, QObject, QEvent

from vispy.scene import SceneCanvas
from vispy.scene.visuals import Markers, Line, Plane
from vispy.visuals.transforms import STTransform

from ui.axis_compass import AxisCompass
from ui.click_ripple import ClickRipple
from ui.camera_fit import VIEW_PRESETS, fit_camera
from core.format_utils import (
    square_xy_extent, overlay_bottom_rect, overlay_corner_rect, SCENE_BG_RGB,
)


SOURCE_COLOR   = [1.0, 1.0, 1.0]
SELECTED_COLOR = [1.0, 0.2, 0.2]
CENTER_MARKER_COLOR = [1.0, 1.0, 0.0]

HEIGHT_PLANE_COLOR_MIN = [0.3, 0.5, 1.0, 0.25]   # Z下限（青系半透明）
HEIGHT_PLANE_COLOR_MAX = [1.0, 0.5, 0.3, 0.25]   # Z上限（オレンジ系半透明）
HEIGHT_PLANE_MARGIN = 1.2                          # XY長辺に対する正方形平面の拡大率

# 点レイヤ(_markers/_lod_markers)は commit_layers のたびに遅延生成されるので、
# 板より後ろに足されることがある。
# order を上げて「板は必ず最後」をデータで固定する。0 は Node の既定値。
HEIGHT_PLANE_ORDER = 10

AXIS_COLORS = {
    'x': [1.0, 0.2, 0.2],
    'y': [0.2, 1.0, 0.2],
    'z': [0.3, 0.5, 1.0],
}
CENTER_GIZMO_RADIUS_RATIO = 0.15  # camera.distance に対する軸長・円半径の比率

# ── 操作中LOD（Level of Detail）の描画バジェット ──
# 「カメラ操作中（回転/パン/ズーム）は間引き表示、静止したら高解像度表示」の2段構え。
# 静止用・操作中用の2組のバッファを commit_layers() で事前にGPUへアップロードしておき、
# 切替は visible フラグの反転のみ（操作開始時のアップロードによる引っかかりがない）。
# step = ceil(総表示点数 / バジェット) を全レイヤー共通ストライドとして適用する。
# 表示専用の仕組みであり、選択・クリップ・エクスポート（TreeStoreを読む）には影響しない。
# 既定値は内蔵GPU（Intel UHD等、専用GPUなし）のPCを基準にしている。
# 強力なGPUで動かす場合は引き上げてよい（表示品質にのみ影響し、結果には影響しない）。
INTERACTIVE_BUDGET = 1_000_000   # カメラ操作中に描画する点数の上限（フレームレート優先）
STATIC_BUDGET = 8_000_000        # 静止時に描画する点数の上限（VRAM保護・アップロード時間の上限）
LOD_WHEEL_LINGER_SEC = 0.3       # ホイールズーム後、LOD表示を維持する時間（秒）

# ── ストライドの粘着化（sticky stride） ──
# ストライドは「表示中の総点数」ではなく「前回ストライドを決めた基準点数」から決まる
# （commit_layers内の_stride_basis）。予算を割るときだけ上げ、下げるのはこの整定タイマーだけ。
# 目トグルのような「一部のプールを
# 描画から外す/戻す」操作ではストライドが動かず、全レイヤーの再アップロードが起きない。
STRIDE_SETTLE_SEC = 0.4          # 描画が止まってからストライドを組み直すまでの待ち
STRIDE_SETTLE_RATIO = 2.0        # 表示中が基準の1/2以下になって初めて組み直す（ヒステリシス）

# 通常時の左クリックピック: 押下〜解放の移動がこれ以内なら回転ドラッグではなくクリックとみなす
CLICK_SLOP_PX = 4.0


class ProjectionMismatchError(RuntimeError):
    """合成投影行列がvispyのチェーン変換とサンプル点で一致しなかった場合に送出する。

    黙ってチェーン経路にフォールバックすることはしない。一度も実行されない経路は
    一度もテストされない経路であり、投影ズレという事故の再発を防ぐ意味が薄れるため。
    呼び出し側でエラー表示のうえ処理を中止すること。
    """


class _OverlayPlacer(QObject):
    """ホストのリサイズに合わせて、子ウィジェットを`rect_fn`の位置へ置き直す
    （下部バー: 右下のXYZコンパス）。

    `_pick_label`と同じく`canvas.native`へQtの子ウィジェットを重ねる方法だが、
    あちらはカーソル位置に置くだけでリサイズ追従が無い。バーやコンパスは位置を固定したいので、
    ホストの`Resize`/`Show`イベントを`eventFilter`で拾って置き直す。
    `rect_fn(host_w, host_h, widget)`は(x, y, w, h)を返す。
    """

    def __init__(self, host: QWidget, widget: QWidget,
                 rect_fn: Callable[[int, int, QWidget], tuple[int, int, int, int]]):
        super().__init__(host)
        self._host = host
        self._widget = widget
        self._rect_fn = rect_fn
        host.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self._host and event.type() in (QEvent.Resize, QEvent.Show):
            self.place()
        return False

    def place(self):
        x, y, w, h = self._rect_fn(self._host.width(), self._host.height(), self._widget)
        self._widget.setGeometry(x, y, w, h)
        self._widget.raise_()


class PointCloudScene:

    def __init__(self, on_polygon_selected: Optional[Callable] = None,
                 on_selection_cancelled: Optional[Callable] = None,
                 on_center_pick: Optional[Callable] = None,
                 on_identify_pick: Optional[Callable] = None,
                 on_click_pick: Optional[Callable] = None,
                 on_camera_settled: Optional[Callable] = None):
        self.on_camera_settled = on_camera_settled
        self.on_polygon_selected = on_polygon_selected
        self.on_selection_cancelled = on_selection_cancelled
        self.on_center_pick = on_center_pick
        self.on_identify_pick = on_identify_pick
        self.on_click_pick = on_click_pick

        self.canvas = SceneCanvas(
            keys=None,
            bgcolor=SCENE_BG_RGB,
            show=False,
        )
        self.view = self.canvas.central_widget.add_view()
        self.view.camera = _PanRightCamera(fov=45, distance=50, elevation=30, azimuth=45)

        # レイヤー管理（2重バッファLOD）:
        #   _markers     = 静止用（STATIC_BUDGET でストライド）
        #   _lod_markers = カメラ操作中用（INTERACTIVE_BUDGET でストライド）
        # set_layer() は _pending への登録のみ。commit_layers() が両バッファを更新する。
        self._markers: dict[str, Markers] = {}
        self._lod_markers: dict[str, Markers] = {}
        self._pending: dict[str, tuple[np.ndarray, list, float]] = {}  # id -> (xyz, rgba, size)
        self._active_layers: set[str] = set()
        # id -> (xyz, rgba, size, static_step, lod_step)。アップロード済み内容の記録
        self._layer_cache: dict[str, tuple[np.ndarray, list, float, int, int]] = {}
        # LODを要求している操作の集合（"camera"/"wheel"/"anim"/"overlay"）。
        # 空でなければLOD表示中（_lod_active）。
        # 保持者が複数重なっても、全員が離すまでLODを抜けない。
        self._lod_holders: set[str] = set()
        self._lod_needed = False    # 総点数がINTERACTIVE_BUDGETを超え、LODバッファを使う状態か
        self._wheel_lod_timer: Optional[Timer] = None
        # ストライドの粘着化: _stride_basisは現在のstatic_step/lod_stepを決めた
        # 総点数。予算を割るとき（total > _stride_basis）だけ上げる。下げるのは
        # _on_stride_settleだけ
        self._stride_basis = 0
        self._static_step = 1
        self._lod_step = 1
        self._settling = False      # 整定処理そのものによるcommit_layers再入を防ぐフラグ
        self._stride_settle_timer: Optional[Timer] = None
        self._height_planes: dict[str, Plane] = {}
        self._polygon_mode = False
        self._polygon_pts: list[list[float]] = []
        self._polygon_line: Optional[Line] = None
        self._center_pick_mode = False
        self._identify_mode = False
        # 通常時の左押下位置（クリックピック判定用）。解放で必ずNoneへ戻す
        self._click_press_pos: Optional[tuple[float, float]] = None

        # 所属表示ピックのラベル: GL シーン内ではなく canvas 上に重ねる Qt オーバーレイ
        # （高DPIでも OS のUIスケールでクッキリした通常サイズの文字になる）。
        self._pick_label = QLabel(self.canvas.native)
        self._pick_label.setStyleSheet(
            "background-color: rgba(20, 20, 20, 220);"
            "color: #ffffff;"
            "border: 1px solid #888;"
            "border-radius: 4px;"
            "padding: 2px 6px;"
            "font-size: 10pt;"
            "font-weight: bold;"
        )
        self._pick_label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._pick_label.setVisible(False)

        # クリック検索の波紋（同じくcanvas上のQtオーバーレイ。play_click_rippleで出す）
        self._click_ripple = ClickRipple(self.canvas.native)

        # 右下のXYZコンパス: 同じくcanvas上のQtオーバーレイ。軸の色は回転中心ギズモと揃える。
        # 向きは毎フレームのdrawで_sync_axis_compassが渡す（回転・プリセット・アニメに1箇所で追従）
        self._axis_compass = AxisCompass(self.canvas.native, AXIS_COLORS)
        self._axis_compass_placer = _OverlayPlacer(
            self.canvas.native, self._axis_compass,
            lambda host_w, host_h, w: overlay_corner_rect(host_w, host_h, w.width()))

        self._center_marker = Markers(parent=self.view.scene)
        self._center_marker.update_gl_state(depth_mask=True)  # 板のdepth_mask=Falseを戻す
        self._center_marker.visible = False

        self._center_axes = Line(parent=self.view.scene, method='gl', width=2, connect='segments')
        self._center_axes.update_gl_state(depth_mask=True)  # 同上
        self._center_axes.visible = False

        self._center_circles = [Line(parent=self.view.scene, method='gl', width=2) for _ in range(3)]
        for c in self._center_circles:
            c.update_gl_state(depth_mask=True)  # 同上
            c.visible = False

        self._center_anim_timer: Optional[Timer] = None
        self._center_anim_start = np.zeros(3)
        self._center_anim_target = np.zeros(3)
        self._center_anim_t0 = 0.0
        self._center_anim_duration = 0.3

        self._dragging = False  # 左/右ボタンでのカメラドラッグ中か（押下と解放の対応を取るため。
                                 # LODの重なりは_lod_holdersが持つ）

        # 板(depth_mask=False)がフレーム最後に描かれるので、glDepthMask(False)が次フレームへ
        # 持ち越される。glClearは書き込みマスクの影響を受けるため、戻さないと深度バッファが
        # クリアされず前フレームの深度が残る（＝黒い残像）。
        # position='first'は
        # SceneCanvas.on_draw（＝_draw_sceneのclear）より前に入るための指定
        self.canvas.events.draw.connect(self._restore_depth_mask, position='first')
        self.canvas.events.draw.connect(self._sync_axis_compass)
        self.canvas.events.mouse_press.connect(self._on_mouse_press)
        self.canvas.events.mouse_release.connect(self._on_mouse_release)
        self.canvas.events.mouse_move.connect(self._on_mouse_move)
        self.canvas.events.mouse_wheel.connect(self._on_mouse_wheel)

    # ──────────────────────────────────────
    # 点群レイヤー管理
    # ──────────────────────────────────────

    def set_layer(self, layer_id: str, xyz: np.ndarray,
                  color: list = None, point_size: float = 2.0):
        """レイヤーの内容を登録する（登録のみ。GPUへの反映は commit_layers() が行う）。"""
        if color is None:
            color = SOURCE_COLOR
        rgba = color + [1.0] if len(color) == 3 else color

        if len(xyz) == 0:
            self._pending.pop(layer_id, None)
            self._active_layers.discard(layer_id)
            self._layer_cache.pop(layer_id, None)
        else:
            self._pending[layer_id] = (xyz, rgba, point_size)
            self._active_layers.add(layer_id)

    def _recompute_strides(self, basis: int):
        """`basis`点を基準に static_step / lod_step を決め直す。"""
        self._stride_basis = basis
        self._static_step = 1 if basis <= STATIC_BUDGET else -(-basis // STATIC_BUDGET)  # ceil
        self._lod_step = 1 if basis <= INTERACTIVE_BUDGET else -(-basis // INTERACTIVE_BUDGET)
        # 総点数がINTERACTIVE_BUDGET以下なら操作中も静止用をそのまま表示できる
        # （LODバッファを作らず、VRAMとアップロード時間を増やさない）
        self._lod_needed = self._lod_step > 1

    def commit_layers(self):
        """登録済みレイヤー（set_layer）を静止用・LOD用の2組のMarkersに反映する。

        ストライドは粘着（sticky）――「今表示している総点数」ではなく「前回ストライドを
        決めた基準点数」（`_stride_basis`）から決まり、**予算を割るときだけ**上げる。
        目で一部のプールを消しても`total`が`_stride_basis`を超えない限り
        ストライドは据え置かれ、残りのレイヤーは`cached[0] is xyz`で短絡して
        アップロードが1件も起きない。下げるのは`_on_stride_settle`（整定タイマー）だけ。

        `edge_width=0` は省略できない。vispy の既定は 1.0 で、頂点シェーダが
        `total_size = size + 4*(edge_width + 1.5*antialias)` としているため、渡さないと
        `size=1.5` でも 5.5px の点が描かれる（1点あたりのフラグメントが約13倍）。
        `face_color` と `edge_color` は同色なので、その縁は元から一度も見えていない。

        内容・ストライドともに前回アップロードと同一のレイヤーは再アップロードしない。
        MistApp._redraw() の最後（全 set_layer 呼び出しの後）に1回呼ぶこと。
        """
        total = sum(len(xyz) for xyz, _, _ in self._pending.values())
        if total > self._stride_basis:
            self._recompute_strides(total)
        static_step, lod_step = self._static_step, self._lod_step

        for layer_id, (xyz, rgba, point_size) in self._pending.items():
            cached = self._layer_cache.get(layer_id)
            if (cached is not None and cached[1] == rgba and cached[2] == point_size
                    and cached[3] == static_step and cached[4] == lod_step
                    and (cached[0] is xyz or np.array_equal(cached[0], xyz))):
                continue  # 内容もストライドも前回と同一 → アップロード不要

            m = self._get_or_create_marker(self._markers, layer_id)
            m.set_data(xyz[::static_step], face_color=rgba, edge_color=rgba,
                       size=point_size, edge_width=0)
            if self._lod_needed:
                lod = self._get_or_create_marker(self._lod_markers, layer_id)
                lod.set_data(xyz[::lod_step], face_color=rgba, edge_color=rgba,
                             size=point_size, edge_width=0)
            self._layer_cache[layer_id] = (xyz, rgba, point_size, static_step, lod_step)

        self._apply_layer_visibility()
        if not self._settling:
            self._restart_stride_settle_timer()

    def _restart_stride_settle_timer(self):
        """整定タイマーを再スタートする（描画のたびに呼ぶ。連打中は一度も発火しない）。"""
        if self._stride_settle_timer is None:
            self._stride_settle_timer = Timer(
                interval=STRIDE_SETTLE_SEC, connect=self._on_stride_settle, iterations=1
            )
        self._stride_settle_timer.stop()
        self._stride_settle_timer.start()

    def _on_stride_settle(self, event=None):
        """描画が止まってSTRIDE_SETTLE_SEC後、ストライドを表示中の実点数まで下げ直す。

        `total * STRIDE_SETTLE_RATIO > _stride_basis`（＝半分未満しか減っていない）なら
        得が小さいので何もしない（ヒステリシス）。`_settling`を立てるのは、
        `_recompute_strides`→`commit_layers`→タイマー再スタート→発火…という
        自己ループを防ぐため。反映は`canvas.update()`（非同期）で、
        400ms後にUIを同期`repaint()`で止めない。
        """
        total = sum(len(xyz) for xyz, _, _ in self._pending.values())
        if total == 0 or total * STRIDE_SETTLE_RATIO > self._stride_basis:
            return
        self._settling = True
        try:
            self._recompute_strides(total)
            self.commit_layers()
        finally:
            self._settling = False
        self.request_update()

    def _get_or_create_marker(self, markers: dict[str, Markers], layer_id: str) -> Markers:
        m = markers.get(layer_id)
        if m is None:
            m = Markers(parent=self.view.scene)
            m.antialias = 0
            m.visible = False
            m.update_gl_state(depth_mask=True)  # 板のdepth_mask=Falseを戻す（静止用・LOD用の両方）
            markers[layer_id] = m
        return m

    @property
    def _lod_active(self) -> bool:
        """LOD表示中か（_lod_holdersが空でないか）。既存の読み手のための読み取り専用プロパティ。"""
        return bool(self._lod_holders)

    def _apply_layer_visibility(self):
        """レイヤー可視状態を決める唯一の場所。

        アクティブなレイヤーについて、操作中（_lod_active）かつLODが必要な
        状態ならLODバッファを、それ以外は静止用バッファを表示する。
        """
        show_lod = self._lod_active and self._lod_needed
        for layer_id, m in self._markers.items():
            m.visible = (layer_id in self._active_layers) and not show_lod
        for layer_id, m in self._lod_markers.items():
            m.visible = (layer_id in self._active_layers) and show_lod

    def _enter_lod(self, holder: str):
        """`holder`がLOD（間引き表示）を要求する。最初の1人のときだけ切り替える。
        """
        was_active = bool(self._lod_holders)
        self._lod_holders.add(holder)
        if not was_active and self._lod_needed:
            self._apply_layer_visibility()

    def _exit_lod(self, holder: str):
        """`holder`がLODを手放す。全員が手放したときだけ静止用へ戻す。
        多重呼び出しは無害（集合のdiscard）。"""
        self._lod_holders.discard(holder)
        if not self._lod_holders and self._lod_needed:
            self._apply_layer_visibility()
        if not self._lod_holders and holder != "overlay":
            self._notify_camera_settled()

    def _notify_camera_settled(self):
        if self.on_camera_settled is not None:
            self.on_camera_settled()

    def begin_overlay_interaction(self):
        """キャンバス上のQtオーバーレイ（下部バー等）の操作中、LOD表示を保持する。

        オーバーレイの子ウィジェットはマウスイベントを消費するので、vispyの
        mouse_pressには届かず、_on_mouse_press経由のLOD（"camera"/"wheel"/"anim"）には
        入れない。連続操作を始める側
        （HeightClipBar）から明示的に呼ぶこと。end_overlay_interactionと必ず対で呼ぶ。
        """
        self._enter_lod("overlay")

    def end_overlay_interaction(self):
        """begin_overlay_interactionを解除する。多重呼び出しは無害（集合のdiscard）。"""
        self._exit_lod("overlay")

    def request_update(self):
        """次のイベントループで1フレーム描き直すよう予約する（非同期）。

        `flush_to_screen()`と違い同期repaintしない。`commit_layers()`が予約したGPU
        アップロードも、そのpaintGLの中で流れる。進行中ダイアログを閉じる前に
        描き終える必要がある経路だけが`flush_to_screen()`を使うこと。
        """
        self.canvas.update()

    def flush_to_screen(self):
        """予約済みのGPUアップロードと1フレーム分の描画を、その場で同期的に終わらせる。

        `commit_layers()` は Markers に内容を渡すところまでで、実際の `glBufferData` は
        走っていない ―― vispy の `gloo` はバッファ更新を GLIR キューに積むだけで
        （`vispy/gloo/buffer.py: Buffer.set_data` は "deferred operation"）、
        キューが流れるのは draw イベントの末尾
        （`vispy/app/canvas.py`: `events.draw.connect(context.flush_commands, position='last')`）
        だからである。その draw は `QOpenGLWidget.paintGL` から来るので、
        Qt がイベントループに戻るまで**1 点も GPU に届かない**。

        進行中ダイアログを閉じる前に画面を更新し終えたい経路
        （ロード直後など）のために、
        `repaint()` で `paintGL` を同期実行してキューを流し切る。
        `canvas.update()` では予約されるだけで足りない。

        `canvas.native` を触るのはこのクラスの責務なので、main.py からは
        このメソッド越しに呼ぶこと（世界観は他の公開APIと同じ）。
        """
        self.canvas.native.repaint()

    def _restore_depth_mask(self, event=None):
        """各フレームのクリアより前に深度マスクを True へ戻す。

        高さクリップのプレビュー平面は `depth_mask=False`（板同士が両方半透明に見えるように）
        かつ `order=HEIGHT_PLANE_ORDER` で
        **フレームの最後**に描かれる。gloo の GL 状態はグローバルなので、
        `glDepthMask(False)` がそのまま次のフレームへ持ち越される。

        OpenGL の `glClear` は**書き込みマスクの影響を受ける**ので、深度マスクが False の
        ままだと `SceneCanvas._draw_scene()` の `clear(depth=True)` が**深度バッファを
        クリアしない**。結果、前フレームまでの深度が残り続け、奥に来た点が深度テストで
        捨てられて背景色（#1a1a1a）のシルエット＝黒い残像になる。

        他の visual 側の `update_gl_state(depth_mask=True)`（`_center_marker` / `_center_axes`
        / `_center_circles` / `_get_or_create_marker` / `_polygon_line`）は**クリアより後**に
        走るので、ここを代替できない。

        `gloo.set_state()` ではなく `canvas.context.set_state()` を使うのは、
        「今カレントなキャンバス」の判定に依存させないため。
        """
        self.canvas.context.set_state(depth_mask=True)

    def _sync_axis_compass(self, event=None):
        """右下のXYZコンパスをカメラの向きに合わせる（毎フレーム。向きが変わった時だけ描き直す）。"""
        self._axis_compass.set_orientation(self.view.camera.azimuth, self.view.camera.elevation)

    def remove_layer(self, layer_id: str):
        self._active_layers.discard(layer_id)
        self._pending.pop(layer_id, None)
        self._layer_cache.pop(layer_id, None)
        for markers in (self._markers, self._lod_markers):
            if layer_id in markers:
                markers[layer_id].visible = False
                del markers[layer_id]

    def clear_all_layers(self):
        if self._stride_settle_timer is not None:
            self._stride_settle_timer.stop()
        self._active_layers.clear()
        self._pending.clear()
        for markers in (self._markers, self._lod_markers):
            for m in markers.values():
                m.visible = False

    def discard_all_layers(self):
        """全レイヤーを完全に破棄する
        （プロジェクトを閉じるとき）。

        `clear_all_layers()` は「同じプロジェクトの中で描き直す」ための非表示化で、
        Markersインスタンスと `_layer_cache`（＝アップロード済みxyzへの参照）を
        再利用のために持ち続ける。プロジェクトを閉じるときにこれが残ると、
        `TreeStore` を捨てても点群の配列がシーン側から参照されたままになり、
        メモリが返らない。閉じる経路だけがこちらを呼ぶ。

        `remove_layer` と違い、シーングラフからも外す（`parent = None`）。
        """
        if self._stride_settle_timer is not None:
            self._stride_settle_timer.stop()
        self._active_layers.clear()
        self._pending.clear()
        self._layer_cache.clear()
        for markers in (self._markers, self._lod_markers):
            for m in markers.values():
                m.visible = False
                m.parent = None
            markers.clear()
        self._lod_needed = False
        self._stride_basis = 0
        self._static_step = 1
        self._lod_step = 1

    # ──────────────────────────────────────
    # 高さクリップ プレビュー平面
    # ──────────────────────────────────────

    def set_height_clip_preview(self, z_min: float, z_max: float,
                                 xy_bounds: tuple[float, float, float, float]):
        """xy_bounds=(x_min,x_max,y_min,y_max) を包む正方形のZ min/max平面を表示・更新する。

        平面は「1×1の単位Plane＋STTransformのscale」で作る。スライダーのドラッグ中は
        1ティックごとにここへ来るので、Planeの作り直し（＝頂点バッファの再生成）を
        避けるためである。**STTransform自体も作り直さない**——`Node.transform`への代入は
        旧transformの変更通知の切断・新transformの接続・transform systemの張り替えを伴うため、
        既存のSTTransformの`scale`/`translate`属性を直接書き換える（`side`はEdit中不変なので
        実質`translate`だけが毎ティック動く）。
        """
        cx, cy, side = square_xy_extent(xy_bounds, HEIGHT_PLANE_MARGIN)

        for key, z, color in (('min', z_min, HEIGHT_PLANE_COLOR_MIN),
                               ('max', z_max, HEIGHT_PLANE_COLOR_MAX)):
            plane = self._height_planes.get(key)
            if plane is None:
                plane = Plane(width=1.0, height=1.0, direction='+z', color=color)
                plane.set_gl_state('translucent', depth_test=True, cull_face=False, depth_mask=False)
                plane.order = HEIGHT_PLANE_ORDER   # ← parent より前
                plane.parent = self.view.scene
                plane.transform = STTransform(scale=(side, side, 1.0), translate=(cx, cy, z))
                self._height_planes[key] = plane
                continue

            tr = plane.transform
            if tr.scale[0] != side:  # xy_boundsはEdit中不変なので通常ここは通らない
                tr.scale = (side, side, 1.0)
            tr.translate = (cx, cy, z)  # 毎ティック動くのはここだけ

    def hide_height_clip_preview(self):
        for plane in self._height_planes.values():
            plane.parent = None
        self._height_planes.clear()

    # ──────────────────────────────────────
    # 高さクリップ 下部オーバーレイバー
    # ──────────────────────────────────────

    def attach_bottom_overlay(self, widget: QWidget, margin: int = 16):
        """バーを`canvas.native`の子にし、以後リサイズに追従して中央下へ置き直す。

        参照は`_OverlayPlacer`のQObjectをインスタンスへ保持する
        （手放すとeventFilterが外れて追従しなくなる）。main.pyから一度だけ呼ぶこと。
        """
        widget.setParent(self.canvas.native)
        self._bottom_overlay_placer = _OverlayPlacer(
            self.canvas.native, widget,
            lambda host_w, host_h, w: overlay_bottom_rect(
                host_w, host_h, w.sizeHint().height(), margin))

    def place_bottom_overlay(self):
        """バーを現在のホストサイズに合わせて置き直す（バーをshow()した直後に呼ぶ）。"""
        self._bottom_overlay_placer.place()

    # ──────────────────────────────────────
    # カメラ
    # ──────────────────────────────────────

    def set_view_preset(self, name: str, bbox: Optional[tuple[np.ndarray, np.ndarray]] = None):
        """azimuth/elevationをプリセット値にする。bboxを渡すと続けてfitする。"""
        azimuth, elevation = VIEW_PRESETS[name]
        self.view.camera.azimuth = azimuth
        self.view.camera.elevation = elevation
        if bbox is not None:
            self._fit(bbox)
        else:
            self._touch_camera_accessories()

    def zoom_to_fit(self, bbox: Optional[tuple[np.ndarray, np.ndarray]]):
        """現在の向き（azimuth/elevation）のまま bbox に合わせて center/distance を調整する。"""
        self._fit(bbox)

    def _fit(self, bbox: Optional[tuple[np.ndarray, np.ndarray]]):
        cam = self.view.camera
        w, h = cam._viewbox.size if cam._viewbox is not None else (0, 0)
        aspect = (w / h) if (w > 0 and h > 0) else 1.0
        result = fit_camera(bbox, cam.azimuth, cam.elevation, cam.fov, aspect)
        if result is None:
            return
        center, distance = result
        self._apply_camera(center, distance if distance is not None else cam.distance)

    def _apply_camera(self, center: np.ndarray, distance: float):
        """set_view_preset / zoom_to_fit 共通の後処理。"""
        self.view.camera.center = tuple(float(v) for v in center)
        self.view.camera.distance = float(distance)
        t = np.tan(np.radians(self.view.camera.fov) / 2.0)
        self.view.camera.scale_factor = 2.0 * float(distance) * t
        self._touch_camera_accessories()

    def _touch_camera_accessories(self):
        """カメラが動いた後に追従させるもの: ピックラベル（canvas固定で位置がズレる）と
        回転中心ギズモ（半径がdistance比例）。"""
        self.hide_pick_label()
        if self._center_marker.visible:
            self._update_center_marker()
        self._notify_camera_settled()

    def camera_state(self) -> dict:
        """カメラの状態（作業状態の保存用）。fov と scale_factor は持たない（fovは固定、
        scale_factorはdistanceから決まる、`_apply_camera`）。"""
        cam = self.view.camera
        return {
            "center": [float(v) for v in cam.center],
            "distance": float(cam.distance),
            "azimuth": float(cam.azimuth),
            "elevation": float(cam.elevation),
        }

    def set_camera_state(self, state: dict):
        """`camera_state` の結果を適用する。"""
        self.view.camera.azimuth = float(state["azimuth"])
        self.view.camera.elevation = float(state["elevation"])
        self._apply_camera(np.asarray(state["center"], dtype=float), float(state["distance"]))

    def set_camera_center(self, xyz: np.ndarray):
        target = np.array([float(xyz[0]), float(xyz[1]), float(xyz[2])])
        start = np.array(self.view.camera.center, dtype=float)
        if np.allclose(start, target):
            return

        self._center_anim_start = start
        self._center_anim_target = target
        self._center_anim_t0 = time.perf_counter()

        if self._center_anim_timer is None:
            self._center_anim_timer = Timer(
                interval=1 / 60, connect=self._on_center_anim_tick, iterations=-1
            )
        self._enter_lod("anim")  # アニメーション中（毎フレーム再描画）はLOD表示
        self._center_anim_timer.start()

    def _on_center_anim_tick(self, event=None):
        t = (time.perf_counter() - self._center_anim_t0) / self._center_anim_duration
        if t >= 1.0:
            self.view.camera.center = tuple(self._center_anim_target)
            self._center_anim_timer.stop()
            self._exit_lod("anim")
            return

        ease = t * t * (3.0 - 2.0 * t)
        pos = self._center_anim_start + (self._center_anim_target - self._center_anim_start) * ease
        self.view.camera.center = tuple(pos)

    @property
    def is_pick_mode_active(self) -> bool:
        """ポリゴン選択/回転中心ピック/所属ピックのいずれかがモード中か。

        main.pyから_polygon_modeなどのprivate属性を直接触らせないための公開プロパティ。
        """
        return self._polygon_mode or self._center_pick_mode or self._identify_mode

    # ──────────────────────────────────────
    # 回転中心ピック
    # ──────────────────────────────────────

    def start_center_pick_mode(self):
        if self._polygon_mode or self._identify_mode:
            return
        self._center_pick_mode = True
        self.view.camera.interactive = False
        print("[SCENE] 回転中心ピックモード ON（点をクリック / Escでキャンセル）")

    def cancel_center_pick_mode(self):
        if not self._center_pick_mode:
            return
        self._center_pick_mode = False
        self.view.camera.interactive = not (self._polygon_mode or self._identify_mode)
        print("[SCENE] 回転中心ピックモード キャンセル")

    # ──────────────────────────────────────
    # 所属表示ピック（source / tree）
    # ──────────────────────────────────────

    def start_identify_mode(self):
        if self._polygon_mode or self._center_pick_mode:
            return
        self._identify_mode = True
        self.view.camera.interactive = False
        self.hide_pick_label()
        print("[SCENE] 所属表示ピックモード ON（点をクリック / Escでキャンセル）")

    def cancel_identify_mode(self):
        if not self._identify_mode:
            return
        self._identify_mode = False
        self.view.camera.interactive = not (self._polygon_mode or self._center_pick_mode)
        print("[SCENE] 所属表示ピックモード キャンセル")

    def show_pick_label(self, text: str):
        """現在のカーソル位置付近に所属ラベル（source/tree）を表示する。"""
        self._pick_label.setText(text)
        self._pick_label.adjustSize()
        # カーソルの canvas ローカル座標（mapFromGlobal経由で高DPIでもズレない）
        pos = self.canvas.native.mapFromGlobal(QCursor.pos())
        self._pick_label.move(pos.x() + 12, pos.y() + 12)
        self._pick_label.setVisible(True)
        self._pick_label.raise_()

    def hide_pick_label(self):
        self._pick_label.setVisible(False)

    def play_click_ripple(self):
        """現在のカーソル位置に検索の波紋を一瞬出す（`show_pick_label`と同じく
        mapFromGlobal経由なので高DPIでもズレない）。"""
        self._click_ripple.play(self.canvas.native.mapFromGlobal(QCursor.pos()))

    # ──────────────────────────────────────
    # ポリゴン選択
    # ──────────────────────────────────────

    def start_polygon_selection(self):
        if self._center_pick_mode or self._identify_mode:
            return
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
        self.view.camera.interactive = not (self._center_pick_mode or self._identify_mode)

    def _on_mouse_press(self, event):
        if self._center_pick_mode:
            if event.button == 1:
                screen_pt = list(event.pos)
                self.cancel_center_pick_mode()
                if self.on_center_pick:
                    self.on_center_pick(screen_pt)
            return

        if self._identify_mode:
            if event.button == 1:
                screen_pt = list(event.pos)
                self.cancel_identify_mode()
                if self.on_identify_pick:
                    self.on_identify_pick(screen_pt)
            return

        if self._polygon_mode:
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
                    self.on_polygon_selected(screen_pts)
            return

        # 回転・パン開始時は所属ラベルを消す（画面固定なので回転で位置がズレるため）
        self.hide_pick_label()

        # クリックピック: 左押下の位置を覚え、解放時に動いていなければクリックとみなす
        self._click_press_pos = (
            (float(event.pos[0]), float(event.pos[1])) if event.button == 1 else None
        )

        # カメラ操作（回転=左 / パン=右）の開始: LOD（間引き）表示に切り替える
        if event.button in (1, 2):
            self._dragging = True
            self._enter_lod("camera")

        # 回転操作の開始時のみ回転中心マーカーを表示（パン中はカクカクするため非表示）
        if event.button == 1:
            # modalダイアログ(_show_busy)等でreleaseが取りこぼされると、vispyのドラッグ開始座標
            # press_event が前回の押下のまま残り、回転のp1が誤って elevation が±90°(Z軸)に張り付く。
            # 新しい左押下で必ず作り直させる（直後に base.py:184 が現在の押下で再設定する）。
            data = getattr(getattr(self.canvas, "_backend", None), "_vispy_mouse_data", None)
            if data is not None:
                data["press_event"] = None
            self._show_center_marker()

    def _on_mouse_release(self, event):
        press_pos = self._click_press_pos
        self._click_press_pos = None
        if self._polygon_mode or self._center_pick_mode:
            return
        self._hide_center_marker()
        # カメラ操作終了: 静止用（高解像度）表示に戻す（visibleフラグの反転のみなので即時）
        if self._dragging:
            self._dragging = False
            self._exit_lod("camera")

        # クリックピック: 左を押してから離すまでほぼ動いていなければ（=回転していなければ）。
        # LOD復帰の後に呼ぶので、ピック中の表示は静止用。ダブルクリックの2回目の解放は
        # 押下記録が無い（Qtは2回目の押下をdblclickとして送る）ので二重には走らない。
        if (event.button == 1 and press_pos is not None
                and not self.is_pick_mode_active and self.on_click_pick):
            dx = float(event.pos[0]) - press_pos[0]
            dy = float(event.pos[1]) - press_pos[1]
            if dx * dx + dy * dy <= CLICK_SLOP_PX ** 2:
                self.on_click_pick(list(event.pos))

    def _on_mouse_wheel(self, event):
        """ホイールズーム中はLOD表示にし、操作が止まってから少し待って高解像度に戻す。

        canvasレベルの購読はカメラ自身のズーム処理（viewbox経由）とは独立しており、
        イベントを消費しない（ズーム動作には影響しない）。
        """
        if self._polygon_mode or self._center_pick_mode or self._identify_mode:
            return
        self._enter_lod("wheel")
        if self._wheel_lod_timer is None:
            self._wheel_lod_timer = Timer(
                interval=LOD_WHEEL_LINGER_SEC, connect=self._on_wheel_lod_timeout, iterations=1
            )
        # stop()→start() でワンショットを再スタート（startはiter_countをリセットする）
        self._wheel_lod_timer.stop()
        self._wheel_lod_timer.start()

    def _on_wheel_lod_timeout(self, event=None):
        self._exit_lod("wheel")

    def _on_mouse_move(self, event):
        if self._polygon_mode and len(self._polygon_pts) > 0:
            self._draw_polygon_line(self._polygon_pts + [list(event.pos)])
        elif self._center_marker.visible:
            self._update_center_marker()

    # ──────────────────────────────────────
    # 回転中心ギズモ（点・XYZ軸・円）
    # ──────────────────────────────────────

    def _update_center_marker(self):
        center = np.array(self.view.camera.center, dtype=np.float64)
        radius = max(float(self.view.camera.distance or 1.0) * CENTER_GIZMO_RADIUS_RATIO, 1e-6)

        self._center_marker.set_data(
            center[np.newaxis, :], face_color=CENTER_MARKER_COLOR + [1.0],
            edge_color=[0.0, 0.0, 0.0, 1.0], size=10,
        )

        # XYZ軸線（center ± radius、connect='segments'で3本まとめて描画）
        axes_pos = np.array([
            center + [-radius, 0.0, 0.0], center + [radius, 0.0, 0.0],
            center + [0.0, -radius, 0.0], center + [0.0, radius, 0.0],
            center + [0.0, 0.0, -radius], center + [0.0, 0.0, radius],
        ])
        axes_colors = np.repeat(
            [AXIS_COLORS['x'] + [1.0], AXIS_COLORS['y'] + [1.0], AXIS_COLORS['z'] + [1.0]],
            2, axis=0,
        )
        self._center_axes.set_data(pos=axes_pos, color=axes_colors, connect='segments')

        # 各軸に垂直な平面上の円（円の色は対応する軸と同色）
        theta = np.linspace(0, 2 * np.pi, 64, endpoint=True)
        cos_t, sin_t = np.cos(theta)[:, np.newaxis], np.sin(theta)[:, np.newaxis]
        circle_planes = {
            'x': (np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])),  # YZ平面
            'y': (np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 1.0])),  # XZ平面
            'z': (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])),  # XY平面
        }
        for line, axis in zip(self._center_circles, ('x', 'y', 'z')):
            u, v = circle_planes[axis]
            pts = center + radius * (cos_t * u + sin_t * v)
            line.set_data(pos=pts, color=AXIS_COLORS[axis] + [1.0], connect='strip')

    def _show_center_marker(self):
        self._update_center_marker()
        self._center_marker.visible = True
        self._center_axes.visible = True
        for c in self._center_circles:
            c.visible = True

    def _hide_center_marker(self):
        self._center_marker.visible = False
        self._center_axes.visible = False
        for c in self._center_circles:
            c.visible = False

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
        self._polygon_line.update_gl_state(depth_mask=True)  # 板のdepth_mask=Falseを戻す

    def _clear_polygon_line(self):
        if self._polygon_line is not None:
            self._polygon_line.visible = False
            self._polygon_line.parent = None
            self._polygon_line = None

    # ──────────────────────────────────────
    # ワールド→スクリーン変換
    # ──────────────────────────────────────

    # 行列とチェーン変換の許容誤差（px）とサンプル点数（verify_projection_matrix用）
    _PROJ_VERIFY_ATOL_PX = 0.25
    _PROJ_VERIFY_SAMPLES = 1024

    def screen_projection_matrix(self) -> np.ndarray:
        """
        scene座標系 → canvas座標系 の合成同次変換行列 (4,4) を返す。

        行ベクトル規約: 同次座標 (N,4) に対して tr.map(pts_h) == pts_h @ M。
        scene→canvasのチェーン（カメラのview/projection + viewboxのSTTransform）は
        すべて同次座標で線形なので、単位行列の4行（同次基底）をmapすれば
        合成行列そのものが厳密に得られる。ChainTransform.mapのように
        変換リンクごとに (N,4) 中間配列を生成せず、単一のmatmulで投影できる。

        チェーンに非線形な変換が混ざった場合は行列では表現できないため、
        使用前に verify_projection_matrix でサンプル検証すること。
        """
        tr = self.view.scene.node_transform(self.canvas.scene)
        return np.asarray(tr.map(np.eye(4)), dtype=np.float64)

    def _map_via_chain(self, world_pts: np.ndarray) -> np.ndarray:
        """ワールド座標 (N,3) → 同次canvas座標 (N,4)。vispyのチェーン変換をそのまま使う
        リファレンス経路（行列経路の検証専用）。"""
        tr = self.view.scene.node_transform(self.canvas.scene)
        N = len(world_pts)
        ones = np.ones((N, 1), dtype=np.float64)
        pts_h = np.hstack([world_pts.astype(np.float64), ones])  # (N,4)
        return tr.map(pts_h)

    def verify_projection_matrix(self, M: np.ndarray, world_pts: np.ndarray) -> bool:
        """行列経路とチェーン経路の投影結果がサンプル点で一致するか検証する。

        一致すれば行列（単一matmul）で全点を安全に投影できる。不一致は
        チェーンに非線形変換が混ざったことを意味する。その場合もチェーン経路へは
        切り替えず、呼び出し側でエラー表示のうえ処理を中止すること（ProjectionMismatchError）。
        """
        sample = np.asarray(world_pts, dtype=np.float64)[: self._PROJ_VERIFY_SAMPLES]
        if len(sample) == 0:
            return True
        by_mat = sample @ M[:3, :] + M[3, :]
        by_chain = self._map_via_chain(sample)
        w_mat, w_chain = by_mat[:, 3], by_chain[:, 3]
        if not np.array_equal(w_mat > 0, w_chain > 0):
            return False
        valid = w_mat > 0
        if not valid.any():
            return True
        xy_mat = by_mat[valid, :2] / w_mat[valid, None]
        xy_chain = by_chain[valid, :2] / w_chain[valid, None]
        return bool(np.allclose(xy_mat, xy_chain, atol=self._PROJ_VERIFY_ATOL_PX))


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