"""plan.yaml `notch_walls`: force traced notch walls flush to the surface or onto a shared
spar axis, as a recorded correction of the drawing (owner, 2026-12-14; part-model.md).

Expected values come from the synthetic rib below: a symmetric section whose top edge
rises 2 deg and bottom edge falls 2 deg toward the leading edge, so a notch square to its
edge has walls 2 deg off vertical, and the walls' shared axis is exactly vertical."""

import math

import pytest

from balsa_vectorize.make_part import MakePartError, align_notches, make_part
from balsa_vectorize.part import notch_geometry

W = 2.3812
PLAN = {
    "materials": [{"id": "spar", "kind": "strip", "nominal_thickness_mm": W, "width_mm": W,
                   "grain": "length"}],
    "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}},
}
T = math.tan(math.radians(2.0))


def rib(angle=0.0):
    """Counterclockwise: bottom edge (0,0)->(100,-100T)... as a 4-edge section, two notches
    on the bottom edge and two on the top, each turned `angle` deg from its edge's
    normal (0: flush, as drawn on a good plan)."""
    outline = {"start": [0.0, 0.0], "segments": [
        {"type": "line", "to": [100.0, 100.0 * T]},   # bottom, rising toward the TE
        {"type": "line", "to": [100.0, 20.0 - 100.0 * T]},
        {"type": "line", "to": [0.0, 20.0]},           # top, rising toward the LE
        {"type": "line", "to": [0.0, 0.0]},
    ]}
    feats = [{"type": "notch", "mates": "spar", "edge": e, "position_mm": p, "depth_mm": 2.4}
             for e in (0, 2) for p in (30.0, 70.0)]
    if angle:
        for f in feats:
            f["angle_deg"] = angle
    return {"id": "r1", "outline": outline, "features": feats, "flags": [],
            "provenance": {}}


def walls(part):
    return [tuple(g["inward"]) for g in notch_geometry(part, PLAN)]


def test_surface_turns_drawn_walls_flush_and_records_it():
    part = rib(angle=3.0)
    align_notches(part, {**PLAN, "notch_walls": "surface"})
    assert all("angle_deg" not in n for n in part["features"])
    rec = part["provenance"]["notch_walls"]
    assert rec["mode"] == "surface" and rec["set_by"] == "plan.yaml notch_walls"
    assert [c["drawn_angle_deg"] for c in rec["changed"]] == [3.0] * 4
    assert [c["angle_deg"] for c in rec["changed"]] == [0.0] * 4
    assert any("notch walls: surface" in f for f in part["flags"])


def test_spar_axis_puts_flush_walls_on_their_common_axis():
    part = rib()
    align_notches(part, {**PLAN, "notch_walls": {"default": "drawn", "r1": "spar-axis"}})
    for wx, wy in walls(part):
        assert abs(wx) == pytest.approx(0.0, abs=1e-6)  # vertical: the shared axis
    assert all(abs(abs(n["angle_deg"]) - 2.0) < 1e-6 for n in part["features"])
    assert part["provenance"]["notch_walls"]["set_by"] == "plan.yaml notch_walls.r1"


def test_drawn_changes_nothing():
    part = rib(angle=3.0)
    align_notches(part, {**PLAN, "notch_walls": {"default": "drawn"}})
    assert all(n["angle_deg"] == 3.0 for n in part["features"])
    assert "notch_walls" not in part["provenance"]


def test_unknown_mode_is_refused():
    with pytest.raises(MakePartError):
        align_notches(rib(), {**PLAN, "notch_walls": "square"})


def test_make_part_applies_the_plan_setting():
    trace = {"transform": [[1, 0, 0], [0, 1, 0]],
             "outlines": [{"outline_px": [[0, 0], [100, 0], [100, 20], [0, 20]],
                           "outline": rib()["outline"],
                           "notches": [dict(n, angle_deg=4.0) for n in rib()["features"]]}]}
    plan = {**PLAN, "notch_walls": "surface",
            "regions": [{"id": "r1", "sheet": "s", "box_px": [0, 0, 100, 20]}]}
    part = make_part(trace, plan, "r1")
    assert all("angle_deg" not in n for n in part["features"] if n["type"] == "notch")
    assert part["provenance"]["notch_walls"]["mode"] == "surface"


def test_a_deep_slot_keeps_its_drawn_walls():
    # A tip or tongue slot (deeper than SLOT_RATIO widths) is no spar notch: its walls
    # follow the slot as drawn even when the plan asks for flush spar notches.
    part = rib(angle=3.0)
    part["features"][0]["depth_mm"] = 8.0  # 3.4 widths of the 2.38 mm strip
    align_notches(part, {**PLAN, "notch_walls": "surface"})
    assert part["features"][0]["angle_deg"] == 3.0
    assert all("angle_deg" not in n for n in part["features"][1:])
    assert any("1 slot(s)" in f for f in part["flags"])
