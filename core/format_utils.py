"""
format_utils.py
================
GUIに依存しない表示用の純粋関数（docs/data_structure.md §11）。

プロジェクトパネル・高さクリップの範囲変更で使う、Qtに依存しない小さなロジックを集める。
core/ 配下に置くことで `tests/` の既存の方針（core/ のみをユニットテストする）のまま
テスト対象にできる。

関数一覧：
──────────────────────────────────────
format_point_count  ：　点数を "5.2M pt" 等の短い表記に整形する（プロジェクトパネルの点数表示用）
clamp_height_range  ：　既存のheight_rangeを新しいZ範囲へクランプする（§11.4）
square_xy_extent    ：　XY bboxを包む正方形の(中心x, 中心y, 1辺)を返す（高さクリップのプレビュー平面用）
height_slider_bounds：　Zスライダーの範囲を実測Zと適用中height_rangeの和から決める（高さクリップ用）
"""

from __future__ import annotations


def format_point_count(n: int) -> str:
    """点数を "5.2M pt" / "128.0K pt" / "523 pt" のように短く整形する。"""
    n = int(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M pt"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K pt"
    return f"{n} pt"


def clamp_height_range(
    current: tuple[float, float] | None,
    bounds: tuple[float, float],
) -> tuple[float, float] | None:
    """既存の height_range を新しい Z 範囲 bounds=(z_min, z_max) へクランプする（§11.4）。

    - current が None（フィルタ未適用）なら None のまま返す
    - クランプの結果 z_min >= z_max になった場合は None を返す（全表示に戻す）
    """
    if current is None:
        return None
    lo, hi = bounds
    z_min, z_max = current
    z_min = max(z_min, lo)
    z_max = min(z_max, hi)
    if z_min >= z_max:
        return None
    return (z_min, z_max)


def square_xy_extent(
    xy_bounds: tuple[float, float, float, float],
    margin: float = 1.2,
) -> tuple[float, float, float]:
    """XY範囲を包む正方形の (中心x, 中心y, 1辺) を返す。

    1辺 = max(dx, dy) * margin。長辺に合わせるので、細長い点群でも
    平面が点群を確実に覆う。退化（1点だけ等）に備えて下限を入れる。
    """
    x_min, x_max, y_min, y_max = xy_bounds
    cx = (x_min + x_max) / 2.0
    cy = (y_min + y_max) / 2.0
    side = max(x_max - x_min, y_max - y_min) * margin
    return cx, cy, max(side, 1e-6)


def height_slider_bounds(
    measured: tuple[float, float],
    applied: tuple[float, float] | None,
    min_span: float = 1e-6,
) -> tuple[float, float]:
    """Height ClipのZスライダーの範囲を決める（docs/height_clip_z_bounds_plan.md §1.3）。

    measured : 表示中の点の実測Z範囲 (z_min, z_max)
    applied  : いまTreeStoreに適用されているheight_range。Noneならフィルタ未適用

    適用中の帯を**必ず含む**ように和を取る。実測側だけに切ると、Hideで上が消えた状態で
    Editに入ったときに適用中の値がスライダーで表現できず、ユーザーが何も動かしていないのに
    Applyが範囲を狭めてしまう。

    退化（1点だけ／完全に水平な断面）に備え、幅の下限を入れる。幅0のQSliderは
    setRange(lo, lo) で握りが動かず、Editに入っても何もできない状態になる。
    """
    z_lo, z_hi = measured
    if applied is not None:
        z_lo = min(z_lo, applied[0])
        z_hi = max(z_hi, applied[1])
    if z_hi - z_lo < min_span:
        z_hi = z_lo + min_span
    return z_lo, z_hi
