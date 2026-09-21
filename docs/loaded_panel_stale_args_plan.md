# ロード済みパネルの `KeyError`（名前辞書と色辞書のずれ）修正計画

個体を「未分類に戻す」と `ui/loaded_tree.py: LoadedTreeView._build_folder` が
`KeyError: <tree_id>` で落ちる不具合の原因と、その修正手順。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **データ構造・目録のスキーマ・保存形式は一切変わらない。** `core/project_store.py`
  には触れない
- 変更は `main.py`（渡す辞書の作り方）と `ui/loaded_tree.py`（保険のフォールバック）の
  2ファイル。§5.3 の「1回の作り直しにまとめる」だけ `ui/right_panel.py` も触る

---

## 1. 現象

```
[MAIN] selected: 277724 pts
WARNING: Traceback (most recent call last):
  File "main.py", line 1571, in _on_tree_unassign_requested
    self._after_load_change(was_empty=False)
  File "main.py", line 1230, in _after_load_change
    self._refresh_source_panel()
  File "main.py", line 1296, in _refresh_source_panel
    self.right_panel.update_loaded_sources(...)
  File "ui/right_panel.py", line 601, in update_loaded_sources
    self._loaded_view.set_sources(...)
  File "ui/loaded_tree.py", line 282, in set_sources
    self.refresh()
  File "ui/loaded_tree.py", line 408, in refresh
    tree_folder, tree_blanks = self._build_folder(   ← **Tree** フォルダを組む側
  File "ui/loaded_tree.py", line 473, in _build_folder
    color = colors[ident]
KeyError: 16
```

再現手順（ロード状態は無関係、§2.4）:

1. プロジェクトを開き、ソースをロードする
2. ポリゴン選択 →「個体を作成」で個体を1つ作る（例: `tree_016` / `tree_id = 16`）
3. その個体行を右クリック →「未分類に戻す」→ Yes

**その個体がロード済みパネルに出ていること**が条件で、作成直後は必ずこの状態になる。
起動直後に未ロードの個体を未分類に戻しても落ちない（理由は §2.4）。

**落ちているのは Source パネルの更新なのに、KeyError で死んでいるのは Tree フォルダ**
という点がこの不具合の本質である。

---

## 2. 原因（コードを読んで確定した内容）

### 2.1 `LoadedTreeView` は「Source の更新」でも Tree フォルダを作り直す

`LoadedTreeView` は Source と Tree を **1つの `QTreeView`** に描く
（docs/loaded_panel_treeview_plan.md）。`set_sources` / `set_trees` は
**受け取った引数を保持して `refresh()` を呼ぶだけ**で、`refresh()` は毎回
モデルを `clear()` してから Source フォルダと Tree フォルダの**両方**を組み直す
（`ui/loaded_tree.py:398-411`）。

```python
def set_sources(self, source_names, source_colors, metrics, source_locked, source_visible=None):
    self._source_args = (source_names, source_colors, metrics, source_locked, source_visible)
    self.refresh()          # ← Tree フォルダも、前回 set_trees で渡された引数で作り直される
```

つまり **`set_sources` は、直前の `set_trees` の引数（＝古いスナップショット）で
Tree フォルダを描き直す**。これ自体は設計どおりで、直後に `set_trees` が来れば
正しい内容に置き換わる。

### 2.2 渡している5つの辞書のうち、2つ（色・eye/lock）は `TreeStore` の「生きた辞書」

`main.py:1296-1303 / 1320-1327` はこう渡している。

| 引数 | 実体 | 性質 |
|---|---|---|
| `names` | `{tid: name for ... if tid in loaded_ids}` | **その場で作る新しい dict（スナップショット）** |
| `colors` | `self.store.tree_colors` | **`TreeStore` が持つ dict そのものへの参照（生きている）** |
| `metrics` | `pool_metrics(...)` | その場で作る新しい dict |
| `locked` | `self.store.view_state["tree_locked"]` | 生きている |
| `visible` | `self.store.view_state["tree_visible"]` | 生きている |

`LoadedTreeView._tree_args` はこの5つをそのまま保持する。したがって
**`names` は「渡した瞬間」の内容で固定されるのに、`colors` はその後の
`TreeStore` の変更がそのまま見える**という、寿命の違う2つの辞書が
1つのタプルに同居している状態になる。

### 2.3 `unassign_tree` が色を pop した瞬間、両者がずれる

`core/tree_store.py:1140-1150`（`unassign_tree` の手順3）:

```python
del self.meta.trees[tree_id]
...
self.view_state["tree_visible"].pop(tree_id, None)
self.view_state["tree_locked"].pop(tree_id, None)
self.tree_colors.pop(tree_id, None)      # ← ここで生きた辞書から 16 が消える
```

この直後の `_after_load_change`（`main.py:1230-1231`）は
**Source パネル → Tree パネル の順**で更新する:

```python
self._refresh_source_panel()   # ← ここで set_sources → refresh() → Tree フォルダも再構築
self._refresh_tree_panel()     # ← 新しい tree_names が渡るのはこの後
```

このとき `refresh()` が見る Tree 側の引数は

- `tree_names` … **未分類に戻す前のスナップショット**なので `16` を**含む**
- `tree_colors` … **生きた辞書**なので `16` は**もう無い**

`_build_folder` は `display_names` を母集合として回すため、`ident = 16` の行を
作ろうとして `colors[16]` で落ちる（`ui/loaded_tree.py:467-473`）。

```python
for ident in ordered_ids:            # ordered_ids は display_names 由来 → 16 を含む
    locked  = locked_map.get(ident, False)          # .get なので落ちない
    visible = visible_map.get(ident, True) ...      # .get なので落ちない
    color   = colors[ident]                         # ← ここだけ [] 。KeyError: 16
```

`tree_visible` / `tree_locked` も同時に pop されているが、そちらは `.get` で
既定値に落ちるため露見しない。**素の `[]` を使っている色だけが例外になる。**

### 2.4 発生条件は「その個体が直前のスナップショットに居たか」だけ

**起動直後に未分類に戻しても落ちない**という観察はそのとおりで、原因の説明と矛盾しない。
落ちるのは次の3つが**すべて**揃ったときだけである。

1. `TreeStore` 側で `tree_colors` からキーが消える（`unassign_tree` の手順3）
2. **消えたその ID が、直前に `set_trees` へ渡したスナップショットに入っている**
3. その後 `_refresh_tree_panel()` より前に `refresh()` が1回以上走る（`_after_load_change`
   の順序、および §2.5 の `set_distance_available`）

鍵は条件2で、`_refresh_tree_panel` がビューへ渡す `tree_names` は
**ロード済みの個体だけに絞った辞書**である（`main.py:1318-1321`）。

**起動直後（＝その個体が未ロード）に落ちない理由**

- 個体は遅延ロードなので、プロジェクトを開いた直後の `loaded_trees` は空。
  したがってスナップショットの `tree_names` も空で、Tree フォルダには行が無い
- 未ロードの個体を右クリックから未分類に戻すと、`unassign_tree` は冒頭で
  `load_tree(tree_id)` する（docs/unassign_tree_plan.md §3.2）。しかし
  **その `load_tree` と `tree_colors.pop` の間にパネルの更新は1回も挟まらない**ため、
  ビューが持っているスナップショットは空のまま更新されない
- よって `_build_folder` のループ（母集合は `display_names`）に `16` は現れず、
  `colors[16]` は**そもそも評価されない** → 例外にならない

**落ちる経路（条件2が成立する順序）**

- 「個体を作成」: `create_tree` が `self.loaded_trees[tree_id] = TreePool(...)` で
  **作成と同時にロード済みにする**（`core/tree_store.py:1059`）。直後の
  `_refresh_tree_panel()`（`main.py:1448`）でその ID がスナップショットに載る
  → そのまま未分類に戻すと条件2が成立して落ちる（今回の再現手順）
- 右クリック「ロード」で既存の個体を読み込んでから未分類に戻す場合も、
  ロード後にパネルが更新される（`main.py:1155 / 1206` 付近）ため同じく落ちる

つまり「ロード状態だとエラーが起きるのかも」という見立ては**正しい**。正確には
**「その個体がロード済みパネルに行として出ている状態で未分類に戻すと落ちる」**で、
作成直後は常にこの状態になる。

なお「個体を作成」した時点で落ちないのは、作成では `tree_colors` に**キーが増える**
だけで、母集合である古い `tree_names` には現れず素通りするからである
（欠けると落ちるのは片方向だけ）。

**対策との整合**: §5.1 は `colors` を `loaded_names` のキーだけから作るので、
ロード状態や順序に関係なく `ordered_ids ⊆ colors.keys()` が保証される。
条件2が成立するかどうかに依らず正しくなるため、方針の変更は不要。

### 2.5 同じ窓には `set_loaded_distance_available` も入っている

`_refresh_source_panel` は `update_loaded_sources` の**前**に
`set_loaded_distance_available` を呼ぶ（`main.py:1293`）。これは値が変われば
`LoadedTreeView.set_distance_available` → `refresh()` を呼ぶ。
未分類に戻す経路では `_invalidate_c2c()` が直前に走るので、
**C2C を計算済みだった場合は `main.py:1293` の側で同じ `KeyError` が出る**
（トレースバックの行番号だけが変わる）。§5.1 の対策はこちらも同時に潰す。

---

## 3. 採らない案

| 案 | 採らない理由 |
|---|---|
| `_after_load_change` の順序を `_refresh_tree_panel()` → `_refresh_source_panel()` に入れ替える | この1件は消えるが原因は残る。§2.5 の `set_distance_available` 経由の `refresh()` は Tree パネル更新より前のままだし、ソート見出しのクリックやプロパティ切替など**ユーザー操作からの `refresh()`** が2つの更新の間に挟まる可能性も残る（`QMessageBox`/`QApplication.processEvents()` を挟む経路がある） |
| `_build_folder` を `colors.get(ident)` にするだけ | 落ちなくなるだけで、**削除済みの個体の行が一瞬描かれる**という不整合は残る。保険としては入れるが（§5.2）、これ単独を修正とはしない |
| `TreeStore` が `tree_colors` を pop するのをやめる | 未分類に戻した ID は二度と再利用しないので（docs/unassign_tree_plan.md §1）色を残す意味がなく、単なるリークになる。目録に無い ID の色を抱え続けるのは §1.2 の規約（色は目録に紐づく）にも反する |

---

## 4. 方針

**「ビューに渡す5つの辞書は、同じ瞬間の同じ母集合から作った複製に揃える」** ことを
`main.py` 側の不変条件にする。ビュー側は `TreeStore` の内部辞書を一切参照しない。

- `names` のキー集合が母集合。`colors` / `locked` / `visible` は
  **`names` のキーだけを持つ新しい dict** として作る
- こうすると `_build_folder` の `ordered_ids ⊆ colors.keys()` が構造的に保証され、
  スナップショットが古かろうと `KeyError` は起こり得ない（古い行が一瞬出るだけで、
  直後の更新で消える ＝ 現行の2段階更新の想定どおりの挙動）
- 加えて、二度と同じ形で落ちないように `_build_folder` にフォールバックを1行足す（保険）
- 余力があれば Source/Tree を**1回の `refresh()` にまとめる**（§5.3）。
  不具合の修正には必須ではないが、`_after_load_change` でのモデル全再構築が
  2回から1回に減るため、大規模アップデートの趣旨（処理の重さの削減）に沿う

---

## 5. 実装手順

### 5.1 `main.py` — 渡す辞書を母集合から作った複製に揃える（必須・根治）

**`_refresh_source_panel`（`main.py:1294-1303`）**

```python
        loaded_ids = set(self.store.loaded_sources)
        dists, target = self._loaded_distances("source")
        # ロード済みパネルへ渡す5つの辞書は、必ず loaded_names のキー集合から作る。
        # TreeStore の辞書（source_colors / view_state）をそのまま渡すと、
        # 渡した後の pop がビューの保持している引数に遅れて効き、名前辞書とずれる
        # （docs/loaded_panel_stale_args_plan.md §2）。
        loaded_names = {sid: name for sid, name in self.store.source_names.items()
                        if sid in loaded_ids}
        self.right_panel.update_loaded_sources(
            loaded_names,
            {sid: self.store.source_colors[sid] for sid in loaded_names},
            pool_metrics({sid: len(p.xyz) for sid, p in self.store.loaded_sources.items()}, pct,
                         distances=dists, target_ident=target),
            {sid: self.store.view_state["source_locked"].get(sid, False) for sid in loaded_names},
            {sid: self.store.view_state["source_visible"].get(sid, True) for sid in loaded_names},
        )
```

**`_refresh_tree_panel`（`main.py:1318-1327`）** も同じ形にする。

```python
        loaded_ids = set(self.store.loaded_trees)
        dists, target = self._loaded_distances("tree")
        loaded_names = {tid: name for tid, name in self.store.tree_names.items()
                        if tid in loaded_ids}
        self.right_panel.update_loaded_trees(
            loaded_names,
            {tid: self.store.tree_colors[tid] for tid in loaded_names},
            pool_metrics({tid: len(p.xyz) for tid, p in self.store.loaded_trees.items()},
                         distances=dists, target_ident=target),
            {tid: self.store.view_state["tree_locked"].get(tid, False) for tid in loaded_names},
            {tid: self.store.view_state["tree_visible"].get(tid, True) for tid in loaded_names},
        )
```

注意点:

- `self.store.source_colors[sid]` / `tree_colors[tid]` は**素の `[]` のままでよい**。
  色は目録に紐づいて全オブジェクトへ配られており（`core/tree_store.py:457-463`）、
  ロード済み ⊆ 目録なので欠けることはない。ここで欠けたら
  `TreeStore` 側の不変条件が壊れているので、握り潰さず落ちるべき
- `list(...)` でのコピーは不要。値（色リスト）は `set_*_color` が
  **新しいリストの代入**で置き換えるので（`core/tree_store.py:1183-1186`）、
  参照を共有していても書き換わらない
- `visible` の既定値 `True`、`locked` の既定値 `False` は
  `_build_folder` の現行の `.get` の既定値と一致させること（挙動を変えないため）
- 辞書内包が3つ増えるが、母集合は**ロード済みの数**（数十〜数百）なので
  `refresh()` のモデル再構築に比べれば無視できる

### 5.2 `ui/loaded_tree.py` — `_build_folder` に保険を1つ（必須）

`ui/loaded_tree.py:473`:

```python
            # 色だけは欠けると KeyError になるので、eye/lock と同じく落ちない形にする。
            # 呼び出し側が names と同じキー集合を渡すのが正（§5.1）で、ここは保険。
            # 既定値は TreeStore._init_*_state と同じ式にして、色が化けないようにする
            color = colors.get(ident) or PALETTE_COLORS[(ident - 1) % len(PALETTE_COLORS)]
```

import を1行足す（`ui/widgets.py:45` に前例あり）:

```python
from core.tree_store import PALETTE_COLORS
```

- 行を `continue` で飛ばす案は採らない。フォルダ行の件数は
  `len(display_names)` で出しているため（`ui/loaded_tree.py` `_ROLE_COUNT`）、
  飛ばすと件数と行数が食い違う
- ファイル冒頭のクラス説明に「色が欠けた場合はパレット既定色で描く（保険）」の
  1行を足しておく

### 5.3 （任意）Source/Tree を1回の `refresh()` にまとめる

不具合の修正には不要。`_after_load_change` などで**モデルの全再構築が2回**
走っているのを1回に減らす最適化で、同時に「半分だけ更新された状態」という
窓そのものを無くせる。

1. `ui/loaded_tree.py` に `set_pools` を足す（`set_sources` / `set_trees` は
   そのまま残す ―― 片方だけ更新する呼び出し元があるため）

```python
    def set_pools(self, source_args: tuple, tree_args: tuple):
        """SourceとTreeの引数をまとめて差し替え、refresh()を1回だけ呼ぶ。
        set_sources→set_trees と2回呼ぶとモデルの全再構築が2回走るため
        （docs/loaded_panel_stale_args_plan.md §5.3）。"""
        self._source_args = source_args
        self._tree_args = tree_args
        self.refresh()
```

2. `ui/right_panel.py` に `update_loaded(...)` を足し、`set_pools` へ委譲する
3. `main.py` に `_refresh_loaded_panel()` を足し、§5.1 の2つの引数組を作ってから
   `update_loaded(...)` を1回呼ぶ。`_refresh_source_panel` / `_refresh_tree_panel` は
   「プロジェクトパネル側の更新 ＋ `_refresh_loaded_panel()`」に組み替える
4. 両方を続けて呼んでいる5箇所（`main.py:478,530,1155,1206,1230,1448` 付近）は
   「プロジェクト側2つ ＋ ロード済み1回」になるよう整理する

この手順は**§5.1・§5.2 を入れてテストが通ったあとに、独立したコミットで行う**こと。

---

## 6. テスト

`tests/` は GUI を起動しない方針なので、`tests/test_loaded_all_visible.py` と
同じ「偽ストア・偽パネル」方式で `MistApp._refresh_*_panel` を直接呼ぶ
（`tests/test_loaded_all_visible.py` 冒頭のコメントを参照）。

新規 `tests/test_loaded_panel_args.py` に4件:

1. `_refresh_tree_panel` が `update_loaded_trees` に渡す
   `names / colors / locked / visible` の**キー集合が完全に一致する**
2. 渡した `colors` / `locked` / `visible` が**ストアの辞書そのものではない**
   （`is not` で確認。以後ストア側を `pop` しても渡した辞書は変わらない）
3. **個体 16 をロード済みにした状態で `_refresh_tree_panel()` を1回呼んでから**（←条件2、§2.4）
   ストア側で `tree_colors.pop(16)` し、`_refresh_source_panel()` だけを呼んでも、
   前回 `_refresh_tree_panel()` で渡した引数の整合が崩れない
   （＝再現シナリオのミニチュア）
4. `_build_folder` 相当の防御: `colors` から1件抜いた状態でも
   `ordered_ids` の全件に色が引けること（`PALETTE_COLORS` の式で既定色になる）。
   Qt を起動せずに済むよう、色解決だけを取り出した式を直接検証する形でよい

既存テストへの影響は無い（`core/` の振る舞いは変えていない）。

```
.venv/Scripts/python.exe -m pytest tests/ -q
```

## 7. 手動確認

1. プロジェクトを開き、ソースを1本ロード
2. ポリゴン選択 →「個体を作成」→ 個体行が Tree フォルダに出ること
3. その個体を右クリック →「未分類に戻す」→ **例外が出ず**、行が消え、
   未分類点がソース側に戻り、ステータスに `世代 <rev>` が出ること
4. Advance の C2C（点群間距離）を計算してから 3 を繰り返す（§2.5 の経路）
5. 右クリック「ロード」で既存の個体をロード → 未分類に戻す（修正前に落ちるもう一つの経路、§2.4）
6. 未ロードの個体を右クリックから未分類に戻す（**修正前も落ちない**経路。退行していないことの確認）
7. Tree フォルダの件数表示が行数と一致していること、色見本が作成時と変わらないこと
8. プロジェクトを閉じる／別のプロジェクトを開く操作でロード済みパネルに
   前のプロジェクトの行が残らないこと

## 8. 影響範囲と非スコープ

- 触るのは `main.py` の2メソッドと `ui/loaded_tree.py` の1行＋import のみ。
  `core/` の振る舞い・保存形式・目録は変更しない
- プロジェクトパネル（`ui/project_tree.py`）は3つの引数すべてを
  その場の内包表記で作っており（`main.py:1288-1292 / 1312-1316`）同じ問題は無い
- `ui/export_dialog.py` / `ui/adjacent_load_dialog.py` もストアの色辞書を参照するが、
  **その場で読んで即座に使い切る**ため保持による経年劣化は起きない。今回は触らない
- 「未分類に戻す」の取り消し（Undo）は引き続きスコープ外（docs/unassign_tree_plan.md §1）

---

## 9. 実装プロンプト

実装セッションへそのまま渡すための指示文。**§9.1 だけを先に実行し、テストが通ってから
§9.2 を別コミットとして実行する**こと（§5.3 は不具合の修正に必須ではないため）。

### 9.1 必須（根治＋保険）

```text
MIST リポジトリ（ブランチ dev_20260904）の不具合を修正してください。
計画書は docs/loaded_panel_stale_args_plan.md です。まずこれを全部読んでから着手すること。

【不具合】
個体をロード済みの状態で右クリック「未分類に戻す」を実行すると、
ui/loaded_tree.py の _build_folder で KeyError: <tree_id> が出て落ちる。
原因は、ロード済みパネルへ渡す5つの辞書のうち names/metrics は都度作る
スナップショットなのに、colors/locked/visible が TreeStore の辞書そのものへの
参照になっていて、unassign_tree の pop が後から効いてキー集合がずれること
（計画書 §2 に全経路の説明がある）。

【やること — 計画書 §5.1 と §5.2 だけ。§5.3 には手を出さないこと】

1. main.py の _refresh_source_panel（現 1294-1303 行付近）を書き換える。
   - loaded_names = {sid: name for sid, name in self.store.source_names.items()
                     if sid in loaded_ids} を先に作る
   - update_loaded_sources へ渡す colors / locked / visible を、すべて
     loaded_names のキーだけから作った新しい dict にする
       colors : {sid: self.store.source_colors[sid] for sid in loaded_names}
       locked : {sid: self.store.view_state["source_locked"].get(sid, False) for sid in loaded_names}
       visible: {sid: self.store.view_state["source_visible"].get(sid, True) for sid in loaded_names}
   - metrics（pool_metrics(...)）の引数は現状のまま変えない
   - なぜこの形なのかを説明するコメントを1〜3行入れ、計画書のパスを参照する

2. main.py の _refresh_tree_panel（現 1318-1327 行付近）も同じ形にする
   （source_* を tree_* に読み替えるだけ。既定値 False / True も同じ）。

3. ui/loaded_tree.py の _build_folder（現 473 行）の
       color = colors[ident]
   を、色が欠けてもパレット既定色に落ちる形へ変える。
       color = colors.get(ident) or PALETTE_COLORS[(ident - 1) % len(PALETTE_COLORS)]
   - from core.tree_store import PALETTE_COLORS を import に足す（ui/widgets.py に前例あり）
   - 「呼び出し側が names と同じキー集合を渡すのが正で、ここは保険」である旨と、
     既定値の式を TreeStore._init_*_state と揃えた理由をコメントに書く
   - 行を continue で飛ばす実装にはしないこと（フォルダ行の件数 len(display_names) と
     行数が食い違うため）
   - ファイル冒頭のクラス説明にも1行追記する

4. tests/test_loaded_panel_args.py を新規作成する（計画書 §6 の4件）。
   tests/test_loaded_all_visible.py と同じ「偽ストア・偽パネル」方式で、
   GUI/GL は一切起動しないこと。特に3件目は、個体 16 をロード済みにした状態で
   _refresh_tree_panel() を1回呼んでスナップショットを作ってから
   tree_colors.pop(16) し、_refresh_source_panel() だけを呼ぶ再現シナリオにする。

【禁止・制約】
- core/ の振る舞い、保存形式、目録スキーマは一切変更しない。
  core/project_store.py と core/tree_store.py には触らない
- unassign_tree が tree_colors を pop するのをやめる方向の修正は採らない（§3）
- _after_load_change の呼び出し順の入れ替えで済ませない（§3）
- ui/right_panel.py のシグネチャは変えない
- git commit はしない。変更内容を要約して報告するところまで

【確認】
- .venv/Scripts/python.exe -m pytest tests/ -q が全件通ること
- 既存テストが1件も壊れていないこと
- 変更した3ファイルの diff を出して、計画書 §5.1/§5.2 との対応を1行ずつ説明すること
```

### 9.2 任意（1回の refresh() にまとめる。§9.1 のテストが通ってから別コミットで）

```text
MIST リポジトリ（ブランチ dev_20260904）で、
docs/loaded_panel_stale_args_plan.md §5.3 の最適化を実装してください。
§5.1/§5.2 は適用済みである前提です。計画書を読んでから着手すること。

【目的】
ロード済みパネル（ui/loaded_tree.py: LoadedTreeView）は Source と Tree を
1つの QTreeView に描いており、set_sources / set_trees のどちらもモデルの
全再構築（refresh()）を走らせる。_after_load_change のように両方を続けて呼ぶ
箇所では全再構築が2回起きているので、1回にまとめる。
副次効果として「片方だけ更新された状態」の窓が消える。

【やること】
1. LoadedTreeView に set_pools(source_args, tree_args) を足す。
   2つの引数組を差し替えてから refresh() を1回だけ呼ぶ。
   set_sources / set_trees は片方だけ更新する呼び出し元のために残す。
2. ui/right_panel.py に update_loaded(...) を足し、set_pools へ委譲する。
   既存の update_loaded_sources / update_loaded_trees は残す。
3. main.py に _refresh_loaded_panel() を足す。§5.1 で整理した2つの引数組を作り、
   update_loaded(...) を1回呼ぶ。_refresh_source_panel / _refresh_tree_panel は
   「プロジェクトパネル側の更新 ＋ _refresh_loaded_panel()」に組み替える。
   set_loaded_distance_available の呼び出し位置も1箇所にまとめる。
4. 両パネルを続けて呼んでいる箇所（main.py 478 / 530 / 1155 / 1206 / 1230 / 1448 行付近）を
   「プロジェクト側の更新2つ ＋ ロード済み1回」になるよう整理する。

【禁止・制約】
- core/ には触らない。振る舞いの変更は「refresh() の回数」だけで、
  行の内容・並び順・選択の復元・展開状態・スクロール位置は現行と同じであること
- 片方のパネルだけを更新している既存の呼び出し元（_on_tree_renamed など）の
  挙動を変えないこと
- git commit はしない

【確認】
- .venv/Scripts/python.exe -m pytest tests/ -q が全件通ること
- refresh() の呼び出し回数が減ったことを示す簡単なテストを
  tests/test_loaded_panel_args.py に1件足すこと（偽ビューで回数を数える）
- 計画書 §7 の手動確認項目を、実行手順として箇条書きで報告すること
```
