"""Notch detector: fitted outline -> un-notched outline + typed notch features.

Expected values come from the synthetic parts' definitions: R1 has two 1/8" spar notches
centred at x = 50, F1 two 1/8" longeron notches centred at y = 10, all 3.175 mm deep.
"""

import json

import numpy as np
import pytest
import yaml
from PIL import Image

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.fit import fit_outline
from balsa_vectorize.geometry import flatten
from balsa_vectorize.metrics import compare_notches, contour_error
from balsa_vectorize.notch import detect_notches
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import (
    RIB_MATERIAL,
    SPAR_MATERIAL,
    former_f1,
    materials,
    rib_r1,
    write_sample_sheet,
)

PLAN = {"materials": materials(), "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}


def bare(part):
    return flatten(part["outline"]["start"], part["outline"]["segments"])


@pytest.mark.parametrize("make", [rib_r1, former_f1], ids=["R1", "F1"])
def test_exact_outline_gives_back_its_notches(make):
    truth = make()
    fitted = fit_outline(outline_polyline(truth, PLAN), tol=0.01)
    found = detect_notches(fitted, PLAN)
    traced = {"outline": found["outline"], "features": found["notches"]}
    report = compare_notches(traced, truth, PLAN)
    assert report["missing"] == [] and report["extra"] == []
    for pair in report["pairs"]:
        assert pair["centre_mm"] <= 0.02
        assert pair["width_error_mm"] == pytest.approx(0.0)
        assert abs(pair["depth_error_mm"]) <= 0.02
        assert pair["angle_error_deg"] <= 1.0
    assert all(n["mates"] == SPAR_MATERIAL for n in found["notches"])
    # The outline left over is the part without its notches.
    assert (
        contour_error(
            flatten(found["outline"]["start"], found["outline"]["segments"]), bare(truth)
        )["max_mm"]
        <= 0.02
    )


def test_notch_matching_no_material_is_flagged():
    truth = rib_r1()
    truth["features"][0]["mates"] = RIB_MATERIAL  # 1/16" wide: 1.5875 mm
    plan = {"materials": [m for m in materials() if m["id"] == SPAR_MATERIAL], "fit": PLAN["fit"]}
    fitted = fit_outline(outline_polyline(truth, PLAN), tol=0.01)
    found = detect_notches(fitted, plan)
    odd = [n for n in found["notches"] if n["mates"] is None]
    assert len(odd) == 1
    assert odd[0]["measured_width_mm"] == pytest.approx(1.5875, abs=0.02)
    assert any("matches no material" in f for f in found["flags"])


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_traced_old_print_notches_match_truth(tmp_path, seed):
    out = write_sample_sheet(tmp_path, degrade=Degrade.preset("old-print"), seed=seed)
    plan = yaml.safe_load(out["plan"].read_text())
    from balsa_vectorize.trace import trace_sheet

    traced = trace_sheet(np.asarray(Image.open(out["sheet"])))
    for path in out["parts"]:
        truth = json.loads(path.read_text())
        t = np.array(truth["provenance"]["transform"])

        def to_mm(pts, t=t):
            return np.asarray(pts) @ t[:, :2].T + t[:, 2]

        tpoly = outline_polyline(truth, plan)
        o = min(traced, key=lambda o: contour_error(to_mm(o["outline_px"]), tpoly)["mean_mm"])
        untrusted = [q for b in o["bridges_px"] for q in to_mm(b)]
        found = detect_notches(fit_outline(to_mm(o["outline_px"]), untrusted=untrusted), plan)
        report = compare_notches(
            {"outline": found["outline"], "features": found["notches"]}, truth, plan
        )
        assert report["missing"] == [] and report["extra"] == [], (truth["id"], report)
        for pair in report["pairs"]:
            assert pair["centre_mm"] <= 0.25, (truth["id"], pair)
            assert pair["width_error_mm"] == pytest.approx(0.0), (truth["id"], pair)
            assert abs(pair["depth_error_mm"]) <= 0.25, (truth["id"], pair)
