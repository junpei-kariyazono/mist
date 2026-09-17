# ロードの一括解除と、ロード済み行の右クリックアンロード

「ロード済み」パネルの一番下に**すべてアンロードするボタン**を置き、
**ロード済みの各行を右クリックしてもアンロードできる**ようにするための計画。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **データ構造・永続層は一切変わらない。** `core/project_store.py` には触れない
- **`core/tree_store.py` にも触れない。** `unload_source` / `unload_tree` をそのまま呼ぶだけ
- テストは `core/` のみが対象なので、**新規テストは無い**（§5.5）

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| ボタンの置き場所 | **「ロード済み」グループの一番下**（Source / Tree を分ける内側 QSplitter の下、グループ内）。左パネルには置かない |
| ボタンの対象 | **ロード済みの Source と Tree の両方**をまとめて解除する。セクション別のボタンは作らない |
| ラベル | 「すべてアンロード」 |
| 確認 | **件数つきで 1 回確認する**（`QMessageBox.question`、既定は Cancel） |
| 0 件のとき | **ボタンを無効化する**。判定は RightPanel が自分の行数で行う（§4.2） |
| 未保存の個体があるとき | 降ろせるものは降ろし、**拒否された個体だけロード済みのまま残す**。最後にまとめて警告 |
| ロード済み行の右クリック | **「アンロード」＋「隣接ソース・個体もロード...」**。プロジェクトパネルと同じメニュー（`_show_load_menu`）を再利用する |
| 右クリック時のハイライト | **変えない。** ロード済みパネルのハイライトは 3D ビューと連動するため（§3.2） |
| 新しいシグナル | `sig_unload_all_requested` の **1 本だけ**。行のアンロードは既存の `sig_source_load_requested` / `sig_tree_load_requested` に `load=False` を流す |
| カメラ | 全解除しても**動かさない**（`_after_load_change` の既存規則のまま。§4.4） |

追記：アンロードの入口に「ロード済みAdvanceテーブル（`ui/loaded_table_dialog.py`）の
`操作` 列のアンロードボタン」が増えた。実処理はここに書いた既存の
`_on_source_load_requested`/`_on_tree_load_requested` にそのまま乗る
（docs/loaded_advance_unload_button_plan.md §4.4/§4.5）。

---

## 2. 前提の確認（コードを読んで分かったこと）

計画の根拠になるので、実装を読んで確かめた内容を残す。

- `TreeStore.unload_source` / `unload_tree` は**ディスクアクセスをしない**
  （プールと `clip_mask` を捨て、`clip_history` を消して `_update_visible_indices` を呼ぶだけ）。
  一括で回しても I/O は増えない
- 両者とも**冪等**（未ロードなら即 return）。呼ぶ前に「本当にロード済みか」を確かめなくてよい
- `unload_tree` だけが `dirty_trees` にある個体で `ValueError` を投げる。
  自動保存下では `create_tree` の直後に必ず保存されるため通常は起きないが、
  **保存に失敗した直後**には起こりうる（`docs/autosave_plan.md` §2.3）。
  `unload_source` は `pending` が残っていても失われないので拒否しない
- ロード / アンロード後の後処理は `MistApp._after_load_change(was_empty)` に集約済み。
  一括解除でも最後に 1 回呼べばよい
- 右クリックメニューは `RightPanel._show_load_menu` の 1 箇所。
  `on_chosen(not loaded)` を呼ぶので、`loaded=True` で渡せばそのまま「アンロード」になる
- `update_loaded_sources` / `update_loaded_trees` は**ロード済みだけ**を受け取る
  （`main.py` 側でフィルタ済み）。したがって `self._loaded_source_rows` /
  `_loaded_tree_rows` の件数が、そのままロード済み件数である
- 行ウィジェット（`_ClickableRow`）の子（`_LockToggle` / `_EyeToggle` / `_ColorSwatch` /
  名前ラベル）はいずれも `contextMenuEvent` を処理しないので、**右クリックは親の行へ伝播する**。
  プロジェクトパネルが同じ構造（`_make_project_row` ＋ `_InlineEditLabel`）で
  既に動いているため、ここは実証済みの前提である

---

## 3. 振る舞いの定義

### 3.1 「すべてアンロード」ボタン

1. ロード済みが 0 件ならボタンは無効（押せない）
2. 押すと確認ダイアログ
   ```
   ソース 3 件・個体 12 件をアンロードします。よろしいですか？
   ロードし直すには再度ロードが必要です。
   ```
   （件数が 0 の側は文面から省く。既定ボタンは Cancel）
3. `_show_busy("アンロード中...")` を**1 回だけ**出す
   （1 件ずつのラベル更新はしない。ディスクを読まないので一瞬で終わる）
4. **ソース → 個体**の順に回す
   - `unload_source` は失敗しない
   - `unload_tree` の `ValueError` は個体名とともに集める。**残りの個体は続けて処理する**
5. `_after_load_change(was_empty)` を 1 回
6. 拒否された個体があれば `QMessageBox.warning` で一覧を出す
7. ステータスバー: `「15 件をアンロードしました」`（拒否があれば `「12 件をアンロードしました（3 件は未保存のため残しました）」`）

### 3.2 ロード済み行の右クリック

- メニューは `_show_load_menu(row, pos, loaded=True, ...)` を呼ぶだけ。
  項目は「アンロード」「隣接ソース・個体もロード...」の 2 つになる
- 「アンロード」→ 既存の `sig_source_load_requested(sid, False)` /
  `sig_tree_load_requested(tid, False)` を発火する。**`main.py` 側は無改修**
  （未保存の個体の警告・進捗ダイアログ・ステータス表示はすべて既存の経路に乗る）
- 「隣接ソース・個体もロード...」→ 既存の `sig_adjacent_load_requested(kind, ident)`。
  追加ロードなのでロード済みの行でも意味がある（`docs/adjacent_load_plan.md` §3.3 と同じ理由）
- **行のハイライトは変えない。** ロード済みパネルのハイライトは 3D ビューの強調と
  Identify に連動しており、右クリックで飛ぶと「見ているもの」が変わってしまう。
  プロジェクトパネルの右クリックハイライト（見た目だけ）とは別物として扱う
- インライン編集中（Tree 名をダブルクリックして `QLineEdit` が出ている状態）の右クリックは
  `QLineEdit` 標準の編集メニューが出る。これは**そのまま許容する**

---

## 4. ファイル別の変更

### 4.1 `ui/right_panel.py` — シグナル

追加は 1 本だけ。

```python
sig_unload_all_requested = pyqtSignal()   # 「ロード済み」を全てアンロードする要求
```

行のアンロードは既存の `sig_source_load_requested` / `sig_tree_load_requested` を
`load=False` で流用する。**「ロード済みパネル専用のアンロードシグナル」は作らない**
（`main.py` に同じ処理のスロットが 2 つ増えるだけのため）。

シグナルのコメントも直す。現在「プロジェクト行の右クリックから」と書いてある 2 本は
「プロジェクト行／ロード済み行の右クリックから」になる。

### 4.2 `ui/right_panel.py` — ボタン

- `PyQt5.QtWidgets` の import に `QPushButton` を追加
- `_make_loaded_group` の `v.addWidget(inner, stretch=1)` の**後ろ**に置く

```python
self._btn_unload_all = QPushButton("すべてアンロード")
self._btn_unload_all.setFocusPolicy(Qt.NoFocus)          # Space を奪わせない（既存ボタンの慣習）
self._btn_unload_all.setEnabled(False)
self._btn_unload_all.clicked.connect(self.sig_unload_all_requested.emit)
```

- レイアウトは `QVBoxLayout` に直接入れず、左右 4px・上下 4px のマージンを持つ
  `QHBoxLayout` でくるむ（スクロール領域と同じ内側余白に揃える）
- 有効・無効はパネル内部で完結させる

```python
def _update_unload_all_enabled(self):
    self._btn_unload_all.setEnabled(
        bool(self._loaded_source_rows) or bool(self._loaded_tree_rows))
```

  `update_loaded_sources` と `update_loaded_trees` の**末尾でそれぞれ呼ぶ**。
  `main.py` から件数を渡す新 API は要らない（両メソッドは既にロード済みだけを受け取っている）

### 4.3 `ui/right_panel.py` — ロード済み行の右クリック

`update_loaded_sources` のループ内、`self._loaded_source_rows[source_id] = row` の直前に:

```python
row.setContextMenuPolicy(Qt.CustomContextMenu)
row.customContextMenuRequested.connect(
    lambda pos, sid=source_id, r=row: self._on_loaded_row_context_menu(r, pos, True, sid)
)
```

`update_loaded_trees` も同様（`is_source=False`、`tid`）。新しいハンドラ:

```python
def _on_loaded_row_context_menu(self, row, pos, is_source: bool, obj_id: int):
    """ロード済みパネルの行を右クリックしたときのメニュー。

    プロジェクトパネルと同じメニューを出すが、ハイライトは変更しない
    （ロード済みパネルのハイライトは3Dビューと連動するため、§3.2）。
    """
    kind = "source" if is_source else "tree"
    sig = self.sig_source_load_requested if is_source else self.sig_tree_load_requested
    self._show_load_menu(
        row, pos, True,
        lambda load, s=sig, i=obj_id: s.emit(i, load),
        lambda: self.sig_adjacent_load_requested.emit(kind, obj_id),
    )
```

`_show_load_menu` 自体は**変更しない**。docstring に「プロジェクトパネルとロード済み
パネルの両方から呼ばれる」と 1 行足すだけにする。

### 4.4 `main.py`

- 配線（`sig_adjacent_load_requested` の次の行）

```python
rp.sig_unload_all_requested.connect(self._on_unload_all_requested)
```

- ハンドラを `_on_adjacent_load_requested` の直後、`_after_load_change` の前に置く

```python
def _on_unload_all_requested(self):
    """ロード済みパネル下部の「すべてアンロード」から呼ばれる。

    ソース→個体の順に降ろす。未保存の個体は TreeStore 側で拒否されるので、
    その個体だけロード済みのまま残し、最後にまとめて警告する（§11.5）。
    """
    source_ids = list(self.store.loaded_sources)
    tree_ids = list(self.store.loaded_trees)
    total = len(source_ids) + len(tree_ids)
    if total == 0:
        return

    parts = []
    if source_ids:
        parts.append(f"ソース {len(source_ids)} 件")
    if tree_ids:
        parts.append(f"個体 {len(tree_ids)} 件")
    answer = QMessageBox.question(
        self, "すべてアンロード",
        f"{'・'.join(parts)}をアンロードします。よろしいですか？\n"
        "ロードし直すには再度ロードが必要です。",
        QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
    )
    if answer != QMessageBox.Yes:
        return

    was_empty = not self.store.has_loaded_pools()      # 常に False だが規約どおり渡す
    dlg = self._show_busy("アンロード中...")
    failed: list[str] = []
    for source_id in source_ids:
        self.store.unload_source(source_id)
    for tree_id in tree_ids:
        try:
            self.store.unload_tree(tree_id)
        except ValueError as e:
            failed.append(str(e))
    dlg.close()

    self._after_load_change(was_empty)
    if failed:
        QMessageBox.warning(self, "一部をアンロードできませんでした", "\n".join(failed))
    done = total - len(failed)
    self.panel.set_status(
        f"{done} 件をアンロードしました"
        + (f"（{len(failed)} 件は未保存のため残しました）" if failed else "")
    )
```

- `list(...)` で辞書のコピーを取ってから回すこと。`unload_*` は
  `loaded_sources` / `loaded_trees` から要素を消すので、直接回すと
  `RuntimeError: dictionary changed size during iteration` になる
- `was_empty` は `_after_load_change` の引数規約に合わせて渡すだけ。全解除の時点では
  必ず False であり、`reset_camera=was_empty and has_loaded_pools()` も False になるので
  **カメラは動かない**（何も無くなった画面でカメラが飛ばないのは意図どおり）
- 冒頭の関数一覧コメントに 1 行追加する
  ```
  MistApp._on_unload_all_requested：　ロード済みを全てアンロード（docs/unload_plan.md）
  ```

### 4.5 `ui/right_panel.py` の冒頭 docstring

このリポジトリの慣習なので必ず直す。

- 図の「ロード済み」側の説明に「行の右クリックでアンロード」「下部に全アンロードボタン」を足す
- `[シグナル]` に `sig_unload_all_requested` を追加
- `sig_source_load_requested` / `sig_tree_load_requested` /
  `sig_adjacent_load_requested` の説明を「プロジェクト行／ロード済み行の右クリックから」に直す
- `[内部処理：UI構築]` に `_on_loaded_row_context_menu` と `_update_unload_all_enabled` を追加
- 「プロジェクトパネルの行は右クリックした時点でその行を選択状態にする」の段落の末尾に
  「ロード済みパネルの行の右クリックではハイライトを変えない」と明記する

### 4.6 `CLAUDE.md`

「### Lazy loading (two pools)」節の 2 箇所を書き換える。

- `The **ロード済み** group never offers load/unload, only display control.`
  → ロード済みパネルの行の右クリックでもアンロードできること、
    ハイライトは変わらないこと、隣接ロードも同じメニューから出ることに直す
- 一括解除の段落を足す: ボタンの位置、確認ダイアログ、ソース→個体の順、
  未保存の個体は残して最後に警告、`_after_load_change` は 1 回、カメラは動かない
- 「Architecture」の `right_panel.py` の説明にある
  `no more dimmed/unloaded rows or load-menu here` は**事実でなくなる**ので直す
  （「load menu は無い」→「unload と隣接ロードのメニューはあるが、ロードは無い」）

`README.md` は v3 改修前の記述のままなので**触らない**。

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| Source / Tree それぞれに全解除ボタンを置く | ボタンが 2 個になりセクション境界も増える。「未分類だけ降ろす」需要は行の右クリックで足りる |
| 全解除ボタンを左パネル（Project グループ）に置く | 対象が「ロード済み一覧に見えているもの」なので、その一覧の直下にある方が対応が明らか。左パネルはプロジェクト単位の操作の場 |
| 確認ダイアログを出さない | データは消えないが、選択・クリップ履歴・数十秒のロード時間が失われる。誤爆のコストが片付けの手間より大きい |
| ボタンを常時有効にし、0 件なら no-op | `docs/view_preset_plan.md` §5.4 はそうしたが、あちらは「有効・無効の同期 API を増やしたくない」ためだった。ここは RightPanel が自分の行数で判定できるので、新しい API を 1 本も増やさずに無効化できる |
| `TreeStore.unload_all()` を core に足す | 部分成功（未保存の個体だけ残す）の戻り値設計が要る。それは UI の都合であって永続層の仕様ではない。`core/` を触らない方針を崩さない |
| 未保存の個体が 1 つでもあれば全体を中止する | 全解除の目的はメモリを空けることなので、降ろせる分を降ろす方が目的に合う。残ったものは一覧に見えたままなので迷子にならない |
| 未保存の個体を先に自動保存してから降ろす | 自動保存下でここに来るのは「保存に失敗した直後」だけ。同じ保存を黙って再試行して、また失敗したときの挙動が読めなくなる |
| 1 件ずつ進捗ラベルを更新する（隣接ロードと同じ形） | 隣接ロードはディスクを読むので数秒〜数十秒かかるが、アンロードは I/O が無い。ラベル更新のための `processEvents` の方が高くつく |
| 全解除のあとカメラを初期位置に戻す | ロード / アンロードでカメラを動かすのは「空 → 最初の 1 件」のときだけ、という既存規則を崩す |
| ロード済み行の右クリックでも行をハイライトする | ロード済みパネルのハイライトは 3D ビューの強調と Identify に連動している。右クリックで強調対象が飛ぶ |
| ロード済み行のメニューを「アンロード」だけにする | `_show_load_menu` を分岐させる必要が出る。隣接ロードは追加ロードなのでロード済みの行でも意味があり、既に「常に出す」と決めてある |
| 右クリックメニューに「これ以外をすべてアンロード」を足す | 使いどころはあるが、今回のスコープ外。入れるなら `_on_unload_all_requested` に除外 id を渡す形で後から足せる |
| ロード済みパネルの複数行選択 → まとめてアンロード | 現状のパネルは複数選択の概念を持たない（ハイライトは常に 1 つ）。選択モデルの追加は別案件 |

---

## 6. 持ち越し

- **一括アンロードのインデックス再構築が O(N²)。** `unload_source` / `unload_tree` は
  毎回 `_update_visible_indices()` を呼ぶ。ディスク I/O が無いぶんロード時ほど
  致命的ではないが、数十件のプールで体感が出るなら `core` 側に一括 API を置く
  （`docs/adjacent_load_plan.md` の同じ持ち越しと対になる）
- **`clip_history` は最初の 1 件で消える。** アンロードのたびにクリアされる仕様なので、
  全解除では 1 件目の時点で消える。挙動は現状どおりで変わらない
- **ロード済みパネルに複数選択が無い。** 「選んだ数件だけ降ろす」は今回も 1 件ずつになる

---

## 7. 手動確認

1. ソース 2 件・個体 3 件をロード → ボタンが有効になっている
2. 何もロードしていない状態 → ボタンが無効（グレーアウト）で押せない
3. ボタンを押す → 「ソース 2 件・個体 3 件をアンロードします」と件数が正しく出る
4. Cancel を押す → 何も降りない。3D ビューもパネルも変わらない
5. Yes を押す → ロード済みパネルが両セクションとも空になり、3D ビューから点が消え、
   プロジェクトパネルのドットが全て灰色になり、ボタンが無効に戻る
6. 全解除の直後 → Height Clip グループが無効化され、カメラは動いていない
7. 全解除の直後にソースを 1 件ロード → カメラがその点群に合う（`was_empty` の経路が生きている）
8. ソースだけロードして全解除 → 確認文が「ソース N 件をアンロードします」だけになる
9. ロード済みパネルのソース行を右クリック → 「アンロード」「隣接ソース・個体もロード...」が出る
10. 「アンロード」を選ぶ → その行だけ消え、プロジェクトパネルのドットが灰色になる
11. 行のロック・目・色見本の**上で**右クリック → 同じメニューが出る（親へ伝播している）
12. 行を左クリックでハイライト → 別の行を右クリックしてキャンセル → **ハイライトは動かない**
13. Tree 行の名前をダブルクリックして編集中に右クリック → `QLineEdit` の編集メニューが出る（許容）
14. ロード済み行から「隣接ソース・個体もロード...」→ 既存のダイアログが開き、追加ロードできる
15. 個体を作成 → （自動保存が走る）→ 全解除 → 警告なしで全部降りる
16. 個体を 1 つロードして右クリックでアンロード → 既存の経路どおりステータスに名前が出る

---

## 8. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/unload_plan.md` に沿って
> 「すべてアンロード」ボタンとロード済み行の右クリックアンロードを実装してください。
>
> 1. `ui/right_panel.py` に `sig_unload_all_requested` を 1 本追加する（§4.1）。
>    行のアンロードは既存の `sig_source_load_requested` / `sig_tree_load_requested` に
>    `load=False` を流すこと。**新しいアンロード用シグナルを増やさないこと。**
> 2. `_make_loaded_group` の内側 QSplitter の下に「すべてアンロード」ボタンを置き、
>    `_update_unload_all_enabled()` を `update_loaded_sources` /
>    `update_loaded_trees` の末尾から呼ぶ（§4.2）。`main.py` から件数を渡す
>    新しい API は作らないこと。
> 3. ロード済みパネルの各行に `Qt.CustomContextMenu` を設定し、
>    `_on_loaded_row_context_menu` から既存の `_show_load_menu` を
>    `loaded=True` で呼ぶ（§4.3）。**ハイライトは変更しないこと。**
>    `_show_load_menu` 本体は docstring 以外変更しないこと。
> 4. `main.py` に `_on_unload_all_requested` を追加して配線する（§4.4）。
>    `loaded_sources` / `loaded_trees` は `list(...)` でコピーしてから回すこと。
>    ソース→個体の順、`ValueError` は集めて最後に 1 回警告、
>    `_after_load_change` は 1 回だけ。
> 5. `CLAUDE.md` の該当箇所を直す（§4.6）。`README.md` は触らない。
>
> `core/tree_store.py` と `core/project_store.py` には**一切触れないこと**。
> 既存のテストも 1 件も書き換えないこと。
>
> 各ファイル冒頭の関数一覧コメント・シグナル一覧はこのリポジトリの慣習なので、
> 追加したメソッド・シグナルを必ず反映すること（§4.5）。
> 終わったら `pytest tests/ -q` を実行し、件数と結果を報告すること。
> コミットはしないこと。
