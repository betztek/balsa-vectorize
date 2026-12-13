"""Printwood: parts printed on a sheet of wood, whose edges on the sheet's border are the
border itself and aren't drawn. The synthetic sheet: 8 x 2.5 in (203.2 x 63.5 mm), F1 with
its flat bottom on the sheet's bottom edge (undrawn), R1 inside, fully drawn."""

import json

import numpy as np
import pytest
import yaml
from PIL import Image

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.metrics import compare_holes, contour_error
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import write_printwood_sheet
from balsa_vectorize.trace import trace_cells


def to_mm(part, pts):
    t = np.array(part["provenance"]["transform"])
    return np.asarray(pts) @ t[:, :2].T + t[:, 2]


def test_printwood_sheet_leaves_the_border_edge_undrawn(tmp_path):
    out = write_printwood_sheet(tmp_path)
    image = np.asarray(Image.open(out["sheet"]))
    assert image.shape == (750, 2400)  # 2.5 x 8 in at 300 dpi
    f1 = json.loads((tmp_path / "parts" / "f1.json").read_text())
    t = np.array(f1["provenance"]["transform"])
    # F1's bottom edge (y = 0) is the sheet's bottom edge, v = 750 px.
    a = t[:, :2]
    uv0 = np.linalg.solve(a, np.array([-10.0, 0.0]) - t[:, 2])
    assert uv0[1] == pytest.approx(750.0)
    assert image[-3:, int(uv0[0]) - 5 : int(uv0[0]) + 5].min() > 250  # not drawn
    # Its side 2 mm up is drawn.
    side = np.linalg.solve(a, np.array([-20.0, 2.0]) - t[:, 2])
    assert image[int(side[1]), int(side[0]) - 3 : int(side[0]) + 4].min() < 128


PLAN_FIT = {"fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}


@pytest.mark.parametrize("preset", ["clean", "scan"])
def test_cells_trace_parts_closed_by_the_border(tmp_path, preset):
    degrade = None
    if preset == "scan":  # tone, noise and blur of an old print, no geometry changes
        degrade = Degrade(paper=232.0, ink=35.0, gradient=12.0, noise=6.0, blur_px=0.8)
    out = write_printwood_sheet(tmp_path, degrade=degrade)
    plan = yaml.safe_load(out["plan"].read_text())
    cells = trace_cells(np.asarray(Image.open(out["sheet"])), dpi=300, border=True)
    for path in out["parts"]:
        part = json.loads(path.read_text())
        truth = outline_polyline(part, plan)
        best = min(cells, key=lambda c: contour_error(to_mm(part, c["outline_px"]), truth)["mean_mm"])
        err = contour_error(to_mm(part, best["outline_px"]), truth)
        # Raw-contour limits as for closed parts (test_trace): clean 0.15 mm; the scan's
        # blur and noise as in old-print, without wobble: 0.3 mm.
        assert err["max_mm"] <= (0.15 if preset == "clean" else 0.3), (part["id"], err)
        on_border = any("sheet border" in f for f in best["flags"])
        assert on_border is (part["id"] == "f1")
        # Holes: cells whose paper lies inside this one's, across one stroke.
        holes = [_hole(part, c["outline_px"]) for c in cells if c["inside_of"] == best["cell"]]
        report = compare_holes({"features": holes}, part)
        assert report["missing"] == [] and report["extra"] == [], (part["id"], report)
        for pair in report["pairs"]:
            tol = 0.05 if preset == "clean" else 0.15  # as in test_holes
            assert pair["centre_mm"] <= tol and abs(pair["diameter_error_mm"]) <= tol, pair


def _hole(part, loop):
    from balsa_vectorize.holes import fit_hole

    h = fit_hole(to_mm(part, loop))
    assert h["type"] == "hole", h
    return h
