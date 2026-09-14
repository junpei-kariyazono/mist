"""
right_panel.py
===============
右サイドパネル（設計書 §11.1 の2グループ構成。「プロジェクト」「ロード済み」とも
共通ヘッダー＋Source/Treeの2フォルダ構造で、内側にQSplitterは無い）。

┌─ ▾ プロジェクト ── [Advance] ─┐ project.json のキャッシュだけで描画する（§11.2）。
│      Name           Prog.   │   共通の列ヘッダー1本（スクロールしても上端に固定）。
│ ─────────────────────────── │   未ロードでも未分類%が出る（個体の点数はAdvanceで見る、
│ ■ ▾ Source              57  │   docs/advance_table_plan.md §4.1、docs/project_panel_
│      ● src_001    12.3%     │   folder_plan.md）。操作はロード/アンロード・リネーム
│      ○ src_002     Done     │   （個体行のみ、右クリックの「名前を変更」からも可）。
│ ■ ▾ Tree               248  │   Source/Treeは1つのQScrollAreaに縦に並ぶフォルダで、
│      ● tree_001             │   フォルダ見出しをクリックすると中身だけ折り畳める
│      ○ tree_002             │   （グループ見出しの折り畳みとは別物、§4.5）。
├─ ▾ ロード済み ── [Advance] ─┤   いまメモリにあるプールだけを表示する
│ 🔒 👁 ■  Name        Prog.  │   （docs/loaded_panel_folder_plan.md）。共通ヘッダー1本
│ ──────────────────────────  │   （eyeはSource/Treeをまとめて表示/非表示、§4.7）。
│ ■ ▾ Source               3  │   Source/Treeの2フォルダに分かれ、行ごとの
│      🔒 👁 ■ src_001 12.3%  │   eye/lock/色/リネーム/ハイライトはここに集約する。
│ ■ ▾ Tree                 12 │   Sourceが未分類プール、Treeが個体プールに対応する。
│      🔒 👁 ■ tree_001       │   行の右クリックでもアンロードできる
│      🔒 👁 ■ tree_002       │   （隣接ロードも同じメニューから）。
│  [すべてアンロード]        │
└───────────────────────────┘   見出しの`Advance`はいまロードされているプールの実測値
                                 （点数・bboxの寸法と中心）を一覧するテーブルを開く
                                 （docs/loaded_advance_table_plan.md）。

2グループはQSplitter(縦)。両グループとも内側は素のQVBoxLayout（QSplitterではない）―
「プロジェクト」はdocs/project_panel_folder_plan.md §4.3、「ロード済み」は
docs/loaded_panel_folder_plan.md §4.3で内側QSplitterを廃止した。各グループの見出し
（`▾`/`▸`）はクリックで折り畳み・展開できる（docs/panel_collapse_plan.md）。折り畳み状態は
アプリ再起動で保存されない。両方を折り畳んだ場合は見出し2本が上端に固定され、残りの空白は
下に集まる（`_setup_ui`末尾の`addStretch()`が担う。QSplitterは子のmaximumHeightを自身の
実効maximumHeightにも伝播するため、`outer`自体が見出し2本ぶんまで縮み、吸収先が無いと
Qtのボックスレイアウトが中央に配置してしまう、docs/panel_collapse_plan.md §10）。

点群のLAS出力ボタンは ui/left_panel.py の LeftPanel（Import LASの下）にある。

関数一覧：
──────────────────────────────────────
[内部処理：UI構築（RightPanel内部）]
RightPanel._setup_ui               ：　パネル全体のレイアウト構築（2グループ×QSplitter）
RightPanel._make_project_group     ：　「プロジェクト」グループの作成（見出し＋_make_project_body）
RightPanel._make_project_body      ：　共通の列ヘッダー1本＋Source/Treeの2フォルダを1つの
                                      QScrollAreaに縦に並べる（内側QSplitterは廃止、
                                      docs/project_panel_folder_plan.md §4.3）
RightPanel._make_project_column_header：　Source/Tree共通の列ヘッダー（Name/Prog.、
                                      スクロール領域の外・上端に固定。左右マージンは
                                      共通ヘルパー`_column_header_margins`で算出、§4.4）
RightPanel._toggle_source_folder   ：　Sourceフォルダの折り畳み/展開（§4.5）
RightPanel._toggle_tree_folder     ：　Treeフォルダの折り畳み/展開（§4.5）
RightPanel._set_folder_expanded    ：　フォルダの中身の表示切替（staticmethod。
                                      親が素のQVBoxLayoutなのでmaximumHeight固定は不要
                                      ―_set_group_expandedとは別物、§4.5）
RightPanel._make_loaded_group      ：　「ロード済み」グループ（Source/Tree、下部の全アンロードボタン含む）の作成
RightPanel._make_loaded_body       ：　共通の列ヘッダー1本＋Source/Treeの2フォルダを1つの
                                      QScrollAreaに縦に並べる（内側QSplitterは廃止、
                                      docs/loaded_panel_folder_plan.md §4.3）
RightPanel._make_loaded_column_header：　Source/Tree共通の列ヘッダー（lock枠/eye/色枠/Name/Prog.、
                                      eyeは全表示トグル1つだけ、§4.4・§4.7）
RightPanel._update_loaded_header_labels：　ロード済み共通ヘッダーのソート矢印表示を更新（§4.5）
RightPanel._on_loaded_name_header_clicked：　ロード済み共通ヘッダーのNameクリック（ソート、§4.5）
RightPanel._on_loaded_metric_header_clicked：　ロード済み共通ヘッダーのProg.クリック（ソート、§4.5）
RightPanel._resort_loaded_rows     ：　ヘッダークリックでSource/Tree両フォルダを並べ替え直す（§4.5）
RightPanel._toggle_loaded_source_folder：　ロード済みSourceフォルダの折り畳み/展開（§4.9）
RightPanel._toggle_loaded_tree_folder  ：　ロード済みTreeフォルダの折り畳み/展開（§4.9）
RightPanel._on_loaded_row_context_menu ：　ロード済みパネルの行の右クリックメニュー（アンロード/隣接ロード）
RightPanel._update_loaded_buttons_enabled：　ロード済みが0件なら「すべてアンロード」と見出しの
                                      「Advance」をまとめて無効化（docs/loaded_advance_table_plan.md §4.2）
RightPanel._toggle_project_group    ：　「プロジェクト」グループの展開/折り畳み
RightPanel._toggle_loaded_group     ：　「ロード済み」グループの展開/折り畳み
RightPanel._set_group_expanded      ：　グループ本体の表示切替と外側QSplitterの配分復元
                                      （両方折り畳み時の上端固定は_setup_ui末尾の
                                      addStretch()が担う、docs/panel_collapse_plan.md §10）
RightPanel._scroll_row_to_top       ：　指定した行がロード済みパネルの上端に来るまでスクロール
                                      （畳んだフォルダは自動で開く。Identify用、
                                      docs/identify_scroll_plan.md、docs/loaded_panel_folder_plan.md §4.8）

[モジュール関数]
_column_header_margins             ：　列ヘッダーの左右マージンを行側のマージン・インデント・
                                      スクロールバー幅から算出する共通ヘルパー
                                      （プロジェクト/ロード済み両方の列ヘッダーが使う、
                                      docs/loaded_panel_folder_plan.md §4.4）
_section_label                     ：　セクション見出し用ウィジェット。「ロード済み」パネルの
                                      フォルダ化で本体からの呼び出しは無くなったが、
                                      ui/adjacent_load_dialog.py・ui/export_dialog.py が
                                      引き続きここから import している（削除不可）

[シグナル]
sig_source_visibility   ：　（ロード済み）ソースの表示/非表示切り替え (source_id, visible)
sig_source_color_changed：　（ロード済み）ソースの色見本クリックで色を変更 (source_id, color)
sig_source_lock_changed ：　（ロード済み）ソースのロック状態切り替え (source_id, locked)
sig_source_highlighted  ：　（ロード済み）ソースのハイライト対象 (source_id | None)
sig_tree_visibility     ：　（ロード済み）個体の表示/非表示切り替え (tree_id, visible)
sig_tree_color_changed  ：　（ロード済み）個体の色見本クリックで色を変更 (tree_id, color)
sig_tree_lock_changed   ：　（ロード済み）個体のロック状態切り替え (tree_id, locked)
sig_tree_renamed        ：　個体のリネーム確定 (tree_id, new_name)。プロジェクト/ロード済み両方の行から発火しうる
                          （ダブルクリックまたは右クリックメニューの「名前を変更」から、docs/rename_tree_plan.md §3.1）
sig_tree_unassign_requested：　個体を未分類に戻す要求 (tree_id)。個体行の右クリックメニュー「未分類に戻す」から
                          （プロジェクト/ロード済み両方の行から発火しうる、docs/unassign_tree_plan.md §4.2）
sig_tree_highlighted    ：　（ロード済み）個体のハイライト対象 (tree_id | None)
sig_all_visible         ：　（ロード済み）共通ヘッダーのeyeで全ソース・全個体をまとめて表示/非表示
                          （旧sig_source_all_visible/sig_tree_all_visibleを統合、
                          docs/loaded_panel_folder_plan.md §4.7）
sig_source_load_requested：　ソースのロード/アンロード要求 (source_id, load)。プロジェクト行／ロード済み行の右クリックから
sig_tree_load_requested  ：　個体のロード/アンロード要求 (tree_id, load)。プロジェクト行／ロード済み行の右クリックから
sig_adjacent_load_requested：　隣接ソース・個体もロード要求 (kind, ident)。kindは"source"/"tree"。
                          プロジェクト行／ロード済み行の右クリックから（docs/adjacent_load_plan.md §3.3）
sig_unload_all_requested：　「ロード済み」下部の「すべてアンロード」ボタン押下（docs/unload_plan.md）
sig_advance_requested   ：　「プロジェクト」見出し右端の「Advance」ボタン押下
                          （docs/advance_table_plan.md §4.2）
sig_loaded_advance_requested：　「ロード済み」見出し右端の「Advance」ボタン押下
                          （docs/loaded_advance_table_plan.md §4.2）

プロジェクトパネルの行は右クリックした時点でその行を選択状態にする（ファイル管理ソフト同様の見た目のみの
ハイライトで、ロード済みパネルの左クリックハイライトや3Dビューには連動しない）。別の行を右クリックする
まで維持され、メニューをキャンセルしても消えない。ロード済みパネルの行の右クリックではハイライトを
変えない（ロード済みパネルのハイライトは3Dビューの強調とIdentifyに連動しているため、docs/unload_plan.md §3.2）。

[公開API（MistAppから呼ばれる、状態更新用）]
RightPanel.update_project_sources：　プロジェクトパネルのSourceフォルダを再構築（全ソース、未ロードも含む）
RightPanel.update_project_trees  ：　プロジェクトパネルのTreeフォルダを再構築（全個体。
                                    n_points引数は無い―個体の点数はAdvanceテーブルで見る、
                                    docs/project_panel_folder_plan.md §4.6）
RightPanel.update_loaded_sources ：　ロード済みパネルのSourceフォルダを再構築（ロード済みのみ、
                                    共通ヘッダーのソート状態に従って並び替える、
                                    docs/loaded_panel_folder_plan.md §4.6）
RightPanel.update_loaded_trees   ：　ロード済みパネルのTreeフォルダを再構築（ロード済みのみ、
                                    名前順ソートに固定（Progは値が無いため向きだけ従う）、
                                    docs/loaded_panel_folder_plan.md §4.6・§5.1）
RightPanel.set_highlight         ：　外部（Identify）からハイライト対象を設定し行背景を同期、
                                    該当行をロード済みパネルのスクロール領域の上端まで送る
                                    （畳んだフォルダは自動で開く、docs/identify_scroll_plan.md、
                                    docs/loaded_panel_folder_plan.md §4.8）
RightPanel.set_advance_enabled   ：　「Advance」ボタンの有効・無効（プロジェクト未オープン時は無効、
                                    docs/advance_table_plan.md §4.2）
"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QScrollArea,
    QSplitter, QFrame, QMenu, QPushButton, QWIDGETSIZE_MAX,
)
from PyQt5.QtCore import Qt, QPoint, pyqtSignal
from PyQt5.QtGui import QColor

from ui.widgets import (
    _make_separator, _ColorSwatch, _show_palette_popup, _make_list_row, _clear_layout,
    _EyeToggle, _LockToggle, _ClickableLabel, _InlineEditLabel, _ClickableRow,
    _load_svg_icon, _load_status_dot, _stretch_name_label,
)


def _section_label(text: str, icon_filename: str | None = None) -> QWidget:
    """セクション見出し用のウィジェット。アイコン（任意）＋テキストを横並びにし、
    背景色を付けて本文行と視覚的に区別する。"""
    container = QWidget()
    container.setStyleSheet("background-color: #333;")
    h = QHBoxLayout(container)
    h.setContentsMargins(6, 4, 6, 4)
    h.setSpacing(4)
    if icon_filename is not None:
        icon_lbl = QLabel()
        icon_lbl.setPixmap(_load_svg_icon(icon_filename, QColor("#ccc"), size=14).pixmap(14, 14))
        h.addWidget(icon_lbl)
    text_lbl = QLabel(text)
    text_lbl.setStyleSheet("font-weight: bold; color: #ccc;")
    h.addWidget(text_lbl)
    h.addStretch()
    return container


class _GroupHeader(_ClickableRow):
    """グループ見出し（「プロジェクト」「ロード済み」）。セクション見出しより一段強調する。
    左端の三角は展開状態を表し、見出しのどこをクリックしても `clicked` が飛ぶ（§4.3）。
    `right_widget` を渡すと右端に並べる。ボタンは押されてもpressを消費するため、
    見出しの折り畳みは誤爆しない（docs/advance_table_plan.md §3.1）。"""

    def __init__(self, text: str, expanded: bool = True, right_widget: QWidget | None = None):
        super().__init__()          # _ClickableRow が WA_StyledBackground を立てる
        self.setStyleSheet("background-color: #16324a; border-top: 1px solid #4a9eff;")
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 5, 6, 5)
        h.setSpacing(4)
        self._arrow = QLabel()
        self._arrow.setFixedWidth(12)          # ▾ と ▸ で字幅が違うのでタイトルが動かないよう固定
        self._arrow.setAlignment(Qt.AlignCenter)
        self._arrow.setStyleSheet("color: #4a9eff;")
        h.addWidget(self._arrow)
        text_lbl = QLabel(text)
        text_lbl.setStyleSheet("font-weight: bold; color: #4a9eff;")
        h.addWidget(text_lbl)
        h.addStretch()
        if right_widget is not None:
            h.addWidget(right_widget)
        self.set_expanded(expanded)

    def set_expanded(self, expanded: bool):
        self._arrow.setText("▾" if expanded else "▸")


_ITEM_INDENT = 14      # アイテム行の字下げ。フォルダ見出しの三角ぶんに合わせる（§3.2）
_CONTENT_MARGIN = 2    # スクロール領域のコンテナの左右マージン（§3.2の列合わせで使う）


class _FolderHeader(_ClickableRow):
    """プロジェクトパネルのフォルダ見出し（`Source` / `Tree`）。

    `_section_label` と同じ配色・アイコンに、展開状態を表す三角と件数を足したもの。
    見出しのどこをクリックしても `clicked` が飛び、そのフォルダの中身を開閉する
    （プロジェクト側は§4.5、ロード済み側はdocs/loaded_panel_folder_plan.md §4.9の
    `_set_folder_expanded`）。両パネル共通のフォルダ見出しとして使う。
    """

    def __init__(self, text: str, icon_filename: str, expanded: bool = True):
        super().__init__()          # _ClickableRow が WA_StyledBackground を立てる
        self.setStyleSheet("background-color: #333;")
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(6, 4, 6, 4)
        h.setSpacing(4)
        self._arrow = QLabel()
        self._arrow.setFixedWidth(12)      # ▾ と ▸ で字幅が違う（_GroupHeaderと同じ作法）
        self._arrow.setAlignment(Qt.AlignCenter)
        self._arrow.setStyleSheet("color: #ccc;")
        h.addWidget(self._arrow)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(_load_svg_icon(icon_filename, QColor("#ccc"), size=14).pixmap(14, 14))
        h.addWidget(icon_lbl)
        text_lbl = QLabel(text)
        text_lbl.setStyleSheet("font-weight: bold; color: #ccc;")
        h.addWidget(text_lbl)
        h.addStretch()
        self._count_lbl = QLabel()
        self._count_lbl.setStyleSheet("color: #888;")
        h.addWidget(self._count_lbl)
        self.set_expanded(expanded)

    def set_expanded(self, expanded: bool):
        self._arrow.setText("▾" if expanded else "▸")

    def set_count(self, n: int):
        self._count_lbl.setText(str(n))


def _column_header_margins(row_margin: int, scrollbar_width: int) -> tuple[int, int]:
    """列ヘッダーの左右マージン（アイテム行の中身に0pxで揃えるための値）。

    ヘッダーはスクロール領域の外、行はその中にあるので、行側のマージンとインデント、
    それに常時表示の縦スクロールバーの幅を足し戻して初めて列が揃う
    （docs/project_panel_folder_plan.md §3.2、docs/loaded_panel_folder_plan.md §3.3）。
    `row_margin` は行のレイアウトの左右マージン ―`_make_project_row` は 2、
    `_make_list_row` は 0。
    """
    return (_CONTENT_MARGIN + row_margin + _ITEM_INDENT,
            _CONTENT_MARGIN + row_margin + scrollbar_width)


def _make_project_row(loaded: bool, label: QWidget, name: str, extra_texts: list[str]) -> QWidget:
    """プロジェクトパネルの行（ロード状態ドット＋名前＋補足テキスト列）。

    eye/lock/色見本は持たない（プロジェクトパネルは表示制御を持たない、§11.2）。
    フォルダの中に見えるよう左マージンに`_ITEM_INDENT`ぶん字下げする（§4.2）。
    """
    row = _ClickableRow()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(2 + _ITEM_INDENT, 0, 2, 0)
    layout.setSpacing(4)
    layout.addWidget(_load_status_dot(loaded))
    _stretch_name_label(label, name)
    layout.addWidget(label, 1)
    for text in extra_texts:
        lbl = QLabel(text)
        lbl.setStyleSheet("color: #ccc; padding-right: 4px;")
        layout.addWidget(lbl)
    row.name_label = label   # 右クリックメニューからの改名で使う（§4.3）
    return row


class RightPanel(QWidget):

    # シグナル（ロード済みパネル: eye/lock/色/リネーム/ハイライト）
    sig_source_visibility    = pyqtSignal(int, bool)   # (source_id, visible)
    sig_source_color_changed = pyqtSignal(int, list)   # (source_id, color[r,g,b])
    sig_source_lock_changed   = pyqtSignal(int, bool)  # (source_id, locked)
    sig_source_highlighted    = pyqtSignal(object)     # source_id(int) | None
    sig_tree_visibility       = pyqtSignal(int, bool)  # (tree_id, visible)
    sig_tree_color_changed    = pyqtSignal(int, list)  # (tree_id, color[r,g,b])
    sig_tree_lock_changed     = pyqtSignal(int, bool)  # (tree_id, locked)
    sig_tree_renamed          = pyqtSignal(int, str)   # (tree_id, new_name)
    sig_tree_unassign_requested = pyqtSignal(int)      # tree_id を未分類に戻す要求
    sig_tree_highlighted      = pyqtSignal(object)     # tree_id(int) | None
    sig_all_visible           = pyqtSignal(bool)       # True=全表示, False=全非表示（旧2本を統合）
    # シグナル（プロジェクトパネル: ロード/アンロード）
    sig_source_load_requested = pyqtSignal(int, bool)  # (source_id, True=ロード/False=アンロード)
    sig_tree_load_requested   = pyqtSignal(int, bool)  # (tree_id,   True=ロード/False=アンロード)
    sig_adjacent_load_requested = pyqtSignal(str, int)  # (kind, ident)  kind="source"/"tree"
    sig_unload_all_requested = pyqtSignal()   # 「ロード済み」を全てアンロードする要求
    sig_advance_requested = pyqtSignal()      # 「プロジェクト」見出しのAdvanceボタン
    sig_loaded_advance_requested = pyqtSignal()  # 「ロード済み」見出しのAdvanceボタン

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(180)
        self.setMaximumWidth(500)
        self._highlighted_source_id: int | None = None
        self._highlighted_tree_id: int | None = None
        self._outer_sizes_before_collapse: list[int] | None = None

        # プロジェクトパネル
        self._project_source_rows: dict[int, QWidget] = {}
        self._project_tree_rows: dict[int, QWidget] = {}
        self._highlighted_project_source_id: int | None = None
        self._highlighted_project_tree_id: int | None = None
        self._last_project_tree_args: tuple | None = None
        self._sort_field: str = "name"  # "name" / "metric"
        self._sort_ascending: bool = True
        self._last_project_source_args: tuple | None = None

        # ロード済みパネル
        self._loaded_source_rows: dict[int, QWidget] = {}
        self._loaded_tree_rows: dict[int, QWidget] = {}
        self._loaded_sort_field: str = "name"  # "name" / "metric"
        self._loaded_sort_ascending: bool = True
        self._last_loaded_source_args: tuple | None = None
        self._last_loaded_tree_args: tuple | None = None

        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        outer = QSplitter(Qt.Vertical)
        outer.addWidget(self._make_project_group())
        outer.addWidget(self._make_loaded_group())
        outer.setSizes([400, 400])
        layout.addWidget(outer, stretch=1)
        layout.addStretch()          # 両方折り畳み時、outerの実効maximumHeightが
                                      # 縮んだ分の余白を下に逃がす（§10）
        self._outer_splitter = outer

    # ──────────────────────────────────────
    # プロジェクトパネル（§11.2）
    # ──────────────────────────────────────

    def _make_project_group(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self._btn_advance = QPushButton("Advance")
        self._btn_advance.setFixedHeight(18)          # 見出しの高さを変えない（§3.2）
        self._btn_advance.setFocusPolicy(Qt.NoFocus)  # 「すべてアンロード」と同じ作法
        self._btn_advance.setEnabled(False)           # プロジェクトを開くまで無効
        self._btn_advance.setToolTip("ソース・個体の詳細を一覧する")
        self._btn_advance.setStyleSheet("padding: 0 6px;")
        self._btn_advance.clicked.connect(self.sig_advance_requested.emit)
        self._project_header = _GroupHeader("プロジェクト", right_widget=self._btn_advance)
        self._project_header.clicked.connect(self._toggle_project_group)
        v.addWidget(self._project_header)

        body = self._make_project_body()          # 内側QSplitterは廃止（docs/project_panel_folder_plan.md §4.3）
        v.addWidget(body, stretch=1)

        self._project_group = container
        self._project_body = body
        return container

    def _make_project_body(self) -> QWidget:
        """プロジェクトグループの中身。共通の列ヘッダー1本と、Source/Treeの2フォルダを
        1つのスクロール領域に縦に流す（内側QSplitterは廃止、docs/project_panel_folder_plan.md §4.3）。"""
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        # 列ヘッダーとの列ズレを消すためバー幅を一定にする（§3.2）
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)

        # ヘッダーはスクロール領域の外・上端に固定する。右マージンにバー幅を足すので
        # スクロール領域を先に作ってから組む（§3.2）
        v.addWidget(self._make_project_column_header(
            scroll.verticalScrollBar().sizeHint().width()))
        v.addWidget(_make_separator())

        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(_CONTENT_MARGIN, 2, _CONTENT_MARGIN, 2)
        iv.setSpacing(2)

        self._project_source_folder = _FolderHeader("Source", "ti-cloud.svg")
        self._project_source_folder.clicked.connect(self._toggle_source_folder)
        self._project_source_items = QWidget()
        self._project_source_layout = QVBoxLayout(self._project_source_items)
        self._project_source_layout.setContentsMargins(0, 0, 0, 0)
        self._project_source_layout.setSpacing(2)

        self._project_tree_folder = _FolderHeader("Tree", "ti-tree.svg")
        self._project_tree_folder.clicked.connect(self._toggle_tree_folder)
        self._project_tree_items = QWidget()
        self._project_tree_layout = QVBoxLayout(self._project_tree_items)
        self._project_tree_layout.setContentsMargins(0, 0, 0, 0)
        self._project_tree_layout.setSpacing(2)

        iv.addWidget(self._project_source_folder)
        iv.addWidget(self._project_source_items)
        iv.addWidget(self._project_tree_folder)
        iv.addWidget(self._project_tree_items)
        iv.addStretch()          # 行が少ないときフォルダを上端へ寄せる（§3.1）

        scroll.setWidget(inner)
        v.addWidget(scroll, stretch=1)
        return container

    def _make_project_column_header(self, scrollbar_width: int) -> QWidget:
        """Source/Tree共通の列ヘッダー（スクロール領域の外・上端に固定）。

        左右のマージンは、アイテム行の名前ラベル／`Prog.`ラベルの端に0pxで揃うよう
        共通ヘルパー`_column_header_margins`から組み立てる（§3.2、docs/loaded_panel_
        folder_plan.md §4.4）。右端はスクロールバーの幅ぶん内側へ寄せる
        （バーは常時表示なので幅は変わらない）。
        """
        header = QWidget()
        h = QHBoxLayout(header)
        left, right = _column_header_margins(2, scrollbar_width)   # 行マージンは2（_make_project_row）
        h.setContentsMargins(left, 0, right, 0)
        h.setSpacing(4)
        dot_ph = QWidget()
        dot_ph.setFixedSize(10, 10)      # ロード状態ドットの位置
        h.addWidget(dot_ph)
        self._project_name_header = _ClickableLabel("Name")
        self._project_name_header.setStyleSheet("color: #ccc;")
        self._project_name_header.clicked.connect(self._on_name_header_clicked)
        h.addWidget(self._project_name_header, 1)
        self._project_metric_header = _ClickableLabel("Prog.")
        self._project_metric_header.setStyleSheet("color: #ccc; padding-right: 4px;")
        self._project_metric_header.clicked.connect(self._on_metric_header_clicked)
        h.addWidget(self._project_metric_header)
        self._update_project_header_labels()
        return header

    def _update_project_header_labels(self):
        arrow = " ▴" if self._sort_ascending else " ▾"
        name_text = "Name" + (arrow if self._sort_field == "name" else "")
        metric_text = "Prog." + (arrow if self._sort_field == "metric" else "")
        self._project_name_header.setText(name_text)
        self._project_metric_header.setText(metric_text)

    def _on_name_header_clicked(self):
        if self._sort_field == "name":
            self._sort_ascending = not self._sort_ascending
        else:
            self._sort_field = "name"
            self._sort_ascending = True
        self._resort_project_rows()

    def _on_metric_header_clicked(self):
        if self._sort_field == "metric":
            self._sort_ascending = not self._sort_ascending
        else:
            self._sort_field = "metric"
            self._sort_ascending = True
        self._resort_project_rows()

    def _resort_project_rows(self):
        """ヘッダーのクリックで、Source/Tree両方のフォルダを並べ替え直す。"""
        self._update_project_header_labels()
        if self._last_project_source_args is not None:
            self.update_project_sources(*self._last_project_source_args)
        self._render_project_trees()

    def _toggle_source_folder(self):
        self._set_folder_expanded(self._project_source_folder, self._project_source_items,
                                   not self._project_source_items.isVisible())

    def _toggle_tree_folder(self):
        self._set_folder_expanded(self._project_tree_folder, self._project_tree_items,
                                   not self._project_tree_items.isVisible())

    @staticmethod
    def _set_folder_expanded(folder: _FolderHeader, items: QWidget, expanded: bool):
        """フォルダの中身を出し入れする。

        グループ見出しの折り畳み（`_set_group_expanded`）と違い、`maximumHeight`の固定は
        要らない―親がQSplitterではなく素のQVBoxLayoutなので、子を隠せばその分だけ
        素直に縮む（§3.1で実測）。
        """
        items.setVisible(expanded)
        folder.set_expanded(expanded)

    def update_project_sources(self, source_names: dict[int, str], unclassified_pct: dict[int, float],
                                source_loaded: dict[int, bool]):
        """プロジェクトパネルのSource一覧を再構築する。project.jsonのキャッシュのみで描画する
        （プールは読まない）ため、未ロードでも未分類%が出る。点数はAdvanceテーブルで見る
        （docs/advance_table_plan.md §4.1）。"""
        self._last_project_source_args = (source_names, unclassified_pct, source_loaded)
        _clear_layout(self._project_source_layout)
        self._project_source_rows = {}
        if self._sort_field == "metric":
            metric_key = lambda sid: unclassified_pct.get(sid, 0)
            ordered_ids = sorted(source_names.keys(), key=metric_key,
                                  reverse=not self._sort_ascending)
        else:
            ordered_ids = sorted(source_names.keys(), key=lambda sid: Path(source_names[sid]).stem,
                                  reverse=not self._sort_ascending)
        for source_id in ordered_ids:
            name = source_names[source_id]
            display_name = Path(name).stem
            loaded = source_loaded.get(source_id, False)
            pct = unclassified_pct.get(source_id, 0)
            pct_text = "Done" if pct == 0 else f"{pct:.1f}%"
            label = QLabel(display_name)
            row = _make_project_row(loaded, label, display_name, [pct_text])
            row.setContextMenuPolicy(Qt.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda pos, sid=source_id, r=row: self._on_project_row_context_menu(
                    r, pos, True, sid, source_loaded.get(sid, False),
                    lambda load: self.sig_source_load_requested.emit(sid, load),
                )
            )
            self._project_source_rows[source_id] = row
            self._project_source_layout.addWidget(row)
        self._project_source_folder.set_count(len(ordered_ids))
        self._refresh_project_row_styles()

    def update_project_trees(self, tree_names: dict[int, str], tree_loaded: dict[int, bool]):
        """プロジェクトパネルのTreeフォルダを再構築する。"""
        self._last_project_tree_args = (tree_names, tree_loaded)
        self._render_project_trees()

    def _render_project_trees(self):
        if self._last_project_tree_args is None:
            return
        tree_names, tree_loaded = self._last_project_tree_args
        ids = sorted(tree_names.keys(), key=lambda tid: tree_names[tid],
                     reverse=not self._sort_ascending)      # 向きは共通ヘッダーに従う（§5）

        _clear_layout(self._project_tree_layout)
        self._project_tree_rows = {}
        for tree_id in ids:
            name = tree_names[tree_id]
            loaded = tree_loaded.get(tree_id, False)
            label = _InlineEditLabel(name)
            label.name_changed.connect(lambda new, tid=tree_id: self.sig_tree_renamed.emit(tid, new))
            row = _make_project_row(loaded, label, name, [])   # 点数は出さない（Advanceで見る）
            row.setContextMenuPolicy(Qt.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda pos, tid=tree_id, r=row: self._on_project_row_context_menu(
                    r, pos, False, tid, tree_loaded.get(tid, False),
                    lambda load: self.sig_tree_load_requested.emit(tid, load),
                )
            )
            self._project_tree_rows[tree_id] = row
            self._project_tree_layout.addWidget(row)
        self._project_tree_folder.set_count(len(ids))
        self._refresh_project_row_styles()

    def _on_project_row_context_menu(self, row: QWidget, pos, is_source: bool, obj_id: int,
                                      loaded: bool, on_chosen):
        """プロジェクトパネルの行を右クリックした際、ファイル管理ソフト同様にその行を選択状態
        (ハイライト)にしてからロード/アンロードメニューを出す。ハイライトは別の行を右クリック
        するまで維持される（メニューをキャンセルしても消えない）。"""
        if is_source:
            self._highlighted_project_source_id = obj_id
            self._highlighted_project_tree_id = None
        else:
            self._highlighted_project_tree_id = obj_id
            self._highlighted_project_source_id = None
        self._refresh_project_row_styles()
        kind = "source" if is_source else "tree"
        on_rename = None if is_source else (lambda r=row: r.name_label.start_edit())
        on_unassign = None if is_source else (
            lambda i=obj_id: self.sig_tree_unassign_requested.emit(i))
        self._show_load_menu(row, pos, loaded, on_chosen,
                              lambda: self.sig_adjacent_load_requested.emit(kind, obj_id),
                              on_rename, on_unassign)

    def _show_load_menu(self, row: QWidget, pos, loaded: bool, on_chosen, on_adjacent,
                         on_rename=None, on_unassign=None):
        """行の右クリックメニュー（ロード / アンロード、§11.2 ＋ 隣接一括ロード、
        docs/adjacent_load_plan.md §3.3 ＋ 個体の改名、docs/rename_tree_plan.md §3.1 ＋
        個体を未分類に戻す、docs/unassign_tree_plan.md §3.1）。
        「隣接ソース・個体もロード...」は追加ロードなのでロード済みの行でも意味があり、
        常に出す。「名前を変更」は on_rename が渡されたときだけ（＝個体行だけ）出す。
        `on_unassign` を渡した行（個体行のみ）には区切り線と「未分類に戻す」を足す
        （docs/unassign_tree_plan.md §3.1）。破壊的な操作なので最後に置く。
        プロジェクトパネルとロード済みパネルの両方から呼ばれる（docs/unload_plan.md §4.3）。
        """
        menu = QMenu(self)
        act_load = menu.addAction("アンロード" if loaded else "ロード")
        act_adjacent = menu.addAction("隣接ソース・個体もロード...")
        act_rename = None
        if on_rename is not None:
            menu.addSeparator()
            act_rename = menu.addAction("名前を変更")
        act_unassign = None
        if on_unassign is not None:
            menu.addSeparator()
            act_unassign = menu.addAction("未分類に戻す")
        chosen = menu.exec_(row.mapToGlobal(pos))
        if chosen is act_load:
            on_chosen(not loaded)
        elif chosen is act_adjacent:
            on_adjacent()
        elif act_rename is not None and chosen is act_rename:
            on_rename()
        elif act_unassign is not None and chosen is act_unassign:
            on_unassign()

    def _refresh_project_row_styles(self):
        self._apply_row_highlight(self._project_source_rows, self._highlighted_project_source_id)
        self._apply_row_highlight(self._project_tree_rows, self._highlighted_project_tree_id)

    # ──────────────────────────────────────
    # ロード済みパネル（§11.2: eye/lock/色/リネーム/ハイライト）
    # ──────────────────────────────────────

    def _make_loaded_group(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self._btn_loaded_advance = QPushButton("Advance")
        self._btn_loaded_advance.setFixedHeight(18)          # 見出しの高さを変えない（§3.1）
        self._btn_loaded_advance.setFocusPolicy(Qt.NoFocus)
        self._btn_loaded_advance.setEnabled(False)           # ロード済み0件では無効
        self._btn_loaded_advance.setToolTip("ロード済みのソース・個体の実測値を一覧する")
        self._btn_loaded_advance.setStyleSheet("padding: 0 6px;")
        self._btn_loaded_advance.clicked.connect(self.sig_loaded_advance_requested.emit)
        self._loaded_header = _GroupHeader("ロード済み",
                                            right_widget=self._btn_loaded_advance)
        self._loaded_header.clicked.connect(self._toggle_loaded_group)
        v.addWidget(self._loaded_header)

        body = QWidget()
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.setSpacing(0)
        bv.addWidget(self._make_loaded_body(), stretch=1)   # 内側QSplitterは廃止（docs/loaded_panel_folder_plan.md §4.3）

        btn_row = QWidget()
        btn_layout = QHBoxLayout(btn_row)
        btn_layout.setContentsMargins(4, 4, 4, 4)
        self._btn_unload_all = QPushButton("すべてアンロード")
        self._btn_unload_all.setFocusPolicy(Qt.NoFocus)
        self._btn_unload_all.setEnabled(False)
        self._btn_unload_all.clicked.connect(self.sig_unload_all_requested.emit)
        btn_layout.addWidget(self._btn_unload_all)
        bv.addWidget(btn_row)
        v.addWidget(body, stretch=1)

        self._loaded_group = container
        self._loaded_body = body
        return container

    def _toggle_project_group(self):
        self._set_group_expanded("project", not self._project_body.isVisible())

    def _toggle_loaded_group(self):
        self._set_group_expanded("loaded", not self._loaded_body.isVisible())

    def _set_group_expanded(self, which: str, expanded: bool):
        """グループの本体を出し入れする。QSplitterは子を隠しただけでは縮まないので、
        コンテナのmaximumHeightを見出しの高さに固定するのがセット（§3）。"""
        if which == "project":
            container, body, header = (self._project_group, self._project_body,
                                       self._project_header)
        else:
            container, body, header = (self._loaded_group, self._loaded_body,
                                       self._loaded_header)
        if body.isVisible() == expanded:
            return

        # 全展開から崩れる瞬間の配分を控える（両方折り畳むとQSplitterが忘れるため、§3）
        if self._project_body.isVisible() and self._loaded_body.isVisible():
            self._outer_sizes_before_collapse = self._outer_splitter.sizes()

        body.setVisible(expanded)
        header.set_expanded(expanded)
        container.setMaximumHeight(
            QWIDGETSIZE_MAX if expanded else header.sizeHint().height())

        if (self._project_body.isVisible() and self._loaded_body.isVisible()
                and self._outer_sizes_before_collapse is not None):
            self._outer_splitter.setSizes(self._outer_sizes_before_collapse)
            self._outer_sizes_before_collapse = None

    def _update_loaded_buttons_enabled(self):
        """ロード済みが0件なら下部の「すべてアンロード」と見出しの「Advance」を無効化する。
        どちらも有効条件が同じなので1箇所にまとめる（docs/loaded_advance_table_plan.md §4.2）。"""
        enabled = bool(self._loaded_source_rows) or bool(self._loaded_tree_rows)
        self._btn_unload_all.setEnabled(enabled)
        self._btn_loaded_advance.setEnabled(enabled)

    def _make_loaded_body(self) -> QWidget:
        """ロード済みグループの中身。共通の列ヘッダー1本と、Source/Treeの2フォルダを
        1つのスクロール領域に縦に流す（内側QSplitterは廃止、docs/loaded_panel_folder_plan.md §4.3）。"""
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)   # 列ズレ防止（§3.3）

        v.addWidget(self._make_loaded_column_header(
            scroll.verticalScrollBar().sizeHint().width()))
        v.addWidget(_make_separator())

        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(_CONTENT_MARGIN, 2, _CONTENT_MARGIN, 2)
        iv.setSpacing(2)

        self._loaded_source_folder = _FolderHeader("Source", "ti-cloud.svg")
        self._loaded_source_folder.clicked.connect(self._toggle_loaded_source_folder)
        self._loaded_source_items = QWidget()
        self._loaded_source_layout = QVBoxLayout(self._loaded_source_items)
        self._loaded_source_layout.setContentsMargins(0, 0, 0, 0)
        self._loaded_source_layout.setSpacing(2)

        self._loaded_tree_folder = _FolderHeader("Tree", "ti-tree.svg")
        self._loaded_tree_folder.clicked.connect(self._toggle_loaded_tree_folder)
        self._loaded_tree_items = QWidget()
        self._loaded_tree_layout = QVBoxLayout(self._loaded_tree_items)
        self._loaded_tree_layout.setContentsMargins(0, 0, 0, 0)
        self._loaded_tree_layout.setSpacing(2)

        iv.addWidget(self._loaded_source_folder)
        iv.addWidget(self._loaded_source_items)
        iv.addWidget(self._loaded_tree_folder)
        iv.addWidget(self._loaded_tree_items)
        iv.addStretch()

        scroll.setWidget(inner)
        v.addWidget(scroll, stretch=1)
        self._loaded_scroll = scroll   # Identifyで行を上端へ送るのに使う（§4.8）
        return container

    def _make_loaded_column_header(self, scrollbar_width: int) -> QWidget:
        """Source/Tree共通の列ヘッダー（スクロール領域の外・上端に固定）。

        左端の枠・eye・色見本の枠は、アイテム行のlock/eye/色見本の真上に来る
        （`_make_list_row`と同じ順・同じ大きさで並べる、§3.3）。
        eyeはSource/Treeをまとめて表示・非表示にする唯一のトグル（§4.7）。
        """
        header = QWidget()
        h = QHBoxLayout(header)
        left, right = _column_header_margins(0, scrollbar_width)   # 行マージンは0（_make_list_row、§3.3）
        h.setContentsMargins(left, 0, right, 0)
        h.setSpacing(4)
        lock_ph = QWidget()
        lock_ph.setFixedSize(20, 20)
        h.addWidget(lock_ph)
        self._eye_all = _EyeToggle(checked=True)
        self._eye_all.toggled.connect(self.sig_all_visible.emit)
        h.addWidget(self._eye_all)
        swatch_ph = QWidget()
        swatch_ph.setFixedSize(14, 14)
        h.addWidget(swatch_ph)
        self._loaded_name_header = _ClickableLabel("Name")
        self._loaded_name_header.setStyleSheet("color: #ccc;")
        self._loaded_name_header.clicked.connect(self._on_loaded_name_header_clicked)
        h.addWidget(self._loaded_name_header, 1)
        self._loaded_metric_header = _ClickableLabel("Prog.")
        self._loaded_metric_header.setStyleSheet("color: #ccc; padding-right: 4px;")
        self._loaded_metric_header.clicked.connect(self._on_loaded_metric_header_clicked)
        h.addWidget(self._loaded_metric_header)
        self._update_loaded_header_labels()
        return header

    def _update_loaded_header_labels(self):
        arrow = " ▴" if self._loaded_sort_ascending else " ▾"
        name_text = "Name" + (arrow if self._loaded_sort_field == "name" else "")
        metric_text = "Prog." + (arrow if self._loaded_sort_field == "metric" else "")
        self._loaded_name_header.setText(name_text)
        self._loaded_metric_header.setText(metric_text)

    def _on_loaded_name_header_clicked(self):
        if self._loaded_sort_field == "name":
            self._loaded_sort_ascending = not self._loaded_sort_ascending
        else:
            self._loaded_sort_field = "name"
            self._loaded_sort_ascending = True
        self._resort_loaded_rows()

    def _on_loaded_metric_header_clicked(self):
        if self._loaded_sort_field == "metric":
            self._loaded_sort_ascending = not self._loaded_sort_ascending
        else:
            self._loaded_sort_field = "metric"
            self._loaded_sort_ascending = True
        self._resort_loaded_rows()

    def _resort_loaded_rows(self):
        """ヘッダーのクリックで、Source/Tree両方のフォルダを並べ替え直す。"""
        self._update_loaded_header_labels()
        if self._last_loaded_source_args is not None:
            self.update_loaded_sources(*self._last_loaded_source_args)
        if self._last_loaded_tree_args is not None:
            self.update_loaded_trees(*self._last_loaded_tree_args)

    def _toggle_loaded_source_folder(self):
        self._set_folder_expanded(self._loaded_source_folder, self._loaded_source_items,
                                  not self._loaded_source_items.isVisible())

    def _toggle_loaded_tree_folder(self):
        self._set_folder_expanded(self._loaded_tree_folder, self._loaded_tree_items,
                                  not self._loaded_tree_items.isVisible())

    def update_loaded_sources(self, source_names: dict[int, str], source_colors: dict[int, list[float]],
                               unclassified_pct: dict[int, float], source_locked: dict[int, bool],
                               source_visible: dict[int, bool] | None = None):
        """ロード済みパネルのSourceフォルダ（未分類プール）を再構築する。

        source_names にはロード済みのソースだけを渡すこと（呼び出し側でフィルタ済みの前提）。
        並び順は共通ヘッダーのソート状態（_loaded_sort_field/_loaded_sort_ascending）に従う
        （docs/loaded_panel_folder_plan.md §4.5・§4.6）。
        """
        self._last_loaded_source_args = (source_names, source_colors, unclassified_pct,
                                          source_locked, source_visible)
        _clear_layout(self._loaded_source_layout)
        self._loaded_source_rows = {}
        if self._loaded_sort_field == "metric":
            ordered_ids = sorted(source_names.keys(),
                                  key=lambda sid: unclassified_pct.get(sid, 0),
                                  reverse=not self._loaded_sort_ascending)
        else:
            ordered_ids = sorted(source_names.keys(),
                                  key=lambda sid: Path(source_names[sid]).stem,
                                  reverse=not self._loaded_sort_ascending)
        for source_id in ordered_ids:
            name = source_names[source_id]
            lock = _LockToggle(checked=source_locked.get(source_id, False))
            lock.toggled.connect(
                lambda checked, sid=source_id: self.sig_source_lock_changed.emit(sid, checked)
            )
            vis = source_visible.get(source_id, True) if source_visible is not None else True
            toggle = _EyeToggle(checked=vis)
            toggle.toggled.connect(
                lambda checked, sid=source_id: self.sig_source_visibility.emit(sid, checked)
            )
            swatch = _ColorSwatch(source_colors[source_id])
            swatch.clicked.connect(
                lambda sid=source_id, sw=swatch, cur=source_colors[source_id]: _show_palette_popup(
                    sw, lambda c: self.sig_source_color_changed.emit(sid, c), current=cur
                )
            )
            pct = unclassified_pct.get(source_id, 0)
            metric_text = "Done" if pct == 0 else f"{pct:.1f}%"
            display_name = Path(name).stem
            row = _make_list_row(lock, toggle, display_name, swatch, extra_text=metric_text,
                                  on_name_click=lambda sid=source_id: self._on_source_name_clicked(sid),
                                  indent=_ITEM_INDENT)
            row.setContextMenuPolicy(Qt.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda pos, sid=source_id, r=row: self._on_loaded_row_context_menu(r, pos, True, sid)
            )
            self._loaded_source_rows[source_id] = row
            self._loaded_source_layout.addWidget(row)
        self._apply_row_highlight(self._loaded_source_rows, self._highlighted_source_id)
        self._loaded_source_folder.set_count(len(ordered_ids))
        self._update_loaded_buttons_enabled()

    def update_loaded_trees(self, tree_names: dict[int, str], tree_colors: dict[int, list[float]],
                             tree_locked: dict[int, bool], tree_visible: dict[int, bool] | None = None):
        """ロード済みパネルのTreeフォルダ（個体プール）を再構築する。

        tree_names にはロード済みの個体だけを渡すこと（呼び出し側でフィルタ済みの前提）。
        並び順は名前キーに固定（Prog.には個体の値が無いため）、向きだけ共通ヘッダーの
        _loaded_sort_ascendingに従う（docs/loaded_panel_folder_plan.md §5.1）。
        """
        self._last_loaded_tree_args = (tree_names, tree_colors, tree_locked, tree_visible)
        _clear_layout(self._loaded_tree_layout)
        self._loaded_tree_rows = {}
        ordered_ids = sorted(tree_names.keys(), key=lambda tid: tree_names[tid],
                              reverse=not self._loaded_sort_ascending)
        for tree_id in ordered_ids:
            name = tree_names[tree_id]
            lock = _LockToggle(checked=tree_locked.get(tree_id, False))
            lock.toggled.connect(
                lambda checked, tid=tree_id: self.sig_tree_lock_changed.emit(tid, checked)
            )
            vis = tree_visible.get(tree_id, True) if tree_visible is not None else True
            toggle = _EyeToggle(checked=vis)
            toggle.toggled.connect(
                lambda checked, tid=tree_id: self.sig_tree_visibility.emit(tid, checked)
            )
            swatch = _ColorSwatch(tree_colors[tree_id])
            swatch.clicked.connect(
                lambda tid=tree_id, sw=swatch, cur=tree_colors[tree_id]: _show_palette_popup(
                    sw, lambda c: self.sig_tree_color_changed.emit(tid, c), current=cur
                )
            )
            row = _make_list_row(lock, toggle, name, swatch,
                                  on_name_click=lambda tid=tree_id: self._on_tree_name_clicked(tid),
                                  on_name_change=lambda new, tid=tree_id: self.sig_tree_renamed.emit(tid, new),
                                  indent=_ITEM_INDENT)
            row.setContextMenuPolicy(Qt.CustomContextMenu)
            row.customContextMenuRequested.connect(
                lambda pos, tid=tree_id, r=row: self._on_loaded_row_context_menu(r, pos, False, tid)
            )
            self._loaded_tree_rows[tree_id] = row
            self._loaded_tree_layout.addWidget(row)
        self._apply_row_highlight(self._loaded_tree_rows, self._highlighted_tree_id)
        self._loaded_tree_folder.set_count(len(ordered_ids))
        self._update_loaded_buttons_enabled()

    def _on_source_name_clicked(self, sid: int):
        if self._highlighted_source_id == sid:
            self._highlighted_source_id = None
            self.sig_source_highlighted.emit(None)
        else:
            self._highlighted_source_id = sid
            self._highlighted_tree_id = None
            self.sig_source_highlighted.emit(sid)
        self._refresh_row_styles()

    def _on_tree_name_clicked(self, tid: int):
        if self._highlighted_tree_id == tid:
            self._highlighted_tree_id = None
            self.sig_tree_highlighted.emit(None)
        else:
            self._highlighted_tree_id = tid
            self._highlighted_source_id = None
            self.sig_tree_highlighted.emit(tid)
        self._refresh_row_styles()

    def set_highlight(self, source_id: int | None, tree_id: int | None):
        """外部（Identify）からハイライト対象を設定し、ロード済みパネルの行背景を同期して
        該当行を上端までスクロールする。

        source/tree は排他（同時に1つだけ）。名前クリックのトグル判定と整合させるため
        内部の _highlighted_source_id/_tree_id も更新する。

        スクロールはヒットした側だけに効く（もう一方は obj_id が None になるので
        `_scroll_row_to_top` が即座に抜ける、docs/identify_scroll_plan.md §2.4）。
        両方 None（Escでの解除・プロジェクトを開き直し）のときは何も動かない（§3.4）。
        該当行が畳んだフォルダの中にあるときは先に開く
        （docs/loaded_panel_folder_plan.md §4.8・§5.2）。
        """
        self._highlighted_source_id = source_id
        self._highlighted_tree_id = tree_id
        self._refresh_row_styles()
        self._scroll_row_to_top(self._loaded_source_rows, source_id,
                                 self._loaded_source_folder, self._loaded_source_items)
        self._scroll_row_to_top(self._loaded_tree_rows, tree_id,
                                 self._loaded_tree_folder, self._loaded_tree_items)

    def _refresh_row_styles(self):
        self._apply_row_highlight(self._loaded_source_rows, self._highlighted_source_id)
        self._apply_row_highlight(self._loaded_tree_rows, self._highlighted_tree_id)

    def set_advance_enabled(self, enabled: bool):
        """Advanceボタンの有効・無効（プロジェクト未オープン時は無効、§4.5）。"""
        self._btn_advance.setEnabled(enabled)

    def _on_loaded_row_context_menu(self, row: QWidget, pos, is_source: bool, obj_id: int):
        """ロード済みパネルの行を右クリックしたときのメニュー。

        プロジェクトパネルと同じメニューを出すが、ハイライトは変更しない
        （ロード済みパネルのハイライトは3Dビューと連動するため、docs/unload_plan.md §3.2）。
        """
        kind = "source" if is_source else "tree"
        sig = self.sig_source_load_requested if is_source else self.sig_tree_load_requested
        on_rename = None if is_source else (lambda r=row: r.name_label.start_edit())
        on_unassign = None if is_source else (
            lambda i=obj_id: self.sig_tree_unassign_requested.emit(i))
        self._show_load_menu(
            row, pos, True,
            lambda load, s=sig, i=obj_id: s.emit(i, load),
            lambda: self.sig_adjacent_load_requested.emit(kind, obj_id),
            on_rename, on_unassign,
        )

    def _apply_row_highlight(self, rows: dict, highlighted_id: int | None):
        """行のハイライト背景を1箇所で組み立てる（ロード済みパネルのみ。全て読み込み済みのため
        淡色表示は不要）。"""
        for rid, row in rows.items():
            row.setStyleSheet("background-color: #2d3d2d;" if rid == highlighted_id else "")

    def _scroll_row_to_top(self, rows: dict[int, QWidget], obj_id: int | None,
                           folder: _FolderHeader, items: QWidget) -> None:
        """`rows[obj_id]` の行がロード済みパネルのビューポート上端に来るまでスクロールする
        （docs/identify_scroll_plan.md、docs/loaded_panel_folder_plan.md §4.8）。

        Source/Treeが1つのスクロール領域に同居するため、行は `scroll.widget()` の
        **孫**であり、`row.y()`（＝フォルダの入れ物の中での位置）はもう使えない。
        `mapTo` でコンテナ基準の座標に直す（§3.1）。

        行が畳んだフォルダの中にあるときは先に開く。開いた直後は `QScrollArea` の
        スクロールバーのrangeがまだ古く、`setValue` が古い最大値にクランプされて
        その後も戻らないので、`adjustSize()` でレイアウトを確定させてから測る（§3.2）。

        `ensureWidgetVisible()` を使わないのは、あれが「見える位置まで最小限」動かす関数で、
        既に見えている行では動かないため（§3.1、docs/identify_scroll_plan.md §3.1）。

        `obj_id` が None（Escでのハイライト解除）や、行が無いときは何もしない。
        末尾付近の行は QScrollBar が値を下端で丸めるので上端までは来ない
        （docs/identify_scroll_plan.md §6）。
        """
        if obj_id is None:
            return
        row = rows.get(obj_id)
        if row is None:
            return
        if not items.isVisible():
            self._set_folder_expanded(folder, items, True)
        inner = self._loaded_scroll.widget()
        inner.adjustSize()
        top_margin = inner.layout().contentsMargins().top()
        self._loaded_scroll.verticalScrollBar().setValue(
            row.mapTo(inner, QPoint(0, 0)).y() - top_margin)
