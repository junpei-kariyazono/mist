# アンロードで eye / lock をリセットする

Unload All のあとに同じソース・個体をロードし直すと、**アンロード前の eye（表示/非表示）と
lock がそのまま復活する**。「Unload All の時点で表示状態はリセットされる」ようにする。

原因は `view_state["source_visible"]` などが**プールの生存期間と切り離されて生き残る**ことと、
`_init_*_state` が `setdefault` で初期化しているためロード時に上書きされないことの2点。
`clip_mask` / `_vis_cache` / `_xy_cache` は既にアンロードで `pop` されているので、
**eye と lock だけがこの規約から外れている**。その穴を塞ぐ。

- 対象: `core/tree_store.py`（主）/ `main.py`（1 か所）/ `ui/loaded_tree.py`（見出し eye）/ `tests/` / `CLAUDE.md`
- **データ構造・永続層は一切変わらない。** `view_state` にキーは足さない。`core/project_store.py` にも触らない
- eye / lock はもともと保存されない実行時状態（`_sync_catalog` の docstring「表示/ロック状態も
  保存しないため、常に『全表示・ロック無し』で開始する」）。今回はその宣言を**アンロードにも効かせる**だけ
- `height_range` は対象外。ロード 0 件になった時点で `_refresh_view_bounds` が
  `set_height_range(None)` を強制済み（`main.py:652-656`）なので、既に直っている
- 色（`source_colors` / `tree_colors`）は**対象外**。§1.2

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| リセットの契機 | **アンロード全般**。Unload All 専用処理は作らない（`_on_unload_all_requested` は `unload_source` / `unload_tree` を回すだけなので自動的に直る） |
| リセットの対象 | **eye（`source_visible` / `tree_visible`）と lock（`source_locked` / `tree_locked`）の両方** |
| やり方 | アンロードで `pop`、ロードで**明示代入**（`setdefault` ではない）の二重掛け。§2.3 |
| 新しい不変条件 | **4つのフラグ辞書のキー集合 ＝ ロード済みプールの集合**。`clip_mask` / `_vis_cache` / `_xy_cache` と同じ寿命にする |
| `_init_source_state` / `_init_tree_state` | **色だけの初期化に縮める**（フラグの `setdefault` を外す）。未ロードのソースにフラグ行を作らないため |
| 見出しの一括 eye | 記憶変数 `_all_visible_state` を**廃止**し、**いま並んでいる行の実状から導出**する。§4 |
| 色 | **リセットしない**。§1.2 |
| `height_range` | 触らない（既に `_refresh_view_bounds` が面倒を見ている） |
| `clip_mask` / Undo 履歴 | 触らない（既にアンロードで `pop` / `clear` 済み） |
| `unassign_tree` | **変更なし**。既に `tree_visible` / `tree_locked` を `pop` しており（`tree_store.py:1093-1094`）、今回の規約と一致している |

### 1.1 lock も一緒にリセットする理由

eye と lock は同じ「ロード済みプールに紐づく実行時の表示状態」であり、ロード済みパネルの
同じ行の隣り合う 2 列に出ている。片方だけ寿命が違うと説明できない。

決定的なのは `unassign_tree` が**既に両方まとめて `pop` している**こと（`tree_store.py:1093-1094`）。
「個体が消えたらフラグも消える」を認めているのに「プールが降りてもフラグは残る」のは
ただの取りこぼしである。両方を同じ規則に載せる。

### 1.2 色はリセットしない理由

色は**目録（ソース・個体そのもの）に紐づく**属性で、プールのロード状態とは無関係に一覧・
テーブル・凡例で使われる。アンロードで捨てると、ロードし直すたびに手で選んだ色が消える。

`_init_source_state` の `setdefault` が色にとっては正しい（`add_source` が未ロードのまま
色を配れる）。だから**色の `setdefault` は残し、フラグの `setdefault` だけを外す**。
結果として `_init_*_state` は「色だけの初期化」に縮む。

### 1.3 「アンロード全般」にする理由

Unload All の中身は `unload_source` / `unload_tree` のループ（`main.py:1057-1063`）である。
ここだけ特別扱いすると、

- 行の右クリック「アンロード」→ 再ロード … eye が残る
- Unload All → 再ロード … eye が戻る

という、ユーザーから見て区別のつかない 2 経路で挙動が食い違う。`TreeStore` 側の
`unload_source` / `unload_tree` に入れれば、**Unload All も個別アンロードも、将来増える
呼び出し元も**まとめて同じ規則になる。`main.py` の Unload All ハンドラは 1 行も変えない。

---

## 2. 現状の整理

### 2.1 経路

```
RightPanel「Unload All」
  └─ sig_unload_all_requested
       └─ MistApp._on_unload_all_requested          (main.py:1028)
            ├─ TreeStore.unload_source(sid) × n     (tree_store.py:676)
            ├─ TreeStore.unload_tree(tid)  × m      (tree_store.py:708)
            └─ MistApp._after_load_change            (main.py:1196)
                 └─ _refresh_source_panel / _refresh_tree_panel
                      └─ LoadedTreeView.refresh()    (loaded_tree.py:348)
```

### 2.2 `unload_source` が捨てているもの・捨てていないもの

```python
def unload_source(self, source_id: int):
    del self.loaded_sources[source_id]
    self.view_state["clip_mask"].pop((POOL_SOURCE, source_id), None)   # 捨てる
    self._vis_cache.pop((POOL_SOURCE, source_id), None)                # 捨てる
    self._xy_cache.pop((POOL_SOURCE, source_id), None)                 # 捨てる
    self.view_state["clip_history"].clear()                            # 捨てる
    self._update_visible_indices()
    # source_visible / source_locked は？ → 残る
```

`unload_tree` も同じ形で、`tree_visible` / `tree_locked` が残る。

### 2.3 ロードし直しても直らない（`setdefault` の穴）

```python
def _init_source_state(self, source_id: int):
    self.source_colors.setdefault(...)
    self.view_state["source_visible"].setdefault(source_id, True)    # 既にキーがあれば何もしない
    self.view_state["source_locked"].setdefault(source_id, False)
```

`load_source` はこれを呼ぶだけなので、`False` が残っていれば **`False` のままロードされる** ——
「ロードしたのに何も出てこない」に見える。これが報告された症状そのものである。

**`pop` だけでも、明示代入だけでも足りない**ので両方入れる:

- `pop` だけ … `_on_all_visible`（見出しの一括 eye）が `meta.sources` / `meta.trees` の
  **全 id**に書き込む（`main.py:1226-1229`。未ロードの分まで書く）。「全非表示 → Unload All →
  再ロード」で、`pop` したはずのキーが**未ロードの間に復活している**ため素通りする
- 明示代入だけ … フラグ辞書に未ロードの id のゴミが溜まり続け、`clip_mask` 側との寿命の
  食い違いが残る。`unassign_tree` が `pop` している理由（消えた個体の行を残さない）も満たせない

さらに `_on_all_visible` の対象を**ロード済みプールだけ**に絞る（§3.4）。これで
「フラグ辞書のキー ＝ ロード済みプール」という不変条件が全経路で保てる。

### 2.4 見出しの一括 eye も残る

`LoadedTreeView._all_visible_state`（`loaded_tree.py:197`）は**行の状態と無関係に自分で覚えている
bool** で、`refresh()` のたびにヘッダーのアイコンへ焼き直される（`:364-367`）。

「全非表示 → Unload All」で `False` のまま残るため、行が 0 件になっても**見出しの eye は消灯**、
ロードし直すと「行は全部表示中なのに見出しは非表示アイコン」という食い違いになる。
ここだけ別途リセットしても、個別 eye を全部消したとき／ロード済み Advance ダイアログから
消したときのズレは残るので、**記憶をやめて行から導出する**（§4）。

---

## 3. `core/tree_store.py` の変更

### 3.1 `_init_*_state` を色だけに縮める

```python
    def _init_source_state(self, source_id: int):
        """色だけを初期化する（未ロードのソースにも配る、§1.2）。

        eye / lock は**ロード済みプールに紐づく状態**なので、ここでは作らない。
        ロード時に `_reset_source_view_flags` が初期値を書き、アンロードで消える
        （docs/unload_visibility_reset_plan.md §1）。
        """
        self.source_colors.setdefault(
            source_id, list(PALETTE_COLORS[(source_id - 1) % len(PALETTE_COLORS)]))

    def _init_tree_state(self, tree_id: int):
        """色だけを初期化する（`_init_source_state` と同じ理由）。"""
        self.tree_colors.setdefault(
            tree_id, list(PALETTE_COLORS[(tree_id - 1) % len(PALETTE_COLORS)]))
```

`_sync_catalog` の docstring も「色を初期化する」に直し、
「表示/ロックはロード時に初期化される（§1）」を添える。

**`add_source`（`:533`）は変更不要**。未ロードのソースなので、色だけ配るのが正しくなる。

### 3.2 フラグの初期化を新メソッドに切り出す

`_init_*_state` の直後に置く:

```python
    def _reset_source_view_flags(self, source_id: int):
        """ロード時に eye / lock を初期値へ戻す（`setdefault` ではなく代入）。

        アンロード前の値が残っていても必ず「表示・ロック無し」で載る
        （docs/unload_visibility_reset_plan.md §2.3）。色は対象外（§1.2）。
        """
        self.view_state["source_visible"][source_id] = True
        self.view_state["source_locked"][source_id] = False

    def _reset_tree_view_flags(self, tree_id: int):
        """`_reset_source_view_flags` の個体版。"""
        self.view_state["tree_visible"][tree_id] = True
        self.view_state["tree_locked"][tree_id] = False
```

`_update_visible_indices()` は呼ばない。3 か所すべて、直後に別の理由で呼ばれるため
（`load_source` / `load_tree` / `create_tree` の末尾）。

### 3.3 ロード / アンロード / 個体作成への差し込み

| 場所 | 追加する行 |
|---|---|
| `load_source`（`:670` の `_init_source_state` の直後） | `self._reset_source_view_flags(source_id)` |
| `load_tree`（`:702` の `_init_tree_state` の直後） | `self._reset_tree_view_flags(tree_id)` |
| `create_tree`（`:1013` の `_init_tree_state` の直後） | `self._reset_tree_view_flags(tree_id)` |
| `unload_source`（`:685` の `clip_mask.pop` の並び） | `self.view_state["source_visible"].pop(source_id, None)`<br>`self.view_state["source_locked"].pop(source_id, None)` |
| `unload_tree`（`:722` の `clip_mask.pop` の並び） | `self.view_state["tree_visible"].pop(tree_id, None)`<br>`self.view_state["tree_locked"].pop(tree_id, None)` |

`create_tree` は新しい個体を**ロード済みとして**作る（`loaded_trees[tree_id] = TreePool(...)`,
`:1006`）ので、フラグを持つ側に入れる。新規 id なので値は今までと同じ（表示・ロック無し）だが、
「ロード済みならフラグがある」を例外なく保つために明示する。

`unload_tree` の `pop` は**未保存で拒否されるチェックより後ろ**（`raise` の下）に置くこと。
拒否されたときにフラグだけ消えるとプールと食い違う。

アンロード側の `pop` は `clip_mask` / `_vis_cache` / `_xy_cache` の `pop` と**同じ塊にまとめ**、
1 行コメントで理由を書く:

```python
        # eye / lock はロード済みプールに紐づく（docs/unload_visibility_reset_plan.md §1）
```

### 3.4 `main.py`: 一括 eye の対象をロード済みに絞る

```python
    def _on_all_visible(self, visible: bool):
        """...（既存の docstring）

        対象は**ロード済みプールだけ**。eye が効くのはロード済みプールに限られるうえ、
        未ロードのidへ書くとアンロード時にpopしたフラグが復活してしまう
        （docs/unload_visibility_reset_plan.md §2.3）。
        """
        for source_id in self.store.loaded_sources:
            self.store.set_source_visible(source_id, visible)
        for tree_id in self.store.loaded_trees:
            self.store.set_tree_visible(tree_id, visible)
        ...
```

`meta.sources` → `loaded_sources`、`meta.trees` → `loaded_trees` の 2 語だけの変更。
**見た目の挙動は変わらない**: `_update_visible_indices` / `visible_bbox` / `_visible_masks` は
いずれも `loaded_*` を回しており、未ロード id のフラグはどこからも読まれていない。
ロード済みパネルの行もロード済みだけである（`main.py:1266`, `:1290` で絞り込み済み）。

---

## 4. `ui/loaded_tree.py`: 見出し eye を行から導出する

`_all_visible_state`（`:197`）を消し、**モデルに並んでいる行の `_ROLE_VISIBLE` から毎回決める**。
記憶を持たないので、Unload All でも個別 eye でもダイアログ経由でもズレようがない。

### 4.1 判定

```python
    def _all_rows_visible(self) -> bool:
        """いま並んでいる行が全て表示中か。**行が0件ならTrue**（ロード済み0件＝起動直後の姿）。

        記憶変数を持たず毎回モデルから数える（docs/unload_visibility_reset_plan.md §4）。
        行数はロード済みの件数なので、数えるコストは無視できる。
        """
        model = self.model()
        for items in (self._source_name_items, self._tree_name_items):
            for name_item in items.values():
                eye = model.itemFromIndex(name_item.index().siblingAtColumn(COL_EYE))
                if eye is not None and not eye.data(_ROLE_VISIBLE):
                    return False
        return True

    def _update_header_eye_icon(self):
        item = self.model().horizontalHeaderItem(COL_EYE)
        if item is not None:
            item.setIcon(self._icon_eye_on if self._all_rows_visible()
                          else self._icon_eye_off)
```

`_source_name_items` / `_tree_name_items` は `refresh()` の冒頭で作り直される（`:378-379`）ので、
モデルから外れた古い `QStandardItem` を引くことはない。

### 4.2 呼ぶ場所

| 場所 | 変更 |
|---|---|
| `refresh()`（`:364-367`） | ヘッダー項目はアイコン無しで作る（`eye_header_item = QStandardItem()` だけ）。**`root.appendRow(...)` の2行（`:396-397`）の直後**に `self._update_header_eye_icon()` を追加。行がモデルに入ってからでないと数えられない |
| `_handle_toggle_click` の `COL_EYE` 分岐（`:570-575`） | `item.setIcon(...)` の直後に `self._update_header_eye_icon()` を追加（`sig.emit` の前でよい。モデル側は既に更新済み） |
| `_on_header_clicked` の `COL_EYE` 分岐（`:612-617`） | `self._all_visible_state` の反転をやめ、`self.sig_all_visible.emit(not self._all_rows_visible())` の1行にする |

`__init__` の `self._all_visible_state: bool = True`（`:197`）は削除する。
残る参照は上記3か所だけなので、消し忘れは `grep _all_visible_state` で確認できる。

### 4.3 挙動が変わる点（意図的）

一部だけ表示中（混在）のときに見出しの eye を押すと、**必ず「全表示」になる**。
現行は「前回押した向きの逆」なので、混在状態から押すと全非表示になることがあった。
「消灯した見出しを押したら全部出る」の方が素直なので、こちらを採る。

`RightPanel` / `main.py` に新しい公開メソッドは要らない。`sig_all_visible` の型も変わらない。

---

## 5. ファイル別の変更まとめ

| ファイル | 変更 |
|---|---|
| `core/tree_store.py` | `_init_source_state` / `_init_tree_state` を色だけに縮める。`_reset_source_view_flags` / `_reset_tree_view_flags` を新設。`load_source` / `load_tree` / `create_tree` で呼ぶ。`unload_source` / `unload_tree` で eye / lock を `pop`。冒頭の `view_state` 解説と関数一覧、`_sync_catalog` の docstring を更新 |
| `main.py` | `_on_all_visible` の対象を `meta.*` → `loaded_*` に。docstring に理由を1文 |
| `ui/loaded_tree.py` | `_all_visible_state` を廃止し `_all_rows_visible()` を新設。`_update_header_eye_icon` / `refresh` / `_handle_toggle_click` / `_on_header_clicked` を接続。冒頭の関数一覧に1行 |
| `tests/test_tree_store.py` | §6 の4本を追加。既存 `test_unload_discards_pool` に2行足す |
| `CLAUDE.md` | §7 |
| `ui/right_panel.py` / `ui/project_tree.py` / `ui/scene.py` / `core/project_store.py` | **変更なし** |

---

## 6. テスト（`tests/test_tree_store.py`）

GUI を立てないのがこのリポジトリの作法（`tests/test_action_delegate.py` の冒頭コメント）なので、
自動テストは `TreeStore` 側だけを見る。見出し eye は §9 の手動確認に回す。

```python
def test_unload_forgets_visibility_and_lock(built_project):
    """アンロードでeye/lockを捨てる（docs/unload_visibility_reset_plan.md §1）。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.load_tree(1)
    store.set_source_visible(1, False)
    store.set_tree_locked(1, True)

    store.unload_source(1)
    store.unload_tree(1)
    assert 1 not in store.view_state["source_visible"]
    assert 1 not in store.view_state["source_locked"]
    assert 1 not in store.view_state["tree_visible"]
    assert 1 not in store.view_state["tree_locked"]


def test_reload_after_unload_is_visible_again(built_project):
    """報告された症状そのもの: 非表示のままアンロード→再ロードで表示に戻る。"""
    store = TreeStore.open(built_project.folder)
    store.load_source(1)
    store.set_source_visible(1, False)
    assert (POOL_SOURCE, 1) not in store.view_state["visible_indices"]

    store.unload_source(1)
    store.load_source(1)
    assert store.view_state["source_visible"][1] is True
    assert (POOL_SOURCE, 1) in store.view_state["visible_indices"]


def test_reload_resets_lock_too(built_project):
    """lockも同じ寿命（§1.1）。"""
    store = TreeStore.open(built_project.folder)
    store.load_tree(1)
    store.set_tree_locked(1, True)
    assert (POOL_TREE, 1) not in store.view_state["selectable_indices"]

    store.unload_tree(1)
    store.load_tree(1)
    assert store.view_state["tree_locked"][1] is False
    assert (POOL_TREE, 1) in store.view_state["selectable_indices"]


def test_view_flags_exist_only_for_loaded_pools(built_project):
    """不変条件: フラグ辞書のキー集合＝ロード済みプール（§1）。

    ロードしていないソース・個体の行は作られない（`add_source` は色だけ配る、§1.2）。
    """
    store = TreeStore.open(built_project.folder)
    assert store.view_state["source_visible"] == {}
    assert store.view_state["tree_visible"] == {}
    assert store.source_colors                      # 色は目録の全件ぶん配られている

    store.load_source(1)
    assert set(store.view_state["source_visible"]) == {1}
    assert set(store.view_state["source_locked"]) == {1}

    store.unload_source(1)
    assert store.view_state["source_visible"] == {}
```

既存 `test_unload_discards_pool`（`:147`）に 2 行足して回帰を止める:

```python
    store.unload_source(1)
    assert store.loaded_sources == {}
    assert (POOL_SOURCE, 1) not in store.view_state["clip_mask"]
    assert 1 not in store.view_state["source_visible"]      # 追加
    assert 1 not in store.view_state["source_locked"]       # 追加
```

`test_visibility_and_lock_are_per_pool`（`:819`）は `load_*` の後にフラグを立てているので
そのまま通る。`test_visible_bbox_excludes_unloaded_sources`（`:974`）も `.get(sid, True)`
経由なので影響なし。

実行: `pytest tests/test_tree_store.py -q`（全体は `pytest -q`）。

---

## 7. `CLAUDE.md` の更新

1. `view_state["source_visible"] / ["tree_visible"]` の項（`:830-832`）の末尾に追記:

   > Their keys live exactly as long as the pool does: `load_*` **assigns** the defaults
   > (`True` / `False`, not `setdefault`) and `unload_*` pops them, so a pool that is unloaded
   > and loaded again always comes back visible and unlocked
   > (docs/unload_visibility_reset_plan.md). Colors do **not** follow this rule — they are
   > keyed by catalog entry and survive an unload.

2. `["source_locked"] / ["tree_locked"]` の項（`:838-840`）に「同じ寿命」の1文を足す。

3. ロード済みパネルの一括 eye の項（`:1066-1074`）の
   「for every id in `meta.sources`/`meta.trees` (loaded or not — harmless ...)」を
   「for every **loaded** source/individual」に直し、見出しアイコンが
   `_all_visible_state` の記憶ではなく行から導出されること、混在時のクリックは全表示になることを
   1 文で書く。

4. lock クリックの項（`:1056-1062`）に「unload でリセットされる」を1句追加。

---

## 8. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `_on_unload_all_requested` の末尾で `view_state` の4辞書を `clear()` する | Unload All と個別アンロードで挙動が食い違う（§1.3）。`TreeStore` の不変条件にならないので、次に別の経路からアンロードが増えたとき同じバグが再発する |
| `_init_*_state` の `setdefault` を単に代入に変える | `add_source` / `_sync_catalog` も通るため、**未ロードのソース**にまでフラグが書かれる。`_sync_catalog` は `__init__` の1回だけなので実害は小さいが、「キー ＝ ロード済み」の不変条件が作れず、`pop` と噛み合わない |
| `unload_*` で `pop` するだけ | 「全非表示 → Unload All → 再ロード」が直らない。一括 eye が未ロード id にも書き込むため、`pop` 済みのキーが未ロードの間に復活する（§2.3） |
| eye だけ直して lock は残す | 同じ行の隣の列で寿命が違う説明がつかない。`unassign_tree` が既に両方 `pop` している（§1.1） |
| 見出し eye は `reset_all_visible_state()` を生やして Unload All から呼ぶ | 個別 eye で全部消した場合・ロード済み Advance ダイアログから消した場合のズレが残る。記憶変数を持つ限り同種のバグが出続ける（§2.4） |
| eye / lock を目録に保存して復元する | 要望と逆方向。保存しないのは既定の設計（`_sync_catalog` docstring）であり、v3 の目録フォーマットを変えることになる |

---

## 9. 手動確認

1. プロジェクトを開き、ソース 2 件・個体 2 件をロード
2. ソース 1 の eye を OFF、個体 1 の lock を ON → 3D から消える / ポリゴン選択に入らないことを確認
3. **Unload All** → ロード済みパネルが空、見出しの eye が**点灯**に戻ること
4. 同じソース・個体をロードし直す → **全部表示、lock なし**で載ること（本件）
5. 個別アンロードでも同じ: ソース 2 の eye を OFF → 行の右クリックでアンロード → 再ロード → 表示中
6. 見出しの一括 eye を押して全非表示 → **Unload All** → 再ロード → 表示中（§2.3 の経路）
7. 見出しの一括 eye で全非表示 → 行の eye を 1 つだけ ON（混在） → 見出しを押すと**全表示**になる（§4.3）
8. 行の eye を 1 つずつ全部 OFF にすると、見出しの eye も消灯する（導出の確認）
9. ロード済みパネル見出しの「Advance」→ ダイアログ内の eye で消す → 閉じる → パネルの行と見出しが一致
10. 未保存の個体がある状態で Unload All → その個体だけ残り、**eye / lock も残っている**こと
    （アンロードされていないのだから当然、§3.3 の `raise` より後ろに `pop` を置いた確認）
11. Height Clip を適用したまま Unload All → スライダーが無効化され、再ロードで全高さが出る（既存動作の回帰確認）
12. 個体を新規作成（選択 →「個体を作成」）→ 表示中・ロック無しで出る（`create_tree` の確認）

---

## 10. 将来の余地（今回はやらない）

- `_set_view_flag` に「未ロードの id へ書かれたら無視する」ガードを入れて不変条件を機械的に守る。
  いまは呼び出し元がすべてロード済み行由来なので、assert も含めて足さない
- ロード済みパネルのフォルダ行（Source / Tree）ごとの一括 eye。見出しは 1 つのままで足りている
  （`docs/loaded_panel_folder_plan.md` §4.7 の判断を維持）

---

## 11. 実装プロンプト

> `docs/unload_visibility_reset_plan.md` に従って実装してください。
>
> 1. `core/tree_store.py`: `_init_source_state` / `_init_tree_state` から eye / lock の
>    `setdefault` を外して色だけにし、`_reset_source_view_flags` / `_reset_tree_view_flags` を
>    新設する。`load_source` / `load_tree` / `create_tree` の `_init_*_state` の直後で呼び、
>    `unload_source` / `unload_tree` では `clip_mask` の `pop` の並びに eye / lock の `pop` を足す
>    （`unload_tree` は未保存拒否の `raise` より後ろ）。冒頭の `view_state` 解説・関数一覧・
>    `_sync_catalog` の docstring を §3 のとおり更新する。
> 2. `main.py`: `_on_all_visible` の対象を `meta.sources`/`meta.trees` から
>    `loaded_sources`/`loaded_trees` へ変え、docstring に理由を1文足す。
> 3. `ui/loaded_tree.py`: `_all_visible_state` を廃止し、§4 の `_all_rows_visible()` を新設して
>    `_update_header_eye_icon` / `refresh` / `_handle_toggle_click` / `_on_header_clicked` を
>    つなぎ直す。
> 4. `tests/test_tree_store.py` に §6 の4本を追加し、`test_unload_discards_pool` に2行足す。
> 5. `CLAUDE.md` を §7 のとおり更新する。
>
> `ui/right_panel.py` / `ui/project_tree.py` / `ui/scene.py` / `core/project_store.py` は
> 変更しないこと。`view_state` にキーは足さないこと。色はリセットしないこと。
