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
│   ├── las_io.py        # LASファイルの読み込み・エクスポート
│   ├── project.py       # プロジェクトの保存・復元（JSON/NPZ形式）
│   └── tree_store.py    # 樹木個体・表示状態のデータ管理（メモリ上）
└── ui/                  # ユーザーインターフェースに関わるコンポーネント
    ├── panel.py         # 左サイドパネル（各種操作・フィルター・ツリー一覧）
    └── scene.py         # Vispyを用いた超高速3D点群ビューア（ポリゴン選択）
```

# データ保持構造
```txt
# ── 素材（触らない）──
sources = {
    "a.las": np.array([[x,y,z], ...]),  # 全点
    "b.las": np.array([[x,y,z], ...]),
}
```
```txt
# ── 個体（手動で作る）──
trees = {
    "tree_001": {
        "a.las": np.array([4, 6, 8]),
        "b.las": np.array([5, 17]),
    }
```
```txt
# ── 表示状態 ──
view_state = {
    "z_filter": [z_lo, z_hi],
    "visible_indices": {
        "a.las": np.array([...]),  # 今表示中の点
        "b.las": np.array([...]),
    },
    "clip_history": deque(maxlen=10),  # 最大10回分
    "locked_trees": ["tree_001"],
}
```