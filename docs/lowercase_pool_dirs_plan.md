# プロジェクト内のディレクトリ名 `Sources` / `Trees` を小文字にする（既存プロジェクトはそのまま読む）

`core/project_store.py` はプロジェクトフォルダの中に
`raw/Sources/`・`data/Sources/`・`data/Trees/` を作る（定数 `SOURCES_DIRNAME` / `TREES_DIRNAME`、
`core/project_store.py` 88〜89 行目）。この 3 つを **`raw/sources/`・`data/sources/`・`data/trees/`**
に変える。`project.json`・`revs/`・`raw/`・`data/` の 4 つは既に小文字で、
LAS エクスポートの出力先も既に `sources/` と `trees/`（`main.py` 827・847 行目）なので、
大文字なのはこの 2 つだけである。

既存のプロジェクトは**ディスク上を一切書き換えない**。パス解決の 1 か所で
「小文字のディレクトリが無く、大文字のディレクトリがあればそちらを使う」という
フォールバックを持ち、大文字で作られたプロジェクトは大文字のまま読み書きを続ける。

- 対象ブランチ: 作業ツリーで直接編集し、コミットは人間が行う
- **保存形式（`project.json` / 目録 `revs/<rev>.json` の中身 / `.npy` の内容）は 1 バイトも変わらない。**
  変わるのはディレクトリの綴りだけで、`json_version` は 3 のまま上げない
- **移行スクリプトもリネームも行わない。** 既存プロジェクトを開いて保存しても、
  そのプロジェクトのディレクトリ名は大文字のまま
- **変更は `core/project_store.py` の 1 ファイルに閉じる。**
  `core/tree_store.py`・`main.py`・`ui/` はディレクトリ名を 1 か所も持っていない（§2.2）
- 見た目と操作は変わらない

---

## 1. 決定事項

| 項目 | 決定 |
|---|---|
| 小文字にする範囲 | `data/sources`・`data/trees`・**`raw/sources` も含めて全部**。定数 2 つを書き換える |
| 既存プロジェクト | **参照時に大文字へフォールバック**（リネーム移行はしない）。既存プロジェクトのディスク上の中身は一切変えない |
| 書き込み先 | フォールバックは読み書きの区別なく同じ 1 か所で効く。既存の大文字プロジェクトへの保存・インポートは**大文字側へ書き続ける**（1 つのプロジェクトが 2 つの綴りに分裂しない） |
| 判定の単位 | プールのディレクトリ（`data/sources`・`data/trees`・`raw/sources`）ごとに独立（§3.3） |
| 直す場所 | `core/project_store.py` の定数 2 つ、新規の private ヘルパ 4 つ、既存のパス解決 3 つ、`collect_garbage` の 3 か所 |
| 検証の範囲 | `tests/` の更新と新規テスト、`docs/data_structure_v3.md`、`CLAUDE.md` |

ユーザーが選んだのは上の 3 行（範囲・既存の扱い・検証範囲）。
「判定の単位」だけはこの手順書で決めた（根拠は §3.3、却下案は §5）。異存があれば §3.3 を先に読むこと。

---

## 2. 現状の構造（コードで確認した事実）

### 2.1 ディレクトリ名を決めている場所は定数 2 つだけ

```python
# core/project_store.py 84〜89 行目
PROJECT_JSON_NAME = "project.json"
RAW_DIRNAME = "raw"
DATA_DIRNAME = "data"
REVS_DIRNAME = "revs"
SOURCES_DIRNAME = "Sources"
TREES_DIRNAME = "Trees"
```

リポジトリ全体で `SOURCES_DIRNAME` / `TREES_DIRNAME` を参照しているのは
`core/project_store.py` の 6 行だけである（202・206・210・723・741・760 行目）。
`core/tree_store.py`・`main.py`・`ui/*.py` はこれらの定数も文字列 `"Sources"` / `"Trees"` も
持っていない（`grep -rn "SOURCES_DIRNAME\|TREES_DIRNAME" core ui main.py` で確認）。
モジュール冒頭の docstring が宣言しているとおり、
**プロジェクトフォルダを読み書きする唯一のモジュール**という約束がここで効いている。

### 2.2 ディスクに触る経路は必ず 3 つの private ヘルパを通る

```python
# 200〜222 行目
def raw_xyz_path(folder, source_id) -> Path:
    return Path(folder) / RAW_DIRNAME / SOURCES_DIRNAME / _source_id_dirname(source_id) / "xyz.npy"

def _source_data_dir(folder, source_id, rev) -> Path:
    return Path(folder) / DATA_DIRNAME / SOURCES_DIRNAME / _source_id_dirname(source_id) / rev

def _tree_data_dir(folder, tree_id, rev) -> Path:
    return Path(folder) / DATA_DIRNAME / TREES_DIRNAME / _tree_id_dirname(tree_id) / rev
```

この 3 つの上に公開 API が乗っている。

| 公開 API | 経由するヘルパ | 行 |
|---|---|---|
| `raw_xyz_path` / `load_source_xyz` | （自身） | 200 / 488 |
| `assignment_path` / `load_source_assignment` / `write_source_assignment` | `_source_data_dir` | 213 / 494 / 501 |
| `tree_dir` / `load_tree_arrays` / `write_tree_arrays` | `_tree_data_dir` | 219 / 515 / 526 |
| `check_refs` | 上の 3 つ（自前のパス組み立ては無い、641 行目〜） | 641 |
| `import_las_to_npy` | `raw_xyz_path` と `write_source_assignment` | 552 |

`import_las_to_npy` は「中断したインポートの残骸を削除してから書く」ために
`xyz_path.parent`（＝ `raw/Sources/<sid>/`）を `shutil.rmtree` するが、
このパスも `raw_xyz_path` から取っている（593 行目）。**自前で組み立てている箇所は無い。**

### 2.3 ディレクトリを実際に作るのは `mkdir(parents=True)` の 2 か所

- `_write_new_npy`（`path.parent.mkdir(parents=True, exist_ok=True)`）
- `import_las_to_npy`（`xyz_path.parent.mkdir(parents=True, exist_ok=True)`、595 行目）

どちらも**渡されたパスの親を作るだけ**で、`data/` や `raw/` を先に作る初期化処理は無い。
つまり `New Project` の時点では `project.json` と `revs/` しか無く、
`data/sources/` や `raw/sources/` は**最初の LAS インポートで初めて生まれる**
（`main.py` `_on_new_project` 349〜409 行目はフォルダを `mkdir` するだけ、
最初のコミットは `TreeStore.open` の「目録も無い」枝が `empty_catalog` → `commit_catalog` で行う）。

→ 「プロジェクト作成時に小文字にする」の実体は「**最初に書くときに小文字で作る**」である。
専用の初期化コードを足す必要は無い。

### 2.4 親ディレクトリを走査するのは `collect_garbage` だけ

```python
# 723・741・760 行目
sources_data_dir = folder / DATA_DIRNAME / SOURCES_DIRNAME
trees_data_dir   = folder / DATA_DIRNAME / TREES_DIRNAME
raw_sources_dir  = folder / RAW_DIRNAME  / SOURCES_DIRNAME
```

いずれも `is_dir()` を見てから `iterdir()` する。ここを直し忘れると、
**既存プロジェクトでゴミ回収が黙って何もしなくなる**（`data/sources` が無いので
`is_dir()` が False → 古い版が永久に残る）。エラーにならない分たちが悪い。

### 2.5 Windows は大小を区別しない

NTFS は既定で大小を区別しない（区別するのは名前を「保存する」ときだけ）。
したがって既存の大文字プロジェクトに対して定数だけ小文字に変えても、
**Windows 上では今日も明日も動いてしまう**。壊れるのは
ネットワーク共有・Linux・WSL・大小を区別する設定の NTFS に置いた場合である。
フォールバックはそのための保険であり、同時に
「アプリが見ているパス文字列と、エクスプローラが表示する名前を一致させない」ための妥協でもある（§6-1）。

**この性質はテストにも効く。** 既存テストは `folder / "data" / "Sources" / "0002"` を
直書きしている（`tests/test_project_store.py` 200・201・212・213・218・302・311・313 行目）。
定数を小文字にしても、これらは **Windows では通り続ける**。
通るからといって直っている証拠にはならないので、§7 で綴りに依存しない形へ書き換える。

なお `tests/test_project_store.py` 454・499 行目は既に `ps._source_data_dir(...)` を
呼んでおり、こちらは何もしなくても正しいままになる（テストが private ヘルパを
呼ぶこと自体はこのリポジトリの既存の流儀である。`tests/test_atomic_write.py` も同様）。

### 2.6 綴りを目録に書く場所は無い

`revs/<rev>.json` が持つのは `ref`（rev ID）だけで、パスも綴りも持たない
（`_catalog_to_dict` 366 行目〜、`docs/data_structure_v3.md` §4.2）。
綴りの判断材料はディスクの実体しか無い。

---

## 3. 設計

### 3.1 綴りの解決は 1 か所に置く

```python
def _pool_dir(parent: Path, name: str, legacy: str) -> Path:
    path = parent / name
    if not path.exists():
        legacy_path = parent / legacy
        if legacy_path.is_dir():
            return legacy_path
    return path
```

- 小文字があればそれ（新しいプロジェクト、および大小を区別しない FS 上の既存プロジェクト）
- 小文字が無く大文字のディレクトリがあればそれ（大小を区別する FS 上の既存プロジェクト）
- どちらも無ければ小文字（＝これから作る。新規プロジェクトの最初の書き込み）

`legacy_path` 側だけ `is_dir()` にしてあるのは、`Sources` という**ファイル**が
たまたま置かれている場合にそれをディレクトリとして掴まないため。
`path` 側が `exists()` なのは、`data/sources` がファイルだった場合は
現行と同じく `mkdir` で例外にしたいから（壊れたフォルダを静かに別の場所へ迂回させない）。

### 3.2 フォールバックは読みと書きの両方に効く

`_pool_dir` はパス解決の入口に置くので、読み（`load_*`・`check_refs`）と
書き（`write_*`・`import_las_to_npy`）と掃除（`collect_garbage`）が同じ答えを得る。

「読みだけ大文字を見る」にすると、**既存プロジェクトを保存した瞬間に
`data/Sources`（古い版）と `data/sources`（新しい版）に分裂する**。
目録は `ref` でしか版を指さないので、分裂した側の版は
`check_refs` が「存在しない」と言い出すか、ゴミ回収が片方を見落とすかのどちらかになる。
読み書きで同じ判定を使うことは、この機能の正しさの中心である。

### 3.3 判定はプールのディレクトリごとに独立に行う

`data/sources`・`data/trees`・`raw/sources` の 3 つを、それぞれ独立に判定する。
プロジェクト全体で「このプロジェクトは大文字」と 1 つに決めることはしない。

理由は、判定材料がそのディレクトリ自身の存在だけで閉じているから。
「`raw/Sources` があるからこのプロジェクトは大文字だ、よってまだ存在しない
`data/Trees` も大文字で作る」は、**まだ無いものの名前を他人の存在から推測する**ことになり、
推測が外れたときの壊れ方（片方だけ違う綴りで作られ、しかも `exists()` では気付けない）が読みにくい。

代償は、**個体をまだ 1 本も保存していない既存プロジェクト**で綴りが混ざること。
`data/Sources`（既存）と `data/trees`（今日作られる）が並ぶ。
どちらも `_pool_dir` が正しく解決するので機能には影響しないが、
フォルダを開いた人には不揃いに見える。これは §6-2 の妥協として受け入れる。

### 3.4 大小を区別しない FS（Windows）での意味

既存の大文字プロジェクトに対して、Windows では `(data/"sources").exists()` が
**True を返す**（`data/Sources` に当たる）。したがって `_pool_dir` は小文字の綴りを返し、
その `Path` は既存の `Sources` ディレクトリを指す。`mkdir(exist_ok=True)` も
新しいディレクトリを作らず既存のものを使う。**動作は正しく、ディスクは変わらない。**

違いが出るのは表示だけで、`check_refs` が返すパス文字列やエラーメッセージが
`...\data\sources\0001\...` となり、エクスプローラの `Sources` と綴りが食い違う（§6-1）。

**この段落は Windows の一般的な挙動に基づく記述であり、実機では未確認。**
§8 の手動確認 2・3 で確かめること。

### 3.5 コスト

パス解決 1 回につき `stat` が 1〜2 回増える。クラウド（Linux）での計測:

| 経路 | 1 回あたり |
|---|---:|
| 小文字が存在（`exists()` 1 回で確定） | 5.8 µs |
| 小文字が無く大文字へフォールバック（`exists()` + `is_dir()`） | 10.6 µs |

**クラウド計測であり実機（NTFS）ではない。** 呼ばれる回数は
保存 1 回あたり「dirty な個体数 + dirty なソース数」、
プロジェクトを開くとき `check_refs` で「ソース数 × 2 + 個体数」。
個体 200 本・ソース 10 本なら 420 回で 4 ms 程度。NTFS が数倍遅くても問題にならない規模である。

キャッシュは持たない。フォルダを開いている間に人が手でリネームする場合や、
テストが同じプロセスで複数のプロジェクトを作る場合に、
キャッシュの無効化という新しい正しさの条件を増やしたくないため。

---

## 4. 実装（`core/project_store.py` のみ）

### 4.1 定数（84〜89 行目）

```python
PROJECT_JSON_NAME = "project.json"
RAW_DIRNAME = "raw"
DATA_DIRNAME = "data"
REVS_DIRNAME = "revs"
SOURCES_DIRNAME = "sources"
TREES_DIRNAME = "trees"
LEGACY_SOURCES_DIRNAME = "Sources"
LEGACY_TREES_DIRNAME = "Trees"
"""json_version:3 の途中まで使っていた大文字の綴り。既存プロジェクトを読むためだけに残す。

新しく作るディレクトリは必ず小文字。大文字のディレクトリを小文字へ改名することは
**しない**（既存プロジェクトのディスク上の中身はこの変更で 1 バイトも変わらない）。
綴りの解決は `_pool_dir` に閉じている。
"""
```

### 4.2 パス解決（196〜222 行目を置き換える）

`_tree_id_dirname` の直後、`raw_xyz_path` の手前に 4 つ足す。

```python
def _pool_dir(parent: Path, name: str, legacy: str) -> Path:
    """`parent/name` を返す。ただしそれが無く `parent/legacy` があればそちらを返す。

    ディレクトリ名は小文字（`sources` / `trees`）が正だが、それ以前に作られた
    プロジェクトは大文字（`Sources` / `Trees`）で作られている。既存プロジェクトを
    改名せずに読み書きし続けるための唯一の分岐点であり、**読み・書き・ゴミ回収が
    同じ答えを得る**ことがこの関数を 1 つにしてある理由である。
    読みだけ大文字を見ると、保存した瞬間に 1 つのプロジェクトが 2 つの綴りへ
    分裂し、目録の `ref` が指す版をゴミ回収が見落とす。

    判定はこのディレクトリ自身の存在だけで閉じており、プロジェクト全体で
    綴りを 1 つに揃えることはしない（個体をまだ保存していない既存プロジェクトでは
    `data/Sources` と `data/trees` が並び得る。どちらも正しく解決される）。

    大小を区別しない FS（Windows の既定の NTFS）では、既存プロジェクトでも
    `parent/name` の `exists()` が True になるため小文字の綴りが返るが、
    その `Path` は既存の大文字ディレクトリを指す。動作は同じで、
    表示上の綴りだけが実体と食い違う。

    `legacy` 側だけ `is_dir()` なのは、`Sources` という名前のファイルを
    ディレクトリとして掴まないため。`name` 側を `exists()` にしてあるのは、
    `sources` がファイルだった場合に現行どおり `mkdir` で失敗させるため
    （壊れたフォルダを静かに別の場所へ迂回させない）。
    """
    path = parent / name
    if not path.exists():
        legacy_path = parent / legacy
        if legacy_path.is_dir():
            return legacy_path
    return path


def _raw_sources_dir(folder: str | Path) -> Path:
    """raw/sources/（無ければ raw/Sources/）。"""
    return _pool_dir(Path(folder) / RAW_DIRNAME, SOURCES_DIRNAME, LEGACY_SOURCES_DIRNAME)


def _data_sources_dir(folder: str | Path) -> Path:
    """data/sources/（無ければ data/Sources/）。"""
    return _pool_dir(Path(folder) / DATA_DIRNAME, SOURCES_DIRNAME, LEGACY_SOURCES_DIRNAME)


def _data_trees_dir(folder: str | Path) -> Path:
    """data/trees/（無ければ data/Trees/）。"""
    return _pool_dir(Path(folder) / DATA_DIRNAME, TREES_DIRNAME, LEGACY_TREES_DIRNAME)
```

既存の 3 つはこう変わる（docstring の `Sources` / `Trees` も小文字にし、
「無ければ大文字」を添える）。

```python
def raw_xyz_path(folder: str | Path, source_id: int) -> Path:
    """raw/sources/<sid>/xyz.npy （不変・版を持たない）。既存プロジェクトでは raw/Sources/。"""
    return _raw_sources_dir(folder) / _source_id_dirname(source_id) / "xyz.npy"


def _source_data_dir(folder: str | Path, source_id: int, rev: str) -> Path:
    return _data_sources_dir(folder) / _source_id_dirname(source_id) / rev


def _tree_data_dir(folder: str | Path, tree_id: int, rev: str) -> Path:
    return _data_trees_dir(folder) / _tree_id_dirname(tree_id) / rev
```

`assignment_path`（213）と `tree_dir`（219）は**本体を変えない**。docstring の
`data/Sources/...` / `data/Trees/...` の表記だけ小文字にする。

### 4.3 `collect_garbage`（723・741・760 行目）

```python
sources_data_dir = _data_sources_dir(folder)   # 723 行目
trees_data_dir   = _data_trees_dir(folder)     # 741 行目
raw_sources_dir  = _raw_sources_dir(folder)    # 760 行目
```

以降の `is_dir()` / `iterdir()` / `_rmtree_ignore_errors` はそのまま。
**ここを直し忘れると既存プロジェクトでゴミ回収が黙って無効になる**（§2.4）。

### 4.4 モジュール冒頭の docstring（10〜22 行目・34〜36 行目）

構造図の `Sources` / `Trees` を小文字にし、`[パス解決（§4.3）]` の 3 行の説明も直す。
構造図の下に 1 段落足す:

```
ディレクトリ名は小文字（`raw/sources`・`data/sources`・`data/trees`）。それ以前に
作られたプロジェクトは大文字（`Sources` / `Trees`）で、そちらは改名せずそのまま
読み書きを続ける（`_pool_dir`）。新しく作るのは常に小文字。
```

### 4.5 変えないもの

- `load_pointer` / `write_pointer` / `find_latest_rev` / `looks_like_project` /
  `is_valid_project_name` / `_revs_path` / `_pointer_path` / `_atomic_write_json` /
  `_write_new_npy` — ディレクトリ名に触れない
- `PROJECT_JSON_VERSION`（3 のまま）。綴りは目録にも `project.json` にも書かれておらず、
  **古い MIST が新しいプロジェクトを開けない**という非互換は生じない
  （古い MIST は `data/sources` を「無い」と言うが、それは目録の参照が見つからない
  `ProjectRefsMissingError` になるだけで、形式エラーとは別の話）
- `core/tree_store.py`・`main.py`・`ui/*.py` — 1 行も変えない
- LAS エクスポートの出力先（`main.py` 827・847 行目、既に `sources/` と `trees/`）

---

## 5. 却下した案

| 案 | 却下の理由 |
|---|---|
| 開くときに `Sources` → `sources` へリネームして移行する | **ユーザー判断で却下**。加えて、既存プロジェクトを書き換える経路をアプリに持たせることになる。v3 は「`project.json` の置換 1 回だけがコミット点」（§5.2 手順 5）で成り立っており、リネームはそこに乗らない。途中で落ちれば `data/Sources` と `data/sources` に分裂し、目録の `ref` が指す版が両側に散らばる |
| プロジェクト単位で綴りを 1 つに決める（`raw/Sources` があれば全部大文字） | 1 つのプロジェクト内で綴りが混ざらない利点はあるが、**まだ存在しないディレクトリの名前を他のディレクトリの存在から推測する**ことになる。判定が 3 スタットに増え、外れたときに `exists()` では気付けない。§3.3 |
| 読み込み専用の互換パスを別関数で用意する | 分岐が読みと書きの 2 か所に増え、「書くときはどちらへ」に別の答えが要る。§3.2 の分裂がそのまま起きる |
| 綴りを `project.json` か目録に書く | 目録は「世代の完全な状態」であって配置の設定ではない（§4.2）。既存プロジェクトの目録には書かれていないので、結局ディスクを見る必要がある。1 つの事実に 2 つの持ち場を作るだけ |
| `os.scandir` で実際の綴りを引いて `Path` に反映する（大小無視 FS でも実名を得る） | `exists()` 1 回で済む判定に走査を足すことになる。得られるのはエラーメッセージの見た目の一致だけ（§6-1） |
| 定数を `Path` 型にして `SOURCES_DIR = Path("sources")` のように持つ | 呼び出し側は変わらず、フォールバックの置き場所の問題は何も解決しない |
| `json_version` を 4 に上げる | データの読み方は 1 つも変わらない。上げると既存プロジェクトが `UnsupportedProjectVersionError` で開けなくなる（§8 は「3 以外は拒否」） |

---

## 6. 意図的な妥協

1. **大小を区別しない FS では、既存プロジェクトでもアプリは小文字の綴りを持つ。**
   指すディレクトリは同じなので動作は正しいが、`check_refs` の戻り値や
   エラーメッセージが `data\sources\...` と出て、エクスプローラの `Sources` と食い違う。
   実名を引くには `scandir` が要る（§5）。見た目のためにそこまではしない。
2. **1 つのプロジェクト内で綴りが混ざり得る。** 個体をまだ 1 本も保存していない
   既存プロジェクトで `data/Sources` と `data/trees` が並ぶ。機能には影響しない（§3.3）。
3. **パス解決に `stat` が 1〜2 回増える。** 保存とオープンで数百回、Linux 計測で数 ms（§3.5）。
4. **`data/Sources` がファイルとして存在するような壊れたフォルダは扱わない。**
   `is_dir()` で弾いて小文字側へ行き、`mkdir` が失敗する。現行と同じ壊れ方。
5. **既存プロジェクトの綴りを小文字へ揃える手段をアプリは提供しない。**
   揃えたい人はアプリを閉じてからエクスプローラで改名する（それで正しく動く。
   §8 の手動確認 8）。

---

## 7. テスト

`.venv/Scripts/python.exe -m pytest tests/ -q` が全部通ること。`QApplication` は立てない。

### 7.1 既存テストの修正（`tests/test_project_store.py`）

`folder / "data" / "Sources" / "0002"` 等の直書きを、綴りに依存しない形へ置き換える。
**Windows では直さなくても通ってしまう**（§2.5）ので、忘れずに直すこと。

| 行 | 現在 | 置き換え |
|---|---|---|
| 200 | `(folder / "data" / "Sources" / "0002").iterdir()` | `(ps._data_sources_dir(folder) / "0002").iterdir()` |
| 201 | `(folder / "data" / "Trees" / "0002").iterdir()` | `(ps._data_trees_dir(folder) / "0002").iterdir()` |
| 212 | 同 200 | 同上 |
| 213 | 同 201 | 同上 |
| 218 | `(folder / "data" / "Trees" / "0001").iterdir()` | `(ps._data_trees_dir(folder) / "0001").iterdir()` |
| 302 | 同 218 | 同上 |
| 311 | 同 201 | 同上 |
| 313 | `(folder / "data" / "Sources" / "0001").iterdir()` | `(ps._data_sources_dir(folder) / "0001").iterdir()` |

454・499 行目は既に `ps._source_data_dir(...)` なので変更不要。
`tests/conftest.py` 42 行目と `tests/test_las_import.py` 3〜4 行目の docstring の
`raw/Sources` 表記も小文字に直す（コードは `ps.raw_xyz_path` 経由なので動作には影響しない）。

### 7.2 新規テスト（`tests/test_project_store.py` の末尾に 1 節を足す）

ヘルパを 2 つ置く。

```python
def _rename_to_legacy(folder: Path) -> None:
    """小文字で作られたプロジェクトを、大文字で作られた既存プロジェクトの形にする。"""
    for parent, lower, upper in (
        (folder / "raw",  "sources", "Sources"),
        (folder / "data", "sources", "Sources"),
        (folder / "data", "trees",   "Trees"),
    ):
        src = parent / lower
        if src.is_dir():
            src.rename(parent / upper)


def _case_sensitive(tmp_path: Path) -> bool:
    d = tmp_path / "_cs_probe"
    d.mkdir()
    return not (tmp_path / "_CS_PROBE").exists()
```

| # | テスト | 内容 |
|---|---|---|
| 1 | `test_new_project_creates_lowercase_dirs` | `_make_synthetic_project` の後、`{p.name for p in (folder/"data").iterdir()} == {"sources","trees"}` かつ `{p.name for p in (folder/"raw").iterdir()} == {"sources"}`。`iterdir()` はディスク上の実名を返すので、**大小を区別しない FS でも小文字で作られたことの証拠になる**。これが本命 |
| 2 | `test_legacy_uppercase_project_is_readable` | `_make_synthetic_project` → `_rename_to_legacy` → `load_pointer` / `load_catalog` → `load_source_xyz`・`load_source_assignment`・`load_tree_arrays` が元の配列と一致。`check_refs(folder, cat) == []` |
| 3 | `test_saving_into_legacy_project_stays_uppercase` | 2 の続きで `_save(..., dirty_trees={1: ...})`。`{p.name for p in (folder/"data").iterdir()} == {"Sources","Trees"}`（小文字のディレクトリが**増えていない**）。新しい版が `ps._data_trees_dir(folder)/"0001"/cat2.rev` にある |
| 4 | `test_garbage_collection_works_on_legacy_project` | 2 の続きで `_save` を 2 回（`run_gc=True`）。`ps._data_trees_dir(folder)/"0001"` の版が 2 つだけになり、最初の世代の版が消えていること。**§2.4 の直し忘れを捕まえるのはこのテスト** |
| 5 | `test_import_las_into_legacy_project` | `tests/test_las_import.py`。プロジェクトを作って `_rename_to_legacy` した後に `import_las_to_npy` で 2 本目を追加 → `raw/Sources/0002/xyz.npy` ができ、`(folder/"raw")` の直下に `sources` が増えていないこと |
| 6 | `test_pool_dir_prefers_lowercase_when_both_exist` | `_pool_dir` の単体テスト。両方あれば小文字、大文字だけなら大文字、どちらも無ければ小文字、大文字が**ファイル**なら小文字。両方あるケースは `if not _case_sensitive(tmp_path): pytest.skip(...)` で大小無視 FS では飛ばす |
| 7 | `test_check_refs_on_legacy_project_reports_missing` | 2 の後に `ps._data_trees_dir(folder)` 配下の 1 ファイルを消し、`check_refs` がそのパスを返すこと（フォールバックが「存在しない」を「綴りが違う」と取り違えないことの確認） |

テスト 1 で `(folder/"data").iterdir()` を使うのがこの節の要点である。
`ps._data_sources_dir(folder)` で確かめると、大小無視 FS では小文字の綴りが返って
「小文字で作られた」ように見えてしまい、何も検証しないテストになる。

---

## 8. 手動確認（実機でのみ確かめられる項目）

1. **新規** — New Project → Import LAS → 1 個体作って保存。エクスプローラで
   `raw\sources`・`data\sources`・`data\trees` が**小文字で**表示されること
2. **既存を開く** — 大文字で作られたプロジェクトを Open Project。
   ソース・個体の一覧とプレビューが今までどおりであること
3. **既存へ保存** — 2 のプロジェクトで個体を編集して保存。保存後、
   `data` の直下に `sources` / `trees` が**新しく増えていない**こと
   （増えていたら §3.2 が壊れている）
4. **既存でゴミ回収** — 2 のプロジェクトで 3 回保存し、`data\Trees\<tid>\` の中の
   版ディレクトリが 2 つだけになること（古い版が消えること）
5. **既存へインポート** — 2 のプロジェクトに LAS を追加。`raw\Sources\` 側に入ること
6. **既存でインポート中断からのやり直し** — 2 のプロジェクトでインポートを途中で止め、
   同じ LAS をもう一度インポート。`raw\Sources\<sid>\` の残骸が回収されて成功すること
   （§10.1 の経路。`raw_xyz_path` の `parent` を使うので綴りに追随しているはず）
7. **`project.json` を消して開く** — 2 のプロジェクトで `project.json` を消して Open。
   ポインタ再生成（§6.3）が働くこと（`revs/` は綴りを変えていないので影響しないはずだが、
   既存プロジェクト経路の回帰として見る）
8. **手で改名** — 2 のプロジェクトをアプリで閉じてから、エクスプローラで
   `Sources` → `sources`・`Trees` → `trees` に改名。開き直して今までどおり動くこと
   （揃えたい人の手段が実際にあることの確認。§6-5）
9. **New Project の拒否** — 既存プロジェクトのフォルダを New Project で選んで
   「既にプロジェクトです」と断られること（`looks_like_project` は無変更だが回帰確認）

---

## 9. 文書の更新

### 9.1 `docs/data_structure_v3.md`

- §2 の構造図（69・80・86 行目）
- §2 の表・本文（110・116・133〜137 行目）
- §4.2 の表（236・237・241 行目）
- §4.3 のパス解決（255〜257 行目）
- §5.2 手順（295・302 行目）
- §5.4 ゴミ回収（349・350・354 行目）
- §6.1 / §6.3（411・413・444〜446 行目）
- 不変条件 8（492 行目）
- §10.1 インポート（625・627・635・641・647 行目）

加えて §2 の構造図の直後に「綴りの後方互換」を 1 段落足す:

> ディレクトリ名は小文字。json_version:3 の途中まで `Sources` / `Trees` と
> 大文字で作っていたため、**小文字のディレクトリが無く大文字のディレクトリがあれば
> そちらを使う**（`project_store._pool_dir`）。改名も移行もしない。
> 新しく作るディレクトリは常に小文字で、読み・書き・ゴミ回収は同じ判定を共有する。

### 9.2 `CLAUDE.md`

- 755〜761 行目のディレクトリ構造図
- 767・773・780 行目（`raw/Sources` / `data/Sources` / `data/Trees` の説明）
- 820〜821 行目（LAS import）
- 843・847 行目（save の手順）
- 876・888〜891 行目（generational commit / garbage collection）
- 945・1005 行目（`dirty_trees` / `orphan_raw_source_ids`）
- 1388・1393 行目（export）

`**Old-format projects are not supported.**` の段落の近くに 1 段落足す:

> Directory spelling is lowercase (`raw/sources`, `data/sources`, `data/trees`).
> Projects created before this change use `Sources` / `Trees`; they are read and
> written in place, never renamed — `project_store._pool_dir` falls back to the
> uppercase name when the lowercase one is absent, and reads, writes and garbage
> collection all share that single decision. New directories are always lowercase.

### 9.3 `tests/` の docstring

`tests/conftest.py` 42 行目、`tests/test_las_import.py` 3〜4 行目、
`tests/test_project_store.py` 37 行目の `raw/Sources` 表記。

### 9.4 `README.md`（選択肢には挙げなかった）

91〜105 行目に同じ構造図がある。やるなら同時にやるのが安い。
`docs/data_structure.md`（v2 の文書）は触らない。

---

## 10. 将来の余地（今回はやらない）

- **綴りを揃える移行**：`Sources` → `sources` の改名を、アプリではなく
  `tools/` に置く 1 回きりのスクリプトとして用意する。アプリに書き換え経路を
  持たせない（§5）ままで、揃えたい人の手段になる。
- **`ID_DIR_WIDTH` 由来の `0001` 形式**：今回は触らない。
- **`revs` / `raw` / `data` の綴り**：既に小文字。

---

## 11. 実装プロンプト

> 作業ツリーで、`docs/lowercase_pool_dirs_plan.md` に沿って、プロジェクトフォルダの
> `Sources` / `Trees` ディレクトリを小文字（`sources` / `trees`）で作るように変え、
> 大文字で作られた既存プロジェクトはそのまま読み書きできるようにしてください。
> **既存プロジェクトを改名したり移行したりしないこと。**
> `project.json` と `revs/<rev>.json` の中身・`.npy` の内容・`PROJECT_JSON_VERSION`（3）は
> 1 バイトも変えないこと。`core/tree_store.py`・`main.py`・`ui/` は 1 行も変えないこと。
>
> 1. `core/project_store.py` の 84〜89 行目：`SOURCES_DIRNAME = "sources"`、
>    `TREES_DIRNAME = "trees"` に変え、`LEGACY_SOURCES_DIRNAME = "Sources"` と
>    `LEGACY_TREES_DIRNAME = "Trees"` を §4.1 の docstring つきで足す。
> 2. `_tree_id_dirname`（196 行目）の直後に、§4.2 の `_pool_dir`・`_raw_sources_dir`・
>    `_data_sources_dir`・`_data_trees_dir` を**docstring もそのまま**置く。
>    `_pool_dir` の docstring には、読み書きで同じ判定を使う理由（読みだけ大文字を見ると
>    保存時に綴りが分裂する）、プールごとに独立に判定すること、大小を区別しない FS での
>    挙動、`legacy` 側だけ `is_dir()` である理由を必ず残すこと。
> 3. `raw_xyz_path`（200）・`_source_data_dir`（205）・`_tree_data_dir`（209）の
>    本体を §4.2 のとおり新ヘルパ経由に置き換える。`assignment_path`（213）と
>    `tree_dir`（219）は**本体を変えず docstring の表記だけ**小文字にする。
> 4. `collect_garbage` の 723・741・760 行目を `_data_sources_dir(folder)` /
>    `_data_trees_dir(folder)` / `_raw_sources_dir(folder)` に置き換える。
>    **ここを直し忘れると既存プロジェクトでゴミ回収が黙って無効になる。**
>    以降の `is_dir()` / `iterdir()` / `_rmtree_ignore_errors` は変えないこと。
> 5. モジュール冒頭 docstring（10〜22 行目の構造図と 34〜36 行目のパス解決の説明）を
>    §4.4 のとおり更新し、綴りの後方互換の段落を足す。
> 6. `tests/test_project_store.py`：§7.1 の表のとおり 200・201・212・213・218・
>    302・311・313 行目の直書きを `ps._data_sources_dir` / `ps._data_trees_dir` 経由に
>    直す。454・499 行目は変えない。
> 7. `tests/test_project_store.py` の末尾に §7.2 の `_rename_to_legacy` /
>    `_case_sensitive` と、テスト 1・2・3・4・6・7 を足す。`tests/test_las_import.py` に
>    テスト 5 を足す。**テスト 1 は `(folder/"data").iterdir()` の実名で確かめること**
>    （`ps._data_sources_dir` で確かめると Windows では何も検証しないテストになる）。
>    テスト 6 の「両方ある」ケースは `_case_sensitive` が False なら `pytest.skip`。
>    **`QApplication` は立てないこと。**
>    `.venv/Scripts/python.exe -m pytest tests/ -q` が全部通ること。
> 8. 文書（§9）：`docs/data_structure_v3.md` と `CLAUDE.md` の該当行を小文字に直し、
>    それぞれ §9.1 / §9.2 の段落を足す。`tests/` の docstring（§9.3）も直す。
>    `README.md` 91〜105 行目の構造図も同時に直す。
>    `docs/data_structure.md`（v2）は**触らないこと**。それ以外の段落は書き替えないこと。
> 9. 最後に、変更したファイルの一覧と、§8 の手動確認のうちコードだけでは
>    確かめられない項目の番号を挙げてください。とくに項目 3（既存へ保存しても
>    小文字ディレクトリが増えないこと）と項目 4（既存でゴミ回収が効くこと）は
>    必ず挙げること。**コミットはしないこと**（人間が行う）。
