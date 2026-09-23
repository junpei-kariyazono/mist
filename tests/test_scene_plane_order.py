"""
test_scene_plane_order.py
==========================
vispy の描画順規則（`children.sort(key=lambda ch: ch.order)`、安定ソート、
`vispy/scene/canvas.py:342`）を偽ノードで複製し、`order=HEIGHT_PLANE_ORDER` の板が
追加順に関係なく必ず最後に来ることを検証する（docs/height_clip_edit_polish_plan.md §2.1/§4.1）。

`PointCloudScene` は vispy の `SceneCanvas` を扱うため import すると GL 依存がテストスイートへ
漏れる（`tests/test_scene_flush.py`/`tests/test_scene_stride.py` と同じ理由）。ここでは
「`order` で安定ソートする」という規則そのものだけを複製する。GLを起こさないので
実装コード（`ui/scene.py`）とは独立に保守が要る——定数は手で合わせること。
"""

from __future__ import annotations


HEIGHT_PLANE_ORDER = 10   # ui/scene.py と同じ値（手で合わせること）


class _FakeNode:
    def __init__(self, name: str, order: int = 0):
        self.name = name
        self.order = order


def _draw_order(children: list[_FakeNode]) -> list[str]:
    """`vispy/scene/canvas.py:342` の `children.sort(key=lambda ch: ch.order)` を複製。"""
    ordered = sorted(children, key=lambda ch: ch.order)
    return [c.name for c in ordered]


def test_plane_added_first_still_drawn_last():
    plane = _FakeNode("plane", order=HEIGHT_PLANE_ORDER)
    markers = [_FakeNode("src:1"), _FakeNode("tree:1")]

    children = [plane, *markers]  # 板が最初に追加された

    assert _draw_order(children) == ["src:1", "tree:1", "plane"]


def test_plane_added_last_stays_last():
    markers = [_FakeNode("src:1"), _FakeNode("tree:1")]
    plane = _FakeNode("plane", order=HEIGHT_PLANE_ORDER)

    children = [*markers, plane]  # 板が最後に追加された

    assert _draw_order(children) == ["src:1", "tree:1", "plane"]


def test_plane_added_between_markers_still_last():
    a = _FakeNode("src:1")
    plane = _FakeNode("plane", order=HEIGHT_PLANE_ORDER)
    b = _FakeNode("src:12:dim")  # 遅延生成される :dim レイヤ（§2.3）

    children = [a, plane, b]

    assert _draw_order(children) == ["src:1", "src:12:dim", "plane"]


def test_default_order_nodes_keep_insertion_order():
    """order=0（既定値）同士は追加順のまま（安定ソート）——板だけが例外的に最後に来る。"""
    a = _FakeNode("src:1")
    b = _FakeNode("tree:1")
    c = _FakeNode("sel")

    children = [c, a, b]

    assert _draw_order(children) == ["sel", "src:1", "tree:1"]


def test_two_planes_both_after_all_default_order_nodes():
    plane_min = _FakeNode("plane:min", order=HEIGHT_PLANE_ORDER)
    plane_max = _FakeNode("plane:max", order=HEIGHT_PLANE_ORDER)
    markers = [_FakeNode("src:1"), _FakeNode("src:1:dim")]

    children = [plane_min, *markers, plane_max]

    result = _draw_order(children)
    assert result[:2] == ["src:1", "src:1:dim"]
    assert set(result[2:]) == {"plane:min", "plane:max"}
