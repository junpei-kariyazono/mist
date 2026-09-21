"""クリック位置に最も近い可視点を探す（Identify / Set Center 共通）。

docs/identify_speed_plan.md §4。

Qtにもvispyにも`TreeStore`にも依存しない純numpy（呼び出し側が`pool_xyz`と
`visible_indices`と投影行列を渡す）。`core/cloud_distance.py`と同じ立ち位置で、
tests/から手で組んだ小さなndarrayだけで叩ける。

考え方は「20px四方に入るかどうかは、同次座標を割り算する前に判定できる」の一点
（§4.1）。画面全体ぶんの正確なスクリーン座標を作ってから捨てる必要は無い。

- §4.1: クリック位置 ±radius_px の正方形は、ワールド座標の4本の1次不等式
  `gi = a_i @ p + c_i >= 0` に変換できる（`pick_planes`）。`g1 + g2 = 2R·w` なので、
  4本すべてを満たせば自動的に `w >= 0` になり、`w > 0` を別に確かめる必要はない。
- §4.2: 正方形は半径Rの円を含むので、正方形内の最近傍が距離Rを超えていれば
  円の中には1点も無い。よって「4本を通った候補だけ本当の距離を出し、最後に
  `d2 > radius**2` で弾く」という呼び出し側の半径判定は今も必要（生き残らせる）。
- §4.3: 中間結果 `(4,C)` は行方向に連続なバッファへ書き、クリック1回につき
  1個だけ確保して全プールで使い回す。
- §4.4: 軸平行な箱の上での1次式の最大値は、軸ごとに大きい方の角を足せば出る
  （8個の角を並べる必要はない）。どれか1本でも箱上の最大値が負なら、その箱の
  中の点は1つも不等式を満たせない＝1点も触らずにプールごと棄却できる。
  実体より広い箱を渡してよい（広い箱で棄却できるなら狭い箱でも棄却できる）。
"""

from __future__ import annotations

import numpy as np

# 1チャンクの点数。中間結果 (4,C) がL3に収まる大きさで最速（docs/identify_speed_plan.md §3.3の実測）。
# ポリゴン選択の_PROJECT_CHUNK(200万点)とは性質が違うので値を揃えない（§7-2）。
PICK_CHUNK = 262_144


def pick_planes(M: np.ndarray, screen_pt, radius_px: float) -> tuple[np.ndarray, np.ndarray]:
    """クリック位置を中心とする ±radius_px の正方形を、ワールド座標の4本の1次不等式にする。

    戻り値 (a, c) は a[i] @ p + c[i] >= 0 を4本すべて満たすことが
    「点pはその正方形の中に投影される（かつカメラの前にある）」と同値になるよう作る
    （§4.1）。w > 0 の判定を別に持つ必要は無い（g1 + g2 = 2R·w のため）。

    Parameters
    ----------
    M         : (4,4) scene→canvasの合成同次変換行列（行ベクトル規約、
                PointCloudScene.screen_projection_matrix() の戻り値）
    screen_pt : (2,)  クリック位置（canvas座標）
    radius_px : float 正方形の半径（px）

    Returns
    -------
    a : (4,3) C連続
    c : (4,)
    """
    cx = float(screen_pt[0])
    cy = float(screen_pt[1])
    r = float(radius_px)
    A = M[:3, :]
    b = M[3, :]
    a = np.stack([
        A[:, 0] - (cx - r) * A[:, 3],
        (cx + r) * A[:, 3] - A[:, 0],
        A[:, 1] - (cy - r) * A[:, 3],
        (cy + r) * A[:, 3] - A[:, 1],
    ])
    c = np.array([
        b[0] - (cx - r) * b[3],
        (cx + r) * b[3] - b[0],
        b[1] - (cy - r) * b[3],
        (cy + r) * b[3] - b[1],
    ])
    return np.ascontiguousarray(a), c


def box_rejects(a: np.ndarray, c: np.ndarray, bbox) -> bool:
    """軸平行な箱の中に候補が1点も入り得ないならTrue（§4.4）。

    1次式の箱の上での最大値は軸ごとに大きい方を採れば出る。どれか1本でも
    最大値が負なら、その箱の中の点は1つも不等式を満たせない。

    bbox は ((x_min,y_min,z_min), (x_max,y_max,z_max))（core.project_store.BBox）。
    **実体より広い箱を渡してよい**（広い箱で棄却できるなら狭い箱でも棄却できる）。
    Trueなら「1点も触らずに飛ばしてよい」。Falseは「入るかもしれない」でしかない。
    """
    lo = np.asarray(bbox[0], dtype=np.float64)
    hi = np.asarray(bbox[1], dtype=np.float64)
    upper = np.where(a > 0.0, a * hi, a * lo).sum(axis=1) + c
    return bool((upper < 0.0).any())


def nearest_on_screen(xyz: np.ndarray, indices: np.ndarray, M: np.ndarray,
                      a: np.ndarray, c: np.ndarray, screen_pt,
                      chunk: int = PICK_CHUNK,
                      buf: np.ndarray | None = None) -> tuple[int | None, float]:
    """プール1つ分。正方形に入る点のうち、クリック位置に最も近い行番号と距離²を返す。

    見つからなければ (None, inf)。距離²は正方形の角のぶん radius² を超え得るので、
    呼び出し側で radius² と比べて捨てること（§4.2）。

    - チャンク単位。全候補ぶんの (K,3) コピーは作らない
    - クリップも高さ絞りも無いプール（len(indices) == len(xyz)）では
      gatherせずスライスで読む
    - 4本の不等式を (4,C) の行方向に一括評価し、生き残りにだけ本当の距離を出す
    - buf は (4, chunk) 以上の作業配列。全プールで使い回す（§4.3）

    Returns
    -------
    (row, d2) : row は xyz への行番号（indices の添字ではない）
    """
    n = len(indices)
    if n == 0:
        return None, np.inf
    full = (n == len(xyz))  # クリップも高さ絞りも無い → gatherしない
    A = M[:3, :]
    b = M[3, :]
    if buf is None:
        buf = np.empty((4, min(chunk, n)), dtype=np.float64)

    best_row: int | None = None
    best_d2 = np.inf
    pt = np.asarray(screen_pt, dtype=np.float64)

    for s in range(0, n, chunk):
        rows = indices[s:s + chunk]
        k = len(rows)
        sub = xyz[s:s + k] if full else xyz[rows]

        g = buf[:, :k]
        np.matmul(a, sub.T, out=g)      # (4,k) 行方向に連続
        g += c[:, None]
        m = g[0] >= 0.0
        m &= g[1] >= 0.0
        m &= g[2] >= 0.0
        m &= g[3] >= 0.0
        ci = np.flatnonzero(m)
        if len(ci) == 0:
            continue

        cand = sub[ci]
        h = cand @ A + b
        w = h[:, 3]
        ok = w > 0.0                     # 光学中心ちょうどの退化点を落とす（§4.1）
        if not ok.any():
            continue
        xy = h[:, :2] / np.where(ok, w, 1.0)[:, None]
        d2 = np.where(ok, ((xy - pt) ** 2).sum(axis=1), np.inf)
        j = int(np.argmin(d2))
        if d2[j] < best_d2:
            best_d2 = float(d2[j])
            best_row = int(rows[ci[j]])

    return best_row, best_d2
