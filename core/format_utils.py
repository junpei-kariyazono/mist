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
filter_names        ：　名前にqueryを含むidだけを返す（プロジェクトパネルの個体検索/フィルタ用）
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


def filter_names(names: dict[int, str], query: str) -> list[int]:
    """名前に query（大文字小文字を区別しない部分一致）を含むidだけを返す。

    query が空文字なら全件を返す。names の挿入順を維持する。
    """
    if not query:
        return list(names.keys())
    q = query.lower()
    return [ident for ident, name in names.items() if q in name.lower()]
