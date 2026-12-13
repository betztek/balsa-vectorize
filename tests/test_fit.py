"""Segment fitting: closed polyline (part mm) -> part-model outline (line, arc, cubic).

Expected values come from the synthetic parts' defined geometry: R1's notch and trailing
edge corners and F1's semicircle (radius 20 mm) and corners. Targets on traced sheets are
the ones moved here from trace v0 (docs/DECISIONS.md): clean max 0.1 mm, old-print max
0.25 mm.
"""

import json

import numpy as np
import pytest
import yaml
from PIL import Image

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.fit import fit_outline
from balsa_vectorize.geometry import flatten
from balsa_vectorize.metrics import contour_error
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import former_f1, materials, rib_r1, write_sample_sheet
from balsa_vectorize.trace import trace_sheet

PLAN = {"materials": materials(), "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}
S = 3.175
H = S / 2
R1_CORNERS = [  # trailing edge and both spar notches (4 corners each)
    (150.0, 0.0),
    (150.0, 2.0),
    (50 + H, 18.0),
    (50 + H, 18 - S),
    (50 - H, 18 - S),
    (50 - H, 18.0),
    (50 - H, 0.0),
    (50 - H, S),
    (50 + H, S),
    (50 + H, 0.0),
]
F1_CORNERS = [
    (-20.0, 0.0),
    (20.0, 0.0),
    (20.0, 10 - H),
    (20 - S, 10 - H),
    (20 - S, 10 + H),
    (20.0, 10 + H),
    (-20.0, 10 + H),
    (-20 + S, 10 + H),
    (-20 + S, 10 - H),
    (-20.0, 10 - H),
]


def vertices(outline):
    return np.array([outline["start"]] + [s["to"] for s in outline["segments"]])


def assert_corners_sharp(outline, corners, tol):
    v = vertices(outline)
    for c in corners:
        assert np.hypot(*(v - c).T).min() <= tol, c


def fitted_error(outline, truth_poly):
    return contour_error(flatten(outline["start"], outline["segments"]), truth_poly)


@pytest.mark.parametrize(
    "part, corners", [(rib_r1(), R1_CORNERS), (former_f1(), F1_CORNERS)], ids=["R1", "F1"]
)
def test_exact_polyline_refits_with_sharp_corners(part, corners):
    truth = outline_polyline(part, PLAN)
    out = fit_outline(truth, tol=0.01)
    assert fitted_error(out, truth)["max_mm"] <= 0.02
    assert_corners_sharp(out, corners, 0.01)


def test_f1_top_is_one_arc_of_radius_20():
    out = fit_outline(outline_polyline(former_f1(), PLAN), tol=0.01)
    arcs = [s for s in out["segments"] if s["type"] == "arc"]
    assert len(arcs) == 1
    assert arcs[0]["radius"] == pytest.approx(20.0, abs=0.01)


def test_straight_edges_are_lines():
    out = fit_outline(outline_polyline(rib_r1(), PLAN))
    lines = [s for s in out["segments"] if s["type"] == "line"]
    assert len(lines) >= 9  # TE, 6 notch walls/floors, bottom either side of the notch


def traced_parts(out):
    plan = yaml.safe_load(out["plan"].read_text())
    traced = trace_sheet(np.asarray(Image.open(out["sheet"])))
    for path in out["parts"]:
        part = json.loads(path.read_text())
        t = np.array(part["provenance"]["transform"])
        truth = outline_polyline(part, plan)
        cands = [
            (
                np.asarray(o["outline_px"]) @ t[:, :2].T + t[:, 2],
                [np.asarray(b) @ t[:, :2].T + t[:, 2] for b in o["bridges_px"]],
            )
            for o in traced
        ]
        best, bridges = min(cands, key=lambda c: contour_error(c[0], truth)["mean_mm"])
        untrusted = [pt for b in bridges for pt in (b[0], b[1], (b[0] + b[1]) / 2)]
        yield part["id"], best, truth, untrusted


@pytest.mark.parametrize("preset, limit", [("clean", 0.1), ("old-print", 0.25)])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_fitted_trace_meets_targets(tmp_path, preset, limit, seed):
    out = write_sample_sheet(tmp_path, degrade=Degrade.preset(preset), seed=seed)
    for part_id, traced, truth, untrusted in traced_parts(out):
        fitted = fit_outline(traced, untrusted=untrusted)
        err = fitted_error(fitted, truth)
        assert err["max_mm"] <= limit, (part_id, err)
        corners = R1_CORNERS if part_id == "r1" else F1_CORNERS
        assert_corners_sharp(fitted, corners, 0.05 if preset == "clean" else limit)
