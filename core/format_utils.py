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

[Height Clip 下部バー（docs/height_clip_bottom_bar_plan.md §5.1）]
slider_x_at         ：　RangeSliderの値 → 溝の中のx座標
slider_value_at     ：　RangeSliderのx座標 → 値（lo/hiでクランプ）
nearest_handle      ：　クリック位置に近い方のハンドル("lo"/"hi")を返す（等距離・重なり時は中点比較）
clamp_handles       ：　(lo_val, hi_val)を bounds 内かつ lo<=hi に整える（範囲外・逆転を直す）
dim_color           ：　Height ClipのEdit中、帯の外の点を描く「元の色を背景へ寄せた暗い色」
overlay_bottom_rect ：　3Dビュー中央下オーバーレイの(x, y, w, h)を決める
overlay_corner_rect ：　3Dビュー右下オーバーレイ（XYZコンパス）の(x, y, w, h)を決める
format_height_range ：　左パネルの有効範囲ラベルの文言 "Range: 12.30 – 18.40" / "Range: off"
"""

from __future__ import annotations

SCENE_BG_RGB = (0.102, 0.102, 0.102)  # ui/scene.py の SceneCanvas(bgcolor='#1a1a1a') と同じ値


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


# ──────────────────────────────────────
# Height Clip 下部バー（RangeSlider / HeightClipBar の座標計算、
# docs/height_clip_bottom_bar_plan.md §5.1）
# ──────────────────────────────────────

def slider_x_at(value: float, lo: float, hi: float, x0: float, width: float) -> float:
    """RangeSliderの値をその溝の中のx座標へ変換する。

    width<=0（まだレイアウトされていない）と hi<=lo（退化）はどちらもx0を返す。
    """
    if width <= 0 or hi <= lo:
        return x0
    frac = (value - lo) / (hi - lo)
    frac = min(1.0, max(0.0, frac))
    return x0 + frac * width


def slider_value_at(x: float, lo: float, hi: float, x0: float, width: float) -> float:
    """RangeSlider上のx座標を値へ変換する（loとhiの間にクランプ）。

    width<=0 と hi<=lo はどちらもloを返す（slider_x_atと対の退化処理）。
    """
    if width <= 0 or hi <= lo:
        return lo
    frac = (x - x0) / width
    frac = min(1.0, max(0.0, frac))
    return lo + frac * (hi - lo)


def nearest_handle(x: float, x_lo: float, x_hi: float) -> str:
    """クリック位置xに近い方のハンドルを返す（"lo" / "hi"）。

    距離の比較は中点との比較と等価（x - x_lo < x_hi - x ⟺ x < (x_lo+x_hi)/2）なので、
    中点比較1本にまとめられる。ハンドルが重なっている（x_lo == x_hi）ときも中点は
    その重なり位置と一致するため、同じ式で「左をクリックしたらlo、右ならhi」を表せる。
    等距離（ちょうど中点）のときは "lo" を返す。
    """
    mid = (x_lo + x_hi) / 2.0
    return "lo" if x <= mid else "hi"


def clamp_handles(
    lo_val: float, hi_val: float, bounds: tuple[float, float],
) -> tuple[float, float]:
    """(lo_val, hi_val) を bounds=(b_lo, b_hi) 内へクランプし、lo<=hi を保証する。

    範囲外にはみ出た分をそれぞれ bounds へ収めたあと、それでも lo>hi のままなら
    2値を入れ替える（どちらが「正しい」値かをこの関数は知らないため、情報を
    捨てずに順序だけ直す）。
    """
    b_lo, b_hi = bounds
    lo_val = min(max(lo_val, b_lo), b_hi)
    hi_val = min(max(hi_val, b_lo), b_hi)
    if lo_val > hi_val:
        lo_val, hi_val = hi_val, lo_val
    return lo_val, hi_val


def dim_color(
    rgb: list[float], factor: float = 0.3, bg: tuple[float, float, float] = SCENE_BG_RGB,
) -> list[float]:
    """Height ClipのEdit中、帯の外の点を描く「元の色を背景へ寄せた暗い色」を返す。

    単純な乗算（c * factor）ではなく背景へ寄せるのは、暗い色のソースが背景へ
    沈んで消えるのを避けるため（docs/height_clip_bottom_bar_plan.md §4.5）。
    """
    return [b + (c - b) * factor for c, b in zip(rgb[:3], bg)]


def overlay_bottom_rect(
    host_w: float, host_h: float, hint_h: float,
    margin: float = 16, min_w: float = 360, max_w: float = 880, ratio: float = 0.6,
) -> tuple[int, int, int, int]:
    """3Dビュー中央下に浮かべるオーバーレイの (x, y, w, h) を決める。

    幅は clamp(host_w * ratio, min_w, max_w)、高さは呼び出し側から渡された
    ウィジェットの sizeHint().height() をそのまま使う。下端から margin だけ
    上げ、左右は中央寄せにする。
    """
    w = max(min_w, min(max_w, host_w * ratio))
    x = (host_w - w) / 2.0
    h = hint_h
    y = host_h - h - margin
    return int(round(x)), int(round(y)), int(round(w)), int(round(h))


def overlay_corner_rect(
    host_w: float, host_h: float, size: float, margin: float = 16,
) -> tuple[int, int, int, int]:
    """3Dビュー右下に浮かべる正方形オーバーレイ（XYZコンパス）の (x, y, w, h) を決める。

    右端・下端から margin だけ内側に置く。中央下のバー（overlay_bottom_rect）とは
    ホスト幅がおよそ550px以上なら重ならない。
    """
    x = host_w - size - margin
    y = host_h - size - margin
    return int(round(x)), int(round(y)), int(round(size)), int(round(size))


def format_height_range(applied: tuple[float, float] | None) -> str:
    """左パネルの有効範囲ラベルの文言。未適用なら "Range: off"。"""
    if applied is None:
        return "Range: off"
    z_min, z_max = applied
    return f"Range: {z_min:.2f} – {z_max:.2f}"
