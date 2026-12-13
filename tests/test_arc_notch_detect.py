"""Notches on arcs found in a fitted outline, cut or drawn as a sign (a box standing on
the arc, as old plans draw stringer notches). Expected values: former F2's definition,
three 1/16 in stringer notches on its r = 30 mm top arc, 1.5875 mm deep."""

import json
import re

import numpy as np
import pytest
import yaml
from PIL import Image

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.fit import fit_outline, gap_flags
from balsa_vectorize.geometry import flatten
from balsa_vectorize.metrics import compare_notches, distances_to, resample
from balsa_vectorize.notch import detect_notches
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import STRINGER_MATERIAL, former_f2, former_materials, write_former_plan
from balsa_vectorize.trace import trace_sheet

PLAN = {"materials": former_materials(), "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}


# A gap this close to a notch's centre leaves its corners inside the fitter's untrusted
# zone (UNTRUSTED_MM = 1.0 round the bridge, plus the notch's 1.8 mm corner reach): such a
# notch may be missed, never misplaced. Gaps: the drawn breaks (truth.yaml, part mm) and
# the ones the tracer bridged (old-print tone and noise open some of its own).
HIDDEN_MM = 3.0


def check(found, truth, centre_tol, depth_tol, outline_tol, breaks=()):
    assert found["flags"] == [], found["flags"]
    traced = {"outline": found["outline"], "features": found["notches"]}
    report = compare_notches(traced, truth, PLAN)
    assert report["extra"] == [], report
    for m in report["missing"]:
        near = [b for b in breaks if np.hypot(*(np.asarray(b) - m["centre"])) <= HIDDEN_MM]
        assert near, ("missed a notch no break hides", m, report)
    for pair in report["pairs"]:
        assert pair["centre_mm"] <= centre_tol, pair
        assert pair["width_error_mm"] == pytest.approx(0.0)  # from the material
        assert abs(pair["depth_error_mm"]) <= depth_tol, pair
    assert all(n["mates"] == STRINGER_MATERIAL for n in found["notches"])
    # The bare outline is the truth's outline without notches, away from the gaps and the
    # missed notches (a gap leaves the fitter nothing trusted to follow there).
    hidden = [np.asarray(q, float) for q in breaks] + [np.asarray(m["centre"]) for m in
                                                       report["missing"]]
    o = truth["outline"]
    a = resample(flatten(found["outline"]["start"], found["outline"]["segments"]))
    b = resample(flatten(o["start"], o["segments"]))

    def away(pts):
        keep = np.ones(len(pts), dtype=bool)
        for q in hidden:
            keep &= np.hypot(*(pts - q).T) > HIDDEN_MM
        return keep

    d = np.concatenate([distances_to(a[away(a)], b), distances_to(b[away(b)], a)])
    assert d.max() <= outline_tol, d.max()
    return report


def test_exact_outline_with_arc_notches_gives_them_back():
    truth = former_f2()
    fitted = fit_outline(outline_polyline(truth, PLAN), tol=0.01)
    # 0.04: the fitter lets short runs stray past its tolerance (its dent allowance), and
    # its arc pieces between these notches stray up to 0.023 mm from r = 30.
    found = detect_notches(fitted, PLAN)
    check(found, truth, 0.04, 0.02, 0.04)
    on_arc(found)


def on_arc(found):
    """All three notches sit on one arc edge: the curved edge is rebuilt across them."""
    edges = {n["edge"] for n in found["notches"]}
    assert len(edges) == 1, found["notches"]
    assert found["outline"]["segments"][edges.pop()]["type"] == "arc"


def traced(tmp_path, signs, preset="clean", seed=0):
    degrade = Degrade.preset(preset)
    if signs:
        import dataclasses

        degrade = dataclasses.replace(degrade, notch_signs=True)
    out = write_former_plan(tmp_path, degrade=degrade, seed=seed)
    truth = json.loads(out["parts"][0].read_text())
    t = np.array(truth["provenance"]["transform"])
    (o,) = trace_sheet(np.asarray(Image.open(out["sheet"])))
    pts = np.asarray(o["outline_px"]) @ t[:, :2].T + t[:, 2]
    unt = [q for b in o["bridges_px"] for q in np.asarray(b) @ t[:, :2].T + t[:, 2]]
    plan = yaml.safe_load(out["plan"].read_text())
    bridges = [np.asarray(b) @ t[:, :2].T + t[:, 2] for b in o["bridges_px"]]
    breaks = [b["at"] for b in yaml.safe_load(out["truth"].read_text())["breaks"]] + [
        b.mean(axis=0) for b in bridges
    ]
    fitted = fit_outline(pts, untrusted=unt)
    fitted["gap_flags"] = gap_flags(pts, bridges)
    return fitted, truth, plan, breaks


CASES = [("clean", 0)] + [("old-print", s) for s in (1, 2, 3, 4, 5)]


@pytest.mark.parametrize("preset, seed", CASES)
def test_traced_arc_notches_match_truth(tmp_path, preset, seed):
    fitted, truth, plan, breaks = traced(tmp_path, signs=False, preset=preset, seed=seed)
    tol = 0.15 if preset == "clean" else 0.3  # as the straight-edge notch tests
    found = detect_notches(fitted, plan)
    report = check(found, truth, tol, tol, 2 * tol, breaks)
    assert report["pairs"], report  # each case finds at least one
    # Each miss comes with a flag on the gap that hid it.
    at = [np.array(json.loads(re.search(r"gap at (\[[^\]]*\])", g).group(1)))
          for g in fitted["gap_flags"]]
    for m in report["missing"]:
        assert any(np.hypot(*(a - m["centre"])) <= HIDDEN_MM for a in at), (m, at)
    if preset == "clean":
        on_arc(found)


@pytest.mark.parametrize("preset, seed", CASES)
def test_notch_signs_become_notches_when_asked(tmp_path, preset, seed):
    fitted, truth, plan, breaks = traced(tmp_path, signs=True, preset=preset, seed=seed)
    plain = detect_notches(fitted, plan)
    assert plain["notches"] == []  # tabs are part of the outline unless the plan says so
    tol = 0.15 if preset == "clean" else 0.3
    found = detect_notches(fitted, plan, signs=True)
    report = check(found, truth, tol, tol, 2 * tol, breaks)
    assert report["pairs"], report
    if preset == "clean":
        on_arc(found)


def test_a_tab_wider_than_any_material_stays_outline():
    """F2's body below the arc is a 50 mm "tab" on the arc's chord: never a notch."""
    truth = former_f2()
    o = {"start": [-25.0, 0.0], "segments": [{"type": "line", "to": [25.0, 0.0]},
         {"type": "line", "to": [25.0, 8.0]}, {"type": "line", "to": [-25.0, 8.0]},
         {"type": "line", "to": [-25.0, 0.0]}]}
    assert detect_notches(o, PLAN, signs=True)["notches"] == []
    assert truth["outline"]["segments"][2]["type"] == "arc"
