"""
cloud_distance.py
==================
2つの点群間の最短距離（C2C: Cloud-to-Cloud）を求めるGUI非依存の純関数
（docs/c2c_distance_plan.md §4）。

読むのはメモリ上の`xyz`配列だけで、`.npy`も目録も一切開かない。`TreeStore`もQtも
importしないので、pytestで小さなndarrayを手で組んで叩ける（計画§5.2）。

**距離は3D（XYZのユークリッド距離）。`core/adjacency.py`のXY水平距離とは目的も式も
別物である**（計画§1.2）。`adjacency.bbox_gap_xy`は「隣のタイルを一緒にロードしたい」
という目的でZを落としているが、C2Cは「この個体は隣とどれだけ分離できているか」を
見るための機能なので、Zを落とすと意味が変わる（真上に重なった樹冠の距離が0になる）。

**間引きなし（`step=None`、既定）のとき厳密解になる**。ターゲットのbbox`[lo, hi]`
と、相手からの任意の上界`d`（真の最短距離以上であることさえ言えればよい）があれば、
bboxを`d`だけ広げた箱の外の点はどう転んでも最短距離の候補になりえない（軸ごとの差が
`d`を超えるため、計画§4.1）。よって上界を粗いサブサンプルから取り、箱の外を捨てて
から残りだけ厳密に測っても答えは変わらない。KD木はターゲット側に1本だけ作る
（相手ごとに作り直すと、相手が数百万点のときの構築コストが相手の件数だけ発生する、
計画§3.6）。

**`step`を指定すると、追加でストライド間引きが入る**（実機で数百万点のKD木構築・
箱マスクが数秒かかることが分かったための高速化フォローアップ、コミット5354709
「acceralate c2c calculation」の単純な`xyz[::step]`方式を踏襲、計画§12）。
`_stride_decimate`は`xyz[::step]`で等間隔に間引くだけ — 元の点群の**部分集合**に
しかならないので、返る距離は「真の最短距離以上」という向きでしか狂わない
（部分集合に対する最近傍距離は、全体に対する最近傍距離を下回れない）。近い/触れて
いる物を誤って「離れている」と過大評価する可能性はあるが、誤って「近い」と
過小評価することはない。ターゲットのbbox（枝刈り境界）は間引き前の元の点群から
計算する — 枝刈りの安全性の証明はターゲットの真のbboxに依存するため、間引きの
有無に関わらず崩さない。

以前はボクセルグリッド単位で間引く方式（占有ボクセルごとに1点残す）を実装したが、
密度を安価に見積もるための事前チェック・ビットパックした整数キーでの重複排除など
実装がかなり複雑になった上、疎な点群（航空機LiDARタイルなど）では間引いてもほぼ
点数が減らず、間引き処理自体のコストが素の処理より遅くなるケースがあった
（詳細はdocs/c2c_distance_plan.md §11）。単純なストライド間引きは密度を判定
しない分、疎な点群でも一律に効いてしまい近似誤差が数十cm〜m級になりうるが、
実装が大幅に簡潔になる（計画§12）。

**点数が`_DOWNSAMPLE_MIN_POINTS`（既定10万点）未満なら間引かない。** 素の処理
（KD木構築・箱マスク）が既に数十ms程度で終わる規模では、間引いても速度はほぼ
変わらず精度だけ落ちるため。

関数一覧：
──────────────────────────────────────
_stride_decimate     ：　点群を`step`おきの等間隔ストライドで間引く（`_DOWNSAMPLE_MIN_POINTS`
                     未満はそのまま返す）
build_index          ：　ターゲット点群のKD木を1本作る（0点ならNone。step指定で間引いてから構築）
min_distance         ：　ターゲットと相手1つの最短距離（計画§4.1。step指定時は真の値以上の近似）
min_distance_to_many ：　相手それぞれについて最短距離を求める（KD木とbboxは1度だけ作る）
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

import numpy as np
from scipy.spatial import cKDTree

_SAMPLE_CAP = 20_000     # 上界を取るためのサブサンプルの上限点数（計画§3.3）
_DOWNSAMPLE_MIN_POINTS = 100_000   # これ未満は間引かない（速度は変わらず精度だけ落ちるため、計画§12）

DEFAULT_DOWNSAMPLE_STEP = 10   # C2Cの既定の間引きストライド・約10%を対象にする（計画§12）


def _stride_decimate(xyz: np.ndarray, step: int | None,
                      min_points: int = _DOWNSAMPLE_MIN_POINTS) -> np.ndarray:
    """点群を`step`おきの等間隔ストライドで間引く（`xyz[::step]`）。

    ストライドで抜き出した点は必ず元の配列に実在する点であり、返り値は常に`xyz`の
    部分集合であり続ける（計画§12 — 最短距離が真の値を下回らない、という保証の根拠）。

    `step`が`None`・`1`以下、または`xyz`が`min_points`未満なら間引かずにそのまま
    返す。`min_points`は実運用では既定の`_DOWNSAMPLE_MIN_POINTS`（10万点）を使う
    想定で、小さい配列でも間引きの挙動そのものをテストできるようテスト側からだけ
    差し替え可能にしている。
    """
    if step is None or step <= 1 or len(xyz) < min_points:
        return xyz
    return xyz[::step]


def build_index(xyz: np.ndarray, step: int | None = None,
                 min_points: int = _DOWNSAMPLE_MIN_POINTS) -> cKDTree | None:
    """ターゲット点群のKD木を1本作る。0点なら`None`（計画§3.7）。

    `step`を指定すると、構築前にストライド間引きをかけて木を縮める
    （数百万点のターゲットで構築コストが数秒かかるため、計画§3.6/§12）。
    """
    xyz = _stride_decimate(xyz, step, min_points=min_points)
    if len(xyz) == 0:
        return None
    return cKDTree(xyz)


def min_distance(index: cKDTree | None, target_lo: np.ndarray, target_hi: np.ndarray,
                  other_xyz: np.ndarray, sample_cap: int = _SAMPLE_CAP,
                  step: int | None = None,
                  min_points: int = _DOWNSAMPLE_MIN_POINTS) -> float | None:
    """ターゲットと相手1つの最短距離。相手かターゲットが0点なら`None`。

    `step=None`（既定）なら3D・厳密（計画§4.1）。指定すると、まず相手をストライド
    間引きしてから同じ手順を行う — 間引きは相手の部分集合を作るだけなので、
    返る値は真の最短距離以上にしかならない（計画§12）。

    1) 相手を等間隔に間引いたサブサンプルをターゲットのKD木に問い合わせ、最短距離の
       粗い上界`d_upper`を得る（サブサンプルは相手の部分集合なので、その最小値は必ず
       真の最短距離以上＝正しい上界、計画§4.1）。
    2) ターゲットのbboxを`d_upper`だけ広げた箱の外にある相手の点は、最短距離の
       候補になりえない（同§4.1の証明）。箱の外を切り捨てる。
    3) 生き残った点だけ厳密に問い合わせ、`d_upper`との最小値を返す
       （間引きで落とした点が答えだった場合も、必ず箱の中に残るので拾い直される）。
    """
    if index is None or index.n == 0 or len(other_xyz) == 0:
        return None

    other_xyz = _stride_decimate(other_xyz, step, min_points=min_points)
    if len(other_xyz) == 0:
        return None

    sub_step = max(1, len(other_xyz) // sample_cap)
    d_upper = float(index.query(other_xyz[::sub_step], k=1, workers=-1)[0].min())
    if d_upper == 0.0:
        return 0.0

    keep = np.all((other_xyz >= target_lo - d_upper)
                  & (other_xyz <= target_hi + d_upper), axis=1)
    surv = other_xyz[keep]
    if len(surv) == 0:
        return d_upper

    return min(d_upper, float(index.query(surv, k=1, workers=-1)[0].min()))


def min_distance_to_many(target_xyz: np.ndarray,
                          others: Mapping,
                          on_progress: Callable[[int, int], None] | None = None,
                          sample_cap: int = _SAMPLE_CAP,
                          step: int | None = None,
                          min_points: int = _DOWNSAMPLE_MIN_POINTS) -> dict:
    """ターゲットのKD木とbboxを1度だけ作り、`others`の各相手との最短距離を求める。

    `others`は`{任意のキー: (M,3) float64}`。キーの語彙はここでは一切関知しない
    （呼び出し側の都合、計画§2.5/§4.2）。ターゲットが0点なら`others`の中身を見ずに
    全キー`None`を返す（計画§3.7）。

    `step`はターゲット（KD木構築前）・相手（`min_distance`内）の両方に渡される。
    枝刈り境界の`lo`/`hi`は**間引き前の`target_xyz`**から計算する — 間引きの有無に
    関わらず枝刈りの安全性の証明を崩さないため（計画§12）。
    """
    index = build_index(target_xyz, step=step, min_points=min_points)
    if index is None:
        return {key: None for key in others}

    lo = target_xyz.min(axis=0)
    hi = target_xyz.max(axis=0)
    out = {}
    total = len(others)
    for i, (key, xyz) in enumerate(others.items(), start=1):
        out[key] = min_distance(index, lo, hi, xyz, sample_cap, step=step, min_points=min_points)
        if on_progress is not None:
            on_progress(i, total)
    return out
