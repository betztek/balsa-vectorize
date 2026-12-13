"""A notch at a kink in the outline: its mouth is a whole short edge between two edges that
don't line up (a rib's bottom bending up toward the leading edge). The mated strip plus fit
is wider than the drawn mouth, so the walls cut into the neighbouring edges."""

import math

import pytest

from balsa_vectorize.fit import fit_outline
from balsa_vectorize.geometry import cut_notches, flatten
from balsa_vectorize.notch import detect_notches
from balsa_vectorize.part import outline_polyline

MOUTH_END = (42.374, 0.05)
START = [0.0, 0.0]
SEGMENTS = [
    {"type": "line", "to": [40.0, 0.0]},
    {"type": "line", "to": list(MOUTH_END)},  # the notch's own edge
    {"type": "line", "to": [100.0, 1.0]},
    {"type": "line", "to": [100.0, 10.0]},
    {"type": "line", "to": [0.0, 10.0]},
    {"type": "line", "to": [0.0, 0.0]},
]


def frame():
    dx, dy = MOUTH_END[0] - 40.0, MOUTH_END[1]
    length = math.hypot(dx, dy)
    t = (dx / length, dy / length)
    n = (-t[1], t[0])
    m = (40.0 + dx / 2, dy / 2)
    return length, m, t, n


def on_line(p, a, b, tol=1e-9):
    cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    return abs(cross) / math.dist(a, b) <= tol


def test_a_notch_wider_than_its_edge_trims_the_neighbouring_lines():
    length, m, t, n = frame()
    width, depth = length + 0.2, 2.0
    cut = cut_notches(START, SEGMENTS, [(1, length / 2, depth, width)])
    pts = flatten(START, cut)
    fa = (m[0] - t[0] * width / 2 + n[0] * depth, m[1] - t[1] * width / 2 + n[1] * depth)
    fb = (m[0] + t[0] * width / 2 + n[0] * depth, m[1] + t[1] * width / 2 + n[1] * depth)
    i = next(k for k, p in enumerate(pts) if math.dist(p, fa) < 1e-9)
    assert math.dist(pts[i + 1], fb) < 1e-9  # the floor is the full width
    ma, mb = pts[i - 1], pts[i + 2]
    assert on_line(ma, (0.0, 0.0), (40.0, 0.0)) and ma[0] < 40.0
    assert on_line(mb, MOUTH_END, (100.0, 1.0)) and mb[0] > MOUTH_END[0]
    for wall in ((ma, fa), (mb, fb)):  # walls square to the mouth edge
        d = (wall[1][0] - wall[0][0], wall[1][1] - wall[0][1])
        assert abs(d[0] * t[0] + d[1] * t[1]) < 1e-9


def test_a_notch_that_misses_its_neighbour_is_still_refused():
    length, *_ = frame()
    with pytest.raises(ValueError, match="runs off"):
        cut_notches(START, SEGMENTS[:1] + [{"type": "arc", "to": list(MOUTH_END),
                                             "radius": 50.0, "ccw": True, "large": False}]
                    + SEGMENTS[2:], [(1, length / 2, 2.0, length + 0.2)])


def test_detected_notches_never_sit_on_the_outline_seam():
    # A rib-like outline whose fitted start lands on a notch mouth at a kink.
    plan = {
        "materials": [{"id": "spar", "kind": "strip", "nominal_thickness_mm": 2.3812,
                       "width_mm": 2.3812, "grain": "length"}],
        "fit": {"default": {"fit_mm": 0.2, "kerf_mm": 0.0}},
    }
    length, m, t, n = frame()
    w, d = 2.3812, 2.2
    notched = cut_notches(START, SEGMENTS, [(1, length / 2, d, w)])
    pts = flatten(START, notched)
    fa = (m[0] - t[0] * w / 2 + n[0] * d, m[1] - t[1] * w / 2 + n[1] * d)
    k = next(i for i, p in enumerate(pts) if math.dist(p, fa) < 1e-6) - 1  # mouth corner
    seam = pts[k:] + pts[:k]  # start the polyline at the notch's mouth corner
    found = detect_notches(fit_outline(seam, tol=0.01), {**plan, "fit": {
        "default": {"fit_mm": 0.0, "kerf_mm": 0.0}}})
    (notch,) = found["notches"]
    last = len(found["outline"]["segments"]) - 1
    assert notch["edge"] not in (0, last)
    part = {"outline": found["outline"], "features": found["notches"]}
    outline_polyline(part, plan)  # renders at fit 0.2 without running off its edge


def test_a_wall_can_cut_into_a_neighbouring_arc():
    # The edge before the mouth is an arc (radius 100 mm, centre above, sagging 2 mm).
    from balsa_vectorize.geometry import arc_center

    segs = [{"type": "arc", "to": [40.0, 0.0], "radius": 100.0, "ccw": True, "large": False}]
    segs += SEGMENTS[1:]
    length, m, t, n = frame()
    width, depth = length + 0.2, 2.0
    pts = flatten(START, cut_notches(START, segs, [(1, length / 2, depth, width)]))
    fa = (m[0] - t[0] * width / 2 + n[0] * depth, m[1] - t[1] * width / 2 + n[1] * depth)
    i = next(k for k, p in enumerate(pts) if math.dist(p, fa) < 1e-9)
    ma = pts[i - 1]
    c = arc_center((0.0, 0.0), (40.0, 0.0), 100.0, True, False)
    assert math.dist(ma, c) == pytest.approx(100.0, abs=1e-9)
    assert ma[0] < 40.0
    d = (fa[0] - ma[0], fa[1] - ma[1])
    assert abs(d[0] * t[0] + d[1] * t[1]) < 1e-9
