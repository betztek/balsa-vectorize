"""Calibration: per-axis scale from reference dimensions.

Expected values come from synthetic references: known mm vectors turned into px with a
known scale (and rotation), so the fit must recover that scale. Model (part-model.md →
Calibration): mm vector = S · R(-rotation) · px vector, S = diag(sx, sy) in mm per px.
"""

import json
import math

import pytest

from balsa_vectorize.calibrate import CalibrationError, fit
from balsa_vectorize.cli import main

SX, SY = 0.127, 0.1283  # 200 dpi scan, paper shrunk 1% more along y


def _ref(label, mm_vec, sx=SX, sy=SY, rot_deg=0.0, p0=(100.0, 200.0)):
    """Px endpoints for a reference whose true length vector on paper is mm_vec."""
    dx, dy = mm_vec[0] / sx, mm_vec[1] / sy
    t = math.radians(rot_deg)
    rx = dx * math.cos(t) - dy * math.sin(t)
    ry = dx * math.sin(t) + dy * math.cos(t)
    return {"label": label, "expected_mm": math.hypot(*mm_vec), "p0_px": list(p0),
            "p1_px": [p0[0] + rx, p0[1] + ry]}


def test_recovers_per_axis_scale_from_a_horizontal_and_a_vertical_reference():
    refs = [_ref("span", (762.0, 0.0)), _ref("fuselage depth", (0.0, 101.6))]
    cal = fit(refs)
    assert cal["mm_per_px"] == pytest.approx([SX, SY], rel=1e-9)
    assert cal["isotropic"] is False
    assert cal["max_residual_mm"] == pytest.approx(0.0, abs=1e-9)


def test_diagonal_references_constrain_both_axes():
    refs = [_ref("a", (300.0, 400.0)), _ref("b", (400.0, -100.0)), _ref("c", (50.0, 500.0))]
    assert fit(refs)["mm_per_px"] == pytest.approx([SX, SY], rel=1e-9)


def test_rotation_is_removed_before_fitting():
    refs = [_ref("span", (762.0, 0.0), rot_deg=1.5), _ref("depth", (0.0, 101.6), rot_deg=1.5)]
    assert fit(refs, rotation_deg=1.5)["mm_per_px"] == pytest.approx([SX, SY], rel=1e-9)
    # Ignoring the rotation mixes the axes: the fit no longer recovers the scale.
    assert fit(refs)["mm_per_px"] != pytest.approx([SX, SY], rel=1e-6)


def test_residuals_show_disagreeing_references():
    # Two 100 mm horizontal references measured 1000 and 1010 px: no single sx fits both.
    # Best sx is about 0.0995, so they come out about 99.5 and 100.5 mm: residuals ~±0.5.
    refs = [
        {"label": "a", "expected_mm": 100.0, "p0_px": [0, 0], "p1_px": [1000, 0]},
        {"label": "b", "expected_mm": 100.0, "p0_px": [0, 50], "p1_px": [1010, 50]},
        {"label": "v", "expected_mm": 50.0, "p0_px": [0, 0], "p1_px": [0, 500]},
    ]
    cal = fit(refs)
    assert cal["max_residual_mm"] == pytest.approx(0.5, abs=0.05)
    by = {r["label"]: r for r in cal["references"]}
    assert by["a"]["residual_mm"] == pytest.approx(-0.5, abs=0.05)
    assert by["b"]["residual_mm"] == pytest.approx(0.5, abs=0.05)


def test_references_along_one_axis_only_fall_back_to_isotropic_and_say_so():
    refs = [_ref("span", (762.0, 0.0)), _ref("chord", (150.0, 0.0), p0=(0, 0))]
    cal = fit(refs)
    assert cal["isotropic"] is True
    assert cal["mm_per_px"] == pytest.approx([SX, SX], rel=1e-9)
    assert any("isotropic" in f for f in cal["flags"])


def test_single_reference_is_isotropic():
    cal = fit([_ref("span", (762.0, 0.0))])
    assert cal["isotropic"] is True
    assert cal["mm_per_px"] == pytest.approx([SX, SX], rel=1e-9)


def test_no_references_is_an_error():
    with pytest.raises(CalibrationError) as e:
        fit([])
    assert e.value.code == "no_references"


def test_zero_length_reference_is_an_error_naming_it():
    with pytest.raises(CalibrationError) as e:
        fit([{"label": "bad", "expected_mm": 10.0, "p0_px": [5, 5], "p1_px": [5, 5]}])
    assert e.value.code == "bad_reference" and "bad" in e.value.message


def test_cli_reads_references_json(tmp_path, capsys):
    refs = tmp_path / "refs.json"
    refs.write_text(json.dumps({"references": [_ref("span", (762.0, 0.0)),
                                               _ref("depth", (0.0, 101.6))]}))
    assert main(["calibrate", str(refs)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["mm_per_px"] == pytest.approx([SX, SY], rel=1e-9)
    assert out["rotation_deg"] == 0.0
