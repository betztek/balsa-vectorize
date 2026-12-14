"""Drawing tolerance: how far a hand-drawn straight edge strays from its line sets how far
fitted segments may stray. Expected values: a sine wobble of amplitude A has RMS A/sqrt(2)
about its centre line over whole periods; the tolerance is three times that, kept within
[TOL_MM, AUTO_MAX_MM]."""

import math

import numpy as np
import pytest

from balsa_vectorize.fit import AUTO_MAX_MM, TOL_MM, drawing_tolerance


def wobbly_square(side, amplitude, wavelength, step=0.01):
    """Counterclockwise square, each side a sine wobble across its line (whole periods)."""
    corners = np.array([[0, 0], [side, 0], [side, side], [0, side]], float)
    pts = []
    for k in range(4):
        a, b = corners[k], corners[(k + 1) % 4]
        d = (b - a) / side
        n = np.array([-d[1], d[0]])
        s = np.arange(0, side, step)
        pts.append(a + s[:, None] * d + (amplitude * np.sin(2 * math.pi * s / wavelength))[:, None] * n)
    return np.vstack(pts)


def test_clean_lines_keep_the_default_tolerance():
    assert drawing_tolerance(wobbly_square(30.0, 0.0, 10.0)) == pytest.approx(TOL_MM)


def test_wobble_sets_three_times_its_rms():
    a = 0.04
    assert drawing_tolerance(wobbly_square(30.0, a, 10.0)) == pytest.approx(
        3 * a / math.sqrt(2), rel=0.05
    )


def test_tolerance_is_capped():
    assert drawing_tolerance(wobbly_square(30.0, 0.2, 10.0)) == pytest.approx(AUTO_MAX_MM)


def test_no_straight_edge_keeps_the_default():
    t = np.linspace(0, 2 * math.pi, 2000, endpoint=False)
    circle = np.column_stack([20 * np.cos(t), 20 * np.sin(t)])
    assert drawing_tolerance(circle) == pytest.approx(TOL_MM)


def test_curved_edges_are_not_measured_as_wobble():
    """A half disc: its straight diameter is clean, its arc is no straight edge."""
    t = np.linspace(0, math.pi, 1500)
    arc = np.column_stack([20 * np.cos(t), 20 * np.sin(t)])
    diameter = np.column_stack([np.linspace(-20, 20, 1000, endpoint=False), np.zeros(1000)])
    assert drawing_tolerance(np.vstack([diameter, arc[:-1]])) == pytest.approx(TOL_MM)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_worn_drawing_fits_with_fewer_segments_and_same_limits(tmp_path, seed):
    """Old-print sheet (wobble 0.08 mm over 15 mm): the drawing tolerance cuts the segment
    count against the fixed 0.05 mm, stays within 2.4x the truth's
    (notches cut) and keeps the trace limits (0.15 mm mean, 0.3 mm max)."""
    import json

    import yaml
    from PIL import Image

    from balsa_vectorize.degrade import Degrade
    from balsa_vectorize.fit import fit_outline
    from balsa_vectorize.geometry import flatten
    from balsa_vectorize.metrics import contour_error
    from balsa_vectorize.part import outline_polyline
    from balsa_vectorize.synth import write_sample_sheet
    from balsa_vectorize.trace import trace_sheet

    out = write_sample_sheet(tmp_path, degrade=Degrade.preset("old-print"), seed=seed)
    plan = yaml.safe_load(out["plan"].read_text())
    traced = trace_sheet(np.asarray(Image.open(out["sheet"])))
    for path in out["parts"]:
        truth = json.loads(path.read_text())
        t = np.array(truth["provenance"]["transform"])

        def to_mm(pts, t=t):
            return np.asarray(pts) @ t[:, :2].T + t[:, 2]

        tpoly = outline_polyline(truth, plan)
        o = min(traced, key=lambda o: contour_error(to_mm(o["outline_px"]), tpoly)["mean_mm"])
        pts = to_mm(o["outline_px"])
        unt = [q for b in o["bridges_px"] for q in to_mm(b)]
        tol = drawing_tolerance(pts, unt)
        fixed = fit_outline(pts, untrusted=unt)
        auto = fit_outline(pts, tol=tol, untrusted=unt)
        truth_count = len(truth["outline"]["segments"]) + 4 * sum(
            f["type"] == "notch" for f in truth["features"]
        )
        # Fewer (was at most 2/3 until 2026-12-14: the no-sag check, fit.BIAS_SHARE, follows
        # this preset's slow 15 mm wobble with more segments; DECISIONS 2026-12-14).
        assert len(auto["segments"]) < len(fixed["segments"]), truth["id"]
        # Was 1.3 x until 2026-12-14; the no-sag check doubles some counts and cuts the mean
        # error to the truth by a third (r1: 0.044 -> 0.028 mm; DECISIONS 2026-12-14).
        assert len(auto["segments"]) <= 2.4 * truth_count, truth["id"]
        e = contour_error(flatten(auto["start"], auto["segments"]), tpoly)
        assert e["mean_mm"] <= 0.15 and e["max_mm"] <= 0.3, (truth["id"], e)
