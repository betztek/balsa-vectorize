"""A bridged gap where the outline turns: the shape there is the tracer's guess (a corner
or a notch may hide in it), so it is flagged. Expected values: squares and a circle with
gaps placed on a corner, mid-edge and on the curve."""

import math

import numpy as np

from balsa_vectorize.fit import gap_flags


def square(side=30.0, step=0.05):
    corners = np.array([[0, 0], [side, 0], [side, side], [0, side]], float)
    pts = []
    for k in range(4):
        a, b = corners[k], corners[(k + 1) % 4]
        s = np.arange(0, side, step)[:, None]
        pts.append(a + s * (b - a) / side)
    return np.vstack(pts)


def bridge(a, b, n=10):
    return np.linspace(a, b, n)


def test_gap_on_a_corner_is_flagged():
    flags = gap_flags(square(), [bridge([29.5, 0.0], [30.0, 0.5])])
    assert len(flags) == 1 and "[29.8, 0.2]" in flags[0], flags


def test_gap_mid_edge_is_not_flagged():
    assert gap_flags(square(), [bridge([14.6, 0.0], [15.4, 0.0])]) == []


def test_gap_on_a_gentle_curve_is_not_flagged():
    t = np.linspace(0, 2 * math.pi, 4000, endpoint=False)
    circle = np.column_stack([30 * np.cos(t), 30 * np.sin(t)])
    a, b = 30 * np.array([math.cos(0.0), math.sin(0.0)]), 30 * np.array(
        [math.cos(0.027), math.sin(0.027)]
    )
    assert gap_flags(circle, [bridge(a, b)]) == []


def test_a_bridge_reported_twice_is_flagged_once():
    b = bridge([29.5, 0.0], [30.0, 0.5])
    assert len(gap_flags(square(), [b, b[::-1]])) == 1
