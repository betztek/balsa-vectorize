"""Laser DXF export (`bv export-dxf`). Expected values come from the parts' own stated
geometry (synthetic rib R1, hand-sized rectangles), never from the exporter's output."""

import copy
import json
import math

import ezdxf
import pytest

from balsa_vectorize.dxf_export import DxfExportError, export_dxf
from balsa_vectorize.dxf_import import import_dxf
from balsa_vectorize.geometry import cubic_point, flatten
from balsa_vectorize.metrics import contour_error
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import materials, rib_r1

SPAR = 3.175  # spruce-1-8-sq thickness, synth.materials()


def _plan(fit_mm=0.0, kerf_mm=0.0):
    return {"materials": materials(), "fit": {"default": {"fit_mm": fit_mm, "kerf_mm": kerf_mm}}}


def _rect(w=100.0, h=20.0, features=(), status="generated", pid="b1"):
    corners = [(w, 0.0), (w, h), (0.0, h), (0.0, 0.0)]
    return {
        "id": pid,
        "label": pid.upper(),
        "qty": 1,
        "mirror": False,
        "material": "balsa-1-16",
        "outline": {
            "start": [0.0, 0.0],
            "segments": [{"type": "line", "to": list(c)} for c in corners],
        },
        "features": list(features),
        "status": status,
        "flags": [],
    }


def _bottom_notch(pos=30.0, depth=5.0):
    return {
        "type": "notch",
        "mates": "spruce-1-8-sq",
        "edge": 0,
        "position_mm": pos,
        "depth_mm": depth,
    }


def _cut_entities(path):
    doc = ezdxf.readfile(path)
    return doc, [e for e in doc.modelspace() if e.dxf.layer == "CUT"]


def test_file_states_mm_and_cut_layer(tmp_path):
    out = tmp_path / "b.dxf"
    export_dxf([_rect()], _plan(), out)
    doc, cut = _cut_entities(out)
    assert doc.header["$INSUNITS"] == 4  # millimetres
    assert doc.header["$MEASUREMENT"] == 1  # metric
    assert len(cut) == 1 and cut[0].dxftype() == "LWPOLYLINE" and cut[0].closed


def test_notch_width_is_spar_plus_fit(tmp_path):
    # Notch centred 30 mm along the bottom edge, 5 mm deep, mating a 3.175 mm spar with a
    # 0.1 mm fit: walls at 30 -/+ 1.6375.
    out = tmp_path / "b.dxf"
    export_dxf([_rect(features=[_bottom_notch()])], _plan(fit_mm=0.1), out)
    _, cut = _cut_entities(out)
    pts = [tuple(round(c, 6) for c in p[:2]) for p in cut[0].get_points("xy")]
    half = (SPAR + 0.1) / 2
    for corner in [(30 - half, 0), (30 - half, 5), (30 + half, 5), (30 + half, 0)]:
        assert tuple(round(c, 6) for c in corner) in pts


def test_rib_round_trips_within_flattening_tolerance(tmp_path):
    # R1 has lines, cubics, an arc and two notches. Read back with the importer, it must
    # match the part model's own notched outline within the cubic tolerance.
    out = tmp_path / "r1.dxf"
    report = export_dxf([rib_r1()], _plan(), out, tol_mm=0.01)
    back = import_dxf(out)["parts"]
    assert len(back) == 1
    got = flatten(back[0]["outline"]["start"], back[0]["outline"]["segments"])
    err = contour_error(got, outline_polyline(rib_r1(), _plan()))
    assert err["max_mm"] <= 0.01 + 1e-6
    assert report["parts"][0]["size_mm"] == pytest.approx([150.0, 18.0])


def test_arc_written_as_exact_bulge(tmp_path):
    # Half disc, radius 10, over a 20 mm chord on the x axis: the importer must get back
    # one arc of radius 10, not chords.
    part = _rect()
    part["outline"]["segments"] = [
        {"type": "line", "to": [20.0, 0.0]},
        {"type": "arc", "to": [0.0, 0.0], "radius": 10.0, "ccw": True, "large": False},
    ]
    out = tmp_path / "a.dxf"
    export_dxf([part], _plan(), out)
    segs = import_dxf(out)["parts"][0]["outline"]["segments"]
    arcs = [s for s in segs if s["type"] == "arc"]
    assert len(arcs) == 1 and arcs[0]["radius"] == pytest.approx(10.0)


def test_lines_mode_writes_lines_and_arcs_only(tmp_path):
    out = tmp_path / "r1.dxf"
    export_dxf([rib_r1()], _plan(), out, entities="lines")
    _, cut = _cut_entities(out)
    assert {e.dxftype() for e in cut} == {"LINE", "ARC"}
    back = import_dxf(out)["parts"]
    assert len(back) == 1


def test_cubic_chords_stay_within_tolerance(tmp_path):
    out = tmp_path / "r1.dxf"
    export_dxf([rib_r1()], _plan(), out, tol_mm=0.05)
    _, cut = _cut_entities(out)
    poly = [p[:2] for p in cut[0].get_points("xy")]
    # Exact points on R1's first cubic (from (150, 2), synth.rib_r1).
    p0, c1, c2, p3 = (150.0, 2.0), (110.0, 8.0), (80.0, 18.0), (60.0, 18.0)
    for i in range(1, 50):
        q = cubic_point(p0, c1, c2, p3, i / 50)
        d = min(_seg_dist(q, poly[k], poly[(k + 1) % len(poly)]) for k in range(len(poly)))
        assert d <= 0.05 + 1e-9


def _seg_dist(q, a, b):
    ax, ay = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((q[0] - a[0]) * ax + (q[1] - a[1]) * ay) / (ax * ax + ay * ay)))
    return math.hypot(q[0] - a[0] - t * ax, q[1] - a[1] - t * ay)


def test_circular_hole_is_a_circle(tmp_path):
    hole = {"type": "hole", "centre": [50.0, 10.0], "diameter_mm": 6.0, "purpose": None}
    out = tmp_path / "h.dxf"
    export_dxf([_rect(features=[hole])], _plan(), out)
    _, cut = _cut_entities(out)
    (circle,) = [e for e in cut if e.dxftype() == "CIRCLE"]
    assert tuple(circle.dxf.center)[:2] == pytest.approx((50.0, 10.0))
    assert circle.dxf.radius == pytest.approx(3.0)


def test_parts_laid_out_in_a_row_without_overlap(tmp_path):
    out = tmp_path / "two.dxf"
    report = export_dxf([_rect(pid="b1"), _rect(w=40.0, pid="b2")], _plan(), out, gap_mm=5.0)
    assert [p["at_mm"] for p in report["parts"]] == [[0.0, 0.0], [105.0, 0.0]]
    assert len(import_dxf(out)["parts"]) == 2


def test_unapproved_traced_part_needs_draft(tmp_path):
    part = _rect(status="traced")
    with pytest.raises(DxfExportError) as exc:
        export_dxf([part], _plan(), tmp_path / "t.dxf")
    assert exc.value.code == "not_approved"
    report = export_dxf([part], _plan(), tmp_path / "t.dxf", draft=True)
    assert report["draft"] is True and "b1" in report["warnings"][0]


def test_kerf_offset_is_refused_until_implemented(tmp_path):
    with pytest.raises(DxfExportError) as exc:
        export_dxf([_rect()], _plan(kerf_mm=0.15), tmp_path / "k.dxf")
    assert exc.value.code == "kerf_unsupported"


def test_cli_writes_file_and_report(tmp_path):
    import subprocess
    import sys

    plan_dir = tmp_path / "plan"
    (plan_dir / "parts").mkdir(parents=True)
    import yaml

    (plan_dir / "plan.yaml").write_text(yaml.safe_dump(_plan(fit_mm=0.1)))
    part = copy.deepcopy(rib_r1())
    (plan_dir / "parts" / "r1.json").write_text(json.dumps(part))
    out = tmp_path / "r1.dxf"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "balsa_vectorize",
            "export-dxf",
            str(plan_dir / "parts" / "r1.json"),
            "--plan",
            str(plan_dir / "plan.yaml"),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert out.exists()
    (r1,) = report["parts"]
    assert r1["notch_widths_mm"] == pytest.approx([SPAR + 0.1, SPAR + 0.1])


@pytest.mark.parametrize("mode", ["polyline", "lines"])
def test_clockwise_arc_scoops_into_the_part(tmp_path, mode):
    # 20 mm square whose top edge is a clockwise half circle, radius 10, dipping to y 10:
    # area 20 * 20 - pi * 10^2 / 2.
    part = _rect(w=20.0, h=20.0)
    part["outline"]["segments"][2] = {
        "type": "arc",
        "to": [0.0, 20.0],
        "radius": 10.0,
        "ccw": False,
        "large": False,
    }
    out = tmp_path / "s.dxf"
    export_dxf([part], _plan(), out, entities=mode)
    back = import_dxf(out)["parts"][0]["outline"]
    pts = flatten(back["start"], back["segments"])
    area = 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
    assert area == pytest.approx(400 - 50 * math.pi, abs=0.05)
