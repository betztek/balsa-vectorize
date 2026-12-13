"""Fit coupon: a strip with one notch per fit offset, for a test cut that finds the fit
allowance (kerf included) by trying a spar in each notch. Expected widths come from the
inputs: spar size + offset."""

import json
import subprocess
import sys

import ezdxf
import pytest

from balsa_vectorize.coupon import fit_coupon
from balsa_vectorize.dxf_export import export_dxf
from balsa_vectorize.dxf_import import import_dxf
from balsa_vectorize.part import notch_geometry, notch_width, notches

OFFSETS = (-0.2, -0.1, 0.0, 0.1, 0.2)


def test_notch_widths_are_spar_plus_each_offset_left_to_right():
    plan, part = fit_coupon(spar_mm=3.175, offsets=OFFSETS)
    ns = notches(part)
    xs = [g["centre"][0] for g in notch_geometry(part, plan)]
    assert xs == sorted(xs)
    assert [notch_width(n, plan) for n in ns] == pytest.approx([3.175 + o for o in OFFSETS])
    assert all(n["depth_mm"] == pytest.approx(3.175) for n in ns)


def test_coupon_exports_as_one_part_with_a_marker_hole(tmp_path):
    plan, part = fit_coupon(spar_mm=3.175, offsets=OFFSETS)
    export_dxf([part], plan, tmp_path / "c.dxf")
    (back,) = import_dxf(tmp_path / "c.dxf")["parts"]
    holes = [f for f in back["features"] if f["type"] == "hole"]
    assert len(holes) == 1
    # The hole marks the left end, where the tightest notch is.
    assert holes[0]["centre"][0] < min(g["centre"][0] for g in notch_geometry(part, plan))


def test_cli_writes_plan_part_and_both_dxf_forms(tmp_path):
    out = tmp_path / "coupon"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "balsa_vectorize",
            "fit-coupon",
            "--out",
            str(out),
            "--spar-mm",
            "3.175",
            "--offsets=-0.2,-0.1,0,0.1,0.2",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["notch_widths_mm"] == pytest.approx([3.175 + o for o in OFFSETS])
    for name in ("plan.yaml", "parts/coupon.json", "out/coupon.dxf", "out/coupon-lines.dxf"):
        assert (out / name).exists(), name
    assert ezdxf.readfile(out / "out" / "coupon-lines.dxf").header["$INSUNITS"] == 4
