"""bv trace-vector: a part drawn as vector paths on a PDF page -> trace output -> part file.

Synthetic page: rib R1 (notches cut) drawn as a flattened polyline, as CAD exports curves,
plus hatching inside it (open lines), a lightening-hole circle, and a neighbouring part
that pokes into the box."""

import json
import subprocess
import sys

import pymupdf
import pytest
import yaml

from balsa_vectorize.geometry import flatten
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import materials, rib_r1

PT = 72 / 25.4  # points per mm
ORIGIN = (30.0, 80.0)  # where R1's (0, 0) sits on the page, page mm (y down)
SCALE = 2.0  # the page draws the part at half size: part mm = 2 x page mm
PLAN = {"materials": materials(), "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}


def run_cli(*args):
    return subprocess.run([sys.executable, "-m", "balsa_vectorize", *args],
                          capture_output=True, check=False, text=True)


def page_pt(p):
    return pymupdf.Point((ORIGIN[0] + p[0] / SCALE) * PT, (ORIGIN[1] - p[1] / SCALE) * PT)


@pytest.fixture
def plan_dir(tmp_path):
    truth = rib_r1()
    truth["features"].append({"type": "hole", "centre": [100.0, 6.0], "diameter_mm": 5.0,
                              "purpose": None})
    doc = pymupdf.open()
    page = doc.new_page(width=300 * PT, height=200 * PT)
    shape = page.new_shape()
    pts = [page_pt(p) for p in outline_polyline(truth, PLAN)]
    shape.draw_polyline(pts + [pts[0]])
    shape.draw_circle(page_pt((100.0, 6.0)), 2.5 / SCALE * PT)
    for x in range(20, 140, 10):  # grain hatching, open strokes inside the rib
        shape.draw_line(page_pt((x, 3.0)), page_pt((x + 4, 8.0)))
    # A neighbour: a rectangle left of the rib reaching into the box.
    shape.draw_rect(pymupdf.Rect((ORIGIN[0] - 12) * PT, (ORIGIN[1] - 20) * PT,
                                 (ORIGIN[0] - 1) * PT, (ORIGIN[1] + 5) * PT))
    # A dot: CAD exports leave zero-size closed paths; they are not parts or holes.
    dot = page_pt((140.0, 12.0))
    shape.draw_rect(pymupdf.Rect(dot.x, dot.y, dot.x + 0.01, dot.y + 0.01))
    shape.finish(color=(0, 0, 0), width=0.25)
    shape.commit()
    pdf = tmp_path / "plan.pdf"
    doc.save(pdf)
    plan = {
        **PLAN,
        "sheets": [{"id": "p1", "file": "plan.pdf", "page": 1, "kind": "vector", "dpi": None}],
        "regions": [{"id": "r1", "label": "R1", "sheet": "p1",
                     "box_mm": [ORIGIN[0] - 3, ORIGIN[1] - 12, ORIGIN[0] + 78, ORIGIN[1] + 3],
                     "material": "balsa-1-16", "qty": 2}],
    }
    (tmp_path / "plan.yaml").write_text(yaml.safe_dump(plan))
    (tmp_path / "truth.json").write_text(json.dumps(truth))
    return tmp_path


def trace(plan_dir, *extra):
    box = yaml.safe_load((plan_dir / "plan.yaml").read_text())["regions"][0]["box_mm"]
    return run_cli("trace-vector", str(plan_dir / "plan.pdf"), "--page", "1",
                   "--box", ",".join(map(str, box)), "--scale", str(SCALE),
                   "--plan", str(plan_dir / "plan.yaml"), *extra)


def test_trace_vector_finds_the_closed_part_in_the_box(plan_dir):
    result = trace(plan_dir)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["transform"] == [[SCALE, 0.0, 0.0], [0.0, -SCALE, 0.0]]
    (o,) = out["outlines"]  # the neighbour leaves the box; hatching is open
    assert [n["mates"] for n in o["notches"]] == ["spruce-1-8-sq", "spruce-1-8-sq"]
    (h,) = o["holes"]
    assert h["diameter_mm"] == pytest.approx(5.0, abs=0.01)
    assert out["open_paths"] >= 12


def test_trace_vector_then_make_part_matches_the_truth(plan_dir):
    traced = plan_dir / "trace.json"
    traced.write_text(trace(plan_dir).stdout)
    result = run_cli("make-part", str(traced), "--plan", str(plan_dir / "plan.yaml"),
                     "--region", "r1", "--out", str(plan_dir / "parts"))
    assert result.returncode == 0, result.stderr
    part = json.loads((plan_dir / "parts" / "r1.json").read_text())
    (h,) = [f for f in part["features"] if f["type"] == "hole"]
    # The origin is the fitted outline's bounding box: within the fit tolerance (0.02 mm).
    assert h["centre"] == pytest.approx([100.0, 6.0], abs=0.03)
    cmp = json.loads(run_cli("compare", "--plan", str(plan_dir / "plan.yaml"), "--truth",
                             str(plan_dir / "truth.json"), "--traced",
                             str(plan_dir / "parts" / "r1.json")).stdout)
    # Fit tolerance 0.02 mm, plus the origin shift above.
    assert cmp["contour"]["mean_mm"] <= 0.03 and cmp["contour"]["max_mm"] <= 0.1
    assert len(cmp["notches"]["pairs"]) == 2
    assert all(p["centre_mm"] <= 0.03 for p in cmp["notches"]["pairs"])
    # provenance maps page mm to part mm
    t = part["provenance"]["transform"]
    x, y = ORIGIN[0] + 75.0 / SCALE, ORIGIN[1] - 9.0 / SCALE
    assert [t[0][0] * x + t[0][1] * y + t[0][2], t[1][0] * x + t[1][1] * y + t[1][2]] == \
        pytest.approx([75.0, 9.0], abs=0.03)


def test_trace_vector_with_no_closed_part_says_so(plan_dir):
    result = run_cli("trace-vector", str(plan_dir / "plan.pdf"), "--page", "1",
                     "--box", "200,150,250,190", "--scale", "1")
    assert result.returncode != 0
    assert json.loads(result.stdout)["error"]["code"] == "no_closed_path"


def test_r1_outline_is_flat_bottomed_at_its_bbox():
    # Guard for the expected origin above: R1's bounding box starts at (0, 0).
    pts = flatten(rib_r1()["outline"]["start"], rib_r1()["outline"]["segments"])
    assert min(p[0] for p in pts) == pytest.approx(0.0, abs=1e-9)
    assert min(p[1] for p in pts) == pytest.approx(0.0, abs=1e-9)


def test_trace_vector_keeps_only_paths_of_one_colour(tmp_path):
    # A blue rib drawn over a black wing outline that crosses it (L-29 style).
    doc = pymupdf.open()
    page = doc.new_page(width=300 * PT, height=200 * PT)
    shape = page.new_shape()
    pts = [page_pt(p) for p in outline_polyline(rib_r1(), PLAN)]
    shape.draw_polyline(pts + [pts[0]])
    shape.finish(color=(0, 0, 1), width=0.1)
    shape.draw_rect(pymupdf.Rect(40 * PT, 76 * PT, 90 * PT, 90 * PT))  # black, crosses the rib
    shape.draw_line(pymupdf.Point(20 * PT, 75 * PT), pymupdf.Point(120 * PT, 75 * PT))
    shape.finish(color=(0, 0, 0), width=0.25)
    shape.commit()
    doc.save(tmp_path / "p.pdf")
    box = f"{ORIGIN[0] - 3},{ORIGIN[1] - 12},{ORIGIN[0] + 78},{ORIGIN[1] + 3}"
    args = ["trace-vector", str(tmp_path / "p.pdf"), "--box", box, "--scale", str(SCALE)]
    blue = json.loads(run_cli(*args, "--ink", "blue").stdout)
    (o,) = blue["outlines"]
    (_, y0, _, y1) = (min(p[0] for p in o["outline_px"]), min(p[1] for p in o["outline_px"]),
                      max(p[0] for p in o["outline_px"]), max(p[1] for p in o["outline_px"]))
    assert (y1 - y0) * SCALE == pytest.approx(18.0, abs=0.05)  # R1's height
    assert blue["ignored_paths"] >= 2


def test_join_mm_is_passed_through(plan_dir):
    out = json.loads(trace(plan_dir, "--join-mm", "0.08").stdout)
    assert len(out["outlines"]) == 1


def test_inner_loops_can_be_reported_instead_of_cut(plan_dir):
    out = json.loads(trace(plan_dir, "--inner", "flag").stdout)
    (o,) = out["outlines"]
    assert o["holes"] == []
    assert any("inner loop" in f and "not cut" in f for f in o["flags"])


def test_faces_split_a_part_crossed_by_a_line(tmp_path):
    # Topsy / RF4 style: a solid line across the rib (TE stock at x 140), the top edge
    # drawn twice, and a spar square inside. Chaining can't close this; faces can.
    doc = pymupdf.open()
    page = doc.new_page(width=300 * PT, height=200 * PT)
    shape = page.new_shape()
    pts = [page_pt(p) for p in flatten(rib_r1()["outline"]["start"],
                                       rib_r1()["outline"]["segments"])]
    shape.draw_polyline(pts + [pts[0]])
    shape.draw_polyline(pts[len(pts) // 4: len(pts) // 2])  # a duplicate stretch
    shape.draw_line(page_pt((140.0, -1.0)), page_pt((140.0, 6.0)))  # overshoots the bottom
    sq = [page_pt(p) for p in ((60.0, 8.0), (63.0, 8.0), (63.0, 11.0), (60.0, 11.0))]
    shape.draw_polyline(sq + [sq[0]])
    shape.finish(color=(0, 0, 0), width=0.1)
    shape.commit()
    doc.save(tmp_path / "p.pdf")
    box = f"{ORIGIN[0] - 3},{ORIGIN[1] - 12},{ORIGIN[0] + 78},{ORIGIN[1] + 3}"
    args = ["trace-vector", str(tmp_path / "p.pdf"), "--box", box, "--scale", str(SCALE)]
    out = json.loads(run_cli(*args, "--faces").stdout)
    body, te = out["outlines"]  # largest first
    width = lambda o: (max(p[0] for p in o["outline_px"]) - min(p[0] for p in o["outline_px"]))
    assert width(body) * SCALE == pytest.approx(140.0, abs=0.05)
    assert width(te) * SCALE == pytest.approx(10.0, abs=0.05)
    (hole,) = body["holes"]
    assert "outline" in hole  # a square, not a circle
    assert out["faces"] == 2


def test_merge_joins_strips_to_the_part_and_arms_to_its_hole(tmp_path):
    # Topsy W2 style: lines across the nose and tail (LE and TE stock), and a cross-shaped
    # slot drawn as a box with two squares on it. --merge: the part is the whole outline,
    # the slot is box + arms.
    doc = pymupdf.open()
    page = doc.new_page(width=300 * PT, height=200 * PT)
    shape = page.new_shape()
    r1 = rib_r1()["outline"]
    pts = [page_pt(p) for p in flatten(r1["start"], r1["segments"])]
    shape.draw_polyline(pts + [pts[0]])
    shape.draw_line(page_pt((3.0, 0.0)), page_pt((3.0, 12.0)))  # LE stock, overshooting
    shape.draw_line(page_pt((140.0, -1.0)), page_pt((140.0, 6.0)))  # TE stock
    for rect in (((50.0, 7.0), (80.0, 10.0)), ((63.0, 4.0), (66.0, 7.0)),
                 ((63.0, 10.0), (66.0, 13.0))):
        (a, b), (c, d) = rect
        q = [page_pt(p) for p in ((a, b), (c, b), (c, d), (a, d))]
        shape.draw_polyline(q + [q[0]])
    shape.finish(color=(0, 0, 0), width=0.1)
    shape.commit()
    doc.save(tmp_path / "p.pdf")
    box = f"{ORIGIN[0] - 3},{ORIGIN[1] - 12},{ORIGIN[0] + 78},{ORIGIN[1] + 3}"
    out = json.loads(run_cli("trace-vector", str(tmp_path / "p.pdf"), "--box", box, "--scale",
                             str(SCALE), "--faces", "--merge").stdout)
    (part,) = out["outlines"]
    xs = [p[0] for p in part["outline_px"]]
    assert (max(xs) - min(xs)) * SCALE == pytest.approx(150.0, abs=0.05)
    (hole,) = part["holes"]
    from balsa_vectorize.geometry import flatten as fl
    hp = fl(hole["outline"]["start"], hole["outline"]["segments"])
    area = 0.5 * abs(sum(hp[i][0] * hp[i - 1][1] - hp[i - 1][0] * hp[i][1]
                         for i in range(len(hp))))
    assert area == pytest.approx(30 * 3 + 2 * 3 * 3, abs=1.0)  # box + two arms, part mm²


def test_merge_cuts_small_boxes_on_the_outline_as_notches(tmp_path):
    # Topsy tailplane rib: spar notches drawn as small boxes standing inside the edge.
    doc = pymupdf.open()
    page = doc.new_page(width=300 * PT, height=200 * PT)
    shape = page.new_shape()
    r1 = rib_r1()["outline"]
    pts = [page_pt(p) for p in flatten(r1["start"], r1["segments"])]
    shape.draw_polyline(pts + [pts[0]])
    q = [page_pt(p) for p in ((100.0, 0.0), (103.175, 0.0), (103.175, 1.5875), (100.0, 1.5875))]
    shape.draw_polyline(q + [q[0]])
    shape.finish(color=(0, 0, 0), width=0.1)
    shape.commit()
    doc.save(tmp_path / "p.pdf")
    plan = tmp_path / "plan.yaml"
    plan.write_text(yaml.safe_dump(PLAN))
    box = f"{ORIGIN[0] - 3},{ORIGIN[1] - 12},{ORIGIN[0] + 78},{ORIGIN[1] + 3}"
    args = ["trace-vector", str(tmp_path / "p.pdf"), "--box", box, "--scale", str(SCALE),
            "--faces", "--merge", "--plan", str(plan)]
    solid = json.loads(run_cli(*args).stdout)["outlines"][0]
    cut = json.loads(run_cli(*args, "--notch-max-mm", "3.5").stdout)["outlines"][0]
    assert len(cut["notches"]) == len(solid["notches"]) + 1


def test_faces_ignore_dots_when_closing_line_ends(tmp_path):
    # RF4 W1 style: a sheeting line inside the rib stops 0.03 mm short of the line it
    # meets, and a stipple dot (the sheeting's shading) sits even closer to its end. The
    # gap must close onto the line, not the dot, or the rib and the sheeting merge.
    doc = pymupdf.open()
    page = doc.new_page(width=300 * PT, height=200 * PT)
    shape = page.new_shape()
    rect = [page_pt(p) for p in ((0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (0.0, 20.0))]
    shape.draw_polyline(rect + [rect[0]])
    shape.draw_line(page_pt((90.0, 0.0)), page_pt((90.0, 20.0)))  # TE stock
    shape.draw_line(page_pt((0.0, 18.5)), page_pt((89.94, 18.5)))  # sheeting, 0.03 page mm short
    dot = page_pt((89.94, 18.46))  # 0.02 page mm from the line's end
    shape.draw_rect(pymupdf.Rect(dot.x, dot.y, dot.x + 0.01, dot.y + 0.01))
    shape.finish(color=(0, 0, 0), width=0.1, closePath=False)
    shape.commit()
    doc.save(tmp_path / "p.pdf")
    box = f"{ORIGIN[0] - 3},{ORIGIN[1] - 13},{ORIGIN[0] + 53},{ORIGIN[1] + 3}"
    args = ["trace-vector", str(tmp_path / "p.pdf"), "--box", box, "--scale", str(SCALE)]
    out = json.loads(run_cli(*args, "--faces").stdout)
    body = out["outlines"][0]  # largest first
    ys = [p[1] for p in body["outline_px"]]
    assert (max(ys) - min(ys)) * SCALE == pytest.approx(18.5, abs=0.05)
    assert out["faces"] == 3


@pytest.mark.parametrize("short", [-0.009, -0.004, -0.000003, 0.0, 0.000003, 0.013, 0.027, 0.041, 0.063, 0.077])
def test_faces_close_a_line_ending_a_hair_off_a_slanted_one(tmp_path, short):
    # RF4 W1: a sheeting line stops a few hundredths short of a slanted line. Its connector
    # lands on that line between grid points; snapped to the grid, the two can miss. Or it
    # ends on the line to within a millionth of a mm: the connector's direction is then
    # rounding noise and may point away from the line (RF4 W1's nose, 2026-12-14).
    doc = pymupdf.open()
    page = doc.new_page(width=300 * PT, height=200 * PT)
    shape = page.new_shape()
    rect = [page_pt(p) for p in ((0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (0.0, 20.0))]
    shape.draw_polyline(rect + [rect[0]])
    shape.draw_line(page_pt((87.0, 0.0)), page_pt((93.0, 20.0)))  # slanted TE stock
    end_x = 87.0 + 6.0 * 18.5 / 20.0 - short  # part mm; the gap is short / SCALE page mm
    shape.draw_line(page_pt((0.0, 18.5)), page_pt((end_x, 18.5)))  # sheeting
    shape.finish(color=(0, 0, 0), width=0.1, closePath=False)
    shape.commit()
    doc.save(tmp_path / "p.pdf")
    box = f"{ORIGIN[0] - 3},{ORIGIN[1] - 13},{ORIGIN[0] + 53},{ORIGIN[1] + 3}"
    args = ["trace-vector", str(tmp_path / "p.pdf"), "--box", box, "--scale", str(SCALE)]
    out = json.loads(run_cli(*args, "--faces").stdout)
    assert out["faces"] == 3


@pytest.mark.parametrize("shift", [0.0, 0.0052, 0.0074, 0.0089, 0.0100])
@pytest.mark.parametrize("over", [1e-6, -1e-6])
def test_faces_close_a_line_ending_on_a_slanted_one_to_a_hair(shift, over):
    # RF4 W1's nose (2026-12-14): the sheeting line ends on the notch line to a millionth
    # of a mm, a hair past it. The connector's direction is then rounding noise; it pointed
    # back up the sheeting line, and snapped to the grid neither it nor the line's end
    # reached the notch line. The sheeting band merged into the rib. Page mm here.
    from balsa_vectorize import vector_trace as vt

    a, b, y = (43.5 + shift, 0.0), (46.5 + shift, 10.0), 9.25
    x = a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + over
    rect = [{"type": "line", "to": p} for p in ([50, 0], [50, 10], [0, 10], [0, 0])]
    pieces = [((0, 0), rect, True, "r", None),
              (a, [{"type": "line", "to": list(b)}], False, "s", None),
              ((0, y), [{"type": "line", "to": [x, y]}], False, "t", None)]
    _, info = vt._face_parts(pieces, dict.fromkeys("rst", 0.05), (-1, -1, 51, 11), 0.05)
    assert info["faces"] == 3


@pytest.mark.parametrize("gap", [0.0, 1.0])
def test_faces_flag_a_part_holding_shading_dots(tmp_path, gap):
    # A sheeting band is drawn as a line inside the rib with stipple dots between it and
    # the outline. If the line doesn't close the band (a gap the joins don't bridge), the
    # band merges into the rib: the part then holds shading dots, and says so.
    doc = pymupdf.open()
    page = doc.new_page(width=300 * PT, height=200 * PT)
    shape = page.new_shape()
    rect = [page_pt(p) for p in ((0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (0.0, 20.0))]
    shape.draw_polyline(rect + [rect[0]])
    shape.draw_line(page_pt((0.0, 18.0)), page_pt((100.0 - gap, 18.0)))  # sheeting line
    for x in range(5, 95, 6):  # stipple in the band
        d = page_pt((x, 19.0))
        shape.draw_rect(pymupdf.Rect(d.x, d.y, d.x + 0.1, d.y + 0.1))
    shape.finish(color=(0, 0, 0), width=0.1, closePath=False)
    shape.commit()
    doc.save(tmp_path / "p.pdf")
    box = f"{ORIGIN[0] - 3},{ORIGIN[1] - 13},{ORIGIN[0] + 53},{ORIGIN[1] + 3}"
    args = ["trace-vector", str(tmp_path / "p.pdf"), "--box", box, "--scale", str(SCALE)]
    body = json.loads(run_cli(*args, "--faces").stdout)["outlines"][0]
    shaded = [f for f in body["flags"] if "shading dots" in f]
    assert bool(shaded) == (gap > 0)
