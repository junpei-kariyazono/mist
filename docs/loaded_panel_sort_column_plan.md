# ロード済みパネル：ソートの矢印を Name / 値の 2 列に固定する

ロード済みパネルのヘッダーの **eye（全表示トグル）を押して全非表示にすると、eye 列に
ソートの矢印（▲）が出てくる**。列ヘッダーのソートは、この表では **Name 列と値（点群情報）列の
2 つだけ**でよく、lock / eye / 色見本の 3 列には矢印が出てはいけない。

原因はこちらのコードではなく **Qt の既定の作り**にある。`QHeaderView` は
`sectionsClickable` と `sortIndicatorShown` の両方が立っていると、
**クリックされたセクションへソートインジケータを自分で移してから** `sectionClicked` を出す
（Qt5 `QHeaderViewPrivate::flipSortIndicator`）。`_on_header_clicked` は eye 列を
「全表示トグル」として処理して `return` するだけで、**移されてしまった矢印を戻していない**。

矢印が eye 列に居座ったままでも、eye が点灯（`#eee`）なら白いアイコンに埋もれて目立たない。
**全非表示にして eye アイコンが `#444` に落ちた瞬間に、灰色（`#9a9a9a`）の矢印だけが浮き上がる** ――
これがユーザーの見ている症状である（§2.2 に実測）。

- 対象: `ui/loaded_tree.py` のみ（+ `CLAUDE.md` の 1 文）
- **`main.py` / `ui/right_panel.py` / `core/**` は 1 行も変えない。** シグナルも増減しない
- 並べ替えそのもの（`_sort_field` / `_sort_ascending` / `sorted_ids`）のロジックは**変えない**
- ヘッダー eye の「全表示トグル」の挙動（`docs/loaded_all_eye_refresh_plan.md`）も**変えない**
- プロジェクトパネル（`ui/project_tree.py`）は**触らない**。2 列ともソート対象なので同じ問題が起きない

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| ソートできる列 | **`COL_NAME` と `COL_METRIC` の 2 列だけ**。定数 `_SORTABLE_COLS` として明示する |
| 矢印を出さない列 | `COL_LOCK` / `COL_EYE` / `COL_SWATCH`（＝既存の `_TOGGLE_COLS`） |
| 直し方 | **`_on_header_clicked` の冒頭で、ソート対象外の列なら矢印を正しい位置へ置き直す**（§3.3） |
| 置き直す処理 | `_apply_sort_indicator()` を新設。`refresh()` の末尾にある同じ 3 行もこれに寄せる（§3.2） |
| `setSortIndicatorShown` | **True のまま**。Name / 値の矢印は今までどおり Qt に描かせる |
| `setSectionsClickable` | **True のまま**。eye 列のクリックは「全表示トグル」として要る |
| ヘッダーの押下ハイライト | 触らない（eye 列は実際にボタンなので、押した手応えはあってよい） |
| 自動テスト | **追加しない**。この repo のテストは `core/` 専用で `QApplication` を立てない（§5） |

### 1.1 「クリックを殺す」のではなく「矢印を戻す」を選んだ理由

矢印が動くのは `QHeaderView` の内部（`flipSortIndicator`）なので、止めるには
**マウスイベントを横取りするしかない**。しかし `flipSortIndicator` は
`mouseReleaseEvent` の中で `sectionClicked` と**必ず対になって**呼ばれる（§2.3 で実測）。
つまり `sectionClicked` を受け取った時点で「矢印が動いた直後」であることが確定していて、
そこで置き直せば 1 フレームの中で辻褄が合う ―― **描画は 1 回**なのでチラつかない。

`QHeaderView` を継承して `setSortIndicator` を上書きする案は**動かない**。
C++ 側で仮想関数ではないため、`flipSortIndicator` からの内部呼び出しは
Python 側の上書きを素通りする（§2.4 で実測済み）。

### 1.2 lock / 色見本の列も一緒に直す

ユーザーの指摘は eye 列だが、`_on_header_clicked` は `COL_LOCK` / `COL_SWATCH` を
`else: return` で落としているだけなので、**この 2 列をクリックしても矢印は同じように移る**
（§2.1 の実測）。ヘッダーが無地なので気づきにくいだけで同じバグである。
`_SORTABLE_COLS` に入っていない列すべてを対象にする。

---

## 2. 実測（Linux / offscreen / PyQt5 5.15.11 / Qt 5.15.14 / Fusion）

現行と同じヘッダー設定（5 列、`setMinimumSectionSize(20)`、lock/eye/色見本が Fixed、
`sectionsClickable=True`、`sortIndicatorShown=True`、初期インジケータは `COL_NAME`）で確認した。

### 2.1 クリックしたセクションへ矢印が移る

| クリックした列 | クリック後の `sortIndicatorSection()` |
|---|---|
| 1（eye） | **1** |
| 0（lock） | **0** |
| 2（色見本） | **2** |
| 4（値） | 4 |

`sectionClicked` スロットの**中**で読んでも既に移動済み（`(col, indicatorSection)` が
`(1, 1)` / `(0, 0)` / `(2, 2)`）。つまり**スロットは「移動後」に呼ばれる**ので、
そこで戻せばよい。

### 2.2 矢印は eye アイコンに重なって描かれる

22px 幅の eye 列（ヘッダー高 30px）を、インジケータが Name 列にある場合と eye 列にある場合で
描き比べ、**差分のあったピクセル**を数えた。

```
差分ピクセル数: 25
x 範囲（列内）: 6〜14 px      ← 22px 幅のほぼ中央
y 範囲        : 11〜15 px     ← 14px アイコンの下半分に重なる
色            : #333333 → #9a9a9a（Fusion のソート矢印）
```

アイコン本体の描画位置は**動かない**（列幅が Fixed なので押し出されない）。
**アイコンの上に灰色の三角が重なる**のが実際の見え方で、eye ON（`#eee`）なら白に埋もれ、
eye OFF（`#444`）なら三角だけがはっきり見える ―― 報告の症状と一致する。

### 2.3 押したまま別の列で離した場合は動かない

eye 列で押して Name 列までドラッグして離す → `sortIndicatorSection()` は `COL_NAME` のまま、
`sectionClicked` も飛ばない。**矢印の移動と `sectionClicked` は必ず対**なので、
スロットでの置き直しだけで漏れなく塞げる（別途 `mouseReleaseEvent` を見る必要がない）。

### 2.4 `setSortIndicator` の上書きは効かない

`QHeaderView` を継承して `setSortIndicator` を Python で上書きし、
ソート対象外なら `return` する実装を入れて eye 列をクリック → **矢印は eye 列へ移った**。
Python 側の上書きは一度も呼ばれない（＝ C++ 内部からの非仮想呼び出し）。この案は採れない。

---

## 3. 実装

### 3.1 定数（`ui/loaded_tree.py` 先頭、`_TOGGLE_COLS` の隣）

```python
_TOGGLE_COLS = (COL_LOCK, COL_EYE, COL_SWATCH)
_SORTABLE_COLS = (COL_NAME, COL_METRIC)   # 並べ替えできる列＝ソート矢印を出してよい列
```

### 3.2 `_apply_sort_indicator()` を新設

`refresh()` の中の下記 3 行（`self._restore_selection(sel)` の直前）を、そのままメソッドに切り出す。

```python
            self.header().setSortIndicator(
                COL_NAME if self._sort_field == "name" else COL_METRIC,
                Qt.AscendingOrder if self._sort_ascending else Qt.DescendingOrder)
```

↓

```python
            self._apply_sort_indicator()
```

新しいメソッド（`_update_header_eye_icon` の隣あたり、内部処理の並びに置く）:

```python
    def _apply_sort_indicator(self):
        """ソートの矢印を`_sort_field`/`_sort_ascending`どおりの列へ置き直す。

        `QHeaderView`は**クリックされたセクションへ矢印を自分で移してから**
        `sectionClicked`を出す（Qt5 `QHeaderViewPrivate::flipSortIndicator`）。
        lock/eye/色見本の3列は並べ替えの対象ではないので、`_on_header_clicked`の
        冒頭でこれを呼んで戻す（docs/loaded_panel_sort_column_plan.md §1.1）。
        `setSortIndicator`はC++側で仮想関数ではなく、継承して上書きしても
        この内部呼び出しは捕まえられない（同 §2.4）。"""
        self.header().setSortIndicator(
            COL_NAME if self._sort_field == "name" else COL_METRIC,
            Qt.AscendingOrder if self._sort_ascending else Qt.DescendingOrder)
```

### 3.3 `_on_header_clicked` の冒頭に 2 行足す

```python
    def _on_header_clicked(self, col: int):
        """列1＝全表示トグル、列3/4＝ソートfield/向きの切り替え。

        ソート対象外の列（lock/eye/色見本）では、Qtがこのスロットを呼ぶ前に
        矢印をその列へ移してしまっているので、まず元の列へ戻す
        （docs/loaded_panel_sort_column_plan.md §1）。"""
        if col not in _SORTABLE_COLS:
            self._apply_sort_indicator()
        if col == COL_EYE:
            visible = not self._all_rows_visible()
            self.set_all_visible(visible)      # 先に自分の行を直す（行ごとのeyeと同じ順序）
            self.sig_all_visible.emit(visible)
            return
        if col == COL_NAME:
            field = "name"
        elif col == COL_METRIC:
            field = "metric"
        else:
            return
        if self._sort_field == field:
            self._sort_ascending = not self._sort_ascending
        else:
            self._sort_field = field
            self._sort_ascending = True
        self.refresh()
```

`COL_NAME` / `COL_METRIC` の側は**一切変えない**。Qt が先に立てた矢印を、
直後の `refresh()` が `_apply_sort_indicator()` で正しい向きに上書きする（現行どおり）。

### 3.4 ファイル先頭の関数一覧を更新

クラス一覧の `[内部処理]` に 1 行足し、`_on_header_clicked` の説明を直す。

```
LoadedTreeView._apply_sort_indicator：　ソートの矢印をName/値のうち`_sort_field`の列へ置き直す
                                      （Qtがクリックした列へ勝手に移すのを戻す）
LoadedTreeView._on_header_clicked  ：　列1＝全表示トグル、列3/4＝ソートfield/向きの切り替え。
                                      それ以外の列では矢印を元へ戻すだけ
```

---

## 4. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| `QHeaderView` を継承して `setSortIndicator` を上書きし、対象外の列を弾く | **効かない**。C++ で非仮想なので内部呼び出しが素通りする（§2.4 で実測） |
| `mousePressEvent` / `mouseReleaseEvent` を継承して対象外の列のクリックを飲み込み、`sectionClicked` を自前で `emit` する | 押下状態（`d->pressed`）が private なので、ホバー/押下の見た目とリサイズハンドルの判定を自前で再現する羽目になる。得るものは矢印 1 個 |
| `setSortIndicatorShown(False)` にして矢印を全部消し、Name / 値のヘッダー文字に「▲」を自前で足す | ソート中の列が分かる標準の見た目を捨てることになる。`docs/loaded_panel_treeview_plan.md` の「Qt の既定に寄せる」方針に反する |
| `setSectionsClickable(False)` にしてヘッダーのクリックを自前で拾う | eye 列の全表示トグルも Name/値のソートも全部自前になる。ホバーの見た目も失う |
| `sortIndicatorChanged` に繋いで、対象外の列に移ったら戻す | `sectionClicked` より前に飛ぶうえ、`_apply_sort_indicator()` 自身の `setSortIndicator` でも再帰的に飛ぶ。ガードを足してまで得るものが無い（スロット 1 本で足りる） |
| lock / 色見本の列ヘッダーを `setSectionsClickable` の対象から外す | セクション単位の指定は `QHeaderView` に無い |
| `COL_EYE` のヘッダーをアイコンではなくチェックボックス delegate にする | 今回の症状と無関係。ヘッダー delegate は `QHeaderView` に無く、`paintSection` の継承が要る |

---

## 5. テストについて

この repo のテストは `core/` 専用で、**`QApplication` を立てるテストは 1 本も無い**
（`tests/test_action_delegate.py` の冒頭がその方針を明記している）。
今回の修正は `QHeaderView` の実挙動そのものが対象なので、
**`QApplication` 無しで意味のある自動テストは書けない**。`tests/` は追加しない。

`_SORTABLE_COLS` の中身だけを確かめるテストは書けるが、定数の再掲にしかならないので作らない。

---

## 6. 手動確認

1. ソース 2 件・個体 10 件程度をロードする
2. ヘッダーの **eye を押して全非表示** → **eye アイコンの上に灰色の三角が出ないこと**（本件）
3. もう一度押して全表示 → 矢印は Name（または値）列にあるまま、向きも変わらないこと
4. 値列でソート（降順にしておく）→ eye を押して全非表示 → **矢印は値列に降順のまま**であること
   （`_apply_sort_indicator` が向きも復元している確認）
5. lock 列・色見本列のヘッダーをクリック → **何も起きず、矢印も動かないこと**
6. Name 列 / 値列のヘッダーをクリック → 今までどおり昇順⇄降順が切り替わり、行が並び替わること
7. ⇅ で「距離」に切り替え（C2C 計算後）→ 値列でソート → eye で全非表示 → 矢印が値列に残ること
8. 行ごとの eye を 1 つ OFF にして混在状態 → ヘッダーの eye を押す → 全表示になること（現行どおり）
9. ロード 0 件の状態でヘッダーの eye を押す → 落ちないこと・矢印が動かないこと

**2 で三角が残る場合**は、`_on_header_clicked` より後に矢印を動かしている経路がある。
`header().sortIndicatorChanged` に `print` を繋いで、`sectionClicked` の前後どちらで
飛んでいるかをまず切り分けること。

---

## 7. `CLAUDE.md` の更新

`loaded_tree.py` の項（「`_FolderCountDelegate` is the only delegate ...」の直前あたり）に 1 文足す。

> The header's sort indicator is pinned to the two sortable columns (Name / value):
> `QHeaderView` moves it to whichever section was clicked *before* emitting `sectionClicked`
> (Qt's `flipSortIndicator`, and `setSortIndicator` is non-virtual so subclassing can't
> intercept it), so `_on_header_clicked` calls `_apply_sort_indicator()` first for any
> non-sortable column — otherwise clicking the header's eye (全表示) leaves a sort arrow
> sitting on top of the eye icon, plainly visible once the icon dims to `#444`
> (docs/loaded_panel_sort_column_plan.md).

---

## 8. 将来の余地（今回はやらない）

- **同じ罠は「ヘッダーをボタンとして使う表」すべてに当てはまる。** いまのところ
  `ui/loaded_tree.py` だけがそうなっている（`ui/project_tree.py` は 2 列ともソート対象、
  `ui/loaded_table_dialog.py` / `ui/advance_table_dialog.py` は `setSortingEnabled(True)` の
  全列ソート）。ヘッダーにトグルを足す表が増えたら、`_apply_sort_indicator` と同じ形にする
- lock 列・色見本列のヘッダーはクリックしても何も起きないのに、押下ハイライトだけは出る。
  紛らわしければ `paintSection` の継承で消せるが、そのためだけに `QHeaderView` を
  継承する価値は無いと判断した
- 列幅と並べ替えの状態は再起動で戻る（`docs/loaded_panel_treeview_plan.md` からの持ち越し、今回も同じ）

---

## 9. 実装プロンプト

> `docs/loaded_panel_sort_column_plan.md` に従って実装してください。変更は
> `ui/loaded_tree.py` と `CLAUDE.md` の 2 ファイルだけです。
>
> 1. `ui/loaded_tree.py`: §3.1 の `_SORTABLE_COLS` を `_TOGGLE_COLS` の隣に足す。
> 2. §3.2 のとおり `_apply_sort_indicator()` を新設し、`refresh()` の中の
>    `self.header().setSortIndicator(...)` の 3 行をその呼び出し 1 行に置き換える。
> 3. §3.3 のとおり `_on_header_clicked` の冒頭に「ソート対象外の列なら
>    `_apply_sort_indicator()` を呼ぶ」2 行と docstring を足す。**それ以外の分岐は変えない。**
> 4. §3.4 のとおりファイル先頭のクラス一覧を更新する。
> 5. §7 のとおり `CLAUDE.md` の `loaded_tree.py` の項に 1 文足す。
>
> `main.py` / `ui/right_panel.py` / `ui/project_tree.py` / `core/**` / `tests/**` は
> 変更しないこと。`setSortIndicatorShown(True)` と `setSectionsClickable(True)` は
> そのまま残すこと。並べ替えのロジック（`_sort_field` / `_sort_ascending` / `sorted_ids`）と
> ヘッダー eye の全表示トグルの挙動は変えないこと。
