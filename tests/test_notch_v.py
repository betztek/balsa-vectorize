"""V notches: a leading edge "set on edge" (a square strip turned 45 deg, KK Cadet ribs)
sits in a V. Expected values from the geometry: a 1/8 in (3.175 mm) square strip is
3.175 x sqrt(2) = 4.490 mm across its corners; seated to its centre, the V is 90 deg and
half that deep (2.245 mm)."""

import math

import pytest
from shapely.geometry import Polygon

from balsa_vectorize.part import notch_width, outline_polyline

SIDE = 3.175
DIAG = SIDE * math.sqrt(2)
PLAN = {
    "materials": [{"id": "le", "kind": "strip", "nominal_thickness_mm": SIDE, "width_mm": SIDE,
                   "grain": "length"}],
    "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}, "le": {"fit_mm": 0.1, "kerf_mm": 0.0}},
}


def block(notch, top="line"):
    """A 40 x 10 mm block, counterclockwise from (0, 0); edge 2 is the top, right to left."""
    top_seg = ({"type": "line", "to": [0.0, 10.0]} if top == "line" else
               {"type": "arc", "to": [0.0, 10.0], "radius": 30.0, "ccw": True, "large": False})
    return {
        "outline": {"start": [0.0, 0.0], "segments": [
            {"type": "line", "to": [40.0, 0.0]}, {"type": "line", "to": [40.0, 10.0]}, top_seg,
            {"type": "line", "to": [0.0, 0.0]}]},
        "features": [notch],
    }


def v_notch(**kw):
    n = {"type": "notch", "mates": "le", "across": "diagonal", "shape": "v", "edge": 2,
         "position_mm": 15.0, "depth_mm": (DIAG + 0.1) / 2}
    n.update(kw)
    return n


def test_across_the_diagonal_is_the_strip_set_on_edge():
    assert notch_width(v_notch(), PLAN) == pytest.approx(DIAG + 0.1, abs=1e-9)


def test_a_v_notch_cuts_a_triangle_to_its_apex():
    w = DIAG + 0.1
    poly = outline_polyline(block(v_notch()), PLAN)
    # edge 2 runs from (40, 10) to (0, 10): 15 mm along it is x = 25
    pts = {(round(x, 6), round(y, 6)) for x, y in poly}
    assert (round(25 + w / 2, 6), 10.0) in pts
    assert (round(25 - w / 2, 6), 10.0) in pts
    assert (25.0, round(10 - w / 2, 6)) in pts  # apex, 90 deg V
    assert Polygon(poly).area == pytest.approx(400 - w * (w / 2) / 2, abs=1e-6)


def test_a_v_notch_is_refused_on_an_arc_or_with_turned_walls():
    with pytest.raises(ValueError, match="V notch"):
        outline_polyline(block(v_notch(), top="arc"), PLAN)
    with pytest.raises(ValueError, match="V notch"):
        outline_polyline(block(v_notch(angle_deg=10.0)), PLAN)


def test_a_v_notch_is_exported_to_the_dxf(tmp_path):
    import ezdxf

    from balsa_vectorize.dxf_export import export_dxf

    part = block(v_notch())
    part.update({"id": "b", "label": "B", "qty": 1, "mirror": False, "material": "le",
                 "status": "generated"})
    out = tmp_path / "v.dxf"
    export_dxf([part], PLAN, out)
    cut = [e for e in ezdxf.readfile(out).modelspace() if e.dxf.layer == "CUT"]
    pts = {tuple(round(c, 6) for c in p[:2]) for p in cut[0].get_points("xy")}
    w = DIAG + 0.1
    assert (25.0, round(10 - w / 2, 6)) in pts


def test_across_the_diagonal_uses_measured_sizes_and_needs_a_width():
    plan = {"materials": [{"id": "s", "kind": "strip", "nominal_thickness_mm": 2.0,
                           "measured_thickness_mm": 2.1, "width_mm": 6.0, "grain": "length"},
                          {"id": "sheet", "kind": "sheet", "nominal_thickness_mm": 1.6,
                           "grain": "length"}],
            "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}
    assert notch_width(v_notch(mates="s"), plan) == pytest.approx(math.hypot(2.1, 6.0))
    with pytest.raises(ValueError, match="width"):
        notch_width(v_notch(mates="sheet"), plan)


def test_a_v_notch_running_off_its_edge_is_refused():
    with pytest.raises(ValueError, match="V notch"):
        outline_polyline(block(v_notch(position_mm=1.0)), PLAN)


def test_notch_geometry_says_which_notches_are_vs():
    from balsa_vectorize.part import notch_geometry

    assert [g["shape"] for g in notch_geometry(block(v_notch()), PLAN)] == ["v"]
