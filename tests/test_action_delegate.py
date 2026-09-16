"""ui/advance_table_dialog.py の操作列デリゲート化の確認
（docs/advance_open_speed_plan.md §10）。

`_ActionDelegate._button_rects` は `QRect` しか使わない `@staticmethod`、`_IdentItem` は
`QTableWidgetItem` のサブクラスで、どちらも `QApplication` を立てずに生成・呼び出しできる
（同計画§10で確認済み）。GUI/GLは一切起動しない。
"""

from __future__ import annotations

from PyQt5.QtCore import QRect
from PyQt5.QtWidgets import QTableWidgetItem

from ui.advance_table_dialog import (
    _BTN_GAP, _BTN_H, _BTN_PAD, _BTN_W, _IDENT_ROLE, _LOADED_ROLE,
    _ActionDelegate, _IdentItem,
)


def test_button_rects_do_not_overlap():
    left, right = _ActionDelegate._button_rects(QRect(0, 0, 60, 24))
    assert not left.intersects(right)


def test_button_rects_order_and_gap():
    left, right = _ActionDelegate._button_rects(QRect(0, 0, 60, 24))
    assert right.x() - left.right() - 1 == _BTN_GAP


def test_button_rects_left_margin():
    rect = QRect(0, 0, 60, 24)
    left, _right = _ActionDelegate._button_rects(rect)
    assert left.x() - rect.x() == _BTN_PAD


def test_button_rects_vertical_center():
    rect = QRect(0, 0, 60, 24)
    left, right = _ActionDelegate._button_rects(rect)
    assert abs(left.center().y() - rect.center().y()) <= 1
    assert abs(right.center().y() - rect.center().y()) <= 1


def test_button_rects_dimensions():
    left, right = _ActionDelegate._button_rects(QRect(0, 0, 60, 24))
    assert left.width() == _BTN_W and left.height() == _BTN_H
    assert right.width() == _BTN_W and right.height() == _BTN_H


def test_button_rects_relative_position_survives_scroll():
    rect = QRect(500, 300, 60, 24)
    left, right = _ActionDelegate._button_rects(rect)
    assert not left.intersects(right)
    assert right.x() - left.right() - 1 == _BTN_GAP
    assert left.x() - rect.x() == _BTN_PAD
    assert abs(left.center().y() - rect.center().y()) <= 1
    assert left.width() == _BTN_W and left.height() == _BTN_H


def test_size_hint_fits_both_buttons():
    delegate = _ActionDelegate.__new__(_ActionDelegate)
    size = _ActionDelegate.sizeHint(delegate, None, None)
    assert size.width() >= _BTN_PAD * 2 + _BTN_W * 2 + _BTN_GAP


def test_ident_item_holds_values():
    item = _IdentItem("tree", 7, True)
    assert item.data(_IDENT_ROLE) == ("tree", 7)
    assert item.data(_LOADED_ROLE) is True


def test_ident_item_lt_compares_ident_ascending():
    assert _IdentItem("tree", 3, False) < _IdentItem("tree", 10, False)


def test_ident_item_lt_reverse():
    assert not (_IdentItem("tree", 10, False) < _IdentItem("tree", 3, False))


def test_ident_item_lt_against_other_item_type_does_not_raise():
    _IdentItem("tree", 3, False) < QTableWidgetItem("a")
