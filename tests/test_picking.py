"""core/picking.py と、それを使う MistApp._on_identify_pick の回帰テスト。

純numpyの9件は `core/picking.py` を直接叩く。`QApplication` は立てない
（`core/picking.py` はQt/vispy/TreeStoreに依存しない）。残り3件は
`tests/test_scene_flush.py` と同じ手口（偽store/偽scene + `MistApp`の
メソッドをダミーのselfへ束ねて直接呼ぶ）で `_on_identify_pick` を叩く。
"""

from __future__ import annotations

import numpy as np
import pytest

import main
from core import picking as pk
from core.tree_store import POOL_SOURCE, POOL_TREE


# ──────────────────────────────────────
# ヘルパ
# ──────────────────────────────────────

def _make_matrix(azimuth_deg, elevation_deg, distance,
                  center=(0.0, 0.0, 0.0), fov_deg=45.0,
                  width=1600.0, height=900.0) -> np.ndarray:
    """見下ろしカメラの view×projection×viewport を組んだ (4,4)。

    `ui/scene.py` の行ベクトル規約（pts_h @ M）に合わせる。カメラは常に
    `center`（既定は原点）を向くので、`center` は必ず画面中央
    (width/2, height/2) に、w>0（カメラの前）で投影される。
    """
    az = np.radians(azimuth_deg)
    el = np.radians(elevation_deg)
    cx, cy, cz = center
    ox = distance * np.cos(el) * np.sin(az)
    oy = distance * np.sin(el)
    oz = distance * np.cos(el) * np.cos(az)
    eye = np.array([cx + ox, cy + oy, cz + oz], dtype=np.float64)
    target = np.array([cx, cy, cz], dtype=np.float64)

    up_hint = np.array([0.0, 1.0, 0.0])
    forward = target - eye
    forward /= np.linalg.norm(forward)
    if abs(np.dot(forward, up_hint)) > 0.999:
        up_hint = np.array([0.0, 0.0, 1.0])
    right = np.cross(forward, up_hint)
    right /= np.linalg.norm(right)
    true_up = np.cross(right, forward)

    view = np.array([
        [right[0], right[1], right[2], -np.dot(right, eye)],
        [true_up[0], true_up[1], true_up[2], -np.dot(true_up, eye)],
        [-forward[0], -forward[1], -forward[2], np.dot(forward, eye)],
        [0.0, 0.0, 0.0, 1.0],
    ])

    aspect = width / height
    fov = np.radians(fov_deg)
    f = 1.0 / np.tan(fov / 2.0)
    near, far = 0.01, 10000.0
    proj = np.array([
        [f / aspect, 0.0, 0.0, 0.0],
        [0.0, f, 0.0, 0.0],
        [0.0, 0.0, (far + near) / (near - far), 2 * far * near / (near - far)],
        [0.0, 0.0, -1.0, 0.0],
    ])

    viewport = np.array([
        [width / 2.0, 0.0, 0.0, width / 2.0],
        [0.0, height / 2.0, 0.0, height / 2.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ])

    m_col = viewport @ proj @ view
    return m_col.T


def _simple_M() -> np.ndarray:
    """h0=x, h1=y, h2=0, h3=z の単純な透視写像（原点がカメラ光学中心）。

    行ベクトル規約（mapped = p_h @ M）を満たす最小構成。カメラ後方(z<0)の点が
    見かけ上クリック位置に重なるケースを手で作るために使う（4.1節の退化ケース）。
    """
    return np.array([
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
        [0.0, 0.0, 0.0, 0.0],
    ])


def _reference(xyz: np.ndarray, indices: np.ndarray, M: np.ndarray, pt, radius: float):
    """現行 main.py（_on_identify_pick / _on_center_pick）の式をそのまま写した総当たり。

    これが「正解」の定義。indices への添字ではなく、xyzへの行番号を返す。
    """
    sub = xyz[indices]
    projected = sub @ M[:3, :] + M[3, :]
    w = projected[:, 3]
    valid = w > 0
    if not valid.any():
        return None, np.inf
    safe_w = np.where(valid, w, 1.0)
    canvas_xy = projected[:, :2] / safe_w[:, None]
    d2 = np.where(valid, np.sum((canvas_xy - np.asarray(pt, dtype=np.float64)) ** 2, axis=1), np.inf)
    i = int(np.argmin(d2))
    if d2[i] > radius ** 2:
        return None, np.inf
    return int(indices[i]), float(d2[i])


def _picked(xyz, indices, M, pt, radius, chunk=pk.PICK_CHUNK):
    """`nearest_on_screen` + 呼び出し側の半径判定をまとめたもの。"""
    a, c = pk.pick_planes(M, pt, radius)
    row, d2 = pk.nearest_on_screen(xyz, indices, M, a, c, pt, chunk=chunk)
    if row is None or d2 > radius ** 2:
        return None, np.inf
    return row, d2


# ──────────────────────────────────────
# 純numpy（9件）
# ──────────────────────────────────────

def test_planes_accept_the_click_itself():
    M = _simple_M()
    pt = np.array([300.0, 200.0])
    radius = 20.0
    a, c = pk.pick_planes(M, pt, radius)

    p = np.array([300.0, 200.0, 1.0])  # z=1（前方）でscreen=(300,200)ちょうど
    g = a @ p + c
    assert (g >= 0.0).all()


def test_planes_reject_outside_the_square():
    M = _simple_M()
    pt = np.array([300.0, 200.0])
    radius = 20.0
    a, c = pk.pick_planes(M, pt, radius)

    p = np.array([321.0, 200.0, 1.0])  # x方向に21pxずれる（半径20を超える）
    g = a @ p + c
    assert not (g >= 0.0).all()


def test_planes_reject_behind_camera():
    """カメラの後ろの点は、見かけ上クリック位置と重なっていても落ちる
    （w<0をW除算すると符号反転して画面内に写り、誤って拾われた過去の不具合）。"""
    M = _simple_M()
    pt = np.array([300.0, 200.0])
    radius = 20.0
    a, c = pk.pick_planes(M, pt, radius)

    p = np.array([-300.0, -200.0, -1.0])  # z=-1（後方）。naive除算なら(300,200)に見える
    mapped = np.array([p[0], p[1], 0.0, p[2]])
    assert mapped[3] < 0.0  # 前提確認：この点は本当にカメラの後ろ
    assert np.allclose(mapped[:2] / mapped[3], pt)  # naive除算だとクリック位置に重なる

    g = a @ p + c
    assert not (g >= 0.0).all()


def test_box_rejects_far_away_pool():
    M = _simple_M()
    pt = np.array([300.0, 200.0])
    radius = 20.0
    a, c = pk.pick_planes(M, pt, radius)

    bbox = ((1000.0, 1000.0, 1.0), (1001.0, 1001.0, 1.0))  # 投影先はクリックから遠い
    assert pk.box_rejects(a, c, bbox) is True


def test_box_never_rejects_a_pool_that_contains_a_hit():
    rng = np.random.default_rng(2)
    width, height = 1600.0, 900.0
    pt = np.array([width / 2.0, height / 2.0])
    radius = 20.0

    for _ in range(300):
        az = rng.uniform(0.0, 360.0)
        el = rng.uniform(-85.0, 85.0)
        dist = rng.uniform(30.0, 300.0)
        M = _make_matrix(az, el, dist, width=width, height=height)
        a, c = pk.pick_planes(M, pt, radius)

        hit_point = rng.normal(scale=0.02, size=3)  # 原点近傍 -> 画面中央近傍 -> 半径内
        row, _d2 = _reference(hit_point[None, :], np.array([0]), M, pt, radius)
        assert row is not None  # 構成上ヒットするはずという前提の確認

        lo = hit_point - rng.uniform(0.0, 50.0, size=3)
        hi = hit_point + rng.uniform(0.0, 50.0, size=3)
        bbox = (tuple(lo), tuple(hi))

        assert pk.box_rejects(a, c, bbox) is False


def test_nearest_matches_reference():
    rng = np.random.default_rng(3)
    width, height = 1600.0, 900.0
    radius = 20.0

    for _ in range(200):
        az = rng.uniform(0.0, 360.0)
        el = rng.uniform(-85.0, 85.0)
        dist = rng.uniform(5.0, 400.0)
        M = _make_matrix(az, el, dist, width=width, height=height)
        pt = np.array([rng.uniform(0.0, width), rng.uniform(0.0, height)])

        n = int(rng.integers(5, 80))
        xyz = rng.uniform(-100.0, 100.0, size=(n, 3))
        indices = np.arange(n)

        ref_row, ref_d2 = _reference(xyz, indices, M, pt, radius)
        row, d2 = _picked(xyz, indices, M, pt, radius)

        assert row == ref_row
        if ref_row is not None:
            assert abs(d2 - ref_d2) < 1e-6


def test_chunk_boundary():
    rng = np.random.default_rng(1)
    M = _make_matrix(azimuth_deg=10.0, elevation_deg=20.0, distance=120.0)
    pt = np.array([800.0, 450.0])
    radius = 20.0
    a, c = pk.pick_planes(M, pt, radius)

    for near_row in (7, 14):
        xyz = rng.uniform(-90.0, 90.0, size=(20, 3))
        xyz[near_row] = rng.normal(scale=0.01, size=3)  # 原点近傍 -> 画面中央ちょうど
        indices = np.arange(20)

        row_full, d2_full = pk.nearest_on_screen(xyz, indices, M, a, c, pt, chunk=1_000_000)
        row_chunked, d2_chunked = pk.nearest_on_screen(xyz, indices, M, a, c, pt, chunk=7)

        assert row_full == near_row
        assert row_chunked == row_full
        assert d2_chunked == d2_full


def test_gather_path_matches_full_path():
    rng = np.random.default_rng(4)
    n_full = 500
    xyz = rng.uniform(-50.0, 50.0, size=(n_full, 3))
    keep = np.sort(rng.choice(n_full, size=200, replace=False))  # 部分集合・昇順（clip_mask相当）

    M = _make_matrix(azimuth_deg=40.0, elevation_deg=15.0, distance=150.0)
    pt = np.array([800.0, 450.0])
    radius = 20.0
    a, c = pk.pick_planes(M, pt, radius)

    # gather経路：全体プール(xyz)に対し、indicesが部分集合(n < len(xyz))
    row_gather, d2_gather = pk.nearest_on_screen(xyz, keep, M, a, c, pt)

    # スライス経路：あらかじめgatherした小さい配列に対し、indices=arange(len)
    xyz_sub = xyz[keep]
    row_full, d2_full = pk.nearest_on_screen(xyz_sub, np.arange(len(xyz_sub)), M, a, c, pt)

    assert d2_gather == d2_full
    if row_gather is None:
        assert row_full is None
    else:
        assert keep[row_full] == row_gather


def test_empty_and_all_behind():
    M = _make_matrix(azimuth_deg=0.0, elevation_deg=0.0, distance=50.0)
    pt = np.array([800.0, 450.0])
    a, c = pk.pick_planes(M, pt, 20.0)

    xyz = np.zeros((5, 3))
    row, d2 = pk.nearest_on_screen(xyz, np.array([], dtype=np.int64), M, a, c, pt)
    assert row is None
    assert d2 == np.inf

    # 全点がカメラの後ろ（simple_Mでz<0）
    M2 = _simple_M()
    pt2 = np.array([300.0, 200.0])
    a2, c2 = pk.pick_planes(M2, pt2, 20.0)
    behind = np.array([
        [-300.0, -200.0, -1.0],
        [-305.0, -205.0, -2.0],
        [-295.0, -195.0, -0.5],
    ])
    row2, d2_2 = pk.nearest_on_screen(behind, np.arange(3), M2, a2, c2, pt2)
    assert row2 is None
    assert d2_2 == np.inf


# ──────────────────────────────────────
# MistApp._on_identify_pick（3件）
# ──────────────────────────────────────

class _FakeDialog:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class _FakeScene:
    def __init__(self, M, matches=True):
        self._M = M
        self._matches = matches
        self.hide_calls = 0
        self.show_calls: list[str] = []
        self.ripple_calls = 0
        self.center_calls: list = []

    def play_click_ripple(self):
        self.ripple_calls += 1

    def set_camera_center(self, xyz):
        self.center_calls.append(np.asarray(xyz))

    def screen_projection_matrix(self):
        return self._M

    def verify_projection_matrix(self, M, sample):
        return self._matches

    def hide_pick_label(self):
        self.hide_calls += 1

    def show_pick_label(self, text):
        self.show_calls.append(text)


class _FakeRightPanel:
    def __init__(self):
        self.highlight_calls: list[tuple] = []

    def set_highlight(self, source_id, tree_id):
        self.highlight_calls.append((source_id, tree_id))


class _FakePanel:
    def __init__(self):
        self.status: list[str] = []
        self.reset_calls = 0

    def reset_identify_button(self):
        self.reset_calls += 1

    def reset_center_pick_button(self):
        self.reset_calls += 1

    def set_status(self, text):
        self.status.append(text)


class _FakeEntry:
    def __init__(self, name, bbox):
        self.name = name
        self.bbox = bbox


class _FakeMeta:
    def __init__(self, sources: dict, trees: dict):
        self.sources = sources
        self.trees = trees


class _FakeStore:
    def __init__(self, visible_indices, xyz_by_key, bbox_by_key, meta):
        self.view_state = {"visible_indices": visible_indices}
        self._xyz = xyz_by_key
        self._bbox = bbox_by_key
        self.meta = meta

    def pool_xyz(self, key):
        return self._xyz[key]

    def pool_bbox(self, key):
        return self._bbox.get(key)

    def has_loaded_pools(self):
        return bool(self._xyz)


def _make_app_for_pick(M, visible_indices, xyz_by_key, bbox_by_key, meta,
                        busy_calls, matches=True):
    class _DummyApp:
        pass

    app = _DummyApp()
    app.store = _FakeStore(visible_indices, xyz_by_key, bbox_by_key, meta)
    app.scene = _FakeScene(M, matches=matches)
    app.panel = _FakePanel()
    app.right_panel = _FakeRightPanel()
    app._highlighted_source_id = None
    app._highlighted_tree_id = None
    app._identify_active = False
    app._redraw_calls = 0

    def _redraw():
        app._redraw_calls += 1

    def _show_busy(message):
        dlg = _FakeDialog()
        busy_calls.append((message, dlg))
        return dlg

    app._redraw = _redraw
    app._show_busy = _show_busy
    app._pick_nearest_visible = main.MistApp._pick_nearest_visible.__get__(app)
    app._identify_at = main.MistApp._identify_at.__get__(app)
    return app


def test_busy_dialog_is_closed_on_every_path(monkeypatch):
    M = _make_matrix(azimuth_deg=0.0, elevation_deg=0.0, distance=50.0)
    hit_key = (POOL_TREE, 5)
    hit_xyz = np.array([[0.0, 0.0, 0.0]])
    meta = _FakeMeta(sources={}, trees={5: _FakeEntry("t5", None)})

    # 当たり
    busy_calls: list = []
    app = _make_app_for_pick(
        M, {hit_key: np.array([0])}, {hit_key: hit_xyz}, {}, meta, busy_calls, matches=True)
    main.MistApp._on_identify_pick(app, [800.0, 450.0])
    assert len(busy_calls) == 1
    assert busy_calls[0][1].closed is True

    # 外れ（プールなし）
    busy_calls = []
    app = _make_app_for_pick(M, {}, {}, {}, meta, busy_calls, matches=True)
    main.MistApp._on_identify_pick(app, [800.0, 450.0])
    assert len(busy_calls) == 1
    assert busy_calls[0][1].closed is True

    # ProjectionMismatchError（QMessageBox.criticalはQApplicationが要るので潰す）
    critical_calls: list = []

    class _FakeQMessageBox:
        @staticmethod
        def critical(*args, **kwargs):
            critical_calls.append((args, kwargs))

    monkeypatch.setattr(main, "QMessageBox", _FakeQMessageBox)
    busy_calls = []
    app = _make_app_for_pick(
        M, {hit_key: np.array([0])}, {hit_key: hit_xyz}, {}, meta, busy_calls, matches=False)
    main.MistApp._on_identify_pick(app, [800.0, 450.0])
    assert len(busy_calls) == 1
    assert busy_calls[0][1].closed is True
    assert len(critical_calls) == 1


def test_hit_sets_highlight_and_label():
    M = _make_matrix(azimuth_deg=0.0, elevation_deg=0.0, distance=50.0)
    tree_key = (POOL_TREE, 7)
    xyz = np.array([[0.0, 0.0, 0.0]])
    meta = _FakeMeta(sources={}, trees={7: _FakeEntry("tree_007", None)})

    busy_calls: list = []
    app = _make_app_for_pick(
        M, {tree_key: np.array([0])}, {tree_key: xyz}, {}, meta, busy_calls, matches=True)

    main.MistApp._on_identify_pick(app, [800.0, 450.0])

    assert app._identify_active is True
    assert app.right_panel.highlight_calls[-1] == (None, 7)
    assert app.scene.show_calls[-1] == "tree / tree_007"
    assert app._redraw_calls == 1


def test_miss_hides_label_and_keeps_highlight_untouched():
    M = _make_matrix(azimuth_deg=0.0, elevation_deg=0.0, distance=50.0)
    tree_key = (POOL_TREE, 9)
    # クリック位置(800,450)から遥かに離れた点 -> 半径外で外れ
    xyz = np.array([[500.0, 500.0, 500.0]])
    meta = _FakeMeta(sources={}, trees={9: _FakeEntry("tree_009", None)})

    busy_calls: list = []
    app = _make_app_for_pick(
        M, {tree_key: np.array([0])}, {tree_key: xyz}, {}, meta, busy_calls, matches=True)

    main.MistApp._on_identify_pick(app, [800.0, 450.0])

    assert app.scene.hide_calls == 1
    assert app.right_panel.highlight_calls == []
    assert app._identify_active is False


# ──────────────────────────────────────
# MistApp._on_scene_click（通常時の左クリックピック）
# ──────────────────────────────────────

def test_scene_click_identifies_without_touching_identify_button():
    M = _make_matrix(azimuth_deg=0.0, elevation_deg=0.0, distance=50.0)
    tree_key = (POOL_TREE, 7)
    xyz = np.array([[0.0, 0.0, 0.0]])
    meta = _FakeMeta(sources={}, trees={7: _FakeEntry("tree_007", None)})

    busy_calls: list = []
    app = _make_app_for_pick(
        M, {tree_key: np.array([0])}, {tree_key: xyz}, {}, meta, busy_calls, matches=True)

    main.MistApp._on_scene_click(app, [800.0, 450.0])

    assert app.panel.reset_calls == 0
    assert app.scene.ripple_calls == 1
    assert app._identify_active is True
    assert app.right_panel.highlight_calls[-1] == (None, 7)
    assert app.scene.show_calls[-1] == "tree / tree_007"
    assert busy_calls[0][1].closed is True


def test_scene_click_without_loaded_pools_is_silent():
    M = _make_matrix(azimuth_deg=0.0, elevation_deg=0.0, distance=50.0)
    meta = _FakeMeta(sources={}, trees={})

    busy_calls: list = []
    app = _make_app_for_pick(M, {}, {}, {}, meta, busy_calls, matches=True)

    main.MistApp._on_scene_click(app, [800.0, 450.0])

    assert busy_calls == []
    assert app.scene.ripple_calls == 0
    assert app.panel.status == []
    assert app.right_panel.highlight_calls == []


# ──────────────────────────────────────
# MistApp._on_center_pick（Set Center のクリック）
# ──────────────────────────────────────

def test_center_pick_plays_ripple_and_moves_pivot():
    M = _make_matrix(azimuth_deg=0.0, elevation_deg=0.0, distance=50.0)
    tree_key = (POOL_TREE, 7)
    xyz = np.array([[0.0, 0.0, 0.0]])
    meta = _FakeMeta(sources={}, trees={7: _FakeEntry("tree_007", None)})

    busy_calls: list = []
    app = _make_app_for_pick(
        M, {tree_key: np.array([0])}, {tree_key: xyz}, {}, meta, busy_calls, matches=True)

    main.MistApp._on_center_pick(app, [800.0, 450.0])

    assert app.panel.reset_calls == 1
    assert app.scene.ripple_calls == 1
    assert len(app.scene.center_calls) == 1
    np.testing.assert_array_equal(app.scene.center_calls[0], xyz[0])
    assert busy_calls[0][1].closed is True


def test_center_pick_miss_still_plays_ripple():
    M = _make_matrix(azimuth_deg=0.0, elevation_deg=0.0, distance=50.0)
    meta = _FakeMeta(sources={}, trees={})

    busy_calls: list = []
    app = _make_app_for_pick(M, {}, {}, {}, meta, busy_calls, matches=True)

    main.MistApp._on_center_pick(app, [800.0, 450.0])

    assert app.scene.ripple_calls == 1
    assert app.scene.center_calls == []
    assert app.panel.status == ["Pivot: no point found nearby"]
    assert busy_calls[0][1].closed is True
