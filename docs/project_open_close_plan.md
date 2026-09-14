# New Project / Open Project / Close Project を明示的に分ける

いまは **`Open Project` の 1 ボタンが「開く」と「新規に作る」を兼ねている**。
フォルダを選び間違えると、そのフォルダが黙って MIST プロジェクトになってしまう（§2.1）。
また**開いたプロジェクトを閉じる経路が無い**ので、間違って開いたときは
アプリを終了するしかない。

- `New Project` ボタンを足し、**作るのはそこだけ**にする
- `Open Project` は**既存のプロジェクトしか開かない**（プロジェクトでなければ断る）
- `Close Project` ボタンを足し、**起動直後とまったく同じ状態**に戻す
- 対象ブランチ: 作業ツリーで直接編集し、コミットは人間が行う
- **永続層のフォーマットは変えない。** `project.json` / `revs/` / `data/` の構造、
  世代の採番、ゴミ回収には一切触らない。`TreeStore` に新しいメソッドも足さない
- 触るのは `main.py` / `ui/left_panel.py` / `ui/scene.py` / `core/project_store.py` の
  4 ファイルと、`assets/` に SVG 2 枚、それと文書

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 新規作成の入口 | **左パネルに `New Project` ボタンを足す**。ダイアログ内の分岐（タブ等）にはしない（§5） |
| 閉じる入口 | **左パネルに `Close Project` ボタンを足す**。メニューバーは作らない（現状メニューバー自体が無い、§5） |
| ボタンの並び | `New Project` / `Open Project` / `Close Project` → セパレータ → `Import LAS` / `Export LAS` |
| ラベル | 既存ボタンに合わせて**英語**（`Open Project` / `Import LAS` と同じ流儀） |
| `Open Project` の役目 | **開くだけ**。`project.json` も `revs/` の目録も無いフォルダは警告して中止し、`New Project` へ誘導する。`mkdir` も**やめる**（§2.1・§4.5） |
| `New Project` の役目 | **作るだけ**。既にプロジェクトのフォルダを選んだら警告して中止し、`Open Project` へ誘導する。**既存プロジェクトを上書きする経路はアプリに持たせない**（§3.1） |
| 空でないフォルダを `New Project` で選んだとき | **確認してから作る**（`project.json` と `revs/` を足すだけで既存ファイルは消さないことを本文に書く）。デスクトップ等を丸ごとプロジェクトにしてしまう事故を止めるため（§3.2） |
| プロジェクト判定 | `core/project_store.looks_like_project(folder)` を新設。`project.json` があるか `find_latest_rev` が目録を見つければ True。**`TreeStore.open` の「新しいフォルダ」分岐の条件のちょうど否定**（§4.1） |
| 旧形式（v1/v2）のフォルダ | `looks_like_project` は **True**（＝プロジェクト扱い）。`New Project` は断り、`Open Project` が従来どおり `UnsupportedProjectVersionError` で止める（§3.5） |
| 閉じるときの未保存の変更 | **確認せずに保存してから閉じる**。保存が失敗したら**閉じない**（編集を黙って捨てない、§3.3） |
| 閉じるときの確認 | **ロード済みプールが 1 つ以上あるときだけ** `Yes / Cancel` を出す。「すべてアンロード」と同じ理由（ロードのやり直しが高い）。何もロードしていなければ無確認で閉じる |
| 閉じたあとの状態 | **`MistApp.__init__` 直後と同一**。`self.store = TreeStore()`（フォルダ無し）・`project_folder = None`・選択・ハイライト・各ピックモード・タイトル・Height Clip すべてリセット（§2.3・§4.5） |
| 閉じるときのシーン | **`PointCloudScene.discard_all_layers()` を新設して呼ぶ**。`clear_all_layers()` は `Markers` と `_layer_cache` を再利用のため持ち続けるので、点群の配列がシーン側から参照されたまま残る（§2.4） |
| `New` / `Open` の前段 | **どちらも先に現在のプロジェクトを閉じる**（`_close_current_project()` を通す）。開き直しでも古いプールの参照が残らなくなる（§2.4） |
| `Close Project` の有効・無効 | 未オープン時は**グレーアウト**。`LeftPanel.set_project_open(bool)` を新設 |
| `New Project` / `Open Project` の有効・無効 | **オープン中はグレーアウト**（§12 の追補。当初は常に押せた）。同じ `set_project_open(bool)` が `Close` と逆向きに切り替える |
| `Import LAS` / `Export LAS` | **現状のまま**（押したら「先にプロジェクトを開いてください」の警告）。グレーアウト化は別件（§9） |
| コマンドライン引数 | `Open Project` と同じ扱いにする。プロジェクトでないフォルダを渡されたら警告して開かない（§4.5 末尾） |
| `TreeStore` / `project.json` | **変更なし**。`TreeStore` に `close()` は足さない（捨てて作り直すだけで足りる、§5） |
| 新規テスト | `tests/test_project_store.py` に `looks_like_project` のケースを足すだけ（§7） |

### 変更前後

```
▼ 変更前                          ▼ 変更後
┌────────────────────┐            ┌────────────────────┐
│ 📂 Open Project    │ ←1つで      │ ➕ New Project      │ ←作るのはここだけ
│ 📥 Import LAS      │  「開く」と  │ 📂 Open Project    │ ←開くのはここだけ
│ 📤 Export LAS      │  「作る」を  │ ✖ Close Project    │ ←未オープン時グレー
└────────────────────┘  兼ねる     ├────────────────────┤
                                   │ 📥 Import LAS      │
                                   │ 📤 Export LAS      │
                                   └────────────────────┘
```

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 「開く」と「作る」が区別されていない

`main.py:267`：

```python
    def _on_open_project(self):
        folder = QFileDialog.getExistingDirectory(self, "プロジェクトフォルダを選択")
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)   # ← 作る側の処理
            self._open_project(Path(folder))
```

さらに `TreeStore.open`（`core/tree_store.py:355` 付近）に新規作成の分岐が入っている：

```python
        if from_pointer:
            if not (folder / ps.PROJECT_JSON_NAME).exists():
                latest = ps.find_latest_rev(folder)
                if latest is not None:
                    raise ProjectPointerMissingError(latest)     # ポインタだけ喪失（§6.3）
                # 目録も無い＝新しいフォルダ。最初の世代を作って開く
                cat = ps.empty_catalog(ps.new_rev_id(None))
                ps.commit_catalog(folder, cat, prev_rev=None)
                return cls(folder, cat)
```

つまり **`Open Project` で「LAS が入っただけのフォルダ」やデスクトップを選ぶと、
そこに `project.json` と `revs/` が作られて新規プロジェクトになる**。
エラーも確認も出ない。これが今回直したい本体である。

**新規作成に必要な処理はこの分岐だけで足りている**（`empty_catalog` → `commit_catalog`）。
`New Project` は「フォルダを検査してから `_open_project` を呼ぶ」だけでよく、
`core/` に新しい作成 API を足す必要はない（§4.5）。

### 2.2 閉じる経路が無い

`project_folder` を `None` に戻すコードはどこにも無い。`_update_window_title`
（`main.py:406`）だけが `if self.project_folder is None:` の分岐を持っているが、
これは起動直後のためのもので、開いたあとにそこへ戻る道は存在しない。

### 2.3 「閉じた状態」は起動直後の状態と同じ

`MistApp.__init__`（`main.py:123`）が作る初期状態は

```python
        self.store = TreeStore()          # folder=None、空の目録
        self._selected = {}
        self.project_folder = None
        self._xy_bounds = None
        self._highlighted_source_id = None
        self._highlighted_tree_id = None
        self._identify_active = False
```

で、`_setup_ui` の末尾で `self.panel.set_height_clip_enabled(False)` を呼んでいる。
`TreeStore()` は `folder=None` / `meta=empty_catalog(UNWRITTEN_REF)` で
`_sync_catalog()` まで走る**正規の空状態**なので、閉じる処理は
「この 7 行を再実行して、パネル・シーン・タイトルを引き直す」だけでよい。
**新しい状態の種類を増やさない**のがこの設計の眼目である。

空の `store` に対して各参照が安全なことも確認済み：

| 呼び出し | 空 store での結果 |
|---|---|
| `unclassified_percent()` | `{}`（`meta.sources` が空） |
| `project_bbox()` / `loaded_bbox()` / `visible_bbox()` | `None`（`_combine_bboxes([])`） |
| `has_loaded_pools()` | `False` |
| `_refresh_source_panel` / `_refresh_tree_panel` | 空の dict を渡すだけ。`set_advance_enabled(False)` も付いてくる |
| `_redraw` | `visible_indices` が空 → `clear_all_layers()` → `commit_layers()` が `total=0` で何もせず `_apply_layer_visibility()`（落ちない） |
| `_refresh_view_bounds()` | `loaded_bounds is None` の枝で Height Clip を無効化し、`bounds is None` で `return`（★`_xy_bounds` は更新されない、§3.4） |

### 2.4 `clear_all_layers()` では点群の参照が残る

`ui/scene.py:309`：

```python
    def clear_all_layers(self):
        self._active_layers.clear()
        self._pending.clear()
        for markers in (self._markers, self._lod_markers):
            for m in markers.values():
                m.visible = False        # ← 非表示にするだけ。dictからは消さない
```

`_layer_cache` は触っていない。`commit_layers`（`:259`）が

```python
            self._layer_cache[layer_id] = (xyz, rgba, point_size, static_step, lod_step)
```

でプールの `xyz` そのものを保持しているため、**`clear_all_layers()` のあとも
`_layer_cache` と `Markers` が点群を参照し続ける**。`TreeStore` を捨てても
メモリが返らず、「閉じたのに軽くならない」ことになる。このプロジェクトの目的
（処理の重さの解消）に直接反するので、閉じる経路では専用の破棄を用意する（§4.4）。

なお `clear_all_layers` の「インスタンスを保持する」設計自体は正しい
（同一プロジェクト内の再描画で `Markers` を作り直さないための最適化、
CLAUDE.md の "Layers" 節）。**変えない。**

`remove_layer`（`:300`）は `del markers[layer_id]` するが `m.parent = None` を
していないため、`Markers` が vispy のシーングラフに残る。現状どこからも
呼ばれていない（`main.py` は `clear_all_layers` / `set_layer` / `commit_layers`
しか使わない）。**今回は触らない**が、新設する破棄メソッドでは `parent = None` まで行う。

### 2.5 プロジェクト未オープン時のガードの現状

`Import LAS`（`main.py:468`）と `Export LAS`（`:558`）は
`if self.project_folder is None:` で警告ダイアログを出して戻る。
**ボタン自体は常に押せる。** 右パネルの `Advance` だけが
`set_advance_enabled(bool(self.store.meta.sources))`（`main.py:960`）で
グレーアウトしている。

`LeftPanel` 側の有効・無効の作法は既にある（`set_height_clip_enabled`、
`set_hide_button_enabled`、`_DISABLED_QSS`）。`set_project_open` はこれに倣う。

---

## 3. 危ないところ（実装前に押さえる）

### 3.1 `New Project` で既存プロジェクトを踏まない

`QFileDialog.getExistingDirectory` は既存フォルダも選べるので、
**`New Project` で現役のプロジェクトフォルダを選べてしまう**。
そこで `empty_catalog` をコミットすると `project.json` が新しい空の世代を指し、
ソースも個体も全部消えたように見える（`revs/` の目録と `data/` は残るが、
次のゴミ回収で消える）。**復旧できない。**

対策：`looks_like_project(folder)` が True なら**作らずに断る**。
「上書きしますか？」も出さない。上書きしたい人はフォルダを自分で消せばよく、
アプリに破壊の経路を持たせる理由が無い。

### 3.2 空でないフォルダを新規プロジェクトにしてしまう

`New Project` でデスクトップやドキュメントフォルダを選ぶと、そこに
`project.json` / `revs/` が作られる。壊れはしないが散らかる。
`any(folder.iterdir())` で確認ダイアログを出す。
`iterdir()` は権限等で `OSError` を投げうるので、**読めなかったら「空ではない」側に寄せて**
確認を出す（黙って作らない）。

### 3.3 閉じるときに保存が失敗したら閉じない

自動保存が効いている（`_on_create_tree` / `_on_tree_unassign_requested` が
`store.save()` を呼ぶ）ので `has_unsaved_changes()` は普通 `False` である。
`True` になるのは**直前の自動保存が失敗したとき**で、つまり
「ここが最後の保存機会」という状況だけである。だから
`save()` が例外を投げたら `QMessageBox.critical` を出して**閉じずに中止**する。
`store` を差し替えてしまうと `pending` / `dirty_trees` が消えて編集が失われる。

`save()` は `_require_folder()` を通るので `folder=None`（＝未オープン）では
`RuntimeError` になる。`project_folder is None` で先に抜けるので到達しない。

### 3.4 `_refresh_view_bounds()` は `_xy_bounds` を消してくれない

`main.py:443`：

```python
        if bounds is None:
            return          # ← ここで抜けるので _xy_bounds は前のプロジェクトの値のまま
        lo, hi = bounds
        self._xy_bounds = (...)
```

`_xy_bounds` は高さクリップのプレビュー平面の広さに使われる（`main.py:1254`）。
閉じたあとに残っていても、Height Clip グループが無効なのでスライダーは動かせず
実害は無いが、**前のプロジェクトの座標を持ったままにする理由も無い**。
閉じる処理で明示的に `None` に戻す（`_refresh_view_bounds` 側は変えない）。

### 3.5 旧形式のフォルダを「プロジェクトではない」と判定してはいけない

`looks_like_project` で `json_version` を見てしまうと、v1/v2 のフォルダが
「プロジェクトではない」＝`New Project` の対象になり、§3.1 の踏み潰しが起きる。
**`json_version` は見ない。** ファイルの存在だけで判定し、
形式の判定は従来どおり `load_pointer` に任せる（`Open Project` が
`UnsupportedProjectVersionError` で止める）。

### 3.6 `_open_project` が失敗すると「何も開いていない」状態になる

`New` / `Open` は先に現在のプロジェクトを閉じるので、そのあと `_open_project` が
エラーで戻ると**閉じたままになる**（従来は前のプロジェクトが開いたまま残った）。
落ちはしないし、タイトルが `MIST`・パネルが空になるので状態は正しく見える。
仕様として受け入れる（§6）。「先に閉じる」を捨てると §2.4 の参照残りが直らない。

### 3.7 復旧ダイアログからの再入

`_open_with_prev_generation` / `_regenerate_pointer` は最後に `_open_project(folder)` を
呼び直す。ここを `_on_open_project` に変えてはいけない（ファイル選択から
やり直しになる）。**`_open_project` の引数を増やすだけにして、この 2 経路は
`created` を渡さない**（既存プロジェクトの復旧なので「作成しました」ではない）。

### 3.8 ピック・ポリゴンの各モードが開いたまま閉じると宙に浮く

`_identify_active` や `scene._polygon_mode` が立ったまま `store` を差し替えると、
そのあとのクリックが空の `visible_indices` に対して走る。
落ちはしないが、ボタンが赤いまま残る。`keyPressEvent` の Esc と同じ後始末
（`cancel_*` 3 つ＋`hide_pick_label` ＋ `reset_*_button` 3 つ）を閉じる処理に入れる。
`cancel_polygon_selection` はモードが立っていなければ即 `return` するので、
無条件に呼んでよい（`on_selection_cancelled` 経由で
`panel.reset_polygon_button()` が呼ばれるのも二重でも無害）。

高さクリップのプレビュー平面（`_height_planes`）はスライダー操作中しか出ないが、
念のため `hide_height_clip_preview()` も呼ぶ。

### 3.9 ウィジェット直書きのスタイルに `:disabled` は足せない

既存の 3 ボタンは

```python
btn_open.setStyleSheet("text-align: left; padding-left: 8px; spacing: 6px;")
```

と**セレクタ無しの宣言列**を書いている。この形に `_DISABLED_QSS`
（`" QPushButton:disabled { ... }"`）を連結しても効かない。
`Set Center` / `Identify` が

```python
f"QPushButton {{ background-color: #1e3a4d; {_VIEW_BTN_LAYOUT} }}" + _DISABLED_QSS
```

としているのと同じく、**`QPushButton { ... }` で包んだ形**にしてから連結する
（アプリ全体の QSS とはプロパティ単位でマージされ、ウィジェット側が勝つ）。

---

## 4. 実装

### 4.1 `core/project_store.py` — `looks_like_project` を足す

`find_latest_rev`（`:308`）の直後に置く（`_pointer_path` と `find_latest_rev` の
両方を使うため）。

```python
def looks_like_project(folder: str | Path) -> bool:
    """`folder` が MIST のプロジェクトフォルダに見えるかを返す
    （docs/project_open_close_plan.md §4.1）。

    `project.json` があるか、`revs/` に連番として解釈できる目録が1つでもあれば True。
    これは `TreeStore.open` が「目録も無い＝新しいフォルダなので最初の世代を作る」の
    枝に入る条件のちょうど否定であり、`Open Project`（既存を開く）と
    `New Project`（新規に作る）の振り分けを `TreeStore.open` の挙動と
    一致させるためにここに置く。

    `json_version` は**見ない**。旧形式（v1/v2）のフォルダも「プロジェクトである」と
    答える。そうしないと `New Project` が旧形式のプロジェクトを新規扱いで
    踏み潰せてしまう（§3.5）。形式の判定は従来どおり `load_pointer` の仕事で、
    `Open Project` が `UnsupportedProjectVersionError` で止める（§8）。
    """
    folder = Path(folder)
    return _pointer_path(folder).exists() or find_latest_rev(folder) is not None
```

モジュール冒頭の `関数一覧` の `[読み込み]` に 1 行足す：

```
looks_like_project      ：　フォルダがMISTプロジェクトに見えるか（project.jsonか目録があるか）。
                          Open/Newの振り分け用（docs/project_open_close_plan.md）
```

**他の関数は 1 行も変えない。**

### 4.2 `assets/` — SVG を 2 枚足す

既存の Tabler アイコンと同じ 24×24・`stroke-width: 2`・`stroke="currentColor"` の形で
置く（`_load_svg_icon` が `CompositionMode_SourceIn` で塗り直すので、
`currentColor` のままでよい）。

`assets/ti-folder-plus.svg`:

```svg
<svg
  xmlns="http://www.w3.org/2000/svg"
  width="24"
  height="24"
  viewBox="0 0 24 24"
  fill="none"
  stroke="currentColor"
  stroke-width="2"
  stroke-linecap="round"
  stroke-linejoin="round"
  class="icon icon-tabler icons-tabler-outline icon-tabler-folder-plus"
>
  <path stroke="none" d="M0 0h24v24H0z" fill="none" />
  <path d="M12 19h-7a2 2 0 0 1 -2 -2v-11a2 2 0 0 1 2 -2h4l3 3h7a2 2 0 0 1 2 2v3.5" />
  <path d="M16 19h6" />
  <path d="M19 16v6" />
</svg>
```

`assets/ti-folder-x.svg`:

```svg
<svg
  xmlns="http://www.w3.org/2000/svg"
  width="24"
  height="24"
  viewBox="0 0 24 24"
  fill="none"
  stroke="currentColor"
  stroke-width="2"
  stroke-linecap="round"
  stroke-linejoin="round"
  class="icon icon-tabler icons-tabler-outline icon-tabler-folder-x"
>
  <path stroke="none" d="M0 0h24v24H0z" fill="none" />
  <path d="M13 19h-8a2 2 0 0 1 -2 -2v-11a2 2 0 0 1 2 -2h4l3 3h7a2 2 0 0 1 2 2v2.5" />
  <path d="M22 22l-5 -5" />
  <path d="M17 22l5 -5" />
</svg>
```

公式の Tabler ファイル（`folder-plus` / `folder-x`）をダウンロードして
置き換えても構わない。ファイル名だけ合っていればよい。

### 4.3 `ui/left_panel.py` — ボタン 2 つとシグナル 2 つ

**シグナル**（`sig_open_project` の前後に置く）：

```python
    sig_new_project       = pyqtSignal()            # プロジェクトを新規作成
    sig_open_project      = pyqtSignal()            # 既存プロジェクトを開く
    sig_close_project     = pyqtSignal()            # プロジェクトを閉じる
```

**`_setup_ui` のプロジェクト部分**（`:135`〜`:160`）を差し替える。
同じ形のボタンが 5 つ並ぶので、`_make_clip_group` の `_clip_tool_btn` と同じ作法で
ローカルのヘルパーにまとめる：

```python
        # ── プロジェクト ──
        def _project_btn(text: str, icon_name: str) -> QPushButton:
            btn = QPushButton(text)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setIcon(_svg_icon(icon_name))
            btn.setIconSize(QSize(20, 20))
            # QPushButton{} で包むのは、宣言列のままでは :disabled を連結できないため（§3.9）
            btn.setStyleSheet(
                "QPushButton { text-align: left; padding-left: 8px; spacing: 6px; }"
                + _DISABLED_QSS)
            return btn

        btn_new = _project_btn("New Project", "folder-plus")
        btn_new.clicked.connect(self.sig_new_project.emit)
        layout.addWidget(btn_new)

        btn_open = _project_btn("Open Project", "folder-open")
        btn_open.clicked.connect(self.sig_open_project.emit)
        layout.addWidget(btn_open)

        self._btn_close_project = _project_btn("Close Project", "folder-x")
        self._btn_close_project.clicked.connect(self.sig_close_project.emit)
        layout.addWidget(self._btn_close_project)

        layout.addWidget(_make_separator())

        # ── LASの入出力 ──
        btn_import = _project_btn("Import LAS", "file-import")
        btn_import.clicked.connect(self.sig_import_las.emit)
        layout.addWidget(btn_import)

        btn_export = _project_btn("Export LAS", "file-export")
        btn_export.clicked.connect(self.sig_export_las.emit)
        layout.addWidget(btn_export)

        layout.addWidget(_make_separator())
```

`Close Project` だけ `self.` に持つ（`set_project_open` が触るため）。

**公開 API**（`set_height_clip_enabled` の隣）：

```python
    def set_project_open(self, is_open: bool):
        """プロジェクトが開いているかを反映する（docs/project_open_close_plan.md §4.3）。

        いまは `Close Project` の有効・無効だけ。起動直後と Close 直後は False で、
        `MistApp._open_project` が成功したときに True になる。
        `Import LAS` / `Export LAS` は従来どおり押せて、押したときに
        警告ダイアログで断る（§1）。
        """
        self._btn_close_project.setEnabled(is_open)
```

**モジュール docstring**：

- 冒頭の箇条書き `- Open Project / Import LAS` を
  `- New Project / Open Project / Close Project / Import LAS / Export LAS` に直す
- `[シグナル]` に `sig_new_project` / `sig_close_project` の 2 行を足す
- `[公開API（MistAppから呼ばれる、状態更新用）]` に
  `LeftPanel.set_project_open ：　プロジェクトを開いているかを反映（Close Projectの有効・無効）` を足す

`_make_clip_group` / `_make_view_group` / `_make_height_clip_group` は**触らない**。

### 4.4 `ui/scene.py` — `discard_all_layers` を足す

`clear_all_layers`（`:309`）の直後に置く。**`clear_all_layers` は変えない。**

```python
    def discard_all_layers(self):
        """全レイヤーを完全に破棄する
        （プロジェクトを閉じるとき、docs/project_open_close_plan.md §4.4）。

        `clear_all_layers()` は「同じプロジェクトの中で描き直す」ための非表示化で、
        Markersインスタンスと `_layer_cache`（＝アップロード済みxyzへの参照）を
        再利用のために持ち続ける。プロジェクトを閉じるときにこれが残ると、
        `TreeStore` を捨てても点群の配列がシーン側から参照されたままになり、
        メモリが返らない（同 §2.4）。閉じる経路だけがこちらを呼ぶ。

        `remove_layer` と違い、シーングラフからも外す（`parent = None`）。
        """
        self._active_layers.clear()
        self._pending.clear()
        self._layer_cache.clear()
        for markers in (self._markers, self._lod_markers):
            for m in markers.values():
                m.visible = False
                m.parent = None
            markers.clear()
        self._lod_needed = False
```

モジュール docstring の `関数一覧`（`:23` 付近）に、`clear_all_layers` の次の行として：

```
PointCloudScene.discard_all_layers：　全レイヤーを破棄する（Markersと_layer_cacheごと。
                          プロジェクトを閉じるとき、docs/project_open_close_plan.md）
```

### 4.5 `main.py`

**`_setup_ui` の接続**（`:225`）：

```python
        p.sig_new_project.connect(self._on_new_project)
        p.sig_open_project.connect(self._on_open_project)
        p.sig_close_project.connect(self._on_close_project)
```

**`_setup_ui` の初期状態**（`self.panel.set_height_clip_enabled(False)` の隣、`:198`）：

```python
        # 起動直後はプロジェクトが無いので Close Project を無効化しておく
        self.panel.set_project_open(False)
```

**`_on_open_project` を「開くだけ」にする**（`:267` を置き換え）：

```python
    def _on_open_project(self):
        """「Open Project」から呼ばれる。**既存の**プロジェクトフォルダだけを開く。

        以前はここで `mkdir` し、目録が無いフォルダは `TreeStore.open` が黙って
        新規プロジェクトにしていた（docs/project_open_close_plan.md §2.1）。
        フォルダを選び間違えたときにそのフォルダが静かにプロジェクトになるので、
        新規作成は `New Project` に分け、ここでは断るだけにする（同 §1）。
        """
        folder = QFileDialog.getExistingDirectory(self, "プロジェクトフォルダを選択")
        if not folder:
            return
        folder = Path(folder)
        if not ps.looks_like_project(folder):
            QMessageBox.warning(
                self, "プロジェクトではありません",
                f"{folder.name} に project.json も revs/ の目録もありません。\n\n"
                "新しいプロジェクトを作るには「New Project」を使ってください。"
            )
            return
        if not self._close_current_project():
            return
        self._open_project(folder)
```

**`_on_new_project`（新規）** — `_on_open_project` の直後に置く：

```python
    def _on_new_project(self):
        """「New Project」から呼ばれる。空のフォルダに最初の世代を作って開く。

        `Open Project` との違いはここだけが「作る」ことである
        （docs/project_open_close_plan.md §1）。既にプロジェクトのフォルダを
        選んだら**作らずに断る**。上書きの確認も出さない ——
        既存のプロジェクトを壊す経路をアプリに持たせないため（同 §3.1）。

        実際の作成は `TreeStore.open` の「目録も無い＝新しいフォルダ」の枝が
        `empty_catalog` → `commit_catalog` で行う（同 §2.1）。ここは検査だけを担う。
        """
        folder = QFileDialog.getExistingDirectory(
            self, "新規プロジェクトを作成するフォルダを選択（ダイアログ内で新規作成できます）"
        )
        if not folder:
            return
        folder = Path(folder)

        if ps.looks_like_project(folder):
            QMessageBox.warning(
                self, "既にプロジェクトです",
                f"{folder.name} は既に MIST のプロジェクトフォルダです。\n\n"
                "開くには「Open Project」を使ってください。"
            )
            return

        try:
            not_empty = any(folder.iterdir())
        except OSError:
            not_empty = True   # 読めないフォルダは「空ではない」側に寄せて確認を出す（§3.2）
        if not_empty:
            answer = QMessageBox.question(
                self, "空でないフォルダです",
                f"{folder.name} は空ではありません。\n"
                "このフォルダを新しいプロジェクトにしますか？\n\n"
                "project.json と revs/ が作られます。既存のファイルは消しません。",
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
            )
            if answer != QMessageBox.Yes:
                return

        if not self._close_current_project():
            return
        self._open_project(folder, created=True)
```

**`_on_close_project`（新規）**：

```python
    def _on_close_project(self):
        """「Close Project」から呼ばれる。閉じて起動直後の状態に戻す
        （docs/project_open_close_plan.md §2.3）。"""
        if self.project_folder is None:
            return                      # ボタンは無効なので通常は来ない
        name = self.project_folder.name
        if self._close_current_project():
            self.panel.set_status(f"{name} を閉じました")
```

**`_close_current_project`（新規）** — `New` / `Open` / `Close` 共通の前段：

```python
    def _close_current_project(self) -> bool:
        """開いているプロジェクトを閉じ、閉じたか（＝呼び出し元が先へ進んでよいか）を返す。

        `New Project` / `Open Project` / `Close Project` の共通処理
        （docs/project_open_close_plan.md §4.5）。開いていなければ何もせず True。

        未保存の変更があれば**確認せずに保存してから**閉じる。自動保存が効いているので
        普通は何も残っていないが、直前の自動保存が失敗していた場合はここが最後の保存機会
        になる。保存が失敗したら閉じずに False を返す（`store` を差し替えると
        `pending` / `dirty_trees` ごと編集が消えるため、同 §3.3）。

        ロード済みプールがあるときだけ確認を出す（ロードのやり直しが高いため。
        「すべてアンロード」と同じ判断、docs/unload_plan.md §11.5）。

        閉じたあとの状態は `MistApp.__init__` 直後と同一にする（同 §2.3）。
        シーンは `clear_all_layers()` ではなく `discard_all_layers()` で捨てる ——
        前者は `Markers` と `_layer_cache` を再利用のために持ち続け、点群の配列が
        シーン側から参照されたままになるため（同 §2.4）。
        """
        if self.project_folder is None:
            return True

        if self.store.has_loaded_pools():
            n = len(self.store.loaded_sources) + len(self.store.loaded_trees)
            answer = QMessageBox.question(
                self, "プロジェクトを閉じる",
                f"ロード済みの {n} 件を降ろしてプロジェクトを閉じます。よろしいですか？\n"
                "開き直したときは、もう一度ロードが必要です。",
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
            )
            if answer != QMessageBox.Yes:
                return False

        if self.store.has_unsaved_changes():
            dlg = self._show_busy("保存中...")
            try:
                self.store.save()
            except Exception as e:
                dlg.close()
                QMessageBox.critical(
                    self, "エラー",
                    f"保存に失敗したため閉じませんでした:\n{e}"
                )
                return False
            dlg.close()

        # __init__ と同じ初期状態に戻す（§2.3）
        self.store = TreeStore()
        self.project_folder = None
        self._selected = {}
        self._xy_bounds = None                  # _refresh_view_bounds は消してくれない（§3.4）
        self._highlighted_source_id = None
        self._highlighted_tree_id = None
        self._identify_active = False

        # 進行中のモードを畳む（Escと同じ後始末、§3.8）
        self.scene.cancel_polygon_selection()
        self.scene.cancel_center_pick_mode()
        self.scene.cancel_identify_mode()
        self.scene.hide_pick_label()
        self.scene.hide_height_clip_preview()
        self.panel.reset_polygon_button()
        self.panel.reset_center_pick_button()
        self.panel.reset_identify_button()

        self.scene.discard_all_layers()         # Markersと_layer_cacheごと捨てる（§2.4）
        self.right_panel.set_highlight(None, None)
        self.panel.set_hide_button_enabled(False)
        self.panel.set_project_open(False)
        self._refresh_source_panel()
        self._refresh_tree_panel()
        self._refresh_view_bounds()
        self._redraw()
        self._update_window_title()
        return True
```

**`_open_project` に `created` を足す**（`:273`）。変えるのは
シグネチャと末尾の 2 箇所だけで、`TreeStore.open` の呼び方・例外の振り分けは**そのまま**：

```python
    def _open_project(self, folder: Path, rev: str | None = None,
                      created: bool = False):
```

docstring の末尾に 1 段落足す：

```
        呼び出し元（`_on_open_project` / `_on_new_project`）が先に
        `_close_current_project()` を通しているので、ここに来る時点で前のプロジェクトは
        閉じている。したがって**この関数が途中で失敗すると「何も開いていない」状態で
        止まる**（docs/project_open_close_plan.md §3.6）。`created` は
        `New Project` から来たときだけ True で、ステータス行の文面が変わるだけである
        （復旧経路の `_open_with_prev_generation` / `_regenerate_pointer` からの
        呼び直しは False のまま、同 §3.7）。
```

末尾（`self._update_window_title()` のあと）を差し替える：

```python
        self._update_window_title()
        self.panel.set_project_open(True)
        if created:
            self.panel.set_status(
                f"新規プロジェクトを作成しました: {folder.name}"
                "（「Import LAS」でLASファイルを追加してください）"
            )
        else:
            self.panel.set_status(
                f"プロジェクトを開きました: {len(self.store.meta.sources)} ソース / "
                f"{len(self.store.meta.trees)} 個体（未ロード）{self._orphan_raw_note()}"
            )
```

**`main()` のコマンドライン引数**（`:1532`）も `Open Project` と同じ扱いにする：

```python
    if len(sys.argv) > 1:
        folder = Path(sys.argv[1])
        if folder.is_dir() and ps.looks_like_project(folder):
            window._open_project(folder)
        elif folder.is_dir():
            # UIと同じ規則にする。引数で渡したフォルダが黙ってプロジェクトになる経路を
            # 残すと、New/Openを分けた意味が無い（docs/project_open_close_plan.md §1）
            QMessageBox.warning(
                window, "プロジェクトではありません",
                f"{folder} は MIST のプロジェクトフォルダではありません。\n\n"
                "新しいプロジェクトを作るには「New Project」を使ってください。"
            )
```

**`main.py` のモジュール docstring**：

- `[内部処理：UI構築・シーン更新（MistApp内部）]`
  - `MistApp._open_project` の行に「（`created=True` で新規作成時の文面にする）」を足す
  - `MistApp._close_current_project ：　開いているプロジェクトを閉じて起動直後の状態に戻す
    （New/Open/Closeの共通前段。保存が失敗したら閉じない、docs/project_open_close_plan.md）`
    を足す
- `[LeftPanel / RightPanelのpyqtSignalスロット]`
  - `MistApp._on_open_project` の行を
    「**既存の**プロジェクトフォルダ選択ダイアログを開く（プロジェクトでなければ断る）」に直す
  - `MistApp._on_new_project ：　新規プロジェクトを作るフォルダを選ぶ（既にプロジェクトなら断る）`
  - `MistApp._on_close_project ：　プロジェクトを閉じる`
  を足す

**触らないもの**：`_open_with_prev_generation` / `_regenerate_pointer` /
`_orphan_raw_note` / `_update_window_title` / `_refresh_view_bounds` /
`_refresh_source_panel` / `_refresh_tree_panel` / `_redraw` /
ロード・アンロード系・選択系・シーンのコールバック群。
`ui/right_panel.py` は **1 行も変えない**。

### 4.6 `CLAUDE.md`

| 節 | 変更 |
|---|---|
| 冒頭のクイックスタート（`:16`〜`:18`） | 「Otherwise use the "Open Project" button to pick or create a project folder」を、New で作る・Open は既存だけ・Close で閉じられる、の 3 文に書き替える。CLI 引数も既存プロジェクトだけになったことに触れる |
| `core/` 一覧の `project_store.py` | `looks_like_project` を「Open/New の振り分けに使う述語。`json_version` は見ない」として 1 行足す |
| `ui/` 一覧の `left_panel.py`（`:109`〜`:116`） | ボタンの並びを `New Project / Open Project / Close Project / Import LAS / Export LAS` に直し、`Close Project` が未オープン時にグレーアウトすること（`set_project_open`）を足す。「There is no Save Project button」の記述は**そのまま残す** |
| "Project persistence" の `"Open Project"` の箇条（`:472`〜`:479`） | 「A brand-new folder gets an empty first generation committed on the spot」を **New Project 経由でのみ起きる**と書き替える。`Open Project` / `New Project` / `Close Project` の 3 つの箇条に分け、Close は「保存してから、起動直後と同じ状態に戻す。`discard_all_layers()` を呼ぶ」と書く |
| "Layers" の段落（`:986`〜`:987`） | `clear_all_layers()` / `set_layer()` + `commit_layers()` の列に `discard_all_layers()` を足し、**閉じるときだけこちら**（`_layer_cache` と `Markers` を捨てる、そうしないと点群の参照が残る）であることを 1 文で書く |

`README.md` は**触らない**（ボタン単位の説明をしていない）。
`docs/data_structure_v3.md` も**触らない**（永続層のフォーマットは変わらない）。
`docs/project_open_close_plan.md`（この文書）を新規で置く。

---

## 5. 却下した案

| 案 | 却下の理由 |
|---|---|
| `Open Project` のダイアログ内に「新規作成」タブ／ボタンを置く | 新規で始めたい人が一度 `Open` を押す必要があり、「開く」と「作る」が同じ入口に留まる。今回直したいのはまさにそこ |
| メニューバー（`File > New / Open / Close Project`）にする | 現状メニューバーが存在しない。1 機能のために `QMenuBar` を導入すると、以後どの操作をメニューに置きどれをパネルに置くかの線引きが要る。左パネルは既にプロジェクト操作の置き場所になっている |
| `Open Project` が「プロジェクトではない」ときに「新規作成しますか？」と聞く | ボタン 1 つで両方できる状態に戻る。しかも「いいえ」を選ぶ人が出る前提のダイアログは、選び間違えの検出としては弱い |
| `New Project` が既存プロジェクトを「上書きしますか？」で上書きできるようにする | 上書きすると `project.json` が空の世代を指し、次のゴミ回収で実データが消える。復旧できない操作をアプリに持たせない（§3.1） |
| `New Project` でプロジェクト名を `QInputDialog` で聞き、親フォルダの下に作る | ~~`getExistingDirectory` は「新しいフォルダの作成」を内蔵しているので二重になる。~~ **§11で撤回。** 内蔵の「新規フォルダ」ボタンは見つけにくいというユーザーからの指摘を受けて採用した（フォルダ名＝プロジェクト名という対応は崩れない点は変わらず有効） |
| `TreeStore.close()` / `TreeStore.reset()` を足す | 捨てて `TreeStore()` を作り直せば済む。空の `TreeStore()` は起動時に既に使われている正規の状態で、閉じた状態を**新しい状態の種類にしない**のが今回の設計（§2.3）。`core/` に GUI のライフサイクル都合のメソッドを増やさない |
| 閉じるときに「保存する / 破棄する / キャンセル」の 3 択を出す | 自動保存下では `has_unsaved_changes()` が `True` なのは「直前の自動保存が失敗した」ときだけで、そこで「破棄」を選ばせる意味が無い（§3.3） |
| 閉じるとき常に確認ダイアログを出す | 何もロードしていなければ閉じるコストがゼロ（開き直すだけ）。毎回確認は邪魔になる。ロード済みがあるときだけ聞く |
| `clear_all_layers()` のほうを「`_layer_cache` も消す」に直す | 同一プロジェクト内の再描画で毎回全レイヤーを再アップロードすることになり、`commit_layers` のキャッシュ判定（`:248`）が無意味になる。閉じるときだけの要求なので別メソッドにする（§4.4） |
| `remove_layer` を `_active_layers` ごと回して閉じる | `_markers` は private で、CLAUDE.md が「`main.py` から `_markers`/`_lod_markers` に直接触るな」と明記している。`scene.py` 側に公開メソッドを置くのが作法 |
| `Close Project` を右パネル（プロジェクトグループの見出し）に置く | 右パネルは「いま開いているプロジェクトの中身」を扱う場所で、プロジェクト自体のライフサイクルは左パネルの担当。`Open` の隣にあるほうが対になって分かりやすい |
| `Import LAS` / `Export LAS` も未オープン時にグレーアウトする | 今回の要求の外。既存の警告ダイアログで機能しており、まとめて変えると差分が読みにくくなる（§9） |
| `closeEvent` をオーバーライドして終了時にも保存する | 別の要求（アプリ終了時の扱い）。自動保存の失敗が残っていた場合の話で、閉じるボタンとは独立に決めるべき（§9） |

---

## 6. 意図的な妥協

- **`_open_project` が失敗すると「何も開いていない」状態になる。** 従来は
  開き直しに失敗しても前のプロジェクトが残った。先に閉じないと §2.4 の
  参照残りが直らないので、こちらを取る（§3.6）
- **`New Project` は空のプロジェクトを作るだけ。** 作った直後は
  ソースも個体も 0 件で、3D ビューは空のまま。続けて `Import LAS` を押す必要がある
  （ステータス行でそう案内する）
- **`New Project` から LAS のインポートまでを 1 つの流れにはしない。**
  「フォルダを作る」と「LAS を入れる」は別操作のまま
- **`Close Project` に確認が出る条件はロード済みの有無だけ。** 未保存の変更の
  有無は聞かない（保存してから閉じる）
- **閉じてもカメラは戻らない。** 次に開いたときは `_open_project` が
  `_refresh_view_bounds(reset_camera=True)` で合わせ直すので実害は無い
- **色・表示状態は元から保存されない**（v3 §4.2）ので、開き直すと
  色がパレット順に振り直される。従来どおり
- **旧形式のフォルダは `New Project` でも `Open Project` でも使えない。**
  `New` は「既にプロジェクト」として断り、`Open` は
  `UnsupportedProjectVersionError` で断る。元の LAS から作り直すのが唯一の道（§8、従来どおり）

---

## 7. テスト

**追加するのは `tests/test_project_store.py` への `looks_like_project` のケースだけ。**
既存のテストは 1 件も変更しない。GUI（`main.py` / `ui/`）のテストは足さない
（このリポジトリの `tests/` は `core/` と `ui/camera_fit.py` の GUI 非依存な
関数だけを見ている）。

`looks_like_project` は `tmp_path` を触る純粋な述語なので、
`tests/test_project_store.py` の既存の書き方（`tmp_path` / `built_project` フィクスチャ）に
そのまま乗る。

| ケース | 期待 |
|---|---|
| 存在しないパス | `False` |
| 空のフォルダ | `False` |
| `built_project.folder`（`project.json` ＋ `revs/<rev>.json`） | `True` |
| `project.json` だけを消したフォルダ | `True`（`revs/` に目録が残っている＝§6.3 の復旧対象） |
| `revs/` を消して `project.json` だけ残したフォルダ | `True` |
| `revs/` があるが中身が空 | `False`（`find_latest_rev` が `None`） |
| `revs/` に連番として解釈できない名前の json だけ（例 `notes.json`） | `False` |
| LAS だけが入っているフォルダ（`.las` を 1 つ置く） | `False`（＝`New Project` の対象） |
| `json_version: 2` の `project.json` があるフォルダ | `True`（形式は見ない、§3.5） |

```
.venv/Scripts/python.exe -m pytest tests/ -q
```

が従来どおり全部通ること（＋上記の新規ケース）を確認する。

---

## 8. 手動確認

**New Project**

1. `New Project` → ダイアログ内で**新しいフォルダを作って**選ぶ
   → タイトルが `MIST — <フォルダ名> (0 source(s) / 0 tree(s), loaded 0 pts)` になり、
   ステータスに「新規プロジェクトを作成しました」。フォルダに `project.json` と
   `revs/<rev>.json` ができている。`data/` と `raw/` はまだ無い
2. 続けて `Import LAS` → 従来どおりインポートでき、右パネルに行が増える
3. `New Project` → **いま開いているプロジェクトのフォルダ**を選ぶ
   → 「既にプロジェクトです」で中止。**フォルダの中身が 1 バイトも変わっていないこと**を
   エクスプローラで確認する（`project.json` の更新日時が変わらない）
4. `New Project` → **LAS だけが入っているフォルダ**を選ぶ
   → 「空でないフォルダです」の確認が出る。`Cancel` → 何も作られない。
   もう一度選んで `Yes` → `project.json` ができ、LAS はそのまま残っている
5. `New Project` → ダイアログを `Cancel` → 何も起きない

**Open Project**

6. `Open Project` → 1 で作ったフォルダを選ぶ → 従来どおり開く
7. `Open Project` → **プロジェクトでないフォルダ**（デスクトップなど）を選ぶ
   → 「プロジェクトではありません」で中止。**そのフォルダに `project.json` も
   `revs/` も作られていないこと**を確認する（これが今回の主目的）
8. `Open Project` → 何かロードした状態で**別のプロジェクト**を開く
   → 3D ビューが新しいプロジェクト（未ロード＝空）になり、前のプロジェクトの点が
   残っていない。右パネルも入れ替わる
9. 旧形式（`json_version: 2`）のフォルダを `Open Project` で選ぶ
   → 従来どおり「対応していないプロジェクト形式」。`New Project` で選ぶと
   「既にプロジェクトです」（§3.5）

**Close Project**

10. 起動直後 → `Close Project` が**グレーアウト**している
11. プロジェクトを開く → `Close Project` が押せるようになる
12. 何もロードせずに `Close Project` → **確認なしで**閉じる。
    タイトルが `MIST` だけに戻り、右パネルの両グループが空、`Advance` が
    グレーアウト、Height Clip が無効、ステータスが「… を閉じました」、
    `Close Project` が再びグレーアウト
13. ソースと個体をいくつかロードしてから `Close Project`
    → 「ロード済みの N 件を降ろして…」の確認。`Cancel` → 何も変わらない。
    `Yes` → 3D ビューが空になり、12 と同じ状態
14. 13 のあと、タスクマネージャ等で**メモリ使用量が下がること**を確認する
    （数百万点をロードしてから閉じるのが分かりやすい。§2.4 の `_layer_cache` を
    捨てているか）
15. 閉じたあと `Import LAS` / `Export LAS` を押す
    → 従来どおり「先にプロジェクトを開いてください」。落ちない
16. 閉じたあと `Polygon Select` / `Set Center` / `Identify Point` /
    ビュープリセット / `Zoom to Fit` を押す → 落ちない（何も起きない）
17. `Identify Point` でハイライトを出した状態で `Close Project`
    → ボタンの色が戻り、ピックラベルが消え、閉じたあとに 3D ビューをクリックしても
    何も起きない
18. ポリゴン選択の途中（頂点をいくつか打った状態）で `Close Project`
    → 線が消え、カメラ操作が戻る。落ちない
19. 個体を作った直後（自動保存済み）に `Close Project` → 確認は「ロード済み…」だけで、
    保存のダイアログは出ない（既に保存済みなので）
20. 閉じる → `New Project` → 閉じる → `Open Project` を数回繰り返す
    → 毎回同じ状態に戻り、落ちない。メモリが単調に増えていかない

**コマンドライン**

21. `python main.py <既存プロジェクトのフォルダ>` → 従来どおり開く
22. `python main.py <プロジェクトでないフォルダ>` → 警告が出て開かない。
    **そのフォルダに `project.json` が作られていないこと**を確認する

---

## 9. 将来の余地（今回はやらない）

- **`Import LAS` / `Export LAS` も未オープン時にグレーアウトする。**
  `set_project_open` に足すだけ。警告ダイアログ側のガードは最後の砦として残す
- **最近開いたプロジェクトの一覧**（`Open Recent`）。パスの保存先が要る
  （プロジェクトの外＝アプリ設定になるので、`QSettings` を使うかどうかから決める）
- **`closeEvent` のオーバーライド。** アプリ終了時にも
  `_close_current_project()` と同じ保存を通す。終了を止めるかどうかの判断が
  絡むので単独で決める
- **`New Project` から `Import LAS` へ続けて誘導する**（作成直後にインポートの
  ダイアログを出す／案内ダイアログを出す）
- **プロジェクト名をフォルダ名と分ける**（目録に `name` を持たせる）。
  永続層のフォーマット変更になるので v3 の文書から
- **`remove_layer` の `parent = None` 漏れ**（§2.4 末尾）。いまどこからも
  呼ばれていないので、使う人が出たときに直す
- **未オープン時の 3D ビューに案内を出す**（「New Project または Open Project から
  始めてください」のプレースホルダ）

---

## 10. 実装プロンプト

> 作業ツリーで、`docs/project_open_close_plan.md` に沿って、
> **`New Project` / `Open Project` / `Close Project` を明示的に分けて**ください。
> 永続層のフォーマット（`project.json` / `revs/` / `data/`）と `TreeStore` の
> 既存メソッドには触らないこと。`ui/right_panel.py` は 1 行も変えないこと。
>
> 1. `core/project_store.py` に `looks_like_project(folder) -> bool` を
>    `find_latest_rev` の直後に §4.1 のコードのまま足す。
>    **`json_version` は見ないこと**（旧形式のフォルダも True。理由は §3.5 を
>    docstring に残す）。モジュール冒頭の `関数一覧` の `[読み込み]` に 1 行足す。
>    他の関数は変更しないこと。
> 2. `assets/ti-folder-plus.svg` と `assets/ti-folder-x.svg` を §4.2 の内容で新規作成する
>    （既存の `ti-*.svg` と同じ 24×24 / `stroke-width: 2` / `stroke="currentColor"`）。
> 3. `ui/left_panel.py`：
>    - シグナル `sig_new_project` / `sig_close_project` を足す
>    - `_setup_ui` のプロジェクト部分を §4.3 のとおり組み替える。
>      並びは `New Project` / `Open Project` / `Close Project` → セパレータ →
>      `Import LAS` / `Export LAS`。5 つを `_project_btn` ローカルヘルパーで作り、
>      スタイルは **`"QPushButton { ... }" + _DISABLED_QSS`** の形にすること
>      （宣言列のままでは `:disabled` が効かない、§3.9）
>    - `Close Project` だけ `self._btn_close_project` に持ち、
>      `set_project_open(is_open: bool)` を `set_height_clip_enabled` の隣に足す
>    - モジュール docstring の冒頭の箇条書き・`[シグナル]`・`[公開API]` を更新する（§4.3）
>    - `_make_clip_group` / `_make_view_group` / `_make_height_clip_group` は触らないこと
> 4. `ui/scene.py` に `discard_all_layers()` を `clear_all_layers` の直後に
>    §4.4 のコードのまま足す（`_active_layers` / `_pending` / `_layer_cache` を消し、
>    両方の `Markers` を `visible = False` ＋ `parent = None` にして dict を空にし、
>    `_lod_needed = False`）。**`clear_all_layers` は変更しないこと**
>    （同一プロジェクト内の再描画のキャッシュを壊さないため。§2.4 を docstring に残す）。
>    モジュール docstring の `関数一覧` に 1 行足す。
> 5. `main.py`：
>    - `_setup_ui` に `p.sig_new_project` / `p.sig_close_project` の接続と、
>      `self.panel.set_project_open(False)` を足す
>    - `_on_open_project` を §4.5 のとおり置き換える。**`mkdir` を削除**し、
>      `looks_like_project` が False なら警告して中止すること
>    - `_on_new_project` / `_on_close_project` / `_close_current_project` を
>      §4.5 のコードのまま足す。`_close_current_project` は
>      「ロード済みがあるときだけ確認 → 未保存なら保存（失敗したら False を返して
>      閉じない） → `__init__` と同じ初期状態に戻す」の順にすること
>    - `_open_project` に `created: bool = False` を足し、末尾で
>      `set_project_open(True)` とステータス文面の分岐を入れる。
>      `TreeStore.open` の呼び方と例外の振り分けは変えないこと。
>      `_open_with_prev_generation` / `_regenerate_pointer` からの
>      `_open_project(folder)` の呼び直しは**そのまま**（`created` を渡さない、§3.7）
>    - `main()` のコマンドライン引数を §4.5 末尾のとおりにする
>    - モジュール docstring の `関数一覧` を §4.5 のとおり更新する
> 6. `CLAUDE.md` を §4.6 の表のとおり 5 箇所更新する。
>    `README.md` と `docs/data_structure_v3.md` は触らないこと。
> 7. `tests/test_project_store.py` に §7 の表の 9 ケースを `looks_like_project` の
>    テストとして足す（`tmp_path` / `built_project` フィクスチャを使う既存の書き方に合わせる）。
>    既存テストは変更しないこと。`.venv/Scripts/python.exe -m pytest tests/ -q` が
>    全部通ることを確認してください。
> 8. 最後に、変更したファイルの一覧と、§8 の手動確認のうち**コードだけでは
>    確かめられない項目の番号**を挙げてください。とくに 14（閉じたあとに
>    メモリが返るか）と 7・22（プロジェクトでないフォルダに何も書かないか）は
>    人間の目で見る必要があります。**コミットはしないこと**（人間が行う）。

---

## 11. 追補：フォルダ作成をアプリ側で行う（New Project ダイアログ）

上記§1〜§10は最初の実装（`New`/`Open`/`Close`の分離）の記録として変更していない。
このセクションはその後の追加変更を記録する。

### 11.1 経緯

`New Project` は当初 `QFileDialog.getExistingDirectory` 1つで済ませ、「既存の空フォルダを
選ぶ」か「ダイアログ内蔵の“新しいフォルダ”ボタンで作る」かをユーザーに委ねていた（§4.5の
最初の実装）。§5の却下案表では、専用の名前入力ダイアログを足す案を「`getExistingDirectory`
が新規フォルダ作成を内蔵しているので二重になる」として却下していた。

実際に使ってみると、この内蔵ボタンは**見つけにくい**という指摘がユーザーからあった。
「空のフォルダを用意するのはわかりづらい」——つまり、フォルダを自分で用意してから
選ぶ操作だと誤解されやすい。これを受けて却下理由を撤回し、専用ダイアログを新設した。

### 11.2 決定事項

| 項目 | 決定 |
|---|---|
| UI形式 | `ui/export_dialog.py` 等と同じ作法の専用 `QDialog`（`NewProjectDialog`）。名前欄・場所欄（参照ボタン付き）・作成先プレビューを1画面にまとめる。2段階ダイアログ案（既存フォルダ選択 → `QInputDialog.getText`）も検討したが、1画面で場所と名前が同時に見える専用ダイアログのほうが分かりやすいとしてこちらを採用 |
| 実際の `mkdir` | ダイアログの責務ではなく `MistApp._on_new_project` が行う（ダイアログは`Path`を返すだけ、§11.3） |
| 名前の検証 | `core.project_store.is_valid_project_name` を新設。空・`.`/`..`・禁止文字（`\/:*?"<>|`）・制御文字・末尾の空白またはピリオドを拒否する。末尾の空白/ピリオドを拒否する理由：Windowsはフォルダ作成時にこれらを暗黙に取り除くため、そのまま作ると実際のフォルダ名が入力値からずれ、`folder.name` を唯一の正としているプロジェクト名表示（タイトルバー等）と食い違ってしまう |
| Windows予約デバイス名（CON等） | 見ない。このツールの用途では起きにくく、チェックする価値に見合わない |
| §3.1・§3.2の不変条件 | 変更なし。`looks_like_project` による既存プロジェクトの拒否、非空フォルダへの確認は、ダイアログがPathを返したあとに`_on_new_project`が従来どおり行う |

### 11.3 実装

- `core/project_store.py` — `looks_like_project` の直後に `is_valid_project_name(name:
  str) -> bool` を追加（純粋関数、Qt非依存なので`tests/`で検証）
- `ui/new_project_dialog.py`（新規）— `NewProjectDialog(QDialog)`。名前欄
  (`QLineEdit`)・場所欄（読み取り専用`QLineEdit` + 「参照...」ボタン、初期値は
  `Path.home()`）・作成先プレビュー(`QLabel`)・`QDialogButtonBox`。`accept()`を
  オーバーライドして`is_valid_project_name`で検証し、不正なら`QMessageBox.warning`を
  出してダイアログを閉じない。静的メソッド`get_new_project_folder(parent) -> Path |
  None`が`ExportSelectionDialog.get_selected_ids`と同じ形でエントリポイントになる
- `main.py` — `_on_new_project`の先頭を`QFileDialog.getExistingDirectory`から
  `NewProjectDialog.get_new_project_folder(self)`に差し替え。`looks_like_project`の
  拒否ブロックは変更なし。非空フォルダの確認は`folder.exists()`のときだけ行うように
  分岐し、存在しない場合（＝通常の新規作成）は`folder.mkdir(parents=True)`を
  `try/except OSError`で包んで作成する。それ以降（`_close_current_project()` →
  `_open_project(folder, created=True)`）は変更なし
- `tests/test_project_store.py` — `is_valid_project_name`のケースを追加

`ui/left_panel.py`（ボタン/シグナルは既存のまま）・`ui/scene.py`・`ui/right_panel.py`・
`TreeStore`・永続層フォーマット・`_on_open_project`・`_close_current_project`は
このセクションでも変更していない。

---

## 12. 追補：プロジェクトを開いている間は New / Open を無効化する

§1 の決定表では `New Project` / `Open Project` は**常に押せる**ことにしていた。
押されたら `_on_new_project` / `_on_open_project` が先に
`_close_current_project()` を通すので動作としては正しいが、**「開いたまま別の
プロジェクトへ乗り換える」経路が暗黙に残る**。その1クリックの先で、ロード済み
プールの破棄と（自動保存が失敗していた場合の）保存が、ユーザーが明示的に頼んで
いないタイミングで走ることになる。

そこで **`New Project` / `Open Project` はプロジェクトを開いている間グレーアウト
する**ことにした。乗り換えは必ず `Close Project` を経由する2手になり、
ライフサイクルが「未オープン → New/Open で開く → Close で閉じる → また New/Open」の
一方向になる。`Close Project` が未オープン時にグレーアウトしているのとちょうど対。

| 項目 | 決定 |
|---|---|
| 切り替えの仕組み | **`LeftPanel.set_project_open(bool)` を増やすだけ**（§4.3）。`Close` は `is_open`、`New` / `Open` は `not is_open`。呼び出し箇所（初期化・開いた直後・閉じた直後）は既に揃っているので `main.py` のロジックは無変更 |
| ボタンの保持 | `btn_new` / `btn_open` をローカル変数から `self._btn_new_project` / `self._btn_open_project` に変える（`self._btn_close_project` と同じ流儀）。並び・シグナル・`_project_btn` ヘルパーは変えない |
| 無効時の見た目 | `_project_btn` のスタイルが既に `"QPushButton { ... }" + _DISABLED_QSS` なので自動で効く（§3.9） |
| ツールチップ | `New` / `Open` に「プロジェクトを閉じてから使えます」を付ける。`Close` には付けない（未オープン時にグレーなのは自明） |
| `_on_new_project` / `_on_open_project` の `_close_current_project()` | **残す。** ボタン経由では到達しなくなるが、`_open_project` を呼ぶ他の経路（コマンドライン引数・`_open_with_prev_generation` / `_regenerate_pointer`）に対する防御として意味がある |
| `Import LAS` / `Export LAS` | **対象外。** §9 に挙げた「未オープン時のグレーアウト」は*未*オープン時の話で、こちらの*オープン中*の話とは別件。どちらも従来どおり常に押せる |
| `TreeStore` / `core/` / テスト | **すべて無変更**（`LeftPanel` は pytest の対象外） |

副作用として、§8 の手動テスト 8（何かロードした状態で `Open Project` から別の
プロジェクトを開く）は**ボタンからは実行できなくなる**。同じ経路の確認は
`Close Project` → `Open Project` の2手で行う（§8 の 20 と同じ流れ）。
