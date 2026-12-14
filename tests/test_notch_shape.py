"""bv trace --notch-shape: notches found from the traced outline's shape, before fitting.

A small notch drawn with a heavy line on a coarse scan (Guillow's half formers: 3/32"
stringer notches, a 0.5 mm line, 200 dpi) has walls only a few line widths long. The
fitter rounds or splits them, and the segment-based detector, which wants three straight
segments, misses most of them. Synthetic half former: a quarter circle (r 22 mm) with five
3/32" sq. notches square to the arc, drawn notched, each drawn point off by up to about
0.1 mm (hand drafting), blurred and noisy (a coarse scan of an old print). Without the
option the existing detector finds 0 to 2 of the 5 on these sheets."""

import json
import math
import subprocess
import sys

import numpy as np
import pytest
import yaml
from PIL import Image, ImageDraw, ImageFilter

from balsa_vectorize.part import outline_polyline

DPI = 200
K = DPI / 25.4  # px per mm
SS = 4  # supersampling
LINE_MM = 0.5
STRINGER = "balsa-3-32-sq"
MATERIALS = [
    {"id": "balsa-1-8", "kind": "sheet", "nominal_thickness_mm": 3.175, "grain": "length"},
    {"id": STRINGER, "kind": "strip", "nominal_thickness_mm": 2.38125, "width_mm": 2.38125,
     "grain": "length"},
]
PLAN = {"materials": MATERIALS, "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}
ORIGIN = (10.0, 35.0)  # sheet mm of the part's (0, 0); y down on the sheet
R = 22.0


def half_former():
    """Quarter-circle half former: origin at the centre, 4 mm straight sides along both
    axes (so the arc's ends aren't corners against the notches), notches at 15, 30, 45,
    60 and 75 degrees along the arc."""
    arc_len = R * math.pi / 2
    return {
        "id": "h1", "label": "H1", "qty": 1, "mirror": False, "material": "balsa-1-8",
        "grain_deg": 90.0,
        "outline": {
            "start": [0.0, 0.0],
            "segments": [
                {"type": "line", "to": [R, 0.0]},
                {"type": "arc", "to": [0.0, R], "radius": R, "ccw": True, "large": False},
                {"type": "line", "to": [0.0, 0.0]},
            ],
        },
        "features": [
            {"type": "notch", "mates": STRINGER, "edge": 1, "position_mm": arc_len * f,
             "depth_mm": 2.38125}
            for f in (1 / 6, 2 / 6, 3 / 6, 4 / 6, 5 / 6)
        ],
        "status": "generated",
        "flags": ["origin: arc centre"],
    }


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "balsa_vectorize", *args],
                          capture_output=True, check=False, text=True)


def to_px(p):
    return ((ORIGIN[0] + p[0]) * K * SS, (ORIGIN[1] - p[1]) * K * SS)


JITTER_MM = 0.05  # standard deviation of each drawn point's offset
BLUR_PX = 0.7
NOISE = 25.0  # grey levels


def longeron_former():
    """The half former with one deep notch whose walls run level (along the fuselage, as
    Guillow's longeron notches do), 20 deg along the arc: turned -20 deg from square."""
    part = half_former()
    part["features"] = [
        {"type": "notch", "mates": STRINGER, "edge": 1, "position_mm": R * math.radians(20),
         "depth_mm": 4.0, "angle_deg": -20.0},
        {"type": "notch", "mates": STRINGER, "edge": 1, "position_mm": R * math.radians(60),
         "depth_mm": 2.38125},
    ]
    return part


def make_sheet(tmp_path, seed=0, truth=None):
    rng = np.random.default_rng(seed)
    truth = truth or half_former()
    w, h = int(40 * K), int(45 * K)
    big = Image.new("L", (w * SS, h * SS), 255)
    d = ImageDraw.Draw(big)
    pts = [to_px(p + rng.normal(0.0, JITTER_MM, 2)) for p in outline_polyline(truth, PLAN)]
    d.line(pts + [pts[0]], fill=0, width=round(LINE_MM * K * SS), joint="curve")
    grey = np.asarray(big.resize((w, h), Image.BOX).filter(ImageFilter.GaussianBlur(BLUR_PX)),
                      float) + rng.normal(0.0, NOISE, (h, w))
    Image.fromarray(np.clip(grey, 0, 255).astype(np.uint8)).save(tmp_path / "sheet.png",
                                                                 dpi=(DPI, DPI))
    (tmp_path / "plan.yaml").write_text(yaml.safe_dump(PLAN))
    (tmp_path / "truth.json").write_text(json.dumps(truth))
    return tmp_path


@pytest.fixture(params=[0, 1, 2])
def sheet(tmp_path, request):
    return make_sheet(tmp_path, request.param)


def trace(sheet, *extra):
    mm = 1 / K
    t = [[mm, 0.0, -ORIGIN[0]], [0.0, -mm, ORIGIN[1]]]
    result = run_cli("trace", str(sheet / "sheet.png"), "--fit", "--transform", json.dumps(t),
                     "--plan", str(sheet / "plan.yaml"), *extra)
    assert result.returncode == 0, result.stderr
    (o,) = json.loads(result.stdout)["outlines"]
    return o


@pytest.fixture(params=[0, 1, 2])
def longeron_sheet(tmp_path, request):
    return make_sheet(tmp_path, request.param, longeron_former())


def compare(sheet, o):
    (sheet / "traced.json").write_text(json.dumps(
        {"outline": o["outline"], "features": o["notches"]}))
    return json.loads(run_cli("compare", "--plan", str(sheet / "plan.yaml"), "--truth",
                              str(sheet / "truth.json"), "--traced",
                              str(sheet / "traced.json")).stdout)


def test_notch_shape_finds_every_notch(sheet):
    o = trace(sheet, "--notch-shape")
    assert len(o["notches"]) == 5
    assert all(n["mates"] == STRINGER for n in o["notches"])
    cmp = compare(sheet, o)
    assert cmp["contour"]["mean_mm"] <= 0.1
    assert len(cmp["notches"]["pairs"]) == 5
    for p in cmp["notches"]["pairs"]:
        assert p["centre_mm"] <= 0.2
        assert abs(p["depth_error_mm"]) <= 0.2
        assert abs(p["angle_error_deg"]) <= 3.0


def test_concave_corners_that_are_no_notch_stay_as_drawn():
    """Closing fills an inside corner with a fillet; only notches may stay filled."""
    from shapely.geometry import Polygon

    from balsa_vectorize.notch import shape_notches

    ell = [(0.0, 0.0), (30.0, 0.0), (30.0, 15.0), (15.0, 15.0), (15.0, 30.0), (0.0, 30.0)]
    pts, found = shape_notches(ell, PLAN)
    assert found == []
    assert Polygon(pts).symmetric_difference(Polygon(ell)).area <= 0.01


def test_notch_shape_keeps_walls_turned_from_square(longeron_sheet):
    o = trace(longeron_sheet, "--notch-shape")
    assert len(o["notches"]) == 2
    turned = max(o["notches"], key=lambda n: abs(n.get("angle_deg", 0.0)))
    assert turned["angle_deg"] == pytest.approx(-20.0, abs=3.0)
    cmp = compare(longeron_sheet, o)
    assert len(cmp["notches"]["pairs"]) == 2
    for p in cmp["notches"]["pairs"]:
        assert p["centre_mm"] <= 0.25
        assert abs(p["depth_error_mm"]) <= 0.25
        assert abs(p["angle_error_deg"]) <= 3.0


def test_a_mouth_across_a_joint_of_two_arcs_is_kept():
    """The fitter may join two arcs of different radius inside a notch mouth; no one circle
    holds both whole arcs, but one holds the outline across the mouth."""
    from balsa_vectorize.notch import notches_from_shape

    j = (20 * math.cos(math.pi / 3), 20 * math.sin(math.pi / 3))  # joint, r 20 -> r 30
    c2 = (j[0] - 30 * math.cos(math.pi / 3), j[1] - 30 * math.sin(math.pi / 3))
    end = (c2[0] + 30 * math.cos(math.radians(100)), c2[1] + 30 * math.sin(math.radians(100)))
    outline = {"start": [20.0, 0.0], "segments": [
        {"type": "arc", "to": list(j), "radius": 20.0, "ccw": True, "large": False},
        {"type": "arc", "to": list(end), "radius": 30.0, "ccw": True, "large": False},
        {"type": "line", "to": [end[0], 0.0]},
        {"type": "line", "to": [20.0, 0.0]},
    ]}
    a0, a1 = math.pi / 3 - 1.19 / 20, math.pi / 3 + 1.19 / 30
    m0 = np.array([20 * math.cos(a0), 20 * math.sin(a0)])
    m1 = np.array([c2[0] + 30 * math.cos(a1), c2[1] + 30 * math.sin(a1)])
    got = notches_from_shape(outline, [(m0, m1, 2.4, 2.38125, None)], PLAN)
    assert len(got["notches"]) == 1, got["flags"]
    assert got["notches"][0]["mates"] == STRINGER
