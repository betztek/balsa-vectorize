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
