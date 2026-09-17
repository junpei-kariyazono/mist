<p align="center">
  <img src="icon.png" width="200">
</p>

# セットアップ（Windows）

## 1. 仮想環境(venv)を作成する

プロジェクトのフォルダで以下を実行し、`.venv` という名前の仮想環境を作成します。

```sh
python -m venv .venv
```

## 2. 仮想環境を有効化する

- PowerShellの場合
  ```sh
  .venv\Scripts\Activate.ps1
  ```
- コマンドプロンプトの場合
  ```sh
  .venv\Scripts\activate.bat
  ```

有効化に成功すると、プロンプトの先頭に `(.venv)` と表示されます。

## 3. 必要なパッケージをインストールする

仮想環境を有効化した状態で、以下を実行します。

```sh
pip install -r requirements.txt
```

インストールされる主なパッケージは以下の通りです。

- PyQt5
- vispy
- numpy
- laspy
- scipy

# ディレクトリ構造
```txt
MIST/
├── main.py              # アプリケーションのエントリーポイント（司令塔）
├── core/                # データ管理・ファイルI/Oなどのバックエンドロジック
│   ├── las_io.py        # LASファイルのエクスポート（xyzのみ）
│   ├── project_store.py # プロジェクトフォルダの読み書き（世代つきの参照方式。project.json
│   │                     # はポインタのみ、raw/・revs/・dataの3領域）、LASインポート、
│   │                     # 目録の参照先が実在するかの確認、2世代を超えたゴミ回収
│   ├── tree_store.py    # 樹木個体・表示状態のデータ管理（メモリ上、未分類/個体の2プール構成）
│   ├── format_utils.py  # 右パネル向けのGUI非依存な表示ヘルパー
│   ├── panel_metrics.py # 右パネルの行に出す値（Prog./点数/未分類点数/距離）の組み立て（GUI非依存）
│   ├── adjacency.py     # 隣接ソース・個体の検索（目録のbboxのみ、GUI非依存）
│   ├── object_table.py  # Advanceテーブルの行データ算出（目録のみ、GUI非依存）
│   └── cloud_distance.py # 点群間の最短距離（C2C）算出（メモリ上のxyzのみ、GUI非依存）
└── ui/                  # ユーザーインターフェースに関わるコンポーネント
    ├── left_panel.py    # 左サイドパネル（プロジェクト操作・選択・クリップ・高さフィルタ）
    ├── right_panel.py   # 右サイドパネル（プロジェクト一覧・ロード済み一覧。行の右端に出す値は
                         # 見出しの⇅ボタンでProg./点数などに切り替えられる）
    ├── project_tree.py  # プロジェクト一覧の本体（QTreeView＋QStandardItemModel。
                         # 行ウィジェット方式より2桁速い）
    ├── loaded_tree.py   # ロード済み一覧の本体（QTreeView＋QStandardItemModel、5列＝
                         # lock/eye/色見本/Name/値。行の選択が3Dビューのハイライトに
                         # 直結する点がproject_tree.pyと異なる）
    ├── select_pane.py   # 見出しバー＋独立スクロールQListViewの1ペイン（export_dialog.pyが使う）
    ├── export_dialog.py # LASエクスポート対象選択ダイアログ（Source/Treeを上下スプリッタで分けた2ペイン）
    ├── adjacent_load_dialog.py # 隣接ソース・個体の一括ロード選択ダイアログ
    ├── advance_table_dialog.py # ソース・個体の詳細一覧テーブル（プロジェクトパネルのAdvanceボタン）
    ├── loaded_table_dialog.py # ロード済みプールの実測一覧テーブル（ロード済みパネルのAdvanceボタン）
    ├── widgets.py        # 両パネル共通のUI部品
    └── scene.py         # Vispyを用いた超高速3D点群ビューア（ポリゴン選択）
```

# プロジェクトフォルダ構造

点群は遅延ロード方式で管理する。プロジェクトを開いた直後は`project.json`（ポインタ）と
現在の世代の目録（`revs/<rev>.json`）のみを読み、実際の点群（`.npy`）はソース・個体を
右クリックでロードするまでメモリに載らない。

永続層は**世代つきの参照方式**（json_version: 3）。`project.json`はプロジェクト内で
唯一の可変ファイルで、現在の世代（`rev`）と1つ前の世代（`prev_rev`）を指すポインタしか
持たない。実データは3つの領域に分かれる。

```txt
<プロジェクトフォルダ>/
├── project.json                        # {json_version:3, rev, prev_rev} だけを持つポインタ
│
├── raw/
│   └── Sources/
│       └── 0001/                       # ソースID（4桁ゼロ埋め、表示名は目録のみが持つ）
│           └── xyz.npy                 # (N,3) float64  ★不変・版を持たない（インポート時に確定）
│
├── revs/
│   ├── 000012-a3f1.json                # 世代の目録（連番+ランダム4桁のrev ID）。書いたら不変
│   └── 000011-7b09.json                # 1つ前の世代の目録
│
└── data/
    ├── Sources/
    │   └── 0001/
    │       └── 000012-a3f1/            # このassignment.npyを書いた世代のrev ID
    │           └── assignment.npy      # (N,)  int32    0=未分類、n>0=個体n
    └── Trees/
        └── 0007/
            └── 000005-2b7c/            # この個体を最後に編集した世代のrev ID
                ├── xyz.npy             # (M,3) float64  個体に属する点（rawからのコピー）
                ├── source_id.npy       # (M,)  uint16   各点の由来ソースID
                └── local_id.npy        # (M,)  int32    由来ソース内でのインデックス
```

`revs/<rev>.json`（目録）は、その世代のソース・個体の**完全な状態**を持つ（差分ではない）。
変更のなかったオブジェクトも省略せず、前の世代の`ref`をそのまま書き写す。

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
      "name": "tree_369460_8074920_01.las",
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

| キー | 意味 |
|---|---|
| `rev` / `parent` | この目録自身のrev ID／1つ前の世代（`project.json`を失った際の再構成に使う） |
| `created_at` | 目録の生成時刻（UTC）。rev ID自体には時刻を持たせない |
| `next_source_id` / `next_tree_id` | 次に発行するID（単調増加） |
| `sources[sid].ref` / `trees[tid].ref` | そのオブジェクトの実データ（`data/`以下）を書いた世代のrev ID。世代ごとに更新されるとは限らず、未編集なら前の世代の値をそのまま引き継ぐ |
| `sources[sid].n_points` / `n_assigned` | 全点数／個体へ分類済みの点数（未分類%の算出に使うキャッシュ） |
| `trees[tid].sources` | 由来ソースIDごとの点数の内訳 |
| `bbox` | `[min, max]`（表示範囲・カメラ初期化用のキャッシュ） |

- オブジェクトキー（`"1"`, `"7"`など）は必ず文字列。読み込み時に整数へ変換する
- 色（source_colors / tree_colors）とview_state（表示/非表示・ロック・クリップ）は保存しない。
  開くたびに`PALETTE_COLORS`とデフォルト値から再割り当てされる
- 詳細は `docs/data_structure_v3.md` §4.2 を参照

- 未分類点と個体分類済みの点は、メモリ上では重複しない2つのプール（未分類プール／個体プール）
  として扱う。個体は由来ソースの`source_id`/`local_id`を自分で持つため、
  **由来ソースをロードしなくても個体の分類をやり直したりエクスポートしたりできる**。
- **オブジェクト単位のバージョン管理**。編集されたソース・個体だけが新しい世代の版として
  書かれ、変更のないものは前の世代の版をそのまま参照し続ける。目録は世代ごとに、どのIDが
  どの版（`<rev>`）を使うかを記録する。
- **保存は自動。** 手動の「保存」操作は無く、個体を作成するたびにアプリが自動で新しい世代を
  書き出す（色・表示・ロック・クリップは対象外。保存対象外のまま）。
- **既存ファイルは一切書き換えない。** 保存・インポートはすべて「新しい名前のファイルを作る」
  だけで完結し、コミット点は`project.json`の置換1回のみ。中断しても中間状態は生まれず、
  参照されないファイルが残るだけで、次回開いたときのゴミ回収で片付く。
- **2世代（現在と1つ前）を常にディスク上に保持する。** 起動時の検証は「目録が参照するファイルが
  実在するか」の確認のみで、失敗した場合は1つ前の世代で開き直せる。整合性検証・リペアの
  コマンドは無い。
- 詳細なデータ構造・rev IDの採番規則・不変条件・起動時の検証手順は `docs/data_structure_v3.md`
  を参照。メモリモデル（2プール構成）・UI構成・実装の簡略化は `docs/data_structure.md` を参照
  （永続層の節はv3に置き換わっているので先頭の注記を参照）。