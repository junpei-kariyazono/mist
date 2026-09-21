# 隣接検索で残存点群 0 のソースを選べなくする

プロジェクトパネルの行の右クリック「隣接ソース・個体もロード...」で、
**未分類点が 1 点も残っていないソースを、一覧には出したまま選択できなくする**ための
計画とプロンプト。`docs/adjacent_load_plan.md` /
`docs/adjacent_select_header_plan.md` の続きにあたる小さな単独フェーズ。

## 前提

- 永続層の仕様は `docs/data_structure_v3.md`（`json_version: 3`）。
  **本改修でデータ構造も保存手順も一切変わらない。** 読み取り専用の値で行の
  有効・無効を決めるだけである
- メモリモデル・UI 構成は `docs/data_structure.md`（v2）の §6・§11 が現在も正
- 隣接検索そのものの仕様は `docs/adjacent_load_plan.md`。**`find_adjacent` は変更しない**ので、
  §2.1（bbox のみ）も §2.3（所属ソースは距離に関係なく出す）もそのまま
- `dev_20260904` の作業ツリーで直接編集する。ブランチ・コミット・PR は人間が行う

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 判定条件 | **`n_points - n_assigned == 0`**（目録のキャッシュのみ。npy は読まない） |
| 対象 | **ソースのみ。** 個体（`TreeEntry`）は今回触らない |
| 一覧 | **出す。行は残る** |
| 選択 | **できない。** `setEnabled(False)` ＋ `setChecked(False)`、状態欄に「残存0」 |
| 適用する行 | ソースの全行（`reason` が adjacent / parent / origin のいずれでも同じ） |
| `find_adjacent` | **変更なし** |
| 判定の置き場所 | **`core/adjacency.py` に公開の純関数を 1 つ。** ダイアログはそれを import する |
| 遮断理由の判定 | `QApplication` 不要のモジュール関数に切り出す（`_group_check_state` と同じ立ち位置） |
| 変えないもの | `core/tree_store.py`、`core/project_store.py`、データ構造、保存手順 |

---

## 2. この改修の要点

### 2.1 何が無駄になっているか

現状、残存点数が 0 のソースは候補に出るどころか**既定でチェック済み**になる。
`ui/adjacent_load_dialog.py:231` の `checkbox.setChecked(not loaded)` が未ロードなら
必ずオンにするためで、人が「Done」表示に気づいて外さない限り Apply でロードされる
（`main.py:1006-1012` のループ）。

そのロード 1 件で走る処理は次のとおり（`core/tree_store.py:681-713`）。

1. `assignment.npy` を全量読み、`.copy()` を取る（`:695-696`）
2. pending を適用し、`np.flatnonzero(assignment == 0)` を取る（`:697-700`）。結果は長さ 0
3. 0 点の `xyz` を gather し、空の `SourcePool` を登録する（`:701-707`）
4. `_update_visible_indices()` と `clip_history.clear()` が走る（`:712-713`）

`assignment.npy` は `int32` 固定（`core/project_store.py:508`）なので、点数 × 4 byte。
500 万点のソースなら **約 20 MB の読み＋同量の一時コピー**を払って、
得られるのはロード済みパネルに並ぶ 0 点の行だけである。
`xyz.npy` は mmap で開くだけで 0 点しか gather しないので、重いのは assignment 側。

**この数字は算数であって実測値ではない。** 実際の縮みはディスクとキャッシュに依る。
判断に使うなら実機で測ること（§5）。

### 2.2 残存点数は目録だけで分かる

`SourceEntry` は `n_points` と `n_assigned` を持つ（`core/project_store.py:126-132`）。
`TreeStore.unclassified_percent`（`core/tree_store.py:487-496`）が既にこの差を使っており、
ダイアログの「Done」表示はその結果である（`ui/adjacent_load_dialog.py:252-253`）。
つまり **新しい判定材料を持ち込まない。**

### 2.3 未保存の編集中でも合っている

`n_assigned` はメモリ上で即時に更新され、保存時に書いた配列から数え直される。

| 操作 | `n_assigned` の更新 | 箇所 |
|---|---|---|
| 個体作成（未分類から奪う） | その場で `+= n` | `core/tree_store.py:1070` |
| 個体作成（他の個体から奪う） | 変更なし（元から割当済み） | 同 `:1040-1047` |
| 個体の削除（unassign） | その場で `-= len` | 同 `:1126` |
| 保存 | 書いた配列から数え直す | 同 `:1247` |

したがって **`n_points - n_assigned == 0` は、pending が残っていても
`load_source` が作るプールが空であることと一致する**。`load_source` はディスクの
assignment に pending を適用してから `==0` を取るためである（同 `:697-700`）。

この一致が本改修の成立条件なので、崩れたら（＝ `n_assigned` の更新箇所が増えたら）
ここを読み直すこと。

### 2.4 一覧には残す

行ごと消す案は採らない。隣に何があるかは見えていたほうがよく、消すと
**隔てて向こうにソースがあるのに候補に現れず、bbox の当たり方を疑って
検知距離を伸ばし続ける**ことになる。「そこにあるが、ロードしても中身が無い」が
一目で分かるのが「残存0」表示である。

副次的に、`find_adjacent` に手を入れずに済む。**候補の集め方（幾何）と、
ロードする価値があるか（中身）を別の層に置き続けられる**のが本設計の要点で、
`docs/adjacent_load_plan.md` §2.3（所属ソースは距離に関係なく出す）にも
例外を足さずに済む。残存 0 の所属ソースも行としては出るが、未分類プールが空で
境界の切り直しに使えないのでチェックはできない。

### 2.5 遮断の理由は 1 か所で決める

「ロード済みか、残存 0 か」を `_make_row` の中で 2 度書くと、有効・無効と状態欄の
文言がずれる。`QApplication` 不要のモジュール関数に切り出し、
`_group_check_state`（`tests/test_adjacent_group_check.py` が直接 import している）と
同じやり方でテストする。

---

## 3. 影響範囲

### 3.1 `core/adjacency.py`

モジュール関数を 1 つ追加する。`BBox` の横に `SourceEntry` を import する。
**`find_adjacent` は変更しない。**

```python
def source_remaining_points(entry: SourceEntry) -> int:
    """そのソースの未分類点数（目録のキャッシュだけで求まる、npyは読まない）。

    `n_assigned` は個体の作成・削除のたびにその場で更新され、保存時に書いた配列から
    数え直される（core/tree_store.py の create_tree / unassign_tree / save）。そのため
    この値が 0 であることと、`TreeStore.load_source` が作る未分類プールが空であることは、
    未保存の pending が残っていても一致する（計画§2.3）。
    """
    return entry.n_points - entry.n_assigned
```

ファイル先頭の docstring の関数一覧に追記する（リポジトリの規約）。

### 3.2 `ui/adjacent_load_dialog.py`

`_group_check_state` の隣にモジュール関数を置く。

```python
def _row_block_reason(loaded: bool, remaining: int | None) -> str | None:
    """その行を操作できない理由。Noneなら操作できる（計画§2.5）。

    `remaining` はソースの未分類点数、個体なら None。`remaining == 0` と
    `remaining is None` は別物である（`if not remaining` と書くと個体の全行が止まる）。
    """
    if loaded:
        return "ロード済み"
    if remaining == 0:
        return "残存0"
    return None
```

`_make_row`（`:214-266`）を次の順に組み直す。

1. `:242-248` の `entry` 取得を、`checkbox` の組み立て（`:229-237`）より**前**へ移す
2. `remaining = source_remaining_points(entry) if is_source else None`
3. `blocked = _row_block_reason(loaded, remaining)`
4. `checkbox.setEnabled(blocked is None)` / `checkbox.setChecked(blocked is None)`（`:230-231`）
5. 状態欄（`:256-264`）は `blocked` があればそれ、無ければ従来どおり
   「起点」「所属」距離

他は触らない。`_sync_group_headers`（`:317-327`）と `_update_memory_estimate`
（`:329-353`）は `isEnabled()` / `isChecked()` で絞っているので、
**無効行は 3 状態の数からも一括選択からもメモリ見積もりからも自動で外れる。**
「全部ロード済みなら見出しごと無効」（`docs/adjacent_select_header_plan.md` §3.6）と
同じ経路に乗る。

### 3.3 `main.py` / `core/tree_store.py` / `core/project_store.py`

**変更なし。**

`TreeStore.load_source` に早期 return は**入れない**。プロジェクトパネルの行を直接
「ロード」した場合（`main.py:937`）は残存 0 でもロードできるという現在の振る舞いを保つ。
今回制限するのは隣接ロードの経路だけである。

### 3.4 ドキュメント

- `CLAUDE.md`
  - `adjacency.py` の項（`:66-71`）に `source_remaining_points` を追記
  - `adjacent_load_dialog.py` の項（`:470-481`）の「ロード済み行は無効」の説明に
    残存 0 を並べる
- `docs/adjacent_load_plan.md`
  - §3.2 の行の仕様に 1 行（残存 0 のソースはロード済みと同じくチェック不可）
  - **§2.3 は変更不要**
  - §5 の手動確認にある「未分類点が 0%（Done）のソースをロードしても空プールで
    落ちないこと」（`:349`）は**消さずに残す**。単体ロード経路では依然として起こる
- `README.md` … 変更なし

---

## 4. 実装手順

1. `core/adjacency.py` に `source_remaining_points` を足す（§3.1）。docstring も更新する
2. `ui/adjacent_load_dialog.py` に `_row_block_reason` を置き、`_make_row` を
   組み直す（§3.2）
3. `tests/test_adjacent_row_block.py`（新規）と `tests/test_adjacency.py` に
   §6 のケースを足す
4. `python -m pytest` … 全件通ること。`find_adjacent` を変えないので既存の隣接テストは
   無傷のはず
5. ヘッドレスで `MistApp` が構築できること
6. `CLAUDE.md` / `docs/adjacent_load_plan.md` を更新する（§3.4）
7. 手動確認（§5）

---

## 5. 手動確認

GUI が要るのでローカルで行う。全点を個体にしたソース（右パネルで「Done」）を
1 本以上含むプロジェクトを使う。

1. Done のソースの**隣**を右クリック → 隣接ロード → サーチ。Done の行が**出る**が、
   チェックできず状態欄が「残存0」になっていること
2. Done のソース**自身**を起点にする。起点行もチェックできないこと
3. Done のソースの上に乗っている**個体**を起点にする。そのソースが「所属」として
   出るが、チェックできないこと
4. 見出しの一括チェックを押しても、残存 0 の行がオンにならないこと
5. グループの行が全部ロード済みまたは残存 0 のとき、見出しのチェックボックスごと
   無効になること
6. メモリ見積もりの「選択 n 件」に残存 0 の行が入らないこと
7. 3 の個体を unassign してから同じサーチをし、その行が**チェックできるようになる**こと
   （**保存せずに**。§2.3 の確認）
8. Apply が従来どおり効くこと。チェックできた行だけがロードされること
9. 残存 0 を N 件含む範囲でサーチし、全部チェックして Apply した場合の秒数を
   改修前後で比べる（§2.1 の 20 MB/500 万点が実機でどれだけ効くか。
   **クラウドでは測っていない**）

---

## 6. テスト

### 6.1 `tests/test_adjacent_row_block.py`（新規）

`_row_block_reason` を直接叩く。`QApplication` もディスクも不要で、
`tests/test_adjacent_group_check.py` と同じ立ち位置。

| 入力 | 期待 |
|---|---|
| `loaded=True, remaining=100` | `"ロード済み"` |
| `loaded=True, remaining=0` | `"ロード済み"`（ロード済みが優先） |
| `loaded=False, remaining=0` | `"残存0"` |
| `loaded=False, remaining=1` | `None` |
| `loaded=False, remaining=None`（個体） | `None` |

`remaining=0` と `remaining=None` が別物であることを固定するのがこの表の主旨である。

### 6.2 `tests/test_adjacency.py`

`ps.Catalog` を手で組んで純関数を叩く。既存の `_source` ヘルパーはすでに
`n_points` / `n_assigned` を受け取る（`tests/test_adjacency.py:30-32`）ので、
ヘルパーの変更は不要。

| # | ケース | 期待 |
|---|---|---|
| 1 | `source_remaining_points` 単体 | `n_points - n_assigned` |
| 2 | 残存 0 の隣接ソース | `find_adjacent` が**従来どおり返す** |
| 3 | 残存 0 の所属ソース | `reason="parent"` で従来どおり返す |

ケース 2・3 は値が変わらないことを固定する回帰テストである。
**候補の集め方と選択の可否を別の層に置く**という §2.4 の決定が、後から
`find_adjacent` を直す形で崩されないようにする。

### 6.3 既存テスト

`python -m pytest` で全件通ること。`find_adjacent` を変えないので、既存の隣接テストは
無傷のはずである。修正が必要になったら、意図していない振る舞い変更の合図なので、
直す前に理由を確かめること。

---

## 7. やらないこと

- **行ごと一覧から消すこと**（§2.4）
- **個体（`TreeEntry`）側の 0 点判定。** `create_tree` で全点を奪われた個体は
  `n_points == 0` になり得る（`core/tree_store.py:1040-1047`、ガードなし）。その bbox は
  `_bbox_of` が返す `((0,0,0),(0,0,0))`（同 `:279-280`）＝**原点**になるので、
  ローカル座標系で原点近傍に点群があるプロジェクトでは隣接候補に紛れ込む。
  今回の対象外。別途扱う
- **`TreeStore.load_source` への早期 return**（§3.3）
- **`find_adjacent` の変更**
- 残存点数の目録への新フィールド追加・キャッシュ
- `Apply` の有効・無効条件の変更。チェックできる行が 1 つも無いとき、`_on_search` は
  `items` が非空なので Apply を有効にする（`ui/adjacent_load_dialog.py:194-195`）が、
  チェックは 0 件なので `main.py:998` で戻る。**全部ロード済みのときと同じ既存の
  振る舞い**なので今回は直さない

---

## 8. 実装上の注意

1. **判定の定義は 1 つだけ。** ダイアログにも同じ引き算を書くと定義が 2 つになる。
   必ず `core.adjacency.source_remaining_points` を import する
2. **`remaining == 0` と `remaining is None` を混ぜない。** `if not remaining` と書くと
   個体（`None`）の行が全部止まる。テスト 6.1 の最後の 2 行がここを守る
3. **有効・無効と状態欄の文言はセットで入れる。** 「見えるが押せない」行は、理由が
   出ていないと「なぜチェックできないのか分からない行」になる
4. **状態欄は「起点」「所属」を上書きする。** 既存の「ロード済み」と同じ優先順位に
   そろえたが（`ui/adjacent_load_dialog.py:256-264`）、所属行では「なぜ距離外なのに
   出ているか」が読めなくなる。併記（「所属・残存0」）にするかどうかは実装時に
   実物を見て決めてよい
5. **「Done」と「残存0」が 2 つの語彙になる。** 未分類 % 欄は 0 のとき「Done」と出す
   （同 `:252-253`）。同じ状態に別の名前を与えるので、状態欄の文言は実物を見て
   決めてよい（本書は「残存0」を既定とする）
6. **`docs/adjacent_load_plan.md` §5 の「Done のソースをロードしても空プールで
   落ちないこと」（`:349`）を消さない。** 単体ロード経路では依然として起こる確認項目

---

## 9. 持ち越し

- **0 点個体の原点 bbox**（§7 の 2 つ目）。`_bbox_of` が空配列に対して原点を返すのは
  `core/tree_store.py:279-280`。個体が 0 点になり得る経路にガードを置くか、
  隣接検索側で弾くか、どちらで直すかを決めるところから
- **状態欄の文言**（「残存0」か「Done」か、所属行での併記）
- **一括ロード API**（`docs/adjacent_load_plan.md` §3.6）。チェックできる行が減るぶん
  ロード件数も減るので、`_update_visible_indices` の N 回問題は今回も先送りでよい

---

## 10. プロンプト（そのまま貼れる）

**モデル: Sonnet / Effort: 高 / ローカル実行（GUI 確認が要る）**

````
このリポジトリの MIST（TLS 点群の個体識別修正ツール、dev_20260904）で、
隣接ロードの一覧に出る「未分類点が 1 点も残っていないソース」を、
一覧には出したまま選択できなくする。
仕様は docs/adjacent_skip_empty_plan.md。§番号を根拠として引くこと。

# 決定事項（動かさない）
- 判定条件は n_points - n_assigned == 0。ソースのみ。個体は触らない（§1）
- 一覧には従来どおり出す。find_adjacent は変更しない（§1、§2.4）
- 該当行はロード済み行と同じ扱い（setEnabled(False) + setChecked(False)、
  状態欄に「残存0」）。隣接・所属・起点のどの行でも同じ（§1）
- 残存点数の定義は core/adjacency.py に 1 つだけ。ダイアログは import して使う（§3.1、§8-1）
- 遮断理由の判定は QApplication 不要のモジュール関数に切り出す（§2.5、§3.2）
- core/tree_store.py と core/project_store.py は変更しない。
  load_source に早期 return を入れない（§3.3）
- データ構造と保存手順は変えない（前提）

# 作業
1. core/adjacency.py に source_remaining_points(entry) を追加する。
   find_adjacent は変更しない。先頭 docstring の関数一覧も更新する（§3.1）
2. ui/adjacent_load_dialog.py に _row_block_reason(loaded, remaining) を
   _group_check_state の隣に置く。ロード済みが優先、次に残存 0、
   どちらでもなければ None。remaining は個体なら None を渡す（§3.2）
3. _make_row を組み直す。entry 取得を checkbox の組み立てより前へ移し、
   blocked = _row_block_reason(...) で setEnabled / setChecked / 状態欄を決める。
   _sync_group_headers と _update_memory_estimate は触らない（§3.2）
4. tests/test_adjacent_row_block.py（新規）と tests/test_adjacency.py に
   §6 の表のケースを足す。remaining=0 と remaining=None を必ず区別する
5. python -m pytest が全件通ること。ヘッドレスで MistApp が構築できること
6. CLAUDE.md の adjacency.py / adjacent_load_dialog.py の項と、
   docs/adjacent_load_plan.md §3.2 を更新する。§2.3 は変更不要。
   §5 の「Done のソースをロードしても空プールで落ちないこと」は消さずに残す（§3.4）

# 確認
- python -m pytest が全件通る。既存テストを直さないと通らないものがあったら、
  直す前にそのテストが何を保証していたかを報告する
- §5 の手動確認 9 項目を順に実行する。とくに項目 4（見出しの一括チェックで
  残存 0 がオンにならない）と項目 7（unassign 後に保存せずに押せるようになる）

# 報告
- 変えたファイルと行番号、追加したテスト名
- 手動確認の結果。項目 9 の秒数（残存 0 を N 件含むサーチで全部チェックして
  Apply した場合、改修前後）
- 状態欄の文言を「残存0」以外にしたなら、その理由
- 手順書と違う判断をした箇所とその理由
````
