"""Crop: a sheet region resampled to square pixels in paper mm, with its transforms.

Expected values come from synthetic sheets drawn with a known calibration (part-model.md →
Calibration): sheet px = R(rotation) · diag(1/sx, 1/sy) · paper mm.

Sheet A, sx = 0.1, sy = 0.12 mm/px, no skew: 2000 x 1500 px, white, black rectangle on
px [500, 900) x [400, 700), i.e. 40 x 36 mm of paper. Crop box px (400, 300)-(1000, 800)
= 60 x 60 mm; at 0.1 mm/px out that is 600 x 600 px, the rectangle at crop px
[100, 500) x [120, 480): 400 x 360 px.

Sheet B: the same 40 x 36 mm rectangle, paper corner at (50, 48) mm, on a sheet skewed by
2 degrees. Cropped with that skew it comes out square to the crop: 400 x 360 px again.
"""

import json
import math

import pytest
from PIL import Image, ImageDraw

from balsa_vectorize.cli import main
from balsa_vectorize.crop import CropError, crop

SX, SY = 0.1, 0.12


def _dark_bbox_and_area(img):
    g = img.convert("L")
    w, h = g.size
    data = g.tobytes()
    xs, ys = [], []
    for j in range(h):
        row = data[j * w:(j + 1) * w]
        for i, val in enumerate(row):
            if val < 128:
                xs.append(i)
                ys.append(j)
    return (min(xs), min(ys), max(xs) + 1, max(ys) + 1), len(xs)


@pytest.fixture(scope="module")
def sheet_a(tmp_path_factory):
    img = Image.new("L", (2000, 1500), 255)
    ImageDraw.Draw(img).rectangle([500, 400, 899, 699], fill=0)
    path = tmp_path_factory.mktemp("crop") / "a.png"
    img.save(path)
    return path


def _to_px(m, rot_deg):
    x, y = m[0] / SX, m[1] / SY
    t = math.radians(rot_deg)
    return (x * math.cos(t) - y * math.sin(t), x * math.sin(t) + y * math.cos(t))


@pytest.fixture(scope="module")
def sheet_b(tmp_path_factory):
    img = Image.new("L", (2000, 1500), 255)
    corners = [(50, 48), (90, 48), (90, 84), (50, 84)]  # mm: 40 x 36
    ImageDraw.Draw(img).polygon([_to_px(c, 2.0) for c in corners], fill=0)
    path = tmp_path_factory.mktemp("crop") / "b.png"
    img.save(path)
    return path


def test_crop_resamples_to_square_paper_mm(sheet_a, tmp_path):
    out = crop(sheet_a, box_px=[400, 300, 1000, 800], mm_per_px=[SX, SY],
               out_mm_per_px=0.1, out=tmp_path / "c.png")
    assert (out["width_px"], out["height_px"]) == (600, 600)
    bbox, area = _dark_bbox_and_area(Image.open(out["file"]))
    assert bbox == pytest.approx((100, 120, 500, 480), abs=1)
    assert area == pytest.approx(400 * 360, rel=0.01)


def test_crop_reports_transforms(sheet_a, tmp_path):
    out = crop(sheet_a, box_px=[400, 300, 1000, 800], mm_per_px=[SX, SY],
               out_mm_per_px=0.1, out=tmp_path / "c.png")
    t = out["crop_px_to_sheet_px"]
    assert t[0] == pytest.approx([1.0, 0.0, 400.0])
    assert t[1] == pytest.approx([0.0, 0.1 / 0.12, 300.0])
    m = out["crop_px_to_paper_mm"]
    assert m[0] == pytest.approx([0.1, 0.0, 40.0])
    assert m[1] == pytest.approx([0.0, 0.1, 36.0])
    s = out["sheet_px_to_paper_mm"]
    assert s[0] == pytest.approx([SX, 0.0, 0.0])
    assert s[1] == pytest.approx([0.0, SY, 0.0])


def test_skewed_sheet_crops_square(sheet_b, tmp_path):
    # Box chosen in sheet px round the skewed rectangle.
    out = crop(sheet_b, box_px=[300, 300, 1000, 800], mm_per_px=[SX, SY], rotation_deg=2.0,
               out_mm_per_px=0.1, out=tmp_path / "b.png")
    (x0, y0, x1, y1), area = _dark_bbox_and_area(Image.open(out["file"]))
    assert (x1 - x0, y1 - y0) == pytest.approx((400, 360), abs=2)
    assert area == pytest.approx(400 * 360, rel=0.01)
    # The rectangle's paper corner (50, 48) mm sits where crop_px_to_paper_mm says.
    m = out["crop_px_to_paper_mm"]
    assert m[0][0] * x0 + m[0][2] == pytest.approx(50.0, abs=0.15)
    assert m[1][1] * y0 + m[1][2] == pytest.approx(48.0, abs=0.15)


def test_default_output_resolution_keeps_the_finer_axis(sheet_a, tmp_path):
    out = crop(sheet_a, box_px=[400, 300, 1000, 800], mm_per_px=[SX, SY], out=tmp_path / "d.png")
    assert out["out_mm_per_px"] == pytest.approx(0.1)


def test_box_outside_the_sheet_is_an_error(sheet_a, tmp_path):
    with pytest.raises(CropError) as e:
        crop(sheet_a, box_px=[2100, 1600, 2200, 1700], mm_per_px=[SX, SY], out=tmp_path / "e.png")
    assert e.value.code == "box_outside_sheet"


def test_box_past_the_edge_is_clipped_and_flagged(sheet_a, tmp_path):
    out = crop(sheet_a, box_px=[1900, 1400, 2100, 1600], mm_per_px=[SX, SY],
               out_mm_per_px=0.1, out=tmp_path / "g.png")
    assert out["box_px"] == [1900, 1400, 2000, 1500]
    assert (out["width_px"], out["height_px"]) == (100, 120)
    assert any("clipped" in f for f in out["flags"])


def test_cli_crop(sheet_a, tmp_path, capsys):
    rc = main(["crop", str(sheet_a), "--box", "400,300,1000,800", "--mm-per-px", "0.1,0.12",
               "--out-mm-per-px", "0.1", "--out", str(tmp_path / "f.png")])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["width_px"], out["height_px"]) == (600, 600)
