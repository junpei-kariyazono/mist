# Identify でピックした行を自動スクロールで上端に出す

> 本計画の`_scroll_row_to_top`（`QScrollArea`の垂直スクロールバー操作）は、
> `docs/loaded_panel_treeview_plan.md`で`QTreeView`の`scrollTo(index,
> QTreeView.PositionAtTop)`1行に置き換わった。以下は経緯の記録として残す。

3D ビューで `Identify Point`（所属確認）を使って点をピックしたとき、
**ロード済みパネルの該当行がスクロール領域の一番上に来る**ようにするための計画。

いまも `RightPanel.set_highlight()` で行の背景が緑（`#2d3d2d`）になるが、
リストが長いと**その行が画面外にあることに気付けない**。ハイライトと同時に
スクロールも合わせる。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **触るのは `ui/right_panel.py` の 1 ファイルだけ。** `main.py` は 1 行も変えない。
  永続層（`project.json` / `revs/` / `data/`）にも `TreeStore` にも `ui/scene.py` にも触らない
- **行を作り直さない。** `QScrollArea` の垂直スクロールバーの値を変えるだけで、
  行ウィジェット・色見本・クロージャ・ハイライトの仕組みはそのまま
- **プロジェクトパネルは今回対象外**（§1、§5）

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 対象パネル | **ロード済みパネルのみ**。Identify 由来のハイライトが付くのはここだけなので、スクロールもここに揃える（プロジェクトパネルは §5・§9） |
| 対象セクション | **ヒットした側だけ**。source が当たったら Source セクションだけ、tree なら Tree セクションだけ。もう一方のスクロール位置は触らない |
| 契機 | **`RightPanel.set_highlight()` の中**。呼び出し元は `main.py` の 3 箇所しかなく（§2.1）、実際に対象 id が入るのは `_on_identify_pick` だけなので、ここに入れれば Identify 専用になる |
| スクロール量 | **常に一番上**。既に見えている行でも上端まで送る。末尾付近の行はスクロールバーが下端で止まるので上端までは来ない（§6） |
| 実装手段 | `scroll.verticalScrollBar().setValue(row.y() - 上マージン)`。`ensureWidgetVisible()` は使わない（§5） |
| ハイライト解除時（Esc・プロジェクトを開き直し） | **スクロールしない**。`set_highlight(None, None)` では両方が `None` なので、そのまま何もせず抜ける（§3.4） |
| ロード済みパネルの名前クリック | **変更なし**。`_on_*_name_clicked` は `_refresh_row_styles()` を直接呼んでいて `set_highlight` を通らない。クリックした行は既に見えているのでスクロールも要らない |
| 「ロード済み」グループが折り畳まれている場合 | **スクロール位置だけ更新して終わり**。自動では展開しない。展開したときに該当行が上端に出る（折り畳んだまま行が増減していた場合だけずれる、§3.3・§6） |
| アニメーション | なし。瞬間移動（§5） |
| 水平スクロール | 触らない |
| 新規ファイル | なし。`core/` にも `tests/` にも追加しない（§7） |
| 新規 import | なし（`QScrollArea` は既に import 済み、`row.y()` は `QWidget` のメソッド） |

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 `set_highlight` の呼び出し元は 3 箇所だけ

| `main.py` | 文脈 | 渡す値 |
|---|---|---|
| 306 行目付近 | プロジェクトを開き直したときの状態リセット | `(None, None)` |
| 1368 行目付近 | **`_on_identify_pick`：ピック成功** | `(sid, None)` または `(None, tid)` |
| 1405 行目付近 | `keyPressEvent` の Esc（`_identify_active` のとき） | `(None, None)` |

つまり **`set_highlight` は実質 Identify 専用の入口**で、id が入るのは 1 箇所だけ。
`main.py` に手を入れずに済むのはこのため。

### 2.2 `QScrollArea` がローカル変数になっている

`_make_loaded_source_section`（594 行目付近）と `_make_loaded_tree_section`（629 行目付近）：

```python
scroll = QScrollArea()                    # ← ローカル変数。あとから触れない
scroll.setWidgetResizable(True)
scroll.setFrameShape(QFrame.NoFrame)
self._loaded_source_container = QWidget()
self._loaded_source_layout = QVBoxLayout(self._loaded_source_container)
self._loaded_source_layout.setSpacing(2)
self._loaded_source_layout.setContentsMargins(2, 2, 2, 2)
scroll.setWidget(self._loaded_source_container)
v.addWidget(scroll)
return container
```

コンテナとレイアウトは `self.` に持っているが、**`QScrollArea` 自身は持っていない**。
スクロールバーを動かすには `self._loaded_source_scroll` / `self._loaded_tree_scroll` に
持つ必要がある（§4.1）。これは `docs/advance_search_plan.md` §2.1 で `tabs` を
`self._tabs` にしたのと同じ話。

### 2.3 行はコンテナの直接の子

`update_loaded_sources` / `update_loaded_trees` は

```python
self._loaded_source_rows[source_id] = row
self._loaded_source_layout.addWidget(row)
```

としている。`addWidget` で行の親は `_loaded_source_container`（＝ `scroll.widget()`）になる。
**したがって `row.y()` はそのままコンテナ内の縦オフセット**で、垂直スクロールバーの値と
同じ座標系にある。id → 行ウィジェットの辞書（`_loaded_source_rows` /
`_loaded_tree_rows`）も既にあるので、新しく持ち物を増やす必要はない。

### 2.4 ハイライトは排他

`set_highlight(source_id, tree_id)` は source / tree のどちらか一方だけが非 `None`
（`_on_identify_pick` が片方を必ず `None` にしている）。両方を素直に処理すれば、
「当たった側だけスクロールする」が分岐なしで書ける（§4.3）。

---

## 3. 危ないところ（実装前に押さえる）

### 3.1 `ensureWidgetVisible()` では「上に来る」にならない

`QScrollArea.ensureWidgetVisible(child)` は**見える位置まで最小限**動かす関数で、
既にビューポート内にある行では 1px も動かない。ユーザーの要求は「当該セルが上に来る」
なので使えない。`ensureVisible(x, y, xmargin, ymargin)` に大きな `ymargin` を渡す案も、
上下に対称の余白を取るだけで上端に寄る保証がない。**スクロールバーの値を直接置く**。

### 3.2 `row.y()` はレイアウトが走ったあとでないと 0 のまま

`addWidget` した直後の行は、Qt のイベントループがレイアウトを流すまで `y()` が 0 である。
今回の契機（Identify のピック）は**パネルを作り直したあとの別イベント**なので、
`row.y()` は確定済みで問題ない。

ただし将来「ロードが終わったら新しい行へスクロールする」を足す場合は、
`update_loaded_*` の末尾から直接呼んでも全部 0 になる。そのときは
`QTimer.singleShot(0, ...)` で 1 巡遅らせる必要がある（§9）。
**今回は入れない。**

### 3.3 折り畳み中のジオメトリは「前回レイアウトしたときのもの」

`_set_group_expanded` は `body.setVisible(False)` で本体ごと隠す。

PyQt5 で実測したところ、**一度レイアウトが走ったあとなら隠しても
`verticalScrollBar()` の range は保持され、`setValue()` はそのまま効く**（隠している間に
設定した値が、展開後にそのまま反映される）。折り畳んだ状態で Identify しても、
展開すると該当行が上端に出る。

ただし**折り畳んだまま行が増減した場合**（右クリックからロード／アンロードした、
「すべてアンロード」した）は、隠れている間 Qt がレイアウトを流さないので `row.y()` が
古い値のままになり、位置がずれる。落ちることはないので対策は入れず、仕様として
受け入れる（§6）。展開してからもう一度 Identify すれば正しい位置に戻る。

### 3.4 `None` のときにスクロールしない

Esc でハイライトを消したとき（`set_highlight(None, None)`）に先頭へ飛ぶと、
「消しただけなのにリストが勝手に動いた」ことになる。ヘルパーの先頭で
`if obj_id is None: return` する。プロジェクトを開き直したときの
`set_highlight(None, None)` も同じ経路で何もしない。

### 3.5 行が辞書に無い場合

Identify はロード済みプールの点しか拾わないので、当たった id の行は必ずある。
それでも `rows.get(obj_id)` が `None` を返しうる書き方にしておき、その場合は
何もせず抜ける（アンロードとピックが競合しても落ちない）。

### 3.6 上マージンを引かないと先頭行が 2px ずれる

レイアウトの `setContentsMargins(2, 2, 2, 2)` があるので、先頭行の `row.y()` は 2 になる。
`setValue(2)` でも見た目はほぼ同じだが、「一番上の行を選んだのにスクロールバーが
一番上に無い」という状態になる。`scroll.widget().layout().contentsMargins().top()` を
引いて、先頭行では値が 0（＝スクロールバーが最上部）になるようにする。

---

## 4. 実装（`ui/right_panel.py` のみ）

### 4.1 `QScrollArea` を `self` に持つ

`_make_loaded_source_section` の `v.addWidget(scroll)` の直後に 1 行足す：

```python
        v.addWidget(scroll)
        self._loaded_source_scroll = scroll   # Identifyで行を上端へ送るのに使う（§2.2）
        return container
```

`_make_loaded_tree_section` にも同じ形で：

```python
        v.addWidget(scroll)
        self._loaded_tree_scroll = scroll     # Identifyで行を上端へ送るのに使う（§2.2）
        return container
```

**プロジェクトパネル側（`_make_project_source_section` / `_make_project_tree_section`）の
`scroll` はローカル変数のまま。** 今回は使わない（§5）。

### 4.2 `_scroll_row_to_top`（新規メソッド）

`_apply_row_highlight` の隣（クラス末尾）に置く：

```python
    def _scroll_row_to_top(self, scroll: QScrollArea, rows: dict[int, QWidget],
                           obj_id: int | None) -> None:
        """`rows[obj_id]` の行が `scroll` のビューポート上端に来るまでスクロールする
        （docs/identify_scroll_plan.md §4.2）。

        行は `scroll.widget()`（＝コンテナ）の直接の子なので、`row.y()` がそのまま
        コンテナ内の縦オフセットになり、垂直スクロールバーの値と同じ座標系にある（§2.3）。
        レイアウトの上マージンを引いて、先頭行ではスクロールバーが最上部に来るようにする（§3.6）。

        `ensureWidgetVisible()` を使わないのは、あれが「見える位置まで最小限」動かす関数で、
        既に見えている行では動かないため（§3.1）。

        `obj_id` が None（Escでのハイライト解除）や、行が無いときは何もしない（§3.4・§3.5）。
        末尾付近の行は QScrollBar が値を下端で丸めるので上端までは来ない（§6）。
        """
        if obj_id is None:
            return
        row = rows.get(obj_id)
        if row is None:
            return
        top_margin = scroll.widget().layout().contentsMargins().top()
        scroll.verticalScrollBar().setValue(row.y() - top_margin)
```

### 4.3 `set_highlight` から呼ぶ

```python
    def set_highlight(self, source_id: int | None, tree_id: int | None):
        """外部（Identify）からハイライト対象を設定し、ロード済みパネルの行背景を同期して
        該当行を上端までスクロールする。

        source/tree は排他（同時に1つだけ）。名前クリックのトグル判定と整合させるため
        内部の _highlighted_source_id/_tree_id も更新する。

        スクロールはヒットした側のセクションだけに効く（もう一方は obj_id が None に
        なるので `_scroll_row_to_top` が即座に抜ける、docs/identify_scroll_plan.md §2.4）。
        両方 None（Escでの解除・プロジェクトを開き直し）のときは何も動かない（§3.4）。
        """
        self._highlighted_source_id = source_id
        self._highlighted_tree_id = tree_id
        self._refresh_row_styles()
        self._scroll_row_to_top(self._loaded_source_scroll,
                                 self._loaded_source_rows, source_id)
        self._scroll_row_to_top(self._loaded_tree_scroll,
                                 self._loaded_tree_rows, tree_id)
```

`_refresh_row_styles` は**変えない**。ロード済みパネルの名前クリック
（`_on_source_name_clicked` / `_on_tree_name_clicked`）はそちらを直接呼んでいるので、
クリックではスクロールしない（§1）。

### 4.4 docstring と `CLAUDE.md`

- `ui/right_panel.py` のモジュール docstring：
  - `関数一覧` の `[公開API]` の `RightPanel.set_highlight` の行を
    「外部（Identify）からハイライト対象を設定し、行背景の同期と該当行の上端スクロール」に直す
  - `[内部処理：UI構築（RightPanel内部）]` の末尾に
    `RightPanel._scroll_row_to_top ：　指定した行がスクロール領域の上端に来るまでスクロール
    （Identify用、docs/identify_scroll_plan.md）` を足す
- `CLAUDE.md`：
  - 「所属確認 (Identify)」節の `RightPanel.set_highlight` に触れている箇所に、
    「ハイライトした行はロード済みパネルのスクロール領域の上端へ送られる
    （ヒットした側のセクションのみ。折り畳み中は効かないことがある）」を 1 文追記
  - 「right_panel.py」の「ロード済み」グループの説明に、
    `_loaded_source_scroll` / `_loaded_tree_scroll` を保持するようになったことと
    `_scroll_row_to_top` の役割を 1 行追記
- `docs/identify_scroll_plan.md`（この文書）を新規で置く

---

## 5. 却下した案

| 案 | 却下の理由 |
|---|---|
| `QScrollArea.ensureWidgetVisible(row)` | 「見える位置まで最小限」動かす関数で、既に見えている行では動かない。「上に来る」にならない（§3.1） |
| `ensureVisible(0, row.y(), 0, 大きな ymargin)` | 上下対称に余白を取るだけで、上端に寄る保証がない。結局スクロールバーの値を読み直して補正することになる |
| `row.mapTo(scroll.widget(), QPoint(0, 0)).y()` | 行はコンテナの直接の子なので `row.y()` で足りる（§2.3）。`QPoint` の import が増えるだけ |
| `QPropertyAnimation` でスムーススクロール | 見た目のためだけにアニメーションの寿命管理（連続ピックで前のアニメーションを止める処理）が要る。Identify は 1 回ずつの操作なので瞬間移動で困らない |
| `main.py` の `_on_identify_pick` から `right_panel.scroll_to_highlight()` を別途呼ぶ | 公開 API が 2 本になり、片方を呼び忘れる形が生まれる。`set_highlight` は既に「Identify からの入口」なので、そこに含めるのが素直（§2.1） |
| プロジェクトパネルも同時にスクロールする | プロジェクトパネルには Identify 由来のハイライトが無い。スクロールだけ動いても「どの行のことか」が見た目で分からない。やるならハイライト表示の設計から決める（§9） |
| 折り畳まれていたら自動で展開する | ユーザーが意図して畳んだレイアウトを、ピックのたびに勝手に開くことになる。`_set_group_expanded` は QSplitter の配分復元も伴うので副作用が大きい |
| `update_loaded_sources` / `update_loaded_trees` の末尾でもスクロールする | ロード直後は `row.y()` が未確定で `QTimer.singleShot(0, ...)` が要る（§3.2）。今回の契機ではないので入れない（§9） |
| 行を中央に置く（`value = row.y() - viewport高さ/2`） | 要求は「上に来る」。中央寄せは上下の文脈が見える利点があるが、まずは要求どおりにする（§9） |

---

## 6. 意図的な妥協

- **末尾付近の行は上端まで来ない。** スクロールバーの `maximum` で止まるため、
  リストの最後の行を Identify すると「一番下まで送られて、その行は下の方に緑で光る」状態になる。
  ハイライトで判別はできるので許容する
- **アニメーションは無い。** 一瞬で飛ぶ
- **折り畳んだまま行が増減すると位置がずれる**（§3.3）。落ちはしない
- **ハイライトを消したときスクロール位置は戻らない。** Esc は「緑を消す」だけ
- **水平スクロールは触らない。** 名前が長くて右に切れている場合でも、横位置はそのまま
  （`_stretch_name_label` がツールチップにフル名を出すので読める）
- **プロジェクトパネルは動かない。** 同じ個体の行がプロジェクト側の一覧にもあるが、そちらは従来どおり

---

## 7. テスト

**`tests/` には 1 件も追加・変更しない。**

今回足すロジックは「`row.y()` を読んで `setValue()` する」の 2 行で、`core/` に切り出せる
純関数が無い。テストを書いても検証対象が Qt のレイアウト計算になり、
`tests/test_format_utils.py` や `tests/test_text_match.py` のような
「GUI 非依存の純関数を呼ぶ」形にならない（このリポジトリの `tests/` は
`core/` と `ui/camera_fit.py` の純粋な計算だけを見ている）。

確認は §8 の手動確認で行う。既存テストが従来どおり全部通ることだけ見る：

```
.venv/Scripts/python.exe -m pytest tests/ -q
```

---

## 8. 手動確認

1. 個体を十分な数（Tree セクションにスクロールバーが出るくらい）ロードする
2. **リストの上の方**に出ている個体を 3D ビューで Identify する
   → 行が緑になり、**その行がリストの一番上に来る**
3. **スクロールしないと見えない位置**の個体を Identify する
   → スクロールして、その行が上端に出る
4. **リストの最終行付近**の個体を Identify する
   → 行は緑になるが、スクロールは下端で止まる（上端までは来ない、§6）。落ちない
5. **ソース**を Identify する → Source セクションだけがスクロールし、
   **Tree セクションのスクロール位置は動かない**
6. 続けて**個体**を Identify する → 今度は Tree セクションだけが動き、
   Source セクションのスクロール位置は 5 のまま
7. **Esc** でハイライトを消す → 緑が消えるだけで、**スクロール位置は動かない**（§3.4）
8. ロード済みパネルの**名前を直接クリック**する → 従来どおりハイライトが付くだけで、
   スクロールしない（§1）
9. 「ロード済み」グループを**折り畳んだ状態**で Identify し、そのあと展開する
   → 落ちない。該当行が上端に出ていれば期待どおり（§3.3）。
   折り畳んだままロード／アンロードを挟んだ場合はずれてよい（§6）
10. ロード済みが**1 件だけ**の状態で Identify する → スクロールバーが無く、何も動かない。落ちない
11. Splitter で Tree セクションの高さを**極端に狭く**して Identify する → 落ちない
12. Identify のあとに「**すべてアンロード**」を押す → 落ちない
13. Identify のあとに**別のプロジェクトを開く** → `set_highlight(None, None)` が通り、落ちない
14. Identify のあとに該当個体を**右クリックからアンロード**する → 落ちない

---

## 9. 将来の余地（今回はやらない）

- **プロジェクトパネル側の追従。** ハイライト表示をプロジェクトパネルにも持たせたうえで、
  同じ個体の行を上端へ送る。行の背景色は右クリック選択（`_highlighted_project_*_id`）に
  既に使われているので、色の使い分けから決める必要がある
- **ロード完了直後に新しい行へスクロール。** `QTimer.singleShot(0, ...)` で
  レイアウトを 1 巡待つ形になる（§3.2）
- **「上端」ではなく「中央」に置くオプション。** `value = row.y() - viewport.height() // 2`
- **スムーススクロール**（`QPropertyAnimation`、連続ピック時の中断処理つき）
- **3D ビュー側のカメラも該当個体へ寄せる**（`ui/camera_fit.py` の `zoom_to_fit` を
  個体の bbox に対して呼ぶ）。これは「スクロール」とは別の要求なので単独で決める

---

## 10. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/identify_scroll_plan.md` に沿って、
> **Identify でピックした行がロード済みパネルのスクロール領域の上端に来る**ようにしてください。
>
> **触るのは `ui/right_panel.py` の 1 ファイルだけです。** `main.py` は 1 行も変えないでください
> （`RightPanel.set_highlight` の呼び出し元 3 箇所のうち、id が入るのは `_on_identify_pick`
> だけなので、`set_highlight` の中に入れれば Identify 専用になります。§2.1）。
> `ui/scene.py`・`core/`・永続層（`project.json` / `revs/` / `data/`）・`TreeStore` には触らないこと。
> 行は作り直さず、`QScrollArea` の垂直スクロールバーの値を変えるだけにすること。
>
> 1. `_make_loaded_source_section` と `_make_loaded_tree_section` の末尾で、
>    ローカル変数の `scroll` を `self._loaded_source_scroll` / `self._loaded_tree_scroll` に
>    保持する（`v.addWidget(scroll)` の直後に 1 行。§4.1）。
>    **プロジェクトパネル側の `_make_project_source_section` / `_make_project_tree_section` の
>    `scroll` はローカル変数のまま**にすること（今回は使わない）。
> 2. `_apply_row_highlight` の隣に `_scroll_row_to_top(self, scroll, rows, obj_id)` を
>    §4.2 のコードのまま足す。
>    - `obj_id` が `None` のとき、および `rows.get(obj_id)` が `None` のときは何もせず抜ける
>    - `row.y()` から `scroll.widget().layout().contentsMargins().top()` を引いた値を
>      `scroll.verticalScrollBar().setValue()` に渡す
>    - **`ensureWidgetVisible()` は使わないこと**（既に見えている行では動かず、
>      「上端に来る」にならないため。§3.1 を docstring のコメントとして残す）
>    - `row.y()` がそのままスクロールバーの座標系になる理由（行がコンテナの直接の子である、§2.3）と、
>      上マージンを引く理由（§3.6）も docstring に残す
> 3. `set_highlight` の末尾（`self._refresh_row_styles()` の後）で `_scroll_row_to_top` を
>    2 回呼ぶ。source 側と tree 側の両方を素直に呼べば、ハイライトが排他なので
>    当たった側だけが動く（§2.4・§4.3）。docstring も §4.3 の文面に差し替える。
>    **`_refresh_row_styles` は変更しないこと**（ロード済みパネルの名前クリックは
>    そちらを直接呼んでおり、クリックではスクロールさせないため。§1）
> 4. 新しい import は不要です（`QScrollArea` は既に import 済み）。`QTimer` や `QPoint` を
>    足さないこと。
> 5. docstring と文書（§4.4）：
>    - `ui/right_panel.py` のモジュール docstring の `関数一覧` で、
>      `RightPanel.set_highlight` の説明行を上端スクロールを含む文言に直し、
>      `[内部処理：UI構築（RightPanel内部）]` の末尾に `RightPanel._scroll_row_to_top` を足す
>    - `CLAUDE.md` の「所属確認 (Identify)」節の `RightPanel.set_highlight` に触れている箇所に
>      スクロールの 1 文を、「right_panel.py」の「ロード済み」グループの説明に
>      `_loaded_source_scroll` / `_loaded_tree_scroll` と `_scroll_row_to_top` の 1 行を追記する
> 6. `tests/` は 1 件も追加・変更しないこと（切り出せる純関数が無いため。§7）。
>    `.venv/Scripts/python.exe -m pytest tests/ -q` が従来どおり全部通ることを確認してください。
> 7. 最後に、変更したファイルの一覧と、§8 の手動確認のうち**コードだけでは確かめられない項目の
>    番号**を挙げてください。**コミットはしないこと**（人間が行う）。

---

## 11. 追記：ロード済みパネルのフォルダ化に伴う書き換え（20260914）

`docs/loaded_panel_folder_plan.md` でロード済みパネルを「共通ヘッダー1本＋Source/Treeの
2フォルダ」構造に組み替えたことで、本書 §2.3・§3.2・§4.2 の前提が崩れ、
`_scroll_row_to_top` を書き換えた。詳細は同書 §3.1・§3.2・§4.8 にあるが、
本書の記述と矛盾しないよう要点をここに残す。

### §2.3「行は`scroll.widget()`の直接の子」が崩れた

以前は Source/Tree それぞれが専用の `QScrollArea` を持ち、行はそのコンテナの
直接の子だったため `row.y()` がそのままスクロールバーの座標系になっていた。
フォルダ化後は Source/Tree が**1つの`QScrollArea`**を共有し、行は
「スクロール領域のコンテナ → フォルダの入れ物ウィジェット → 行」という**孫**の
位置関係になったため、`row.y()`（＝フォルダの入れ物の中でのオフセット）はもう
使えない。`row.mapTo(scroll.widget(), QPoint(0, 0)).y()` に置き換えた
（`docs/loaded_panel_folder_plan.md §3.1`で実測: 置き換え前は Source側で28px、
Tree側で514pxずれていた）。

### §3.3「折り畳み中もrangeは保持される」に例外が増えた

本書 §3.3 の「一度レイアウトが走ったあとなら隠しても range は保持される」自体は
変わらないが、フォルダ化により**畳んだフォルダをIdentifyの直前に開く**という
新しい経路が増えた（§5.2、以前は自動展開せず何もしなかった）。展開した直後は
`QScrollArea`のスクロールバーのrangeがまだ古い値のままで、`setValue()`が
古い`maximum`にクランプされ、**その後rangeが広がっても値は戻らない**
（`docs/loaded_panel_folder_plan.md §3.2`で実測）。そのため展開直後は
`scroll.widget().adjustSize()`でレイアウトを同期的に確定させてから
スクロールバーの値を設定する。

### 新しいシグネチャ

`_scroll_row_to_top(self, rows, obj_id, folder, items)` — `scroll`引数は無くなり
（`self._loaded_scroll`1本に統合）、代わりに畳んでいれば自動展開するための
`folder`/`items`を受け取る。呼び出し元の`set_highlight`は変更なし
（ヒットした側だけが動く、両方Noneなら何もしない、という本書の性質はそのまま）。
