# MIST 新データ構造 設計書 (json_version: 2)

> **注意**: 本書の永続層に関する節（§2〜§5、§7、§9）は
> `docs/data_structure_v3.md`（json_version: 3）に置き換えられた。
> 現在も有効なのはメモリモデル（§6）、UI 構成（§11）、
> 実装の簡略化（§12）、および §8 の決定事項の根拠である。

大型アップデート「点群の遅延ロード化」に伴うプロジェクトフォルダ構造、
およびメモリ上のデータ構造の定義。
本書は**決定事項**のみを扱う。実装手順は別途「移行手順書」で扱う。

本バージョンの主要な変更:

1. 全点常駐をやめ、**必要なソース・個体だけをロード**する（§6）
2. メモリ構造を **未分類プール / 個体プール** の 2 本立てに作り替える。
   現行 `TreeStore`（ソース → 全点 xyz ＋ assignment 配列）は流用しない（§6）
3. `.npz` → `.npy`、`Sources/` と `Trees/` を分離（§2）
4. **Remain（`REMAIN_ID = -1`）を廃止**し、ID 空間を `0` 以上に統一（§8.4）
5. **距離計算機能を廃止**（§8.5）
6. **旧形式プロジェクトとの互換性は持たない**（§9）

## 1. 目的

現状は `TreeStore` が全ソースの xyz を float64 でメモリに常駐させており、
点群規模に比例してメモリを消費する（約 40 byte/点 × 全点）。

新構造では **必要なソース・個体だけをロード**し、
ロードされていないものについても以下を維持する:

- プロジェクトパネルでのソース／個体一覧表示（点数・未分類%）
- 未ロードのソースを開かずに、個体を表示・エクスポート
- 未ロードのソースを開かずに、個体の分類をやり直す

## 2. ディレクトリ構造

```
<project_folder>/
├── project.json
│
├── Sources/
│   ├── 0001/
│   │   ├── xyz.npy          # (N,3) float64  ★不変（初回インポート時に確定）
│   │   └── assignment.npy   # (N,)  int32    各点の所属個体ID
│   ├── 0002/
│   │   ├── xyz.npy
│   │   └── assignment.npy
│   └── ...
│
└── Trees/
    ├── 0001/
    │   ├── xyz.npy          # (M,3) float64  個体に属する点（キャッシュ）
    │   ├── source_id.npy    # (M,)  uint16   各点の由来ソースID
    │   └── local_id.npy     # (M,)  int32    由来ソース内での点インデックス
    ├── 0002/
    │   └── ...
    └── ...
```

### 2.1 ディレクトリ名

- **ゼロ埋め4桁の ID 固定**（`0001`, `0012`, ...）。表示名は `project.json` のみが持つ。
- 理由: 個体名はユーザーの任意入力でリネーム可能かつ重複・記号を許すため、
  パスに使うとリネームのたびにディレクトリ移動が発生し、名前衝突・パス不正で破綻する。
  リネームは **json の 1 フィールド更新のみ**で完結させる。
- ID が 9999 を超える場合は桁数を増やす（ゼロ埋め幅は表示上の都合であり、
  読み込み時は `int(dirname)` で解釈する）。

### 2.2 ファイル形式

`.npz`（圧縮）ではなく **`.npy`（非圧縮・生バイナリ）** を使用する。
これが遅延ロードの前提条件であり、以下が可能になる:

- `np.load(path, mmap_mode="r")` … 全読み込みなしの部分参照
- `assignment.npy` を `xyz.npy` と独立に読み書きできる（§7.2）。
  未ロードのソースへ書き戻す経路がこれに依存する

### 2.3 dtype

| ファイル | dtype | 備考 |
|---|---|---|
| `Sources/*/xyz.npy` | `float64` (N,3) | 絶対座標をそのまま保持（§7.2） |
| `Sources/*/assignment.npy` | `int32` (N,) | `0`=未分類 / `n>0`=個体n。**負値は存在しない** |
| `Trees/*/xyz.npy` | `float64` (M,3) | `Sources` からのコピー |
| `Trees/*/source_id.npy` | `uint16` (M,) | 最大 65535 ソース |
| `Trees/*/local_id.npy` | `int32` (M,) | 由来ソース内インデックス |

`assignment.npy` が取る値は `0`（未分類）と正の個体 ID のみ。
**本バージョンで Remain（`REMAIN_ID = -1`）を廃止し、負値を持たない**（§8.4）。
`source_id` も 1 以上とし、`0` は無効値のセンチネルとして予約する。

`assignment` の dtype は `uint32` ではなく `int32` を維持する。負値が
出現しないことを不変条件（§5-9）で検査するため、負値を表現できる型の方が
異常を検出できる。

## 3. project.json スキーマ

```json
{
  "json_version": 2,

  "next_source_id": 3,
  "next_tree_id": 13,

  "sources": {
    "1": {
      "name": "tree_369460_8074920_01.las",
      "n_points": 5234109,
      "n_assigned": 251043,
      "bbox": [[369460.1, 8074920.3, 12.0], [369560.9, 8075020.7, 41.2]]
    },
    "2": { "...": "..." }
  },

  "trees": {
    "12": {
      "name": "tree012",
      "n_points": 128555,
      "sources": { "1": 120345, "2": 8210 },
      "bbox": [[...], [...]]
    }
  }
}
```

### 3.1 各フィールド

| キー | 型 | 意味 |
|---|---|---|
| `json_version` | int | スキーマ版数。このキーが無いプロジェクトは旧形式であり、**非対応**（§9） |
| `next_source_id` | int | 次に発行する source_id。単調増加 |
| `next_tree_id` | int | 次に発行する tree_id。単調増加 |
| `sources[sid].name` | str | 元 LAS のファイル名（表示・エクスポート時のファイル名 stem） |
| `sources[sid].n_points` | int | `xyz.npy` の行数。`local_id` 妥当性検証にも使う |
| `sources[sid].n_assigned` | int | `assignment > 0` の点数（未分類% の算出用キャッシュ） |
| `sources[sid].bbox` | [[x,y,z],[x,y,z]] | min / max。カメラ初期化・高さクリップ範囲の決定用 |
| `trees[tid].name` | str | 個体名（ユーザー入力・任意文字列） |
| `trees[tid].n_points` | int | `Trees/<tid>/*.npy` の行数 |
| `trees[tid].sources` | {sid(str): 点数(int)} | **その個体が由来するソースと点数**。開始位置(`start`)は持たない |
| `trees[tid].bbox` | [[x,y,z],[x,y,z]] | 表示範囲・カリング用 |

### 3.2 注意

- JSON のオブジェクトキーは必ず**文字列**（`"1"`）。読み込み時に `int()` へ変換する
  （現行 `project_io.load_project_meta` と同じ規約）。
- **色（source_colors / tree_colors）は引き続き保存しない。** 現行どおり
  `PALETTE_COLORS` から ID 順に毎回再割り当てする。
- **view_state（表示/非表示・ロック・クリップ）も保存しない。** 現行どおり
  プロジェクトを開くたびに全表示・クリップ履歴空で開始する。

## 4. 真値とキャッシュの役割分担

同じ点の座標が `Sources/` と `Trees/` の両方に存在する。この冗長性は
遅延ロードの対価として受け入れる。**どれが真値で、どれが再生成可能か**を
以下に固定する。

| ファイル | 役割 | 失われた場合の復旧 |
|---|---|---|
| `Sources/*/xyz.npy` | **真値・不変** | 復旧不能（原本 LAS から再インポート） |
| `Sources/*/assignment.npy` | **真値** | 全 Tree の `source_id`/`local_id` から再構築可 |
| `Trees/*/source_id.npy`, `local_id.npy` | **真値**（個体の定義そのもの） | 全ソースの `assignment.npy` から再構築可 |
| `Trees/*/xyz.npy` | **キャッシュ** | `local_id` で `Sources/*/xyz.npy` から再生成可 |
| `project.json` の `n_assigned` / `n_points` / `bbox` / `sources` マップ | **キャッシュ** | 全 npy 走査で再生成可 |
| `project.json` の `name` / `next_*_id` | **真値** | 復旧不能（名前・ID 採番の唯一の保持場所） |

`assignment.npy` と `Trees/*` は相互に再構築可能な二重帳簿になる。
これを許容する代わりに、不整合を検出・修復する経路を用意する（§7.6）。

## 5. 不変条件（invariants）

実装時に検証関数で守るべき条件:

1. `len(Sources/<sid>/xyz.npy) == len(Sources/<sid>/assignment.npy) == sources[sid].n_points`
2. `Trees/<tid>/` の 3 ファイルは同じ長さ `M`、かつ `M == trees[tid].n_points`
3. `sum(trees[tid].sources.values()) == trees[tid].n_points`
4. `np.unique(source_id)` の集合 == `trees[tid].sources` のキー集合
5. 各 `(source_id[i], local_id[i])` について
   `Sources/<source_id[i]>/assignment.npy[local_id[i]] == tid`
6. `local_id[i] < sources[source_id[i]].n_points`
7. 1 点は高々 1 個体にしか属さない（`assignment` が単一値である以上、自動的に保証される）
8. `Trees/<tid>/xyz.npy[i] == Sources/<source_id[i]>/xyz.npy[local_id[i]]`
9. `(assignment >= 0).all()` … 負値は存在しない（Remain 廃止、§8.4）
10. `(source_id >= 1).all()` … `0` は無効値のセンチネル
11. **メモリ上で、未分類プールと個体プールは点として交わらない**（§6.1）

**配列の並び順は不変条件に含めない。** ただし実装上は `source_id` の昇順に
グルーピングして書き出すこと（読み出し・検証時の局所性のため）。
`project.json` はこの順序に依存してはならない。

## 6. メモリモデル

### 6.1 2 つのプール

現行 `TreeStore` は「ソース → 全点の xyz ＋ 同じ長さの `assignment` 配列」という
形をしており、遅延ロードとは噛み合わない。**流用せず作り替える。**

メモリ上には 2 種類のプールを置く。どちらも「点群 ＋ それがどこから来たか」
という対称な構造で、**`assignment` の値によって完全に排他**である。

```
未分類プール（ソース単位）              個体プール（個体単位）
loaded_sources[sid] = {                 loaded_trees[tid] = {
    xyz:      (M,3) float64                 xyz:       (K,3) float64
    local_id: (M,)  int32                   source_id: (K,)  uint16
}                                           local_id:  (K,)  int32
  ↑ assignment == 0 の点のみ            }
```

- **ソースをロード** = `assignment.npy` を読み、`== 0` の点の xyz だけを載せる。
  分類済みの点はメモリに載せないし、表示もしない
- **個体をロード** = `Trees/<tid>/` の 3 ファイルをそのまま載せる

`assignment` 配列そのものはメモリに持たない。未分類プールの点は定義上すべて
`0` だからである。代わりに `local_id`（元ソース内での位置）を持ち、
保存時の書き戻しに使う（§7.2）。

**同じ点が両方のプールに入ることはない**ため、二重描画・二重選択・
二重エクスポートは構造的に起こらない。

### 6.2 ロード / アンロード

| 操作 | 処理 |
|---|---|
| ソース `S` をロード | `Sources/S/assignment.npy` を読み、`== 0` の位置を `local_id` とする。`Sources/S/xyz.npy` をその位置で gather して `xyz` とする |
| ソース `S` をアンロード | 未保存の変更があれば警告。`loaded_sources[S]` を破棄 |
| 個体 `T` をロード | `Trees/T/` の 3 ファイルをそのまま読む |
| 個体 `T` をアンロード | 未保存の変更があれば警告。`loaded_trees[T]` を破棄 |

**ソースと個体のロード状態は互いに独立**で、相手を気にする必要がない。
アンロードは対象を破棄するだけで、ディスクアクセスも他プールへの移動も発生しない。

ソースのロードでは `xyz.npy` 全体をディスクから読むことになる（未分類点が
ファイル内に散在するため、ページ単位ではほぼ全域に触れる）が、
**メモリに残るのは未分類点だけ**である。分類が進むほどロードは軽くなる。

### 6.3 表示状態

プールが最初から分かれているため、現行 `_update_visible_indices()` の
ルックアップテーブル（`assignment` の値で未分類／個体／remain を振り分ける仕組み）は
**丸ごと不要になる**。

- 未分類プール `sid` … `source_visible[sid]` / `source_locked[sid]` を適用
- 個体プール `tid` … `tree_visible[tid]` / `tree_locked[tid]` を適用
- どちらにも `height_range` と `clip`（Hide）を AND 条件で適用

`visible_indices` / `selectable_indices` はプール単位のインデックス配列として
持つ（現行と同じ「一次アウトプット / 二次アウトプット」の考え方は維持する）。

### 6.4 編集操作

すべての編集は「**点をプール間で移動し、移動を `pending` に記録する**」形に統一される。

| 操作 | 必要なロード | 処理 |
|---|---|---|
| 未分類点から個体を作る | そのソース | 選択点を未分類プールから抜き、新しい個体プールへ移す |
| 個体の点を別個体に移す | **両方の個体のみ**（ソース不要） | 個体プール間で行を移す |
| 個体を削除して未分類に戻す | その個体（＋戻す先のソースがロード済みなら未分類プールにも追加） | 個体プールを破棄 |

`source_id` と `local_id` を個体が自分で持っているため、
**ソースをロードしていなくても個体の分類をやり直せる**。

点をプールから抜いた際は、そのプールの `clip`（Hide 状態）と
`clip_history` を作り直す。インデックスがずれるためで、
現行 `create_tree` が `clip_history` をクリアしているのと同じ扱いとする。

### 6.5 pending（未保存の変更）

編集のたびに、`assignment.npy` へ書き戻すべき内容を溜める。

```python
pending: dict[int, list[tuple[np.ndarray, int]]]
#        source_id -> [(local_id 配列, 新しい個体ID), ...]
```

あわせて `dirty_trees: set[int]`（書き直すべき個体）を保持する。
どちらも保存完了時にクリアする。§7.4 のマニフェストに載せるファイル一覧は
この 2 つから決まる。

## 7. 保存

### 7.1 個体の書き出し

個体は**ロード中にしか変更されず、ロード中は全点がメモリにある**。
したがって保存は `dirty_trees` の各個体について
`Trees/<tid>/{xyz,source_id,local_id}.npy` を**全書き換え**するだけでよい。
「他ソース由来の行を残して一部だけ差し替える」といった処理は不要。

あわせて `project.json` の `trees[tid]` の `n_points` / `sources` / `bbox` を更新する。
点数が 0 になった個体もエントリを残す（§13）。

### 7.2 assignment.npy への書き戻し

`pending`（§6.5）を source_id ごとにまとめて適用する。
**対象ソースがロードされていなくても実行できる**のが要点で、
`local_id` を個体が保持しているために成立する。

```python
for sid, edits in pending.items():
    path = f"Sources/{sid:04d}/assignment.npy"
    a = np.load(path)                 # 20 MB。xyz.npy(120 MB) には触らない
    for local_id, tid in edits:
        a[local_id] = tid             # 飛び飛びの位置への scatter write
    np.save(tmp, a)
    os.replace(tmp, path)             # アトミック置換（§7.3）
```

`n_assigned` も同時に再計算して `project.json` に書く。

#### mmap（`mmap_mode="r+"`）を使わない理由

`np.load(path, mmap_mode="r+")` で該当位置だけを直接書く案もあるが、
以下の理由で**通常の読み込み＋アトミック置換を採用する**。

- **クラッシュ安全性が下がる。** mmap の書き込みはページキャッシュ経由で
  OS が任意のタイミングに書き戻すため、途中で落ちると「一部の点だけ
  書き換わった」中途半端なファイルが残る。これは正常なファイルに見えるうえ、
  §5 の不変条件 5 を静かに破る。`os.replace` によるアトミック置換は
  mmap では原理的に使えない。
- **速度差がほぼない。** 個体の点はソース内で散在するため、mmap でも
  ページ（4 KB = int32 で 1024 要素）の大半が dirty になり、結局
  ファイル全体を書き戻すのと変わらない。500 万点なら 20 MB の
  read + write で数十 ms 程度であり、保存操作としては誤差。
- **Windows でファイルハンドルが残る。** `np.memmap` は GC されるまで
  ファイルを掴み続けるため、プロジェクトフォルダの削除や LAS の再インポートが
  「使用中」で失敗する。回避には `_mmap.close()` を明示的に呼ぶ規律が
  コード全体で必要になる。

`mmap_mode="r"`（読み取り専用）は上記の問題がないため、
リペア時の走査など**読み出し専用の経路では利用してよい**。

### 7.3 書き込み順序とクラッシュ耐性

**すべての永続ファイル（npy / json）は「一時ファイルへ書く → `os.replace`」で
更新する。** 既存ファイルへの直接上書き（`np.save` による truncate 上書き、
mmap による部分書き込み）は禁止する。`os.replace` は同一ボリューム内で
アトミックなので、「完全に新しい内容」か「完全に元のまま」のどちらかになる。

書き込み順序は `npy → json`。json が古くても npy 側は自己完結しているため
§7.6 のリペアで復旧できるが、逆順だと json が存在しない npy を指す状態になる。

### 7.4 複数ファイルの一括コミット（マニフェスト方式）

1 回の保存で複数のファイル（`dirty_trees` の各個体、`pending` の各ソースの
`assignment.npy`、`project.json`）が同時に変わる。§7.3 の `os.replace` は
**1 ファイル単位でしかアトミックでなく**、N ファイルを同時に置換する API は
POSIX にも Windows にも存在しない。

そこで「置換そのもの」ではなく「**置換する意思**」を 1 回の `os.replace` で
コミットする。

```
<project_folder>/
  .commit/
    manifest.json      # {"pairs": [[".commit/a.tmp", "Sources/0001/assignment.npy"], ...]}
    *.tmp              # 新しい内容
```

手順:

1. 新しい内容をすべて `.commit/*.tmp` へ書く（本体はまだ無傷）
2. 全 tmp を `os.fsync` する（rename がアトミックでも、中身がディスクに
   届いていなければ意味がない）
3. `manifest.json` を tmp へ書いて `os.fsync`
4. `os.replace(manifest.tmp, .commit/manifest.json)` … **★コミット点**
5. マニフェストの全ペアを順に `os.replace`
6. `.commit/` を削除

起動時（プロジェクトを開いたとき）の復旧:

| 中断した位置 | `manifest.json` | 処理 |
|---|---|---|
| 1〜3 | 無い | `.commit/` を破棄（**ロールバック**） |
| 4 | 有る / 無いのどちらかに確定 | 下段 / 上段に従う |
| 5 | 有る | マニフェストを再実行（**ロールフォワード**） |
| 6 以降 | 無い | 何もしない |

ステップ 5 の再実行は冪等である。`os.replace` に成功したペアは tmp 側が
消えているため、「tmp が存在すれば置換、無ければ適用済み」と判定するだけで
正しく再開できる。

インポートも同じ機構に乗せる（§11.3）。

**Windows 固有の注意:** `os.replace` は同一ボリューム内ならアトミックだが、
対象ファイルを他プロセスが開いていると失敗する（ウイルス対策ソフトのスキャン等）。
ステップ 5 には短いリトライを入れること。

### 7.5 名前の変更

`trees[tid].name` / `sources[sid].name` の更新のみ。npy には一切触れない。

### 7.6 検証とリペア

§7.4 のジャーナルは「**保存が中断したとき**」を守るが、実装バグによる不整合は
防げない。§4 で全ファイルを相互再構築可能に設計してあるので、以下を別途用意する。

- **検証**: プロジェクトを開いた際に §5 の不変条件 1〜4, 6 を検査する
  （json のサマリと npy の長さの照合のみで、全点走査を伴わない軽量な範囲）。
  不変条件 5, 8（全点の照合）は明示的なリペア実行時のみ。
- **リペア**: 以下の 2 方向を提供する。
  - `assignment.npy` を真として `Trees/*/` を再構築
  - `Trees/*/` を真として `assignment.npy` を再構築

  どちらを真とするかはユーザーに選ばせる（自動判定はしない）。
- **サマリ再計算**: `n_points` / `n_assigned` / `bbox` / `trees[].sources` を
  npy から再生成する。これは常に安全なので、検証で不一致を検出したら
  自動実行してよい。

実装の優先度は **検証・リペア > ジャーナル**。前者が無いとジャーナルがあっても
バグ由来の不整合から復旧できない。

## 8. 決定事項の根拠

### 8.1 なぜ json に `start` を持たないか

当初、`Trees/*/source_id.npy` を持たず、`project.json` に
`{"1": {"start": 0, "n_points": 120345}}` のように**開始位置**を持たせる案を
検討したが、採用しない。

`start` 方式は「Tree 内の配列が source_id でソートされ連続配置されている」という
不変条件を、**npy と json の 2 箇所にまたがって**維持し続けることを要求する。
npy を書いた直後にクラッシュすると json の offset とズレるが、
この不整合は **例外を出さず、別ソースの点として静かに誤解釈される**。

`source_id.npy` はファイル単体で自己完結し、順序の不変条件を不要にする。
コストは uint16 で 2 byte/点（30 万点の個体で 0.6 MB、同じ個体の
float64 xyz 7.2 MB に対して約 8%）。整合性の保険として妥当。

さらに新しいメモリモデル（§6）では、`source_id` と `local_id` が
**個体が自分で `assignment.npy` へ書き戻すための情報**そのものになった。
ソースをロードせずに個体を編集できる性質はこれに依存しており、
`source_id.npy` はもはや保険ではなく必須である。

一方 json の `trees[tid].sources`（どのソースを何点使うか）は保持する。
これは**オフセットではなくサマリ**であり、個体を開かずに
「どのソースに書き戻しが発生するか」「一覧に何点と表示するか」を知るために使う。

### 8.2 なぜ float64 のままか

座標が絶対値（平面直角/UTM 系、`369460` 等）であるため、float32 化するには
共通 offset の導入が必須になる（float32 の仮数部 24bit では値 369460 付近の
ULP が約 0.03 m となり、TLS の精度が失われる）。offset 導入は
インポート・エクスポート・表示・距離計算の全経路に影響するため、
**本アップデートのスコープからは外し、float64 を維持する**。

メモリ削減効果は遅延ロード（必要なソースのみ常駐）で十分得られる。
将来 float32 化する場合は `json_version: 3` として offset とセットで導入する。

### 8.3 なぜ Trees に xyz 実体を持つか

`source_id` + `local_id` だけでも `Sources/*/xyz.npy` を読んで復元できるが、
個体の点はソースファイル内で連続していないため、fancy index は結果的に
ソースファイルをほぼ全読みすることになる（4 KB ページ単位のため）。

個体の表示・エクスポート・分類のやり直しを「ソース未ロードのまま」行うことが
本アップデートの主目的なので、xyz 実体を持つ。ただし §4 のとおり
**キャッシュ扱い**とし、`local_id` から常に再生成可能な状態を保つ。

### 8.4 なぜ Remain を廃止するか

旧バージョンの Remain（`REMAIN_ID = -1`）は「見た上で意図的に捨てた点」を表す
特殊クラスだったが、以下の理由で本バージョンでは廃止し、
**`assignment` は `0`（未分類）と正の個体 ID のみ**とする。

- 個体でもなく未分類でもない第3のクラスが、表示・ロック・色・ハイライト・
  エクスポートのすべての経路に分岐を生んでいた
- 同じ用途は「ノイズをまとめて 1 個体にする」で完全に代替できる。
  個体はソースを跨げるため、全ソースのノイズを 1 個体に収めることも可能
- ID 空間が `0` 以上に揃うことで、実装が実際に単純になる（下記）

**廃止に伴い削除するもの**（現行コードベース）:

| 箇所 | 対象 |
|---|---|
| `core/tree_store.py` | `REMAIN_ID`、`set_remain_visible`、`remain_counts`、`transfer_unclassified_to_remain`、`revert_remain_to_unclassified`、`view_state["remain_visible"]`、`load_segmentation` の `-2` 畳み込み |
| `ui/right_panel.py` | `_make_remain_section`、`update_remain`、`_remain_rows`、`REMAIN_COLOR`、`sig_remain_visibility` / `sig_remain_revert` / `sig_remain_highlighted`、`_show_remain_context_menu`、`_on_remain_row_clicked`、`_clear_remain_highlight`、ソース行の「未分類点をRemainへ移動」メニュー |
| `main.py` | `_on_remain_visibility`、`_on_remain_revert`、`_on_source_transfer_remain`、`_refresh_remain_panel`、`_highlighted_remain_source_id`、`_redraw` の `remain_far:<source_id>` レイヤ、`_on_identify_pick` の remain 分岐 |
| `ui/export_dialog.py` | remain ソース一覧と戻り値の第3要素。`_on_export_points` の `remain/<stem>.las` 出力 |

**副次的に単純化される箇所**:

- **3-way 排他ハイライトが 2-way になる。** Source / Tree / Remain の 3 チャンネルが
  互いを打ち消し合う実装（`_clear_remain_highlight` が各所から呼ばれる）が、
  Source / Tree の 2 チャンネルだけになる。
- **`_update_visible_indices` の LUT オフセットが消える。** 現行は `-1` を
  格納するため `lut_idx = ids + 1` とインデックスをずらし、`index 0` を remain に
  割り当てているが、最小値が `0`（未分類）になるため `lut_idx = ids` で直接引ける。
  LUT サイズも `max_id + 2` → `max_id + 1`。

`transfer_unclassified_to_remain`（ソース右クリックの一括処理）は
**代替を用意せず機能ごと廃止する**。同じ結果はノイズを選択して
Create Tree すれば得られる。

### 8.5 なぜ距離計算機能を廃止するか

`core/distance.py` と `ui/distance_table_dialog.py`（ターゲットソースの未分類点と
他ソースの未分類点との最近傍距離テーブル）は**本バージョンで削除する**。

`nearest_neighbor_min_distances` は「他の**全**ソースの未分類点」を引数に取る
設計で、全ソース常駐を前提にしている。遅延ロード後は未ロードソースの
未分類点がメモリに無いため、ロード済みのみを対象にすると
**結果が「今なにをロードしているか」で変わってしまい、機能として成立しない**。

未ロードソースの `npy` を都度読んで計算すれば正しい結果は得られるが、
遅延ロードの目的と相反する複雑さを持ち込むため採用しない。

削除対象: `core/distance.py`、`ui/distance_table_dialog.py`、
`main.py` の距離テーブル呼び出し、`LeftPanel` の起動ボタン、
`requirements.txt` の `scipy`（他に利用箇所が無ければ）。

**追記（隣接ソース・個体の一括ロード、docs/adjacent_load_plan.md）**: 上記で廃止した
距離計算とは別に、`core/adjacency.py` の隣接検索は目録の `bbox` キャッシュのみを見る
（実点群は読まない）。全ソース・個体について `bbox` は常にディスクへ書かれているため、
結果は**ロード状態に依存しない**——ここで問題にした「結果が今なにをロードしているかで
変わってしまう」性質を持たない。実点群での最近傍距離計算を持たないという上記の判断
自体は変わらず、`bbox`（AABB）由来の過検出は一覧のチェックボックスで人間が外す前提である。

## 9. 旧形式との互換性

**旧形式（`json_version` キーを持たない `project.json`）からの移行は提供しない。**

旧形式:
```
project.json  {"sources": {"1": "a.las"}, "tree_names": {"1": "tree_001"}}
sources/<sid>.npz  (key: "xyz")
trees/<sid>.npz    (key: "tree_assignments")
```

プロジェクトを開いた際に `json_version` キーが存在しなければ、
**明示的なエラーダイアログを出して開くのを中止する**。
「このプロジェクトは旧バージョンの形式です。元の LAS ファイルから
新規プロジェクトを作成してください」の旨を表示する。

黙って壊れた状態で開いたり、部分的に読み込んだりしてはならない。
`json_version` の値が既知でない（未来のバージョンの）場合も同様に中止する。

## 10. 容量・メモリ試算

ソース 1 本 = 500 万点、うち 25% が個体に分類済み、10 ソースの場合。

### ディスク

| | サイズ |
|---|---|
| `Sources/*/xyz.npy` | 5M × 24 B × 10 = 1.20 GB |
| `Sources/*/assignment.npy` | 5M × 4 B × 10 = 0.20 GB |
| `Trees/*/xyz.npy` | 12.5M × 24 B = 0.30 GB |
| `Trees/*/source_id.npy` + `local_id.npy` | 12.5M × 6 B = 0.075 GB |
| **合計** | **約 1.78 GB** |

`.npz` の圧縮をやめる分ディスクは増えるが、`assignment.npy` を
`xyz.npy` と独立に読み書きできる利益の方が大きい（§7.2）。

### メモリ

| プール | 1 点あたり | 例 |
|---|---|---|
| 未分類プール | xyz 24 B + local_id 4 B = **28 B** | 1 ソース（375 万点が未分類）で 105 MB |
| 個体プール | xyz 24 B + source_id 2 B + local_id 4 B = **30 B** | 10 個体（計 300 万点）で 90 MB |

ソース 1 本＋周辺の個体 10 本で **約 200 MB**。
全 10 ソース常駐だった現状（約 2.0 GB、40 B/点 × 5000 万点）から大幅に削減される。

分類が進むほど未分類プールは小さくなるため、作業終盤ほど軽くなる。

## 11. UI 構成（右パネル）

### 11.1 全体

右パネルは上から 2 グループとする。「プロジェクト」「ロード済み」とも、共通の列ヘッダー 1 本の
下に `Source` / `Tree` の 2 フォルダを 1 つのスクロール領域へ縦に並べる構造で、内側に
`QSplitter` は無い（プロジェクト側は `docs/project_panel_folder_plan.md`、ロード済み側は
`docs/loaded_panel_folder_plan.md` で同じ構造に揃えた）。

```
┌─ ▾ プロジェクト ─ [⇅][Advance] ┐ ディスク上の全て。project.json のみで描画
│      Name           Prog.   │  → 共通ヘッダー1本（Source/Tree両フォルダに効く）
│ ─────────────────────────── │  ※ 見出しの⇅で Prog. / 点数 / 未分類点数に切り替えられる
│ ■ ▾ Source              57  │  → 未ロードでも値が出る（既定はProg.＝未分類%）
│      ● src_001    12.3%     │
│ ■ ▾ Tree               248  │  → 既定のProg.選択時は空欄（点数を選べばAdvance相当の値が出る）
│      ● tree_001             │
├─ ▾ ロード済み ── [⇅][Advance] ┤   いまメモリにあるもの
│ 🔒 👁 ■  Name        Prog.  │  → 共通ヘッダー1本（eyeはSource/Tree両方に効く）
│ ──────────────────────────  │  ※ 見出しの⇅で Prog. / 点数に切り替えられる
                                    （C2C計算後は距離も、docs/c2c_panel_metric_plan.md）
│ ■ ▾ Source               3  │  → 未分類プール
│      🔒 👁 ■ src_001 12.3%  │
│ ■ ▾ Tree                 12 │  → 個体プール
│      🔒 👁 ■ tree_001       │
└───────────────────────────┘
```

各グループは見出しクリックで折り畳める（`docs/panel_collapse_plan.md`）。両方折り畳んだ場合は
見出し2本が上端に固定され、残りの空白は下に集まる（同 §10）。どちらのグループも
`Source` / `Tree` は各フォルダ見出しのクリックでも個別に折り畳める（グループの折り畳みとは
独立、`docs/project_panel_folder_plan.md` §4.5、`docs/loaded_panel_folder_plan.md` §4.9）。
ロード済み側のフォルダは、畳んだままIdentifyで該当行がヒットすると自動で開く
（`docs/loaded_panel_folder_plan.md` §5.2）。

### 11.2 各パネルの責務

- **プロジェクトパネル**: ロード / アンロード、リネーム、エクスポート、隣接ソース・個体の
  一括ロード（行の右クリック「隣接ソース・個体もロード...」、`core/adjacency.py` が
  目録のbboxのみで判定する。docs/adjacent_load_plan.md）。
  表示制御（eye / lock / 色）は**持たない**。描画に必要な情報は
  すべて `project.json` のキャッシュ（§3.1）から取るため、
  未ロードでも値を表示できる（既定は未分類 %、`docs/project_panel_folder_plan.md` §7）。
  行の右端に出す値は見出しの `Advance` の左隣にある `⇅` ボタンから
  `Prog.`（未分類%）/ `点数`（全点数）/ `未分類点数` を選べる。パネル単位の選択で
  Source / Tree 両フォルダに効き、個体は `Prog.` / `未分類点数` を持たないため
  `Prog.` 選択時は空欄になる（`core/panel_metrics.py`、`docs/panel_metric_column_plan.md`）。
  個体が数百件になるため**検索 / フィルタ欄**を設ける。
  bbox の寸法・rev・推定メモリなど、パネルに出さない詳細は見出しの `Advance` から
  開くテーブルで見る（`docs/advance_table_plan.md`）。行の右端からロード・隣接ロードも
  実行できる。
- **ロード済みパネル**: プロジェクトパネルと同じ「共通ヘッダー1本＋Source/Treeの2フォルダ」
  構造（`docs/loaded_panel_folder_plan.md`）。
  eye / lock / 色 / リネーム / ハイライトはここに集約する。
  Source フォルダが未分類プール、Tree フォルダが個体プールに対応する。
  共通ヘッダーの eye は Source・Tree 両方をまとめて表示/非表示にする唯一のトグルで、
  ソートも共通ヘッダーの Name / 値列クリックで両フォルダに効く（プロジェクト側とは
  独立したソート状態を持つ、同 §4.5・§4.7・§5.1）。見出しの `⇅` から `Prog.` / `点数`
  を選べる（プロジェクト側にある `未分類点数` はここには無い ― 未分類プールでは `点数` と
  必ず同じ値になるため）。`点数` はいまプールにある点数の実測で未保存の編集が出るが、
  `Prog.` は目録の値のまま（未保存でも変わらない）で、その食い違いが保存忘れの目視確認になる
  （`docs/panel_metric_column_plan.md` §1.3）。プロジェクト側・ロード済み側の選択は独立して
  おり、どちらもセッション中は保持されるがアプリ再起動では既定の `Prog.` に戻る。
  見出しの `Advance` から、いまメモリにあるプールの実測値（点数・bbox の寸法と中心）を
  一覧するテーブルを開ける。行から表示 / 非表示を切り替えられる
  （`docs/loaded_advance_table_plan.md`）。プロジェクト側の `Advance` が目録の値を出すのに
  対し、こちらは未保存の編集を含む現在のプールを出す。同じ `Advance` から C2C（点群間距離）
  も測れる — 対象を選んで実行すると、いまロードされている他の全ソース・全個体との最短距離が
  `距離(m)` 列に入り昇順に並ぶ（`docs/c2c_distance_plan.md`）。この結果は
  `MistApp._c2c_results` に控えられ、ロード済みパネル見出しの `⇅` からも `距離` として
  選べる — ロード構成が変わる（ロード/アンロード/個体作成/プロジェクトを閉じる）と消える
  （`docs/c2c_panel_metric_plan.md`）。

**ソースをロードしても、そのソースで作った個体は表示されない。**
未分類プールには分類済みの点が入らないためで、これは意図した挙動である
（既に分類済みの点であり、個体として別途ロードできる）。

### 11.3 インポート

インポートは**常にアンロード状態で完了する**（例外なし）。
LAS を読んで `Sources/NNNN/` を書き、`project.json` を更新し、
プロジェクトパネルに行が 1 つ増えるだけで、3D ビューには何も出ない。

現行の `las_io.load_las` はチャンクをリストへ溜めてから `np.vstack` するため
**一瞬メモリが 2 倍**になる（500 万点で 120 MB × 2 = 240 MB）。
新構造ではインポートの出口が `Sources/NNNN/xyz.npy` であり RAM に残さないため、
`np.lib.format.open_memmap` で空の `.npy` を先に確保し、
`chunk_iterator` の各チャンクを直接そこへ書き込む形に変更する。
**ピークは 1 チャンク分（50 万点 = 24 MB）**まで下がる。

`load_las` の戻り値を使う経路がなくなるため、シグネチャを
`import_las_to_npy(path, dst, on_progress) -> dict`（点数・bbox を返す）
に変更する。`save_las`（エクスポート側）は変更しない。

インポートも §7.4 のマニフェスト方式に乗せ、中断時に
json に載らない孤児ディレクトリが残らないようにする。

### 11.4 高さクリップのスライダー範囲

スライダーの範囲は **ロード済みソース ＋ ロード済み個体** の Z 範囲、
すなわち「いまメモリにある点群」の範囲とする。

プロジェクト全体で固定する案も検討したが、多数のソースが広い Z 範囲に
散らばっている場合にスライダー 1 ピクセルあたりの刻みが粗くなりすぎ、
1 本のソースを処理している最中に実用にならないため採用しない。

#### 算出方法

`project.json` の `sources[sid].bbox` と `trees[tid].bbox`（§3.1）を
ロード済みのものだけ合成すればよい。**`xyz.npy` を読む必要はない**ので、
ロード / アンロードのたびに再計算しても一瞬で終わる。

（未分類プールの実際の Z 範囲はソース全体の bbox より狭いことがあるが、
その差のために xyz を走査する価値はないため、bbox の合成で近似する。）

#### 再計算のタイミング

ソース・個体のロード / アンロード、インポートの直後のみ。
**表示 / 非表示トグル（eye）では再計算しない** — 目盛りが頻繁に動くと
操作しづらいため、あくまで「メモリにあるか」だけを基準にする。

#### 範囲が変わったときの現在値の扱い

| 現在の `height_range` | 挙動 |
|---|---|
| `None`（フィルタ未適用） | `None` のまま。スライダーの両端を新しい範囲に合わせるだけ |
| 適用中 | 新しい範囲に**クランプ**して維持する。フィルタ自体は解除しない |

クランプの結果 `z_min >= z_max` になった場合は `None` にリセットして全表示に戻す。
`LeftPanel._z_bounds`（Reset ボタン用に保持している全範囲）も同時に更新する。

#### 何もロードされていない場合

範囲が算出できないため、Height Clip グループ全体を `setEnabled(False)` にし、
`height_range` は `None` にリセットする。

### 11.5 アンロード時の確認

- 対象に**未保存の変更**があれば保存を促す（`pending` / `dirty_trees` が空でないか）
- 対象に属する**選択点があればクリア**する
- `clip_history` はプールをまたいで共有されているため、アンロード時にクリアする

## 12. 実装の簡略化（本バージョンで実施）

新しいメモリモデル（§6）に伴い、現行コードの複雑な箇所をあわせて整理する。

### 12.1 描画時のバケツ分けの廃止

現行 `MistApp._redraw()` は、`assignment` の値で未分類 / 個体 / remain を
振り分けるために**再描画のたびに全可視点をソート**している。

```python
order = np.argsort(non_sel_ids, kind="stable")
uniq, starts = np.unique(sorted_ids, return_index=True)
for uid, a, b in zip(uniq, starts, ends):
    ...                                   # id ごとに切り出し
tree_parts.setdefault(uid, []).append(...)  # 最後にソース横断で vstack
```

eye トグル 1 回、選択 1 回、色変更 1 回ごとにこれが走る。

新設計ではプールが最初からバケツになっているため、この処理は**丸ごと不要**になる。

```python
for sid, pool in loaded_sources.items():
    scene.set_layer(f"src:{sid}", pool.xyz[visible[sid]], color)
for tid, pool in loaded_trees.items():
    scene.set_layer(f"tree:{tid}", pool.xyz[visible[tid]], color)
```

ソートも `np.unique` もソース横断の `vstack` も発生しない。
レイヤ命名規則（`src:<sid>` / `tree:<tid>` / `sel`）は現行のまま維持する。

### 12.2 clip（Hide）を bool マスクで保持する

現行の `view_state["clip_indices"]` はインデックス配列（int32、4 byte/点）で、
Hide のたびに scatter マスクを作って `flatnonzero` で戻している。

**プールごとの bool マスク（1 byte/点）に変更する。**

```python
removed = sel[mask[sel]]        # 実際に消えた分だけを履歴へ
mask[sel] = False               # Hide
mask[removed] = True            # Undo
```

- メモリは 1/4
- `clip_history` は現行どおり**デルタ**（実際に除外したインデックス）を積む。
  全点スナップショットにしない方針は変えない
- `flatnonzero` は `visible_indices` を組み立てる最後の 1 回だけ

点がプールから抜けた場合（Create Tree など）はインデックスがずれるため
マスクを作り直す（§6.4）。

### 12.3 投影経路をひとつに統合する

現行 `MistApp._on_polygon_selected` には**選択の実装が 2 本**生きている。

```python
if use_matrix:
    inside = _select_in_polygon(...)                     # 合成行列で単一 matmul
else:
    projected, valid = self.scene.world_to_screen(...)   # vispy チェーン変換
    inside = valid & _points_in_polygon(projected, screen_pts)
```

しかし `screen_projection_matrix()` は `tr.map(np.eye(4))` によって
**vispy 自身のチェーン変換から合成行列を取り出している**だけであり、
手計算ではない。過去に選択ズレを起こしたのは手計算の投影が原因だったため、
その危険は既に存在しない。

**フォールバック経路を削除する。**

| 扱い | 対象 |
|---|---|
| 削除 | `world_to_screen` の `else:` 分岐（チェーン経路での全点投影） |
| 削除 | `_on_polygon_selected` の `use_matrix` 分岐とチェーン側の選択経路 |
| 残す | `screen_projection_matrix` / `verify_projection_matrix` / `_map_via_chain`（**検証専用**） |
| 残す | `_select_in_polygon` / `_points_in_polygon` |

検証（サンプル 1024 点の比較）は安価なので継続する。ただし**不一致時は
黙って別実装に切り替えず、エラーとして表示して処理を中止する**。
一度も実行されない経路は一度もテストされない経路であり、
本番に持ち続けるのは負債になるため。

不一致が起きうるのはチェーンに非線形変換が混ざった場合のみで、
現行構成（`_PanRightCamera` + `STTransform`）では発生しない。

## 13. 本バージョンのスコープ外

意図的に実装しないと決めたもの。将来必要になった場合も、
本書のデータ構造のまま追加できる（構造変更を伴わない）ことを確認済み。

| 項目 | 判断 |
|---|---|
| 旧形式プロジェクトの移行 | 非対応。エラーで開くのを中止（§9） |
| Remain（`REMAIN_ID = -1`） | 廃止。ノイズは通常の個体として扱う（§8.4） |
| 距離計算・距離テーブル | 廃止。全ソース常駐前提のため成立しない（§8.5） |
| 空になった個体の自動削除 | 実装しない。0 点の個体はリストに残す |
| ソースの削除 | 提供しない。削除すると、その `source_id` を参照する全個体の行を一括削除する必要がある（不変条件 6） |
| 座標の float32 化 | 見送り。offset 導入とセットで `json_version: 3` へ（§8.2） |

## 14. 未決定事項（移行手順書で扱う）

- ロード / アンロードの操作方法（行のチェックボックスか、右クリックメニューか）
- ロード済みプールの合計点数・メモリ使用量の表示と、上限警告の要否
- **個体の削除機能**（現状未実装）と `next_tree_id` 導入に伴う ID 採番の変更。
  §7.2 の書き戻しは削除・再分類の両方で使うため、機構自体は必須
- 検証・リペア（§7.6）の UI 提供形態（自動実行か、明示メニューか）
- 一括コミット（§7.4）を初期リリースに含めるか、後続に回すか
- **多重起動の排他制御**。2 つのインスタンスが同じプロジェクトを開くと
  §7.4 のコミットが競合する。ロックファイルの要否
- **エクスポート時のファイル名衝突**。個体名は重複可・サニタイズ無しのまま。
  ディレクトリ名を ID 化したため、名前起因の問題はエクスポート出力にのみ残る
- **派生インデックスの遅延再計算**。現行は `_update_visible_indices()` が
  即時実行のため、`_on_source_all_visible` のような一括操作で
  「ソース数 × 全点走査」が発生している（ソース 50 本なら全点走査 50 回）。
  dirty フラグを立てるだけにして描画直前に 1 回だけ再計算する形にすれば
  解消するが、影響範囲が広いため**初期版の完成後に検討する**。
  `selectable_indices` の遅延化（読むのはポリゴン選択と反転の 2 箇所だけ）も同時に扱う
- `bbox` を使った表示カリングの有無
