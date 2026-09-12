# 同名のソースファイルをインポートできないようにする

すでに目録にあるソースと同じ名前になる LAS／LAZ を、インポートの時点で弾くための計画。

- 対象ブランチ: `dev_20260904`。作業ツリーで直接編集し、コミットは人間が行う
- **データ構造・永続層のフォーマットは一切変わらない。** `revs/<rev>.json` の
  スキーマも `project.json` も現状のまま
- `core/project_store.py` には触れない。追加するのは `core/tree_store.py` の
  純関数 2 つ・例外 1 つと、`main.py` の警告 1 か所だけ

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 判定キー | **拡張子を落とし、大文字小文字を無視した名前**（`Path(name).stem.casefold()`） |
| 検査の範囲 | **現在の目録の全ソース名**、および**今回選択したファイル同士** |
| 検知時の挙動 | **全件中止**。1 ファイルも書かず、世代も作らない |
| 中止の伝え方 | `DuplicateSourceNameError`（`ValueError` 派生）。GUI は警告ダイアログで衝突を列挙 |
| ソース名のリネーム手段 | **今回は入れない**（§8 に将来案のみ記す） |
| 既存プロジェクトの扱い | すでに同名が 2 行入っているプロジェクトも**そのまま開ける**。目録の不変条件にはしない |
| 個体名（`TreeEntry.name`）の一意性 | **今回はスコープ外**（§8） |

---

## 2. 前提（コードを読んで分かったこと）

思い込みではなく実装を読んで確かめた内容を残す。

### 2.1 目録が覚えているのはファイル名だけで、フォルダは残らない

`TreeStore.import_las_files` は `self.add_source(path.name, ...)`（`core/tree_store.py` 461 行）で
登録しており、`SourceEntry.name` は**拡張子込みのファイル名**である。元のフォルダは
どこにも保存されない。したがって別フォルダの同名ファイルを 2 つ入れると、
**目録の上でもプロジェクトパネルの上でも区別する手がかりが 1 つも残らない。**

### 2.2 エクスポートは stem で上書きする

`MistApp._on_export_points`（`main.py` 535 行付近）は

```python
stem = Path(self.store.meta.sources[source_id].name).stem
save_las(source_out / f"{stem}.las", xyz)
```

と書いている。`a.las` と `a.laz` を両方インポートしてしまうと、両方を選んで出力したとき
**後のソースが前のソースを黙って上書きする**。拡張子を落として比較する直接の理由がこれ。
Windows 運用では `a.las` と `A.las` も同じ理由で共存できないので、大小も無視する。

### 2.3 表示も stem で並ぶ

`ui/right_panel.py` 312 行・504 行はソース一覧を `Path(name).stem` でソートして表示し、
`ui/adjacent_load_dialog.py` 71 行・211 行も stem を表示する。同名の行は目で見分けられない。

### 2.4 ループの前なら、何も起きていない

`import_las_files` は

1. `has_unsaved_changes()` のガード（`ValueError`）
2. `rev = ps.new_rev_id(...)` で世代 ID を採番
3. ファイルごとに `import_las_to_npy` → `add_source`
4. `_commit_generation(rev)` ← ★ コミット点

の順である。**1 の直後に例外を投げれば、ディスクにもメモリにも巻き戻すものが無い。**
rev の採番すら起きない。既存の未保存ガードとまったく同じ場所・同じ強さのガードを
1 本並べるだけで済む。

### 2.5 検査に必要なものは目録だけにある

`TreeStore.source_names`（`{source_id: name}` を返す property）で現在の全ソース名が引ける。
npy は 1 バイトも読まない。`docs/adjacent_load_plan.md` と同じ「目録だけで答える」原則。

### 2.6 中断したインポートは名前を残さない

インポートが中断すると `project.json` は元のままで、目録に新しい行は載らない
（v3 §10.1）。よって**やり直しのときに自分自身と衝突することはない。**
`raw/Sources/<sid>/` の残骸は既存の回収処理がそのまま面倒を見る。

### 2.7 GUI の受け口は既にある

`MistApp._on_import_las` は `import_las_files` を `except Exception` で包み
`QMessageBox.critical(str(e))` を出す。つまり**何も足さなくても中止はする**。
ただし件数が多いとメッセージが 1 本の長い行になるので、§4.2 で専用の表示を足す。

---

## 3. 判定の定義

### 3.1 キー

```python
def source_name_key(name: str | Path) -> str:
    """ソース名の同一性キー。拡張子を落とし、大文字小文字を無視する（§2.2）。"""
    return Path(name).stem.casefold()
```

`a.las` / `a.laz` / `A.LAS` / `a` はすべて `"a"` に写る。

### 3.2 衝突の検出

```python
@dataclass(frozen=True)
class DuplicateSource:
    """インポートを弾かれた入力ファイル 1 件と、その衝突相手。"""
    path: Path        # 弾かれた入力ファイル
    conflict: str     # 衝突相手の名前（目録の name、または選択内で先に現れたファイル名）
    in_catalog: bool  # True: 目録との衝突 / False: 今回選択したファイル同士の衝突


def find_duplicate_sources(paths, source_names) -> list[DuplicateSource]:
    """同名になる入力ファイルを入力順に返す。空リストなら重複は無い。

    source_names : 現在の目録の {source_id: name}（`TreeStore.source_names`）
    """
```

規則:

- **目録との衝突を先に見る。** 目録にも選択内にも相手がいる場合は、目録側を理由として報告する
- 選択内では**最初に現れたものを正**とし、2 つ目以降を重複として報告する
  （同じ名前が 3 つあれば 2 件報告され、どちらも 1 つ目を相手として指す）
- 目録側が既に同名を 2 行持っている場合（このガードより前にインポートされたもの）は
  **最初に見つかった名前を相手として報告する**。`setdefault` で組むこと。落ちてはいけない
- 入力順を保つ。ユーザーがファイル選択ダイアログで見た並びと一致させる

### 3.3 例外

```python
class DuplicateSourceNameError(ValueError):
    """同名のソースが生じるため、1 ファイルも書かずにインポートを中止した。"""

    def __init__(self, duplicates: list[DuplicateSource]):
        super().__init__(
            f"同名のソースがあるためインポートを中止しました（{len(duplicates)} 件）。"
        )
        self.duplicates = duplicates
```

- `ValueError` を継承するのは、`import_las_files` の未保存ガードが既に `ValueError` を
  投げており、呼び出し側の `except` の粒度を変えないため
- **メッセージの本文（1 件ずつの列挙）は core では組み立てない。** 文言は GUI の関心事なので
  `duplicates` を持たせるだけにして、整形は `main.py` に置く

---

## 4. ファイル別の変更

### 4.1 `core/tree_store.py`

1. `ProjectRefsMissingError` の直後（136 行付近）に `DuplicateSourceNameError` を追加する
2. `layer_id` の近く（モジュール関数の並び）に `source_name_key` と
   `find_duplicate_sources`、および `DuplicateSource` を追加する。
   **どちらも `TreeStore` に依存しない純関数**にすること（`Catalog` を手で組まずに
   `{1: "a.las"}` のような dict だけでテストできるようにするため）
3. `import_las_files` の冒頭、未保存ガードの直後にガードを 1 本足す

```python
        folder = self._require_folder()
        if self.has_unsaved_changes():
            raise ValueError(...)                      # 既存

        duplicates = find_duplicate_sources(paths, self.source_names)
        if duplicates:
            raise DuplicateSourceNameError(duplicates)  # ← 追加（rev の採番より前）

        rev = ps.new_rev_id(self.meta.rev)             # 既存
```

4. `import_las_files` の docstring に、同名を弾くこと・判定キー・全件中止であることを
   2〜3 行で書き足す
5. 冒頭の関数一覧コメントを更新する（このリポジトリの慣習）
   - `[モジュール関数]` に `source_name_key` と `find_duplicate_sources` を追加
   - `TreeStore.import_las_files` の行に「同名は弾く」を併記

**`add_source` 側では検査しない。** `add_source` はインポートのループの中から呼ばれるので、
そこで弾くと 1 本目を書き終えた後でしか止められず、「全件中止」にならない。

### 4.2 `main.py`

`_on_import_las` を次のようにする。

```python
        paths, _ = QFileDialog.getOpenFileNames(...)
        if not paths:
            return

        duplicates = find_duplicate_sources(paths, self.store.source_names)
        if duplicates:
            self._warn_duplicate_sources(duplicates)
            return

        progress = QProgressDialog(...)     # 以下は既存のまま
```

- **進捗ダイアログを出す前に検査する。** core 側のガードに任せると、ダイアログが一瞬出て
  すぐ消える。core のガードは「他の呼び出し元・テストのための最後の砦」として残す
  （二重に検査することになるが、どちらも目録の dict を舐めるだけで実費はゼロ）
- 既存の `except Exception` はそのまま。core のガードが発火した場合は
  §3.3 の要約メッセージがそのまま出る
- 表示用のヘルパーを 1 本追加する

```python
_DUP_PREVIEW = 10   # 本文に並べる最大件数

    def _warn_duplicate_sources(self, duplicates):
        """同名のためインポートを中止したことを伝える（docs/duplicate_source_plan.md）。"""
        lines = [
            f"・{d.path.name} … 既にプロジェクトにあります（{d.conflict}）"
            if d.in_catalog else
            f"・{d.path.name} … 今回選択した {d.conflict} と同名です"
            for d in duplicates
        ]
        body = "\n".join(lines[:_DUP_PREVIEW])
        if len(lines) > _DUP_PREVIEW:
            body += f"\n… ほか {len(lines) - _DUP_PREVIEW} 件"
        box = QMessageBox(QMessageBox.Warning, "インポートを中止しました",
                          "同名のソースがあるため、1 ファイルもインポートしていません。\n"
                          "ファイル名を変えてから選び直してください。\n\n" + body,
                          QMessageBox.Ok, self)
        if len(lines) > _DUP_PREVIEW:
            box.setDetailedText("\n".join(lines))
        box.exec_()
```

- `critical` ではなく `Warning` にする。失敗ではなく操作のやり直しを促す場面である
- `from core.tree_store import (...)` に `find_duplicate_sources` を足す
  （`DuplicateSourceNameError` は `except Exception` に任せるので import しない）
- 冒頭の関数一覧コメントに `MistApp._warn_duplicate_sources` を追記する

### 4.3 `docs/data_structure_v3.md`

§10.1 インポートの手順の**手順 1 の前**に、検査を 1 項足す。

> 0. 目録の既存ソース名、および今回の入力どうしで、**拡張子を落として大文字小文字を
>    無視した名前**が衝突しないことを確かめる。1 件でも衝突すれば、rev を採番する前に
>    中止する（1 ファイルも書かない）

そのうえで、**これは不変条件ではない**ことを明記する。
このガードより前に作られたプロジェクトには同名のソースが 2 行入り得るので、
`check_refs` や起動時の検証に足してはいけない（足すと既存プロジェクトが開けなくなる）。

### 4.4 `CLAUDE.md`

"Import LAS" の段落（255 行付近）に 1〜2 文足す。判定キーと「全件中止」であること、
そして UI 側で先に検査していること。`README.md` は v3 改修前の記述のままなので**触らない**。

---

## 5. テスト

`tests/test_tree_store.py` の `test_import_las_files_*` の直後に節を作って追記する。
既存の 104 件は 1 件も書き換えない。`built_project` フィクスチャのソース名は
`a.las` / `b.las` なので、そのまま衝突相手に使える。

### 5.1 純関数（`Catalog` を作らずに書ける）

| テスト | 確認すること |
|---|---|
| `test_source_name_key_ignores_extension_and_case` | `a.las` / `A.LAZ` / `a` が同じキーになる |
| `test_find_duplicate_sources_returns_empty_for_all_new_names` | 衝突が無ければ空リスト |
| `test_find_duplicate_sources_detects_a_name_in_the_catalog` | `in_catalog` が真で、`conflict` が目録側の名前 |
| `test_find_duplicate_sources_detects_duplicates_within_the_batch` | 別フォルダの同名 2 件 → 2 件目だけが報告され、`in_catalog` が偽 |
| `test_find_duplicate_sources_reports_every_occurrence_after_the_first` | 同名 3 件 → 2 件報告され、どちらも 1 件目を指す |
| `test_find_duplicate_sources_keeps_input_order` | 報告の順が入力順 |
| `test_find_duplicate_sources_tolerates_a_catalog_that_already_has_duplicates` | 目録側に同名 2 行があっても例外にならず、新しい名前はちゃんと通る |

### 5.2 インポート経路

| テスト | 確認すること |
|---|---|
| `test_import_rejects_a_name_already_in_the_catalog` | `a.las` を再インポート → `DuplicateSourceNameError` |
| `test_import_rejects_a_different_extension_or_case` | `A.laz` → 同じく拒否 |
| `test_import_rejects_duplicates_within_one_batch` | フォルダ違いの `p.las` 2 本 → 拒否 |
| `test_import_writes_nothing_when_rejected` | **重要**。`meta.sources` / `next_source_id` / `meta.rev` が不変、`ps.load_pointer(folder).rev` が不変、`revs/` のファイル数が不変、`raw/Sources/0003/` が存在しない |
| `test_import_rejects_the_whole_batch` | 新しい名前 1 本＋重複 1 本 → 新しい方も入らない |
| `test_import_after_a_rolled_back_import_still_works` | §2.6 の確認。失敗したインポートの直後に同じファイルを入れ直せる（幽霊の名前が残っていない） |

---

## 6. 検討して却下した案

| 案 | 却下理由 |
|---|---|
| 重複だけスキップして残りをインポートする | 1 回の操作で「入ったもの・入らなかったもの」が混ざった世代が 1 つ残る。後から目録を見ても、入らなかったファイルの痕跡がどこにも無い。v3 の「1 操作＝1 世代＝全部入るか全部入らないか」という性質を崩す |
| 確認ダイアログで「中止／重複を除いて続行」を選ばせる | UI が 1 本増えるうえ、選んだ結果が上と同じ中途半端な世代になる。弾くだけにする |
| `path.name` をそのまま（拡張子込みで）比較する | `a.las` と `a.laz` が両方入り、エクスポートで `sources/a.las` が黙って上書きされる（§2.2） |
| 大文字小文字を区別する | Windows では `a.las` と `A.las` が同じフォルダに共存できないのに、目録の上では別物として 2 行並ぶ。エクスポート先でも衝突する |
| フルパスで比較する | 防げるのは「まったく同じファイルの二重インポート」だけ。目録はフォルダを覚えないので（§2.1）、別フォルダの同名は依然として区別不能なまま残る |
| 内容（点数・bbox・ハッシュ）で同一性を判定する | `xyz.npy` や LAS 本体を読むことになり、「インポート前の軽い検査」でなくなる。そもそも今回の目的は**名前の衝突**を防ぐことであって、同一データの重複登録を防ぐことではない |
| 自動リネーム（`a.las` → `a_1.las` にして入れる） | 目録の `name` と実ファイル名が食い違う前提が新しく生まれ、エクスポートのファイル名も勝手に変わる。黙って名前を変える方が事故が大きい |
| インポート時に改名できるダイアログを出す | ソースの rename が現状存在しないため、`SourceEntry.name` が入力値になる経路をここだけに作ることになる。永続層の説明が増えるので §8 送り |
| 目録に「ソース名は一意」という不変条件を足し、`check_refs` や起動時検証で確かめる | このガードより前に作られたプロジェクトには同名が入り得る。**既存プロジェクトが開けなくなる**。インポート時のガードに留める（§4.3） |
| `TreeStore.add_source` で検査する | ループの中から呼ばれるので、弾けるのは 1 本目を書いた後。「全件中止」にならない |
| 検査を `main.py` だけに置く | `TreeStore` を直接使う経路（テスト・将来のバッチ処理）で素通りになる。core を最後の砦にして、UI は体験のために先回りするだけにする（§4.2） |
| `core/` に新しいモジュール（`core/source_names.py` など）を作る | 関数 2 つ・数十行で、`tree_store.py` の他の部分に依存しない。`core/adjacency.py` を分けたときのような分量ではない |

---

## 7. 手動確認

1. 新規プロジェクトに `plot_a.las` をインポート → 成功（行が 1 つ増える）
2. 同じ `plot_a.las` をもう一度 → 「インポートを中止しました」。
   **プロジェクトパネルの行が増えず、`revs/` の目録も増えていない**
3. `plot_a.laz`（中身は別物）を選ぶ → 拡張子違いでも弾かれる
4. `PLOT_A.las` を選ぶ → 大小違いでも弾かれる
5. 新しい `plot_c.las` と重複する `plot_a.las` を同時に選ぶ
   → **`plot_c` も入らない**（全件中止）
6. フォルダ 1 の `p.las` とフォルダ 2 の `p.las` を同時に選ぶ
   → 「今回選択した p.las と同名です」と出る
7. 重複を 15 件作って選ぶ → 本文は 10 件＋「ほか 5 件」、［詳細］で全件見られる
8. 重複していない複数ファイルのインポートが従来どおり 1 世代で入る
9. インポートの途中で強制終了 → 再起動して同じファイルを選び直すと**通る**（§2.6）。
   `raw/` の残骸も従来どおり回収される
10. このガードより前に作った、同名ソースが 2 行あるプロジェクトを開く → **開ける**。
    そこへ 3 本目の同名を足そうとすると弾かれる
11. 未保存の変更がある状態で同名をインポート → 未保存ガード（既存）が先に出る

---

## 8. 将来の余地（今回はやらない）

- **ソース名のリネーム（`rename_source`）。** `rename_tree` と同じく目録だけを書き換えれば
  済む（npy に触らない、v3 §5.6）。入れるなら、リネーム後の名前にも §3.1 の同じキーで
  一意性の検査をかけること。これが入って初めて「同名で弾かれたときに、アプリの中で
  直して入れ直す」道ができる
- インポート時の改名ダイアログ（§6）
- **個体名の一意性。** `rename_tree` は現在まったく検査していないので、同名の個体を
  いくつでも作れる。エクスポートは `trees/<name>.las` を書くため、ソースとまったく
  同じ上書き事故が起きる。今回はスコープ外だが、同じキーで同じ検査を掛ければ塞がる
- ファイル名の Unicode 正規化（NFC）。現状は Windows 運用のみで NFD のファイル名が
  入る経路が無く、正規化を足すと「目録の `name` とキーの対応」の説明が 1 つ増える

---

## 9. 実装プロンプト

> `dev_20260904` の作業ツリーで、`docs/duplicate_source_plan.md` に沿って
> 「同名のソースファイルをインポートできないようにする」を実装してください。
>
> 1. `core/tree_store.py` に `DuplicateSource` / `source_name_key` /
>    `find_duplicate_sources` / `DuplicateSourceNameError` を追加する（§3・§4.1）。
>    2 つの関数は `TreeStore` に依存しない純関数にすること。
>    目録側に既に同名が 2 行あっても例外にならないこと（`setdefault` で組む）。
> 2. `TreeStore.import_las_files` の**未保存ガードの直後・rev の採番より前**に
>    検査を足す（§4.1 の 3）。既存の処理順は変えない。docstring も更新する。
> 3. `main.py` の `_on_import_las` で、**進捗ダイアログを出す前に**検査して
>    `_warn_duplicate_sources` を呼ぶ（§4.2）。既存の `except Exception` は残す。
> 4. `tests/test_tree_store.py` に §5 のテストを追記する。
>    既存のテストは 1 件も書き換えないこと。
> 5. `docs/data_structure_v3.md` §10.1 に手順 0 を足し、**これは不変条件ではない**
>    （既存プロジェクトには同名があり得るので検証に足さない）ことを明記する（§4.3）。
> 6. `CLAUDE.md` の "Import LAS" の段落を更新する（§4.4）。`README.md` は触らない。
>
> 各ファイル冒頭の関数一覧コメントはこのリポジトリの慣習なので、追加した関数
> （`source_name_key` / `find_duplicate_sources` / `MistApp._warn_duplicate_sources`）を
> 必ず反映すること。
> 終わったら `pytest tests/ -q` を実行し、件数と結果を報告すること。
> コミットはしないこと。
