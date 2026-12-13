"""Several parts on one synthetic sheet: former F1 (lightening hole, longeron notches) and
rib R1, F1 drawn at an angle. Expected values come from F1's defined geometry and the
placement angle, worked here by hand.

Former F1 (origin bottom centre, x right, y up): bottom (-20, 0) -> (20, 0), right side up
to (20, 35), semicircle r = 20 about (0, 35) over the top to (-20, 35), left side down.
1/8" (3.175 mm) square longeron notches centred at y = 10 on both sides, 3.175 mm deep.
Lightening hole: centre (0, 22), diameter 20.
"""

import json
import math

import numpy as np
import pytest
import yaml
from PIL import Image

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.metrics import compare_holes, contour_error
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import write_sample_sheet

DPI = 300
K = DPI / 25.4
F1_ANGLE = 15.0  # degrees, counterclockwise on screen
SPAR = 3.175


@pytest.fixture(scope="module")
def sheet_plan(tmp_path_factory):
    out = write_sample_sheet(tmp_path_factory.mktemp("sheet"), dpi=DPI)
    parts = {p.stem: json.loads(p.read_text()) for p in out["parts"]}
    img = np.asarray(Image.open(out["sheet"]), dtype=float)
    return out, parts, img


def to_px(part, x, y):
    t = np.vstack([np.array(part["provenance"]["transform"]), [0, 0, 1]])
    u, v, _ = np.linalg.inv(t) @ [x, y, 1.0]
    return u, v


def grey(img, part, x, y):
    u, v = to_px(part, x, y)
    return img[math.floor(v), math.floor(u)]


def test_sheet_holds_both_parts(sheet_plan):
    _, parts, _ = sheet_plan
    assert sorted(parts) == ["f1", "r1"]


def test_f1_transform_is_scale_and_its_placement_angle(sheet_plan):
    _, parts, _ = sheet_plan
    a = math.radians(F1_ANGLE)
    c, s = math.cos(a), math.sin(a)
    # part (x, y up) -> screen (right, down): rotate the y-down vector (x, -y) by +a on screen.
    forward = K * np.array([[c, -s], [-s, -c]])
    lin = np.array(parts["f1"]["provenance"]["transform"])[:, :2]
    assert lin == pytest.approx(np.linalg.inv(forward))


F1_INK = {
    "bottom": (0.0, 0.0),
    "right side": (20.0, 25.0),
    "top of arc": (0.0, 55.0),
    "arc at 45 deg": (20 * math.cos(math.pi / 4), 35 + 20 * math.sin(math.pi / 4)),
    "right notch floor": (20.0 - SPAR, 10.0),
    "left notch floor": (-20.0 + SPAR, 10.0),
    "hole top": (0.0, 32.0),
    "hole right": (10.0, 22.0),
}
F1_PAPER = {
    "hole centre": (0.0, 22.0),
    "right notch mouth": (20.0, 10.0),
    "inside, below hole": (0.0, 6.0),
}


@pytest.mark.parametrize("name", F1_INK)
def test_f1_lines_are_inked(sheet_plan, name):
    _, parts, img = sheet_plan
    assert grey(img, parts["f1"], *F1_INK[name]) < 128


@pytest.mark.parametrize("name", F1_PAPER)
def test_f1_gaps_are_paper(sheet_plan, name):
    _, parts, img = sheet_plan
    assert grey(img, parts["f1"], *F1_PAPER[name]) > 200


def test_r1_still_drawn_where_its_transform_says(sheet_plan):
    _, parts, img = sheet_plan
    for p in [(100.0, 0.0), (43.0, 18.0), (50.0, SPAR)]:
        assert grey(img, parts["r1"], *p) < 128


def test_f1_hole_in_part_file(sheet_plan):
    _, parts, _ = sheet_plan
    (hole,) = [f for f in parts["f1"]["features"] if f["type"] == "hole"]
    assert hole["centre"] == [0.0, 22.0] and hole["diameter_mm"] == 20.0
    assert hole["purpose"] == "lightening"


def test_compare_holes(sheet_plan):
    _, parts, _ = sheet_plan
    f1 = parts["f1"]
    same = compare_holes(f1, f1)
    assert same["missing"] == [] and same["extra"] == []
    assert same["pairs"][0]["diameter_error_mm"] == pytest.approx(0.0)
    smaller = json.loads(json.dumps(f1))
    next(h for h in smaller["features"] if h["type"] == "hole")["diameter_mm"] = 19.0
    assert compare_holes(smaller, f1)["pairs"][0]["diameter_error_mm"] == pytest.approx(-1.0)
    none = json.loads(json.dumps(f1))
    none["features"] = [f for f in none["features"] if f["type"] != "hole"]
    assert len(compare_holes(none, f1)["missing"]) == 1


def test_hatching_skips_the_hole(tmp_path):
    out = write_sample_sheet(tmp_path, dpi=DPI, degrade=Degrade(hatch_mm=2.0, hatch_line_mm=0.2))
    parts = {p.stem: json.loads(p.read_text()) for p in out["parts"]}
    img = np.asarray(Image.open(out["sheet"]), dtype=float)
    f1 = parts["f1"]

    def dark(x0, x1, y0, y1):
        vals = [grey(img, f1, x, y) for x in np.arange(x0, x1, 0.1) for y in np.arange(y0, y1, 0.1)]
        return (np.array(vals) < 128).mean()

    assert dark(-4, 4, 18, 26) == 0  # inside the hole
    assert 0.05 < dark(-10, 10, 2, 8) < 0.2  # solid former below the hole


def test_former_self_contour_is_exact(sheet_plan):
    out, parts, _ = sheet_plan
    plan = yaml.safe_load(out["plan"].read_text())
    poly = outline_polyline(parts["f1"], plan)
    assert contour_error(poly, poly)["max_mm"] == pytest.approx(0.0, abs=1e-9)
