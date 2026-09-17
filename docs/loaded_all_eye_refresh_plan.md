# ロード済みパネルの「全体の目」で列幅が一瞬変わるのを直す

ロード済みパネルの共通ヘッダーの eye（全体の目）を押すと、**非表示→表示のときだけ**
テーブルの列幅がほんの一瞬変わって見える。

原因は「全体の目だけが**モデルの作り直し（`LoadedTreeView.refresh()`）を通る表示切替経路**」
であること。行ごとの eye はアイコンをその場で書き換えるだけなので何も起きない。
`refresh()` は `model.clear()` で全行を捨てるため、その一瞬だけ**縦スクロールバーが消えて
ビューポートが約14px広がり**、`Stretch` の Name 列と `resizeColumnToContents` の値列が
その広い幅で決まり直す。最後の `updateGeometries()` で元に戻るまでの中間状態が画面に出ている。

しかも `_on_all_visible` は 1 クリックで **`refresh()` を 4 回**走らせている
（`_refresh_source_panel` / `_refresh_tree_panel` がそれぞれ `set_loaded_distance_available` と
`update_loaded_*` の 2 回ずつ呼ぶ）。**表示切替でモデルを作り直すのをやめる**のが本筋の修正で、
見た目のチラつきと 4 回のフルリビルドが同時に消える。

- 対象: `ui/loaded_tree.py`（主）/ `main.py`（2 か所）/ `tests/` / `CLAUDE.md`
- **データ構造・永続層は一切変わらない。** `view_state` にキーは足さない。`core/` には触らない
- シグナル（`sig_all_visible(bool)`）の型・向き・意味も変えない
- 「混在状態から押したら全表示」という現行の挙動（`docs/unload_visibility_reset_plan.md` §4.3）も維持する
- ロード済み Advance テーブル経由の eye（`_on_object_visibility_requested`）は**今回は対象外**。§10

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 本筋の修正 | **全体の eye でモデルを作り直さない。** `LoadedTreeView.set_all_visible(bool)` を新設し、全行の eye 列をその場で書き換える |
| 誰が書き換えるか | **ビュー自身**（`_on_header_clicked` の中）。`main` を往復させない。§1.2 |
| `main._on_all_visible` | `_refresh_source_panel()` / `_refresh_tree_panel()` の 2 行を**削除**する。ストア更新と `_redraw()` だけにする |
| 保険 | `refresh()` の全体を `setUpdatesEnabled(False)` / `True` で囲み、**作り直しの途中の姿が絶対に画面に出ない**ようにする。§1.3 |
| ついでの空振り退治 | `set_distance_available` / `set_metric_key` は**値が変わらなければ何もしない**。これだけで全経路の `refresh()` が半減する |
| `refresh()` 本体の作り | **変えない**（`model.clear()` のままにする）。§8 |
| ヘッダー eye のアイコン | 現行どおり `_all_rows_visible()` から導出する（記憶変数は作らない、`docs/unload_visibility_reset_plan.md` §4） |
| 混在状態のクリック | 現行どおり**全表示**になる |
| プロジェクトパネル | **触らない**。eye は表示状態であってロード状態ではないので、そもそも作り直す理由がない |

### 1.1 行ごとの eye と同じ経路に合わせる理由

行ごとの eye は既に「モデルを作り直さない」で動いている:

```python
# _handle_toggle_click（loaded_tree.py:583-589）
visible = not item.data(_ROLE_VISIBLE)
item.setData(visible, _ROLE_VISIBLE)
item.setIcon(self._icon_eye_on if visible else self._icon_eye_off)
self._update_header_eye_icon()
sig.emit(ident, visible)
```

受け側の `main._on_source_visibility`（`main.py:1217`）もパネルを作り直さない。
**全体の eye はこれを n 行に広げただけのはず**なのに、1 行版が in-place で n 行版だけが
フルリビルド、という非対称が今回の症状の正体である。同じ形に揃える。

### 1.2 ビュー側で先に書き換える理由（main を往復しない）

`main` 側に「パネルへ書き戻す」公開 API（`RightPanel.set_loaded_all_visible` など）を足す案も
あるが、採らない。

- 行ごとの eye が既に「ビューが自分のモデルを更新してからシグナルを出す」形になっており、
  往復させると**同じ操作の 1 行版と n 行版で更新方向が逆**になる
- ビューに並んでいる行は**常にロード済みのものだけ**（`main.py:1271`, `:1295` で絞り込み済み）で、
  `_on_all_visible` の対象（`loaded_sources` / `loaded_trees`）と完全に一致する。
  「ビューが先に書いたのに main が適用しない行」は存在しない
- `RightPanel` の公開 API が増えない（`docs/loaded_panel_treeview_plan.md` の
  「`RightPanel` は素通しに徹する」方針を保てる）

なお `_source_args` / `_tree_args` が抱えている `visible` 辞書は
`self.store.view_state["source_visible"]` **そのもの**（`main.py:1276`, `:1300` はコピーを作らずに
渡している）なので、`main` がストアを更新した時点でビューの控えも最新になる。
次の `refresh()` で古い状態に戻ることはない。

### 1.3 `refresh()` を `setUpdatesEnabled` で囲む理由

§1 の修正で今回の経路からは `refresh()` が消えるが、`refresh()` を通る操作は他にもある
（ソート切替、⇅の表示プロパティ切替、リネーム、ロード/アンロード、色変更、C2C 後の再構築）。
どれも「作り直しの途中の姿が画面に出うる」という同じ地雷を踏む。

`setUpdatesEnabled(False)` の間、その widget と子（ヘッダーを含む）は**再描画対象から外れる**ので、
途中で同期再描画が走っても中間状態は描かれない。`True` に戻した時点で Qt が `update()` を
掛け直すため、描き落としも起きない。実測（§2.3）でも中間の paint が 0 回になることを確認済み。

コストは実質ゼロ（もともと `refresh()` の後に 1 回描き直される）。

---

## 2. 現状の整理

### 2.1 経路 —— 1 クリックで `refresh()` が 4 回

```
LoadedTreeView ヘッダーの eye（列1）クリック
  └─ _on_header_clicked → sig_all_visible.emit(not _all_rows_visible())   (loaded_tree.py:626)
       └─ RightPanel.sig_all_visible                                       (right_panel.py:488)
            └─ MistApp._on_all_visible                                     (main.py:1223)
                 ├─ TreeStore.set_source_visible × n
                 ├─ TreeStore.set_tree_visible   × m
                 ├─ _refresh_source_panel                                  (main.py:1254)
                 │    ├─ RightPanel.update_project_sources        → ProjectTreeView 作り直し
                 │    ├─ RightPanel.set_loaded_distance_available  → LoadedTreeView.refresh()  ①
                 │    └─ RightPanel.update_loaded_sources          → LoadedTreeView.refresh()  ②
                 ├─ _refresh_tree_panel                                    (main.py:1280)
                 │    ├─ RightPanel.update_project_trees           → ProjectTreeView 作り直し
                 │    ├─ RightPanel.set_loaded_distance_available   → LoadedTreeView.refresh()  ③
                 │    └─ RightPanel.update_loaded_trees             → LoadedTreeView.refresh()  ④
                 └─ _redraw()                                              (main.py:851)
                      └─ scene.flush_to_screen() → canvas.native.repaint()（同期再描画）
```

①③は `_distance_available` が変わっていなくても無条件に `refresh()` する完全な空振りである
（`set_distance_available` は受け取った値を代入して `refresh()` するだけ、`loaded_tree.py:294-300`）。

### 2.2 `refresh()` の中で列幅が動く（実測）

`ui/loaded_tree.py` をそのまま offscreen の Qt 5.15.14 で動かし、`refresh()` の各段階で
`header.sectionSize()` とビューポート幅を測った結果（ビュー幅 300px、行 40 件＝縦スクロールバーあり）:

```
model.clear()            [  0,  0,  0,   0,   0]   viewport 300   scrollbar なし
setColumnCount(5)        [104,104,104, 104, 104]   viewport 300   ← 既定幅に全リセット
setHorizontalHeaderLabels[104,104,104, 104, 104]   viewport 300
setSectionResizeMode 一式 [ 36, 22, 22, 116, 104]   viewport 300   ← Stretch を「scrollbar なし幅」で計算
appendRow / setExpanded  [ 36, 22, 22, 116, 104]   viewport 300
resizeColumnToContents   [ 36, 22, 22, 130,  90]   viewport 300
updateGeometries         [ 36, 22, 22, 116,  90]   viewport 286   ← scrollbar が戻り、幅も戻る
```

3 つのことが起きている:

1. `model.clear()` で列そのものが消え、`setColumnCount(5)` で**全列が既定幅（104px）に戻る**。
   `refresh()` が毎回 `setSectionResizeMode` と `resizeSection` をやり直しているのはこのため
2. 行が 0 件になるので**縦スクロールバーが消え、ビューポートが約14px広がる**。
   その広い幅で `Stretch` の Name 列が決まる
3. `updateGeometries()`（`loaded_tree.py:412`）でスクロールバーが戻り、そこで初めて確定する

つまり `refresh()` は「列幅が 3〜4 回動いてから元に戻る」処理で、それが 1 クリックに 4 回走る。

**実機での確認方法**（一時的なデバッグコード）:

```python
self.header().sectionResized.connect(
    lambda i, o, n: print(f"col{i}: {o} -> {n}"))
```

全体の eye を 1 回押して 8 行以上流れれば本件。行ごとの eye では 1 行も出ない。

### 2.3 中間状態が画面に出る仕組み

Qt は普段イベントループに戻るまで描画しないので、上の中間状態は**同期再描画が挟まったときだけ**
画面に出る。`_redraw()` の末尾の `scene.flush_to_screen()` は
`canvas.native.repaint()`（`ui/scene.py:401`）で、Qt5 の `repaint()` は
**そのウィンドウで dirty になっている他のウィジェットもまとめて同期描画する**。

同じ offscreen 環境で、`refresh()` の途中に別ウィジェットの `repaint()` を挟むと:

```
途中の列幅 [36, 22, 22, 94, 104]  viewport 278   ツリーのpaintEvent 1回   ← 中間状態が描かれる
確定の列幅 [36, 22, 22, 94,  90]  viewport 264
```

`setUpdatesEnabled(False)` で囲むと同じ場所で **paintEvent 0 回**になる（§1.3 の裏取り）。

> 正直に書いておくと、**実機のどのフレームが中間状態を拾っているかまでは特定できていない**。
> 現行コードの `flush_to_screen()` は 4 回の `refresh()` が終わった後に走るので、理屈の上では
> 確定後の幅を描くはずである（ウィンドウの合成・リサイズ・別経路の同期描画など、他にも
> 中間状態を拾いうるタイミングがある）。ただし**中間状態が存在すること自体は上のとおり実測済み**で、
> §3・§4 の修正はその中間状態を発生させなくするものなので、どのフレームが拾っていたかに
> 関係なく症状は消える。§9 の手動確認 1〜3 で実機の結果を確かめること。

### 2.4 なぜ「非表示→表示」のときだけ見えるのか

`_redraw()` → `flush_to_screen()` は**同期の 1 フレーム描画**で、全表示にした直後は全点の
GPU アップロードと描画を伴うため UI が止まる時間が長い。全非表示側は描くものが無いので一瞬で終わる。
中間状態のフレームが画面に留まる時間の差が、「表示にするときだけ」「ことがある」という
見え方になっていると考えられる。

### 2.5 行ごとの eye がチラつかない理由（＝診断の裏取り）

| 操作 | `refresh()` | 症状 |
|---|---|---|
| 行の eye | 0 回（`_handle_toggle_click` が in-place） | チラつかない |
| 行の lock | 0 回（同上） | チラつかない |
| **ヘッダーの eye** | **4 回** | **チラつく（本件）** |
| 色見本 | 4 回（`_on_*_color_changed` が両パネルを作り直す） | 同種のチラつきが起きうる |
| ソート切替・⇅ | 1 回（ビュー内で `refresh()`） | 同上 |

「表示切替の中でヘッダーの eye だけが作り直す」という分布が、報告された症状の分布と一致する。

---

## 3. `ui/loaded_tree.py` の変更

### 3.1 `set_all_visible()` を新設

`_handle_toggle_click`（`:569`）の直後、あるいは `_all_rows_visible`（`:526`）の隣に置く。
`_all_rows_visible` と同じ走査で、読む代わりに書く:

```python
    def set_all_visible(self, visible: bool):
        """全行のeye列をまとめて書き換える（**モデルは作り直さない**）。

        行ごとのeye（`_handle_toggle_click`のCOL_EYE分岐）をn行に広げただけのもの。
        `refresh()`を通すと`model.clear()`のたびに列幅が動くため、表示切替では
        作り直さない（docs/loaded_all_eye_refresh_plan.md §2.2）。

        `_source_args`/`_tree_args`が抱えるvisible辞書は`TreeStore.view_state`の
        実体そのものなので、ここで控えを直す必要はない（同 §1.2）。
        """
        model = self.model()
        icon = self._icon_eye_on if visible else self._icon_eye_off
        for items in (self._source_name_items, self._tree_name_items):
            for name_item in items.values():
                eye = model.itemFromIndex(name_item.index().siblingAtColumn(COL_EYE))
                if eye is None:
                    continue
                eye.setData(visible, _ROLE_VISIBLE)
                eye.setIcon(icon)
        self._update_header_eye_icon()
```

- `setData` / `setIcon` は `model.itemChanged` を出すが、`_on_item_changed`（`:657`）は
  `item.column() != COL_NAME` で弾くので影響しない
- `_update_header_eye_icon()` は `_all_rows_visible()` を読み直すので、書き換えた後に呼ぶこと
- **シグナルは出さない**（出す側は `_on_header_clicked`）。`set_highlight` と同じく
  「外から呼べる状態の反映」であり、`_syncing` は不要（選択に触らないため）

冒頭の関数一覧（`:38-51`）に 1 行足す:

```
LoadedTreeView.set_all_visible     ：　全行のeye列をその場で書き換える（モデルは作り直さない）
```

### 3.2 `_on_header_clicked` の COL_EYE 分岐

```python
    def _on_header_clicked(self, col: int):
        if col == COL_EYE:
            visible = not self._all_rows_visible()
            self.set_all_visible(visible)      # 先に自分の行を直す（行ごとのeyeと同じ順序）
            self.sig_all_visible.emit(visible)
            return
```

`_all_rows_visible()` を 2 回読まないよう、判定結果を変数に受けてから使うこと
（`set_all_visible` の後に読むと必ず `visible` と同じになり、送る値が反転する）。

### 3.3 `refresh()` を `setUpdatesEnabled` で囲む

既存の `try` / `finally`（`:355`, `:414`）にそのまま相乗りする:

```python
        self._building = True
        self._syncing = True
        self.setUpdatesEnabled(False)   # 作り直しの途中の列幅を描かせない（§1.3）
        try:
            ...
        finally:
            self._building = False
            self._syncing = False
            self.setUpdatesEnabled(True)
```

docstring に 1 文足す:

> 作り直しの途中は列幅が既定値へ一度戻る（`model.clear()`で列ごと消えるため）ので、
> 全体を`setUpdatesEnabled(False)`で囲んで中間状態を描かせない
> （docs/loaded_all_eye_refresh_plan.md §1.3）。

`refresh()` は再入しない（`set_*` 系はどれも同期で 1 回呼ぶだけ）ので、単純な True/False で足りる。
入れ子を考慮したカウンタは作らない。

### 3.4 空振りの `refresh()` を止める

```python
    def set_distance_available(self, available: bool):
        """...（既存の docstring）"""
        if available == self._distance_available:
            return                      # 空振り（main.pyがパネル更新のたびに呼ぶ、§2.1）
        self._distance_available = available
        if not available and self._metric_key == METRIC_DISTANCE:
            self._metric_key = METRIC_PROG
        self.refresh()

    def set_metric_key(self, key: str):
        if key == self._metric_key:
            return
        self._metric_key = key
        self.refresh()
```

`set_distance_available` の早期 return は安全: `available` が変わっていないなら
「距離が消えたので Prog. に戻す」判定も前回済ませている。
`RightPanel.set_loaded_distance_available` 側の `_update_loaded_metric_tooltip()`
（`right_panel.py:629`）は**そのまま毎回呼ぶ**こと（ビューの `refresh()` とは独立で、安い）。

これで `_refresh_source_panel` / `_refresh_tree_panel` を通る全経路（ロード・アンロード・
リネーム・色変更・未分類に戻す等）でも `refresh()` が 4 回→2 回に減る。

---

## 4. `main.py` の変更

### 4.1 `_on_all_visible` からパネル再構築を外す

```python
    def _on_all_visible(self, visible: bool):
        """ロード済みパネルの共通ヘッダーのeyeで、全ソース・全個体をまとめて表示/非表示にする
        （旧_on_source_all_visible/_on_tree_all_visibleを統合し、_redraw()を1回で済ませる、
        docs/loaded_panel_folder_plan.md §4.7）。

        対象は**ロード済みプールだけ**。eyeが効くのはロード済みプールに限られるうえ、
        未ロードのidへ書くとアンロード時にpopしたフラグが復活してしまう
        （docs/unload_visibility_reset_plan.md §2.3）。

        **パネルは作り直さない**。行のeyeは`LoadedTreeView.set_all_visible`が
        シグナルを出す前に書き換えており、行ごとのeye（_on_source_visibility）と
        同じ経路になっている（docs/loaded_all_eye_refresh_plan.md §1.1）。
        """
        for source_id in self.store.loaded_sources:
            self.store.set_source_visible(source_id, visible)
        for tree_id in self.store.loaded_trees:
            self.store.set_tree_visible(tree_id, visible)
        self._selected = {}
        self.panel.set_hide_button_enabled(False)
        self._redraw()
```

`_refresh_source_panel()` / `_refresh_tree_panel()` の 2 行を消すだけ。消して困るものが無いことの確認:

| 消える更新 | 表示切替で変わるか |
|---|---|
| プロジェクトパネルの行（ロード状態・Prog.） | 変わらない（eye はロード状態ではない） |
| ロード済みパネルの行（名前・色・lock・値） | 変わらない |
| ロード済みパネルの eye 列 | **`set_all_visible` が直接更新する** |
| ヘッダーの eye アイコン | **`set_all_visible` が `_update_header_eye_icon()` を呼ぶ** |
| `set_advance_enabled` / `_update_loaded_buttons_enabled` | 行数が変わらないので変わらない |
| 「距離」列の有無 | `_c2c_results` は触っていないので変わらない |

ロード済み Advance テーブル（`LoadedTableDialog`）はモーダル（`dlg.exec_()`、`main.py:1129`）で、
開いている間はパネルのヘッダーを押せないため、裏で食い違うことはない。

### 4.2 `_on_object_visibility_requested` の docstring を直す

`main.py:1174` の docstring に「ヘッダの全表示eyeと同じ事情」とあるが、その前提が無くなるので
書き換える（コードは今回変更しない、§10）:

```python
        """(kind, ident) を既存の表示切替ハンドラへ振り分け、パネルのeyeも合わせる。

        パネル自身のeyeから来る経路（_on_source_visibility / _on_all_visible）はパネルを
        作り直さないが、テーブルから来た場合はパネルの行のeyeが古いままになるため、
        ここだけ再構築する（docs/loaded_advance_table_plan.md §2.2。モーダルの裏なので
        作り直しのチラつきは見えない、docs/loaded_all_eye_refresh_plan.md §10）。
        """
```

---

## 5. ファイル別の変更まとめ

| ファイル | 変更 |
|---|---|
| `ui/loaded_tree.py` | `set_all_visible()` を新設（§3.1）。`_on_header_clicked` の COL_EYE 分岐を差し替え（§3.2）。`refresh()` を `setUpdatesEnabled` で囲む（§3.3）。`set_distance_available` / `set_metric_key` に早期 return（§3.4）。冒頭の関数一覧に 1 行 |
| `main.py` | `_on_all_visible` から `_refresh_source_panel()` / `_refresh_tree_panel()` を削除し docstring に 1 段落（§4.1）。`_on_object_visibility_requested` の docstring を修正（§4.2） |
| `tests/test_loaded_all_visible.py`（新規） | §6 |
| `CLAUDE.md` | §7 |
| `ui/right_panel.py` / `ui/project_tree.py` / `ui/scene.py` / `core/**` | **変更なし** |

---

## 6. テスト（`tests/test_loaded_all_visible.py`）

GUI を立てないのがこのリポジトリの作法なので、`tests/test_scene_flush.py` と同じ
「ダミーの self に `MistApp` のメソッドを束ねて呼ぶ」やり方で `_on_all_visible` だけを見る。
`LoadedTreeView` 側（`set_all_visible` / ヘッダーアイコン）は §9 の手動確認に回す。

```python
"""MistApp._on_all_visible がパネルを作り直さないことの確認
（docs/loaded_all_eye_refresh_plan.md §6）。

偽ストア・偽パネルで `MistApp._on_all_visible` を単体で呼ぶだけなので、GUI/GLは一切起動しない
（tests/test_scene_flush.py と同じ考え方）。
"""

from __future__ import annotations

import main


class _FakeStore:
    def __init__(self):
        self.loaded_sources = {1: object(), 2: object()}
        self.loaded_trees = {10: object()}
        self.source_visible = {}
        self.tree_visible = {}

    def set_source_visible(self, sid, visible):
        self.source_visible[sid] = visible

    def set_tree_visible(self, tid, visible):
        self.tree_visible[tid] = visible


class _FakeLeftPanel:
    def set_hide_button_enabled(self, enabled):
        self.enabled = enabled


def _make_app():
    class _DummyApp:
        calls = []

        def _redraw(self):
            type(self).calls.append("redraw")

        def _refresh_source_panel(self):
            type(self).calls.append("refresh_source_panel")

        def _refresh_tree_panel(self):
            type(self).calls.append("refresh_tree_panel")

    app = _DummyApp()
    _DummyApp.calls = []
    app.store = _FakeStore()
    app.panel = _FakeLeftPanel()
    app._selected = {"dummy": 1}
    return app


def test_all_visible_writes_every_loaded_pool():
    app = _make_app()
    main.MistApp._on_all_visible(app, False)
    assert app.store.source_visible == {1: False, 2: False}
    assert app.store.tree_visible == {10: False}


def test_all_visible_does_not_rebuild_panels():
    """作り直すと列幅が一瞬変わる（§2.2）。行のeyeはビュー側が直すので再構築は不要。"""
    app = _make_app()
    main.MistApp._on_all_visible(app, True)
    assert "refresh_source_panel" not in type(app).calls
    assert "refresh_tree_panel" not in type(app).calls


def test_all_visible_redraws_once():
    app = _make_app()
    main.MistApp._on_all_visible(app, True)
    assert type(app).calls.count("redraw") == 1


def test_all_visible_clears_selection():
    app = _make_app()
    main.MistApp._on_all_visible(app, True)
    assert app._selected == {}
    assert app.panel.enabled is False
```

実行: `pytest tests/test_loaded_all_visible.py -q`（全体は `pytest -q`）。

既存テストへの影響は無い（`_on_all_visible` を叩いているテストは現状ない）。

---

## 7. `CLAUDE.md` の更新

1. ロード済みの一括 eye の項（`:1075-1090`）:
   - 「and then refreshes both panels before redrawing exactly once」を
     **「and then redraws exactly once — it does **not** rebuild either panel」**に直す
   - 次の 1 文を足す:

     > The row eye icons are updated in place by `LoadedTreeView.set_all_visible()` before the
     > signal is emitted, exactly like a single row's own eye toggle — going through
     > `refresh()` would tear the model down (`model.clear()` drops the columns *and* the
     > vertical scrollbar, so the `Stretch` Name column is briefly recomputed against a
     > ~14px wider viewport) and the column widths visibly jump for a frame
     > (docs/loaded_all_eye_refresh_plan.md §2.2).

2. `LoadedTreeView` の説明（`:244-246` 付近）の `sig_all_visible` に触れている箇所に、
   「ヘッダーの eye はモデルを作り直さない」を 1 句添える。

3. `refresh()` に触れている箇所（`:235` 付近の色変更の説明など）に、
   `refresh()` が `setUpdatesEnabled(False)` で囲まれていること、
   **表示状態の切替を `refresh()` 経由でやらないこと**を規約として 1 文で書く:

   > `LoadedTreeView.refresh()` rebuilds the whole model, so it is for *content* changes
   > (rows, names, colors, metric, sort order) — never for toggling eye/lock state, which is
   > always written in place (docs/loaded_all_eye_refresh_plan.md §1.1).

---

## 8. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `refresh()` の `model.clear()` を `model.removeRows(0, rowCount())` に変えて列とヘッダーを残す | 列幅の既定値リセット（104px）は消せるが、**行が 0 件になる瞬間は同じ**なのでスクロールバーは消え、`Stretch` の Name 列は依然として広い幅で計算され直す。半分しか直らないのに、ヘッダー項目・スパン・リサイズモードの寿命管理が `refresh()` と `__init__` に分かれて複雑になる |
| Name 列の `Stretch` をやめ、幅を自前計算して `Interactive` で入れる | パネル幅の変更・スプリッタ操作のたびに自前で追随する羽目になる。原因は Stretch ではなく「行を全部捨てること」なので筋が悪い |
| `refresh()` の末尾で `header.resizeSections()` を呼び直す | 実測では確定値は既に正しい（§2.2 の最終行）。効かない |
| `_on_all_visible` の中で `_refresh_*_panel()` の代わりに `RightPanel.set_loaded_all_visible()` を呼ぶ | 行ごとの eye と更新方向が逆になる。`RightPanel` の公開 API も増える（§1.2） |
| `setUpdatesEnabled` だけ入れて `_on_all_visible` はそのまま | 見た目は直るが、1 クリックで 4 回のフルリビルド（行数ぶんの `QStandardItem` 生成）が残る。本リポジトリの主題（処理の重さの解消）に反する |
| `QTimer.singleShot(0, ...)` で `refresh()` を遅延・集約する | 4 回が 1 回になるだけで中間状態は残る。表示が 1 フレーム遅れる副作用も付く |
| ヘッダー eye の状態を記憶変数に戻して `refresh()` を減らす | `docs/unload_visibility_reset_plan.md` §4 で明示的に捨てた設計。ズレの温床に戻る |

---

## 9. 手動確認

1. ソース 2 件・個体 10 件程度をロードし、ロード済みパネルに**縦スクロールバーが出る高さ**にしておく
2. ヘッダーの eye を押して**全非表示**→ もう一度押して**全表示**。
   **列幅が一瞬も動かないこと**（本件。値列と Name 列の境界を見ると分かりやすい）
3. 点数の多いソース（数百万点）で 2 を繰り返す。表示にした瞬間に UI が止まっても列幅は動かないこと
4. 行の eye を 1 つだけ OFF にして混在状態にし、ヘッダーの eye を押す → **全表示**になること（現行どおり）
5. 行の eye を 1 つずつ全部 OFF → ヘッダーの eye も消灯すること（導出の確認）
6. ヘッダーの eye で全非表示にした直後に、行ごとの eye を 1 つ ON → その行だけ出る・ヘッダーは消灯のまま
7. 全非表示のまま Unload All → 再ロード → 全表示で載ること（`docs/unload_visibility_reset_plan.md` の回帰確認）
8. 全非表示のまま「ロード済み」見出しの Advance を開く → テーブルの eye 列が全部 OFF で出ること
   （`view_state` を直接見ているので影響しないはずの確認）
9. Advance テーブルの eye で 1 件だけ ON → 閉じる → パネルの行とヘッダーが一致すること（§10 の経路）
10. ソート（Name / 値の列ヘッダー）と ⇅ の切替を数回 → 列幅が動くのは 1 回だけで、
    作り直しの途中の姿が出ないこと（§3.3 の確認）
11. 色見本で色を変える → 行の色が変わる。列幅が動かないこと（`refresh()` 2 回経路の確認）
12. 個体のリネーム、右クリックからのロード/アンロード → いずれも今までどおり動くこと
13. C2C 計算後に ⇅ で「距離」を選ぶ → 距離列が出る。その後アンロードで距離が消えると Prog. に戻ること
    （§3.4 の早期 return がこの復帰を壊していないことの確認）

**2 を直しても症状が残る場合**は、パネルの作り直しが原因ではない。
§2.2 の `sectionResized` ロガーを仕込んで「押した瞬間に列幅が動いているのか」をまず切り分け、
動いていなければ 3D ビュー側（スプリッタ・`QOpenGLWidget` の合成）を疑うこと。

---

## 10. 将来の余地（今回はやらない）

- **ロード済み Advance テーブル経由の eye**（`main._on_object_visibility_requested`、`main.py:1174`）も
  `_refresh_source_panel()` / `_refresh_tree_panel()` を呼んでいる。`set_all_visible` と同じ形で
  1 行版の `set_row_visible(kind, ident, visible)` を足せば作り直しを 0 にできる。
  ただしこの経路は**モーダルの裏**なのでチラつきは見えず、今回の症状とは無関係。
  API を 2 本に増やす前に、`set_all_visible` の形が落ち着いてから足す
- 色変更（`sig_*_color_changed`）も同じく in-place で済む（`_swatch_icon` はキャッシュ済み）。
  同上の理由で今回は触らない
- `refresh()` 自体を「差分更新」にする案。行数がロード済み件数（多くて数百）なので、
  今回の修正で作り直しの回数が減れば体感上の必要は無い

---

## 11. 実装プロンプト

> `docs/loaded_all_eye_refresh_plan.md` に従って実装してください。
>
> 1. `ui/loaded_tree.py`: §3.1 の `set_all_visible()` を新設し、`_on_header_clicked` の
>    `COL_EYE` 分岐を §3.2 のとおり「判定 → `set_all_visible` → `emit`」に差し替える。
>    `refresh()` の本体を `setUpdatesEnabled(False)` / `finally` の `True` で囲む（§3.3）。
>    `set_distance_available` と `set_metric_key` に「値が変わらなければ何もしない」早期 return を
>    足す（§3.4）。冒頭の関数一覧に `set_all_visible` を 1 行足す。
> 2. `main.py`: `_on_all_visible` から `_refresh_source_panel()` / `_refresh_tree_panel()` の
>    2 行を削除し、docstring に §4.1 の段落を足す。`_on_object_visibility_requested` の
>    docstring を §4.2 のとおり直す（コードは変えない）。
> 3. `tests/test_loaded_all_visible.py` を §6 のとおり新規作成する。
> 4. `CLAUDE.md` を §7 のとおり更新する。
>
> `ui/right_panel.py` / `ui/project_tree.py` / `ui/scene.py` / `core/**` は変更しないこと。
> `sig_all_visible` の型と意味、混在状態から押したら全表示になる挙動、
> ヘッダー eye アイコンを `_all_rows_visible()` から導出する方式は変えないこと。
