"""
text_match.py
==============
名前の部分一致でテーブルの行を絞り込むための、GUI非依存の純関数
（docs/advance_search_plan.md §4.1）。Qtを一切importしないので tests/ で検証できる
（core/format_utils.py と同じ立ち位置）。

個体名は人が付けるので日本語が入る。比較の前に NFKC 正規化と casefold をかけ、
「ＡＢＣ」＝「abc」、「ｽｷﾞ」＝「スギ」が一致するようにする。クエリは空白区切りで
AND とみなす（「杉 03」は両方を含む名前だけ）。NFKC が全角空白を半角にするので、
区切りの判定は str.split() で足りる。

関数一覧：
──────────────────────────────────────
normalize_for_search ：　NFKC正規化 + casefold（比較用の文字列にする）
matches_query        ：　haystackがqueryの全トークンを含むか（空クエリはTrue）
"""

from __future__ import annotations

import unicodedata


def normalize_for_search(s: str) -> str:
    """比較用に正規化する。NFKCで全角英数・半角カナを畳み、casefoldで大文字小文字を消す。"""
    return unicodedata.normalize("NFKC", s).casefold()


def matches_query(haystack: str, query: str) -> bool:
    """`haystack` が `query` の全トークンを含むか。

    クエリが空（または空白だけ）なら常にTrue＝絞り込まない。トークンはAND。
    """
    tokens = normalize_for_search(query).split()
    if not tokens:
        return True
    target = normalize_for_search(haystack)
    return all(token in target for token in tokens)
