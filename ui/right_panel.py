"""
right_panel.py
===============
右サイドパネル（設計書 §11.1 の2グループ構成。「プロジェクト」「ロード済み」とも
共通ヘッダー＋Source/Treeの2フォルダ構造）。

┌─ ▾ プロジェクト ─ [⇅][Advance] ┐ project.json のキャッシュだけで描画する（§11.2）。
│      Name           Prog.   │   本体は `ui/project_tree.py` の `ProjectTreeView`
│ ─────────────────────────── │   （QTreeView＋QStandardItemModel、2202行で7ms、
│ ■ ▾ Source              57  │   docs/project_panel_treeview_plan.md）。未ロードでも
│      ● src_001    12.3%     │   値が出る（既定はProg.＝未分類%。見出しの⇅で点数/
│      ○ src_002     Done     │   未分類点数にも切り替えられる、
│ ■ ▾ Tree               248  │   docs/panel_metric_column_plan.md）。操作はロード/
│      ● tree_001             │   アンロード・リネーム（個体行のみ、右クリックの
│      ○ tree_002             │   「名前を変更」からも可）。Source/Treeフォルダの
│                              │   見出しをクリックすると中身だけ折り畳める
│                              │   （グループ見出しの折り畳みとは別物、§4.5）。
├─ ▾ ロード済み ── [⇅][Advance] ┤   いまメモリにあるプールだけを表示する
│ 🔒 👁 ■  Name        Prog.  │   （docs/loaded_panel_folder_plan.md）。本体は
│ ──────────────────────────  │   `ui/loaded_tree.py` の `LoadedTreeView`
│ ■ ▾ Source               3  │   （QTreeView＋QStandardItemModel、5列＝
│      🔒 👁 ■ src_001 12.3%  │   lock/eye/色見本/Name/値、行ウィジェット＋
│                                 QScrollArea方式から置き換え、
│ ■ ▾ Tree                 12 │   docs/loaded_panel_treeview_plan.md）。見出しの⇅で
│      🔒 👁 ■ tree_001       │   Prog./点数を切り替えられる（点数はプールの実測、
│      🔒 👁 ■ tree_002       │   docs/panel_metric_column_plan.md。※ C2Cを計算した後は
│  [Unload All]              │   ⇅に「距離」が増える、docs/c2c_panel_metric_plan.md）。
└───────────────────────────┘   Source/Treeの2フォルダに分かれ、行ごとの
                                 eye/lock/色/リネーム/ハイライトはビュー自身が持つ。
                                 行の左クリックが選択＝3Dビューのハイライトに直結する
                                 （プロジェクト側の選択は見た目だけ、docs/loaded_panel_treeview_plan.md §1.2）。
                                 行の右クリックでもアンロードできる（隣接ロードも
                                 同じメニューから、選択は動かさない）。見出しの`Advance`は
                                 いまロードされているプールの実測値（点数・bboxの寸法と
                                 中心）を一覧するテーブルを開く
                                 （docs/loaded_advance_table_plan.md）。

2グループはQSplitter(縦)。「プロジェクト」「ロード済み」とも、グループの内側は
`ProjectTreeView`/`LoadedTreeView`そのもの（QTreeView自身がスクロール・展開を持つので
QScrollAreaは無い、docs/project_panel_treeview_plan.md §4.1、
docs/loaded_panel_treeview_plan.md §4.3）。各グループの見出し（`▾`/`▸`）はクリックで
折り畳み・展開できる（docs/panel_collapse_plan.md）。折り畳み状態はアプリ再起動で
保存されない。両方を折り畳んだ場合は見出し2本が上端に固定され、残りの空白は下に集まる
（`_setup_ui`末尾の`addStretch()`が担う。QSplitterは子のmaximumHeightを自身の
実効maximumHeightにも伝播するため、`outer`自体が見出し2本ぶんまで縮み、吸収先が無いと
Qtのボックスレイアウトが中央に配置してしまう、docs/panel_collapse_plan.md §10）。

点群のLAS出力ボタンは ui/left_panel.py の LeftPanel（Import LASの下）にある。

関数一覧：
──────────────────────────────────────
[内部処理：UI構築（RightPanel内部）]
RightPanel._setup_ui               ：　パネル全体のレイアウト構築（2グループ×QSplitter）
RightPanel._make_project_group     ：　「プロジェクト」グループの作成（見出し＋_make_project_body）
RightPanel._make_project_body      ：　`ProjectTreeView`を1つ作り、5本のシグナルを中継して
                                      返すだけ（本体の実装は`ui/project_tree.py`、
                                      docs/project_panel_treeview_plan.md §4.2）
RightPanel._on_project_context_menu：　`ProjectTreeView.sig_context_menu_requested`の受け皿。
                                      行の選択はビュー自身が済ませている（§1.3）ので、
                                      ここでは`_show_load_menu`の組み立てだけを行う
                                      （旧`_on_project_row_context_menu`、
                                      docs/project_panel_treeview_plan.md §4.2）
RightPanel._make_loaded_group      ：　「ロード済み」グループ（Source/Tree、下部の全アンロードボタン含む）の作成
RightPanel._make_loaded_body       ：　`LoadedTreeView`を1つ作り、10本のシグナルを中継して
                                      返すだけ（本体の実装は`ui/loaded_tree.py`、
                                      docs/loaded_panel_treeview_plan.md §4.3）
RightPanel._on_loaded_context_menu ：　`LoadedTreeView.sig_context_menu_requested`の受け皿。
                                      ビューは選択を動かしていない（`docs/unload_plan.md` §3.2）ので
                                      ここでも選択には触らず、`_show_load_menu`の組み立てだけを行う
                                      （旧`_on_loaded_row_context_menu`、
                                      docs/loaded_panel_treeview_plan.md §4.3）
RightPanel._update_loaded_metric_tooltip：　ロード済み⇅ボタンのツールチップを、
                                      `LoadedTreeView.metric_key`/`metric_specs`から更新する
                                      （docs/loaded_panel_treeview_plan.md §4.4）
RightPanel._on_loaded_metric_picked：　見出しの⇅メニューでロード済みパネルの表示プロパティを
                                      `LoadedTreeView.set_metric_key`に委譲する
                                      （docs/panel_metric_column_plan.md §4.3、
                                      docs/loaded_panel_treeview_plan.md §4.4）
RightPanel._update_loaded_buttons_enabled：　ロード済みが0件なら「Unload All」と見出しの
                                      「Advance」・⇅をまとめて無効化する
                                      （`LoadedTreeView.row_count()`で判定、
                                      docs/loaded_advance_table_plan.md §4.2、
                                      docs/panel_metric_column_plan.md §4.4）
RightPanel._make_icon_button        ：　見出しの右端に並べるアイコンボタンを作る（⇅とAdvanceの
                                      2種類、どちらも22×18px固定、
                                      docs/panel_metric_column_plan.md §4.3）
RightPanel._show_metric_menu        ：　⇅ボタンのプロパティ選択メニュー（排他チェック、
                                      docs/panel_metric_column_plan.md §4.3）
RightPanel._toggle_project_group    ：　「プロジェクト」グループの展開/折り畳み
RightPanel._toggle_loaded_group     ：　「ロード済み」グループの展開/折り畳み
RightPanel._set_group_expanded      ：　グループ本体の表示切替と外側QSplitterの配分復元
                                      （両方折り畳み時の上端固定は_setup_ui末尾の
                                      addStretch()が担う、docs/panel_collapse_plan.md §10）
RightPanel._on_project_metric_picked：　見出しの⇅メニューでプロジェクトパネルの表示プロパティを
                                      切り替える（`ProjectTreeView.set_metric_key`に委譲、
                                      docs/panel_metric_column_plan.md §4.3）

並び順（旧`RightPanel._sorted_ids`）は`core.panel_metrics.sorted_ids`に移設した
（プロジェクト/ロード済み双方のビューが個別に呼ぶ、docs/project_panel_treeview_plan.md §4.5、
docs/loaded_panel_treeview_plan.md §4.2）。

[モジュール関数]
_section_label                     ：　セクション見出し用ウィジェット。両パネルの本体からの
                                      呼び出しは無くなったが、ui/adjacent_load_dialog.py が
                                      引き続きここから import している（削除不可）。`leading`
                                      を渡すと左端にウィジェットを置き、左余白を0にする
                                      （同ダイアログのグループ一括チェック用、
                                      docs/adjacent_select_header_plan.md §3.4）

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
sig_source_delete_requested：　ソースの削除要求 (source_id)。ソース行の右クリックメニュー「Delete Source」から
                          （プロジェクト/ロード済み両方の行から発火しうる。可否の判定はMistApp側、v3 §5.8）
sig_tree_highlighted   ：　（ロード済み）個体のハイライト対象 (tree_id | None)
sig_all_visible         ：　（ロード済み）共通ヘッダーのeyeで全ソース・全個体をまとめて表示/非表示
                          （旧sig_source_all_visible/sig_tree_all_visibleを統合、
                          docs/loaded_panel_folder_plan.md §4.7）
sig_source_load_requested：　ソースのロード/アンロード要求 (source_id, load)。プロジェクト行／ロード済み行の右クリックから
sig_tree_load_requested  ：　個体のロード/アンロード要求 (tree_id, load)。プロジェクト行／ロード済み行の右クリックから
sig_adjacent_load_requested：　隣接ソース・個体もロード要求 (kind, ident)。kindは"source"/"tree"。
                          プロジェクト行／ロード済み行の右クリックから（docs/adjacent_load_plan.md §3.3）
sig_unload_all_requested：　「ロード済み」下部の「Unload All」ボタン押下（docs/unload_plan.md）
sig_advance_requested   ：　「プロジェクト」見出し右端の「Advance」ボタン押下
                          （docs/advance_table_plan.md §4.2）
sig_loaded_advance_requested：　「ロード済み」見出し右端の「Advance」ボタン押下
                          （docs/loaded_advance_table_plan.md §4.2）

プロジェクトパネルの行は`QTreeView`の標準選択に載っており、左クリックでも選択され上下キーで
移動できる（ファイル管理ソフト同様の見た目のみの選択で、ロード済みパネルの左クリックハイライトや
3Dビューには連動しない、docs/project_panel_treeview_plan.md §1.3）。右クリックはまずその行を
選択してからメニューを出し、メニューをキャンセルしても選択は残る。ロード済みパネルの行の選択は
**3Dビューのハイライト・Identifyと直結する状態**なので、左クリック・上下キーで動くのはそのままだが、
右クリックでは選択を変えない（ロード済みパネルとプロジェクトパネルで右クリックの扱いが逆なので、
実装をコピーする際は注意、docs/unload_plan.md §3.2、docs/loaded_panel_treeview_plan.md §1.2）。

[公開API（MistAppから呼ばれる、状態更新用）]
RightPanel.update_project_sources：　プロジェクトパネルのSourceフォルダを再構築（全ソース、未ロードも含む）。
                                    `metrics`引数は{id: {"prog"/"points"/"unassigned": 値}}
                                    （旧unclassified_pctから置き換え、core.panel_metrics、
                                    docs/panel_metric_column_plan.md §4.5）
RightPanel.update_project_trees  ：　プロジェクトパネルのTreeフォルダを再構築（全個体、`metrics`引数つき。
                                    既定のProg.選択時は個体に値が無いため空欄、
                                    docs/project_panel_folder_plan.md §4.6、
                                    docs/panel_metric_column_plan.md §4.5）
RightPanel.update_loaded_sources ：　ロード済みパネルのSourceフォルダを再構築（ロード済みのみ）。
                                    実体は`LoadedTreeView.set_sources`に委譲する
                                    （docs/loaded_panel_folder_plan.md §4.6、
                                    docs/panel_metric_column_plan.md §4.5、
                                    docs/loaded_panel_treeview_plan.md §4.3）
RightPanel.update_loaded_trees   ：　ロード済みパネルのTreeフォルダを再構築（ロード済みのみ）。
                                    実体は`LoadedTreeView.set_trees`に委譲する
                                    （docs/loaded_panel_folder_plan.md §4.6・§5.1、
                                    docs/panel_metric_column_plan.md §4.5、
                                    docs/loaded_panel_treeview_plan.md §4.3）
RightPanel.update_loaded         ：　ロード済みパネルのSource/Tree両フォルダを1回で再構築する。
                                    実体は`LoadedTreeView.set_pools`に委譲する（全再構築が1回で
                                    済む、docs/loaded_panel_stale_args_plan.md §5.3）。
                                    `update_loaded_sources`/`update_loaded_trees`は片方だけ
                                    更新する呼び出し元のために残す
RightPanel.set_highlight         ：　外部（Identify）からハイライト対象を設定する。
                                    実体は`LoadedTreeView.set_highlight`に委譲する
                                    （シグナルは出さない、docs/identify_scroll_plan.md、
                                    docs/loaded_panel_treeview_plan.md §4.3）
RightPanel.set_advance_enabled   ：　「Advance」ボタンと見出しの⇅ボタンの有効・無効
                                    （プロジェクト未オープン時は無効、docs/advance_table_plan.md §4.2、
                                    docs/panel_metric_column_plan.md §4.4）
RightPanel.set_loaded_distance_available：　直近のC2C結果があるかを受け取り、ロード済み⇅の
                                    候補に「距離」を足すかを切り替える。実体は
                                    `LoadedTreeView.set_distance_available`に委譲する
                                    （main.pyが行を作り直す直前に呼ぶ、
                                    docs/c2c_panel_metric_plan.md §4.2、
                                    docs/loaded_panel_treeview_plan.md §4.4）

行の右端に出す値は、両グループとも見出しの`Advance`の左隣にある⇅ボタンから選べる
（既定はProg.＝未分類%。プロジェクト側はProg./点数/未分類点数、ロード済み側はProg./点数
（C2Cを計算した後は「距離」も、docs/c2c_panel_metric_plan.md）。
選択はパネル単位でSource/Tree両フォルダに効き、セッション中は保持されるがアプリ再起動では
Prog.に戻る。組み立ては core/panel_metrics.py、docs/panel_metric_column_plan.md）。
プロジェクト側のキー・並び順は`ProjectTreeView`が、ロード済み側は`LoadedTreeView`が
それぞれ自分で持つ（`RightPanel`はメニューを組むときに`view.metric_key`/`view.metric_specs`
を読むだけ、docs/loaded_panel_treeview_plan.md §4.4）。
"""

from __future__ import annotations

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QSplitter, QMenu, QPushButton, QActionGroup, QWIDGETSIZE_MAX,
)
from PyQt5.QtCore import Qt, QSize, pyqtSignal
from PyQt5.QtGui import QColor

from ui.widgets import _load_svg_icon, _ClickableRow
from ui.project_tree import ProjectTreeView
from ui.loaded_tree import LoadedTreeView
from core.panel_metrics import METRIC_PROG, PROJECT_METRICS, metric_spec


def _section_label(text: str, icon_filename: str | None = None,
                   leading: QWidget | None = None) -> QWidget:
    """セクション見出し用のウィジェット。アイコン（任意）＋テキストを横並びにし、
    背景色を付けて本文行と視覚的に区別する。

    `leading` を渡すと、アイコン・テキストより前（左端）にそのウィジェットを置き、
    **左の余白を 0 にする**。`ui/adjacent_load_dialog.py` がグループ一括選択の
    チェックボックスを、下の行のチェックボックス（行の左余白は 0）と縦にそろえて
    置くために使う（docs/adjacent_select_header_plan.md §3.4）。既定は None で、
    そのときは従来どおり左余白 6px。
    """
    container = QWidget()
    container.setStyleSheet("background-color: #333;")
    h = QHBoxLayout(container)
    h.setContentsMargins(0 if leading is not None else 6, 4, 6, 4)
    h.setSpacing(4)
    if leading is not None:
        h.addWidget(leading)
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
    `right_widgets` を渡すと右端に**左から順に**並べる。ボタンは押されてもpressを消費する
    ため見出しの折り畳みは誤爆しないが、**ボタンどうしの隙間（4px）は見出しの背景として
    振る舞う**（docs/advance_table_plan.md §3.1、docs/panel_metric_column_plan.md §3.2）。"""

    def __init__(self, text: str, expanded: bool = True,
                 right_widgets: list[QWidget] | None = None):
        super().__init__()          # _ClickableRow が WA_StyledBackground を立てる
        self.setStyleSheet("background-color: #16324a;")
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
        for w in (right_widgets or []):
            h.addWidget(w)
        self.set_expanded(expanded)

    def set_expanded(self, expanded: bool):
        self._arrow.setText("▾" if expanded else "▸")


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
    sig_source_delete_requested = pyqtSignal(int)      # source_id を削除する要求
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
        self._outer_sizes_before_collapse: list[int] | None = None

        # プロジェクトパネル（並び順・展開状態・選択・スクロール位置はProjectTreeViewが持つ）
        self._project_metric_key: str = METRIC_PROG   # 行の右端に出すプロパティ（§4.3）

        # ロード済みパネル（並び順・展開状態・選択（＝ハイライト）・スクロール位置・
        # 表示プロパティのキーと候補は全てLoadedTreeViewが持つ、
        # docs/loaded_panel_treeview_plan.md §4.4）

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
        self._btn_project_metric = self._make_icon_button("ti-arrows-sort.svg", "Choose the value shown on each row")
        self._btn_project_metric.setEnabled(False)    # プロジェクトを開くまで無効（Advanceと同条件）
        self._btn_project_metric.clicked.connect(
            lambda: self._show_metric_menu(self._btn_project_metric, PROJECT_METRICS,
                                            self._project_metric_key, self._on_project_metric_picked))
        # Advanceは一覧表を開くのでテーブルアイコン。ラベルが消えるぶん機能名は
        # ツールチップの先頭に残す
        self._btn_advance = self._make_icon_button(
            "ti-table.svg", "Advance: list details for every source and tree")
        self._btn_advance.setEnabled(False)           # プロジェクトを開くまで無効
        self._btn_advance.clicked.connect(self.sig_advance_requested.emit)
        self._project_header = _GroupHeader(
            "Project", right_widgets=[self._btn_project_metric, self._btn_advance])
        self._project_header.clicked.connect(self._toggle_project_group)
        v.addWidget(self._project_header)

        body = self._make_project_body()          # 内側QSplitterは廃止（docs/project_panel_folder_plan.md §4.3）
        v.addWidget(body, stretch=1)

        self._project_group = container
        self._project_body = body
        return container

    def _make_project_body(self) -> QWidget:
        """プロジェクトグループの中身。`ProjectTreeView` 1つでSource/Treeの2フォルダを
        描く（行ウィジェット＋QScrollArea方式から置き換え、
        docs/project_panel_treeview_plan.md §4.2）。5本のシグナルをそのまま中継する。"""
        self._project_view = ProjectTreeView()
        self._project_view.sig_source_load_requested.connect(self.sig_source_load_requested)
        self._project_view.sig_tree_load_requested.connect(self.sig_tree_load_requested)
        self._project_view.sig_adjacent_load_requested.connect(self.sig_adjacent_load_requested)
        self._project_view.sig_tree_renamed.connect(self.sig_tree_renamed)
        self._project_view.sig_tree_unassign_requested.connect(self.sig_tree_unassign_requested)
        self._project_view.sig_context_menu_requested.connect(self._on_project_context_menu)
        return self._project_view

    def _on_project_metric_picked(self, key: str):
        """見出しの⇅メニューでプロジェクトパネルの表示プロパティを切り替える
        （docs/panel_metric_column_plan.md §4.3）。同じキーが選ばれたら何もしない
        （再構築を無駄に走らせない）。"""
        if key == self._project_metric_key:
            return
        self._project_metric_key = key
        self._project_view.set_metric_key(key)

    def update_project_sources(self, source_names: dict[int, str],
                                metrics: dict[int, dict[str, float | int | None]],
                                source_loaded: dict[int, bool]):
        """プロジェクトパネルのSource一覧を再構築する。project.jsonのキャッシュのみで描画する
        （プールは読まない）ため、未ロードでも値が出る。行の右端に出す値は見出しの⇅で
        選んだプロパティ（既定はProg.）に従う（docs/panel_metric_column_plan.md）。
        実体は`ProjectTreeView.set_sources`に委譲する（docs/project_panel_treeview_plan.md §4.2）。"""
        self._project_view.set_sources(source_names, metrics, source_loaded)

    def update_project_trees(self, tree_names: dict[int, str],
                              metrics: dict[int, dict[str, float | int | None]],
                              tree_loaded: dict[int, bool]):
        """プロジェクトパネルのTreeフォルダを再構築する。行の右端に出す値は
        プロジェクトパネル共通の選択（`_project_metric_key`）に従う ― 既定のProg.では
        個体に値が無いので空欄になる（docs/panel_metric_column_plan.md §1）。
        実体は`ProjectTreeView.set_trees`に委譲する（docs/project_panel_treeview_plan.md §4.2）。"""
        self._project_view.set_trees(tree_names, metrics, tree_loaded)

    def _on_project_context_menu(self, row_widget: QWidget, pos, is_source: bool, obj_id: int,
                                  loaded: bool):
        """`ProjectTreeView.sig_context_menu_requested`の受け皿。行の選択はビュー自身が
        済ませている（§1.3）ので、ここではメニューの組み立てだけを行う
        （旧`_on_project_row_context_menu`、docs/project_panel_treeview_plan.md §4.2）。"""
        kind = "source" if is_source else "tree"
        sig = self.sig_source_load_requested if is_source else self.sig_tree_load_requested
        on_rename = None if is_source else (
            lambda tid=obj_id: self._project_view.edit_tree_name(tid))
        on_unassign = None if is_source else (
            lambda i=obj_id: self.sig_tree_unassign_requested.emit(i))
        on_delete = None if not is_source else (
            lambda i=obj_id: self.sig_source_delete_requested.emit(i))
        self._show_load_menu(
            row_widget, pos, loaded,
            lambda load, s=sig, i=obj_id: s.emit(i, load),
            lambda: self.sig_adjacent_load_requested.emit(kind, obj_id),
            on_rename, on_unassign, on_delete)

    def _show_load_menu(self, row: QWidget, pos, loaded: bool, on_chosen, on_adjacent,
                         on_rename=None, on_unassign=None, on_delete=None):
        """行の右クリックメニュー（ロード / アンロード、§11.2 ＋ 隣接一括ロード、
        docs/adjacent_load_plan.md §3.3 ＋ 個体の改名、docs/rename_tree_plan.md §3.1 ＋
        個体を未分類に戻す、docs/unassign_tree_plan.md §3.1）。
        「隣接ソース・個体もロード...」は追加ロードなのでロード済みの行でも意味があり、
        常に出す。「名前を変更」は on_rename が渡されたときだけ（＝個体行だけ）出す。
        `on_unassign` を渡した行（個体行のみ）には区切り線と「未分類に戻す」を足す
        （docs/unassign_tree_plan.md §3.1）。破壊的な操作なので最後に置く。
        `on_delete` を渡した行（ソース行のみ）も同様に「Delete Source」を足す（v3 §5.8）。
        全点未分類かどうかはここでは見ない（判定はMistApp側）。
        プロジェクトパネルとロード済みパネルの両方から呼ばれる（docs/unload_plan.md §4.3）。
        `row`はどちらのパネルでも`mapToGlobal`が使えれば良く、`QTreeView`のビューポートを
        渡しても動く（docs/loaded_panel_treeview_plan.md §4.3）。
        """
        menu = QMenu(self)
        act_load = menu.addAction("Unload" if loaded else "Load")
        act_adjacent = menu.addAction("Load Neighbors...")
        act_rename = None
        if on_rename is not None:
            menu.addSeparator()
            act_rename = menu.addAction("Rename")
        act_unassign = None
        if on_unassign is not None:
            menu.addSeparator()
            act_unassign = menu.addAction("Return to Unassigned")
        act_delete = None
        if on_delete is not None:
            menu.addSeparator()
            act_delete = menu.addAction("Delete Source")
        chosen = menu.exec_(row.mapToGlobal(pos))
        if chosen is act_load:
            on_chosen(not loaded)
        elif chosen is act_adjacent:
            on_adjacent()
        elif act_rename is not None and chosen is act_rename:
            on_rename()
        elif act_unassign is not None and chosen is act_unassign:
            on_unassign()
        elif act_delete is not None and chosen is act_delete:
            on_delete()

    # ──────────────────────────────────────
    # ロード済みパネル（§11.2: eye/lock/色/リネーム/ハイライト）
    # ──────────────────────────────────────

    def _make_loaded_group(self) -> QWidget:
        container = QWidget()
        v = QVBoxLayout(container)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self._btn_loaded_metric = self._make_icon_button("ti-arrows-sort.svg", "Choose the value shown on each row")
        self._btn_loaded_metric.setEnabled(False)     # ロード済み0件では無効（Advanceと同条件）
        self._btn_loaded_metric.clicked.connect(
            lambda: self._show_metric_menu(self._btn_loaded_metric, self._loaded_view.metric_specs,
                                            self._loaded_view.metric_key, self._on_loaded_metric_picked))
        self._btn_loaded_advance = self._make_icon_button(
            "ti-table.svg", "Advance: list measured values for loaded sources and trees")
        self._btn_loaded_advance.setEnabled(False)           # ロード済み0件では無効
        self._btn_loaded_advance.clicked.connect(self.sig_loaded_advance_requested.emit)
        self._loaded_header = _GroupHeader(
            "Loaded", right_widgets=[self._btn_loaded_metric, self._btn_loaded_advance])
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
        self._btn_unload_all = QPushButton("Unload All")
        # アイコンはテキストの左（Qt既定の並び）。assets/download-x.svg は自作 ―
        # Tablerのdownloadのトレイはそのまま、矢印を×に差し替えたもの
        self._btn_unload_all.setIcon(_load_svg_icon("download-x.svg", QColor("#ddd"), size=16))
        self._btn_unload_all.setIconSize(QSize(16, 16))
        self._btn_unload_all.setStyleSheet("spacing: 6px;")   # アイコンと文字の間隔（LeftPanelと同値）
        self._btn_unload_all.setFocusPolicy(Qt.NoFocus)
        self._btn_unload_all.setEnabled(False)
        self._btn_unload_all.clicked.connect(self.sig_unload_all_requested.emit)
        btn_layout.addWidget(self._btn_unload_all)
        bv.addWidget(btn_row)
        v.addWidget(body, stretch=1)

        self._loaded_group = container
        self._loaded_body = body
        return container

    def _make_loaded_body(self) -> QWidget:
        """ロード済みグループの中身。`LoadedTreeView` 1つでSource/Treeの2フォルダ＋
        eye/lock/色見本/名前/値を描く（行ウィジェット＋QScrollArea方式から置き換え、
        docs/loaded_panel_treeview_plan.md §4.3）。10本のシグナルをそのまま中継し、
        右クリックだけ`_on_loaded_context_menu`で受ける。"""
        self._loaded_view = LoadedTreeView()
        self._loaded_view.sig_source_visibility.connect(self.sig_source_visibility)
        self._loaded_view.sig_tree_visibility.connect(self.sig_tree_visibility)
        self._loaded_view.sig_source_lock_changed.connect(self.sig_source_lock_changed)
        self._loaded_view.sig_tree_lock_changed.connect(self.sig_tree_lock_changed)
        self._loaded_view.sig_source_color_changed.connect(self.sig_source_color_changed)
        self._loaded_view.sig_tree_color_changed.connect(self.sig_tree_color_changed)
        self._loaded_view.sig_source_highlighted.connect(self.sig_source_highlighted)
        self._loaded_view.sig_tree_highlighted.connect(self.sig_tree_highlighted)
        self._loaded_view.sig_all_visible.connect(self.sig_all_visible)
        self._loaded_view.sig_tree_renamed.connect(self.sig_tree_renamed)
        self._loaded_view.sig_context_menu_requested.connect(self._on_loaded_context_menu)
        return self._loaded_view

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
        """ロード済みが0件なら下部の「Unload All」と見出しの「Advance」・⇅を無効化する。
        3つとも有効条件が同じなので1箇所にまとめる（docs/loaded_advance_table_plan.md §4.2、
        docs/panel_metric_column_plan.md §4.4）。"""
        enabled = self._loaded_view.row_count() > 0
        self._btn_unload_all.setEnabled(enabled)
        self._btn_loaded_advance.setEnabled(enabled)
        self._btn_loaded_metric.setEnabled(enabled)

    def _make_icon_button(self, icon_filename: str, tooltip: str) -> QPushButton:
        """見出しの右端に並べるアイコンボタン（⇅＝表示プロパティ選択、
        テーブル＝Advance、docs/panel_metric_column_plan.md §4.3）。
        22x18の固定サイズ ― 見出しの高さを変えないため（§3.1）。"""
        btn = QPushButton()
        btn.setIcon(_load_svg_icon(icon_filename, QColor("#ccc"), size=14))
        btn.setIconSize(QSize(14, 14))
        btn.setFixedSize(22, 18)
        btn.setFocusPolicy(Qt.NoFocus)      # 「Unload All」と同じ作法
        btn.setStyleSheet("padding: 0;")
        btn.setToolTip(tooltip)
        return btn

    def _show_metric_menu(self, btn: QPushButton, specs, current_key: str, on_pick):
        """プロパティ選択メニュー。排他チェックで現在の選択が見える
        （docs/panel_metric_column_plan.md §4.3）。"""
        menu = QMenu(btn)
        menu.setToolTipsVisible(True)       # 値の出所をツールチップで出すため
        group = QActionGroup(menu)
        group.setExclusive(True)
        for spec in specs:
            act = menu.addAction(spec.label)
            act.setCheckable(True)
            act.setChecked(spec.key == current_key)
            act.setToolTip(spec.tooltip)
            group.addAction(act)
            act.triggered.connect(lambda _checked=False, k=spec.key: on_pick(k))
        menu.exec_(btn.mapToGlobal(btn.rect().bottomLeft()))   # _show_palette_popupと同じ出し方

    def _update_loaded_metric_tooltip(self):
        """ロード済み⇅ボタンのツールチップを、`LoadedTreeView`が持つキー・候補から更新する
        （キー・候補の持ち主をビューへ移したことに伴う、docs/loaded_panel_treeview_plan.md §4.4）。"""
        spec = metric_spec(self._loaded_view.metric_specs, self._loaded_view.metric_key)
        self._btn_loaded_metric.setToolTip(f"Choose the value shown on each row (now: {spec.label})")

    def _on_loaded_metric_picked(self, key: str):
        """見出しの⇅メニューでロード済みパネルの表示プロパティを切り替える
        （docs/panel_metric_column_plan.md §4.3）。プロジェクト側の選択とは独立している。
        同じキーが選ばれたら何もしない。"""
        if key == self._loaded_view.metric_key:
            return
        self._loaded_view.set_metric_key(key)
        self._update_loaded_metric_tooltip()

    def update_loaded_sources(self, source_names: dict[int, str], source_colors: dict[int, list[float]],
                               metrics: dict[int, dict[str, float | int | None]],
                               source_locked: dict[int, bool],
                               source_visible: dict[int, bool] | None = None):
        """ロード済みパネルのSourceフォルダ（未分類プール）を再構築する。

        source_names にはロード済みのソースだけを渡すこと（呼び出し側でフィルタ済みの前提）。
        並び順・表示プロパティは`LoadedTreeView`自身が持つ状態に従う
        （docs/loaded_panel_folder_plan.md §4.5・§4.6、docs/loaded_panel_treeview_plan.md §4.3）。
        実体は`LoadedTreeView.set_sources`に委譲する。
        """
        self._loaded_view.set_sources(source_names, source_colors, metrics, source_locked,
                                       source_visible)
        self._update_loaded_buttons_enabled()

    def update_loaded_trees(self, tree_names: dict[int, str], tree_colors: dict[int, list[float]],
                             metrics: dict[int, dict[str, float | int | None]],
                             tree_locked: dict[int, bool], tree_visible: dict[int, bool] | None = None):
        """ロード済みパネルのTreeフォルダ（個体プール）を再構築する。

        tree_names にはロード済みの個体だけを渡すこと（呼び出し側でフィルタ済みの前提）。
        並び順は選択中のプロパティに個体の値が無いとき（既定のProg.など）は名前キーに
        固定され、向きだけ`LoadedTreeView`のソート状態に従う
        （docs/loaded_panel_folder_plan.md §5.1、docs/panel_metric_column_plan.md §1）。
        実体は`LoadedTreeView.set_trees`に委譲する。
        """
        self._loaded_view.set_trees(tree_names, tree_colors, metrics, tree_locked, tree_visible)
        self._update_loaded_buttons_enabled()

    def update_loaded(self, source_args: tuple, tree_args: tuple):
        """ロード済みパネルのSource/Tree両フォルダを1回の`refresh()`でまとめて再構築する。

        `source_args`/`tree_args`はそれぞれ`update_loaded_sources`/`update_loaded_trees`と
        同じ5つ組（names, colors, metrics, locked, visible）。`update_loaded_sources`→
        `update_loaded_trees`と2回呼ぶとモデルの全再構築が2回走るため、両方を続けて更新する
        呼び出し元はこちらを使う（実体は`LoadedTreeView.set_pools`、
        docs/loaded_panel_stale_args_plan.md §5.3）。
        """
        self._loaded_view.set_pools(source_args, tree_args)
        self._update_loaded_buttons_enabled()

    def set_highlight(self, source_id: int | None, tree_id: int | None):
        """外部（Identify）からハイライト対象を設定する。実体は`LoadedTreeView.set_highlight`
        に委譲する ―― シグナルは出さず、選択の変更として同期する
        （source/treeは排他で、該当行が畳んだフォルダの中にあれば先に開いて上端まで
        スクロールする、docs/identify_scroll_plan.md、docs/loaded_panel_treeview_plan.md §4.3）。
        """
        self._loaded_view.set_highlight(source_id, tree_id)

    def set_advance_enabled(self, enabled: bool):
        """Advanceボタンと見出しの⇅ボタンの有効・無効（プロジェクト未オープン時は無効、
        §4.5。名前はAdvanceだけを指しているが、⇅の面倒もここで見る、
        docs/panel_metric_column_plan.md §4.6の8）。"""
        self._btn_advance.setEnabled(enabled)
        self._btn_project_metric.setEnabled(enabled)

    def set_loaded_distance_available(self, available: bool):
        """直近のC2C結果があるかを受け取る（main.pyが行を作り直す直前に呼ぶ、
        docs/c2c_panel_metric_plan.md §4.2）。実体は`LoadedTreeView.set_distance_available`
        に委譲する（無くなったのに「距離」を選んでいたらそちらでProg.に戻す、
        docs/loaded_panel_treeview_plan.md §4.4）。
        """
        self._loaded_view.set_distance_available(available)
        self._update_loaded_metric_tooltip()

    def _on_loaded_context_menu(self, viewport: QWidget, pos, is_source: bool, obj_id: int):
        """`LoadedTreeView.sig_context_menu_requested`の受け皿。ビュー側は選択を動かして
        いない（ロード済みパネルのハイライトは3Dビューと連動するため、docs/unload_plan.md §3.2）
        ので、ここでも選択には触らずメニューの組み立てだけを行う
        （旧`_on_loaded_row_context_menu`、docs/loaded_panel_treeview_plan.md §4.3）。
        """
        kind = "source" if is_source else "tree"
        sig = self.sig_source_load_requested if is_source else self.sig_tree_load_requested
        on_rename = None if is_source else (
            lambda tid=obj_id: self._loaded_view.edit_tree_name(tid))
        on_unassign = None if is_source else (
            lambda i=obj_id: self.sig_tree_unassign_requested.emit(i))
        on_delete = None if not is_source else (
            lambda i=obj_id: self.sig_source_delete_requested.emit(i))
        self._show_load_menu(
            viewport, pos, True,
            lambda load, s=sig, i=obj_id: s.emit(i, load),
            lambda: self.sig_adjacent_load_requested.emit(kind, obj_id),
            on_rename, on_unassign, on_delete,
        )
