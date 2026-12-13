"""Trace v0: sheet image -> closed centreline outlines in sheet px, scored against the
synthetic ground truth with the contour metric (docs/DECISIONS.md).

Limits for this raw contour, from its known error sources (docs/DECISIONS.md, 2026-12-12):
- clean max 0.15 mm: concave corners round by (sqrt 2 - 1) * half the stroke (0.06 mm at
  300 dpi) plus one pixel of binarization (0.085 mm);
- old-print, more than 1.5 mm from a recorded break: max 0.3 mm (wobble 0.08 + corner
  rounding 0.06 + blurred binarization 0.1 + level bias 0.03) and mean 0.08 mm (wobble of
  +-0.08 mm alone averages ~0.045 mm);
- old-print near a break: max 1.0 mm. A bridge cuts corners, or bends toward a hatch
  line that meets the break's end.
The tighter targets (clean 0.1 mm, old-print 0.25 mm) apply to the fitted outline.
"""

import json

import numpy as np
import pytest
import yaml
from PIL import Image

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.metrics import contour_error, distances_to, resample
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import (
    RIB_MATERIAL,
    rib_r1,
    write_plan,
    write_rib_plan,
    write_sample_sheet,
)
from balsa_vectorize.trace import trace_sheet


def px_to_mm(transform, pts):
    t = np.array(transform)
    return np.asarray(pts) @ t[:, :2].T + t[:, 2]


def score(out, away_mm=0.0):
    """Contour error of each truth part against its closest traced outline. With away_mm,
    also the error over samples further than that from every recorded break, leader,
    letter and notch mark."""
    plan = yaml.safe_load(out["plan"].read_text())
    image = np.asarray(Image.open(out["sheet"]))
    traced = trace_sheet(image)
    errors = {}
    for path in out["parts"]:
        part = json.loads(path.read_text())
        truth = outline_polyline(part, plan)
        tr = part["provenance"]["transform"]
        candidates = [px_to_mm(tr, t["outline_px"]) for t in traced]
        best = min(candidates, key=lambda c: contour_error(c, truth)["mean_mm"])
        errors[part["id"]] = contour_error(best, truth)
        if away_mm:
            truth_yaml = yaml.safe_load(out["truth"].read_text())
            marks = truth_yaml["breaks"] + truth_yaml.get("leaders", [])
            marks += truth_yaml.get("letters", []) + truth_yaml.get("notch_marks", [])
            breaks = np.array([b["at"] for b in marks if b["part"] == part["id"]])
            d = []
            for a, b in [(best, truth), (truth, best)]:
                s = resample(a)
                far = np.ones(len(s), bool)
                for br in breaks:
                    far &= np.hypot(*(s - br).T) > away_mm
                d.append(distances_to(s[far], b))
            d = np.concatenate(d)
            errors[part["id"]]["away"] = {"mean_mm": float(d.mean()), "max_mm": float(d.max())}
    return traced, errors


@pytest.mark.parametrize("writer", [write_rib_plan, write_sample_sheet], ids=["rib", "sheet"])
def test_clean_sheet_traces_within_limits(tmp_path, writer):
    traced, errors = score(writer(tmp_path))
    assert len(traced) == len(errors)
    for part_id, e in errors.items():
        assert e["max_mm"] <= 0.15, (part_id, e)


@pytest.mark.parametrize("writer", [write_rib_plan, write_sample_sheet], ids=["rib", "sheet"])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_old_print_sheet_traces_within_limits(tmp_path, writer, seed):
    out = writer(tmp_path, degrade=Degrade.preset("old-print"), seed=seed)
    traced, errors = score(out, away_mm=1.5)
    assert len(traced) == len(errors)
    for part_id, e in errors.items():
        assert e["max_mm"] <= 1.0, (part_id, e)
        assert e["away"]["max_mm"] <= 0.3, (part_id, e)
        assert e["away"]["mean_mm"] <= 0.08, (part_id, e)


def test_trace_reports_stroke_width(tmp_path):
    traced, _ = score(write_rib_plan(tmp_path))
    # Synthetic line 0.3 mm at 300 dpi = 3.54 px.
    assert traced[0]["stroke_px"] == pytest.approx(0.3 * 300 / 25.4, abs=0.6)


@pytest.mark.parametrize("preset", ["clean", "old-print"])
def test_narrow_notch_is_not_sealed(tmp_path, preset):
    # 1/16" (1.5875 mm) notches leave about 1.3 mm of paper between the drawn walls, near
    # the bridging distance. A sealed notch would score its full 3.175 mm depth.
    part = rib_r1()
    for f in part["features"]:
        f["mates"] = RIB_MATERIAL  # 1/16" sheet
    meta = {"id": "narrow", "title": "R1 with 1/16 notches"}
    out = write_plan(
        tmp_path, meta, [(part, (0.0, 0.0), 0.0)], degrade=Degrade.preset(preset), seed=4
    )
    _, errors = score(out, away_mm=1.5)
    if preset == "clean":
        assert errors["r1"]["max_mm"] <= 0.15, errors
    else:
        assert errors["r1"]["away"]["max_mm"] <= 0.3, errors


def test_part_cut_off_by_the_image_edge_is_flagged(tmp_path):
    """A crop through a part (here R1's bottom edge) must not pass as a whole part."""
    out = write_rib_plan(tmp_path)
    image = np.asarray(Image.open(out["sheet"]))
    (whole,) = trace_sheet(image)
    assert whole["flags"] == []
    v_max = max(v for _, v in whole["outline_px"])
    (cut,) = trace_sheet(image[: int(v_max) + 1])  # through the bottom stroke
    assert any("image edge" in f for f in cut["flags"])


@pytest.mark.parametrize("writer", [write_rib_plan, write_sample_sheet], ids=["rib", "sheet"])
@pytest.mark.parametrize("preset, seed", [("clean", 0), ("old-print", 1), ("old-print", 2)])
def test_lines_touching_an_outline_from_outside_are_not_part_of_it(
    tmp_path, writer, preset, seed
):
    """Leader lines (and text strokes, the same thing to the tracer) touch real outlines.
    Same limits as without them."""
    import dataclasses

    out = writer(tmp_path, degrade=dataclasses.replace(Degrade.preset(preset), leaders=4), seed=seed)
    _, errors = score(out, away_mm=1.5)
    for part_id, e in errors.items():
        if preset == "clean":
            assert e["max_mm"] <= 0.15, (part_id, e)
        else:
            assert e["max_mm"] <= 1.0, (part_id, e)
            assert e["away"]["max_mm"] <= 0.3, (part_id, e)


@pytest.mark.parametrize("writer", [write_rib_plan, write_sample_sheet], ids=["rib", "sheet"])
@pytest.mark.parametrize("preset, seed", [("clean", 0), ("old-print", 1)])
def test_letters_touching_an_outline_are_not_part_of_it(tmp_path, writer, preset, seed):
    """A label's letter joined to the outline: its counter must not count as the part's
    inside (the counter would hold the letter on). Away from letters, same limits as
    without them. At a junction up to 1.5 px of the letter's ink stays on the stroke's
    outer edge (0.13 mm at 300 dpi) on top of binarization (0.085 mm): 0.25 mm."""
    import dataclasses

    out = writer(tmp_path, degrade=dataclasses.replace(Degrade.preset(preset), letters=3), seed=seed)
    _, errors = score(out, away_mm=1.5)
    for part_id, e in errors.items():
        if preset == "clean":
            assert e["max_mm"] <= 0.25, (part_id, e)
            assert e["away"]["max_mm"] <= 0.15, (part_id, e)
        else:
            assert e["max_mm"] <= 1.0, (part_id, e)
            assert e["away"]["max_mm"] <= 0.3, (part_id, e)


@pytest.mark.parametrize("writer", [write_rib_plan, write_sample_sheet], ids=["rib", "sheet"])
@pytest.mark.parametrize("preset, seed", [("clean", 0), ("old-print", 1), ("old-print", 2)])
def test_dashed_notch_marks_are_not_traced_as_tabs(tmp_path, writer, preset, seed):
    """Old plans mark a notch as a dashed box standing on the outline. Bridging must not
    close the dashes into a tab, while real breaks still get bridged. Limits as for
    letters: a mark's base may leave up to 1.5 px on the stroke."""
    import dataclasses

    degrade = dataclasses.replace(Degrade.preset(preset), notch_marks=4)
    _, errors = score(writer(tmp_path, degrade=degrade, seed=seed), away_mm=1.5)
    for part_id, e in errors.items():
        if preset == "clean":
            assert e["max_mm"] <= 0.25, (part_id, e)
            assert e["away"]["max_mm"] <= 0.15, (part_id, e)
        else:
            assert e["max_mm"] <= 1.0, (part_id, e)
            assert e["away"]["max_mm"] <= 0.3, (part_id, e)
