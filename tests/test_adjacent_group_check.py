"""ui/adjacent_load_dialog.py のグループ見出しチェックボックスの3状態判定の確認
（docs/adjacent_select_header_plan.md §7）。

`_group_check_state` は `Qt.CheckState` しか使わないモジュール関数で、
`QApplication` を立てずに呼び出せる（tests/test_action_delegate.py と同じ立ち位置）。
"""

from __future__ import annotations

from PyQt5.QtCore import Qt

from ui.adjacent_load_dialog import _group_check_state


def test_no_rows_is_unchecked():
    assert _group_check_state([]) == Qt.Unchecked


def test_all_checked_is_checked():
    assert _group_check_state([True, True, True]) == Qt.Checked


def test_all_unchecked_is_unchecked():
    assert _group_check_state([False, False]) == Qt.Unchecked


def test_mixed_is_partially_checked():
    assert _group_check_state([True, False, True]) == Qt.PartiallyChecked


def test_leading_false_is_partially_checked():
    assert _group_check_state([False, True]) == Qt.PartiallyChecked


def test_single_checked_is_checked():
    assert _group_check_state([True]) == Qt.Checked


def test_single_unchecked_is_unchecked():
    assert _group_check_state([False]) == Qt.Unchecked


def test_checked_and_partially_checked_are_distinct():
    assert Qt.Checked != Qt.PartiallyChecked
