# MIST 開発者ガイド

MIST のコード構成と、プロジェクトフォルダの保存形式（json_version: 3）をまとめた文書。
配布物（setup.exe / zip）のビルドとリリースの手順は [配布手順](distribution.md) を参照。

前半はコード構成、後半の **§1〜§9 は保存形式の仕様**である。
コード中のコメントで `v3 §4.6` や `developer_guide.md §4.1` と書かれている参照は、
この文書の該当する節を指す。節を足したり消したりしたときは、コードとテストの参照も合わせて直すこと。

---

## コード構成

```txt
MIST/
├── main.py              # MistApp: シグナルを TreeStore / シーンへ配線する司令塔
├── crash_log.py         # 実行ごとのログファイル、excepthook、faulthandler
├── version.py           # リリースバージョン（__version__）の唯一の定義
├── packaging/           # PyInstaller spec、Inno Setup スクリプト、アイコン・ライセンス生成
├── core/                # GUI 非依存のデータ管理・ファイル I/O
│   ├── project_store.py # プロジェクトフォルダを読み書きする唯一のコード（§1〜§8）
│   ├── tree_store.py    # TreeStore: 未分類 / 個体の 2 プール、表示状態、未保存の編集
│   ├── las_io.py        # LAS エクスポート（xyz のみ）
│   ├── format_utils.py  # 表示用の整形、Height Clip バーの計算
│   ├── panel_metrics.py # 右パネルの値の列（Prog. / 点数 / 未分類点数 / 距離）
│   ├── adjacency.py     # 隣接ソース・個体の検索（目録の bbox のみ）
│   ├── object_table.py  # Advance テーブルの行データ
│   ├── cloud_distance.py # 点群間の最短距離（C2C）
│   ├── text_match.py    # Advance の名前検索
│   └── picking.py       # クリック位置に最も近い可視点
└── ui/                  # ユーザーインターフェース
    ├── startup_splash.py # 起動スプラッシュと QApplication の生成（重い import より前）
    ├── left_panel.py    # LeftPanel: ボタン類。シグナルを出すだけ
    ├── right_panel.py   # RightPanel: プロジェクト / ロード済みの 2 グループ、右クリックメニュー
    ├── project_tree.py  # プロジェクト一覧（QTreeView + QStandardItemModel）
    ├── loaded_tree.py   # ロード済み一覧（lock / eye / 色見本 / Name / 値 の 5 列）
    ├── scene.py         # PointCloudScene: Vispy の 3D ビュー、レイヤー + LOD、選択、投影
    ├── height_clip_bar.py # Edit 中に 3D ビュー上に浮かべる HeightClipBar
    ├── camera_fit.py    # ビュープリセット / Zoom to Fit / 軸コンパスの計算
    ├── axis_compass.py  # 3D ビュー右下の XYZ 軸表示
    ├── widgets.py       # 共通部品、アイコン読み込み
    ├── select_pane.py   # 見出しバー + 独立スクロールのリスト 1 ペイン
    └── *_dialog.py      # モーダルダイアログ（新規プロジェクト、エクスポート、隣接ロード、
                         # Advance テーブル、ロード済みテーブル）
```

メモリ上のモデルの要点:

- 未分類点と個体の点は、メモリ上では重複しない 2 つのプール（未分類プール / 個体プール）として扱う
- 個体は由来ソースの `source_id` / `local_id` を自分で持つため、
  **由来ソースをロードしなくても個体の分類をやり直したりエクスポートしたりできる**
- プロジェクトを開いた直後は `project.json` と現在の目録だけを読み、点群（`.npy`）は
  右クリックでロードするまでメモリに載らない（遅延ロード）

---

# 保存形式（json_version: 3）

永続層は**世代つきの参照方式**である。要点は次のとおり。

1. **オブジェクト単位のバージョン管理。** 編集されたソース・個体だけが新しい版として
   書かれ、変更のないものは前の版を参照し続ける（§1, §3）
2. **既存ファイルを一切書き換えない。** 保存はすべて「新しい名前のファイルを作る」
   だけで完結し、コミット点は `project.json` の置換 1 回のみ（§4）
3. **保存は自動。** 手動の「保存」操作は無く、個体を作成するたびにアプリが新しい世代を書く
4. **2 世代を保持する。** 現在の世代と 1 つ前の世代が常にディスク上に完全な形で残る（§4.3）
5. **後始末の失敗は無害。** 不要になった版を消せなくても、参照されないゴミが残るだけで
   次回に再試行される（§4.3）
6. **保存のコストは変更した量に比例する。** プロジェクトの規模には比例しない（§4.1）
7. **起動時の検証は「目録が指すファイルが実在するか」のみ。** 整合性検証・リペアの
   コマンドは無い（§5, §7.2）
8. **`json_version: 3` 以外のプロジェクトは開かない**（§7.1）

---

## 1. ディレクトリ構造

```
<project_folder>/
├── project.json                        # 現在の世代を指すポインタ。数百バイト
├── session/                            # 作業状態（§10）。世代管理の外、無くても開ける
│
├── raw/
│   └── sources/
│       ├── 0001/
│       │   └── xyz.npy                 # (N,3) float64  ★不変・版を持たない
│       └── 0002/
│           └── xyz.npy
│
├── revs/
│   ├── 000012-a3f1.json                # 世代の目録。書き込み後は不変
│   └── 000011-7b09.json                # 1 つ前
│
└── data/
    ├── sources/
    │   └── 0001/
    │       ├── 000009-4d81/
    │       │   └── assignment.npy      # (N,) int32
    │       └── 000012-a3f1/
    │           └── assignment.npy
    └── trees/
        └── 0007/
            ├── 000005-2b7c/
            │   ├── xyz.npy             # (M,3) float64
            │   ├── source_id.npy       # (M,)  uint16
            │   └── local_id.npy        # (M,)  int32
            └── 000012-a3f1/
                ├── xyz.npy
                ├── source_id.npy
                └── local_id.npy
```

ディレクトリ名は小文字。json_version:3 の途中まで `Sources` / `Trees` と
大文字で作っていたため、**小文字のディレクトリが無く大文字のディレクトリがあれば
そちらを使う**（`project_store._pool_dir`）。改名も移行もしない。
新しく作るディレクトリは常に小文字で、読み・書き・ゴミ回収は同じ判定を共有する。

### 1.1 3 つの領域

| 領域 | 内容 | 書き換え |
|---|---|---|
| `raw/` | ソースの座標。インポート時に確定する | **一度書いたら不変**。版を持たない |
| `data/` | 可変データ。オブジェクトごとに版を持つ | **既存の版は不変**。編集時に新しい版が増える |
| `revs/` | 世代の目録。どのオブジェクトがどの版を使うかの対応表 | **書いたら不変**。世代ごとに別ファイル |

`project.json` だけが唯一の可変ファイルであり、唯一の固定パスの入口である
（世代管理の外にある作業状態 `session/` は除く。§10）。

### 1.2 バージョンディレクトリ

`data/sources/<sid>/<rev>/` と `data/trees/<tid>/<rev>/` の `<rev>` は、
**その版が書かれた世代の rev ID** であり、現在の世代の rev ID ではない。
上の例では、個体 0007 は世代 `000005-2b7c` 以降変更されておらず、
世代 `000012-a3f1` もその版をそのまま参照している。

2 世代しか保持しないため、**各オブジェクトのディレクトリに並ぶ版は最大 2 つ**である。
`data/trees/0007/` を開けば、その個体が最後にいつ変更されたかが一目で分かる。

ソースと個体でディレクトリの構造を揃えてある（ソースのファイルは
`assignment.npy` 1 つだけだが、`<rev>/` の階層は省略しない）。
パス解決とゴミ回収を、ソースと個体で同じコードとして書けるようにするため。

### 1.3 ディレクトリ名

- ソース ID / 個体 ID は **ゼロ埋め 4 桁固定**。表示名は目録のみが持つ
- ID が 9999 を超える場合は桁数を増やす。読み込み時は `int(dirname)` で解釈する

### 1.4 ファイル形式と dtype

`.npy`（非圧縮・生バイナリ）を使う。

| ファイル | dtype | 備考 |
|---|---|---|
| `raw/sources/<sid>/xyz.npy` | `float64` (N,3) | 絶対座標をそのまま保持 |
| `data/sources/<sid>/<rev>/assignment.npy` | `int32` (N,) | `0`=未分類 / `n>0`=個体 n。**負値は存在しない** |
| `data/trees/<tid>/<rev>/xyz.npy` | `float64` (M,3) | `raw` からのコピー（キャッシュ） |
| `data/trees/<tid>/<rev>/source_id.npy` | `uint16` (M,) | 最大 65535 ソース。`0` は無効値 |
| `data/trees/<tid>/<rev>/local_id.npy` | `int32` (M,) | 由来ソース内インデックス |

---

## 2. rev ID

### 2.1 形式

```
<連番 6 桁ゼロ埋め>-<ランダム 16 進 4 桁>

例: 000012-a3f1
```

- 連番は親の世代の連番 + 1。ファイル名でのソートが世代順になる
- ランダム 4 桁は**名前の再利用を防ぐため**に付ける（§2.2）
- **作成時刻は名前に入れない。** 目録の `created_at` に持たせる

### 2.2 なぜ連番だけにしないか

保存が世代 12 の途中で中断すると、`data/**/000012/` に半端な内容が残る。
このとき `project.json` はまだ世代 11 を指しているため、**次の保存も同じ連番 12 を
採番する**。ゴミ回収が先に効けば問題ないが、ゴミ回収がファイルロック等で失敗していた
場合、**古いゴミと新しいデータが同じディレクトリに混在する**。
これは静かに不変条件を破る種類の事故であり、本設計がもっとも避けたいものである。

ランダムサフィックスにより名前が絶対に再利用されないので、
中断した保存の残骸は常に「参照されていない別物」に留まる。

---

## 3. project.json と目録

### 3.1 project.json（ポインタ）

```json
{
  "json_version": 3,
  "rev": "000012-a3f1",
  "prev_rev": "000011-7b09"
}
```

| キー | 型 | 意味 |
|---|---|---|
| `json_version` | int | スキーマ版数。`3` 以外は非対応（§7.1） |
| `rev` | str | 現在の世代の rev ID |
| `prev_rev` | str \| null | 1 つ前の世代の rev ID。最初の世代では `null` |

**このファイルだけが置換される。** 内容が数百バイトなので、
「一時ファイル → fsync → `os.replace`」で完全にアトミックに更新できる。

### 3.2 目録（`revs/<rev>.json`）

```json
{
  "json_version": 3,
  "rev": "000012-a3f1",
  "parent": "000011-7b09",
  "created_at": "2026-09-07T14:30:12Z",

  "next_source_id": 3,
  "next_tree_id": 13,

  "sources": {
    "1": {
      "name": "tree_369460_8074920_01",
      "ref": "000012-a3f1",
      "n_points": 5234109,
      "n_assigned": 251043,
      "bbox": [[369460.1, 8074920.3, 12.0], [369560.9, 8075020.7, 41.2]]
    }
  },

  "trees": {
    "7": {
      "name": "tree007",
      "ref": "000005-2b7c",
      "n_points": 128555,
      "sources": { "1": 120345, "2": 8210 },
      "bbox": [[369465.0, 8074925.0, 12.5], [369520.0, 8074980.0, 38.0]]
    }
  }
}
```

| キー | 型 | 意味 |
|---|---|---|
| `rev` | str | この目録自身の rev ID。ファイル名と一致する |
| `parent` | str \| null | 1 つ前の世代。`project.json` を失った際の再構成に使う（§5.3） |
| `created_at` | str | 生成時刻（UTC、RFC 3339） |
| `next_source_id` / `next_tree_id` | int | 次に発行する ID。単調増加 |
| `sources[sid].name` | str | 元 LAS のファイル名（表示・エクスポート時の stem） |
| `sources[sid].ref` | str | `data/sources/<sid>/<ref>/assignment.npy` を指す rev ID |
| `sources[sid].n_points` | int | `raw/sources/<sid>/xyz.npy` の行数 |
| `sources[sid].n_assigned` | int | `assignment > 0` の点数（未分類 % の算出用キャッシュ） |
| `sources[sid].bbox` | [[x,y,z],[x,y,z]] | min / max |
| `sources[sid].origin_path` | str（任意） | インポート元ファイルの絶対パス（タイル分割は全タイル同じ） |
| `sources[sid].imported_at` | str（任意） | インポート時刻（UTC、RFC 3339） |
| `trees[tid].name` | str | 個体名（ユーザー入力・任意文字列） |
| `trees[tid].ref` | str | `data/trees/<tid>/<ref>/` を指す rev ID |
| `trees[tid].n_points` | int | 個体の点数 |
| `trees[tid].sources` | {sid(str): 点数(int)} | 由来ソースと点数のサマリ。開始位置は持たない |
| `trees[tid].bbox` | [[x,y,z],[x,y,z]] | 表示範囲・カメラ初期化用 |
| `trees[tid].created_at` | str（任意） | Create Tree の時刻（UTC、RFC 3339） |
| `trees[tid].modified_at` | str（任意） | 点を書き直した保存（他の個体に点を奪われた場合を含む）か改名の最後の時刻 |

- **オブジェクトキーは必ず文字列**（`"1"`）。読み込み時に `int()` へ変換する
- **任意キーは Properties ダイアログの表示用だけ。** 追加前の目録には無く、読むと `None`、
  値があるときだけ書く。`json_version` は 3 のまま
- **色（source_colors / tree_colors）は保存しない。** `PALETTE_COLORS` から ID 順に毎回再割り当てする
- **view_state（表示 / 非表示・ロック・クリップ）は目録には保存しない。** 作業状態として
  世代管理の外の `session/` に保存し、開くときに再開するかを選べる（§10）

### 3.3 パス解決

目録 `cat` を持っているとき、各データの位置は次で決まる。

```python
raw_xyz(sid)      = raw/sources/{sid:04d}/xyz.npy
assignment(sid)   = data/sources/{sid:04d}/{cat.sources[sid].ref}/assignment.npy
tree_dir(tid)     = data/trees/{tid:04d}/{cat.trees[tid].ref}/
```

**目録を経由しないファイルアクセスを書いてはならない。** パス解決はこの 3 つの
ヘルパー（`raw_xyz_path` / `assignment_path` / `tree_dir`）に集約し、
`core/project_store.py` の外からは呼ばない。

### 3.4 世代の完全性

目録は、**その世代におけるすべてのソース・すべての個体のエントリを持つ**。
変更のなかったオブジェクトも省略せず、前の世代の `ref` をそのまま書き写す。

これにより、目録 1 つを読めばその世代の完全な状態が確定する。
差分の連鎖を辿る必要はない。

---

## 4. 保存

### 4.1 手順

保存は UI から明示的に呼ばれるのではなく、個体作成の直後にアプリが自動で呼ぶ
（自動保存。`TreeStore.save`）。書くべきものは次の 2 つで、
`has_unsaved_changes()` は `bool(pending or dirty_trees)`。

```python
pending:     dict[int, list[tuple[np.ndarray, int]]]   # source_id -> [(local_id 配列, 新しい個体ID), ...]
dirty_trees: set[int]                                  # 書き直すべき個体
```

`pending` と `dirty_trees` が両方空なら、保存は何もしない（新しい世代を作らない）。

1. 現在の目録 `cat_cur` を読み、新しい rev ID `R` を採番する（§2.1）
2. **dirty な個体を書く。** `dirty_trees` の各 `tid` について
   `data/trees/<tid>/R/{xyz,source_id,local_id}.npy` を作成し、`fsync` する。
   個体はロード中にしか変更されず、ロード中は全点がメモリにあるので全書き換えでよい
3. **assignment を書き戻す。** `pending` の各 `sid` について:
   ```python
   a = np.load(assignment(sid))            # 現在の版を読む。500 万点なら 20 MB
   for local_ids, tid in pending[sid]:
       a[local_ids] = tid                  # 飛び飛びの位置への scatter write
   np.save(data/sources/<sid>/R/assignment.npy, a)
   fsync
   n_assigned = int(np.count_nonzero(a > 0))
   ```
   **対象ソースがロードされていなくても実行できる**のが要点で、
   個体が `source_id` / `local_id` を保持しているために成立する
4. **目録を組み立てる。** `cat_cur` を基に、`rev = R` / `parent = cat_cur.rev` /
   `created_at` を設定し、手順 2・3 で書いたオブジェクトの `ref` を `R` に差し替え、
   `n_points` / `n_assigned` / `sources` / `bbox` を更新する。
   **触れなかったオブジェクトのエントリはそのまま書き写す。**
   一時ファイルへ書いて `fsync` し、`revs/R.json` へ `os.replace` する
5. **`project.json` を `{rev: R, prev_rev: cat_cur.rev}` にする。**
   一時ファイルへ書いて `fsync` し、`os.replace` する
   ← **★ コミット点。ここ 1 回だけ**（`project_store.commit_catalog` が手順 4〜5 を行う）
6. `pending` と `dirty_trees` をクリアする
7. ゴミ回収（§4.3）。**失敗しても無視する**

**dirty でないオブジェクトは 1 バイトも書かれない**（目録に既存の `ref` を書き写すだけ）ので、
個体が何百件あっても保存時間は変わらない。一方、`pending` に載ったソースは少数の点しか
変わっていなくても `assignment.npy` を丸ごと書き直す（500 万点で 20 MB、SSD で数十 ms）。
差分ファイルを重ねる方式は採らない。

### 4.2 書き込みの規律

| 対象 | 方法 | 理由 |
|---|---|---|
| `data/` の npy | **最終パスへ直接書いて `fsync`** | 新しい名前なので、誰にも参照されていない。中断しても目録に載らないゴミが残るだけ |
| `raw/` の npy | 同上 | 同上 |
| `revs/<rev>.json` | 一時ファイル → `fsync` → `os.replace` | `project.json` を失った際に連番最大の目録を採用する経路（§5.3）があるため、半端な目録が最終パスに存在してはならない |
| `project.json` | 一時ファイル → `fsync` → `os.replace` | コミット点 |

**既存のファイルを上書きしてはならない。** `np.save` を既存パスへ向けること、
`mmap_mode="r+"` で書き込むことは禁止する。`mmap_mode="r"`（読み取り専用）は
gather 等で利用してよい。ただし Windows では `np.memmap` がファイルハンドルを
掴み続けるため、使用後は明示的に破棄する。

`fsync` の順序は **データ → 目録 → ポインタ** とする。ディレクトリエントリの
`fsync` は Windows では行えないため、そこは best-effort とする。
極めて稀にリネームが永続化されていない場合は、§5.2 の存在確認が検出する。

### 4.3 保持する世代とゴミ回収

**保持するのは `rev` と `prev_rev` の 2 世代**。

ゴミ回収（`collect_garbage`）は、保存の最後と、プロジェクトを開いた直後に実行する。

```
参照集合 = (rev の目録 ∪ prev_rev の目録) が持つ
           すべての sources[*].ref / trees[*].ref と、その sid / tid

削除する:
  - revs/*.json のうち、rev でも prev_rev でもないもの
  - data/sources/<sid>/<v>/ のうち、<v> が参照集合に無いもの
  - data/trees/<tid>/<v>/  のうち、<v> が参照集合に無いもの
  - data/ のうち、どちらの目録にも存在しない sid / tid のディレクトリ
  - raw/sources/<sid>/ のうち、どちらの目録にも存在せず、かつ sid < next_source_id
    （＝一度コミットされたあと §4.6 で削除されたソース）

削除しない（報告のみ）:
  - raw/sources/<sid>/ のうち、どちらの目録にも存在せず、sid >= next_source_id
    （＝中断したインポートの残骸）
```

`raw/` は原則として自動削除しない。**プロジェクト内で唯一、失うと復旧できないデータ**
（元 LAS からの再インポートが必要）だからである。中断したインポートの残骸は
ステータスに一言出すに留め、削除はユーザーの判断に委ねる。

例外は §4.6 でユーザーが明示的に削除したソースである。`sid` は目録のコミットと
同時にしか発行されないので、中断したインポートの残骸は常に `sid >= next_source_id` であり、
両者は確実に区別できる。

**ゴミ回収の失敗は無視する。** 削除できなかったものは参照されないファイルとして
残るだけで、正しさには影響しない。次回の起動時に再試行される。

### 4.4 名前の変更

`trees[tid].name` / `sources[sid].name` の更新のみで、npy には一切触れない。
ただし目録は不変なので、**リネームの反映には新しい世代の作成が必要**である。

- **未保存の変更がない場合** … その場で新しい世代を作る（目録のみを書く。データの書き込みはゼロ）
- **未保存の変更がある場合** … 次の保存に相乗りさせる。
  目録のサマリが npy より先に進むことを防ぐため

リネームのみの世代でも、すべてのオブジェクトの `ref` は前の世代から
そのまま引き継がれるため、データが失われることはない。

### 4.5 個体の削除（未分類に戻す）

個体を削除し、その点を由来ソースの未分類点へ戻す。`trees[tid]` の行が目録から
消えるため、リネームと同じく**新しい世代の作成が必要**である。

- `pending` に `(local_id 配列, 0)` が積まれるので、通常は次の保存でその世代が作られる
- 0 点の個体では `pending` が空になるため、§4.4 と同じく**その場で目録だけの世代**を作る
- `next_tree_id` は戻さない。削除した `tid` は再利用しない
  （1 つ前の世代の目録が同じ `tid` で別のデータを指しているため）

**ゴミ回収との関係。** 削除の世代 R の時点では 1 つ前（R-1）がまだその個体を参照して
いるので、`data/trees/<tid>/` は残る。つまり `project.json` を R-1 に書き換えれば
個体は復活する。次の保存（R+1）で prev が R になり、参照されなくなった
`data/trees/<tid>/` が回収される。**戻せるのは 1 世代のあいだだけ**である。

実装上の注意: 削除は `TreeStore.meta.trees` から直接キーを取り除く形で行われるため、
そのままでは `_commit_generation` が返す「1 つ前の世代」のスナップショットまで
削除後の状態になってしまい、ゴミ回収が実データを 1 世代早く消してしまう。
`TreeStore` はこれを防ぐため、削除したエントリを内部で退避しておき、ゴミ回収の
参照集合を計算する瞬間だけ「1 つ前の世代」側に一時的に戻す。

### 4.6 ソースの削除

**全点が未分類のソースに限り**、目録から取り除ける。個体から 1 点も参照されて
いないので、不変条件 4〜6 に影響しない。

条件（すべて満たすこと）:

- `sources[sid].n_assigned == 0`
- 未保存の変更が無い（`pending` / `dirty_trees` が空）。`pending` があると
  `n_assigned` がまだ保存値ではなく、判定が信用できないため（インポートと同じガード）
- ロード中なら先にアンロードする。`pending` が無いのでアンロードで失うものは無い

手順は §4.5 の目録だけの世代と同じ。`sources[sid]` の行を消した目録を作り、
**その場で**新しい世代としてコミットする（データの書き込みはゼロ）。

- `next_source_id` は戻さない。削除した `sid` は再利用しない（§4.5 の `tid` と同じ理由）
- 名前の重複検査（§8.1 手順 0）は現在の目録しか見ないので、削除したソースと
  同名の LAS は再インポートできる。新しい `sid` が振られる

**ゴミ回収との関係。** 削除の世代 R の時点では R-1 がまだそのソースを参照して
いるので、`data/sources/<sid>/` も `raw/sources/<sid>/` も残り、R-1 で開けば
ソースは復活する。次の世代（R+1）で両方とも参照されなくなり、
`data/sources/<sid>/` は通常の規則で、`raw/sources/<sid>/` は §4.3 の
`sid < next_source_id` の規則で回収される。**戻せるのは 1 世代のあいだだけ**である。

実装上の注意: §4.5 と違い、ソースの削除は常にその場でコミットする。
`TreeStore` はコミットが成功するまで `meta.sources` に触れず、ソースを抜いた
辞書から新しい目録を作るので、「1 つ前の世代」のスナップショットはそのソースを
参照したまま残る。§4.5 のような退避は要らない。

---

## 5. 起動

### 5.1 手順

1. `project.json` を読む
   - 存在しない / 壊れている → §5.3
   - `json_version` が無い、または `3` 以外 → §7.1 のエラーで中止
2. `revs/<rev>.json` を読む
3. **検証**（§5.2）
4. 検証に失敗した場合 → 「1 つ前の世代で開く / 中止」の 2 択ダイアログ。
   「1 つ前の世代で開く」を選んだら `prev_rev` について手順 2・3 を再実行する。
   それも失敗した場合、または `prev_rev` が `null` の場合は中止する
5. ゴミ回収（§4.3）
6. **点データは 1 バイトも読まない。** パネルは目録のキャッシュから埋まり、
   3D ビューは何もロードされるまで空のままである

### 5.2 検証

**目録が参照するファイルが実在するか**のみを確認する（`check_refs`）。

```
sources[*] について  raw/sources/<sid>/xyz.npy
                     data/sources/<sid>/<ref>/assignment.npy
trees[*] について    data/trees/<tid>/<ref>/{xyz,source_id,local_id}.npy
```

ファイル 40 本程度に対する `exists()` なので、プロジェクトの規模によらず一瞬で終わる。

配列の中身は読まない。保存が既存ファイルに触れず、コミット点が 1 点しか
ないため、**書き込みの中断に起因する不整合は原理的に発生しない**。
残るのは実装バグ由来の不整合だけであり、それを毎回の起動時に数百 MB 読んで
探すのは割に合わない。

### 5.3 project.json を失った場合

`project.json` はプロジェクト内で唯一の可変ファイルであり、単一障害点になる。
ただし**再生成できる**。

- `revs/` を走査し、連番が最大の目録を現在の世代とする
- その目録の `parent` が 1 つ前の世代である

自動では書き込まず、**再生成の可否をユーザーに確認する**（`MistApp._regenerate_pointer`）。
バックアップコピー（`project.json.bak` 等）は用意しない。
`prev_rev` が現ポインタに含まれており、目録が自己記述的である以上、
バックアップが提供する情報は既に存在するため。

---

## 6. 不変条件

### 6.1 一覧

| # | 条件 |
|---|---|
| 1 | `len(raw xyz) == len(assignment) == sources[sid].n_points` |
| 2 | 個体の 3 ファイルが同じ長さ `M`、かつ `M == trees[tid].n_points` |
| 3 | `sum(trees[tid].sources.values()) == trees[tid].n_points` |
| 4 | `np.unique(source_id)` の集合 == `trees[tid].sources` のキー集合 |
| 5 | 各 `(source_id[i], local_id[i])` について `assignment[local_id[i]] == tid` |
| 6 | `local_id[i] < sources[source_id[i]].n_points` |
| 7 | 1 点は高々 1 個体にしか属さない（`assignment` が単一値である以上、自動的に保証される） |
| 8 | `trees の xyz[i] == raw の xyz[local_id[i]]` |
| 9 | `(assignment >= 0).all()` … 負値は存在しない |
| 10 | `(source_id >= 1).all()` … `0` は無効値のセンチネル |
| 11 | メモリ上で、未分類プールと個体プールは点として交わらない |
| 12 | **目録が参照する版ファイルがすべて実在する** |

**配列の並び順は不変条件に含めない。** ただし実装上は `source_id` の昇順に
グルーピングして書き出すこと。目録はこの順序に依存してはならない。

### 6.2 どれを検査するか

| # | 検査 |
|---|---|
| 12 | **起動時に検査する**（§5.2） |
| 1〜6, 8, 9, 10 | **検査しない。** 実装によって維持する |
| 7 | `assignment` が単一値であることから自動的に成立する |
| 11 | メモリ上の構造（プールが排他）から自動的に成立する |

検査しないものについては、**それを破らないことが実装の責務**である。
不整合が疑われる場合の手段は「`project.json` の `rev` を `prev_rev` の値に
書き換えて開き直す」であり、これは §5.1 の手順 4 のダイアログからも到達できる。

---

## 7. 旧形式（v1 / v2）

### 7.1 互換性

**v1 / v2 からの移行は提供しない。** 変換スクリプトも用意しない。

`project.json` を読んだ結果が次のいずれかであれば、
**明示的なエラーダイアログを出して開くのを中止する**（`UnsupportedProjectVersionError`）。

- `json_version` キーが存在しない（v1 形式）
- `json_version` が `2`（v2 形式）
- `json_version` が `3` 以外の未知の値（未来のバージョン）

「このプロジェクトは旧バージョンの形式です。元の LAS ファイルから
新規プロジェクトを作成してください」の旨を表示する。

黙って壊れた状態で開いたり、部分的に読み込んだりしてはならない。

### 7.2 廃止した仕組み

v2 は 1 回の保存で複数のファイルを上書き・置換していたため、中断すると中間状態が残った。
その解消のためにあった次の仕組みは v3 で削除した。**再導入しないこと。**

- **マニフェスト方式の一括コミット**（`.commit/manifest.json`、`CommitContext`、
  `recover_commit`、`_replace_with_retry` など）。v3 は既存ファイルを一切書き換えず、
  置換するのは `project.json` 1 つだけなので不要
- **検証とリペア**（`validate_*`、`repair_*`、左パネルの Verify / Repair ボタン）。
  起動時の存在確認（§5.2）と、1 つ前の世代で開き直す手段（§5.1 手順 4）に置き換えた

---

## 8. 各操作の扱い

### 8.1 インポート

インポートは**常にアンロード状態で完了する**。
3D ビューには何も出ず、プロジェクトパネルに行が増えるだけである。

GUI ではまず Import ダイアログ（`ui/import_dialog.py`）を開く。左に入力ファイル
（点数とサイズはヘッダだけ読む、`core.import_plan.read_point_summary`）、右にそれぞれが
登録される Source 名（編集可）を 1 行ずつ対応させ、目録の既存ソースを上部に並べる。
その右に Import options パネル（タイル分割の設定）、下に横長の Import ボタンを置く。
出力ごとの問題（ヘッダが読めない・タイルが多すぎる・空名・「.」を含む名前・手順 0 の衝突、
`core.import_plan.plan_outputs`）はその場で赤く示し、解消するまで Import を押せない。
決めた名前と格子は `TreeStore.import_las_files(paths, names=..., grids=...)` に渡る。

**ソース名**。新しい名前は**拡張子なし**で目録に保存し、「.」は使えない。初期名はファイル名の stem の
「.」を「_」にしたもの（`plot_1.2.las` → `plot_1_2`、`core.tree_store.default_source_name`）で、
`import_las_files` は「.」を含む名前を `ValueError` で拒む。これより前に作ったプロジェクトの名前は
`a.las` のように拡張子付きのまま残る。`core.tree_store.source_display_name` は末尾の `.las`/`.laz`
（大小無視）だけを落とすので、どちらの形もすべてのパネル・ダイアログで `a` と表示され、
`source_name_key`（その casefold）でも同じ名前として扱われる。ソース名の表示・比較はこの 2 関数だけを
使い、`Path(name).stem` は使わない（`plot.v2` を `plot` に削ってしまう）。Export は `<表示名>.las` に書く。

**入力形式**（`core/point_reader.py`）。`.las`/`.laz` は laspy、`.ply` は numpy だけの読み取り器
`core/ply_io.py`（ascii / binary little・big endian。`vertex` の `x`/`y`/`z` だけを読み、他のプロパティと
要素は読み飛ばす。`vertex` の list プロパティは非対応）で読む。どちらも (n, 3) float64 のチャンク列に
そろえるので、以下の手順は形式によらない。PLY のヘッダには範囲が無いため、タイル分割で範囲が
必要になったときだけダイアログが全点を 1 回読む（`scan_bbox_xy`）。

**タイル分割**（`core/tiling.py`）。「Split into tiles」がオンのとき、ヘッダの XY 範囲が
1 タイルより広いファイルに `TileGrid` を作る。原点はヘッダの XY 最小、指定サイズの正方形タイル。
タイル番号は `k = iy*nx + ix`（南西から、西→東、次に南→北）。空でないタイルごとに 1 ソースになり、
名前は `<名前>_<k+1>`（`nx*ny` の桁数で 0 埋め）。空のタイルは作らないので番号は欠番になり得る。
1 タイルに収まるファイルは分割せず、元の名前のまま入る。手順 0 の同名検査は、空になるかもしれない
タイルも含めた**格子の全タイル名**で行う（全点を読むまでどれが空か分からず、ダイアログ表示と
そろえるため）。`project_store.import_las_tiled_to_npy` は LAS を 2 回読む（一時ファイルなし、
メモリは 1 チャンク分）: *Scanning* で `bincount` によりタイル別点数を数え、*Splitting* で空でない
タイルに k 順で連番の `sid` を割り当て、各 `xyz.npy` を `open_memmap` で確保し、チャンクをタイル順に
stable sort して書き分ける（タイル内は元ファイルの順）。ダイアログは 1 ファイルのタイル数を
`MAX_TILES_PER_FILE` までに制限する。

手順:

0. 目録の既存ソース名、および今回の入力どうしで、**末尾の `.las`/`.laz` を落として大文字小文字を
   無視した名前**（`core.tree_store.source_name_key`）が衝突しないことを確かめる。
   1 件でも衝突すれば、rev を採番する前に中止する（1 ファイルも書かない、
   `DuplicateSourceNameError`）。
   **これは目録の不変条件ではない。** このガードより前に作られたプロジェクトには
   同名のソースが 2 行入り得るため、`check_refs` や起動時の検証には足さない
   （足すと既存プロジェクトが開けなくなる）
1. 新しい rev ID `R` を採番する
2. 各 LAS について:
   - `next_source_id` から `sid` を発行する
   - `np.lib.format.open_memmap` で `raw/sources/<sid>/xyz.npy` を確保し、
     laspy の `chunk_iterator` から直接書き込む（ピークは 1 チャンク分）
   - ゼロで埋めた `data/sources/<sid>/R/assignment.npy` を書く
   - `fsync`
   - タイル分割するファイルは、空でないタイルごとに連番の `sid` で同じことをする
3. 目録に各ソースのエントリを追加して `revs/R.json` を書く
4. `project.json` を置換する ← ★ コミット点
5. ゴミ回収

複数ファイルの一括インポートも**まとめて 1 つの世代**にする。
途中で中断した場合、`project.json` は元のままなので、
書きかけの `raw/sources/<sid>/` と `data/sources/<sid>/R/` は
どちらの目録にも載らない孤児になる。`data/` 側は自動削除され、
`raw/` 側は報告のみ（§4.3）。

#### 中断したインポートのやり直し

インポートが中断すると `raw/sources/<sid>/` に書きかけのファイルが残る。
目録はコミットされていないため `next_source_id` も変わっておらず、
やり直すと**同じ `sid` が再発行される**。既存ファイルへの書き込みは
禁止されている（§4.2）ため、このままではやり直しが必ず失敗する。

したがってインポートは、**これから書く `sid` が現在の目録に存在しない場合に限り、
`raw/sources/<sid>/` が既に存在すればそれを削除してから書く**。これは一括の掃除ではなく
これから使う ID の回収なので、§4.3 の「`raw/` の孤児は自動削除しない」とは矛盾しない。
目録に載っている `sid` の `raw/` を削除することは、いかなる場合もない。

### 8.2 エクスポート

**ロード状態と無関係な、純粋なファイル操作**。
未ロードのソースを開かずに個体をエクスポートできる。

- 個体 … `tree_dir(tid)/xyz.npy` をそのまま読む
- ソースの未分類点 … `assignment_path(sid)` を読んで `== 0` を取り、
  `raw_xyz_path(sid)` から mmap で gather する

### 8.3 ロード / アンロード

パス解決は目録経由（§3.3）。

`load_source` は `assignment` を読んだあと `pending` を適用してから `== 0` を取る。
これを省くと、既に個体へ移した点が未分類プールに再出現して不変条件 11 を破る。

未保存の変更がある（dirty な）個体はアンロードできない。

---

## 9. スコープ外

意図的に実装しないと決めたもの。将来必要になった場合も、
本書のデータ構造のまま追加できる（構造変更を伴わない）。

| 項目 | 判断 |
|---|---|
| ロールバックの UI | 実装しない。§5.1 手順 4 のエラーダイアログと、`project.json` の手動編集で足りる |
| 検証コマンド（不変条件 4〜10 の照合） | 実装しない。今後の課題 |
| 再生成コマンド（assignment / 個体 xyz の作り直し） | 実装しない。今後の課題 |
| 3 世代以上の保持 | 実装しない。目録を 3 つ保持するだけで拡張できる形にはしておく |
| 個体単位のロールバック | 実装しない。目録の `ref` を 1 行書き換えれば実現できる形にはしておく |
| 空になった個体の自動削除 | 実装しない。0 点の個体はリストに残す |
| 座標の float32 化 | 見送り |
| 多重起動の排他制御 | 実装しない。同じプロジェクトを 2 つ開くと後勝ちで片方の作業が失われるが、**破損はしない**（版が別なので） |
| エクスポート時のファイル名衝突 | 未対応のまま |

---

## 10. 作業状態（session/）

個体の作成は自動保存されるので、確定した segmentation は異常終了しても失われない。
失われるのはメモリ上にしかない**作業途中の状態**――どのソース・個体をロードしていたか、
Hide で絞り込んだ結果、eye / lock、高さクリップ、選択、カメラ――である。周りを何度も Hide
して 1 本を孤立させている途中で落ちると、それを最初からやり直すことになる。
これを `session/` に随時書き出し、次に開いたときに再開できるようにする。

### 10.1 位置づけ

- **世代管理（§1〜§4）の外側にある使い捨てのファイル。** `TreeStore.open` も `check_refs` も
  ゴミ回収もこのフォルダを読まない。壊れていても無視するだけで、プロジェクトは必ず開ける
- 「既存ファイルを書き換えない」（§4.2）の対象外。`session/session.json` は毎回置換される
- 色・Undo 履歴（`clip_history`）・`pending` / `dirty_trees` は入れない

### 10.2 ファイル

```
session/
├── session.json          # 一時ファイル → fsync → os.replace で置換
└── masks-<token>.npz     # Hide / 選択の bit マスク（np.packbits）。毎回新しい名前
```

書く順序は **masks → session.json**。masks は毎回新しい名前なので、置換の前に落ちても
前の `session.json` は前の masks を指したまま完全に残る。置換の後、参照されなくなった
masks を消す（失敗は無視）。

1 回の書き出しは 3 か所で組み立てる。

| 担当 | 作るもの |
|---|---|
| `TreeStore.export_view_snapshot` | `rev`・`sources`・`trees`・`height_range` と、masks の中身（bool 配列） |
| `MistApp._write_session_snapshot` | `clean_exit`・`saved_at`・`camera`（`PointCloudScene.camera_state`）を足す |
| `project_store.write_session` | `format`・`masks_file` を足し、npz と JSON をディスクへ書く |

### 10.3 session.json

```json
{
  "rev": "000012-a3f1",
  "sources": [
    { "id": 1, "visible": true,  "locked": false },
    { "id": 2, "visible": false, "locked": false }
  ],
  "trees": [
    { "id": 7, "ref": "000005-2b7c", "visible": true, "locked": true }
  ],
  "height_range": [12.5, 18.0],
  "clean_exit": false,
  "saved_at": "2026-11-30T04:12:09Z",
  "camera": {
    "center": [369490.2, 8074950.8, 25.1],
    "distance": 63.4,
    "azimuth": 45.0,
    "elevation": 30.0
  },
  "format": 1,
  "masks_file": "masks-9f2c4e01a7b3d856.npz"
}
```

| キー | 型 | 意味 |
|---|---|---|
| `format` | int | この形式の版数。`1` 以外なら `load_session` は丸ごと無視する |
| `rev` | str | 書いた時点の世代の rev ID。**参考情報で、復元には使わない**（照合は個体ごとの `ref` で行う） |
| `clean_exit` | bool | 正常に閉じたときだけ `true`。`false` が残っていれば前回は異常終了（§10.5） |
| `saved_at` | str | 書いた時刻（UTC、RFC 3339、秒精度）。再開ダイアログに出すだけ |
| `masks_file` | str | 同じフォルダの npz のファイル名。`masks-` で始まらなければ読まない |
| `sources` | list | ロードしていたソース。**ロード順** |
| `sources[].id` | int | source_id |
| `sources[].visible` | bool | eye（`view_state["source_visible"]`） |
| `sources[].locked` | bool | lock（`view_state["source_locked"]`） |
| `trees` | list | ロードしていた個体。**ロード順** |
| `trees[].id` | int | tree_id |
| `trees[].ref` | str | 書いた時点の目録の `trees[tid].ref`。復元時に今の `ref` と比べ、違えばその個体のマスクを捨てる |
| `trees[].visible` / `trees[].locked` | bool | eye / lock（`tree_visible` / `tree_locked`） |
| `height_range` | [z_min, z_max] \| null | 確定済みの高さクリップ（点の Z 座標そのまま）。`null` は解除。Edit 中のプレビュー値は書かない |
| `camera.center` | [x, y, z] | 回転中心（点群と同じ座標系。オフセットは引いていない） |
| `camera.distance` | float | center からの距離。`scale_factor` はここから再計算する（`fov` は固定なので保存しない） |
| `camera.azimuth` / `camera.elevation` | float | 向き（度） |

- 目録（§3.2）と違い、`sources` / `trees` は **ID をキーにした object ではなく配列**。ロード順を残すため。
  `id` は JSON の数値で書く
- 書くのはロード済みかつ目録に載っているものだけ。ロードしていないソース・個体は出てこない
- 再開時のロードはソース全部 → 個体全部の順で、それぞれの配列の順に行う
  （ソースと個体をまたいだロード順は戻らないが、表示には影響しない）

### 10.4 `masks-<token>.npz`

`np.savez`（非圧縮）で書き、`np.load(..., allow_pickle=False)` で読む。マスク 1 つにつき
メンバが 2 つ並ぶ。

| メンバ名 | dtype / 形 | 中身 |
|---|---|---|
| `<key>` | uint8 / (ceil(n/8),) | bool マスクを `np.packbits`（既定のビット順 `big`）で詰めたもの |
| `<key>__len` | int64 / () | 元の長さ n。`np.unpackbits(..., count=n)` で戻すのに使う |

`<key>` は `<tag>_<kind>_<id>`（`TreeStore._snap_key`）。

| 部分 | 値 | 意味 |
|---|---|---|
| `tag` | `hide` | Hide で隠した点。**True = 隠した**（`clip_mask` の True=表示 を反転して書く） |
|  | `sel` | 選択（`MistApp._selected`）。True = 選択中 |
| `kind` | `src` / `tree` | PoolKey の種類（`POOL_SOURCE` / `POOL_TREE`） |
| `id` | 10 進数（ゼロ埋めなし） | source_id / tree_id |

例: `hide_src_1`、`hide_src_1__len`、`sel_tree_7`、`sel_tree_7__len`。

**何も立っていないマスクは書かない。** メンバが無いことが既定値（全表示・未選択）を表すので、
Hide も選択もしていなければ npz は空になる。npz が読めなかったときは masks を空として扱い、
ロード一覧・eye / lock・高さ・カメラだけを戻す。

#### マスクの座標系

プールの行番号はロード順や `unassign_tree` の追記で変わるので、そのまま保存しない。

| プール | マスクの長さ | i 番目の bit が指す点 | 復元（`restore_view_state`） | 捨てる条件 |
|---|---|---|---|---|
| 未分類プール | 目録の `sources[sid].n_points` | local_id = i の点 | `mask[pool.local_id]` で今のプールの行マスクへ引き直す | 長さが今の `n_points` と違う |
| 個体プール | 個体プールの行数 | `data/trees/<tid>/<ref>/` の i 行目 | そのまま行マスクとして使う | `ref` が変わった、または長さが違う |

未分類プールは local_id 空間なので、保存の後に世代が進んでも同じ点を指し続ける。

- 保存後に個体へ移った点 … 今の未分類プールに無いので、その bit は読まれないだけ
- 保存後に個体から戻ってきた点（`unassign_tree`）… 保存時はこのプールに無かったので bit は
  False。表示・未選択で載る

個体プールの行は版（`ref`）ごとに固定なので、`ref` が同じなら行マスクのままで正しい。版が
変わっていれば、その個体の Hide と選択だけを捨てて全表示・未選択で載せる（ロード・eye / lock は戻す）。

変換結果は `TreeStore._snap_cache` に `(tag, key) -> (rows, local_id, out)` で載り、`rows` と
`local_id` が `is` で同じなら作り直さない（配列は差し替える規約なので、変わっていなければ同じ
オブジェクトのまま）。そのときに書かなかったマスクのキャッシュは捨てる。

### 10.5 いつ書くか・異常終了の判定

- `MistApp._redraw`（Hide / Undo / ロード / eye / 高さ / 選択 / Create Tree はすべて通る）、
  lock の変更、カメラ操作の終了から `_schedule_session_save` を呼び、2 秒のデバウンスで書く
- 開いている間は `clean_exit: false` で書く。Close / Open / New Project・ウィンドウを
  閉じたときに `clean_exit: true` で書く。**開いたとき `false` が残っていれば前回は異常終了**
- 開いてから「再開するか」に答えるまでと、再開の途中は書かない（`_session_hold`）。
  前回の状態を空や途中の状態で上書きしないため

### 10.6 再開

開いたとき `session/` にロード済みのプールが 1 つ以上あれば「再開しますか」を聞く
（異常終了だったかで文面が変わる）。再開は通常のロードと同じ `TreeStore.load_*` を順に呼び、
`TreeStore.restore_view_state` で eye / lock / 高さ / Hide を一括適用し、選択とカメラを戻す。
目録から消えたもの・合わないマスクは捨ててステータスに件数を出す。
「再開しない」を選んでも `session/` は消さない（次に何か操作すれば上書きされる）。

手動確認:

- ロード → Hide → eye / lock → 高さクリップ → 選択 → カメラを動かして 3 秒待ち、強制終了 → 起動。
  「正常に終了しませんでした」の再開ダイアログが出て、すべて戻ること
- `session/` を消す・`session.json` を壊して起動。何も聞かれず普通に開けること
