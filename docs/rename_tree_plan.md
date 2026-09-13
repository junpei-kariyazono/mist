# 個体行の右クリックメニューからの改名と、同名の拒否

個体（Tree）行の右クリックメニューに**「名前を変更」**を追加し、選ぶとその行で
**インライン編集が始まる**ようにする。あわせて、**同名の個体名を警告して拒否**する。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **データ構造・永続層は一切変わらない。** `core/` には触れない
  （`TreeStore.rename_tree` / `create_tree` は無改修）
- 改名の確定経路は**既にある 1 本のまま**。入口（右クリック）を 1 つ増やすだけで、
  新しいシグナルは 1 本も作らない
- 重複検査は UI 側に置くので、`tests/`（`core/` のみが対象）に**新規テストは無い**（§6）

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| メニュー項目のラベル | **「名前を変更」**。`...` は付けない（ダイアログではなくその場で編集が始まるため） |
| 選んだときの動作 | **その行の名前ラベルでインライン編集を開始する**（ダブルクリックと同じ `_InlineEditLabel` の編集開始）。`QInputDialog` は出さない |
| 出す行 | **個体行のみ**。プロジェクトパネル・ロード済みパネルの**両方**。ソース行には出さない |
| メニュー内の位置 | 既存の「ロード / アンロード」「隣接ソース・個体もロード...」の**後ろ**。間に**セパレータを 1 本**挟む |
| 新しいシグナル | **無し。** 「どの行のどのラベルを編集するか」は RightPanel 内部の話なので `main.py` へ往復させない |
| 行から名前ラベルを辿る手段 | 行ウィジェットの属性 **`row.name_label`**（生成側 2 箇所で代入する。§4.2） |
| 同名の個体名 | **警告して拒否する**（`QMessageBox.warning`、改名は行われない） |
| 重複の比較 | **大文字小文字を区別する。** `Tree A` と `tree a` は別名として許可する |
| 重複検査の置き場所 | **`main.py`（UI 側）の `MistApp._tree_name_taken`。** `core/tree_store.py` には入れない |
| 拒否したあとの表示 | `_refresh_tree_panel()` で**行を作り直して元の名前に戻す**。`_InlineEditLabel` に「戻す」APIは足さない |
| 作成時（`_on_create_tree`）の重複 | **今回は素通りのまま**（スコープ外、§6） |
| キーボードの `F2` | **付けない**（行に選択・フォーカスの概念が無い、§5） |

---

## 2. 前提の確認（コードを読んで分かったこと）

計画の根拠なので、実装を読んで確かめた内容を残す。

- **改名の経路は既に 1 本しかない。**
  `_InlineEditLabel.name_changed` → `RightPanel.sig_tree_renamed(tree_id, new_name)` →
  `MistApp._on_tree_renamed` → `TreeStore.rename_tree`。
  プロジェクトパネル（`_render_project_trees` の `_InlineEditLabel`）と
  ロード済みパネル（`_make_list_row(..., on_name_change=...)`）が同じ線に繋がっている。
  したがって今回は**入口を増やすだけ**で、シグナルも `main.py` の経路も増えない
- `_InlineEditLabel._start_edit` は `QLineEdit` を出して `selectAll()` + `setFocus()` まで
  やっている。**外から呼べば右クリック経由でも同じ編集が始まる**。
  参照は `self._label.double_clicked.connect(self._start_edit)` の **1 箇所だけ**なので、
  公開名 `start_edit` に改名しても影響範囲は同ファイル 2 行で閉じる
- `_confirm_edit` は `strip()` 済みで、**空文字と「変更なし」は emit しない**。
  さらに `self._edit.hide()` を emit の**前**に済ませているので、
  確定処理の中からモーダルダイアログ（＝今回の警告）を出しても、
  フォーカス外れによる再入で二重確定することはない（`isVisible()` ガードが効く）
- `_confirm_edit` は emit の前に `self._text` と `self._label.setText()` を**新しい名前に
  書き換えてしまう**。拒否したときはラベルが新しい名前のまま残るので、
  **行の作り直しが必要**である
- `MistApp._on_tree_renamed` は既に末尾で `_refresh_tree_panel()` を呼び、
  プロジェクト／ロード済み両方の行を全部作り直している。**拒否時の復元はこれで足りる**
- `_clear_layout` は `deleteLater()` を使う。したがって `name_changed` を emit している
  最中に行を作り直しても、そのラベル自身は**イベントループに戻ってから**破棄される。
  この形は現在の `_on_tree_renamed` で既に毎回起きており、実証済みである
- `_make_list_row`（ロード済みパネル）は**名前ラベルを返さない**（行だけを返す）。
  `_make_project_row`（プロジェクトパネル）はラベルを**引数で受け取る**。
  どちらの行からも同じ手段でラベルへ辿れるようにする必要がある
- 右クリックメニューを組み立てているのは **`RightPanel._show_load_menu` の 1 箇所**で、
  プロジェクトパネル（`_on_project_row_context_menu`）とロード済みパネル
  （`_on_loaded_row_context_menu`）の両方から呼ばれている。
  **両ハンドラは既に `row` と `is_source` を持っている**ので、
  「個体行なら改名を出す」の判断はハンドラ内部で完結でき、
  4 つのループの `lambda` は 1 文字も変えなくてよい
- `TreeStore.rename_tree` の戻り値は **「その場で新しい世代を作ったか」**であって
  成否ではない（未保存の変更があると `False` を返して次回の保存に相乗りする）。
  **拒否を戻り値では表せない**ので、検査は呼ぶ前に UI 側で行うしかない
- **個体名の重複は現在どこでも検査していない**（`create_tree` も `rename_tree` も）。
  一方でソース名は `find_duplicate_sources` / `source_name_key` で
  **大文字小文字を無視して**検査している（`docs/duplicate_source_plan.md` §2.2）
- プロジェクトパネルの Tree 一覧は**名前順ソート**（`sorted(..., key=名前)`）である

---

## 3. 振る舞いの定義

### 3.1 右クリック → 「名前を変更」

1. **個体行**を右クリックすると、メニューは 3 項目になる

   ```
   ロード                （ロード済みなら「アンロード」）
   隣接ソース・個体もロード...
   ─────────────────
   名前を変更
   ```

   ソース行は**従来どおり 2 項目**のまま（セパレータも出ない）。
2. 「名前を変更」を選ぶと、その行の名前ラベルが `QLineEdit` に変わり、
   現在の名前が**全選択された状態**でフォーカスが入る
   （ダブルクリックしたときと完全に同じ状態）。
3. 確定・取り消しもダブルクリックと同じ。Enter またはフォーカス外れで確定、
   ESC で取り消し、空文字・変更なしは無視。
4. 位置は既存項目の後ろで固定する。ロード／アンロードは連打する操作なので**動かさない**。
   種類の違う操作なのでセパレータで 1 本区切る。
5. メニューを**何も選ばずに閉じた**場合は何も起きない（§4.3 の `None` ガード）。
6. ロード状態と無関係に使える（改名は目録の 1 フィールド更新のみ、v3 §5.6）。

### 3.2 同名の拒否

- 確定した名前が**他の個体の名前と完全一致**したら、改名せずに警告する。

  ```
  タイトル: 名前を変更できません
  本文:     「tree_002」という個体が既にあります。
            別の名前を付けてください。
  ```

- 警告を閉じると、行は**元の名前に戻っている**（`_refresh_tree_panel()` による再構築）。
- 比較は**自分自身を除外**する（同じ名前で確定した場合は `_confirm_edit` 側で
  そもそも emit されないが、除外は明示しておく）。
- **大文字小文字は区別する。** ソース名を大小無視で弾いているのは LAS のファイル名衝突
  （＝ディスク上の実体）を避けるためで、個体名はファイルにならない。
  `Tree A` と `tree a` を別物として扱ってよい。
- **自動で連番を付けない。** 打った名前と違う名前が黙って付くのを避ける。
- **警告だけして通すこともしない。** プロジェクトパネルは名前順ソートなので、
  同名が隣り合うと 3D ビューのどちらを指しているのか区別できなくなる。

---

## 4. ファイル別の変更

### 4.1 `ui/widgets.py` — 編集開始を公開し、行からラベルへ辿れるようにする

**(a) `_InlineEditLabel._start_edit` を `start_edit` に改名する**（外から呼ぶため）。

```python
    def start_edit(self):
        """インライン編集を開始する。ダブルクリックと、行の右クリックメニューの
        「名前を変更」（docs/rename_tree_plan.md §4.3）から呼ばれる。"""
```

同クラス内の接続も直す。

```python
        self._label.double_clicked.connect(self.start_edit)
```

`_start_edit` の参照はこの 1 箇所だけなので、他に直す場所は無い。

**(b) `_make_list_row` の末尾で行にラベルを持たせる。** `return row` の直前に 1 行。

```python
    row.name_label = name_label   # 右クリックメニューからの改名で使う（§4.3）
```

ここで付く `name_label` は `_InlineEditLabel` / `_ClickableLabel` / `QLabel` の
いずれかになる。`start_edit` を持つのは `_InlineEditLabel` のときだけだが、
**呼ぶのは個体行だけ**なので分岐は要らない（§4.3）。

### 4.2 `ui/right_panel.py` — `_make_project_row`

同じく `return row` の直前に 1 行。引数で受け取ったラベルをそのまま持たせる。

```python
    row.name_label = label   # 右クリックメニューからの改名で使う（§4.3）
```

**行の中を `findChild` で探す実装にはしないこと。** 行の構成に暗黙に依存する。
**ラベル用の辞書（`self._project_tree_labels` のような）も作らないこと。**
行の辞書と寿命が同じものが増えるだけで、行から辿れれば足りる。

### 4.3 `ui/right_panel.py` — メニューへの項目追加

**(a) `_show_load_menu` に `on_rename=None` を足す。**

```python
    def _show_load_menu(self, row: QWidget, pos, loaded: bool, on_chosen, on_adjacent,
                         on_rename=None):
        """行の右クリックメニュー（ロード / アンロード、§11.2 ＋ 隣接一括ロード、
        docs/adjacent_load_plan.md §3.3 ＋ 個体の改名、docs/rename_tree_plan.md §3.1）。
        「隣接ソース・個体もロード...」は追加ロードなのでロード済みの行でも意味があり、
        常に出す。「名前を変更」は on_rename が渡されたときだけ（＝個体行だけ）出す。
        プロジェクトパネルとロード済みパネルの両方から呼ばれる（docs/unload_plan.md §4.3）。
        """
        menu = QMenu(self)
        act_load = menu.addAction("アンロード" if loaded else "ロード")
        act_adjacent = menu.addAction("隣接ソース・個体もロード...")
        act_rename = None
        if on_rename is not None:
            menu.addSeparator()
            act_rename = menu.addAction("名前を変更")
        chosen = menu.exec_(row.mapToGlobal(pos))
        if chosen is act_load:
            on_chosen(not loaded)
        elif chosen is act_adjacent:
            on_adjacent()
        elif act_rename is not None and chosen is act_rename:
            on_rename()
```

> **落とし穴（必ず守ること）**
> `menu.exec_()` は**何も選ばずに閉じると `None` を返す**。ソース行では `act_rename` も
> `None` なので、`chosen is act_rename` が**真になってしまう**。
> `act_rename is not None and` を**先に**書くこと。順序を入れ替えないこと。

**(b) 2 つのハンドラで `on_rename` を組み立てる。** どちらも `row` と `is_source` を
既に受け取っているので、**呼び出し側（4 つのループの `lambda`）は変更しない**。

`_on_project_row_context_menu` の末尾:

```python
        kind = "source" if is_source else "tree"
        on_rename = None if is_source else (lambda r=row: r.name_label.start_edit())
        self._show_load_menu(row, pos, loaded, on_chosen,
                              lambda: self.sig_adjacent_load_requested.emit(kind, obj_id),
                              on_rename)
```

`_on_loaded_row_context_menu` も同じ形で `on_rename` を作って渡す。

ソース行に `None` を渡すことが「ソース名は改名させない」の実装である。
ソース名はファイル名由来で、インポート時の重複検査（大小無視）と対になっているため、
目録側の一意性の扱いを決め直す別案件になる（§5）。

### 4.4 `main.py` — 重複検査と拒否

`_on_tree_renamed` を差し替え、その**直前**に判定を切り出したヘルパーを置く。

```python
    def _tree_name_taken(self, name: str, exclude_id: int | None = None) -> bool:
        """同名の個体が既にあるか（docs/rename_tree_plan.md §3.2）。

        大文字小文字は区別する。ソース名を大小無視で弾いているのはLASのファイル名衝突を
        避けるためで（docs/duplicate_source_plan.md §2.2）、個体名はファイルにならない。
        """
        return any(n == name for tid, n in self.store.tree_names.items() if tid != exclude_id)

    def _on_tree_renamed(self, tree_id: int, new_name: str):
        """個体名を変更する（v3 §5.6: 目録の1フィールド更新のみ、npyには触れない）。

        目録は不変なのでリネームの反映にも新しい世代が要るが、書くのは目録だけで
        データの書き込みはゼロである。未保存の変更があるときは世代を作らず次回の保存に
        相乗りさせる（目録のサマリがnpyより先に進むのを防ぐため）。この規則の実装は
        `TreeStore.rename_tree` にある。

        同名は受け付けない。`rename_tree` の戻り値は「その場で世代を作ったか」であって
        成否ではないため、検査は呼ぶ前にここで行う（docs/rename_tree_plan.md §3.2）。
        拒否したときのラベルの復元は末尾の `_refresh_tree_panel()` に任せる。
        """
        if self._tree_name_taken(new_name, exclude_id=tree_id):
            QMessageBox.warning(
                self, "名前を変更できません",
                f"「{new_name}」という個体が既にあります。\n別の名前を付けてください。",
            )
            self._refresh_tree_panel()
            return
        self.store.rename_tree(tree_id, new_name)
        self._refresh_tree_panel()
```

- `QMessageBox` は既に import 済み。新しい import は要らない
- 早期 return の前に `_refresh_tree_panel()` を**必ず呼ぶこと**。
  `_confirm_edit` が emit の前にラベルを書き換えているので、
  呼ばないと拒否した名前が画面に残る（§2）
- `TreeStore.rename_tree` の呼び出し・戻り値の扱いは**変更しない**

### 4.5 各ファイル冒頭の docstring・関数一覧

このリポジトリの慣習なので必ず直す。

- `ui/widgets.py` の関数一覧に `_InlineEditLabel` の行が無いので触らなくてよいが、
  クラスの docstring に「行の右クリックメニューからも `start_edit()` で開始できる」を足す
- `ui/right_panel.py`
  - 冒頭の図の「プロジェクト」側の説明「操作はロード/アンロード・リネーム（個体行のみ）」に
    右クリックからも改名できることを足す
  - `sig_tree_renamed` の説明に「ダブルクリックまたは右クリックメニューの『名前を変更』から」
    を足す。**シグナルの追加は無い**
  - `[内部処理：UI構築]` の `_show_load_menu` に改名項目が入ったことを反映する
    （一覧に `_show_load_menu` の行が無ければ足さなくてよい）
- `main.py` の関数一覧
  - `[内部処理]` に 1 行足す
    ```
    MistApp._tree_name_taken      ：　同名の個体が既にあるかの判定（docs/rename_tree_plan.md §3.2）
    ```
  - `_on_tree_renamed` の行が一覧に無ければ、`[スロット]` に
    `MistApp._on_tree_renamed：　個体名の変更（同名は拒否）` を足す

### 4.6 `CLAUDE.md`

- 「Architecture」の `right_panel.py` → 「プロジェクト」group の説明にある
  `Tree rows use _InlineEditLabel for double-click rename (sig_tree_renamed)` に、
  行の右クリックメニューの **「名前を変更」** からも同じインライン編集が始まること
  （`_show_load_menu` の `on_rename`、個体行だけに出る、セパレータの後ろ）を足す
- 「ロード済み」group の説明の `right-click **unload** / "隣接ソース・個体もロード..."` の
  列挙に「名前を変更」を足す
- 「Individual (tree) creation flow」の改名を説明している段落（`Double-clicking a name label
  in either Tree list ...`）に 2 点足す
  - 右クリックメニューからも同じ `_InlineEditLabel` の編集が始まる（入口が 2 つ、経路は 1 本）
  - **同名は `MistApp._tree_name_taken` で拒否される**（大小区別あり、警告後に
    `_refresh_tree_panel()` で元の名前へ戻る、`core/` は無改修）
- 「Color customization」の `source rows use _ClickableLabel (no rename)` は**事実のまま**なので
  触らない

`README.md` は v3 改修前の記述のままなので**触らない**。

---

## 5. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| メニューから `QInputDialog` を出す | 確定経路が 2 本になり、重複検査・空文字・ESC の扱いを二重に持つことになる。インライン編集は既に動いている |
| 「名前を変更...」と `...` を付ける | `...` はダイアログが開く合図。その場で編集が始まるので付けない |
| 項目をメニューの先頭に置く / セパレータを挟まない | ロード・アンロードは連打する操作なので位置を動かさない。種類の違う操作なので 1 本挟む |
| `sig_tree_rename_requested` を新設して `main.py` から編集開始を指示する | 「どの行のどのラベルを編集するか」は RightPanel 内部の話。`main.py` に往復が増えるだけ |
| `row.findChild(_InlineEditLabel)` でラベルを辿る | 行の構成に暗黙に依存する。`row.name_label` なら生成側 2 箇所に 1 行ずつで明示できる |
| ラベル用の辞書を 2 つ増やす（`_project_tree_labels` 等） | 行の辞書と寿命が同じものが増える。行から辿れれば足りる |
| `_show_load_menu` を個体用・ソース用に分ける | 差分は 1 項目だけ。`on_rename=None` の有無で足りる |
| 重複検査を `TreeStore.rename_tree` に入れる | 戻り値の意味を変えるか例外が要り、既存の呼び出し側と `test_rename_tree_*` に波及する。`core/` を触らない方針も崩す |
| 大文字小文字を無視して比較する | ソース名の大小無視は LAS ファイル名の衝突対策（`docs/duplicate_source_plan.md` §2.2）。個体名はファイルにならないので `Tree A` と `tree a` は別物でよい |
| 重複時に自動で連番を付ける | 打った名前と違う名前が黙って付く。個体名は人が意味を込めて付けるもの |
| 重複を警告だけして通す | 警告を読まずに Enter する運用になる。プロジェクトパネルは名前順ソートなので、同名が隣り合うと見分けが付かない |
| ソース行にも「名前を変更」を出す | ソース名はファイル名由来で、インポート時の重複検査（大小無視）と対になっている。目録側の一意性の扱いを決め直す別案件 |
| `F2` キーで改名する | 行にキーボードフォーカス・選択の概念が無い（ロード済みパネルのハイライトは 3D ビュー連動の別物）。選択モデルの追加は別案件 |
| ついでに `_on_create_tree` にも重複検査を入れる | 入力ダイアログの再入力ループの設計が要る。今回のスコープ外（§6） |
| 拒否時に `_InlineEditLabel` へ「元の名前に戻す」APIを足す | `_refresh_tree_panel()` が既に行を作り直している。API が増えるだけ |

---

## 6. 持ち越し

- **作成時の重複は素通りのまま。** 「改名では拒否、作成では通る」の非対称が残る。
  入れるなら `_on_create_tree` から `_tree_name_taken` を呼ぶ形になる
  （判定を今回 `main.py` のメソッドに切り出しておく理由がこれである）。
  `QInputDialog` の再入力ループをどう見せるかが未決
- **重複検査は UI 側なので pytest の対象外。** `tests/` は `core/` だけを見ているため、
  今回は新規テストが無い。確認は §7 の手動確認で行う
- **個体名の文字数・文字種に制限なし。** 目録は JSON なので何でも入る。
  前後の空白は `_confirm_edit` の `strip()` で落ちる
- **改名のたびに両リストを全行再生成する**（現状どおり）。数百個体で体感が出るなら
  1 行だけ更新する API が要る

---

## 7. 手動確認

1. プロジェクトパネルの**個体行**を右クリック → 「ロード」「隣接...」＋区切り線＋「名前を変更」の 3 項目が出る
2. プロジェクトパネルの**ソース行**を右クリック → 従来どおり 2 項目のみ（区切り線も出ない）
3. ロード済みパネルの個体行を右クリック → 「アンロード」「隣接...」＋区切り線＋「名前を変更」
4. ロード済みパネルのソース行を右クリック → 従来どおり 2 項目のみ
5. 「名前を変更」を選ぶ → その行が `QLineEdit` になり、現在の名前が全選択されている
6. 新しい名前を打って Enter → 両パネルの名前が変わり、名前順ソートの位置も更新される
7. 編集中に ESC → 元の名前のまま。改名は起きない
8. 編集中に他の行をクリック（フォーカス外れ）→ 確定する（従来どおり）
9. 名前を空にして Enter → 何も起きない（従来どおり）
10. 同じ名前のまま Enter → 何も起きない（警告も出ない）
11. **他の個体と同じ名前**を打って Enter → 警告が出て、閉じると**元の名前に戻っている**
12. 11 のあと 3D ビュー・ロード状態・ハイライトが変わっていない
13. 大文字小文字だけ違う名前（`tree_001` に対して `TREE_001`）→ **通る**
14. ソース行の右クリックで**何も選ばずに**メニューを閉じる → 何も起きない（`None` ガード）
15. 個体行の右クリックで何も選ばずに閉じる → 何も起きない
16. **未ロードの個体**を右クリックから改名 → 通る（改名は目録だけの操作）
17. 未保存の変更がある状態（例: 個体作成直後に保存失敗）で改名 → 名前は変わり、世代は作られない（従来どおり）
18. 改名の直後にウィンドウタイトル・ステータスバーが壊れていない
19. ダブルクリックでの改名が従来どおり動く（入口を増やしただけであることの確認）
20. 右クリックで編集開始 → その `QLineEdit` の上でさらに右クリック → `QLineEdit` 標準の編集メニューが出る（許容、`docs/unload_plan.md` §3.2 と同じ扱い）

---

## 8. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/rename_tree_plan.md` に沿って
> 「個体行の右クリックメニューからの改名」と「同名の拒否」を実装してください。
>
> 1. `ui/widgets.py`: `_InlineEditLabel._start_edit` を **`start_edit` に改名**して外から
>    呼べるようにし、クラス内の接続も直す（§4.1a）。`_make_list_row` の `return row` の
>    直前に `row.name_label = name_label` を足す（§4.1b）。
> 2. `ui/right_panel.py`: `_make_project_row` の `return row` の直前に
>    `row.name_label = label` を足す（§4.2）。
> 3. `ui/right_panel.py`: `_show_load_menu` に `on_rename=None` を足し、渡されたときだけ
>    **セパレータ＋「名前を変更」**（`...` 無し）を末尾に追加する（§4.3a）。
>    `_on_project_row_context_menu` と `_on_loaded_row_context_menu` の中で
>    `on_rename = None if is_source else (lambda r=row: r.name_label.start_edit())` を作って
>    渡す（§4.3b）。**4 つの行生成ループの `lambda` は変更しないこと。**
> 4. **`menu.exec_()` は何も選ばずに閉じると `None` を返す。** ソース行では `act_rename` も
>    `None` なので `chosen is act_rename` が真になってしまう。
>    分岐は `elif act_rename is not None and chosen is act_rename:` と書くこと（§4.3a）。
> 5. `main.py`: `_tree_name_taken(name, exclude_id=None)` を追加し、`_on_tree_renamed` の
>    先頭で `exclude_id=tree_id` として検査する。同名なら `QMessageBox.warning` を出し、
>    **`_refresh_tree_panel()` を呼んでから return** する（§4.4）。
>    比較は**大文字小文字を区別**すること。自動連番は付けないこと。
> 6. `CLAUDE.md` の該当箇所を直す（§4.6）。`README.md` は触らない。
>
> **新しい pyqtSignal を 1 本も作らないこと。** 改名の確定経路は
> `sig_tree_renamed` → `MistApp._on_tree_renamed` → `TreeStore.rename_tree` の 1 本のままにする。
> **`core/tree_store.py` と `core/project_store.py` には一切触れないこと**
> （`rename_tree` の戻り値の意味も変えない）。
> `_on_create_tree` の重複検査は今回のスコープ外なので触らないこと。
> 既存のテストも 1 件も書き換えないこと。
>
> 各ファイル冒頭の関数一覧コメント・シグナル一覧・docstring はこのリポジトリの慣習なので、
> 追加したメソッドと変わった振る舞いを必ず反映すること（§4.5）。
> 終わったら `pytest tests/ -q` を実行し、件数と結果を報告すること。
> コミットはしないこと。
