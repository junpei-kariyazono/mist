"""ui/export_dialog.py・ui/select_pane.py・ui/widgets.py のグループ見出し一括選択・
選択件数表示の確認（docs/export_select_header_plan_v02.md §8）。

`_group_check_state`（ui/widgets.py）・`_split_sizes`（ui/select_pane.py）・
`_format_selection_count`（ui/export_dialog.py）はどれも`QApplication`を必要としない
純関数。`ui/export_dialog.py`のimport連鎖は`ui.select_pane`→`ui.widgets`まで伸びるが、
モジュール読み込み時にウィジェットを作らないので`QApplication`は要らない
（tests/test_action_delegate.py と同じ立ち位置）。
"""

from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QStandardItem, QStandardItemModel

from ui.widgets import _group_check_state
from ui.select_pane import _split_sizes
from ui.export_dialog import _format_selection_count


# ── _group_check_state（ui/widgets.py） ──────────────────────────

def test_group_check_state_no_rows():
    assert _group_check_state([]) == Qt.Unchecked


def test_group_check_state_all_checked():
    assert _group_check_state([True, True, True]) == Qt.Checked


def test_group_check_state_all_unchecked():
    assert _group_check_state([False, False]) == Qt.Unchecked


def test_group_check_state_mixed():
    assert _group_check_state([True, False, True]) == Qt.PartiallyChecked


def test_group_check_state_mixed_leading_false():
    assert _group_check_state([False, True]) == Qt.PartiallyChecked


def test_group_check_state_single_checked():
    assert _group_check_state([True]) == Qt.Checked


def test_group_check_state_single_unchecked():
    assert _group_check_state([False]) == Qt.Unchecked


def test_group_check_state_checked_and_partial_differ():
    assert Qt.Checked != Qt.PartiallyChecked


# ── _split_sizes（ui/select_pane.py） ─────────────────────────────

def test_split_sizes_empty():
    assert _split_sizes([], [], 400) == []


def test_split_sizes_one_pane():
    # ペインが1つなら全部渡す
    assert _split_sizes([100], [50], 400) == [400]


def test_split_sizes_both_fit():
    # 両方入りきる → 必要なだけ渡し、余りは大きい方へ
    assert _split_sizes([100, 200], [50, 50], 400) == [100, 300]


def test_split_sizes_exactly_fit():
    assert _split_sizes([150, 250], [50, 50], 400) == [150, 250]


def test_split_sizes_proportional():
    # 入りきらない → 必要量の比で割る
    assert _split_sizes([200, 600], [50, 50], 400) == [100, 300]


def test_split_sizes_respects_floor():
    # 比だけで割ると上が4pxになる場面でも、下限は割らない
    sizes = _split_sizes([10, 990], [80, 80], 400)
    assert sizes[0] == 80


def test_split_sizes_total_is_preserved_when_fitting():
    # 入りきる場合は合計がtotalに一致する（余りを捨てない）
    assert sum(_split_sizes([100, 200], [50, 50], 400)) == 400


# ── _format_selection_count（ui/export_dialog.py） ────────────────

def test_format_selection_count_both_groups():
    assert _format_selection_count([("Source", 3, 14), ("Tree", 40, 40)]) == "Source: 3/14   Tree: 40/40"


def test_format_selection_count_single_group():
    assert _format_selection_count([("Tree", 5, 5)]) == "Tree: 5/5"


def test_format_selection_count_empty():
    assert _format_selection_count([]) == ""


# ── 一括チェックの計算量（ui/select_pane.py） ─────────────────────
# docs/export_select_all_speed_plan.md §2.3。`_GroupPane._on_header_clicked` が
# `_syncing` を `dataChanged` の emit の**後**まで維持しなければならない理由を、
# Qt の挙動そのものとして固定する。


def _checkable_model(n: int) -> QStandardItemModel:
    model = QStandardItemModel()
    for i in range(n):
        item = QStandardItem(f"n{i}")
        item.setCheckable(True)
        item.setCheckState(Qt.Checked)
        model.appendRow(item)
    return model


def test_block_signals_silences_the_bulk_loop():
    """`blockSignals`中の`setCheckState`は`itemChanged`を1本も出さない。"""
    model = _checkable_model(5)
    seen = []
    model.itemChanged.connect(lambda item: seen.append(item.row()))
    model.blockSignals(True)
    try:
        for r in range(5):
            model.item(r).setCheckState(Qt.Unchecked)
    finally:
        model.blockSignals(False)
    assert seen == []


def test_range_data_changed_reemits_item_changed_per_row():
    """範囲`dataChanged`を1回emitすると、QStandardItemModelが行数ぶんの
    `itemChanged`に展開し直す。「行数ぶんの通知を1本にまとめる」は成立しない。"""
    model = _checkable_model(5)
    seen = []
    model.itemChanged.connect(lambda item: seen.append(item.row()))
    model.dataChanged.emit(model.index(0, 0), model.index(4, 0), [Qt.CheckStateRole])
    assert seen == [0, 1, 2, 3, 4]
