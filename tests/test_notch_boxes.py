"""bv trace --notch-boxes: notches drawn as a box inside the part, standing on a continuous
outline (Guillow's kit plans: "NOTCH AS SHOWN"). The outline runs on across the notch
mouth; the box behind it is the notch to cut. Synthetic R1 at 300 dpi, line drawing."""

import json
import subprocess
import sys

import numpy as np
import pytest
import yaml
from PIL import Image, ImageDraw

from balsa_vectorize.geometry import flatten
from balsa_vectorize.part import notch_geometry
from balsa_vectorize.synth import materials, rib_r1

DPI = 300
K = DPI / 25.4  # px per mm
SS = 4  # supersampling
LINE_MM = 0.3
PLAN = {"materials": materials(), "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}
ORIGIN = (10.0, 30.0)  # sheet mm of R1's (0, 0); y down on the sheet


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "balsa_vectorize", *args],
                          capture_output=True, check=False, text=True)


def to_px(p):
    return ((ORIGIN[0] + p[0]) * K * SS, (ORIGIN[1] - p[1]) * K * SS)


@pytest.fixture
def sheet(tmp_path):
    truth = rib_r1()
    w, h = int(175 * K), int(40 * K)
    big = Image.new("L", (w * SS, h * SS), 255)
    d = ImageDraw.Draw(big)
    lw = round(LINE_MM * K * SS)
    o = truth["outline"]
    pts = [to_px(p) for p in flatten(o["start"], o["segments"])]  # no notches cut
    d.line(pts + [pts[0]], fill=0, width=lw, joint="curve")
    for g in notch_geometry(truth, PLAN):  # each notch as a box standing on the outline
        c, n = np.asarray(g["centre"]), np.asarray(g["inward"])
        t = np.array([n[1], -n[0]])
        hw, dep = g["width_mm"] / 2, g["depth_mm"]
        box = [c - t * hw, c + t * hw, c + t * hw + n * dep, c - t * hw + n * dep]
        q = [to_px(p) for p in box]
        d.line(q + [q[0]], fill=0, width=lw)
    big.resize((w, h), Image.BOX).save(tmp_path / "sheet.png", dpi=(DPI, DPI))
    (tmp_path / "plan.yaml").write_text(yaml.safe_dump(PLAN))
    (tmp_path / "truth.json").write_text(json.dumps(truth))
    return tmp_path


def trace(sheet, *extra):
    mm = 1 / K
    t = [[mm, 0.0, -ORIGIN[0]], [0.0, -mm, ORIGIN[1]]]
    result = run_cli("trace", str(sheet / "sheet.png"), "--fit", "--transform", json.dumps(t),
                     "--plan", str(sheet / "plan.yaml"), *extra)
    assert result.returncode == 0, result.stderr
    (o,) = json.loads(result.stdout)["outlines"]
    return o


def test_without_the_option_boxes_are_not_notches(sheet):
    assert trace(sheet)["notches"] == []


def test_notch_boxes_are_cut_as_notches(sheet):
    o = trace(sheet, "--notch-boxes")
    assert len(o["notches"]) == 2
    assert all(n["mates"] for n in o["notches"])
    (sheet / "traced.json").write_text(json.dumps(
        {"outline": o["outline"], "features": o["notches"]}))
    cmp = json.loads(run_cli("compare", "--plan", str(sheet / "plan.yaml"), "--truth",
                             str(sheet / "truth.json"), "--traced",
                             str(sheet / "traced.json")).stdout)
    assert cmp["contour"]["mean_mm"] <= 0.05
    assert len(cmp["notches"]["pairs"]) == 2
    for p in cmp["notches"]["pairs"]:
        assert abs(p["depth_error_mm"]) <= 0.1
