# 個体を未分類に戻す（un-assign）

一度作った個体を削除し、その全点を**由来ソースの未分類点へ戻す**ための計画。
`docs/data_structure.md` §6.4 の表に最初から書かれている 3 行目
（「個体を削除して未分類に戻す」）の実装であり、新しい設計を足すものではない。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **ディレクトリ構造・ファイル形式・目録のスキーマは一切変わらない。**
  `core/project_store.py` には触れない
- `core/tree_store.py` に**公開メソッド 1 本**（`unassign_tree`）を足す。既存メソッドは変更しない
- テストは `core/` が対象なので、`tests/test_tree_store.py` に**新規 8 件**を足す

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 戻す単位 | **個体まるごとだけ。** 「選択した点だけを未分類に戻す」は今回入れない（§5） |
| 入口 | **個体行の右クリックメニュー「未分類に戻す」。** プロジェクトパネル／ロード済みパネルの両方。ソース行には出さない |
| 未ロードの個体 | **自動でロードしてから戻す。** `unassign_tree` の冒頭で `load_tree` を呼ぶ（冪等） |
| 由来ソースが未ロードのとき | ロードしない。`pending` に記録するだけ（次の `load_source` が `==0` の点として載せる） |
| 確認ダイアログ | **点数つきで毎回確認する**（`QMessageBox.question`、既定は Cancel） |
| tree_id | **欠番のまま。** `next_tree_id` は戻さない。削除した ID は二度と再利用しない |
| 個体名 | 解放される。同じ名前で作り直すことはできるが、ID は別になる |
| 保存 | 自動保存に乗せる（`_on_create_tree` と同じ形。UI 側で `save()` を呼ぶ） |
| 取り消し | **足さない。** `prev_rev` への手動切り戻しのみ（v3 §11 のまま）。ただし**次の保存でデータが回収される**ので、確認ダイアログでその旨を伝える（§3.4） |
| 複数個体まとめて | 今回はスコープ外。1 件ずつ |

---

## 2. 前提の確認（コードを読んで分かったこと）

計画の根拠になるので、実装を読んで確かめた内容を残す。

- **設計書に既に載っている操作である。** `docs/data_structure.md` §6.4 の表:
  「個体を削除して未分類に戻す ／ 必要なロード: その個体（＋戻す先のソースがロード済みなら
  未分類プールにも追加） ／ 処理: 個体プールを破棄」。今回やるのはこの 1 行の実装であり、
  データ構造の変更は伴わない
- `TreePool` は `source_id` / `local_id` を自分で持つ（`tree_store.py:277`）。したがって
  **由来ソースを 1 つもロードしていなくても戻せる**。`_record_pending(sid, local_ids, 0)` を
  積むだけでよく、これは個体間の点の移動（§7.2）とまったく同じ性質である
- 点が「未分類になる」の実体は **`assignment` が 0 になること**であって、未分類プールに
  居ることではない。未分類プールはその射影に過ぎない（`load_source` が `==0` を
  `flatnonzero` して作る）。よって
  - 由来ソースが**ロード済み**なら、不変条件 11（2 プールが交わらない）を保つために
    未分類プールへ点を**追加しなければならない**（追加しないと、その点はどのプールにも
    居ない＝画面から消えたまま次のロードまで復活しない）
  - 由来ソースが**未ロード**なら、メモリ上でやることは何も無い。`load_source` が
    `pending` を先に適用してから `==0` を取るので（`tree_store.py:600`）、
    次にロードしたとき自然に未分類点として現れる
- `save()` は `pending` のあるソースについて `n_assigned` を**書いた配列から数え直す**
  （`tree_store.py:1001`）。したがってメモリ側の `n_assigned` の増減は保存時に必ず
  正される。メモリ側で減算するのは、保存までの間に右パネルの「未分類 %」を
  正しく出すためである
- `save()` は `dirty_trees` の個体がロードされていないと `RuntimeError`（`tree_store.py:987`）。
  削除した個体は `dirty_trees` から**必ず外す**必要がある
- `_collect_garbage` は「現在の目録」と「1 つ前の目録」の**両方**から参照されない
  `data/Trees/<tid>/` を消す（`project_store.py` の `collect_garbage`）。削除の世代 R では
  prev が R-1（まだその個体を持つ）なので**ファイルは残る**。さらに 1 回保存して世代が
  R+1 になった時点で消える。つまり**「戻した直後の 1 世代だけは `project.json` の手動
  切り戻しで復活できる」**——これが確認ダイアログの文面の根拠になる
- 目録から行が消えるので、反映には**新しい世代が必要**。これはリネーム（v3 §5.6）と
  同じ性質であり、同じ規則（未保存の変更があれば次の保存に相乗り）が使える
- 0 点の個体は実在しうる（`create_tree` が既存個体から全点を奪うと、奪われた側が 0 点で
  目録に残る。v3 §11「空になった個体の自動削除は実装しない」）。この個体を戻すときは
  `pending` が 1 件も積まれないため、**リネームと同じ「目録だけの世代」を作る経路が要る**
- `_after_load_change(was_empty)` がロード／アンロード後の後処理を一箇所に集めている
  （選択の破棄・両パネルの再構築・ビュー範囲・再描画・タイトル）。プールの構成が変わる
  今回もこれをそのまま使える
- `_show_load_menu`（`right_panel.py:375`）は**ソース行・個体行・プロジェクト行・
  ロード済み行のすべてが通る唯一のメニュー**。個体行だけに項目を足すには引数が 1 つ要る
- **`menu.exec_()` は何も選ばずに閉じると `None` を返す。** 項目を条件付きで作ると
  `act_unassign` が `None` になり、キャンセル時に `chosen is act_unassign` が真になる。
  `act_unassign is not None` のガードが必須（`docs/rename_tree_plan.md` と同じ落とし穴）
- 未分類プールの `local_id` は `load_source` 直後は昇順だが、**昇順であることに依存した
  コードは 1 行も無い**（`grep local_id` で確認。エクスポートはプールを使わずディスクの
  npy から直接読む）。末尾に追加して構わない

---

## 3. 振る舞いの定義

### 3.1 対象

- 個体行（プロジェクトパネル／ロード済みパネルの両方）の右クリックメニューに
  **「未分類に戻す」**を出す。区切り線を 1 本挟み、**メニューの最後**に置く
- ソース行には出さない（ソースの削除は提供しない。v3 §11）
- ロード状態で出し分けない。未ロードの個体でも出す

### 3.2 処理の順序（`TreeStore.unassign_tree`）

1. `load_tree(tree_id)` … `local_id` が無いと戻せない。冪等なのでロード済みなら何もしない
2. 個体プールの `source_id` を `np.unique` で回し、ソースごとに
   - `_record_pending(sid, local_ids, 0)` … `assignment` を 0 に戻す予約
   - `meta.sources[sid].n_assigned -= len(local_ids)`
   - **そのソースがロード済みなら**未分類プールへ追加
     （`xyz` を `vstack`、`local_id` を `concatenate`、`clip_mask` に `True` を連結）
3. 個体を捨てる … `loaded_trees` / `meta.trees` から削除、`dirty_trees` から除外、
   `clip_mask[("tree", tid)]` / `tree_visible` / `tree_locked` / `tree_colors` を pop
4. `clip_history.clear()` → `_update_visible_indices()`
5. `has_unsaved_changes()` が偽なら（＝0 点の個体だった）その場で目録だけの世代を作って
   `True` を返す。真なら `False` を返し、次の `save()` に載せる

**巻き戻しは持たない。** 失敗しうるのは手順 1（ディスクを読む）だけで、そこは
まだ何も変更していない。手順 2 以降はメモリ操作だけなので途中で失敗しない。

### 3.3 `pending` が打ち消し合う場合

作成直後（自動保存が失敗した状態など）に戻すと、同じ `local_id` に対して
`[(lids, tid), (lids, 0)]` の 2 件が積まれる。`load_source` も `save()` も
**積んだ順に適用する**ので最終値は 0 になり、正しい。
差分を畳み込む最適化はしない（§5）。

### 3.4 確認ダイアログ

```
tree_012（35,210 pts）を未分類に戻します。個体は削除されます。
元に戻せるのは次の保存までです。よろしいですか？
```

- 点数は**目録**（`meta.trees[tid].n_points`）から出すので、未ロードの個体でも出せる
- 既定ボタンは Cancel
- 「元に戻せるのは次の保存まで」は §2 のゴミ回収の挙動そのままである。
  戻した世代 R では `data/Trees/<tid>/` がまだ残っており、`project.json` を
  R-1 に手で書き換えれば個体は復活する。次の保存（R+1）で回収されて復旧不可能になる

### 3.5 実行後

- `_after_load_change(was_empty=False)` を 1 回 … 選択を捨て、両パネルを作り直し、
  ビュー範囲を更新し、再描画し、タイトルを更新する
- 続けて `store.save()`（自動保存。`_on_create_tree` と同じ形）
- ステータスバー:
  `「tree_012 を未分類に戻しました（35,210 pts / 世代 000007-ab12）」`
  由来ソースが未ロードの点を含む場合は
  `「（うち 12,004 pts は未ロードのソース由来のため表示されません）」`を続ける

### 3.6 3D ビューの見え方

- 由来ソースがロード済み … その点はソース色の未分類点として**即座に現れる**
- 由来ソースが未ロード … 画面から**消える**。そのソースをロードすれば現れる。
  未ロードのソースの点はもともと表示されていないので挙動として一貫している
- そのソースの eye が OFF なら、戻した点も非表示のまま（ソースの表示フラグに従う）
- Height Clip は掛かったまま（追加した行も `_update_visible_indices` で同じ Z 判定を受ける）

---

## 4. ファイル別の変更

### 4.1 `core/tree_store.py` — `unassign_tree`

`rename_tree` の直前（`create_tree` の直後）に置く。

```python
def unassign_tree(self, tree_id: int) -> bool:
    """個体を削除し、その全点を由来ソースの未分類点へ戻す（§6.4 の3行目）。

    点が「未分類になる」の実体は assignment が 0 に戻ることであり、未分類プールは
    その射影に過ぎない。したがって由来ソースがロード済みならプールへ追加し、
    未ロードなら pending に積むだけでよい（次の load_source が pending を適用して
    から ==0 を取るため、自然に未分類点として現れる）。

    個体プールが source_id / local_id を自分で持っているため、**由来ソースを1つも
    ロードしていなくても実行できる**（§7.2 と同じ性質）。個体そのものは local_id が
    要るので、未ロードならここでロードする（load_treeは冪等）。

    奪われた点は元の持ち主へは戻らない。個体Bが個体Aから奪った点を含む場合、
    Bを戻すとその点は未分類（0）になり、Aには帰らない。「un-assign」の意味どおり。

    目録から個体の行が消えるため、反映には新しい世代が必要になる。規則は
    `rename_tree` と同じ（v3 §5.6 / §5.7）:
      - 未保存の変更が残らない場合（0点の個体）… その場で目録だけの世代を作る
      - 未保存の変更がある場合 … 次の save() に相乗りさせる

    tree_id は欠番のまま残す（next_tree_id を戻さない）。1つ前の世代の目録が
    同じIDで別のデータを指しているため、再利用すると切り戻しが壊れる。

    Returns
    -------
    その場で新しい世代を作ったか（Falseなら次回の保存に載る）
    """
    self.load_tree(tree_id)  # local_id が要る。ロード済みなら何もしない
    pool = self.loaded_trees[tree_id]

    for sid in np.unique(pool.source_id):
        sid = int(sid)
        rows = pool.source_id == sid
        local_ids = pool.local_id[rows]
        self._record_pending(sid, local_ids, 0)
        if sid in self.meta.sources:
            # 保存時に書いた配列から数え直されるが、保存までの右パネル表示のために合わせる
            self.meta.sources[sid].n_assigned -= int(len(local_ids))
        src = self.loaded_sources.get(sid)
        if src is None:
            continue  # 未ロード。pendingだけで足りる
        key = (POOL_SOURCE, sid)
        mask = self.view_state["clip_mask"].get(key)
        if mask is None:
            mask = np.ones(len(src.xyz), dtype=bool)
        # clip_mask は追加前の長さで作ってから連結する（順序を逆にすると長さがずれる）
        self.view_state["clip_mask"][key] = np.concatenate(
            [mask, np.ones(len(local_ids), dtype=bool)])
        src.xyz = np.vstack([src.xyz, pool.xyz[rows]])
        src.local_id = np.concatenate([src.local_id, local_ids]).astype(np.int32)

    del self.loaded_trees[tree_id]
    del self.meta.trees[tree_id]
    self.dirty_trees.discard(tree_id)  # 外さないと save() が「ロードされていない」で落ちる
    self.view_state["clip_mask"].pop((POOL_TREE, tree_id), None)
    self.view_state["tree_visible"].pop(tree_id, None)
    self.view_state["tree_locked"].pop(tree_id, None)
    self.tree_colors.pop(tree_id, None)
    # プール構成が変わりUndoの差分が意味を失うため履歴を捨てる（create_treeと同じ扱い）
    self.view_state["clip_history"].clear()
    self._update_visible_indices()

    if self.folder is None or self.has_unsaved_changes():
        return False
    prev_cat = self._commit_generation(ps.new_rev_id(self.meta.rev))
    self._collect_garbage(prev_cat)
    return True
```

注意点:

- `_record_pending` は `len(local_ids) == 0` で何もしない。0 点の個体では
  `pending` が空のまま最後の分岐に落ち、目録だけの世代が作られる
- `np.unique(pool.source_id)` は `uint16` を返すので `int(sid)` に直す
  （`pending` のキーと `meta.sources` のキーは `int`）
- `clip_mask` を先に作ってから `src.xyz` を差し替える。順序を逆にすると
  `len(src.xyz)` が追加後の長さになり、マスクが二重に伸びる
- `meta.sources` に `sid` が無いことは現状ありえない（ソースは削除できない）が、
  `n_assigned` の減算だけは防御的に `in` で囲む
- 冒頭 docstring の関数一覧（`[編集（§6.4）]` の節）に 1 行足す:
  `TreeStore.unassign_tree ：　個体を削除し全点を由来ソースの未分類点へ戻す`

### 4.2 `ui/right_panel.py` — シグナル

```python
sig_tree_unassign_requested = pyqtSignal(int)   # 個体を未分類に戻す要求 (tree_id)
```

冒頭 docstring の `[シグナル]` に 1 行追加する。

### 4.3 `ui/right_panel.py` — メニュー

`_show_load_menu` に**任意引数を 1 つ**足す。既存の呼び出し（ソース行）は無変更で通る。

```python
def _show_load_menu(self, row: QWidget, pos, loaded: bool, on_chosen, on_adjacent,
                    on_unassign=None):
    """行の右クリックメニュー（... 既存の説明 ...）。

    `on_unassign` を渡した行（個体行のみ）には区切り線と「未分類に戻す」を足す
    （docs/unassign_tree_plan.md §3.1）。破壊的な操作なので最後に置く。
    """
    menu = QMenu(self)
    act_load = menu.addAction("アンロード" if loaded else "ロード")
    act_adjacent = menu.addAction("隣接ソース・個体もロード...")
    act_unassign = None
    if on_unassign is not None:
        menu.addSeparator()
        act_unassign = menu.addAction("未分類に戻す")
    chosen = menu.exec_(row.mapToGlobal(pos))
    if chosen is act_load:
        on_chosen(not loaded)
    elif chosen is act_adjacent:
        on_adjacent()
    elif act_unassign is not None and chosen is act_unassign:
        on_unassign()
```

**`act_unassign is not None` のガードを必ず付ける。** `menu.exec_()` は
キャンセル時に `None` を返すため、ソース行（`act_unassign is None`）で
順序を逆にすると全キャンセルが「未分類に戻す」になる。

呼び出し側 2 箇所で、個体のときだけ `on_unassign` を渡す。

- `_on_project_row_context_menu`（末尾）

```python
    self._show_load_menu(
        row, pos, loaded, on_chosen,
        lambda: self.sig_adjacent_load_requested.emit(kind, obj_id),
        None if is_source else (lambda: self.sig_tree_unassign_requested.emit(obj_id)),
    )
```

- `_on_loaded_row_context_menu` も同じ形で 1 引数追加する

### 4.4 `main.py` — 配線とハンドラ

配線は `rp.sig_tree_renamed.connect(...)` の次の行:

```python
rp.sig_tree_unassign_requested.connect(self._on_tree_unassign_requested)
```

ハンドラは `_on_tree_renamed` の直後に置く:

```python
def _on_tree_unassign_requested(self, tree_id: int):
    """個体行の右クリック「未分類に戻す」から呼ばれる（docs/unassign_tree_plan.md）。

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
        self, "未分類に戻す",
        f"{name}（{n_points:,} pts）を未分類に戻します。個体は削除されます。\n"
        "元に戻せるのは次の保存までです。よろしいですか？",
        QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel,
    )
    if answer != QMessageBox.Yes:
        return

    dlg = self._show_busy("未分類に戻しています...")
    try:
        self.store.unassign_tree(tree_id)
    except Exception as e:
        dlg.close()
        QMessageBox.critical(self, "エラー", str(e))
        return

    if self._highlighted_tree_id == tree_id:
        self._highlighted_tree_id = None  # 消えた個体をハイライト対象にしたままにしない
    self._after_load_change(was_empty=False)

    dlg.setLabelText("保存中...")
    QApplication.processEvents()
    try:
        self.store.save()
    except Exception as e:
        dlg.close()
        QMessageBox.critical(self, "エラー", f"自動保存に失敗しました:\n{e}")
        return
    dlg.close()
    self.panel.set_status(
        f"{name} を未分類に戻しました（{n_points:,} pts / 世代 {self.store.meta.rev}）"
        + (f"（うち {hidden:,} pts は未ロードのソース由来のため表示されません）"
           if hidden else "")
    )
```

- `name` / `n_points` は**実行前に取る**。`meta.trees[tree_id]` は消えるため
- `unassign_tree` が 0 点の個体でその場の世代を作った場合、続く `save()` は
  `False` を返して何も書かない。`meta.rev` はどちらの経路でも更新済みなので
  ステータスの表示はそのままで正しい
- 冒頭の関数一覧コメントに 1 行追加する
  ```
  MistApp._on_tree_unassign_requested：　個体を未分類に戻す（docs/unassign_tree_plan.md）
  ```

### 4.5 `docs/data_structure_v3.md`

§5.6（名前の変更）の直後に §5.7 を足す。目録の側の帰結は v3 に書かれていない。

```markdown
### 5.7 個体の削除（未分類に戻す）

個体を削除し、その点を由来ソースの未分類点へ戻す（v2 §6.4 の 3 行目）。
`trees[tid]` の行が目録から消えるため、リネームと同じく**新しい世代の作成が必要**である。

- `pending` に `(local_id 配列, 0)` が積まれるので、通常は次の保存でその世代が作られる
- 0 点の個体では `pending` が空になるため、§5.6 と同じく**その場で目録だけの世代**を作る
- `next_tree_id` は戻さない。削除した `tid` は再利用しない
  （1 つ前の世代の目録が同じ `tid` で別のデータを指しているため）

**ゴミ回収との関係。** 削除の世代 R の時点では 1 つ前（R-1）がまだその個体を参照して
いるので、`data/Trees/<tid>/` は残る。つまり `project.json` を R-1 に書き換えれば
個体は復活する。次の保存（R+1）で prev が R になり、参照されなくなった
`data/Trees/<tid>/` が回収される。**戻せるのは 1 世代のあいだだけ**である。
```

あわせて §10.4 の見出しを「個体の作成 / 編集 / 削除」とし、削除は §5.7 を見るよう
1 行足す。`docs/data_structure.md`（v2）は §6.4 に既に記載があるので**触らない**。

### 4.6 `CLAUDE.md`

`### Individual (tree) creation flow` の末尾に段落を足す（見出しは変えない）。

- 右クリック「未分類に戻す」→ `sig_tree_unassign_requested` →
  `MistApp._on_tree_unassign_requested` → `TreeStore.unassign_tree` の経路
- 確認ダイアログは目録の点数だけで出せること（未ロードでも出る）
- `unassign_tree` が必要なら `load_tree` を自分で呼ぶこと
- 由来ソースがロード済みなら未分類プールへ追加し、未ロードなら `pending` だけ積むこと
  （不変条件 11 を保つのが追加の理由）
- `dirty_trees` から外さないと `save()` が落ちること
- `next_tree_id` は戻らないこと、ゴミ回収で 1 世代後にデータが消えること
- `### Lazy loading (two pools)` の右クリックメニューの説明に「個体行には
  『未分類に戻す』が出る」ことを 1 行足す

`README.md` は v3 改修前の記述のままなので**触らない**。

---

## 5. テスト（`tests/test_tree_store.py` に追記）

既存のヘルパー（`assert_pools_disjoint` / `_data_file_set` / `built_project`）を使う。
`built_project` は source1 が 10 点（index 2,3 → tree1 / 6 → tree2）、
source2 が 8 点（index 1,4 → tree1 / 7 → tree2）。

| テスト名 | 確かめること |
|---|---|
| `test_unassign_tree_returns_points_to_a_loaded_source` | source1/2 をロードして tree1 を戻す。未分類プールが 7→9 点・5→7 点に増え、`local_id` に 2,3 と 1,4 が含まれ、`meta.trees` から 1 が消え、`n_assigned` が 3→1 / 3→1 に減り、`pending[1]` の末尾が `(…, 0)`、`assert_pools_disjoint` が通る |
| `test_unassign_tree_works_with_no_source_loaded` | ソースを 1 つもロードせずに tree1 を戻す → `pending` に 2 ソース分が積まれ、`save()` 後に `assignment` の index 2,3 / 1,4 が 0、再オープンで `meta.trees` に 1 が無く、`unclassified_percent()` が上がっている。`check_refs` が空 |
| `test_unassign_tree_loads_the_tree_if_needed` | `load_tree` を呼ばずに `unassign_tree(2)` → 例外なく完了し、`loaded_trees` に 2 が残っていない |
| `test_unassign_a_freshly_created_tree_lets_save_succeed` | `create_tree` → `save()` せずに `unassign_tree` → `save()` が `RuntimeError` を出さず、`data/Trees/<新tid>/` が 1 つも書かれない（`_data_file_set` の差分）。`assignment` が元に戻っている |
| `test_unassign_an_empty_tree_commits_a_catalog_only_generation` | tree2 の全点を新個体へ奪って `save()`（tree2 が 0 点で残る）→ `unassign_tree(2)` が `True` を返し、`meta.rev` が進み、`data/` のファイル集合が増えず、再オープンで tree2 が無い |
| `test_unassign_tree_keeps_next_tree_id` | 戻す前後で `next_tree_id` が変わらない。再オープンしても変わらない |
| `test_unassign_tree_does_not_return_points_to_the_previous_tree` | tree1 の点を新個体へ移して `save()` → その新個体を戻す → 戻った点は**未分類**になり tree1 には入っていない（`assignment` が 0、tree1 の `n_points` が変わらない） |
| `test_unassign_tree_keeps_data_for_one_generation_then_collects_it` | 戻した直後は `data/Trees/0001/` が残っている（1 世代の切り戻しが効く）→ さらに別の個体を作って `save()` → `data/Trees/0001/` が消えている |

`clip_mask` の長さについては `test_unassign_tree_returns_points_to_a_loaded_source` の中で
`len(view_state["clip_mask"][(POOL_SOURCE, 1)]) == len(loaded_sources[1].xyz)` を
1 行確認しておく（`_update_visible_indices` が `mask[idx]` で落ちないことの担保）。

UI 側（右クリックメニュー・確認ダイアログ・ステータス表示）は `tests/` の対象外。

---

## 6. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| 選択した点だけを未分類に戻す（部分 un-assign） | 需要はあるが、`create_tree` の逆操作として「選択行 → 未分類へ返す」を core に足し、左パネルにボタンを 1 個増やすことになる。今回は個体まるごとに絞る。core 側を `unassign_tree` ではなく「選択行を返す」1 本にしておけば後から入口だけ足せる形にはなるが、その汎用化を今やると確認ダイアログ・空になった個体の自動削除・選択の破棄範囲まで決め直しになる |
| ロード済みの個体だけを対象にする（未ロードでは項目を出さない） | 実装は軽いが、プロジェクトパネルには未ロードの個体がずらりと並んでいる。そこから消したいときに「まずロード」を強いるのは操作が増えるだけで、ロードは `unassign_tree` が自分でやれる |
| `local_id.npy` / `source_id.npy` だけを読んでプールに載せずに戻す | 一見軽いが、由来ソースがロード済みなら未分類プールへ返す `xyz` が要る。結局 3 ファイル読むことになり、`load_tree` を使わない理由が無くなる |
| 個体プールから未分類プールへ「点を移す」と考える（`_shrink_*` の対称形として実装） | 未分類プールは `assignment==0` の射影であって独立した真値ではない。「0 に戻す」を一次の操作にしないと、未ロードのソースの扱いが例外処理になる |
| 奪った点を元の個体へ返す（un-assign ではなく undo） | どの点がどの個体から来たかは保持していない（`TreePool` は `source_id`/`local_id` だけを持つ）。履歴を持たせる別案件になる。「un-assign」の語義も未分類化である |
| `pending` の打ち消し（`(lids, tid)` と `(lids, 0)` を畳み込む） | 適用順で正しい値になるので不要。畳み込みは `local_id` の集合演算になり、`pending` が「積むだけ・順に適用するだけ」という一番単純な性質を失う |
| 確認なしで即実行 | 右クリックの隣がロード／アンロードで、押し間違いが起きうる。しかも取り消し手段が `project.json` の手動編集しかなく、次の保存でデータが回収される。ここは確認する側 |
| 確認ダイアログに「元に戻す」ボタンを付ける／Undo を入れる | ロールバック UI を作らないという v3 §11 の決定を覆すことになる。1 世代の切り戻しが効くことを文面で伝えるに留める |
| `next_tree_id` を戻して ID を再利用する | 1 つ前の世代の目録が同じ `tid` で別のデータを指す。切り戻しとゴミ回収の両方に検証が要る割に、得られるのは「番号が飛ばない」だけ |
| 削除した個体名を予約して再利用を禁止する | 個体名の一意性そのものが現状どこでも検査されていない（`docs/rename_tree_plan.md` の持ち越し）。この案件で決めることではない |
| `meta.sources[sid].n_assigned` を触らず保存時の数え直しだけに任せる | 保存は直後に走るので実害は小さいが、保存が失敗したときに右パネルの「未分類 %」が個体を戻したのに減らないまま残る |
| 未分類プールの `local_id` を昇順に保つため追加後にソートする | 昇順に依存するコードは無い（§2）。再ロードすれば昇順に戻る。M+K 点のソートを毎回走らせる理由が無い |
| `unassign_tree` を「複数個体をまとめて」受け取る形にする（`list[int]`） | 1 世代にまとめられる利点はあるが、部分失敗の戻り値設計が要る。まとめ操作は複数選択の UI が無い今は使えない（`docs/unload_plan.md` の同じ判断） |
| ソースの削除も同じメニューで提供する | そのソースを参照する全個体の行を一括削除する必要がある（不変条件 6）。v2 §13 / v3 §11 で提供しないと決めてある |
| 空になった個体をこの機会に自動削除する | v3 §11 で「実装しない」と決めてある。`unassign_tree` は人が明示的に消すときだけ動く |

---

## 7. 持ち越し

- **部分 un-assign が無い。** 切りすぎた一部だけを戻すには、一度個体全体を戻して
  作り直すことになる。入れるなら core 側に「選択行を未分類へ返す」を足し、
  0 点になった個体をどうするか（残す／消す）を決める必要がある
- **戻せるのは 1 世代だけ。** 次の保存で `data/Trees/<tid>/` が回収される。
  自動保存では個体を 1 つ作るだけで世代が進むため、**実質「戻した直後に何もしなければ」**である。
  文面で伝えるだけにしており、UI 上の保護は無い
- **未分類プールの `local_id` が昇順でなくなる。** 現状これに依存するコードは無いが、
  将来「未分類点を local_id 順に出す」処理を書くときは明示的にソートすること
- **`right_panel` 内部のハイライト ID が残る。** 右クリック時に立った
  `_highlighted_project_tree_id` は消えた個体の ID を指したままになる。行が無いので
  表示にも動作にも影響しないが、気になるなら `set_highlight` と対になる
  クリア API を足す（今回は足さない）
- **メニュー項目の順序。** `docs/rename_tree_plan.md` が同じメニューに「名前を変更」を
  足す予定なので、両方を入れるときは
  ロード/アンロード → 隣接 → 区切り → 名前を変更 → 区切り → 未分類に戻す の順にする
- **一括アンロード／一括ロードと同じ O(N²) 問題**は増えない（`unassign_tree` は
  `_update_visible_indices` を 1 回だけ呼ぶ）

---

## 8. 手動確認

1. ソース 1 件をロードし、その未分類点から個体を作る → その個体行を右クリック →
   「未分類に戻す」が区切り線の下に出る
2. **ソース行**を右クリック → 「未分類に戻す」は**出ない**
3. 確認ダイアログに個体名と点数が正しく出る。Cancel → 何も変わらない
4. Yes → 個体が両パネルから消え、点がソース色の未分類点として即座に現れる。
   ソースの「未分類 %」が増える。ステータスに点数と世代が出る
5. 4 の直後にウィンドウを閉じて開き直す → 個体は復活せず、未分類点のままである
   （世代が確定している）
6. **ソースを 1 つもロードせずに**、プロジェクトパネルの個体行を右クリック →
   「未分類に戻す」→ 個体が消え、ステータスに「未ロードのソース由来のため表示されません」が出る。
   そのソースをロードすると点が未分類として現れる
7. 2 ソースにまたがる個体で、**片方だけロードして**戻す → ロード済み側の点だけ現れ、
   ステータスに未ロード側の点数が出る
8. 個体をロードした状態で戻す → ロード済みパネルの Tree セクションからも消える
9. Hide で未分類点を一部隠した状態で戻す → 隠した点は隠れたまま、戻った点は表示される
   （`clip_mask` の長さが合っていないと例外になるので、ここは必ず見る）
10. Height Clip を掛けた状態で戻す → 戻った点も同じ Z 区間で切られる
11. eye を OFF にしたソースの個体を戻す → 点は現れない。eye を ON にすると現れる
12. 個体をハイライト（名前クリック）した状態で戻す → 例外なく、ハイライトが外れる
13. 個体を作った直後（自動保存が成功した状態）に戻す → `assignment` が元に戻り、
    `data/Trees/<tid>/` は残っている。さらに別の個体を作って保存 → そのフォルダが消える
14. 個体 A の点を個体 B へ移し → B を戻す → その点は**未分類**になる（A には戻らない）
15. 0 点の個体（全点を別個体に奪われたもの）を戻す → エラーなく消え、世代が 1 つ進む
16. 全個体を順に戻す → プロジェクトパネルの Tree セクションが空になり、
    ソースの「未分類 %」が 100%（`Done` ではなく `100.0%`）に戻る
17. 戻したあとに新しく個体を作る → 名前の既定値 `tree_NNN` の番号が**飛んでいる**
    （`next_tree_id` を戻していない）
18. `pytest tests/ -q` が全件通る

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/unassign_tree_plan.md` に沿って
> 「個体を未分類に戻す（un-assign）」を実装してください。
>
> 1. `core/tree_store.py` に `unassign_tree(tree_id) -> bool` を 1 本追加する（§4.1）。
>    - 冒頭で `load_tree(tree_id)` を呼ぶこと（未ロードでも動くようにする）
>    - ソースごとに `_record_pending(sid, local_ids, 0)` を積み、`n_assigned` を減らし、
>      **そのソースがロード済みのときだけ**未分類プールへ `xyz` / `local_id` を追加すること
>    - `clip_mask` は**追加前の長さで作ってから**`True` を連結すること
>    - `loaded_trees` / `meta.trees` から消し、`dirty_trees` から**必ず外す**こと
>      （外さないと `save()` が `RuntimeError` になる）
>    - `clip_history` をクリアし、`_update_visible_indices()` を 1 回呼ぶこと
>    - 最後に `rename_tree` と同じ規則で戻り値を返すこと（未保存の変更が無ければ
>      その場で `_commit_generation` ＋ `_collect_garbage`、あれば `False`）
>    - `next_tree_id` は**戻さないこと**
>    - `create_tree` / `rename_tree` / `save` / `load_*` / `unload_*` の**既存メソッドは
>      1 行も変更しないこと**。`core/project_store.py` には**一切触れないこと**
> 2. `ui/right_panel.py` に `sig_tree_unassign_requested = pyqtSignal(int)` を追加し、
>    `_show_load_menu` に任意引数 `on_unassign=None` を足して、渡されたときだけ
>    区切り線＋「未分類に戻す」をメニューの**最後**に足す（§4.3）。
>    **`act_unassign is not None` のガードを必ず入れること**（`menu.exec_()` は
>    キャンセル時に `None` を返すため）。`_on_project_row_context_menu` と
>    `_on_loaded_row_context_menu` から、**個体行のときだけ**渡すこと。
> 3. `main.py` に `_on_tree_unassign_requested` を追加して配線する（§4.4）。
>    個体名と点数は**実行前**に `meta` から取ること。確認ダイアログは既定 Cancel。
>    実行後は `_after_load_change(False)` を 1 回 → `store.save()`（`_on_create_tree` と
>    同じ形）。ハイライト対象がその個体なら `None` に戻すこと。
> 4. `tests/test_tree_store.py` に §5 の表の 8 件を追加する。
>    **既存のテストは 1 件も書き換えないこと。**
> 5. `docs/data_structure_v3.md` に §5.7 を追加し、§10.4 から参照させる（§4.5）。
>    `docs/data_structure.md`（v2）と `README.md` は触らないこと。
> 6. `CLAUDE.md` の該当箇所に追記する（§4.6）。
>
> 各ファイル冒頭の関数一覧コメント・シグナル一覧はこのリポジトリの慣習なので、
> 追加したメソッド・シグナルを必ず反映すること。
> 終わったら `pytest tests/ -q` を実行し、件数と結果を報告すること。
> コミットはしないこと。
