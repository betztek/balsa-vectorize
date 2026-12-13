"""bv trace --fill: parts printed as plain paper on a hatched background (old Aeromodeller
plans such as Topsy's rib templates), with no outline line to follow."""

import json
import subprocess
import sys

import numpy as np
import pytest
import yaml
from PIL import Image, ImageDraw

from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import materials, rib_r1

DPI = 200
K = DPI / 25.4  # px per mm
SS = 4  # supersampling
PLAN = {"materials": materials(), "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}
ORIGIN = (10.0, 30.0)  # sheet mm of R1's (0, 0); y down on the sheet


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "balsa_vectorize", *args],
                          capture_output=True, check=False, text=True)


def to_px(p, ss=1):
    return ((ORIGIN[0] + p[0]) * K * ss, (ORIGIN[1] - p[1]) * K * ss)


@pytest.fixture
def sheet(tmp_path):
    w, h = int(175 * K), int(40 * K)
    big = Image.new("L", (w * SS, h * SS), 255)
    d = ImageDraw.Draw(big)
    period = 0.8 * K * SS  # 0.8 mm hatch, lines half as wide
    for x in np.arange(-h * SS, w * SS, period):
        d.line([(x, h * SS), (x + h * SS, 0)], fill=0, width=int(period / 2))
    truth = rib_r1()
    rib = [to_px(p, SS) for p in outline_polyline(truth, PLAN)]
    mask = Image.new("L", big.size, 0)
    ImageDraw.Draw(mask).polygon(rib, fill=255)
    sq = [to_px(p, SS) for p in ((60.0, 7.0), (63.0, 7.0), (63.0, 10.0), (60.0, 10.0))]
    ImageDraw.Draw(mask).polygon(sq, fill=0)  # a spar hole: hatched like the background
    big.paste(255, mask=mask)
    big.resize((w, h), Image.BOX).save(tmp_path / "sheet.png", dpi=(DPI, DPI))
    (tmp_path / "plan.yaml").write_text(yaml.safe_dump(PLAN))
    truth["features"] = [f for f in truth["features"] if f["type"] != "notch"]
    (tmp_path / "truth.json").write_text(json.dumps(truth))
    return tmp_path


def test_fill_traces_the_paper_part_on_a_hatched_background(sheet):
    mm = 1 / K
    t = [[mm, 0.0, -ORIGIN[0]], [0.0, -mm, ORIGIN[1]]]
    result = run_cli("trace", str(sheet / "sheet.png"), "--fill", "--fit",
                     "--transform", json.dumps(t), "--plan", str(sheet / "plan.yaml"))
    assert result.returncode == 0, result.stderr
    (o,) = json.loads(result.stdout)["outlines"]
    assert len(o["notches"]) == 2
    assert len(o["holes_px"]) == 1
    part = {"outline": o["outline"], "features": o["notches"]}
    (sheet / "traced.json").write_text(json.dumps(part))
    truth = json.loads((sheet / "truth.json").read_text())
    truth["features"] = rib_r1()["features"]
    (sheet / "truth.json").write_text(json.dumps(truth))
    cmp = json.loads(run_cli("compare", "--plan", str(sheet / "plan.yaml"), "--truth",
                             str(sheet / "truth.json"), "--traced",
                             str(sheet / "traced.json")).stdout)
    assert cmp["contour"]["mean_mm"] <= 0.1
    assert len(cmp["notches"]["pairs"]) == 2


def test_fill_square_hole_becomes_a_shaped_hole(sheet):
    """A square spar hole is not a circle: --fit gives it as a shaped hole (part-model.md,
    hole `outline`) rather than only a flag, so the part keeps it."""
    from balsa_vectorize.part import hole_polylines

    mm = 1 / K
    t = [[mm, 0.0, -ORIGIN[0]], [0.0, -mm, ORIGIN[1]]]
    result = run_cli("trace", str(sheet / "sheet.png"), "--fill", "--fit",
                     "--transform", json.dumps(t))
    assert result.returncode == 0, result.stderr
    (o,) = json.loads(result.stdout)["outlines"]
    (hole,) = o["holes"]
    assert "outline" in hole
    (poly,) = hole_polylines({"features": [hole]})
    p = np.asarray(poly)
    assert p.min(axis=0) == pytest.approx([60.0, 7.0], abs=0.15)
    assert p.max(axis=0) == pytest.approx([63.0, 10.0], abs=0.15)
