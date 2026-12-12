"""Synthetic rib plan: expected values come from the rib's defined geometry, worked by hand.

Rib R1 (part-model.md defaults: origin at LE, x toward TE, y up), chord 150 mm:
  TE bottom (150, 0) -> TE top (150, 2) -> cubic to (60, 18) -> top flat to (40, 18)
  -> cubic to (0, 5) -> LE arc r=5 about (5, 5) to (5, 0) -> bottom line to (150, 0).
  Bounding box x 0..150, y 0..18 (every cubic control point lies inside it).
Spar notches, 1/8" (3.175 mm) square spars, fit 0: centred at x = 50 on the top flat and
on the bottom line, 3.175 mm wide and 3.175 mm deep.
Sheet: 10 mm margin round the bounding box.
"""

import json
import math

import pytest
import yaml
from PIL import Image

from balsa_vectorize.part import notch_width
from balsa_vectorize.synth import write_rib_plan

DPI = 300
MARGIN = 10.0
SPAR = 3.175  # 1/8 in
X_MIN, Y_MAX = 0.0, 18.0


@pytest.fixture(scope="module")
def plan(tmp_path_factory):
    return write_rib_plan(tmp_path_factory.mktemp("rib"), dpi=DPI)


@pytest.fixture(scope="module")
def sheet(plan):
    return Image.open(plan["sheet"])


def test_sheet_png_states_dpi_and_covers_rib_plus_margin(sheet):
    # PNG stores pixels per metre as an integer: 300 dpi -> 11811 px/m -> 299.9994 dpi.
    assert sheet.info["dpi"] == pytest.approx((DPI, DPI), abs=0.01)
    assert sheet.size == (
        math.ceil((150 + 2 * MARGIN) / 25.4 * DPI),  # 2008
        math.ceil((18 + 2 * MARGIN) / 25.4 * DPI),  # 449
    )


def pixel(sheet, x_mm, y_mm):
    """Grey value of the sheet pixel containing part point (x, y)."""
    s = DPI / 25.4
    u = (x_mm - X_MIN + MARGIN) * s
    v = (Y_MAX - y_mm + MARGIN) * s
    return sheet.getpixel((math.floor(u), math.floor(v)))


ON_OUTLINE = {
    "bottom line": (100.0, 0.0),
    "TE line": (150.0, 1.0),
    # Cubic Bézier at t = 1/2 is (P0 + 3 P1 + 3 P2 + P3) / 8.
    "TE cubic midpoint": ((150 + 3 * 110 + 3 * 80 + 60) / 8, (2 + 3 * 8 + 3 * 18 + 18) / 8),
    "top flat": (43.0, 18.0),
    "LE cubic midpoint": ((40 + 3 * 20 + 3 * 0 + 0) / 8, (18 + 3 * 18 + 3 * 14 + 5) / 8),
    "LE arc at 225 deg": (5 - 5 / math.sqrt(2), 5 - 5 / math.sqrt(2)),
}

PAPER = {
    "inside rib": (75.0, 8.0),
    "margin before LE": (-5.0, 9.0),
    "1 mm above bottom line": (100.0, 1.0),
    "1 mm below bottom line": (100.0, -1.0),
    "1 mm inside top flat": (43.0, 17.0),
}


@pytest.mark.parametrize("name", ON_OUTLINE)
def test_outline_is_inked(sheet, name):
    assert pixel(sheet, *ON_OUTLINE[name]) < 128


@pytest.mark.parametrize("name", PAPER)
def test_away_from_outline_is_paper(sheet, name):
    assert pixel(sheet, *PAPER[name]) > 200


HALF = SPAR / 2
NOTCH_INKED = {
    "bottom notch floor": (50.0, SPAR),
    "bottom notch LE side": (50.0 - HALF, SPAR / 2),
    "bottom notch TE side": (50.0 + HALF, SPAR / 2),
    "bottom line just before notch": (47.5, 0.0),
    "top notch floor": (50.0, 18.0 - SPAR),
    "top notch LE side": (50.0 - HALF, 18.0 - SPAR / 2),
    "top notch TE side": (50.0 + HALF, 18.0 - SPAR / 2),
    "top flat just after notch": (52.5, 18.0),
}
NOTCH_PAPER = {
    "bottom notch mouth": (50.0, 0.0),
    "inside bottom notch": (50.0, SPAR / 2),
    "top notch mouth": (50.0, 18.0),
    "inside top notch": (50.0, 18.0 - SPAR / 2),
}


@pytest.mark.parametrize("name", NOTCH_INKED)
def test_notch_edges_are_inked(sheet, name):
    assert pixel(sheet, *NOTCH_INKED[name]) < 128


@pytest.mark.parametrize("name", NOTCH_PAPER)
def test_notch_gap_is_paper(sheet, name):
    assert pixel(sheet, *NOTCH_PAPER[name]) > 200


@pytest.fixture(scope="module")
def part(plan):
    (path,) = plan["parts"]
    return json.loads(path.read_text())


@pytest.fixture(scope="module")
def plan_yaml(plan):
    return yaml.safe_load(plan["plan"].read_text())


def test_part_outline_is_the_defined_rib(part):
    assert part["id"] == "r1" and part["label"] == "R1"
    assert part["outline"]["start"] == [150.0, 0.0]
    assert [(s["type"], s["to"]) for s in part["outline"]["segments"]] == [
        ("line", [150.0, 2.0]),
        ("cubic", [60.0, 18.0]),
        ("line", [40.0, 18.0]),
        ("cubic", [0.0, 5.0]),
        ("arc", [5.0, 0.0]),
        ("line", [150.0, 0.0]),
    ]


def test_part_notches_mate_the_spar_and_store_no_width(part, plan_yaml):
    notches = [f for f in part["features"] if f["type"] == "notch"]
    assert [(n["edge"], n["position_mm"], n["depth_mm"]) for n in notches] == [
        (2, 10.0, SPAR),  # top flat runs x 60 -> 40: centre at x = 50
        (5, 45.0, SPAR),  # bottom line runs x 5 -> 150: centre at x = 50
    ]
    for n in notches:
        assert "width_mm" not in n
        assert notch_width(n, plan_yaml) == pytest.approx(SPAR)  # spar 1/8 in + fit 0


def test_part_provenance_maps_sheet_px_to_part_mm(part):
    s = 25.4 / DPI
    assert part["provenance"]["sheet"] == "sheet1"
    # x = u*s - margin + x_min;  y = y_max + margin - v*s
    expected = [[s, 0.0, X_MIN - MARGIN], [0.0, -s, Y_MAX + MARGIN]]
    for row, want in zip(part["provenance"]["transform"], expected, strict=True):
        assert row == pytest.approx(want)


def test_plan_yaml_states_sheet_dpi_materials_and_zero_fit(plan_yaml, plan):
    (sheet,) = plan_yaml["sheets"]
    assert sheet["id"] == "sheet1" and sheet["dpi"] == DPI
    assert (plan["plan"].parent / sheet["file"]) == plan["sheet"]
    assert sheet["calibration"]["mm_per_px"] == pytest.approx([25.4 / DPI, 25.4 / DPI])
    spar = {m["id"]: m for m in plan_yaml["materials"]}["spruce-1-8-sq"]
    assert spar["nominal_thickness_mm"] == pytest.approx(SPAR)
    assert plan_yaml["fit"]["default"] == {"fit_mm": 0.0, "kerf_mm": 0.0}
