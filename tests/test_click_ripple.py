"""ui/click_ripple.py の ripple_frame（波紋の半径・不透明度）。Qtのウィジェットは立てない。"""

from __future__ import annotations

from ui.click_ripple import RIPPLE_ALPHA0, RIPPLE_R0, RIPPLE_R1, ripple_frame


def test_endpoints():
    assert ripple_frame(0.0) == (RIPPLE_R0, RIPPLE_ALPHA0)
    assert ripple_frame(1.0) == (RIPPLE_R1, 0)


def test_out_of_range_is_clamped():
    assert ripple_frame(-0.5) == ripple_frame(0.0)
    assert ripple_frame(1.5) == ripple_frame(1.0)


def test_radius_grows_and_alpha_fades_monotonically():
    frames = [ripple_frame(i / 20) for i in range(21)]
    radii = [r for r, _ in frames]
    alphas = [a for _, a in frames]
    assert all(b > a for a, b in zip(radii, radii[1:]))
    assert all(b <= a for a, b in zip(alphas, alphas[1:]))
