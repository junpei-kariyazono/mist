<p align="center">
  <img src="icon.png" width="200">
</p>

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