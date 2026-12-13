"""Measure a drawn circle (wheel, hole): centre and the two semi-axes in sheet px. A circle of
known diameter gives a calibration reference along each axis at once.

Expected values come from circles drawn at known coordinates. A 60 mm paper circle on a
sheet with sx = 0.1, sy = 0.12 mm/px is an ellipse of semi-axes 300 x 250 px. Drawn with
Pillow's ellipse outline, 4 px wide, inside the box (200, 100)-(800, 600): outer edge at
that box, line centre 2 px inside, so centre-line semi-axes 298 x 248 px, centre (500, 350).
Spokes and a hub inside the rim must not pull the fit.
"""

import json

import pytest
from PIL import Image, ImageDraw

from balsa_vectorize.calibrate import fit
from balsa_vectorize.cli import main
from balsa_vectorize.measure import MeasureError, measure_circle

SX, SY = 0.1, 0.12


@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    img = Image.new("L", (1000, 700), 250)
    d = ImageDraw.Draw(img)
    d.ellipse([200, 100, 799, 599], outline=10, width=4)
    for end in [(500, 110), (790, 350), (500, 590), (210, 350), (300, 170), (700, 530)]:
        d.line([(500, 350), end], fill=10, width=2)  # spokes
    d.ellipse([470, 325, 529, 374], outline=10, width=3)  # hub
    path = tmp_path_factory.mktemp("circle") / "wheel.png"
    img.save(path)
    return path


def test_rim_centre_and_semi_axes(wheel):
    m = measure_circle(wheel, box_px=[180, 80, 820, 620])
    assert m["centre_px"] == pytest.approx([500, 350], abs=1)
    assert m["semi_axes_px"] == pytest.approx([298, 248], abs=1)
    assert m["thickness_px"] == pytest.approx(4, abs=1)
    assert m["outer_semi_axes_px"] == pytest.approx([300, 250], abs=1)


def test_diameter_gives_two_references_that_calibrate_both_axes(wheel):
    m = measure_circle(wheel, box_px=[180, 80, 820, 620], diameter_mm=60.0, edge="outer",
                       label="wheel")
    refs = m["references"]
    assert [r["label"] for r in refs] == ["wheel (u diameter)", "wheel (v diameter)"]
    assert fit(refs)["mm_per_px"] == pytest.approx([SX, SY], rel=0.005)


def test_empty_box_is_an_error(wheel):
    with pytest.raises(MeasureError) as e:
        measure_circle(wheel, box_px=[850, 620, 990, 690])
    assert e.value.code == "no_line"


def test_cli_measure_circle(wheel, capsys):
    rc = main(["measure-circle", str(wheel), "--box", "180,80,820,620", "--diameter-mm", "60",
               "--edge", "outer"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["references"]) == 2


@pytest.fixture(scope="module")
def heavy_wheel(tmp_path_factory):
    """Same rim, but a solid 160 px hub and 24 thick spokes outweigh the rim's pixels."""
    import math

    img = Image.new("L", (1000, 700), 250)
    d = ImageDraw.Draw(img)
    d.ellipse([200, 100, 799, 599], outline=10, width=4)
    d.ellipse([420, 270, 579, 429], fill=10)
    for k in range(24):
        t = 2 * math.pi * k / 24
        d.line([(500, 350), (500 + 290 * math.cos(t), 350 + 240 * math.sin(t))], fill=10,
               width=7)
    path = tmp_path_factory.mktemp("circle") / "heavy.png"
    img.save(path)
    return path


def test_heavy_hub_and_spokes_do_not_pull_the_rim(heavy_wheel):
    m = measure_circle(heavy_wheel, box_px=[180, 80, 820, 620])
    assert m["centre_px"] == pytest.approx([500, 350], abs=1)
    assert m["outer_semi_axes_px"] == pytest.approx([300, 250], abs=1.5)
