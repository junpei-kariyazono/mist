"""ui/adjacent_load_dialog.py の行遮断理由の確認（docs/adjacent_skip_empty_plan.md §6.1）。

`_row_block_reason` は `Qt` すら使わないモジュール関数で、`QApplication` を立てずに
呼び出せる（tests/test_adjacent_group_check.py と同じ立ち位置）。
"""

from __future__ import annotations

from ui.adjacent_load_dialog import _row_block_reason


def test_loaded_wins_even_with_remaining():
    assert _row_block_reason(loaded=True, remaining=100) == "Loaded"


def test_loaded_wins_over_remaining_zero():
    assert _row_block_reason(loaded=True, remaining=0) == "Loaded"


def test_remaining_zero_is_blocked():
    assert _row_block_reason(loaded=False, remaining=0) == "Empty"


def test_remaining_nonzero_is_not_blocked():
    assert _row_block_reason(loaded=False, remaining=1) is None


def test_remaining_none_is_not_blocked():
    # 個体の行はremaining=Noneで渡される。`if not remaining`と書くと
    # ここが誤って遮断されてしまう（0とNoneを混同するバグの回帰防止）。
    assert _row_block_reason(loaded=False, remaining=None) is None
