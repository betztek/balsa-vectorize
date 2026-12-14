"""Sharp corner or rounded nose? A traced sharp corner of interior angle t, drawn with a
stroke w, rounds by (w/2)(1/sin(t/2) - 1): the centreline follows an arc of radius w/2
round the tip of the paper wedge. A drawn fillet of radius r rounds by r(1/sin(t/2) - 1).
With the stroke known, a fillet well above w/2 stays a curve; a sharp corner stays a
corner. Expected values: the geometry above, a 40 deg wedge 20 mm long."""

import math

import numpy as np

from balsa_vectorize.fit import fit_outline
from balsa_vectorize.geometry import flatten
from balsa_vectorize.metrics import contour_error


def wedge(theta_deg, round_r, length=20.0, step=0.005):
    """Closed wedge, tip at the origin pointing -x, edges at +-theta/2, tip rounded by an
    arc of radius round_r tangent to both edges; closed by a line at x = length."""
    h = math.radians(theta_deg) / 2
    d = round_r / math.sin(h)  # arc centre on the bisector
    c = np.array([d, 0.0])
    upper = np.array([math.cos(h), math.sin(h)])
    lower = np.array([math.cos(h), -math.sin(h)])
    a = np.linspace(math.pi / 2 + h, 3 * math.pi / 2 - h, 400)
    arc = c + round_r * np.column_stack([np.cos(a), np.sin(a)])
    L = length / math.cos(h)
    s = np.arange(0, L, step)
    top = upper[None] * s[::-1, None]
    bottom = lower[None] * s[:, None]
    bottom = bottom[bottom[:, 0] >= arc[-1, 0]]
    top = top[top[:, 0] >= arc[0, 0]]
    right = np.column_stack([np.full(400, bottom[-1, 0]), np.linspace(bottom[-1, 1], top[0, 1], 400)])
    return np.vstack([arc, bottom, right, top])  # counterclockwise: tip, lower, right, upper


def max_error(poly, **kw):
    f = fit_outline(poly, **kw)
    return contour_error(flatten(f["start"], f["segments"]), poly)["max_mm"], f


def test_filleted_nose_stays_round_when_the_stroke_is_known():
    nose = wedge(40.0, 0.5)
    err, _ = max_error(nose, stroke_mm=0.13)
    assert err <= 0.06, err


def test_traced_sharp_corner_stays_a_corner():
    w = 0.13
    traced = wedge(40.0, w / 2)
    err, f = max_error(traced, stroke_mm=w)
    tip = min(([s["to"] for s in f["segments"]] + [f["start"]]), key=lambda q: q[0])
    assert math.hypot(*tip) <= 0.03, tip  # the corner at the true vertex, not on the trace
    # so the fit misses the trace by the sharp corner's rounding there, and only there
    assert abs(err - (w / 2) * (1 / math.sin(math.radians(20.0)) - 1)) <= 0.02, err


def test_traced_hairpin_tip_is_restored_to_its_vertex():
    """A rib's trailing edge: a 5 deg point drawn with a 0.3 mm stroke traces rounded,
    (0.15)(1/sin(2.5 deg) - 1) = 3.29 mm short of the vertex (Mr Mulligan 303E ribs came
    out 1 to 3.8 mm short). The lines either side meet at the true vertex."""
    w = 0.3
    traced = wedge(5.0, w / 2, length=60.0)
    _, f = max_error(traced, stroke_mm=w)
    tip = min(([s["to"] for s in f["segments"]] + [f["start"]]), key=lambda q: q[0])
    assert math.hypot(*tip) <= 0.1, tip


def _traced_trailing_edge(angle_deg, radius, w, lost, length=40.0):
    """A rib's trailing edge as drawn (centre lines): the lower surface straight along +x
    from the tip at the origin, the upper surface leaving it at angle_deg and bending back
    down on an arc of `radius`; closed at x = length. Traced as the tracer does it: the
    paper inside the lines (centre lines moved in by w/2), less paper narrower than `lost`
    (an opening by lost/2), then the level set w/2 out from that paper."""
    from shapely.geometry import Polygon

    a = math.radians(angle_deg)
    c = np.array([-radius * math.sin(a), radius * math.cos(a)])  # arc centre, above
    ts = np.linspace(0, length / radius, 400)
    upper = c + radius * np.column_stack([np.sin(a + ts), -np.cos(a + ts)])
    upper = upper[upper[:, 0] <= length]
    shape = Polygon(np.vstack([[[0.0, 0.0], [length, 0.0]], upper[::-1]]))
    paper = shape.buffer(-w / 2, join_style=2).buffer(-lost / 2).buffer(lost / 2)
    traced = paper.buffer(w / 2, quad_segs=64)
    return np.asarray(traced.exterior.coords)[:-1][::-1]


def test_a_scanned_sharp_point_whose_paper_tip_is_lost_stays_a_corner():
    """Mr Mulligan 303E's rib trailing edges (about 23 deg, a curved upper surface, 0.37
    mm stroke) were taken for curves and came out 1 mm or more short: on a scan the last
    sliver of paper inside the point is lost to blur and the threshold. Here slivers under
    0.3 mm go, which leaves the 1.26 mm gap measured on 303E. The fitted point is back at
    the drawn vertex."""
    w = 0.37
    traced = _traced_trailing_edge(23.0, 60.0, w, 0.3)
    _, f = max_error(traced, stroke_mm=w, tol=0.2)
    tip = min(([s["to"] for s in f["segments"]] + [f["start"]]), key=lambda q: math.hypot(*q))
    assert math.hypot(*tip) <= 0.15, tip


def test_a_rounded_nose_at_a_blunt_angle_stays_round():
    """A rib's nose: 100 deg between its sides, a 1 mm radius, drawn with 0.37 mm. Its
    trace misses the sides' meeting point by 1 (1/sin(50 deg) - 1) = 0.31 mm, well over a
    sharp corner's 0.06 mm: a curve, also with a loose fit tolerance."""
    nose = wedge(100.0, 1.0)
    err, _ = max_error(nose, stroke_mm=0.37, tol=0.1)
    assert err <= 0.12, err


def test_a_40_degree_round_nose_stays_round_at_a_loose_tolerance():
    """The 40 deg, 0.5 mm radius nose with a scan's stroke and a loose fit tolerance (the
    review found it turned into a corner 0.95 mm off with the lost-paper allowance)."""
    nose = wedge(40.0, 0.5)
    err, _ = max_error(nose, stroke_mm=0.37, tol=0.2)
    assert err <= 0.25, err


def test_a_near_parallel_hairpin_corner_stays_near_its_trace():
    """A 2 deg point: the allowed set-back grows as 1/sin(t/2); the corner is placed no
    further than MAX_SETBACK_MM from the traced tip."""
    from balsa_vectorize.fit import MAX_SETBACK_MM

    w = 0.3
    traced = wedge(2.0, w / 2, length=60.0)
    _, f = max_error(traced, stroke_mm=w)
    tip_trace = traced[:, 0].min()
    tip = min(([s["to"] for s in f["segments"]] + [f["start"]]), key=lambda q: q[0])
    assert tip_trace - tip[0] <= MAX_SETBACK_MM + 0.01
