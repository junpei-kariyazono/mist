# ロード済みパネルの Advance テーブル

「ロード済み」グループの見出し右端にも `Advance` ボタンを置き、**いまメモリに載っている**
ソース（未分類プール）と個体（個体プール）を精査するテーブルビューを開けるようにする計画。
表示するのはプールの**実測値**（点数・bbox の寸法と中心）で、行からは**表示 / 非表示**を
切り替えられる。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）には一切触らない。** `.npy` も開かない。
  読むのは `TreeStore.loaded_sources` / `loaded_trees` の `xyz`（既にメモリにある配列）と
  `view_state` の表示フラグだけである
- 表示 / 非表示の実処理は 1 行も新規に書かない。`main.py` の既存ハンドラ
  （`_on_source_visibility` / `_on_tree_visibility`）をそのまま再利用する

`docs/advance_table_plan.md` §5 では「`Advance` を『ロード済み』グループにも付ける」を
**一度却下している**（「2 つ置くと同じ表が 2 系統になる」）。今回これを覆す根拠は §1.1 に書く。
同 §8「将来の余地」には「`ロード済み` グループにも同種のテーブル（現在のメモリ使用量の
実測つき）」が挙がっており、本計画はその行の実装である。

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| ボタンの位置 | 「ロード済み」グループ見出し（`_GroupHeader`）の**右端**。ラベルは `Advance`（プロジェクト側と同じ） |
| ボタンの見た目 | テキスト `Advance`。**高さ 18px 固定**（見出しの高さを変えないため、§3.1） |
| ボタンの有効・無効 | ロード済みが 0 件なら**無効**。`_update_loaded_buttons_enabled` が「すべてアンロード」と一緒に面倒を見る（`main.py` からの API は増やさない、§4.2） |
| ウィンドウ形式 | **モーダル**（`QDialog.exec_`）。既存 3 ダイアログと同じ作法 |
| タブ構成 | `QTabWidget` で **Source タブ / Tree タブ**。タブ名に件数を出す（`Source (3)`） |
| 列 | ● eye / Name / 点数 / ΔX(m) / ΔY(m) / ΔZ(m) / X / Y（**両タブで同一**、§4.4） |
| 点数の意味 | **プールの実点数**（`len(pool.xyz)`）。ソース＝未分類点、個体＝全点 |
| Δ の意味 | **プール xyz の min/max から実測**した bbox の辺長。X / Y はその中心座標 |
| 目録の bbox は使わない | 目録の bbox は「ソース全点」の範囲で、未分類点だけの実際の広がりとは別物（§1.2） |
| 行の操作 | **表示 / 非表示（eye）のみ**。ロード・アンロード・ロック・色は載せない（§5） |
| 表示切替の実行者 | ダイアログはシグナルを出すだけ。実処理は `main.py` の既存ハンドラ |
| 切替後のパネル同期 | `main.py` 側で `_refresh_source_panel` / `_refresh_tree_panel` を呼び、パネルの eye を合わせる（§4.5 の落とし穴 3） |
| 行データの算出 | **`core/object_table.py` に純関数を 1 本追加**。`TreeStore` も Qt も import しない（`xyz` の dict と名前の dict だけを受ける、§4.3） |
| ダイアログへの渡し方 | `TreeStore` は渡さず、**算出済みの行と表示フラグを渡す**（実測に時間がかかるので `main.py` が busy ダイアログの中で組む、§4.5） |
| 並べ替え | 列見出しクリック。数値列は既存の `_NumItem` を import して使う（定義を 2 つにしない） |
| 既定の並び | ソースは `source_id` 昇順、個体は `tree_id` 昇順 |
| 列幅・ソート・ウィンドウサイズの永続化 | **しない**（このリポジトリは `QSettings` を使っていない） |

### 1.1 「2 系統になる」を覆す根拠

同じ表が 2 つになるのではなく、**見ているものが違う**。

| | プロジェクトの Advance | ロード済みの Advance |
|---|---|---|
| 対象 | 目録に載っている全件（未ロード含む） | いまメモリにあるプールだけ |
| 情報源 | `revs/<rev>.json` のキャッシュ | `SourcePool.xyz` / `TreePool.xyz` の実配列 |
| 点数 | `n_points` / `n_points - n_assigned`（**保存済みの値**） | `len(pool.xyz)`（**未保存の編集を含む現在値**） |
| Δ | ソース全点の bbox | 未分類点だけ／個体だけの実測 bbox |
| 操作 | ロード / アンロード / 隣接ロード | 表示 / 非表示 |
| 使う場面 | 「次に何を開くか」 | 「いま開いているものが妥当か」 |

列が重なって見えるのは `Name` だけで、同じ列名（`点数`・`ΔX`）でも**値の出所も意味も違う**。
とくに `点数` は、未保存の `pending` があるソースで両者が食い違う（プロジェクト側はディスクの
`n_assigned` 由来、ロード済み側は `load_source` が `pending` を適用したあとのプール長）。
**この差そのものが「まだ保存していない」ことの目視確認になる。**

### 1.2 目録の bbox を使わない理由

`SourceEntry.bbox` はインポート時に確定するソース全点の範囲で、以後**更新されない**。
分類が進んで未分類点が疎らに残った状態でも bbox は初期のタイル全体のままなので、
「いま画面に出ている未分類点がどれだけの範囲に散っているか」は目録からは分からない。
ロード済みパネルはメモリの実体を映す窓なので、ここは実測でなければ意味がない。

個体側も同じで、点の移動（§7.2）を繰り返した個体の目録 bbox は**最後に保存した世代の値**である。
実測なら未保存の編集が即座に Δ に出る。**ΔZ は個体では樹高そのものなので、
並べ替えて異常値を探す使い方ができる。**

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 ロード済みグループの見出し

`ui/right_panel.py: _make_loaded_group`：

```python
        self._loaded_header = _GroupHeader("ロード済み")      # right_widget を渡していない
        self._loaded_header.clicked.connect(self._toggle_loaded_group)
```

`_GroupHeader` には `docs/advance_table_plan.md` §4.2 で `right_widget` 引数が既に開いている。
**`_GroupHeader` 側の変更は不要**で、呼び出し側でボタンを作って渡すだけでよい。

下部の「すべてアンロード」ボタンの有効・無効は、パネル自身が握っている:

```python
    def _update_unload_all_enabled(self):
        self._btn_unload_all.setEnabled(
            bool(self._loaded_source_rows) or bool(self._loaded_tree_rows))
```

`update_loaded_sources` / `update_loaded_trees` の末尾の 2 箇所から呼ばれる。
`Advance` の有効条件（ロード済みが 1 件以上）は**これと完全に同じ**なので、
`main.py` から呼ぶ公開 API（プロジェクト側の `set_advance_enabled` に相当するもの）は要らない。

### 2.2 表示 / 非表示の経路

| シグナル | ハンドラ | 中身 |
|---|---|---|
| `sig_source_visibility(sid, visible)` | `MistApp._on_source_visibility` | `store.set_source_visible` → 選択を捨てる → `_redraw` |
| `sig_tree_visibility(tid, visible)` | `MistApp._on_tree_visibility` | 同上 |

**どちらもパネルの再構築（`_refresh_*_panel`）を呼ばない。** パネルの eye から来た経路では
押した本人がトグル済みなので再構築が要らないためである。一方、
ヘッダの全表示 eye（`_on_source_all_visible`）は各行の eye を書き換える必要があるので
`_refresh_source_panel` を呼んでいる。**テーブルから来た経路は後者と同じ事情になる**（§4.5）。

`_clear_layout` は `widget.deleteLater()` を使うので、シグナル配送中にパネルを作り直しても
安全である（その場で C++ オブジェクトが消えることはない）。

### 2.3 プールとその中身（`core/tree_store.py`）

```python
@dataclass
class SourcePool:   xyz: (M,3) float64;  local_id: (M,) int32
@dataclass
class TreePool:     xyz: (K,3) float64;  source_id: (K,) uint16;  local_id: (K,) int32
```

- `store.loaded_sources: dict[int, SourcePool]` / `store.loaded_trees: dict[int, TreePool]`
- `store.view_state["source_visible"] / ["tree_visible"]: dict[int, bool]`
- 名前は `store.source_names`（拡張子つき）/ `store.tree_names`
- `pool_xyz(key)` / `pool_len(key)` は `PoolKey` タプルを取る。今回は dict を直接回すほうが素直

**0 点のプールは実在する。** 全点が個体へ移ったソースをロードすると `M == 0` になり、
0 点の個体も目録に残りうる（v3 §11）。`xyz.min(axis=0)` は空配列で `ValueError` を投げる（§3.3）。

### 2.4 既存の Advance テーブルから再利用できる部品

`ui/advance_table_dialog.py` の `_NumItem`（数値ソート用セル）と `_TABLE_STYLE`
（ダークテーマ）は**そのまま使える**。アンダースコア付きの名前を `ui/` の別モジュールから
import するのは既に前例がある（`advance_table_dialog` が `adjacent_load_dialog._MEMORY_WARN_BYTES`
を import している）。**定義を 2 つに増やさないこと。**

`core/object_table.py` の `SOURCE_BYTES_PER_POINT` / `TREE_BYTES_PER_POINT` と `format_bytes`
も再利用する。ただし**ロード済み側では「推定」ではなく実測の点数に掛けるので、
下部の要約は「約」ではなく実メモリに近い値になる**（Python オブジェクト分と `clip_mask`
1 byte/点は依然含まないので、表記は「約」のままにする、§6）。

### 2.5 その他

- `main.py` の `_dialog_parent()` は `QApplication.activeModalWidget() or self`。
  今回のテーブルを開く前にはモーダルが無いので、busy ダイアログの親はメインウィンドウになる
- `_show_busy` は `QProgressDialog` を `show()` して `processEvents()` まで済ませて返す。
  呼び出し側が `close()` する作法（既存の呼び出しはすべてそう）

---

## 3. 実測した挙動

`QT_QPA_PLATFORM=offscreen` の PyQt5 と numpy で、実装前に確かめた事実。

### 3.1 見出しにボタンを足しても高さは変わらない

| 見出し | `sizeHint().height()` |
|---|---|
| 現行の「ロード済み」 | 34 px |
| ＋ `setFixedHeight(18)` のボタン | 34 px |
| ＋ 高さを固定しないボタン | 34 px |
| 現行の「プロジェクト」（比較用） | 34 px |

`docs/advance_table_plan.md` §3.2 は同じ測定を 33px / 29px と記録している。**環境（Qt の
ビルドと既定フォント）で絶対値も、高さを固定しない場合の増減も変わる**ということなので、
「18px 固定なら見出しの高さは変わらない」という**規則のほうを踏襲する**。
`_set_group_expanded` が折り畳み時に `header.sizeHint().height()` を使うため、
ここが変わると折り畳んだ見出しの見た目が変わる。

### 3.2 プールの min/max の所要時間

`(N,3) float64` に対する `xyz.min(axis=0)` ＋ `xyz.max(axis=0)`:

| 点数 | 時間 |
|---|---|
| 10 万 | 4.7 ms |
| 100 万 | 44.6 ms |
| 500 万 | 229.8 ms |

**ソース数本で 1 秒に届きうる。** テーブルを開く前に `_show_busy("集計中...")` を出す
（§4.5）。行を組むのは開くときの 1 回だけで、eye を押しても組み直さない（プールは変わらない）。

### 3.3 空のプールで min/max は落ちる

```
np.empty((0,3)).min(axis=0)
→ ValueError: zero-size array to reduction operation minimum which has no identity
```

0 点のプールは実在する（§2.3）ので、**サイズ・中心はすべて `0.0` を返す**こと。

### 3.4 セルウィジェット（eye）を並べたときの構築時間

`setCellWidget` で `_EyeToggle` を 1 列置き、残り 7 列を `QTableWidgetItem` にした場合:

| 行数 | 構築時間 | 行高 |
|---|---|---|
| 50 | 30.1 ms | 25 px |
| 200 | 36.3 ms | 25 px |
| 1000 | 205.1 ms | 25 px |

`docs/advance_table_plan.md` §3.5 のアイテムのみ（1000 行で 17ms）より 1 桁重いが、
**ロード済みの行数はメモリに載る数が上限**なので実用上は問題ない。仮想化は要らない。

### 3.5 ソートしてもセルウィジェットは行に付いて動く

名前列で昇順ソートしたとき、各行の `cellWidget` は行と一緒に移動した（`c/a/b` →
`a/b/c` で eye も対応どおり）。`docs/advance_table_plan.md` §3.4 と同じ結果である。
ただしこれに寄りかからず、**クロージャは行番号ではなく `source_id` / `tree_id` で束縛する**。

---

## 4. ファイル別の変更

```
ui/right_panel.py           変更（見出しへのボタン、シグナル1本、_update_unload_all_enabled の改名）
ui/loaded_table_dialog.py   新規（テーブルビュー本体）
core/object_table.py        変更（LoadedRow と build_loaded_rows を追加）
main.py                     変更（配線、_on_loaded_advance_requested、_on_object_visibility_requested）
tests/test_object_table.py  変更（build_loaded_rows のテストを追加）
CLAUDE.md / README.md / docs/data_structure.md   変更（説明の追記）
```

`ui/advance_table_dialog.py` と `core/adjacency.py` は**触らない**。
`docs/advance_table_plan.md` も**触らない**（実装済みの計画書に事後の追記はしない、
`docs/unassign_tree_plan.md` と同じ作法）。

### 4.1 `core/object_table.py` — 行データの算出（追加）

冒頭の docstring を「目録から組み立てる」から「**Advance テーブル群**が並べる 1 行ぶんの値を
組み立てる」に広げ、目録由来（`build_source_rows` / `build_tree_rows`）と
**プール由来**（`build_loaded_rows`）の 2 系統があることを書く。
「`.npy` を一切開かない」「Qt を import しない」という性質は**どちらも変わらない**。

```python
@dataclass(frozen=True)
class LoadedRow:
    """ロード済みテーブルの1行（docs/loaded_advance_table_plan.md §4.1）。

    値はすべてメモリ上のプールの実測で、目録の値は一切混ざらない。未保存の編集は
    プールに反映済みなので、この行はディスクではなく「いまの状態」を表す（§1.1）。
    """
    ident: int           # source_id または tree_id
    name: str            # 目録の名前（ソースは拡張子つき。stemにするのはui側）
    n_points: int        # len(pool.xyz)。ソース=未分類点、個体=全点
    size_x: float        # 実測bboxの辺長(m)。0点のプールでは 0.0
    size_y: float
    size_z: float
    center_x: float      # 実測bboxの中心(m)。0点のプールでは 0.0
    center_y: float


def build_loaded_rows(pool_xyz: dict[int, np.ndarray],
                      names: dict[int, str]) -> list[LoadedRow]:
    """ロード済みプールをLoadedRowへ畳む（ident昇順）。

    `pool_xyz` は {source_id: SourcePool.xyz} または {tree_id: TreePool.xyz}。
    TreeStore もQtも受け取らないので、小さなndarrayを手で組めばテストできる。

    0点のプールでは min/max が ValueError になる（§3.3）ため、サイズ・中心は 0.0 とする。
    `names` に無い ident は `f"#{ident}"` にフォールバックする（落とさない）。
    """
```

- `numpy` の import をこのモジュールに足す（現状は無い）
- `_size_and_center` は `BBox`（タプルのタプル）を取る既存ヘルパーなので、
  `((lo[0],lo[1],lo[2]), (hi[0],hi[1],hi[2]))` を組んで**そのまま使い回す**か、
  `float(...)` へ落としてから同じ式を書く。**どちらでもよいが式を 2 つ書かないこと**
- `min` / `max` は `xyz.min(axis=0)` / `xyz.max(axis=0)` の 2 パス。
  1 パスへの最適化はしない（§3.2 の実測で足りる）

### 4.2 `ui/right_panel.py` — 見出しへのボタンと有効・無効

`_make_loaded_group` の冒頭:

```python
        self._btn_loaded_advance = QPushButton("Advance")
        self._btn_loaded_advance.setFixedHeight(18)          # 見出しの高さを変えない（§3.1）
        self._btn_loaded_advance.setFocusPolicy(Qt.NoFocus)
        self._btn_loaded_advance.setEnabled(False)           # ロード済み0件では無効
        self._btn_loaded_advance.setToolTip("ロード済みのソース・個体の実測値を一覧する")
        self._btn_loaded_advance.setStyleSheet("padding: 0 6px;")
        self._btn_loaded_advance.clicked.connect(self.sig_loaded_advance_requested.emit)
        self._loaded_header = _GroupHeader("ロード済み",
                                            right_widget=self._btn_loaded_advance)
```

`_update_unload_all_enabled` を **`_update_loaded_buttons_enabled` に改名**し、2 つのボタンを
まとめて面倒を見る。呼び出し側は `update_loaded_sources` / `update_loaded_trees` の
末尾 2 箇所だけ（`grep` で確認済み）。

```python
    def _update_loaded_buttons_enabled(self):
        """ロード済みが0件なら下部の「すべてアンロード」と見出しの「Advance」を無効化する。
        どちらも有効条件が同じなので1箇所にまとめる（docs/loaded_advance_table_plan.md §4.2）。"""
        enabled = bool(self._loaded_source_rows) or bool(self._loaded_tree_rows)
        self._btn_unload_all.setEnabled(enabled)
        self._btn_loaded_advance.setEnabled(enabled)
```

追加するシグナルは 1 本だけ。**公開 API（`set_*_enabled`）は増やさない。**

```python
    sig_loaded_advance_requested = pyqtSignal()   # 「ロード済み」見出しのAdvanceボタン
```

プロジェクト側の `sig_advance_requested` / `set_advance_enabled` は**改名しない**。
対称にならないが、動いているコードに触れて得るものが無いためである
（新しい方の名前を明示的にして区別する）。

### 4.3 `ui/loaded_table_dialog.py`（新規）

```
┌ Advance（ロード済み）──────────────────────────────────┐
│ ┌ Source (3) ┬ Tree (12) ┐                             │
│ │👁 Name       点数     ΔX(m) ΔY(m) ΔZ(m)   X       Y  │
│ │👁 tile_01    251.0K   98.2  99.7   28.4  1250.0 830.0│
│ │🚫 tile_02    4.9M     100.0 100.0  31.2  1350.0 830.0│
│ └────────────────────────────────────────────────────┘ │
│ ソース 3 件（表示 2 件）/ 個体 12 件（表示 12 件）        │
│ ・ ロード済み点数 5.4M pt ・ 実メモリ 約 152.3 MB        │
│                                                [閉じる] │
└────────────────────────────────────────────────────────┘
```

コンストラクタは `TreeStore` を取らない。

```python
    def __init__(self, parent,
                 source_rows: list[LoadedRow], tree_rows: list[LoadedRow],
                 source_visible: dict[int, bool], tree_visible: dict[int, bool]):
```

- 行の算出に時間がかかる（§3.2）ので、**組むのは `main.py` が busy ダイアログの中で行う**
- モーダルなので開いている間にプールは変わらない。`store` を持ち続ける理由が無い
- 表示フラグは**開いた時点の値をコピーして自分で持つ**（`dict(source_visible)`）。
  以後どちらが真かで迷わないよう、押されたら自分の写しも更新する

#### 列（Source / Tree で共通、1 つのビルダで両方を作る）

| 列 | 中身 | ソート |
|---|---|---|
| （eye） | `_EyeToggle`（セルウィジェット）。ツールチップ「表示 / 非表示」 | 対象外 |
| Name | ソースは `Path(name).stem`、個体は `name` そのまま | 文字列 |
| 点数 | `format_point_count(n_points)` | `n_points` |
| ΔX(m) / ΔY(m) / ΔZ(m) | `f"{size_*:.1f}"` | 数値 |
| X / Y | `f"{center_*:.1f}"` | 数値 |

```python
_COLUMNS = ["", "Name", "点数", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y"]
```

- `setEditTriggers(QAbstractItemView.NoEditTriggers)` / `SelectRows` /
  `setAlternatingRowColors(True)` / `_TABLE_STYLE` は既存テーブルと同じ
- `setSortingEnabled(True)` は**行を入れ終えてから**立てる（Qt の定石）
- `resizeColumnsToContents()` → `resizeRowsToContents()` →
  `horizontalHeader().setStretchLastSection(False)`
- 初期サイズ `resize(760, 520)`（列が 8 本なので既存の 1000px より狭くてよい）

#### eye セル

```python
    def _make_eye_cell(self, kind: str, ident: int, visible: bool) -> QWidget:
        """行左端のeye。クロージャは行番号ではなくIDで束縛する（§3.5）。"""
        cell = QWidget()
        h = QHBoxLayout(cell)
        h.setContentsMargins(0, 0, 0, 0)
        eye = _EyeToggle(checked=visible)
        eye.setToolTip("表示 / 非表示")
        eye.toggled.connect(
            lambda checked, k=kind, i=ident: self._on_eye_toggled(k, i, checked))
        h.addWidget(eye, alignment=Qt.AlignCenter)
        return cell

    def _on_eye_toggled(self, kind: str, ident: int, visible: bool):
        (self._source_visible if kind == "source" else self._tree_visible)[ident] = visible
        self.sig_visibility_requested.emit(kind, ident, visible)
        self._update_summary()      # シグナルは直結なので戻った時点で反映済み
```

`_EyeToggle` は `ui.widgets` から import する（パネルと同じ見た目にするため。新しく
チェックボックスを作らない）。

#### シグナル

```python
    sig_visibility_requested = pyqtSignal(str, int, bool)   # (kind, ident, 表示)
```

`kind` は `"source"` / `"tree"` で、既存の `sig_adjacent_load_requested` と同じ語彙にそろえる。

#### 要約ラベル

```
ソース N 件（表示 n 件）/ 個体 M 件（表示 m 件） ・ ロード済み点数 X pt ・ 実メモリ 約 Y
```

`実メモリ` は `n_points * SOURCE_BYTES_PER_POINT`（個体は `TREE_BYTES_PER_POINT`）の合計を
`format_bytes` で整形したもの。点数が実測なので**プロジェクト側の「全ロードで約」より確かな値**
だが、Python オブジェクト分と `clip_mask`（1 byte/点）は含まないので「約」は外さない（§6）。
`_MEMORY_WARN_BYTES` 超で赤字にするのはプロジェクト側と同じにする。

ボタンボックスは `閉じる` 1 つ（`QDialogButtonBox.Close`）。

### 4.4 `main.py`

#### 配線（`_setup_ui` のシグナル接続の並びに足す）

```python
        rp.sig_loaded_advance_requested.connect(self._on_loaded_advance_requested)
```

#### ダイアログを開く

```python
    def _on_loaded_advance_requested(self):
        """ロード済みパネル見出しの「Advance」から呼ばれる
        （docs/loaded_advance_table_plan.md §4.4）。

        行の算出はプールのmin/maxなので500万点で約230ms要る（同 §3.2）。
        テーブルを開く前にbusyを出し、組み終えてから閉じる。
        """
        busy = self._show_busy("集計中...")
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
                                 self.store.view_state["tree_visible"])
        dlg.sig_visibility_requested.connect(self._on_object_visibility_requested)
        dlg.exec_()

    def _on_object_visibility_requested(self, kind: str, ident: int, visible: bool):
        """(kind, ident) を既存の表示切替ハンドラへ振り分け、パネルのeyeも合わせる。

        パネル自身のeyeから来る経路（_on_source_visibility）はパネルを作り直さないが、
        テーブルから来た場合はパネルの行のeyeが古いままになるため、ここだけ再構築する
        （ヘッダの全表示eyeと同じ事情、docs/loaded_advance_table_plan.md §2.2）。
        """
        if kind == "source":
            self._on_source_visibility(ident, visible)
            self._refresh_source_panel()
        else:
            self._on_tree_visibility(ident, visible)
            self._refresh_tree_panel()
```

#### import

```python
from core.object_table import build_loaded_rows
from ui.loaded_table_dialog import LoadedTableDialog
```

`_dialog_parent` / `_show_busy` は既にある。**新しい busy やダイアログの親の仕組みは足さない。**

### 4.5 実装上の落とし穴

1. **0 点のプールで `min(axis=0)` が `ValueError`**（§3.3）。ソースは全点が個体へ移ると 0 点に、
   個体も 0 点で目録に残りうる（v3 §11）。サイズ・中心は `0.0` で返す
2. **`_NumItem` を使わないと数値列が文字列ソートで壊れる。** `900 pt` と `41.0K pt` の順序が
   入れ替わる（`docs/advance_table_plan.md` §3.3）。`ui.advance_table_dialog` から import し、
   **同じクラスをもう一度定義しない**
3. **テーブルから eye を押したときだけパネルを再構築する。**
   `_on_source_visibility` / `_on_tree_visibility` 自体は**変更しない**（パネルの eye から
   来る経路で自分を作り直すことになり、押した瞬間にウィジェットが差し替わる）。
   再構築を足すのは新しい `_on_object_visibility_requested` の側だけである
4. **eye のクロージャは `source_id` / `tree_id` で束縛する。** 行番号で束縛すると
   ソート後に別の対象が切り替わる（§3.5）
5. **`setSortingEnabled(True)` は行を入れ終えてから。** 入れながらだと並べ替えが走って
   行番号がずれる
6. **`_update_loaded_buttons_enabled` への改名は呼び出し 2 箇所と冒頭の関数一覧もあわせて直す**
7. **busy は `try/finally` で閉じる。** 途中で例外が出たときに掴んだままにしない
8. `Path` は `ui/loaded_table_dialog.py` でも import が要る（ソース名の `stem`）

### 4.6 ファイル冒頭のコメント（このリポジトリの慣習）

- `ui/right_panel.py` 冒頭
  - 枠図の「ロード済み」見出し行に `[Advance]` を書き足す
  - `[シグナル]` に `sig_loaded_advance_requested` を追加
  - `[内部処理]` の `_update_unload_all_enabled` を `_update_loaded_buttons_enabled` に直し、
    説明を「2 つのボタンをまとめて有効・無効にする」に更新
- `ui/loaded_table_dialog.py` は**新規なので冒頭に関数一覧を必ず書く**
  （`advance_table_dialog.py` と同じ体裁）
- `core/object_table.py` 冒頭の説明を「Advance テーブル群」に広げ、関数一覧に
  `build_loaded_rows` を追加
- `main.py` 冒頭の関数一覧に 2 本追加
  - `MistApp._on_loaded_advance_requested`：　ロード済みAdvanceテーブルを開く
  - `MistApp._on_object_visibility_requested`：　(kind, ident) を表示切替へ振り分けパネルも同期

### 4.7 ドキュメント

- `CLAUDE.md`
  - Architecture のツリーに `ui/loaded_table_dialog.py` を追加
  - `object_table.py` の項に 1 文: 「Also holds `LoadedRow` / `build_loaded_rows`, which measure
    the in-memory pools (点数 and bbox) instead of reading the catalog — same no-Qt, no-`.npy`
    property, different source of truth」
  - `right_panel.py` の項に 1 文: 「ロード済みグループの見出し右端にも `Advance` があり、
    `sig_loaded_advance_requested` を出す」
  - 新しい項 `loaded_table_dialog.py`: モーダル、プールの実測だけを読む、行の操作は eye のみ、
    表示切替は既存ハンドラへシグナルで委ねる、の 4 点
- `README.md` のディレクトリ構造に `loaded_table_dialog.py` を 1 行追加
- `docs/data_structure.md`
  - §11.1 の枠図の「ロード済み」見出しに `[Advance]` を足す
  - §11.2 のロード済みパネルの責務に 1 文:
    「見出しの `Advance` から、いまメモリにあるプールの実測値（点数・bbox の寸法と中心）を
    一覧するテーブルを開ける。行から表示 / 非表示を切り替えられる
    （`docs/loaded_advance_table_plan.md`）。プロジェクト側の `Advance` が目録の値を出すのに
    対し、こちらは未保存の編集を含む現在のプールを出す」

### 4.8 テスト（`tests/test_object_table.py` へ追加）

`tests/` は `core/` のみが対象。**GUI のテストは追加しない。**
`build_loaded_rows` に対して、小さな `np.ndarray` を手で組んで次を書く。

1. `ident` 昇順で返り、件数が入力どおり
2. `n_points` が `len(xyz)`
3. `size_*` / `center_*` が min/max どおり（例: 3 点から辺長と中心を手計算で検証）
4. **0 点のプール（`np.empty((0,3))`）でサイズ・中心が全部 `0.0`、例外が出ない**
5. `names` に無い ident が `#<ident>` になる
6. 空の dict で空リストが返る
7. 名前は**そのまま保持される**（拡張子を落とさない。stem にするのは ui 側）

既存ぶんが壊れていないことは `pytest tests/ -q` で確認する。

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| 既存の `AdvanceTableDialog` にモード引数を足して 1 つのクラスで両方を賄う | 情報源（目録 / プール）・列・操作・行の集合がすべて違い、`if mode == ...` が `__init__` から `_refresh_states` まで散る。共有したいのは `_NumItem` と `_TABLE_STYLE` だけで、それは import で済む |
| 目録の bbox をそのまま使う（`core/object_table.py` を無改造で再利用） | §1.2 のとおり、未分類点の実際の広がりも未保存の編集も映らない。プロジェクト側の表と値が同じになり、別に開く意味が消える |
| Δ と点数を `visible_indices`（clip_mask・Height Clip・eye 適用後）から出す | 「いま画面に出ている点」と厳密に一致する反面、Hide や高さスライダを触るたび、さらに**このテーブルで eye を切り替えるたび**に値が動く。精査のための基準値としては不安定すぎる。プール全体なら「ロードしているもの」という安定した基準になる |
| 行の操作にアンロードも載せる | ロード / アンロードの入口はプロジェクト側の Advance と行の右クリックに 1 本化されている。ロード済みの表にも置くと「どこからでもできる」が「どこから何ができるか分からない」に変わる。§8 に将来案として残す |
| 行にロック（鍵）と色も載せる | ロード済みパネルの行に既にあり、テーブルの目的（数値で比較して精査する）と関係がない。列が増えるほど横スクロールが要る |
| eye を `QTableWidgetItem` のチェックボックス（`Qt.ItemIsUserCheckable`）にして表示状態でもソートできるようにする | `itemChanged` が構築中にも飛ぶのでガードのフラグが要り、`_NumItem` の `_value` とチェック状態を手で同期させることになる。パネルと同じ `_EyeToggle` を置くほうが見た目も実装も素直。表示状態での並べ替えは要らない（§6） |
| モードレスにして 3D ビューを見ながら表示を切り替える | `docs/advance_table_plan.md` §5 と同じ理由。加えてこちらは**プールが変われば行の数値そのものが古くなる**（個体を作る・点を移す）ので、無効化と再計算の配線がプロジェクト側より重い。モーダルなら「開いている間プールは変わらない」が保証でき、行を作り直す経路が 1 つも要らない |
| ダイアログに `TreeStore` を渡して自分で行を組ませる（プロジェクト側と同じ形） | 実測に最大 1 秒近くかかる（§3.2）ので、busy を出せる呼び出し側で組むほうがよい。`store` を持たなければ「開いている間プールは変わらない」という前提がコードに現れる |
| `TreeStore` にプール bbox のキャッシュを持たせ、ロード・編集で無効化する | 無効化の漏れが即バグになる箇所（`create_tree` / `unassign_tree` / `_shrink_*`）が 4 つ以上ある。開くたびに 0.2 秒かけるほうが安い。§8 に残す |
| min/max を 1 パスに融合して速くする | 2 パスでもメモリ帯域律速で、削れるのはせいぜい半分。busy を出せば体感は変わらない |
| 行のダブルクリックでその bbox へカメラを寄せる | モーダルのままだと結果が見えない。モードレス化とセットの案なので §8 へ |
| 未保存（dirty）の列を Tree タブに足す | 今回の表の目的は「いま載っている点の形」を見ることで、保存状態はプロジェクト側の Advance に既にある。§8 に残す |
| 由来ソース数（`len(np.unique(pool.source_id))`）を Tree タブに足す | 実測できるし意味もあるが、今回要望された列ではない。`np.unique` がプールごとに O(K log K) 増える。§8 に残す |
| 「すべて表示 / すべて非表示」のボタンを下部に置く | パネルのセクションヘッダの eye が既に同じことをする（`sig_source_all_visible`）。テーブルを開いていても裏で押せる |
| プロジェクト側の `sig_advance_requested` を `sig_project_advance_requested` に改名して対称にする | 動いているコードと計画書の記述に触れて、得るのは名前の対称性だけ |
| 列の表示 / 非表示の切り替えを持つ | 列が 8 本しかない。横スクロールも出ない |

---

## 6. 意図的な妥協

- **Δ はプール全体の範囲で、Hide（`clip_mask`）や Height Clip は反映しない。**
  画面に出ている点の外接ではなく「ロードしている点の外接」である。§5 のとおり、
  基準値として安定していることを優先した
- **実メモリは `点数 × dtype 係数` のまま。** 点数が実測なのでプロジェクト側の見積もりより
  確かだが、`clip_mask`（1 byte/点）・`local_id` 以外の付随配列・Python オブジェクト分は
  含まない。表記は「約」を残す
- **表示状態では並べ替えられない**（eye はセルウィジェットでソート対象外、§5）
- **開いている間に外から表示状態が変わることは無い**（モーダル）。逆に、テーブルで切り替えた
  結果は裏のパネルと 3D ビューに即座に反映される
- **行は開いたときの 1 回しか組まない。** eye を押してもプールは変わらないので数値は動かない
- **`Name` 以外に個体を特定する列が無い**（ID も rev も出さない）。同名の個体を作れてしまう
  現状（`rename_tree_decisions.md` の持ち越し）では紛れうるが、それは個体名の一意性の話であって
  この表で解く問題ではない

---

## 7. 手動確認

パネル:

1. プロジェクト未オープンで起動 → ロード済み見出しの `Advance` が**無効**
2. プロジェクトを開いただけ（何もロードしない）→ まだ**無効**（「すべてアンロード」と同じ）
3. ソースを 1 つロード → 両ボタンが有効になる
4. すべてアンロード → 両ボタンが無効に戻る
5. 見出しの `Advance` を押す → テーブルが開き、**グループは折り畳まれない**
6. 見出しのタイトル部分を押す → 従来どおり折り畳まれ、折り畳んだ高さが従来と同じ
7. パネル幅を最小（180px）まで狭める → `Advance` とタイトルが重ならない
8. プロジェクト側の `Advance` が従来どおり開く（こちらは無変更）

テーブル:

9. Source タブにロード済みのソースだけ、Tree タブにロード済みの個体だけが出る。
   タブ名の件数が一致する。**未ロードのものは 1 行も出ない**
10. ソースの `点数` がパネルの `Prog.` と整合する（未分類点の実数）。個体の `点数` は全点
11. **個体を新しく作ってから開く** → 由来ソースの `点数` が減り、`ΔX/ΔY/ΔZ` も
    プロジェクト側の Advance（目録の値）と食い違う。保存後に開き直すと
    プロジェクト側の `未分類` が追いつく（§1.1 の確認）
12. `点数` の見出しをクリック → `900 pt` < `41.0K pt` < `128.0K pt` < `5.2M pt` の順になる
13. `ΔZ` でソート → 個体が樹高順に並ぶ。`ΔX` / `X` / `Y` も数値順、`Name` は文字列順
14. 並べ替えた後に eye を押す → **その行の対象**が消える（別のものが消えない、§3.5）
15. eye を押す → 3D ビューから消え、裏のロード済みパネルの同じ行の eye も**グレーになる**
16. もう一度押すと戻る。要約の「表示 n 件」が増減する
17. eye を押したあと選択（ポリゴン）が解除されており、Hide ボタンが無効になっている
18. 全点が個体に移ったソース（0 点）をロードして開く → `点数 0 pt`、`ΔX/ΔY/ΔZ/X/Y` が
    すべて `0.0` で、**落ちない**（§3.3）
19. 0 点の個体があるプロジェクトでも同じく落ちない
20. 500 万点級のソースを数本ロードして開く → `集計中...` が出てから表が開く（§3.2）
21. 個体を数百件ロードして開く → 体感で待たされない（§3.4）
22. `閉じる` → メインウィンドウに戻り、表示状態が 3D ビューとパネルに反映されている
23. テーブルを閉じてから開き直す → eye の状態が保たれている（`view_state` から読み直すため）

---

## 8. 将来の余地（今回はやらない）

- 行のダブルクリックでその bbox へカメラを寄せる（`ui/camera_fit.py` が既にある。
  モードレス化とセット）
- 行からのアンロード。プロジェクト側と入口が重複するので、置くなら「どちらか一方」を決める
- Tree タブに `未保存` 列と `由来ソース数`（`np.unique(pool.source_id)`）
- 実測の重心（`xyz.mean(axis=0)`）や Z の分位点。bbox より外れ値に強い
- 点密度（`点数 / (ΔX × ΔY)`）の列。薄すぎるタイル・濃すぎる個体の発見に効く
- `TreeStore` 側にプール bbox のキャッシュを持たせ、開くたびの再計算をやめる（§5）
- CSV への書き出し
- プロジェクト側と同じ「検索 / フィルタ欄」

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/loaded_advance_table_plan.md` に沿って
> ロード済みパネルの Advance テーブルを実装してください。
>
> 1. `core/object_table.py` に `LoadedRow` と `build_loaded_rows` を追加する（§4.1）。
>    **プールの `xyz` の dict と名前の dict だけを受け取り、`TreeStore` も Qt も
>    import しないこと。** 0 点のプールでは `min/max` が `ValueError` になるので
>    サイズ・中心を `0.0` にすること（§3.3）。冒頭の docstring と関数一覧も更新する。
> 2. `ui/right_panel.py` の `_make_loaded_group` で `Advance` ボタン（高さ 18px 固定）を作り、
>    `_GroupHeader("ロード済み", right_widget=...)` に渡す（§4.2）。
>    `sig_loaded_advance_requested` を追加し、`_update_unload_all_enabled` を
>    `_update_loaded_buttons_enabled` に改名して 2 つのボタンをまとめて有効・無効にする。
>    **`_GroupHeader` 自体は変更不要**（`right_widget` は既にある）。
>    **`main.py` から呼ぶ公開 API は増やさないこと。**
> 3. `ui/loaded_table_dialog.py` を新規作成する（§4.3）。`QDialog` + `QTabWidget` +
>    `QTableWidget` × 2 で、列は両タブ共通の
>    `["", "Name", "点数", "ΔX(m)", "ΔY(m)", "ΔZ(m)", "X", "Y"]`。
>    **`_NumItem` と `_TABLE_STYLE` は `ui.advance_table_dialog` から import し、
>    定義し直さないこと。** eye は `ui.widgets._EyeToggle` をセルウィジェットで置き、
>    クロージャは `source_id` / `tree_id` で束縛すること（§3.5）。
>    `setSortingEnabled(True)` は行を入れ終えてから立てること。
>    コンストラクタは `TreeStore` を取らず、算出済みの行と表示フラグを受け取ること。
>    表示切替は自分で実行せず `sig_visibility_requested(kind, ident, visible)` を出すこと。
> 4. `main.py` に `_on_loaded_advance_requested` と `_on_object_visibility_requested` を足し、
>    `rp.sig_loaded_advance_requested` を配線する（§4.4）。行の算出は `_show_busy("集計中...")`
>    の中で `try/finally` で行うこと。**`_on_source_visibility` / `_on_tree_visibility` 自体は
>    変更せず**、パネルの再構築は新しいハンドラの側だけで行うこと（§4.5 の 3）。
> 5. `tests/test_object_table.py` に §4.8 の 7 項目を追加する。GUI のテストは追加しない。
> 6. 各ファイル冒頭の構成図・関数一覧を更新する（§4.6）。新規ファイルには冒頭コメントを
>    必ず書くこと。
> 7. `CLAUDE.md` / `README.md` / `docs/data_structure.md` §11.1・§11.2 を更新する（§4.7）。
>    **`docs/advance_table_plan.md` と `ui/advance_table_dialog.py` は触らないこと。**
> 8. `pytest tests/ -q` が既存ぶんも含めて通ることと、`QT_QPA_PLATFORM=offscreen` での
>    ロード済み見出しの高さが現行と同じであることを確認して報告すること。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加・削除・改名した
> メソッドを必ず反映すること。コミットはしないこと。

---

## 追記：行右端にアンロードボタンを足す（docs/loaded_advance_unload_button_plan.md）

上の本文・実装プロンプトは「行の操作は表示/非表示（eye）のみ」「コンストラクタは
`TreeStore` を取らない（開いている間プールは変わらない）」という前提で書かれていたが、
`docs/loaded_advance_unload_button_plan.md` でこの表の各行に**アンロードボタン**を足し、
この前提のうち「プールは変わらない」を崩した。

- 崩れた前提は「可変の `store` を抱え込む」方向では埋めず、`unload_fn(kind, ident) ->
  bool`（コンストラクタの必須引数、`distance_fn` と同じ「返り値が要るのでコールバック」
  という理由）を1本持つだけにした。降りたかどうかは呼び出し側（`main.py`）に判定させ、
  このダイアログは「降りたら行を消す」だけを知っていればよい（§1 の判断はコールバック
  自体の設計、行を消す判断は同計画§6 参照）。
- 列に `操作`（末尾）を追加し、`_ActionDelegate`/`_ActionSpec`/`_IdentItem`/
  `_action_icon` を `ui.advance_table_dialog` からさらに import した — 数値セルの
  `_NumItem`/`_TABLE_STYLE` を共有していたのと同じ流儀（本文の §2.4 の対象が広がった）。
- アンロードに成功した行は `_remove_row` でテーブルと行リストから消える。この表は
  「いまメモリにあるプールの実測値」を見せるための表なので、降りた対象の行は本文が
  前提としていた「開いている間は不変」な情報ではなくなる（詳細は
  docs/loaded_advance_unload_button_plan.md §1・§6）。
- 行を消すとC2Cの距離列・対象コンボも古くなるため `_clear_c2c`/`_rebuild_c2c_combo` で
  同時に捨てる／組み直す。

本文中の「コンストラクタは `TreeStore` を取らない」「行の操作は表示/非表示（eye）のみ」
という記述は、いまは「表示/非表示（eye）と操作列のアンロードボタンの2つ」「`TreeStore`
そのものは今回も取らないが、代わりに `unload_fn` という1関数を取る」に読み替えること。
