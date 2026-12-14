"""3D assembly checks on the synthetic wing (docs/ASSEMBLY.md, A1-A2).

Expected values are worked by hand from the synthetic wing's defined geometry:

Rib R1 (tests/test_synth.py): chord 150 mm, flat bottom on y = 0, top flat y = 18 from
x = 40 to 60. Spar notches 3.175 mm (1/8 in) wide and deep, centred at x = 50 on the top
flat (floor at y = 14.825) and the bottom line (floor at y = 3.175). Rib sheet 1/16 in
(1.5875 mm), so a rib slab runs 0.79375 mm either side of its station.

Wing panel wing-r, flat frame (x aft, y outboard, z up): ribs at stations 20, 80, 140,
200, 260 and 320 mm, leading edge at x = 0, bottom on z = 0. Spars 1/8 in square strips
from y = 10 to y = 330: top spar centre (50, z = 18 - 3.175/2 = 16.4125), bottom spar
centre (50, z = 3.175/2 = 1.5875). The panel turns up 5 deg about x at its root; the wing
sits at (100, 0, 20) in the airframe. wing-l mirrors wing-r across y = 0.
"""

import copy
import math

import pytest

from balsa_vectorize.assembly import check, world_point
from balsa_vectorize.synth_airframe import wing_panel

T = 1.5875  # rib thickness
S = 3.175  # spar side
STATIONS = [20.0, 80.0, 140.0, 200.0, 260.0, 320.0]


@pytest.fixture(scope="module")
def wing():
    return wing_panel()


def errors(report, kind=None):
    return [f for f in report["findings"]
            if f["severity"] == "error" and (kind is None or f["kind"] == kind)]


def test_true_wing_has_no_findings_above_info(wing):
    report = check(*wing)
    assert [f for f in report["findings"] if f["severity"] != "info"] == []
    # 6 ribs a side, two notches each, every one seated.
    assert len(report["seats"]) == 24
    for s in report["seats"]:
        assert s["offset_mm"] == pytest.approx(0.0, abs=1e-6)
        assert s["floor_gap_mm"] == pytest.approx(0.0, abs=1e-6)


def by_kind(report, kind):
    return [f for f in report["findings"] if f["kind"] == kind]


def instance(asm, station):
    return next(i for i in asm["instances"] if i["at"][1] == station)


def test_member_solid_is_its_rectangle_along_its_path(wing):
    report = check(*wing)
    spar = next(b for b in report["bodies"] if b["id"] == "spar-top")
    assert spar["solid"].volume() == pytest.approx(320.0 * S * S, rel=1e-9)


def test_frames_turn_the_panel_up_and_mirror_it():
    _, _, asm = wing_panel()
    a = math.radians(5.0)
    y, z = 330.0, 16.4125
    right = world_point(asm, "wing-r", [50.0, y, z])
    assert right == pytest.approx(
        [150.0, y * math.cos(a) - z * math.sin(a), 20.0 + y * math.sin(a) + z * math.cos(a)])
    left = world_point(asm, "wing-l", [50.0, y, z])
    assert left == pytest.approx([right[0], -right[1], right[2]])


def test_rib_shifted_aft_hits_both_spars_on_both_sides(wing):
    plan, parts, asm = copy.deepcopy(wing)
    instance(asm, 140.0)["at"][0] = 2.0
    report = check(plan, parts, asm)
    walls = by_kind(report, "seat-wall")
    assert len(walls) == 4  # two notches, mirrored
    assert all(f["size_mm"] == pytest.approx(2.0) for f in walls)
    hits = by_kind(report, "interference")
    assert len(hits) == 4
    # Overlap: 2 mm along the chord x the rib's thickness x the spar's side.
    assert all(f["volume_mm3"] == pytest.approx(2.0 * T * S, rel=1e-6) for f in hits)


def test_rib_without_top_notch_collides_with_the_top_spar(wing):
    plan, parts, asm = copy.deepcopy(wing)
    bad = copy.deepcopy(parts["r1"])
    bad["id"], bad["qty"] = "r1-nt", 2
    bad["features"] = [f for f in bad["features"] if f["edge"] != 2]
    parts["r1-nt"] = bad
    parts["r1"]["qty"] = 10
    instance(asm, 200.0)["part"] = "r1-nt"
    report = check(plan, parts, asm)
    hits = by_kind(report, "interference")
    assert sorted(tuple(sorted(f["items"])) for f in hits) == [
        ("r1-4", "spar-top"), ("r1-4@wing-l", "spar-top@wing-l")]
    assert all(f["volume_mm3"] == pytest.approx(S * T * S, rel=1e-6) for f in hits)
    assert errors(report, "count") == []


def test_spar_of_another_size_leaves_notches_orphaned(wing):
    plan, parts, asm = copy.deepcopy(wing)
    plan["materials"].append({"id": "spruce-3-16-sq", "kind": "strip",
                              "nominal_thickness_mm": 4.7625, "width_mm": 4.7625,
                              "grain": "length"})
    next(m for m in asm["members"] if m["id"] == "spar-top")["material"] = "spruce-3-16-sq"
    report = check(plan, parts, asm)
    assert len(errors(report, "orphan-notch")) == 12  # every top notch, both sides
    hits = by_kind(report, "interference")
    assert len(hits) == 12
    # The 3/16 in strip centred on the 1/8 in notch: its box below the rib top
    # (4.7625 x (18 - 14.03125)) less the empty notch (3.175 x 3.175), x rib thickness.
    big = 4.7625
    area = big * (18.0 - (16.4125 - big / 2)) - S * S
    assert all(f["volume_mm3"] == pytest.approx(area * T, rel=1e-6) for f in hits)


def test_missing_instance_breaks_the_count(wing):
    plan, parts, asm = copy.deepcopy(wing)
    asm["instances"].remove(instance(asm, 320.0))
    report = check(plan, parts, asm)
    assert errors(report, "count") == [
        {"kind": "count", "severity": "error", "items": ["r1"], "expected": 12, "found": 10}]


def test_unplaced_part_is_not_counted(wing):
    plan, parts, asm = copy.deepcopy(wing)
    parts["g1"] = copy.deepcopy(parts["r1"]) | {"id": "g1", "qty": 4}
    asm["unplaced"] = [{"part": "g1", "reason": "gusset: v0 places no gussets"}]
    assert errors(check(plan, parts, asm), "count") == []


def test_raised_rib_is_off_the_spar_line(wing):
    """Root rib raised 0.5 mm. The notch floors' line is fitted through all six ribs, so
    the raised one sits delta * (1 - h) off it, h its leverage in a straight-line fit:
    1/n + (s - mean)^2 / sum((s_i - mean)^2) = 1/6 + 150^2 / 63000."""
    plan, parts, asm = copy.deepcopy(wing)
    instance(asm, 20.0)["at"][2] = 0.5
    report = check(plan, parts, asm)
    h = 1 / 6 + 150.0 ** 2 / 63000.0
    lines = by_kind(report, "spar-line")
    assert len(lines) == 4  # both spars, both sides
    assert all(f["size_mm"] == pytest.approx(0.5 * (1 - h), abs=1e-3) for f in lines)
    cut = by_kind(report, "seat-floor-cut")  # top notch pushed down onto the top spar
    gap = by_kind(report, "seat-floor-gap")  # bottom notch lifted off the bottom spar
    assert [f["size_mm"] for f in cut] == pytest.approx([0.5, 0.5])
    assert [f["size_mm"] for f in gap] == pytest.approx([0.5, 0.5])
    hits = by_kind(report, "interference")
    assert len(hits) == 2
    assert all(f["volume_mm3"] == pytest.approx(S * T * 0.5, rel=1e-6) for f in hits)


def test_strip_that_touches_no_part_is_loose(wing):
    plan, parts, asm = copy.deepcopy(wing)
    stray = copy.deepcopy(asm["members"][0])
    stray["id"] = "stray"
    stray["path"] = [[200.0, 10.0, 50.0], [200.0, 330.0, 50.0]]  # aft of the TE, above
    asm["members"].append(stray)
    report = check(plan, parts, asm)
    assert sorted(f["items"][0] for f in by_kind(report, "member-loose")) == [
        "stray", "stray@wing-l"]
    assert errors(report) == []
