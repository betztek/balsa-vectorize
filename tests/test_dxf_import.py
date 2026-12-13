"""DXF import: synthetic DXF files with geometry worked out by hand.

Each test draws a small DXF with ezdxf, imports it and checks the part model against the
geometry the test drew. Expected values come from that geometry (areas of rectangles,
circles and half discs; unit factors from the DXF $INSUNITS table: 1 = inch = 25.4 mm,
4 = mm), never from the importer's own output.
"""

import math

import ezdxf
import pytest

from balsa_vectorize.dxf_import import DxfImportError, import_dxf
from balsa_vectorize.geometry import TOL_MM, bbox, flatten


def _doc(insunits=4):
    doc = ezdxf.new()
    doc.header["$INSUNITS"] = insunits
    return doc


def _save(doc, tmp_path, name="t.dxf"):
    path = tmp_path / name
    doc.saveas(path)
    return path


def _area(points):
    """Shoelace area; positive when counterclockwise."""
    n = len(points)
    return (
        sum(
            points[i][0] * points[(i + 1) % n][1] - points[(i + 1) % n][0] * points[i][1]
            for i in range(n)
        )
        / 2
    )


def _outline_points(outline):
    return flatten(outline["start"], outline["segments"])


def _rect_lines(msp, x0, y0, x1, y1):
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for i in range(4):
        msp.add_line(corners[i], corners[(i + 1) % 4])


def test_rectangle_of_lines_becomes_one_ccw_part_at_origin(tmp_path):
    doc = _doc()
    _rect_lines(doc.modelspace(), 10, 20, 110, 70)  # 100 x 50 mm
    result = import_dxf(_save(doc, tmp_path))
    assert len(result["parts"]) == 1
    part = result["parts"][0]
    pts = _outline_points(part["outline"])
    assert bbox(pts) == pytest.approx((0, 0, 100, 50))
    assert _area(pts) == pytest.approx(5000)  # positive: counterclockwise
    assert [s["type"] for s in part["outline"]["segments"]] == ["line"] * 4
    assert part["status"] == "reference"
    # provenance maps DXF units to part mm: x = 1*u - 10, y = 1*v - 20
    t = part["provenance"]["transform"]
    assert t[0] + t[1] == pytest.approx([1, 0, -10, 0, 1, -20])


def test_inch_file_is_scaled_to_mm(tmp_path):
    doc = _doc(insunits=1)
    _rect_lines(doc.modelspace(), 0, 0, 4, 2)
    result = import_dxf(_save(doc, tmp_path))
    pts = _outline_points(result["parts"][0]["outline"])
    assert bbox(pts) == pytest.approx((0, 0, 101.6, 50.8))
    assert result["units"] == {"name": "in", "mm_per_unit": 25.4, "from": "file"}


def test_unitless_file_needs_units_from_the_caller(tmp_path):
    doc = _doc(insunits=0)
    _rect_lines(doc.modelspace(), 0, 0, 4, 2)
    path = _save(doc, tmp_path)
    with pytest.raises(DxfImportError) as err:
        import_dxf(path)
    assert err.value.code == "units_unknown"
    result = import_dxf(path, units="in")
    assert result["units"] == {"name": "in", "mm_per_unit": 25.4, "from": "caller"}
    pts = _outline_points(result["parts"][0]["outline"])
    assert bbox(pts) == pytest.approx((0, 0, 101.6, 50.8))


def test_caller_units_that_contradict_the_file_are_an_error(tmp_path):
    doc = _doc(insunits=4)
    _rect_lines(doc.modelspace(), 0, 0, 4, 2)
    with pytest.raises(DxfImportError) as err:
        import_dxf(_save(doc, tmp_path), units="in")
    assert err.value.code == "units_conflict"


def test_bulged_lwpolyline_keeps_its_arcs(tmp_path):
    # Stadium: 40 x 20 straight part, semicircle ends of radius 10 (bulge 1 = 180 deg CCW).
    doc = _doc()
    doc.modelspace().add_lwpolyline(
        [(0, 0, 0, 0, 0), (40, 0, 0, 0, 1), (40, 20, 0, 0, 0), (0, 20, 0, 0, 1)],
        format="xyseb",
        close=True,
    )
    part = import_dxf(_save(doc, tmp_path))["parts"][0]
    segs = part["outline"]["segments"]
    assert sorted(s["type"] for s in segs) == ["arc", "arc", "line", "line"]
    assert all(s["radius"] == pytest.approx(10) for s in segs if s["type"] == "arc")
    pts = _outline_points(part["outline"])
    # arcs reach 10 mm past x = 0 and 40; abs: flatten samples arcs every 0.05 mm
    assert bbox(pts) == pytest.approx((0, 0, 60, 20), abs=1e-3)
    assert _area(pts) == pytest.approx(40 * 20 + math.pi * 100, rel=1e-4)


def test_clockwise_loop_is_reversed_to_ccw(tmp_path):
    doc = _doc()
    doc.modelspace().add_lwpolyline([(0, 0), (0, 30), (30, 30), (30, 0)], close=True)  # CW
    pts = _outline_points(import_dxf(_save(doc, tmp_path))["parts"][0]["outline"])
    assert _area(pts) == pytest.approx(900)


def test_lines_and_arc_in_any_order_and_direction_chain_into_one_loop(tmp_path):
    # D shape: bottom (0,0)-(20,0), right half circle centre (20,10) r 10, top, left side.
    doc = _doc()
    msp = doc.modelspace()
    msp.add_line((0, 20), (20, 20))  # drawn right to left of the loop's travel
    msp.add_arc((20, 10), 10, -90, 90)
    msp.add_line((0, 0), (0, 20))
    msp.add_line((20, 0), (0, 0))
    part = import_dxf(_save(doc, tmp_path))["parts"][0]
    pts = _outline_points(part["outline"])
    assert bbox(pts) == pytest.approx((0, 0, 30, 20))
    assert _area(pts) == pytest.approx(400 + 50 * math.pi, rel=1e-4)


def test_mirrored_arc_from_negative_extrusion(tmp_path):
    # OCS with extrusion (0,0,-1) maps (x, y) to WCS (-x, y). An arc about OCS (10, 0),
    # r 10, from 0 to 180 deg, runs WCS (-20, 0) -> (-10, 10) -> (0, 0): a half disc
    # above the line from (-20, 0) to (0, 0).
    doc = _doc()
    msp = doc.modelspace()
    msp.add_arc((10, 0), 10, 0, 180, dxfattribs={"extrusion": (0, 0, -1)})
    msp.add_line((-20, 0), (0, 0))
    part = import_dxf(_save(doc, tmp_path))["parts"][0]
    pts = _outline_points(part["outline"])
    assert bbox(pts) == pytest.approx((0, 0, 20, 10))
    # Chords inside the arc lose at most (2/3) * arc length * TOL_MM of area.
    assert _area(pts) == pytest.approx(50 * math.pi, abs=10 * math.pi * TOL_MM)


def test_circle_inside_a_part_is_a_hole(tmp_path):
    doc = _doc()
    msp = doc.modelspace()
    _rect_lines(msp, 0, 0, 60, 40)
    msp.add_circle((20, 15), 4)
    part = import_dxf(_save(doc, tmp_path))["parts"][0]
    assert len(part["features"]) == 1
    hole = part["features"][0]
    assert hole["type"] == "hole"
    assert hole["centre"] == pytest.approx([20, 15])
    assert hole["diameter_mm"] == pytest.approx(8)


def test_non_circular_inner_loop_is_a_hole_with_an_outline(tmp_path):
    doc = _doc()
    msp = doc.modelspace()
    _rect_lines(msp, 0, 0, 60, 40)
    _rect_lines(msp, 10, 10, 20, 30)  # 10 x 20 lightening hole
    part = import_dxf(_save(doc, tmp_path))["parts"][0]
    hole = part["features"][0]
    assert hole["type"] == "hole"
    pts = _outline_points(hole["outline"])
    assert bbox(pts) == pytest.approx((10, 10, 20, 30))
    assert abs(_area(pts)) == pytest.approx(200)


def test_part_inside_a_hole_is_a_separate_part(tmp_path):
    # Frame with a big opening, and a small part lying in the opening (common on parts sheets).
    doc = _doc()
    msp = doc.modelspace()
    _rect_lines(msp, 0, 0, 100, 100)
    _rect_lines(msp, 10, 10, 90, 90)
    _rect_lines(msp, 40, 40, 50, 60)
    result = import_dxf(_save(doc, tmp_path))
    areas = sorted(abs(_area(_outline_points(p["outline"]))) for p in result["parts"])
    assert areas == pytest.approx([200, 10000])


def test_small_gap_closes_large_gap_stays_open(tmp_path):
    doc = _doc()
    msp = doc.modelspace()
    # Triangle with a 0.02 mm gap at one corner: closes at the default tolerance.
    msp.add_line((0, 0), (30, 0))
    msp.add_line((30, 0), (0, 30))
    msp.add_line((0, 30), (0, 0.02))
    # Square with a 1 mm gap: stays open, reported, never forced shut.
    msp.add_line((100, 0), (130, 0))
    msp.add_line((130, 0), (130, 30))
    msp.add_line((130, 30), (100, 30))
    msp.add_line((100, 30), (100, 1))
    result = import_dxf(_save(doc, tmp_path))
    assert len(result["parts"]) == 1
    assert abs(_area(_outline_points(result["parts"][0]["outline"]))) == pytest.approx(
        450, rel=1e-3
    )
    assert result["max_gap_closed_mm"] == pytest.approx(0.02)
    assert len(result["open_paths"]) == 1
    assert result["open_paths"][0]["gap_mm"] == pytest.approx(1)


def test_text_inside_a_part_becomes_its_label(tmp_path):
    doc = _doc()
    msp = doc.modelspace()
    _rect_lines(msp, 0, 0, 50, 20)
    msp.add_text("W3", dxfattribs={"height": 3}).set_placement((10, 8))
    _rect_lines(msp, 0, 40, 50, 60)
    result = import_dxf(_save(doc, tmp_path))
    labels = sorted((p["label"] or "") for p in result["parts"])
    assert labels == ["", "W3"]


def test_parts_are_numbered_top_to_bottom_then_left_to_right(tmp_path):
    doc = _doc()
    msp = doc.modelspace()
    _rect_lines(msp, 50, 0, 60, 10)  # bottom right
    _rect_lines(msp, 0, 0, 10, 10)  # bottom left
    _rect_lines(msp, 20, 50, 30, 60)  # top
    result = import_dxf(_save(doc, tmp_path), prefix="f")
    ids = [p["id"] for p in result["parts"]]
    xs = [p["provenance"]["transform"][0][2] for p in result["parts"]]
    ys = [p["provenance"]["transform"][1][2] for p in result["parts"]]
    assert ids == ["f1", "f2", "f3"]
    assert xs == pytest.approx([-20, 0, -50])
    assert ys == pytest.approx([-50, 0, 0])


def test_cubic_spline_is_kept_as_a_cubic(tmp_path):
    # A degree-3 B-spline with 4 control points and clamped knots is one Bezier curve.
    doc = _doc()
    msp = doc.modelspace()
    ctrl = [(0, 0), (10, 20), (30, 20), (40, 0)]
    msp.add_open_spline(ctrl, degree=3)
    msp.add_line((40, 0), (0, 0))
    part = import_dxf(_save(doc, tmp_path))["parts"][0]
    cubics = [s for s in part["outline"]["segments"] if s["type"] == "cubic"]
    assert len(cubics) == 1
    got = sorted([tuple(cubics[0]["c1"]), tuple(cubics[0]["c2"])])
    assert [v for pt in got for v in pt] == pytest.approx([10, 20, 30, 20])
    # Area between the curve and its chord: x(t) = 30t + 30t^2 - 20t^3, y(t) = 60t - 60t^2,
    # integral of y(t) x'(t) dt over [0, 1] = 420 mm^2 (worked exactly with fractions).
    pts = _outline_points(part["outline"])
    assert _area(pts) == pytest.approx(420, rel=1e-3)


def test_block_insert_is_expanded_with_its_scale(tmp_path):
    doc = _doc()
    blk = doc.blocks.new("R")
    _rect_lines(blk, 0, 0, 10, 5)
    doc.modelspace().add_blockref("R", (100, 100), dxfattribs={"xscale": 2, "yscale": 2})
    pts = _outline_points(import_dxf(_save(doc, tmp_path))["parts"][0]["outline"])
    assert bbox(pts) == pytest.approx((0, 0, 20, 10))


def test_unsupported_entities_are_counted_not_dropped_silently(tmp_path):
    doc = _doc()
    msp = doc.modelspace()
    _rect_lines(msp, 0, 0, 10, 10)
    msp.add_point((5, 5))
    result = import_dxf(_save(doc, tmp_path))
    assert result["ignored"] == {"POINT": 1}


def _run_cli(*args):
    import subprocess
    import sys

    return subprocess.run(
        [sys.executable, "-m", "balsa_vectorize", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_writes_one_part_file_per_part_and_reports_json(tmp_path):
    import json

    doc = _doc(insunits=0)
    msp = doc.modelspace()
    _rect_lines(msp, 0, 0, 1, 1)
    _rect_lines(msp, 2, 0, 3, 2)
    path = _save(doc, tmp_path)
    out = tmp_path / "ref"
    result = _run_cli("import-dxf", str(path), "--out", str(out), "--units", "in", "--prefix", "r")
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["parts"] == ["r1", "r2"]
    assert report["units"]["mm_per_unit"] == 25.4
    part = json.loads((out / "r2.json").read_text())
    assert part["status"] == "reference"


def test_cli_without_units_for_a_unitless_file_is_a_json_error(tmp_path):
    import json

    doc = _doc(insunits=0)
    _rect_lines(doc.modelspace(), 0, 0, 1, 1)
    result = _run_cli("import-dxf", str(_save(doc, tmp_path)), "--out", str(tmp_path / "o"))
    assert result.returncode != 0
    assert json.loads(result.stdout)["error"]["code"] == "units_unknown"


def _sheet(tmp_path):
    # An 18 x 3 in parts sheet as kits print them: border, two parts, one with a hole.
    doc = _doc(insunits=1)
    msp = doc.modelspace()
    _rect_lines(msp, 0, 0, 18, 3)
    _rect_lines(msp, 1, 1, 3, 2)  # 2 x 1 in
    _rect_lines(msp, 5, 0.5, 9, 2.5)  # 4 x 2 in
    msp.add_circle((7, 1.5), 0.25)
    return _save(doc, tmp_path)


def test_sheet_border_flag_drops_the_border_and_keeps_parts_and_holes(tmp_path):
    result = import_dxf(_sheet(tmp_path), sheet_border=True)
    areas = sorted(abs(_area(_outline_points(p["outline"]))) for p in result["parts"])
    assert areas == pytest.approx([2 * 645.16, 8 * 645.16], rel=1e-6)  # 1 in^2 = 645.16 mm^2
    big = max(result["parts"], key=lambda p: abs(_area(_outline_points(p["outline"]))))
    assert [f["diameter_mm"] for f in big["features"]] == pytest.approx([12.7])
    assert len(result["sheet_borders_mm"]) == 1
    assert result["sheet_borders_mm"][0] == pytest.approx([457.2, 76.2])


def test_without_the_flag_a_border_round_everything_is_warned_about(tmp_path):
    result = import_dxf(_sheet(tmp_path))
    # Border = part, the two parts = its holes, the circle inside a hole = a part again.
    assert sorted(len(p["features"]) for p in result["parts"]) == [0, 2]
    assert any("sheet_border" in w for w in result["warnings"])


def test_sheet_border_flag_without_a_border_is_an_error(tmp_path):
    doc = _doc()
    _rect_lines(doc.modelspace(), 0, 0, 10, 10)
    _rect_lines(doc.modelspace(), 20, 0, 30, 10)
    with pytest.raises(DxfImportError) as err:
        import_dxf(_save(doc, tmp_path), sheet_border=True)
    assert err.value.code == "no_sheet_border"


def test_holding_tabs_are_bridged_along_the_edge(tmp_path):
    # Laser files leave uncut tabs: a 100 x 50 rectangle with a 1 mm gap in the bottom and
    # top edges. Bridged straight across, the outline is the full rectangle.
    doc = _doc()
    msp = doc.modelspace()
    msp.add_line((0, 0), (49.5, 0))
    msp.add_line((50.5, 0), (100, 0))
    msp.add_line((100, 0), (100, 50))
    msp.add_line((100, 50), (60.5, 50))
    msp.add_line((59.5, 50), (0, 50))
    msp.add_line((0, 50), (0, 0))
    path = _save(doc, tmp_path)
    assert import_dxf(path)["parts"] == []
    result = import_dxf(path, bridge_mm=2)
    assert len(result["parts"]) == 1
    assert _area(_outline_points(result["parts"][0]["outline"])) == pytest.approx(5000)
    assert result["tabs_bridged"] == 2
    assert result["max_tab_mm"] == pytest.approx(1)


def test_tab_bridging_needs_the_gap_to_continue_both_ends(tmp_path):
    # Two parallel strokes 1 mm apart: the gap runs across them, not along, so no bridge.
    doc = _doc()
    msp = doc.modelspace()
    msp.add_line((0, 0), (20, 0))
    msp.add_line((20, 1), (0, 1))
    result = import_dxf(_save(doc, tmp_path), bridge_mm=2)
    assert result["parts"] == []
    assert result["tabs_bridged"] == 0


def test_several_sheet_borders_are_all_dropped(tmp_path):
    # A laser file with two 36 x 3 in sheets side by side, one part on each.
    doc = _doc(insunits=1)
    msp = doc.modelspace()
    _rect_lines(msp, 0, 0, 36, 3)
    _rect_lines(msp, 0, 5, 36, 8)
    _rect_lines(msp, 1, 1, 2, 2)
    _rect_lines(msp, 1, 6, 3, 7)
    result = import_dxf(_save(doc, tmp_path), sheet_border=True)
    areas = sorted(abs(_area(_outline_points(p["outline"]))) for p in result["parts"])
    assert areas == pytest.approx([645.16, 2 * 645.16], rel=1e-6)
    assert len(result["sheet_borders_mm"]) == 2


def test_cli_writes_arcs_from_bulges_as_plain_json(tmp_path):
    import json

    doc = _doc()
    doc.modelspace().add_lwpolyline(
        [(0, 0, 0, 0, 0), (40, 0, 0, 0, 1), (40, 20, 0, 0, 0), (0, 20, 0, 0, 1)],
        format="xyseb",
        close=True,
    )
    result = _run_cli("import-dxf", str(_save(doc, tmp_path)), "--out", str(tmp_path / "o"))
    assert result.returncode == 0, result.stdout + result.stderr
    part = json.loads((tmp_path / "o" / "p1.json").read_text())
    arcs = [s for s in part["outline"]["segments"] if s["type"] == "arc"]
    assert all(isinstance(s["ccw"], bool) and isinstance(s["large"], bool) for s in arcs)
