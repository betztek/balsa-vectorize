"""Contour error and notch checks. Expected values come from the shapes' geometry."""

import copy

import pytest

from balsa_vectorize.geometry import TOL_MM
from balsa_vectorize.metrics import compare_notches, contour_error, notch_geometry
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import SPAR_MATERIAL, materials, rib_r1

SPAR = 3.175  # 1/8 in


def circle(r):
    """Closed outline: circle of radius r about the origin, as two CCW half arcs."""
    return {
        "start": [r, 0.0],
        "segments": [
            {"type": "arc", "to": [-r, 0.0], "radius": r, "ccw": True, "large": False},
            {"type": "arc", "to": [r, 0.0], "radius": r, "ccw": True, "large": False},
        ],
    }


def as_part(outline, features=()):
    return {"outline": outline, "features": list(features)}


PLAN = {
    "materials": materials()
    + [
        {
            "id": "spruce-3-32-sq",
            "kind": "strip",
            "nominal_thickness_mm": 2.38125,
            "width_mm": 2.38125,
            "grain": "length",
        },
        {
            "id": "spruce-1-8x1-4",
            "kind": "strip",
            "nominal_thickness_mm": 3.175,
            "width_mm": 6.35,
            "grain": "length",
        },
    ],
    "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}},
}


def test_identical_outlines_have_zero_error():
    rib = outline_polyline(rib_r1(), PLAN)
    err = contour_error(rib, rib)
    assert err["mean_mm"] == pytest.approx(0.0, abs=1e-9)
    assert err["max_mm"] == pytest.approx(0.0, abs=1e-9)


def test_concentric_circles_differ_by_their_radii():
    inner = outline_polyline(as_part(circle(10.0)), PLAN)
    outer = outline_polyline(as_part(circle(10.5)), PLAN)
    err = contour_error(inner, outer)
    # Flattening puts chords up to TOL_MM inside each circle.
    assert err["mean_mm"] == pytest.approx(0.5, abs=2 * TOL_MM)
    assert err["max_mm"] == pytest.approx(0.5, abs=2 * TOL_MM)


def test_missing_notch_shows_as_its_depth():
    # Without notches the nearest outline to a notch floor is the edge it was cut from,
    # one notch depth away. A one-way metric (un-notched -> truth) would only see 1.5875.
    truth = rib_r1()
    bare = copy.deepcopy(truth)
    bare["features"] = []
    err = contour_error(outline_polyline(bare, PLAN), outline_polyline(truth, PLAN))
    assert err["max_mm"] == pytest.approx(SPAR, abs=2 * TOL_MM)


def test_notch_geometry_of_rib_r1():
    got = notch_geometry(rib_r1(), PLAN)
    assert [(n["centre"], n["inward"]) for n in got] == [
        (pytest.approx([50.0, 18.0]), pytest.approx([0.0, -1.0])),
        (pytest.approx([50.0, 0.0]), pytest.approx([0.0, 1.0])),
    ]
    assert [(n["width_mm"], n["depth_mm"]) for n in got] == pytest.approx(
        [(SPAR, SPAR), (SPAR, SPAR)]
    )


def test_notch_across_width_uses_the_spar_width():
    part = rib_r1()
    part["features"][0]["mates"] = "spruce-1-8x1-4"
    part["features"][0]["across"] = "width"
    assert notch_geometry(part, PLAN)[0]["width_mm"] == pytest.approx(6.35)


def test_compare_identical_notches_reports_no_error():
    report = compare_notches(rib_r1(), rib_r1(), PLAN)
    assert report["missing"] == [] and report["extra"] == []
    for pair in report["pairs"]:
        assert pair["centre_mm"] == pytest.approx(0.0)
        assert pair["width_error_mm"] == pytest.approx(0.0)
        assert pair["depth_error_mm"] == pytest.approx(0.0)
        assert pair["angle_error_deg"] == pytest.approx(0.0)


def test_compare_catches_wrong_spar_size():
    traced = rib_r1()
    traced["features"][1]["mates"] = "spruce-3-32-sq"
    pairs = compare_notches(traced, rib_r1(), PLAN)["pairs"]
    assert [p["width_error_mm"] for p in pairs] == pytest.approx([0.0, 2.38125 - SPAR])


def test_compare_lists_missing_and_extra_notches():
    traced = rib_r1()
    del traced["features"][0]  # top notch not found
    traced["features"].append(  # a notch the truth doesn't have: bottom line at x = 120
        {"type": "notch", "mates": SPAR_MATERIAL, "edge": 5, "position_mm": 115.0, "depth_mm": SPAR}
    )
    report = compare_notches(traced, rib_r1(), PLAN)
    assert [n["centre"] for n in report["missing"]] == [pytest.approx([50.0, 18.0])]
    assert [n["centre"] for n in report["extra"]] == [pytest.approx([120.0, 0.0])]
    assert len(report["pairs"]) == 1
