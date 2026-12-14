"""Review page sheets: holes on the whole-sheet view, and every page of the plan's PDFs
(owner, 2026-12-14: the Mosquito's cutouts were missing from the full view; "the html
should show all the PDF pages, not just the ones that geometry was pulled out of").
Expected values come from the synthetic two-page PDF below."""

import json
import re

import numpy as np
import pymupdf
import yaml

from balsa_vectorize.review import build_page

PT = 72 / 25.4


def page_data(tmp_path):
    (tmp_path / "source").mkdir()
    doc = pymupdf.open()
    p1 = doc.new_page(width=200 * PT, height=100 * PT)
    p1.draw_rect(pymupdf.Rect(40 * PT, 30 * PT, 150 * PT, 50 * PT), color=(0, 0, 0),
                 width=0.3 * PT)
    p1.draw_circle(pymupdf.Point(60 * PT, 40 * PT), 4 * PT, color=(0, 0, 0), width=0.3 * PT)
    doc.new_page(width=200 * PT, height=100 * PT).insert_text((20 * PT, 50 * PT), "ARTICLE")
    doc.save(tmp_path / "source" / "plan.pdf")
    plan = {"id": "t", "sheets": [{"id": "v", "file": "source/plan.pdf", "page": 1,
                                   "kind": "vector", "calibration": {"mm_per_px": [1.0, 1.0]}}],
            "materials": [], "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}
    (tmp_path / "plan.yaml").write_text(yaml.safe_dump(plan))
    pts = [[110, 0], [110, 20], [0, 20], [0, 0]]
    part = {"id": "w", "label": "W", "qty": 1, "material": None, "flags": [],
            "status": "traced",
            "outline": {"start": [0.0, 0.0], "segments": [{"type": "line", "to": p} for p in pts]},
            "features": [{"type": "hole", "centre": [20.0, 10.0], "diameter_mm": 8.0,
                          "purpose": None}],
            "provenance": {"sheet": "v", "transform": [[1, 0, -40], [0, -1, 50]]}}
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "w.json").write_text(json.dumps(part))
    build_page(tmp_path / "plan.yaml", tmp_path / "out")
    html = (tmp_path / "out" / "t.html").read_text()
    return json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>',
                                html, re.DOTALL).group(1))


def test_sheet_view_carries_holes_and_every_pdf_page(tmp_path):
    d = page_data(tmp_path)
    sheets = {s["id"]: s for s in d["sheets"]}
    assert set(sheets) == {"v", "plan-p2"}
    assert sheets["plan-p2"]["parts"] == [] and "page 2" in sheets["plan-p2"]["title"]
    (q,) = sheets["v"]["parts"]
    (hole,) = q["holes"]
    # The hole's centre on the sheet image: page mm (60, 40) at the image's px per mm.
    c = np.mean(np.asarray(hole), axis=0) / sheets["v"]["px_per_mm"]
    assert np.allclose(c, [60.0, 40.0], atol=0.3), c
