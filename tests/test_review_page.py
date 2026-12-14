"""Review page (docs/REVIEW-PAGE.md): traced parts drawn over the plan they came from.

Expected values come from the synthetic generator: it draws each outline as a line of known
width (LINE_MM) centred on the true outline, so the drawn line's centre is where an overlay
must land, and its half width is how far ink reaches from it.
"""

import json
import math
import re

import numpy as np
import pytest
import yaml
from PIL import Image
from scipy import ndimage

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.metrics import contour_error
from balsa_vectorize.part import outline_polyline, transform_part
from balsa_vectorize.render import LINE_MM
from balsa_vectorize.review import build_page, plan_views
from balsa_vectorize.synth import former_f1, rib_r1, write_sample_sheet

# Paper distortion only (no wobble, breaks or noise), so the drawn line is exact.
DISTORTED = Degrade(shrink=(0.99, 0.985), skew_deg=0.3, rotate_deg=1.2)


@pytest.fixture(scope="module")
def sheet(tmp_path_factory):
    out = tmp_path_factory.mktemp("sheet")
    return write_sample_sheet(out, dpi=300, degrade=DISTORTED)


def _straight_points(pts, half_span=12, tol_px=0.01):
    """Indices of overlay points whose neighbours within half_span samples lie on one
    straight line (within tol_px): away from corners, notches and curves."""
    out = []
    n = len(pts)
    for i in range(half_span, n - half_span):
        seg = pts[i - half_span : i + half_span + 1]
        a, b = seg[0], seg[-1]
        d = b - a
        length = math.hypot(*d)
        if length == 0:
            continue
        normal = np.array([-d[1], d[0]]) / length
        if np.abs((seg - a) @ normal).max() < tol_px:
            out.append((i, normal))
    return out


def _ink_centre_offset(gray, p, normal, reach_px):
    """Darkness-weighted centre of the drawn line across p, along normal, in px.
    Pixel (i, j) covers [i, i+1) x [j, j+1) (part-model.md), so its value sits at its centre."""
    t = np.arange(-reach_px, reach_px + 1e-9, 0.05)
    xy = p[None, :] + t[:, None] * normal[None, :]
    dark = 255.0 - ndimage.map_coordinates(
        gray, [xy[:, 1] - 0.5, xy[:, 0] - 0.5], order=1, mode="nearest"
    )
    return float((t * dark).sum() / dark.sum())


def test_overlay_lands_on_the_drawn_line_centre(sheet):
    views = plan_views(sheet["plan"])
    assert {v["id"] for v in views} == {"r1", "f1"}
    plan = yaml.safe_load(sheet["plan"].read_text())
    px_per_mm = plan["sheets"][0]["dpi"] / 25.4
    reach = LINE_MM * px_per_mm * 1.5
    for v in views:
        gray = np.asarray(v["image"].convert("L"), dtype=float)
        pts = np.asarray(v["outline_px"], dtype=float)
        checked = _straight_points(pts)
        assert len(checked) > 50, v["id"]
        offsets = [_ink_centre_offset(gray, pts[i], nrm, reach) for i, nrm in checked]
        assert max(abs(o) for o in offsets) < 0.05, (v["id"], max(offsets, key=abs))


def test_crop_holds_the_part_and_a_margin(sheet):
    for v in plan_views(sheet["plan"]):
        pts = np.asarray(v["outline_px"])
        w, h = v["image"].size
        margin_px = 5.0 / v["mm_per_image_px"]
        assert pts.min() >= margin_px - 1
        assert (pts[:, 0].max() <= w - margin_px + 1) and (pts[:, 1].max() <= h - margin_px + 1)


def test_off_ink_is_zero_on_the_line_and_shows_a_shift(sheet, tmp_path):
    views = {v["id"]: v for v in plan_views(sheet["plan"])}
    r1 = views["r1"]
    assert r1["deviation"]["source"] == "off-ink"
    assert max(r1["deviation"]["mm"]) < 0.05

    # Move the traced outline 1 mm up in part mm (y up), sheet transform unchanged: the top
    # edge now sits 1 mm off the drawn line, which reaches LINE_MM / 2 from its centre.
    part = json.loads((sheet["plan"].parent / "parts" / "r1.json").read_text())
    shifted = transform_part(part, [[1.0, 0.0, 0.0], [0.0, 1.0, 1.0]])
    parts = tmp_path / "parts"
    parts.mkdir()
    (parts / "r1.json").write_text(json.dumps(shifted))
    (v,) = plan_views(sheet["plan"], parts_dir=parts)
    expected = 1.0 - LINE_MM / 2
    pixel_mm = 25.4 / 300  # the ink mask is a pixel grid: known to a pixel
    assert max(v["deviation"]["mm"]) == pytest.approx(expected, abs=pixel_mm)


def _poly_part(pid, poly):
    """A reference part (as bv import-dxf writes one) whose outline is a closed polyline."""
    poly = [list(map(float, p)) for p in poly]
    return {
        "id": pid,
        "label": pid.upper(),
        "qty": 1,
        "mirror": False,
        "material": None,
        "outline": {"start": poly[0],
                    "segments": [{"type": "line", "to": p} for p in poly[1:] + poly[:1]]},
        "features": [],
        "provenance": {"source": "test", "kind": "dxf"},
        "status": "reference",
        "flags": [],
    }


def _posed(poly, deg, shift, mirror=False):
    a = math.radians(deg)
    rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    p = np.asarray(poly) * ([-1.0, 1.0] if mirror else [1.0, 1.0])
    p = p @ rot.T + shift
    return p[::-1] if mirror else p  # keep it counterclockwise


def test_reference_is_paired_and_placed(sheet, tmp_path):
    plan = yaml.safe_load(sheet["plan"].read_text())
    r1 = np.asarray(outline_polyline(rib_r1(), plan))
    f1 = np.asarray(outline_polyline(former_f1(), plan))
    refs = tmp_path / "ref"
    refs.mkdir()
    (refs / "ref-r1.json").write_text(json.dumps(_poly_part("ref-r1", _posed(r1, 140, [9, 4], True))))
    (refs / "ref-f1.json").write_text(json.dumps(_poly_part("ref-f1", _posed(f1, -30, [70, 2]))))
    views = {v["id"]: v for v in plan_views(sheet["plan"], reference_dirs=[refs])}
    for pid, ref_id in (("r1", "ref-r1"), ("f1", "ref-f1")):
        v = views[pid]
        assert v["reference"]["id"] == ref_id
        assert v["reference"]["confident"] is True
        assert v["deviation"]["source"] == "reference"
        assert max(v["deviation"]["mm"]) < 0.05
        placed = np.asarray(v["reference"]["outline_px"]) * v["mm_per_image_px"]
        traced = np.asarray(v["outline_px"]) * v["mm_per_image_px"]
        assert contour_error(placed, traced)["max_mm"] < 0.05
    assert views["r1"]["reference"]["mirror"] is True


def test_a_weak_match_draws_no_reference(sheet, tmp_path):
    """R1 with only F1 to match: best mean far over 0.5 mm, so no reference layer."""
    plan = yaml.safe_load(sheet["plan"].read_text())
    refs = tmp_path / "ref"
    refs.mkdir()
    f1 = np.asarray(outline_polyline(former_f1(), plan))
    (refs / "ref-f1.json").write_text(json.dumps(_poly_part("ref-f1", f1)))
    views = {v["id"]: v for v in plan_views(sheet["plan"], reference_dirs=[refs])}
    r = views["r1"]["reference"]
    assert r["confident"] is False
    assert "outline_px" not in r
    assert views["r1"]["deviation"]["source"] == "off-ink"
    assert any("no confident reference" in f for f in views["r1"]["review_flags"])


def test_page_is_one_self_contained_file(sheet, tmp_path):
    report = build_page(sheet["plan"], tmp_path / "review")
    page = tmp_path / "review" / "synthetic-sheet.html"
    assert report["page"] == str(page)
    html = page.read_text()
    assert not re.search(r"""(src|href)\s*=\s*["'](https?:)?//""", html)
    assert "<script src" not in html and "<link" not in html
    assert html.count("data:image/jpeg;base64,") >= 3  # two parts and the sheet overview
    index = (tmp_path / "review" / "index.html").read_text()
    assert 'href="synthetic-sheet.html"' in index
    assert [p["id"] for p in report["parts"]] == ["f1", "r1"]


def test_large_sheets_are_downsampled_to_the_density_cap(tmp_path):
    out = write_sample_sheet(tmp_path / "s", dpi=900)  # 35 px/mm, over the 20 px/mm cap
    for v in plan_views(out["plan"]):
        assert 1 / v["mm_per_image_px"] == pytest.approx(20.0, rel=0.02)


def test_jpeg_keeps_the_crop(sheet, tmp_path):
    build_page(sheet["plan"], tmp_path / "review")
    html = (tmp_path / "review" / "synthetic-sheet.html").read_text()
    data = json.loads(re.search(
        r'<script id="data" type="application/json">(.*?)</script>', html, re.DOTALL
    ).group(1).replace("<\\/", "</"))
    import base64
    import io

    part = data["parts"][0]
    img = Image.open(io.BytesIO(base64.b64decode(part["image"].split(",", 1)[1])))
    assert list(img.size) == [part["width"], part["height"]]


def test_cli_writes_the_page(sheet, tmp_path, capsys):
    from balsa_vectorize.cli import main

    assert main(["review-page", str(sheet["plan"]), "--out", str(tmp_path / "site")]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["page"].endswith("synthetic-sheet.html")
    assert {p["id"] for p in out["parts"]} == {"r1", "f1"}


def _page_data(html):
    return json.loads(re.search(
        r'<script id="data" type="application/json">(.*?)</script>', html, re.DOTALL
    ).group(1))


def test_sheet_context_lines_up_with_each_crop(sheet, tmp_path):
    """Each part carries the map from its sheet's image to its crop: the sheet image's
    outline of that part, mapped through it, lies on the crop's outline."""
    build_page(sheet["plan"], tmp_path / "review")
    data = _page_data((tmp_path / "review" / "synthetic-sheet.html").read_text())
    (s,) = data["sheets"]
    on_sheet = {q["id"]: np.asarray(q["pts"]) for q in s["parts"]}
    for p in data["parts"]:
        m = np.asarray(p["context"]["matrix"])
        mapped = on_sheet[p["id"]] @ m[:, :2].T + m[:, 2]
        err = contour_error(mapped * p["mm_per_px"], np.asarray(p["outline"]) * p["mm_per_px"])
        assert err["max_mm"] < 0.05, (p["id"], err)


def test_sheet_image_density(tmp_path):
    """Sheet images: 8 px/mm (assumed) where the scan is denser, native where it isn't."""
    for dpi, expected in ((300, 8.0), (150, 150 / 25.4)):
        out = write_sample_sheet(tmp_path / f"s{dpi}", dpi=dpi)
        build_page(out["plan"], tmp_path / f"r{dpi}")
        data = _page_data((tmp_path / f"r{dpi}" / "synthetic-sheet.html").read_text())
        assert data["sheets"][0]["px_per_mm"] == pytest.approx(expected, rel=0.02)
