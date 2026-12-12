"""Measure a drawn straight line: endpoints, angle, thickness. For calibration references
and sheet skew, so their coordinates come from a tool, not from looking at an image.

Expected values come from lines drawn at known coordinates on synthetic sheets.
Line A: (100, 200) -> (1100, 230) px, 4 px wide: length 1000.45 px, angle atan(30/1000) =
1.7184 degrees below the u axis (v grows downward), skew from horizontal the same.
"""

import json
import math

import pytest
from PIL import Image, ImageDraw

from balsa_vectorize.cli import main
from balsa_vectorize.measure import MeasureError, measure_line

ANGLE_A = math.degrees(math.atan2(30, 1000))


@pytest.fixture(scope="module")
def sheet(tmp_path_factory):
    img = Image.new("L", (1400, 600), 250)
    d = ImageDraw.Draw(img)
    d.line([(100, 200), (1100, 230)], fill=10, width=4)
    d.line([(300, 400), (300, 580)], fill=10, width=3)  # vertical line B: 180 px
    for k in range(40):  # specks of dirt well off line A
        d.point((150 + 25 * k, 120), fill=0)
    path = tmp_path_factory.mktemp("measure") / "sheet.png"
    img.save(path)
    return path


def test_line_endpoints_angle_and_thickness(sheet):
    m = measure_line(sheet, box_px=[50, 100, 1150, 300])
    p0, p1 = sorted([m["p0_px"], m["p1_px"]])
    assert p0 == pytest.approx([100, 200], abs=2)
    assert p1 == pytest.approx([1100, 230], abs=2)
    assert m["length_px"] == pytest.approx(1000.45, abs=3)
    assert m["angle_deg"] == pytest.approx(ANGLE_A, abs=0.02)
    assert m["skew_deg"] == pytest.approx(ANGLE_A, abs=0.02)
    assert m["thickness_px"] == pytest.approx(4, abs=1)


def test_specks_off_the_line_do_not_move_it(sheet):
    m = measure_line(sheet, box_px=[50, 100, 1150, 300])
    assert m["outliers_px"] >= 40
    assert m["rms_offset_px"] < 1.5


def test_vertical_line_skew_is_measured_from_the_v_axis(sheet):
    m = measure_line(sheet, box_px=[280, 380, 320, 590])
    assert abs(m["angle_deg"]) == pytest.approx(90, abs=0.5)
    assert m["skew_deg"] == pytest.approx(0, abs=0.5)
    assert m["length_px"] == pytest.approx(180, abs=3)


def test_empty_box_is_an_error(sheet):
    with pytest.raises(MeasureError) as e:
        measure_line(sheet, box_px=[1200, 400, 1300, 500])
    assert e.value.code == "no_line"


def test_cli_measure_line(sheet, capsys):
    assert main(["measure-line", str(sheet), "--box", "50,100,1150,300"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["angle_deg"] == pytest.approx(ANGLE_A, abs=0.02)
