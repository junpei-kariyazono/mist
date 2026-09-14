# Advance テーブルの名前検索（絞り込み）

プロジェクトパネル見出しの `Advance` から開くテーブル（`ui/advance_table_dialog.py`）に
検索欄を 1 本足し、**ソース名・個体名の部分一致で行を絞り込める**ようにするための計画。
`docs/advance_table_plan.md` §8「将来の余地」に挙げたまま置いていた項目のうち、
**名前の部分一致だけ**を今回取り出す。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **永続層（`project.json` / `revs/` / `data/`）にも `TreeStore` にも触らない。**
  今回の変更は「既に並んでいる行を隠すか隠さないか」だけで、目録の読み方も
  ロードの経路も 1 行も変えない
- **行を作り直さない。** 絞り込みは `QTableWidget.setRowHidden` で行の可視性を変えるだけ。
  並べ替え順・スクロール位置・行右端のボタンのクロージャ（`source_id` / `tree_id` で
  束縛済み、`docs/advance_table_plan.md` §3.4）はそのまま生き続ける
- **「ロード済み」側のテーブル（`ui/loaded_table_dialog.py`）は今回触らない**（§5）

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 対象ダイアログ | **`AdvanceTableDialog` のみ**。`LoadedTableDialog` と右パネル本体は今回対象外（§5） |
| 検索欄の位置 | **`QTabWidget` の上に 1 本**。Source / Tree の両タブへ同じ語を適用する（タブを切り替えても語が残る） |
| ウィジェット | `QLineEdit`（`setClearButtonEnabled(True)` で右端に × を出す） |
| 絞り込みの契機 | `textChanged`。ボタンや Enter は要らない（1 文字ごとに反映、§3.5） |
| 振る舞い | **一致行だけ残す**（`setRowHidden`）。ハイライトやジャンプは持たない |
| 検索対象 | **名前だけ**。Source タブは `Name` 列（＝目録のファイル名）、Tree タブは `Name` 列（＝個体名）。点数・寸法・座標・`主な由来` は対象にしない（§3.4） |
| 拡張子 | Source の `Name` 列の表示は `stem` だが、**検索は拡張子つきの目録の名前**に対して行う。`.las` と打っても当たる（§3.4） |
| 大文字小文字・全角半角 | 区別しない。比較の前に **NFKC 正規化 + `casefold`** をかける（§4.1） |
| 複数語 | 空白区切りで **AND**（`杉 03` は両方を含む名前だけ）。全角空白も NFKC で半角になるので区切りとして効く |
| 判定ロジックの置き場所 | **`core/text_match.py`（新規）の純関数**。Qt を import しないので `tests/` で検証できる（`core/format_utils.py` と同じ立ち位置） |
| ヒット件数 | **タブ名に出す**。絞り込み中は `Source (12/57)`、空クエリでは従来どおり `Source (57)` |
| 下部の要約ラベル | **全件のまま変えない**。「全ロードで約 N GB」はプロジェクト全体に対する警告で、絞り込みで減らすと意味が変わる（§6） |
| 並べ替えとの関係 | 見出しクリックで並べ替えたあとに**絞り込みを貼り直す**（`setRowHidden` は行番号に付くため、§3.1） |
| `閉じる` ボタン | `setAutoDefault(False)` / `setDefault(False)` を明示する。**検索欄で Enter を押してダイアログが閉じるのを防ぐ**（§3.2） |
| 開いた直後のフォーカス | 検索欄。開いてすぐ打ち始められる |
| Esc | **従来どおりダイアログを閉じる**（検索語のクリアには割り当てない）。クリアは × ボタンで行う（§6） |
| 絞り込み状態の永続化 | しない。ダイアログを閉じれば消える（このリポジトリは `QSettings` を使っていない） |

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 ダイアログの組み立て

`ui/advance_table_dialog.py` の `__init__`：

```python
layout = QVBoxLayout(self)

tabs = QTabWidget()                       # ← ローカル変数。あとから触れない
self._source_table = self._build_source_tab()
self._tree_table = self._build_tree_tab()
tabs.addTab(self._source_table, f"Source ({len(self._source_rows)})")
tabs.addTab(self._tree_table, f"Tree ({len(self._tree_rows)})")
layout.addWidget(tabs, stretch=1)

self._summary_label = QLabel("")
...
buttons = QDialogButtonBox(QDialogButtonBox.Close)
```

- `tabs` が**ローカル変数**なので、タブ名を後から書き替えるには `self._tabs` にする必要がある
  （§4.2）。テーブル 2 本は既に `self._source_table` / `self._tree_table` で持っている
- `QLineEdit` は**まだ import していない**（`PyQt5.QtWidgets` の import 行に足す）

### 2.2 `Name` 列の中身

| タブ | `Name` 列の index | セルの文字列 | 目録の値 |
|---|---|---|---|
| Source | **1** | `Path(r.name).stem`（拡張子なし） | `r.name` は `tile_03.las` のように拡張子つき |
| Tree | **2** | `r.name` そのまま | 同じ |

- Source タブだけ「表示している文字列 ≠ 目録の名前」である。検索対象をどちらにするかは
  §3.4 で決める
- 列 index はタブで違う（1 と 2）。`_SOURCE_COLUMNS.index("Name")` で引けば、
  将来列を足しても壊れない

### 2.3 並べ替え

- 両タブとも行を入れ終えてから `table.setSortingEnabled(True)`（Qt の定石）
- 数値列は `_NumItem.__lt__` で生値比較（`docs/advance_table_plan.md` §3.3）
- **並べ替えで行番号と行の中身の対応が入れ替わる。** これが §3.1 の原因になる

### 2.4 `閉じる` ボタンと Enter

```python
buttons = QDialogButtonBox(QDialogButtonBox.Close)
buttons.button(QDialogButtonBox.Close).setText("閉じる")
```

`QDialogButtonBox` が作るボタンは `autoDefault` が立っている。いまは入力欄が無いので
誰も気付かないが、`QLineEdit` を足すと **Enter がこのボタンに流れてダイアログが閉じる**。
検索欄で Enter を押す人は必ず出るので、明示的に潰す（§3.2）。

### 2.5 `ui/right_panel.py` の docstring が事実と違う

```
RightPanel._make_project_tree_section  ：　プロジェクトパネルのTreeセクション作成（検索欄つき）
RightPanel.update_project_trees  ：　プロジェクトパネルのTree一覧を再構築（全個体、検索欄でフィルタ）
```

`_make_project_tree_section`（`ui/right_panel.py`）に `QLineEdit` は無く、
`_render_project_trees` にも絞り込みは無い。`CLAUDE.md` の方は
"sorted by name with no filter/search box" と正しく書いてある。
**検索を入れる作業の最中にこの 2 行を読むと確実に混乱するので、今回の範囲で直す**（§4.6）。

---

## 3. 危ないところ（実装前に押さえる）

### 3.1 `setRowHidden` は「行番号」に付く。並べ替えで入れ替わる

`QTableWidget` の並べ替えは**アイテムを行の間で移動させる**が、行の hidden フラグは
ビュー側（行番号）の属性なので一緒に動かない。絞り込んだ状態で見出しをクリックすると、
**隠れる行が別の個体に移る**。

対策：並べ替えのたびに絞り込みを貼り直す。

```python
for table in (self._source_table, self._tree_table):
    table.horizontalHeader().sortIndicatorChanged.connect(lambda *_: self._apply_filter())
```

`_apply_filter` は**行番号ではなくそのときのセルの中身**を読んで判定するので、
並べ替え後に呼べば必ず正しい行が隠れる（冪等）。

接続の順番に 1 つ依存がある：`QTableView.setSortingEnabled(True)` が
`sortIndicatorChanged` → 内部の並べ替えスロットを繋ぐのは `_build_*_tab` の末尾で、
こちらの接続は `__init__` のその後なので、直結スロットは**接続順＝並べ替えのあと**に走る。
万一先に走って（＝並べ替え前の状態で貼り直して）しまう環境があれば、
`lambda *_: QTimer.singleShot(0, self._apply_filter)` に替える。
どちらでも `_apply_filter` 自体は変えなくて済む。

### 3.2 検索欄で Enter を押すとダイアログが閉じる

§2.4 のとおり。`閉じる` ボタンに `setAutoDefault(False)` と `setDefault(False)` を
明示する。ダイアログに default ボタンが無くなるので、Enter は何もしない
（絞り込みは `textChanged` で既に済んでいる）。

### 3.3 IME の確定前は絞り込まれない

`QLineEdit.textChanged` は確定済みのテキストにだけ出る（変換中の preedit は `text()` に
入らない）。日本語の個体名を打つ場合、**変換を確定した時点で初めて**行が減る。
これは仕様として受け入れる（変換中に行が踊る方が読みにくい）。手動確認 8 で確かめる。

### 3.4 検索対象は「表示文字列」か「目録の名前」か

Source タブの `Name` 列は `stem` で、`tile_03.las` は `tile_03` と出ている。
表示文字列だけを見て判定すると、ファイル一覧からコピーした `tile_03.las` を貼り付けても
1 件も残らない。

対策：**`Name` のアイテムに目録の生の名前を持たせ、それに対して判定する**。
生の名前は表示文字列を含む（`tile_03` ⊂ `tile_03.las`）ので、拡張子つきでも無しでも当たる。

```python
_RAW_NAME_ROLE = Qt.UserRole + 1   # 名前の生値。UserRoleは避ける（§4.2の注）
```

`Qt.UserRole` を使わないのは、`ui/loaded_table_dialog.py` が `Name` 列の `UserRole` に
**ident** を入れており（`_apply_c2c_results` が引いている）、同じロールに別の意味を
持たせると読み手が迷うため。役割を混ぜず `+1` を名前に使う。

### 3.5 性能

行数は数百〜数千（`docs/advance_table_plan.md` §3.5 で 1000 行の構築が実測 17ms）。
1 文字ごとに全行を走るが、1 行の処理は「セルの文字列を取って `in` を 1〜数回」だけで、
`setRowHidden` も再レイアウトを伴わない。**デバウンス（`QTimer` で遅延）は入れない。**
それでも待たされる規模が出たら、そのときに入れる（§9）。

---

## 4. 実装

### 4.1 `core/text_match.py`（新規・GUI 非依存）

```python
"""
text_match.py
==============
名前の部分一致でテーブルの行を絞り込むための、GUI非依存の純関数
（docs/advance_search_plan.md §4.1）。Qtを一切importしないので tests/ で検証できる
（core/format_utils.py と同じ立ち位置）。

個体名は人が付けるので日本語が入る。比較の前に NFKC 正規化と casefold をかけ、
「ＡＢＣ」＝「abc」、「ｽｷﾞ」＝「スギ」が一致するようにする。クエリは空白区切りで
AND とみなす（「杉 03」は両方を含む名前だけ）。NFKC が全角空白を半角にするので、
区切りの判定は str.split() で足りる。

関数一覧：
──────────────────────────────────────
normalize_for_search ：　NFKC正規化 + casefold（比較用の文字列にする）
matches_query        ：　haystackがqueryの全トークンを含むか（空クエリはTrue）
"""

from __future__ import annotations

import unicodedata


def normalize_for_search(s: str) -> str:
    """比較用に正規化する。NFKCで全角英数・半角カナを畳み、casefoldで大文字小文字を消す。"""
    return unicodedata.normalize("NFKC", s).casefold()


def matches_query(haystack: str, query: str) -> bool:
    """`haystack` が `query` の全トークンを含むか。

    クエリが空（または空白だけ）なら常にTrue＝絞り込まない。トークンはAND。
    """
    tokens = normalize_for_search(query).split()
    if not tokens:
        return True
    target = normalize_for_search(haystack)
    return all(token in target for token in tokens)
```

### 4.2 `ui/advance_table_dialog.py`：検索バーと定数

import に `QLineEdit` を足し、モジュール末尾の定数群に次を加える：

```python
_SOURCE_NAME_COL = _SOURCE_COLUMNS.index("Name")   # 1
_TREE_NAME_COL = _TREE_COLUMNS.index("Name")       # 2
_RAW_NAME_ROLE = Qt.UserRole + 1                   # 目録の名前の生値（§3.4）
```

`_build_source_tab` / `_build_tree_tab` の `Name` セル生成を、生値を持たせる形に変える：

```python
# Source
name_item = QTableWidgetItem(Path(r.name).stem)
name_item.setData(_RAW_NAME_ROLE, r.name)          # 拡張子つきでも当たるように（§3.4）
table.setItem(row, _SOURCE_NAME_COL, name_item)

# Tree（生値と表示が同じでも、_apply_filter に分岐を作らないため同じように持たせる）
name_item = QTableWidgetItem(r.name)
name_item.setData(_RAW_NAME_ROLE, r.name)
table.setItem(row, _TREE_NAME_COL, name_item)
```

`__init__` は `tabs` を `self._tabs` にし、検索バーをタブの上に置く：

```python
layout = QVBoxLayout(self)

self._tabs = QTabWidget()
self._source_table = self._build_source_tab()
self._tree_table = self._build_tree_tab()
self._tabs.addTab(self._source_table, f"Source ({len(self._source_rows)})")
self._tabs.addTab(self._tree_table, f"Tree ({len(self._tree_rows)})")

layout.addWidget(self._make_search_bar())      # ← タブの上
layout.addWidget(self._tabs, stretch=1)

for table in (self._source_table, self._tree_table):
    table.horizontalHeader().sortIndicatorChanged.connect(
        lambda *_: self._apply_filter())        # 並べ替えのあとに貼り直す（§3.1）
```

`閉じる` ボタン（§3.2）：

```python
close_button = buttons.button(QDialogButtonBox.Close)
close_button.setText("閉じる")
close_button.setAutoDefault(False)   # 検索欄のEnterで閉じない（§3.2）
close_button.setDefault(False)
```

最後に `self._search_edit.setFocus()`。

```python
def _make_search_bar(self) -> QWidget:
    """タブの上に置く検索バー。両タブへ同じ語を適用する（§1）。"""
    bar = QWidget()
    h = QHBoxLayout(bar)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(QLabel("検索:"))
    self._search_edit = QLineEdit()
    self._search_edit.setPlaceholderText("ソース名・個体名の一部（空白区切りでAND）")
    self._search_edit.setClearButtonEnabled(True)
    self._search_edit.textChanged.connect(lambda _text: self._apply_filter())
    h.addWidget(self._search_edit, stretch=1)
    return bar
```

### 4.3 `_apply_filter`

```python
def _apply_filter(self):
    """検索語に一致しない行を隠す。行は作り直さない（§3.1）。

    判定は行番号ではなく「そのときのNameセルの中身」で行うので、並べ替えの後に
    呼んでも正しい行が隠れる（冪等）。
    """
    query = self._search_edit.text()
    for table, name_col in ((self._source_table, _SOURCE_NAME_COL),
                             (self._tree_table, _TREE_NAME_COL)):
        for row in range(table.rowCount()):
            item = table.item(row, name_col)
            if item is None:
                continue
            haystack = item.data(_RAW_NAME_ROLE) or item.text()
            table.setRowHidden(row, not matches_query(haystack, query))
    self._update_tab_labels()
```

### 4.4 タブ名のヒット件数

```python
def _update_tab_labels(self):
    """絞り込み中はタブ名を `Source (12/57)` にする。空クエリでは従来どおり件数だけ。"""
    for index, (table, rows, title) in enumerate((
            (self._source_table, self._source_rows, "Source"),
            (self._tree_table, self._tree_rows, "Tree"))):
        total = len(rows)
        shown = sum(1 for row in range(table.rowCount())
                     if not table.isRowHidden(row))
        self._tabs.setTabText(
            index, f"{title} ({total})" if shown == total
                   else f"{title} ({shown}/{total})")
```

- 初期状態で `_apply_filter` を呼ぶ必要は無い（空クエリ＝全行可視が既定で、
  タブ名も `addTab` で件数つきに作ってある）。呼んでも同じ結果になる
- `_refresh_states`（ロード後の貼り替え）からも呼ばない。**名前は変わらないので
  絞り込み結果も変わらない**。`_refresh_states` は `dict` を回すので、
  隠れている行の `●` もこれまでどおり更新される

### 4.5 タブ切り替え

何もしない。両タブに同じ語を適用済みなので、切り替えても絞り込みは効いたままである。
`currentChanged` を繋ぐ必要は無い。

### 4.6 docstring と `CLAUDE.md`

- `ui/advance_table_dialog.py` のモジュール docstring：検索欄の段落を 1 つ足し、
  `関数一覧` に `_make_search_bar` / `_apply_filter` / `_update_tab_labels` を加える
  （このリポジトリの docstring は関数一覧つき）
- `core/text_match.py` は §4.1 の docstring をそのまま持つ
- `CLAUDE.md`：`core/` の一覧に `text_match.py` を、`advance_table_dialog.py` の段落に
  検索欄（タブの上に 1 本、両タブに適用、NFKC + casefold、空白区切り AND、
  タブ名の `12/57`、並べ替え後の貼り直し、`閉じる` の `autoDefault` を落としたこと）を追記
- `ui/right_panel.py` の docstring 2 行（§2.5）から「検索欄つき」「検索欄でフィルタ」を
  落とす。**コードは触らない**（右パネルに検索は無いままで正しい）
- `docs/advance_table_plan.md` §6 の「検索・フィルタ欄は持たない」と §8 の 1 行目に、
  「名前の部分一致は `docs/advance_search_plan.md` で実装済み」と 1 行追記する

---

## 5. 却下した案

| 案 | 却下の理由 |
|---|---|
| `QSortFilterProxyModel` を使う | `QTableWidget` を `QTableView` + モデルに置き換えることになる。`docs/advance_table_plan.md` §5 で「モデル層を足すのは早すぎる」と判断した所を蒸し返す。行を隠すだけなら `setRowHidden` で足りる |
| 検索のたびにテーブルを作り直す（`_build_*_tab` を呼び直す） | 並べ替え順・スクロール位置・列幅が毎文字リセットされる。行右端のボタンも作り直しになる |
| 検索欄をタブごとに 1 本ずつ（テーブルの上）置く | 同じ語で両方を見たい場面（ソース名で引いて、その名前を含む個体も見る）で 2 回打つことになる。タブを切り替えるたびに語が変わるのも読みにくい |
| ハイライト + Enter で次へジャンプ（ブラウザの Ctrl+F 型） | 「該当だけを見たい」用途では結局スクロールで探すことになる。絞り込みの方が短く、件数も出せる |
| `主な由来` 列や全列のテキストも検索対象にする | `1.5` のような語が寸法列にも当たり、誤ヒットが増える。今回は「名前で引く」に限る（§9 に残す） |
| 「未ロードのみ」チェックボックスを同時に足す | ロード状態は `●` 列の並べ替えで既に寄せられる。検索と別軸の条件なので、入れるなら単独で決める（§9） |
| Esc に「検索語のクリア」を割り当てる | `QDialog` の Esc = 閉じる を上書きすると、閉じたいときに 2 回押す形になる。クリアは `setClearButtonEnabled` の × で足りる |
| 絞り込み結果を要約ラベルにも反映する | 要約は「全ロードで約 N GB」の警告で、プロジェクト全体の量を見る数字である。絞り込みで小さくなると警告の意味が変わる（§6） |
| `LoadedTableDialog` にも同時に入れる | あちらは「いまメモリにあるもの」だけの窓で、件数が本来少ない。共通部品にするなら `_NumItem` / `_TABLE_STYLE` と同じく後から import で済む（§9） |

---

## 6. 意図的な妥協

- **下部の要約ラベルは絞り込みを反映しない**（全件のまま）。件数はタブ名で見る
- **0 件のときの案内文は出さない。** タブ名が `Source (0/57)` になり、表が空になるだけ
- **一致した部分の強調（太字・色）はしない。** デリゲートかリッチテキストが必要になり、
  絞り込みの見返りに対して重い
- **検索語はダイアログを閉じると消える。** 開き直したら空から始まる
- **IME の変換中は絞り込まれない**（§3.3）
- **Source タブは拡張子を検索できるが表示はしない。** `tile_03.las` で引けるのに
  セルには `tile_03` と出る。逆（表示だけ拡張子つき）よりは混乱が小さいと判断した

---

## 7. テスト（`tests/test_text_match.py`・新規）

`core/text_match.py` は Qt を import しないので、既存の `tests/test_format_utils.py` と
同じ作法でそのまま呼べる。

| 確認 | 例 |
|---|---|
| 部分一致 | `matches_query("tile_03.las", "tile")` → True |
| 前後どちらでも当たる | `matches_query("tile_03.las", "03")` → True |
| 大文字小文字を区別しない | `matches_query("Tile_03.las", "TILE")` → True |
| 全角英数 | `matches_query("tile_03.las", "ＴＩＬＥ")` → True |
| 半角カナ | `matches_query("スギ_01", "ｽｷﾞ")` → True |
| 空クエリは全件 | `matches_query("anything", "")` / `"   "` → True |
| 空白区切りは AND | `matches_query("杉_03_北", "杉 03")` → True、`"杉 99"` → False |
| 全角空白も区切り | `matches_query("杉_03_北", "杉　03")` → True |
| 前後の空白は無視 | `matches_query("tile_03", "  tile  ")` → True |
| 一致しない | `matches_query("tile_03", "zzz")` → False |
| `haystack` が空 | `matches_query("", "a")` → False、`matches_query("", "")` → True |
| `normalize_for_search` 単体 | `"ＡＢＣ"` → `"abc"`、`"ｽｷﾞ"` → `"スギ"` |

実行：

```
.venv/Scripts/python.exe -m pytest tests/ -q
```

既存テストは 1 件も変えない（`core/object_table.py` にも `TreeStore` にも触らないため）。

---

## 8. 手動確認

1. プロジェクトを開き、見出しの `Advance` を押す → **検索欄がタブの上に出て、
   フォーカスが入っている**。タブ名は従来どおり `Source (57)` / `Tree (120)`
2. `til` と打つ → Source タブが一致行だけになり、タブ名が `Source (12/57)` になる。
   Tree タブ名も同時に更新されている（両タブに適用、§4.5）
3. × ボタンを押す → 全行が戻り、タブ名も `(57)` に戻る
4. **検索欄で Enter を押す → ダイアログが閉じない**（§3.2）
5. 絞り込んだ状態で `点数` の見出しをクリック → 並べ替えが効き、**隠れている行が
   入れ替わらない**（残っている行の名前が全部検索語を含んでいる、§3.1）
6. 逆順：先に並べ替えてから検索 → 並べ替え順のまま絞り込まれる
7. `tile_03.las` と拡張子つきで打つ → Source タブで当たる（§3.4）
8. 日本語の個体名（例 `スギ`）を IME で入力 → **変換を確定した時点で**絞り込まれる（§3.3）。
   半角カナ `ｽｷﾞ`、全角英数でも当たる
9. `杉 03` と 2 語で打つ → 両方を含む名前だけが残る。`杉 99` では 0 件になり、
   タブ名が `(0/…)`、表が空になる（落ちない）
10. 絞り込み中の行の `ロード` を押す → busy ダイアログが出て、戻ると `●` が緑、
    ボタンが `アンロード`。**絞り込みは維持されたまま**（行は作り直さない）
11. 絞り込み中に `隣接…` から複数件ロード → 隠れている行の `●` も緑になっている
    （検索欄をクリアして確認、§4.4 の注）
12. 下部の要約ラベルが**絞り込みで変わらない**（全件の点数・メモリのまま、§6）
13. 個体 0 件のプロジェクトで検索しても落ちない
14. `閉じる` → メインウィンドウに戻り、右パネル・3D ビューにロード結果が出ている。
    もう一度 `Advance` を開くと検索欄は空（§6）

---

## 9. 将来の余地（今回はやらない）

- `LoadedTableDialog` にも同じ検索バー（`_make_search_bar` を共有部品に切り出す）
- 「未ロードのみ」「未保存のみ」のチェックボックス（検索と AND）
- `主な由来` ソース名での絞り込み（「このソースから作った個体」を引く）。
  `Tree` タブの列に対する検索を足す形になる
- 一致部分の強調表示（`QStyledItemDelegate`）
- 行数が数万規模になった場合のデバウンス（`QTimer` で 100ms ほど遅延）
- 右パネル本体（`QScrollArea` + 手組みの行）への検索欄。行を作り直す方式なので
  `_render_project_trees` / `update_project_sources` 側の設計から決め直す必要がある

---

## 10. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/advance_search_plan.md` に沿って Advance テーブル
> （`ui/advance_table_dialog.py`）に名前検索（絞り込み）を実装してください。
> 永続層（`project.json` / `revs/` / `data/`）と `TreeStore`、`core/object_table.py` には
> 触らないこと。行は作り直さず `setRowHidden` で隠すだけにすること。
>
> 1. `core/text_match.py` を新規作成し、`normalize_for_search` と `matches_query` を
>    §4.1 のコードのまま置く（Qt を import しない。docstring は関数一覧つきの
>    このリポジトリの書式で、§4.1 の文面を使う）。
> 2. `tests/test_text_match.py` を新規作成し、§7 の表の 12 項目を pytest で書く。
>    `.venv/Scripts/python.exe -m pytest tests/ -q` が全部通ること。既存テストは変更しない。
> 3. `ui/advance_table_dialog.py`：
>    - import に `QLineEdit` を足し、`from core.text_match import matches_query` を足す
>    - 定数 `_SOURCE_NAME_COL = _SOURCE_COLUMNS.index("Name")`、
>      `_TREE_NAME_COL = _TREE_COLUMNS.index("Name")`、
>      `_RAW_NAME_ROLE = Qt.UserRole + 1` を足す（`UserRole` を使わない理由は §3.4 の
>      コメントとして残す）
>    - `_build_source_tab` / `_build_tree_tab` の `Name` セルを `QTableWidgetItem` 変数に
>      取り、`setData(_RAW_NAME_ROLE, r.name)` で**目録の生の名前**（Source は拡張子つき）を
>      持たせる。列 index はハードコードせず上の定数を使う
>    - `__init__` の `tabs` を `self._tabs` に変え、`_make_search_bar()` を
>      **タブの上**に `addWidget` する（§4.2 の順序どおり）
>    - `_make_search_bar` / `_apply_filter` / `_update_tab_labels` を §4.2〜4.4 の
>      コードのまま足す（`textChanged` で `_apply_filter`、`setClearButtonEnabled(True)`、
>      プレースホルダは `ソース名・個体名の一部（空白区切りでAND）`）
>    - 両テーブルの `horizontalHeader().sortIndicatorChanged` を `_apply_filter` に繋ぐ
>      （**並べ替えで hidden フラグが行番号に取り残される**ため。§3.1 をコメントで残す）
>    - `閉じる` ボタンに `setAutoDefault(False)` と `setDefault(False)` を明示する
>      （検索欄の Enter でダイアログが閉じるのを防ぐ。§3.2 をコメントで残す）
>    - 最後に検索欄へ `setFocus()`
>    - `_refresh_states` は変更しない（名前は変わらないので絞り込みは貼り直さない。
>      §4.4 の注をコメントで残す）
> 4. docstring と文書（§4.6）：
>    - `ui/advance_table_dialog.py` のモジュール docstring に検索欄の段落を足し、
>      `関数一覧` に 3 メソッドを追加する
>    - `ui/right_panel.py` の docstring 2 行（`_make_project_tree_section` の「検索欄つき」と
>      `update_project_trees` の「検索欄でフィルタ」）は**事実と違う**ので落とす。
>      `right_panel.py` のコードは 1 行も変えないこと
>    - `CLAUDE.md` の `core/` 一覧に `text_match.py` を、`advance_table_dialog.py` の段落に
>      検索欄の仕様（タブの上に 1 本・両タブに適用・NFKC + casefold・空白区切り AND・
>      タブ名の `12/57`・並べ替え後の貼り直し・`閉じる` の `autoDefault` を落としたこと）を
>      追記する
>    - `docs/advance_table_plan.md` の §6「検索・フィルタ欄は持たない」と §8 の該当行に、
>      `docs/advance_search_plan.md` で実装済みであることを 1 行ずつ追記する
> 5. 変更したファイルの一覧と、§8 の手動確認のうち**コードだけでは確かめられない項目の
>    番号**（4・5・6・8・10・11 など）を最後に挙げてください。**コミットはしないこと**
>    （人間が行う）。
