import json
import math
import subprocess
import sys

import pytest

from balsa_vectorize import __version__


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "balsa_vectorize", *args],
        capture_output=True,
        check=False,
        text=True,
    )


def test_version_is_json_with_package_version():
    result = run_cli("--version")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"version": __version__}


def test_unknown_command_fails_with_json_error():
    result = run_cli("no-such-command")
    assert result.returncode != 0
    err = json.loads(result.stdout)
    assert err["error"]["code"] == "unknown_command"


def test_synth_rib_writes_plan_and_reports_paths_as_json(tmp_path):
    result = run_cli("synth-rib", "--out", str(tmp_path), "--dpi", "150")
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["dpi"] == 150
    for key in ("plan", "sheet"):
        assert (tmp_path / out[key]).is_file()
    assert [(tmp_path / p).is_file() for p in out["parts"]] == [True]


def test_compare_scores_a_part_against_itself_as_exact(tmp_path):
    assert run_cli("synth-rib", "--out", str(tmp_path)).returncode == 0
    part = str(tmp_path / "parts" / "r1.json")
    result = run_cli(
        "compare", "--plan", str(tmp_path / "plan.yaml"), "--truth", part, "--traced", part
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["contour"]["max_mm"] < 1e-9
    assert len(out["notches"]["pairs"]) == 2
    assert out["notches"]["missing"] == [] and out["notches"]["extra"] == []
    assert out["holes"] == {"pairs": [], "missing": [], "extra": []}  # R1 has no holes


def test_synth_rib_old_print_preset_records_truth(tmp_path):
    result = run_cli("synth-rib", "--out", str(tmp_path), "--preset", "old-print", "--seed", "5")
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["truth"] == "truth.yaml"
    truth = (tmp_path / "truth.yaml").read_text()
    assert "seed: 5" in truth and "old" not in truth  # parameters, not the preset name


def test_synth_sheet_writes_both_parts(tmp_path):
    result = run_cli("synth-sheet", "--out", str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert sorted(json.loads(result.stdout)["parts"]) == ["parts/f1.json", "parts/r1.json"]


def test_trace_outputs_one_outline_per_part(tmp_path):
    assert run_cli("synth-sheet", "--out", str(tmp_path)).returncode == 0
    result = run_cli("trace", str(tmp_path / "sheets" / "sheet1.png"))
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["dpi"] == 300  # read from the PNG
    assert len(out["outlines"]) == 2
    assert all(len(o["outline_px"]) > 100 for o in out["outlines"])


def test_trace_fit_gives_part_model_outlines_in_mm(tmp_path):
    assert run_cli("synth-rib", "--out", str(tmp_path)).returncode == 0
    part = json.loads((tmp_path / "parts" / "r1.json").read_text())
    transform = json.dumps(part["provenance"]["transform"])
    result = run_cli(
        "trace", str(tmp_path / "sheets" / "sheet1.png"), "--fit", "--transform", transform
    )
    assert result.returncode == 0, result.stderr
    (o,) = json.loads(result.stdout)["outlines"]
    xs = [s["to"][0] for s in o["outline"]["segments"]]
    assert min(xs) < 1.0 and 149.0 < max(xs) < 151.0  # R1: chord 150 mm from the LE


def test_trace_fit_with_plan_finds_notches(tmp_path):
    assert run_cli("synth-rib", "--out", str(tmp_path)).returncode == 0
    part = json.loads((tmp_path / "parts" / "r1.json").read_text())
    result = run_cli(
        "trace",
        str(tmp_path / "sheets" / "sheet1.png"),
        "--fit",
        "--transform",
        json.dumps(part["provenance"]["transform"]),
        "--plan",
        str(tmp_path / "plan.yaml"),
    )
    assert result.returncode == 0, result.stderr
    (o,) = json.loads(result.stdout)["outlines"]
    assert [n["mates"] for n in o["notches"]] == ["spruce-1-8-sq", "spruce-1-8-sq"]
    assert o["flags"] == []


def test_trace_fit_gives_holes_in_mm(tmp_path):
    assert run_cli("synth-sheet", "--out", str(tmp_path)).returncode == 0
    f1 = json.loads((tmp_path / "parts" / "f1.json").read_text())
    result = run_cli(
        "trace",
        str(tmp_path / "sheets" / "sheet1.png"),
        "--fit",
        "--transform",
        json.dumps(f1["provenance"]["transform"]),
    )
    assert result.returncode == 0, result.stderr
    holes = [h for o in json.loads(result.stdout)["outlines"] for h in o["holes"]]
    (h,) = holes  # F1's lightening hole; R1 has none
    assert h["centre"] == pytest.approx([0.0, 22.0], abs=0.05)
    assert h["diameter_mm"] == pytest.approx(20.0, abs=0.05)


def test_compare_register_aligns_a_moved_part(tmp_path):
    from balsa_vectorize.part import transform_part

    assert run_cli("synth-rib", "--out", str(tmp_path)).returncode == 0
    truth = tmp_path / "parts" / "r1.json"
    a = math.radians(30)
    moved = transform_part(
        json.loads(truth.read_text()),
        [[math.cos(a), -math.sin(a), 250.0], [math.sin(a), math.cos(a), -40.0]],
    )
    traced = tmp_path / "moved.json"
    traced.write_text(json.dumps(moved))
    args = ["compare", "--plan", str(tmp_path / "plan.yaml"), "--truth", str(truth)]
    plain = json.loads(run_cli(*args, "--traced", str(traced)).stdout)
    assert plain["contour"]["max_mm"] > 100
    result = run_cli(*args, "--traced", str(traced), "--register")
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["register"]["mirror"] is False
    assert out["contour"]["max_mm"] < 0.01
    assert out["notches"]["missing"] == [] and out["notches"]["extra"] == []
    assert all(p["centre_mm"] < 0.01 for p in out["notches"]["pairs"])


def test_trace_cells_with_border_closes_printwood_parts(tmp_path):
    out = json.loads(run_cli("synth-printwood", "--out", str(tmp_path)).stdout)
    assert sorted(out["parts"]) == ["parts/f1.json", "parts/r1.json"]
    f1 = json.loads((tmp_path / "parts" / "f1.json").read_text())
    result = run_cli(
        "trace",
        str(tmp_path / out["sheet"]),
        "--border",
        "--fit",
        "--transform",
        json.dumps(f1["provenance"]["transform"]),
    )
    assert result.returncode == 0, result.stderr
    cells = json.loads(result.stdout)["outlines"]
    on_border = [c for c in cells if any("sheet border" in f for f in c["flags"])]
    assert len(on_border) == 2  # F1 and the scrap around the parts
    # F1's flat bottom (y = 0) is one fitted line along the sheet edge.
    f1_cell = min(on_border, key=lambda c: len(c["outline"]["segments"]))
    ys = [s["to"][1] for s in f1_cell["outline"]["segments"]]
    assert min(ys) == pytest.approx(0.0, abs=0.05)


def test_trace_notch_signs_turns_drawn_boxes_into_notches(tmp_path):
    import dataclasses

    from balsa_vectorize.degrade import Degrade
    from balsa_vectorize.synth import STRINGER_MATERIAL, write_former_plan

    d = dataclasses.replace(Degrade.preset("clean"), notch_signs=True)
    out = write_former_plan(tmp_path, degrade=d)
    part = json.loads(out["parts"][0].read_text())
    args = ["trace", str(out["sheet"]), "--fit", "--transform",
            json.dumps(part["provenance"]["transform"]), "--plan", str(out["plan"])]
    (plain,) = json.loads(run_cli(*args).stdout)["outlines"]
    assert plain["notches"] == []
    result = run_cli(*args, "--notch-signs")
    assert result.returncode == 0, result.stderr
    (o,) = json.loads(result.stdout)["outlines"]
    assert [n["mates"] for n in o["notches"]] == [STRINGER_MATERIAL] * 3
    assert o["flags"] == []


def test_trace_fit_reports_its_tolerance_and_takes_a_fixed_one(tmp_path):
    assert run_cli("synth-rib", "--out", str(tmp_path)).returncode == 0
    part = json.loads((tmp_path / "parts" / "r1.json").read_text())
    args = ["trace", str(tmp_path / "sheets" / "sheet1.png"), "--fit", "--transform",
            json.dumps(part["provenance"]["transform"])]
    (auto,) = json.loads(run_cli(*args).stdout)["outlines"]
    assert auto["fit_tol_mm"] == pytest.approx(0.05)  # clean lines: the default
    result = run_cli(*args, "--tol", "0.1")
    assert result.returncode == 0, result.stderr
    (fixed,) = json.loads(result.stdout)["outlines"]
    assert fixed["fit_tol_mm"] == pytest.approx(0.1)


def test_trace_rejects_a_bad_tolerance(tmp_path):
    result = run_cli("trace", str(tmp_path / "x.png"), "--fit", "--tol", "-1")
    assert result.returncode == 2
    assert json.loads(result.stdout)["error"]["code"] == "bad_arguments"


def test_trace_fit_flags_gaps_where_the_outline_turns(tmp_path):
    from balsa_vectorize.degrade import Degrade
    from balsa_vectorize.synth import write_former_plan

    out = write_former_plan(tmp_path, degrade=Degrade.preset("old-print"), seed=3)
    part = json.loads(out["parts"][0].read_text())
    result = run_cli("trace", str(out["sheet"]), "--fit", "--transform",
                     json.dumps(part["provenance"]["transform"]))
    assert result.returncode == 0, result.stderr
    (o,) = json.loads(result.stdout)["outlines"]
    assert any(f.startswith("gap at ") for f in o["flags"]), o["flags"]


@pytest.mark.parametrize("extra", [["--extend-mm", "5"], ["--cells", "--extend-mm", "-1"]])
def test_trace_refuses_extend_mm_where_it_would_do_nothing(tmp_path, extra):
    assert run_cli("synth-sheet", "--out", str(tmp_path)).returncode == 0
    result = run_cli("trace", str(tmp_path / "sheets" / "sheet1.png"), *extra)
    assert result.returncode == 2
    assert json.loads(result.stdout)["error"]["code"] == "bad_extend"


def test_assemble_checks_a_synthetic_wing_written_to_disk(tmp_path):
    result = run_cli("synth-wing", "--out", str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "assembly.yaml").is_file()
    result = run_cli("assemble", str(tmp_path))
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["summary"] == {"error": 0, "warn": 0, "info": 0}
    assert len(out["seats"]) == 24  # 12 ribs (6 a side), 2 notches each
    assert len(out["bodies"]) == 16  # 12 ribs and 4 spars
