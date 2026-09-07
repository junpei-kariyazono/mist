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

# ディレクトリ構造
```txt
MIST/
├── main.py              # アプリケーションのエントリーポイント（司令塔）
├── core/                # データ管理・ファイルI/Oなどのバックエンドロジック
│   ├── las_io.py        # LASファイルのエクスポート（xyzのみ）
│   ├── project_store.py # プロジェクトフォルダの読み書き（project.json + Sources/ + Trees/）、
│   │                     # LASインポート、整合性検証・リペア、複数ファイルの一括コミット
│   ├── tree_store.py    # 樹木個体・表示状態のデータ管理（メモリ上、未分類/個体の2プール構成）
│   └── format_utils.py  # 右パネル向けのGUI非依存な表示ヘルパー
└── ui/                  # ユーザーインターフェースに関わるコンポーネント
    ├── left_panel.py    # 左サイドパネル（プロジェクト操作・選択・クリップ・高さフィルタ）
    ├── right_panel.py   # 右サイドパネル（プロジェクト一覧・ロード済み一覧）
    ├── export_dialog.py # LASエクスポート対象選択ダイアログ
    ├── widgets.py        # 両パネル共通のUI部品
    └── scene.py         # Vispyを用いた超高速3D点群ビューア（ポリゴン選択）
```

# プロジェクトフォルダ構造

点群は遅延ロード方式で管理する。プロジェクトを開いた直後は`project.json`のみを読み、
実際の点群（`.npy`）はソース・個体を右クリックでロードするまでメモリに載らない。

```txt
<プロジェクトフォルダ>/
├── project.json               # json_version, ソース/個体のメタ情報（点数・未分類%・bbox等）
├── Sources/
│   └── 0001/                  # ソースID（4桁ゼロ埋め、表示名はproject.jsonのみが持つ）
│       ├── xyz.npy            # (N,3) float64  不変（インポート時に確定した全点の座標）
│       └── assignment.npy     # (N,)  int32    0=未分類、n>0=個体n
└── Trees/
    └── 0001/                  # 個体ID（4桁ゼロ埋め）
        ├── xyz.npy            # (M,3) float64  個体に属する点（Sourcesからのコピー）
        ├── source_id.npy      # (M,)  uint16   各点の由来ソースID
        └── local_id.npy       # (M,)  int32    由来ソース内でのインデックス
```

- 未分類点と個体分類済みの点は、メモリ上では重複しない2つのプール（未分類プール／個体プール）
  として扱う。個体は由来ソースの`source_id`/`local_id`を自分で持つため、
  **由来ソースをロードしなくても個体の分類をやり直したりエクスポートしたりできる**。
- 保存・インポートは複数ファイルにまたがる書き込みを1回のマニフェストコミットにまとめて行い、
  途中で中断してもプロジェクトを開き直した時点で自動的に復旧する。
- 詳細なデータ構造・不変条件・整合性検証とリペアの仕様は `docs/data_structure.md` を参照。