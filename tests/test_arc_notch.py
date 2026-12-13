"""Notches on arc edges (a stringer notch on a former's round top). Expected points from
circle geometry: F1's top arc runs CCW from (20, 35) to (-20, 35) about (0, 35), r = 20."""

import math

import pytest

from balsa_vectorize.part import notch_geometry, outline_polyline
from balsa_vectorize.synth import materials

W = 1.5875  # 1/16 in square stringer
PLAN = {
    "materials": materials() + [
        {"id": "stringer", "kind": "strip", "nominal_thickness_mm": W, "width_mm": W, "grain": "length"}
    ],
    "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}},
}
R = 20.0


def former(position, depth=W):
    return {
        "outline": {
            "start": [-20.0, 0.0],
            "segments": [
                {"type": "line", "to": [20.0, 0.0]},
                {"type": "line", "to": [20.0, 35.0]},
                {"type": "arc", "to": [-20.0, 35.0], "radius": R, "ccw": True, "large": False},
                {"type": "line", "to": [-20.0, 0.0]},
            ],
        },
        "features": [
            {"type": "notch", "mates": "stringer", "edge": 2, "position_mm": position, "depth_mm": depth}
        ],
    }


def near(poly, p, tol=1e-6):
    return min(math.hypot(q[0] - p[0], q[1] - p[1]) for q in poly) < tol


def test_notch_at_the_top_of_an_arc():
    part = former(math.pi * R / 2)
    (g,) = notch_geometry(part, PLAN)
    assert g["centre"] == pytest.approx([0.0, 55.0])
    assert g["inward"] == pytest.approx([0.0, -1.0])
    poly = outline_polyline(part, PLAN)
    y_mouth = 35 + math.sqrt(R**2 - (W / 2) ** 2)
    for p in [(W / 2, y_mouth), (W / 2, 55 - W), (-W / 2, 55 - W), (-W / 2, y_mouth)]:
        assert near(poly, p), p


def test_notch_part_way_round_cuts_along_the_radius():
    part = former(math.pi * R / 4)  # 45 degrees from (20, 35): the point at 45 degrees
    (g,) = notch_geometry(part, PLAN)
    c = math.sqrt(0.5)
    assert g["centre"] == pytest.approx([R * c, 35 + R * c])
    assert g["inward"] == pytest.approx([-c, -c])  # toward the arc's centre
    t = (-c, c)  # direction of travel there
    # Floor corners: centre + s along the travel direction + W toward the arc centre.
    floor = [(R * c + s * t[0] - W * c, 35 + R * c + s * t[1] - W * c) for s in (-W / 2, W / 2)]
    poly = outline_polyline(part, PLAN)
    for p in floor:
        assert near(poly, p), p


def test_notch_on_a_cubic_is_refused():
    part = former(1.0)
    part["outline"]["segments"][2] = {"type": "cubic", "c1": [20, 50], "c2": [-20, 50], "to": [-20, 35]}
    with pytest.raises(ValueError, match="cubic"):
        outline_polyline(part, PLAN)
