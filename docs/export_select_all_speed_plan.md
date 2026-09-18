# LAS出力ダイアログ：見出しの一括チェックが `O(n²)` になっている不具合を直す

`ui/select_pane.py` の `_GroupPane._on_header_clicked`（LAS 出力ダイアログの
`Source` / `Tree` 見出し左端のチェックボックス）を押したとき、**個体の件数の 2 乗に比例した
時間がかかっていて、1000 件で約 2 秒、5000 件で約 52 秒フリーズする**。
原因は「行数ぶんの通知を 1 本にまとめる」つもりで書いた
`model.dataChanged.emit(...)` が、**`QStandardItemModel` の内部で行数ぶんの
`itemChanged` に展開し直される**ことと、その直前で再入防止フラグ `_syncing` を
**下ろしてしまっている**ことの組み合わせ。

直すのは `ui/select_pane.py` の **1 メソッド・実質 2 行**（フラグを下ろす位置を
`emit` の後ろへ移す）。実測で **1000 件 2,154ms → 3.1ms（約 690 倍）**。

- 対象ブランチ: 作業ツリーで直接編集し、コミットは人間が行う
- **`core/` にも永続層（`project.json` / `revs/` / `data/`）にも `TreeStore` にも触らない**
- **`ui/export_dialog.py` は 1 行も変えない。** `main.py` も変えない。
  ダイアログの戻り値の形（`(source_ids, tree_ids)` / `None`）も変わらない
- **見た目・操作・挙動は 1 つも変わらない。** 速くなるだけ
- `ui/adjacent_load_dialog.py` / `ui/loaded_tree.py` / `ui/project_tree.py` は
  **同じ書き方をしていない**ので触らない（§2.4 で確認済み）

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 直す場所 | **`ui/select_pane.py: _GroupPane._on_header_clicked` だけ** |
| 直し方 | `self._syncing = False` を **`model.dataChanged.emit(...)` の後ろへ移す**。`emit` を `try/finally` で囲み、例外が出てもフラグが立ちっぱなしにならないようにする |
| `dataChanged` の `emit` | **残す。** モデルの変更通知としては正しい書き方で、消すとモデル側の意味論が欠ける（§6） |
| `model.blockSignals` | **残す。** ループ中の行ごとの通知を止める役目は今も効いている（§3.3） |
| `_sync_header` / `counts` | **変えない。** どちらも `O(n)` の 1 パスで、1 回しか呼ばれなくなれば問題にならない（§3.4） |
| 期待する効果 | 個体 1000 件で **2,154ms → 3.1ms**、5000 件で **52,045ms → 14.8ms**（§3.5 の実測） |
| 計算量 | **`O(n²)` → `O(n)`**（`n` = そのペインの行数） |
| 回帰テスト | `tests/test_export_group_check.py` に **`QApplication` 不要**の 2 件を追加。「範囲 `dataChanged` は行数ぶんの `itemChanged` に化ける」という Qt の挙動そのものを固定する（§8） |
| 他ファイルへの波及 | **無い。** `ui/` 全体を検索して同じ書き方は `select_pane.py` の 1 か所だけ（§2.4） |
| 文書 | `ui/select_pane.py` の docstring、`docs/export_select_header_plan_v02.md` §4.5、`CLAUDE.md` の `select_pane.py` の段落に注記を足す（§5.3） |

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 いまのコード（`ui/select_pane.py`、197〜219 行目）

```python
    def _on_header_clicked(self, _checked=False):
        """全部チェック済みなら全解除、そうでなければ全選択（3状態への巡回はしない）。

        `blockSignals`で囲むのは、行数ぶんの`dataChanged`を1本にまとめるため。
        `finally`で必ず戻す——途中で例外が出たままモデルの信号が止まると、
        以後チェックしても画面が更新されない「静かな死に方」をする。
        """
        model = self._view.model()
        n = model.rowCount()
        if n == 0:
            return
        target = Qt.Unchecked if all(model.item(r).checkState() == Qt.Checked
                                     for r in range(n)) else Qt.Checked
        self._syncing = True
        model.blockSignals(True)
        try:
            for r in range(n):
                model.item(r).setCheckState(target)
        finally:
            model.blockSignals(False)
            self._syncing = False          # ← ここが早すぎる（§3.2）
        model.dataChanged.emit(model.index(0, 0), model.index(n - 1, 0), [Qt.CheckStateRole])
        self._sync_header()
```

このコードは `docs/export_select_header_plan_v02.md` §4.5 のコード片を**そのまま**実装したもの。
計画の時点で入っていた欠陥なので、実装が計画から外れたわけではない。

### 2.2 `_syncing` が守っているもの

```python
    def _on_item_changed(self, _item):
        """行のチェックが変わったら見出しの3状態を引き直す。"""
        if self._syncing:
            return
        self._sync_header()

    def _sync_header(self):
        model = self._view.model()
        flags = [model.item(r).checkState() == Qt.Checked for r in range(model.rowCount())]
        self._check.setCheckState(_group_check_state(flags))
        self.checkedCountChanged.emit()
```

- `_sync_header` は**全行を走査する `O(n)`**
- さらに `checkedCountChanged` → `ExportSelectionDialog._update_count_label` →
  `_GroupPane.counts()` → `checked_ids()` で、**もう 1 回 `O(n)`** が走る
- つまり `_on_item_changed` が 1 回飛ぶたびに、**そのペインの全行を 2 往復**する

### 2.3 `QStandardItemModel` は範囲 `dataChanged` を行数ぶんの `itemChanged` に戻す

`QStandardItemModel` は**自分の `dataChanged` を自分で受けて** `itemChanged` を出し直す
（Qt5 の `QStandardItemModelPrivate::_q_emitItemChanged`：`topLeft.row()` から
`bottomRight.row()` までを for で回し、行ごとに `emit q->itemChanged(item)`）。

`QApplication` 無しで確かめられる：

```python
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QStandardItem, QStandardItemModel

m = QStandardItemModel()
seen = []
m.itemChanged.connect(lambda it: seen.append(it.row()))
for i in range(5):
    it = QStandardItem(f"n{i}"); it.setCheckable(True); it.setCheckState(Qt.Checked)
    m.appendRow(it)
seen.clear()

m.blockSignals(True)
for r in range(5):
    m.item(r).setCheckState(Qt.Unchecked)
m.blockSignals(False)
print(seen)        # → []          blockSignals中は1本も出ない（ここは意図どおり）

m.dataChanged.emit(m.index(0, 0), m.index(4, 0), [Qt.CheckStateRole])
print(seen)        # → [0, 1, 2, 3, 4]   1回のemitが5本のitemChangedに化ける
```

**「行数ぶんの `dataChanged` を 1 本にまとめる」という狙いは、`QStandardItemModel` では成立しない。**
まとめられるのは `dataChanged` の本数だけで、`itemChanged` の本数は減らない。

### 2.4 同じ書き方は他に無い

`ui/` と `main.py` を `dataChanged` / `blockSignals` / `itemChanged` で検索した結果：

| 場所 | 中身 | 今回の対象か |
|---|---|---|
| `ui/select_pane.py:211-218` | `blockSignals` ＋ 範囲 `dataChanged.emit` | **対象** |
| `ui/project_tree.py:175` | `model.itemChanged.connect` のみ（一括 `setCheckState` は無い） | 対象外 |
| `ui/loaded_tree.py:222` | 同上 | 対象外 |
| `ui/adjacent_load_dialog.py` | 行ごとの `QCheckBox` ウィジェット方式。モデルを使っていない | 対象外 |

**波及範囲はこの 1 メソッドに閉じている。**

---

## 3. なぜ遅いのか

### 3.1 起きていること（1 クリックの流れ）

```
見出しのチェックを1回押す
 ├ ① 全行の現在値を見て target を決める                      … O(n)
 ├ ② _syncing = True / blockSignals(True)
 ├ ③ n 行に setCheckState                                    … O(n)、通知は止まっている
 ├ ④ blockSignals(False) / _syncing = False   ← ここが早い
 ├ ⑤ dataChanged.emit(0..n-1)
 │    └ QStandardItemModel が itemChanged を n 本出し直す
 │         └ _on_item_changed が n 回呼ばれる
 │              └ _syncing が False なので **通り抜ける**
 │                   └ _sync_header() … O(n)
 │                        └ checkedCountChanged → counts() → checked_ids() … O(n)
 │        ⇒ ここだけで O(n²)          ★これが遅さの正体
 └ ⑥ _sync_header() をもう1回                                … O(n)
```

### 3.2 一言でいうと

**`_syncing` を `finally` の中で下ろしているせいで、再入防止フラグが
「一番守らなければいけない瞬間」＝`dataChanged.emit` の最中に、もう下りている。**

`blockSignals(False)` と `_syncing = False` が同じ `finally` に並んでいるので、
一見「対になっている 2 つを一緒に戻している」ように読める。
しかし 2 つの役目は**時間の範囲が違う**：

| | 守る範囲 |
|---|---|
| `model.blockSignals` | **`setCheckState` のループの間だけ**（ループが終われば用済み） |
| `self._syncing` | **`dataChanged.emit` が終わるまで**（`emit` こそが `_on_item_changed` を呼ぶ張本人） |

### 3.3 `blockSignals` は無駄ではない

`blockSignals` を外すと、ループの `setCheckState` 1 回ごとに
`itemChanged` ＋ `dataChanged` が飛ぶ。`_syncing` があるので `_sync_header` は走らないが、
**PyQt のシグナル往復が `2n` 回**増える。残しておくのが正しい。

### 3.4 `_sync_header` 自体は遅くない

`_sync_header`（`O(n)`）＋ `counts()`（`O(n)`）は、1 クリックにつき 1 回なら
**20000 行でも 44ms**（§3.5）。`n` 回呼ばれていることだけが問題で、中身を速くする必要は無い。

### 3.5 実測

**計測環境**：PyQt5 5.15.11 / Qt 5.15.14、`QT_QPA_PLATFORM=offscreen`。
`ui/select_pane.py` の `_GroupPane` と `ui/export_dialog.py` の
`checkedCountChanged` → `_update_count_label`（→`counts()`→`checked_ids()`）を
そのまま写した再現コードで、`Tree` ペインの見出しを 1 回押す時間。
プロジェクトの `.venv` は PyQt5 5.15.11 / Qt 5.15.2 で、同じコード経路。

**(a) ダイアログ丸ごと（Source ＋ Tree ＋ 件数ラベル）**

| Source 件数 | Tree 件数 | 現行 | 修正後 | 倍率 |
|---:|---:|---:|---:|---:|
| 20 | 200 | **84.1 ms** | 0.6 ms | 140× |
| 20 | 500 | **504.0 ms** | 1.6 ms | 315× |
| 20 | 1000 | **2,154.3 ms** | 3.1 ms | **695×** |
| 30 | 2000 | **8,045.5 ms** | 6.2 ms | 1,298× |
| 50 | 5000 | **52,044.6 ms** | 14.8 ms | 3,517× |

件数が 2 倍になると時間が約 4 倍。**きれいに `O(n²)`。**
`Source` 側が遅く感じられないのは、単に件数が少ないから。

**(b) 内訳（`_on_item_changed` と `_sync_header` が何回走ったか）**

| 行数 | 方式 | 所要 | `itemChanged` | `_sync_header` |
|---:|---|---:|---:|---:|
| 500 | 現行 | 145.7 ms | 500 | **501** |
| 500 | 修正後 | 0.8 ms | 500 | **1** |
| 1000 | 現行 | 702.8 ms | 1000 | **1001** |
| 1000 | 修正後 | 1.7 ms | 1000 | **1** |
| 2000 | 現行 | 2,411.3 ms | 2000 | **2001** |
| 2000 | 修正後 | 3.4 ms | 2000 | **1** |
| 5000 | 修正後 | 8.7 ms | 5000 | 1 |
| 20000 | 修正後 | 44.3 ms | 20000 | 1 |

`itemChanged` の本数は修正後も変わらない（= §2.3 の Qt の挙動は変えられない）。
変わるのは **`_sync_header` が `n+1` 回から 1 回になる**ことだけ。それで十分。

**(c) 行を 1 つだけトグルしたとき（今回は変わらない・参考値）**

| 行数 | 所要 |
|---:|---:|
| 500 | 0.30 ms |
| 2000 | 1.16 ms |
| 5000 | 3.13 ms |
| 20000 | 15.76 ms |

個別行は元々 `O(n)` で、体感できる遅さではない。**今回は触らない**（§10）。

---

## 4. 危ないところ（実装前に押さえる）

### 4.1 `blockSignals(False)` と `_syncing = False` を**同じ `finally` に置かない**

これが今回の不具合そのもの。2 つを別の `try/finally` に分け、
**`_syncing` の `finally` が `dataChanged.emit` を囲む**ようにする（§5.1）。

### 4.2 `_syncing` は必ず `finally` で下ろす

`emit` の後ろにベタ書きすると、`emit` の先（`_on_item_changed` 以外の受け手）で
例外が出たときにフラグが立ちっぱなしになる。そうなると
**以後どの行をチェックしても見出しの ☑/■/☐ と件数ラベルが更新されない**という、
落ちもしないし例外も出ない「静かな死に方」をする。
元コードが `blockSignals` を `finally` にしていたのと同じ配慮を、`_syncing` にも入れる。

### 4.3 `emit` を消してはいけない

`dataChanged` は「モデルの中身が変わった」という**モデル側の通知**で、
`QListView` はこれを見て塗り直す。`self._view.viewport().update()` で代用しても
今の画面は同じに見えるが、将来 `QSortFilterProxyModel` を挟んだとき
（一覧の絞り込みは `docs/export_select_header_plan_v02.md` §10 の将来案）に
プロキシが変更を知れなくなる。**残す**（§6）。

### 4.4 `_sync_header()` の最後の 1 回は残す

`_on_item_changed` を全部握りつぶすので、見出しの ☑/■/☐ と
件数ラベルを更新するのは**この最後の 1 回だけ**になる。消すと見出しが固まる。

### 4.5 挙動は 1 つも変わらないことを確かめる

「速くなったが動きが変わった」では意味が無い。§9 の手動確認で、
**■ から押したら ☑ になる（☐ を経由しない）**、**片方のグループにしか効かない**、
**件数ラベルが合っている**、の 3 つを必ず見る。
描画が実際に更新されることは、修正後のコードで `viewport` の描画結果を
`grab()` して突き合わせ、**全解除で絵が変わり、全選択で元に戻る**ことを確認済み。

---

## 5. 実装

### 5.1 `ui/select_pane.py: _GroupPane._on_header_clicked`

**変更はこのメソッドだけ。** `finally` を 2 つに分ける。

```python
    def _on_header_clicked(self, _checked=False):
        """全部チェック済みなら全解除、そうでなければ全選択（3状態への巡回はしない）。

        `blockSignals`はループ中の行ごとの通知を止めるため、`_syncing`は
        そのあとの`dataChanged`を`_on_item_changed`に拾わせないため——
        **止めたい時間の長さが違うので、戻す場所も分ける**
        （docs/export_select_all_speed_plan.md §3.2）。

        `QStandardItemModel`は範囲`dataChanged`を**行数ぶんの`itemChanged`に
        展開し直す**（同 §2.3）。`_syncing`を`emit`の前に下ろすと、そのn本が
        すべて`_sync_header()`（`O(n)`）を呼んでしまい、一括選択が`O(n²)`になる
        （個体1000件で約2秒、5000件で約52秒フリーズしていた、同 §3.5）。

        どちらも`finally`で必ず戻す——モデルの信号が止まったままだと画面が
        更新されなくなり、`_syncing`が立ったままだと見出しと件数ラベルが
        固まる。どちらも落ちも例外も出ない「静かな死に方」をする（同 §4.2）。
        """
        model = self._view.model()
        n = model.rowCount()
        if n == 0:
            return
        target = Qt.Unchecked if all(model.item(r).checkState() == Qt.Checked
                                     for r in range(n)) else Qt.Checked
        self._syncing = True
        try:
            model.blockSignals(True)
            try:
                for r in range(n):
                    model.item(r).setCheckState(target)
            finally:
                model.blockSignals(False)
            model.dataChanged.emit(model.index(0, 0), model.index(n - 1, 0),
                                   [Qt.CheckStateRole])
        finally:
            self._syncing = False
        self._sync_header()
```

差分としては **`self._syncing = True` の直後に `try:` を開き、
`finally: self._syncing = False` を `emit` の後ろに置いただけ**。
`blockSignals` の `try/finally` も、`target` の計算も、最後の `_sync_header()` も元のまま。

### 5.2 これだけで直る理由

`dataChanged.emit` から戻ってくる `n` 本の `itemChanged` が、
`_on_item_changed` の先頭 `if self._syncing: return` で**全部止まる**。
`_sync_header()` は `emit` の後、`finally` を抜けてから **1 回だけ**走る。

### 5.3 docstring と文書

- **`ui/select_pane.py` のモジュール docstring**：
  `_GroupPane._on_header_clicked` の説明に 1 行足す。
  「`_syncing` は `dataChanged` の `emit` が終わるまで維持する
  （`QStandardItemModel` が範囲 `dataChanged` を行数ぶんの `itemChanged` に
  展開し直すため。`docs/export_select_all_speed_plan.md`）」
- **`docs/export_select_header_plan_v02.md` §4.5**：コード片を §5.1 に差し替え、
  「`blockSignals`で囲むのは、行数ぶんの`dataChanged`を1本にまとめるため」の行に
  **「ただし `itemChanged` の本数は減らない（`docs/export_select_all_speed_plan.md` §2.3）」**
  を追記する。§1 の決定事項表「一括チェックの emit」の行にも同じ参照を足す。
  **それ以外は書き替えない**（実装済みの記録として残す）
- **`CLAUDE.md` の `select_pane.py` の段落**：
  `blockSignals` / bulk-toggle に触れている箇所に、
  「`QStandardItemModel` re-emits a range `dataChanged` as one `itemChanged` **per row**,
  so `_syncing` must stay set until after that emit — dropping it earlier made the
  bulk toggle `O(n²)` (2.2s for 1000 individuals, 52s for 5000);
  see `docs/export_select_all_speed_plan.md`」を 1 文足す。
  `export_dialog.py` の段落は変えない

---

## 6. 却下した案

| 案 | 却下の理由 |
|---|---|
| `model.dataChanged.emit(...)` をやめて `self._view.viewport().update()` にする | **一番速い**（20000 行で 44.3ms → 32.0ms）し、`itemChanged` が 1 本も出なくなるので `_syncing` の位置を間違えようがない。実際に描画も正しく更新されることを確認済み。それでも却下するのは、**モデルの変更通知を出さずに画面だけ塗り直す**ことになり、将来 `QSortFilterProxyModel` を挟んだとき（絞り込み＝`docs/export_select_header_plan_v02.md` §10 の将来案）にプロキシが取り残されるため。速度差 12ms は、この一貫性を捨てるほどの価値が無い |
| `blockSignals` をやめ、`_syncing` だけで守る | `setCheckState` 1 回ごとに `itemChanged` ＋ `dataChanged` が飛ぶので、PyQt のシグナル往復が `2n` 回増える。`O(n)` のままではあるが、わざわざ遅くする理由が無い |
| `model.itemChanged.disconnect(self._on_item_changed)` で一時的に切る | フラグ 1 本より確実に見えるが、`disconnect` に失敗すると `TypeError` が飛ぶ、再 `connect` を忘れると二度と同期されない、と失敗の仕方が増える。`_syncing` の位置を直すだけで同じ効果が得られる |
| `_sync_header` / `counts` を差分更新（チェック済み件数をカウンタで持つ）にして `O(1)` にする | 根本原因（`n` 回呼ばれていること）を放置したまま定数倍を削る対症療法。しかも「モデルと別にカウンタを持つ」＝`docs/export_select_header_plan_v02.md` が捨てた「チェック状態の置き場所を 2 つにする」に逆戻りする。ズレたときに直しようがない |
| `checkedCountChanged` の発火を `QTimer.singleShot(0, ...)` でまとめる（デバウンス） | `n` 回の `_sync_header` は残るので `O(n²)` は消えない。おまけに件数ラベルの更新が 1 フレーム遅れる |
| `QSignalBlocker` を使って書き直す | `blockSignals` と等価で、`_syncing` の範囲の問題は何も解決しない。読みやすさも変わらない |
| `_GroupPane` 全体を `QSortFilterProxyModel` ＋ 一括 `setData` に作り替える | 直す量に対して壊す量が大きすぎる。今回の不具合は 2 行で直る |
| 一括選択のときだけ進捗ダイアログ（busy）を被せる | 遅いままでいいことにしてしまう。5000 件で 52 秒は「待たせ方」の問題ではない |

---

## 7. 意図的な妥協

- **`itemChanged` は修正後も `n` 本飛ぶ。** `QStandardItemModel` の作りなので変えられない。
  受け手が即 `return` するだけなので、20000 行でも 44ms に収まる（§3.5(b)）
- **個別行のトグルは `O(n)` のまま。** 20000 行で 15.8ms。体感できないので今回は触らない（§10）
- **`counts()` は `checked_ids()` の一覧を作ってから長さを取る**（件数だけ欲しいのに）。
  1 クリック 1 回なら誤差なので、今回は直さない
- **見た目・操作・戻り値は 1 つも変わらない。** ユーザーから見えるのは「固まらなくなった」だけ
- **`_GroupPane` を使う画面は LAS 出力ダイアログだけ**なので、他の画面は速くならない

---

## 8. テスト（`tests/test_export_group_check.py` に追記）

`_GroupPane` そのものは `QCheckBox` / `QListView` を作るので `QApplication` が要るが、
**今回固定したい挙動＝「範囲 `dataChanged` が行数ぶんの `itemChanged` に化ける」は
`QStandardItemModel` だけで再現でき、`QApplication` は要らない**（§2.3 で確認済み）。
既存テストの流儀（`QApplication` を立てない）をそのまま守れる。

ファイル先頭に import を足す：

```python
from PyQt5.QtGui import QStandardItem, QStandardItemModel
```

末尾に節を足す：

```python
# ── 一括チェックの計算量（ui/select_pane.py） ─────────────────────
# docs/export_select_all_speed_plan.md §2.3。`_GroupPane._on_header_clicked` が
# `_syncing` を `dataChanged` の emit の**後**まで維持しなければならない理由を、
# Qt の挙動そのものとして固定する。


def _checkable_model(n: int) -> QStandardItemModel:
    model = QStandardItemModel()
    for i in range(n):
        item = QStandardItem(f"n{i}")
        item.setCheckable(True)
        item.setCheckState(Qt.Checked)
        model.appendRow(item)
    return model


def test_block_signals_silences_the_bulk_loop():
    """`blockSignals`中の`setCheckState`は`itemChanged`を1本も出さない。"""
    model = _checkable_model(5)
    seen = []
    model.itemChanged.connect(lambda item: seen.append(item.row()))
    model.blockSignals(True)
    try:
        for r in range(5):
            model.item(r).setCheckState(Qt.Unchecked)
    finally:
        model.blockSignals(False)
    assert seen == []


def test_range_data_changed_reemits_item_changed_per_row():
    """範囲`dataChanged`を1回emitすると、QStandardItemModelが行数ぶんの
    `itemChanged`に展開し直す。「行数ぶんの通知を1本にまとめる」は成立しない。"""
    model = _checkable_model(5)
    seen = []
    model.itemChanged.connect(lambda item: seen.append(item.row()))
    model.dataChanged.emit(model.index(0, 0), model.index(4, 0), [Qt.CheckStateRole])
    assert seen == [0, 1, 2, 3, 4]
```

確認する内容：

| 確認 | 期待 |
|---|---|
| `blockSignals` 中のループ | `itemChanged` は 0 本 |
| 範囲 `dataChanged` を 1 回 emit | `itemChanged` が **行数ぶん**（5 本） |
| 既存の `_group_check_state` 8 件 | 変わらず通る |
| 既存の `_split_sizes` 7 件 | 変わらず通る |
| 既存の `_format_selection_count` 3 件 | 変わらず通る |

実行：

```
.venv/Scripts/python.exe -m pytest tests/ -q
```

既存テストは 1 件も変更しない。

---

## 9. 手動確認

**個体が数百件以上あるプロジェクト**で確かめること（100 件程度だと元々そこまで遅くない）。

1. 左パネルの `Export LAS` → ダイアログが開く。**開く速さは変わらない**
2. `Tree` 見出しのチェックを押す → **待たされずに**全行が一瞬で外れる（今回の主目的）
3. もう一度押す → 一瞬で全部戻る
4. 押した直後に**マウスを動かす／スクロールする** → 引っかからない（固まっていない）
5. 下部の件数ラベルが `Source: 20/20   Tree: 0/1234` のように**正しく**変わる
6. `Source` 見出しを押す → **Source の行だけ**変わる。**Tree の行は変わらない**
7. `Tree` の行を 1 つだけ外す → 見出しが **■（一部選択）**になり、件数が 1 減る
8. ■ の状態で見出しを押す → **☑（全選択）**になる。☐ を経由しない
9. 全解除の状態で見出しを押す → ☑ になる
10. スプリッタの境界をドラッグ → 従来どおり上下の配分が変わる
11. 見出しだけ残るところまで畳んでから、**畳んだ見出しのチェックを押す** → 正常に効く
12. `Tree` しか無いプロジェクト／`Source` しか無いプロジェクトでも同じ
13. **一覧を一番下までスクロールしてから**見出しを押す → スクロール位置が飛ばない
14. `OK` → 選んだソース・個体だけが出力される。**出力結果は従来と同じ**
15. `Cancel` → 何も出力されない
16. ダイアログを閉じて開き直す → 分割位置はセッション内で覚えたまま（従来どおり）
17. `隣接ソース・個体もロード...`（`ui/adjacent_load_dialog.py`）は**何も変わっていない**

---

## 10. 将来の余地（今回はやらない）

- **個別行のトグルを `O(1)` にする。** いまは 1 行変えるたびに全行を 2 往復している
  （20000 行で 15.8ms）。チェック済み件数をモデルから差分で追えば消せるが、
  「状態の置き場所はモデルの `CheckStateRole` ただ 1 つ」という
  `docs/export_select_header_plan_v02.md` の決定と正面からぶつかるので、
  **体感できる遅さが出てから**にする
- **`counts()` が `checked_ids()` の一覧を作らずに数えられるようにする**（1 パス）
- **`_GroupPane` のウィジェットごとテストする仕組み**（`QT_QPA_PLATFORM=offscreen` で
  `QApplication` を 1 つだけ立てる `pytest` フィクスチャ）。今回は
  `QApplication` 不要の範囲で回帰を固定できたので入れないが、
  ペインの挙動そのもの（■ から押すと ☑、片方にしか効かない）を自動で押さえたくなったら要る
- **`ui/adjacent_load_dialog.py` を `_GroupPane` に乗り換える**
  （`docs/adjacent_select_header_plan.md` / 同 v02 §10）。
  そのとき、この §5.1 のコードをそのまま引き継ぐこと
- **一覧の絞り込み**（`QSortFilterProxyModel`）。§4.3 / §6 のとおり、
  `dataChanged` を残しておくのはこのため

---

## 11. 実装プロンプト

> 作業ツリーで、`docs/export_select_all_speed_plan.md` に沿って、
> LAS 出力ダイアログの見出し一括チェックが `O(n²)` になっている不具合を直してください。
> `core/`、永続層（`project.json` / `revs/` / `data/`）、`TreeStore`、`main.py`、
> `ui/export_dialog.py`、`ui/adjacent_load_dialog.py`、`ui/loaded_tree.py`、
> `ui/project_tree.py` には触らないこと。見た目・操作・戻り値は 1 つも変えないこと。
>
> 1. `ui/select_pane.py` の `_GroupPane._on_header_clicked` を §5.1 のコードに差し替える。
>    変更の実体は、`self._syncing = True` の直後に `try:` を開き、
>    `finally: self._syncing = False` を **`model.dataChanged.emit(...)` の後ろ**に置くこと。
>    `model.blockSignals` の `try/finally` は**ループだけ**を囲む内側の `try` として残す。
>    `target` の計算と最後の `self._sync_header()` は変えない。
>    docstring に §2.3（`QStandardItemModel` は範囲 `dataChanged` を行数ぶんの
>    `itemChanged` に展開し直す）と §3.2（`blockSignals` と `_syncing` は
>    止めたい時間の長さが違う）と §4.2（どちらも `finally` で必ず戻す理由）を残すこと。
>    **`dataChanged.emit` を消さないこと**（§4.3・§6）。
>    `_on_item_changed` / `_sync_header` / `counts` / `checked_ids` は 1 行も変えない。
> 2. `tests/test_export_group_check.py` の末尾に §8 の 2 件
>    （`test_block_signals_silences_the_bulk_loop` /
>    `test_range_data_changed_reemits_item_changed_per_row`）とヘルパー
>    `_checkable_model` を足し、先頭に
>    `from PyQt5.QtGui import QStandardItem, QStandardItemModel` を足す。
>    **`QApplication` は立てないこと**（既存テストの流儀）。
>    `.venv/Scripts/python.exe -m pytest tests/ -q` が全部通ること。既存テストは変更しない。
> 3. docstring と文書（§5.3）：
>    - `ui/select_pane.py` のモジュール docstring の `_on_header_clicked` の説明に 1 行足す
>    - `docs/export_select_header_plan_v02.md` の §4.5 のコード片を §5.1 に差し替え、
>      §4.5 と §1 の「一括チェックの emit」の行に注記を足す。**それ以外は書き替えない**
>    - `CLAUDE.md` の `select_pane.py` の段落に §5.3 の 1 文を足す。
>      `export_dialog.py` の段落は変えない
> 4. 変更したファイルの一覧と、§9 の手動確認のうち**コードだけでは確かめられない項目の番号**
>    を最後に挙げてください。**コミットはしないこと**（人間が行う）。
