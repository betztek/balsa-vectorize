"""bv make-part: one traced outline -> a part file (part-model.md), synthetic rib R1."""

import json
import subprocess
import sys

import pytest
import yaml


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "balsa_vectorize", *args],
        capture_output=True,
        check=False,
        text=True,
    )


def apply(m, p):
    return [m[0][0] * p[0] + m[0][1] * p[1] + m[0][2], m[1][0] * p[0] + m[1][1] * p[1] + m[1][2]]


@pytest.fixture
def r1(tmp_path):
    assert run_cli("synth-rib", "--out", str(tmp_path)).returncode == 0
    plan_path = tmp_path / "plan.yaml"
    plan = yaml.safe_load(plan_path.read_text())
    plan["regions"] = [
        {"id": "r1", "label": "R1", "sheet": "sheet1", "box_px": [0, 0, 2008, 449],
         "material": "balsa-1-16", "qty": 4, "flags": ["qty from the parts list"]}
    ]
    plan_path.write_text(yaml.safe_dump(plan))
    truth = json.loads((tmp_path / "parts" / "r1.json").read_text())
    return tmp_path, plan_path, truth


def trace(image, transform, plan_path):
    result = run_cli("trace", str(image), "--fit", "--transform", json.dumps(transform),
                     "--plan", str(plan_path))
    assert result.returncode == 0, result.stderr
    return result.stdout


def check_against_truth(tmp_path, plan_path, truth, part_file):
    part = json.loads(part_file.read_text())
    assert (part["id"], part["label"], part["qty"], part["material"]) == ("r1", "R1", 4,
                                                                         "balsa-1-16")
    assert part["status"] == "traced"
    assert part["provenance"]["sheet"] == "sheet1"
    assert part["provenance"]["crop_px"] == [0, 0, 2008, 449]
    assert any("origin" in f for f in part["flags"])
    assert part["flags"][0] == "qty from the parts list"  # the region's own flags come first
    # R1's frame is its bounding box's lower-left corner (flat bottom, LE at x 0), so the
    # default origin reproduces the truth without registering.
    result = run_cli("compare", "--plan", str(plan_path), "--truth",
                     str(tmp_path / "parts" / "r1.json"), "--traced", str(part_file))
    assert result.returncode == 0, result.stderr
    cmp = json.loads(result.stdout)
    assert cmp["contour"]["mean_mm"] <= 0.1
    assert len(cmp["notches"]["pairs"]) == 2
    assert cmp["notches"]["missing"] == [] and cmp["notches"]["extra"] == []
    assert all(abs(n["centre_mm"]) <= 0.15 for n in cmp["notches"]["pairs"])
    # The recorded transform takes sheet px to the part's mm like the truth's does.
    for px in ([100, 100], [1500, 300], [2000, 50]):
        assert apply(part["provenance"]["transform"], px) == pytest.approx(
            apply(truth["provenance"]["transform"], px), abs=0.1
        )


def test_make_part_from_a_whole_sheet_trace_puts_the_origin_at_the_box_corner(r1):
    tmp_path, plan_path, truth = r1
    t = truth["provenance"]["transform"]
    shifted = [[t[0][0], t[0][1], t[0][2] + 7.0], [t[1][0], t[1][1], t[1][2] - 3.0]]
    traced = tmp_path / "trace.json"
    traced.write_text(trace(tmp_path / "sheets" / "sheet1.png", shifted, plan_path))
    assert "transform" in json.loads(traced.read_text())
    out = tmp_path / "traced-parts"
    result = run_cli("make-part", str(traced), "--plan", str(plan_path), "--region", "r1",
                     "--out", str(out))
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["file"] == str(out / "r1.json")
    check_against_truth(tmp_path, plan_path, truth, out / "r1.json")


def test_make_part_from_a_crop_records_the_transform_from_sheet_px(r1):
    tmp_path, plan_path, truth = r1
    mm = truth["provenance"]["transform"][0][0]
    crop = run_cli("crop", str(tmp_path / "sheets" / "sheet1.png"), "--box", "0,0,2008,449",
                   "--mm-per-px", f"{mm},{mm}", "--out", str(tmp_path / "crop.png"))
    assert crop.returncode == 0, crop.stderr
    crop_json = tmp_path / "crop.json"
    crop_json.write_text(crop.stdout)
    (r, _, x0), (_, _, y0) = json.loads(crop.stdout)["crop_px_to_paper_mm"]
    traced = tmp_path / "trace.json"
    traced.write_text(trace(tmp_path / "crop.png", [[r, 0, x0], [0, -r, -y0]], plan_path))
    out = tmp_path / "traced-parts"
    result = run_cli("make-part", str(traced), "--plan", str(plan_path), "--region", "r1",
                     "--crop", str(crop_json), "--out", str(out))
    assert result.returncode == 0, result.stderr
    check_against_truth(tmp_path, plan_path, truth, out / "r1.json")


def test_make_part_refuses_an_unknown_region(r1):
    tmp_path, plan_path, truth = r1
    traced = tmp_path / "trace.json"
    traced.write_text(trace(tmp_path / "sheets" / "sheet1.png",
                            truth["provenance"]["transform"], plan_path))
    result = run_cli("make-part", str(traced), "--plan", str(plan_path), "--region", "w9",
                     "--out", str(tmp_path / "x"))
    assert result.returncode != 0
    assert json.loads(result.stdout)["error"]["code"] == "unknown_region"


def test_unmatched_notch_renders_at_its_measured_width():
    """part-model.md: a traced notch matching no material has `mates: null` and
    `measured_width_mm`; rendering and compare use that width as drawn (no fit)."""
    from balsa_vectorize.part import notch_width

    plan = {"materials": [], "fit": {"default": {"fit_mm": 0.3, "kerf_mm": 0.0}}}
    notch = {"type": "notch", "mates": None, "measured_width_mm": 5.715}
    assert notch_width(notch, plan) == 5.715
