"""Printwood: parts printed on a sheet of wood, whose edges on the sheet's border are the
border itself and aren't drawn. The synthetic sheet: 8 x 2.5 in (203.2 x 63.5 mm), F1 with
its flat bottom on the sheet's bottom edge (undrawn), R1 inside, fully drawn."""

import json

import numpy as np
import pytest
import yaml
from PIL import Image

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.metrics import compare_holes, contour_error
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import write_printwood_sheet
from balsa_vectorize.trace import trace_cells


def to_mm(part, pts):
    t = np.array(part["provenance"]["transform"])
    return np.asarray(pts) @ t[:, :2].T + t[:, 2]


def test_printwood_sheet_leaves_the_border_edge_undrawn(tmp_path):
    out = write_printwood_sheet(tmp_path)
    image = np.asarray(Image.open(out["sheet"]))
    assert image.shape == (750, 2400)  # 2.5 x 8 in at 300 dpi
    f1 = json.loads((tmp_path / "parts" / "f1.json").read_text())
    t = np.array(f1["provenance"]["transform"])
    # F1's bottom edge (y = 0) is the sheet's bottom edge, v = 750 px.
    a = t[:, :2]
    uv0 = np.linalg.solve(a, np.array([-10.0, 0.0]) - t[:, 2])
    assert uv0[1] == pytest.approx(750.0)
    assert image[-3:, int(uv0[0]) - 5 : int(uv0[0]) + 5].min() > 250  # not drawn
    # Its side 2 mm up is drawn.
    side = np.linalg.solve(a, np.array([-20.0, 2.0]) - t[:, 2])
    assert image[int(side[1]), int(side[0]) - 3 : int(side[0]) + 4].min() < 128


PLAN_FIT = {"fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}


@pytest.mark.parametrize("preset", ["clean", "scan"])
def test_cells_trace_parts_closed_by_the_border(tmp_path, preset):
    degrade = None
    if preset == "scan":  # tone, noise and blur of an old print, no geometry changes
        degrade = Degrade(paper=232.0, ink=35.0, gradient=12.0, noise=6.0, blur_px=0.8)
    out = write_printwood_sheet(tmp_path, degrade=degrade)
    plan = yaml.safe_load(out["plan"].read_text())
    cells = trace_cells(np.asarray(Image.open(out["sheet"])), dpi=300, border=True)
    for path in out["parts"]:
        part = json.loads(path.read_text())
        truth = outline_polyline(part, plan)
        best = min(cells, key=lambda c: contour_error(to_mm(part, c["outline_px"]), truth)["mean_mm"])
        err = contour_error(to_mm(part, best["outline_px"]), truth)
        # Raw-contour limits as for closed parts (test_trace): clean 0.15 mm; the scan's
        # blur and noise as in old-print, without wobble: 0.3 mm.
        assert err["max_mm"] <= (0.15 if preset == "clean" else 0.3), (part["id"], err)
        on_border = any("sheet border" in f for f in best["flags"])
        assert on_border is (part["id"] == "f1")
        # Holes: cells whose paper lies inside this one's, across one stroke.
        holes = [_hole(part, c["outline_px"]) for c in cells if c["inside_of"] == best["cell"]]
        report = compare_holes({"features": holes}, part)
        assert report["missing"] == [] and report["extra"] == [], (part["id"], report)
        for pair in report["pairs"]:
            tol = 0.05 if preset == "clean" else 0.15  # as in test_holes
            assert pair["centre_mm"] <= tol and abs(pair["diameter_error_mm"]) <= tol, pair


def _hole(part, loop):
    from balsa_vectorize.holes import fit_hole

    h = fit_hole(to_mm(part, loop))
    assert h["type"] == "hole", h
    return h


SHORT_MM = 3.0  # real printwood scans: lines stop 1 to 5 mm short of the image edge


@pytest.mark.parametrize("preset", ["clean", "scan"])
def test_line_ends_short_of_the_edge_are_extended_to_it(tmp_path, preset):
    """F1's sides stop SHORT_MM above the sheet's bottom edge (blanked), so its paper joins
    the scrap. With extend_mm, line ends whose straight continuation reaches the image
    edge within that distance are drawn on to it, and F1 closes along the border."""
    degrade = None
    if preset == "scan":
        degrade = Degrade(paper=232.0, ink=35.0, gradient=12.0, noise=6.0, blur_px=0.8)
    out = write_printwood_sheet(tmp_path, degrade=degrade)
    plan = yaml.safe_load(out["plan"].read_text())
    grey = np.asarray(Image.open(out["sheet"])).astype(float)
    paper = float(np.median(grey))
    rows = round(SHORT_MM * 300 / 25.4)
    grey[-rows:, :] = paper
    f1 = json.loads(next(p for p in out["parts"] if p.stem == "f1").read_text())
    truth = outline_polyline(f1, plan)

    def best(cells):
        return min(contour_error(to_mm(f1, c["outline_px"]), truth)["max_mm"] for c in cells)

    assert best(trace_cells(grey, dpi=300, border=True)) > 1.0  # joined to the scrap
    cells = trace_cells(grey, dpi=300, border=True, extend_mm=5.0)
    # Clean: 0.2 mm, not 0.15: the loop around the cell steps by about 2 px where the
    # drawn line ends and the drawn-on stretch begins (0.19 mm max, 0.013 mean).
    assert best(cells) <= (0.2 if preset == "clean" else 0.3)
    f1_cell = min(cells, key=lambda c: contour_error(to_mm(f1, c["outline_px"]), truth)["max_mm"])
    assert any("extended" in f for f in f1_cell["flags"])


def _open_corner_sheet(gap_mm, dpi=300, dropout=False, divider=True):
    """A 40 x 20 mm box at (10, 10) mm on a 60 x 40 mm sheet, each side stopping gap_mm
    short of both corners, and a divider at x = 30 mm from the bottom side stopping gap_mm
    short of the top side (kit printwood drafting: lines stop short of their corners)."""
    from PIL import ImageDraw

    k = dpi / 25.4
    ss = 4
    img = Image.new("L", (round(60 * k) * ss, round(40 * k) * ss), 255)
    d = ImageDraw.Draw(img)
    w = round(0.3 * k * ss)

    def seg(a, b):
        d.line([(a[0] * k * ss, a[1] * k * ss), (b[0] * k * ss, b[1] * k * ss)], fill=0, width=w)

    g = gap_mm
    seg((10 + g, 10), (50 - g, 10))
    seg((10 + g, 30), (50 - g, 30))
    seg((10, 10 + g), (10, 30 - g))
    seg((50, 10 + g), (50, 30 - g))
    if divider:  # touches the bottom side, stops short of the top
        seg((30, 30), (30, 10 + g))
    out = np.asarray(img.resize((img.width // ss, img.height // ss), Image.BOX)).astype(float)
    if dropout:  # a scan dropout: one pixel column of the bottom side lost, with a pinhole
        c, r = round(20 * k), round(30 * k)  # in the line either side of it
        out[round(28 * k) : round(32 * k), c] = 255.0
        out[r, c - 2] = out[r, c + 2] = 255.0
    return out


def _rect_err(cell, x0, x1, dpi=300):
    from shapely.geometry import Polygon, box

    k = dpi / 25.4
    p = Polygon(np.asarray(cell["outline_px"]) / k)
    # Area between the two outlines over the box's perimeter: the mean offset, mm.
    return p.symmetric_difference(box(x0, 10, x1, 30)).area / (2 * (x1 - x0) + 40.0)


def test_line_ends_short_of_corners_and_lines_are_joined():
    grey = _open_corner_sheet(2.5)
    before = trace_cells(grey, dpi=300)
    assert not any(_rect_err(c, 10, 30) < 0.5 for c in before)
    cells = trace_cells(grey, dpi=300, extend_mm=4.0)
    for x0, x1 in ((10, 30), (30, 50)):
        best = min(cells, key=lambda c: _rect_err(c, x0, x1))
        assert _rect_err(best, x0, x1) <= 0.1, (x0, x1)  # clean: 0.15 mm max elsewhere
        assert any("extended" in f for f in best["flags"])


def test_an_end_already_at_its_corner_is_not_drawn_on_past_it():
    """A line that reaches its corner (a hair past the other's centre line), met by one
    that stops short (Mr Mulligan's arcs meet their base lines this way): only the short
    line is drawn on. The line already at the corner points at the image edge 2.7 mm
    away, nearer than the 3.5 mm gap; drawing it on would add a spur."""
    from PIL import ImageDraw

    from balsa_vectorize.trace import extend_ends

    k = 300 / 25.4
    ss = 4
    img = Image.new("L", (round(30 * k) * ss, round(20 * k) * ss), 255)
    d = ImageDraw.Draw(img)
    w = round(0.3 * k * ss)
    d.line([(10 * k * ss, 5 * k * ss), (10 * k * ss, 17.3 * k * ss)], fill=0, width=w)
    d.line([(13.5 * k * ss, 17 * k * ss), (25 * k * ss, 17 * k * ss)], fill=0, width=w)
    grey = np.asarray(img.resize((img.width // ss, img.height // ss), Image.BOX)).astype(float)
    ink = grey < 128
    _, added, n = extend_ends(ink, 4 * k, round(1.5 * k), edge=True)
    rows, cols = np.nonzero(added)
    assert n == 1
    assert rows.max() <= 17.5 * k  # nothing below the corner
    assert cols.min() >= 9.5 * k and cols.max() <= 14 * k  # the gap only (+ half a stroke)


def test_a_hairline_break_in_a_line_is_closed_when_extending():
    """Mr Mulligan sheet 303A: a one pixel dropout across a base line let the paper of a
    part run into the scrap. Pinholes beside it fork the skeleton, so neither the gap
    bridging nor the line ends find an end there."""
    grey = _open_corner_sheet(2.5, dropout=True)
    cells = trace_cells(grey, dpi=300, extend_mm=4.0)
    best = min(cells, key=lambda c: _rect_err(c, 10, 30))
    assert _rect_err(best, 10, 30) <= 0.1


def test_extended_cells_still_say_what_they_are_inside_of():
    """A part closed by drawn-on line ends sits inside the scrap like any other part
    (the box without its divider: cells sharing a line are inside of nothing)."""
    grey = _open_corner_sheet(2.5, divider=False)
    cells = trace_cells(grey, dpi=300, border=True, extend_mm=4.0)
    scrap = max(cells, key=lambda c: np.ptp(np.asarray(c["outline_px"])[:, 0]))
    part = min(cells, key=lambda c: _rect_err(c, 10, 50))
    assert _rect_err(part, 10, 50) <= 0.1
    assert any("extended" in f for f in part["flags"])
    assert part["inside_of"] == scrap["cell"]


def test_line_ends_further_apart_than_the_reach_are_left_open():
    """Corners left open by 2.5 mm stay open with a 1.5 mm reach (rays of about 2.4 mm),
    and the divider stopping 2.5 mm short of the top side isn't drawn on."""
    grey = _open_corner_sheet(2.5)
    cells = trace_cells(grey, dpi=300, extend_mm=1.5)
    assert not any(_rect_err(c, 10, 30) < 0.5 for c in cells)
    assert not any(_rect_err(c, 30, 50) < 0.5 for c in cells)


@pytest.mark.parametrize("reach_mm, joined", [(4.0, True), (2.5, False)])
def test_a_broken_straight_line_is_joined_within_the_reach(reach_mm, joined):
    """A line along y = 10 mm broken between x = 15 and 18 mm (a 3 mm gap)."""
    from PIL import ImageDraw

    from balsa_vectorize.trace import extend_ends

    k = 300 / 25.4
    ss = 4
    img = Image.new("L", (round(33 * k) * ss, round(20 * k) * ss), 255)
    d = ImageDraw.Draw(img)
    w = round(0.3 * k * ss)
    for a, b in ((5, 15), (18, 28)):
        d.line([(a * k * ss, 10 * k * ss), (b * k * ss, 10 * k * ss)], fill=0, width=w)
    grey = np.asarray(img.resize((img.width // ss, img.height // ss), Image.BOX)).astype(float)
    ink = grey < 128
    out, added, n = extend_ends(ink, reach_mm * k, round(1.5 * k), edge=False)
    if not joined:
        assert n == 0 and not added.any()
        return
    rows, cols = np.nonzero(added)
    assert n == 2
    assert cols.min() >= 14.5 * k and cols.max() <= 18.5 * k
    assert abs(rows.mean() - 10 * k) <= 1.0
    assert out[round(10 * k), round(15 * k) : round(18 * k)].all()


def _lines_sheet(lines, w_mm=40, h_mm=30, dpi=300):
    """Ink mask of straight lines [((x0, y0), (x1, y1)), ...] in mm (y down), 0.3 mm wide."""
    from PIL import ImageDraw

    k = dpi / 25.4
    ss = 4
    img = Image.new("L", (round(w_mm * k) * ss, round(h_mm * k) * ss), 255)
    d = ImageDraw.Draw(img)
    for a, b in lines:
        d.line([(a[0] * k * ss, a[1] * k * ss), (b[0] * k * ss, b[1] * k * ss)], fill=0,
               width=round(0.3 * k * ss))
    return np.asarray(img.resize((img.width // ss, img.height // ss), Image.BOX)) < 128


def _joined(ink, out):
    from scipy import ndimage

    return ndimage.label(ink)[1] > ndimage.label(out)[1]


def test_ends_that_face_each_other_off_line_are_joined():
    """A rib's lower surface (Mr Mulligan 303E) stops 2.5 mm short of the trailing-edge
    line, coming in at 20 deg and 0.5 mm above it: neither end's ray meets the other's
    ink, but each points at the other end. Joined end to end."""
    from balsa_vectorize.trace import extend_ends

    k = 300 / 25.4
    a = (17.5, 9.5)
    s = (a[0] - 10 * np.cos(np.radians(20)), a[1] - 10 * np.sin(np.radians(20)))
    ink = _lines_sheet([(s, a), ((20, 10), (32, 10))])
    out, added, _ = extend_ends(ink, 4 * k, round(1.5 * k), edge=False)
    assert _joined(ink, out)
    cols = np.nonzero(added)[1]
    assert cols.min() >= 17 * k and cols.max() <= 20.5 * k  # just the gap


def test_a_short_line_end_takes_its_direction_from_before_its_corner():
    """A step: a vertical line, then a 4 mm horizontal line stopping 2.5 mm short of
    another vertical line. The end's direction comes from the horizontal stretch only
    (it walked round the corner and pointed the extension down at a slant before)."""
    from balsa_vectorize.trace import extend_ends

    k = 300 / 25.4
    ink = _lines_sheet([((6, 5), (6, 20)), ((6, 20), (10, 20)), ((12.5, 10), (12.5, 25))])
    out, added, _ = extend_ends(ink, 4 * k, round(1.5 * k), edge=False)
    assert _joined(ink, out)
    rows, cols = np.nonzero(added)
    assert abs(rows.mean() - 20 * k) <= 1.0 and rows.max() - rows.min() <= 0.5 * k
    assert cols.min() >= 9.5 * k and cols.max() <= 12.6 * k


def test_an_end_just_past_its_corner_still_closes_it():
    """A step down onto a base line that stops short: the vertical line ends a hair below
    the base line's centre (its ray never crosses the base line's ray ahead of it), the
    base line stops 2.5 mm short of it."""
    from balsa_vectorize.trace import extend_ends

    k = 300 / 25.4
    ink = _lines_sheet([((10, 5), (10, 20.1)), ((12.5, 20), (30, 20))])
    out, added, _ = extend_ends(ink, 4 * k, round(1.5 * k), edge=False)
    assert _joined(ink, out)
    rows = np.nonzero(added)[0]
    assert rows.max() <= 20.5 * k


def test_parallel_strokes_side_by_side_are_not_joined():
    """Two separate strokes 1.5 mm apart, ends 3 mm apart along them (hatching, a
    dimension line beside an outline): not one line broken, so left alone."""
    from balsa_vectorize.trace import extend_ends

    k = 300 / 25.4
    ink = _lines_sheet([((5, 10), (15, 10)), ((18, 11.5), (30, 11.5))])
    out, _, _ = extend_ends(ink, 4 * k, round(1.5 * k), edge=False)
    assert not _joined(ink, out)


def test_a_40_degree_bend_left_open_is_closed_at_its_apex():
    """Two lines meeting at 140 deg (a 40 deg bend), each stopping 1.5 mm short of the
    apex at (20, 10) mm: drawn on to the apex, not joined by a chord across it."""
    from balsa_vectorize.trace import extend_ends

    k = 300 / 25.4
    t = np.radians(40)
    a0 = (20 - 1.5, 10.0)
    b0 = (20 + 1.5 * np.cos(t), 10 + 1.5 * np.sin(t))
    b1 = (20 + 12 * np.cos(t), 10 + 12 * np.sin(t))
    ink = _lines_sheet([((8, 10), a0), (b0, b1)])
    out, _, _ = extend_ends(ink, 4 * k, round(1.5 * k), edge=False)
    assert _joined(ink, out)
    assert out[round(10 * k), round(20 * k) - 1 : round(20 * k) + 1].any()  # the apex
