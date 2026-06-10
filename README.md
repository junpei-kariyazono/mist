# ── 素材（触らない）──
sources = {
    "a.las": np.array([[x,y,z], ...]),  # 全点
    "b.las": np.array([[x,y,z], ...]),
}

# ── 個体（手動で作る）──
trees = {
    "tree_001": {
        "a.las": np.array([4, 6, 8]),
        "b.las": np.array([5, 17]),
    }
}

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