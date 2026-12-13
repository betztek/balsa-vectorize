"""Holes: traced inside each part, fitted as circles in mm, checked against F1's hole
(centre (0, 22), diameter 20 mm). Hatched R1 must give none."""

import json

import numpy as np
import pytest
from PIL import Image

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.holes import fit_hole
from balsa_vectorize.metrics import compare_holes, contour_error
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import materials, write_sample_sheet
from balsa_vectorize.trace import trace_sheet

PLAN = {"materials": materials(), "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}


@pytest.mark.parametrize(
    "preset, seed, tol", [("clean", 0, 0.05), ("old-print", 1, 0.15), ("old-print", 2, 0.15)]
)
def test_f1_hole_found_and_r1_has_none(tmp_path, preset, seed, tol):
    out = write_sample_sheet(tmp_path, degrade=Degrade.preset(preset), seed=seed)
    traced = trace_sheet(np.asarray(Image.open(out["sheet"])))
    for path in out["parts"]:
        truth = json.loads(path.read_text())
        t = np.array(truth["provenance"]["transform"])

        def to_mm(pts, t=t):
            return np.asarray(pts) @ t[:, :2].T + t[:, 2]

        tpoly = outline_polyline(truth, PLAN)
        o = min(traced, key=lambda o: contour_error(to_mm(o["outline_px"]), tpoly)["mean_mm"])
        holes = [fit_hole(to_mm(h)) for h in o["holes_px"]]
        assert all(h["type"] == "hole" for h in holes), holes
        report = compare_holes({"features": holes}, truth)
        assert report["missing"] == [] and report["extra"] == [], (truth["id"], report)
        for pair in report["pairs"]:
            assert pair["centre_mm"] <= tol, pair
            assert abs(pair["diameter_error_mm"]) <= tol, pair


def test_fit_hole_flags_a_non_circle():
    square = [(0, 0), (10, 0), (10, 10), (0, 10)]
    pts = [np.array(a) + (np.array(b) - a) * t for a, b in zip(square, square[1:] + square[:1])
           for t in np.linspace(0, 1, 50, endpoint=False)]
    h = fit_hole(pts)
    assert h["type"] == "flag" and "not a circle" in h["message"]
