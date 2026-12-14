"""Review page on a vector sheet drawn in faint hairlines (Topsy's redraw, L-29: grey or
coloured 0.1 mm lines, dark labels). Off-ink deviation must measure from those lines, not
from the labels: Otsu's threshold on such a crop falls darker than the lines (seen
2026-12-14: 5 to 30 mm 'off ink' on parts that sit on their lines). Expected values come
from the synthetic page: the part is the drawn rectangle exactly."""

import json

import numpy as np
import pymupdf
import yaml

from balsa_vectorize.review import plan_views

PT = 72 / 25.4


def test_off_ink_on_faint_vector_lines(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=200 * PT, height=100 * PT)
    page.draw_rect(pymupdf.Rect(40 * PT, 30 * PT, 150 * PT, 50 * PT),
                   color=(1.0, 0.0, 0.0), width=0)  # a red hairline, as Topsy
    page.insert_text((45 * PT, 70 * PT), "W2  2 OFF 1/16 SHEET", fontsize=40, color=(1.0, 0.5, 0.0))
    doc.save(tmp_path / "v.pdf")
    plan = {"id": "t", "sheets": [{"id": "v", "file": "v.pdf", "page": 1, "kind": "vector",
                                   "calibration": {"mm_per_px": [1.0, 1.0]}}],
            "materials": [], "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}
    (tmp_path / "plan.yaml").write_text(yaml.safe_dump(plan))
    pts = [[110, 0], [110, 20], [0, 20]]
    part = {"id": "w", "label": "W", "qty": 1, "material": None, "features": [],
            "outline": {"start": [0.0, 0.0],
                        "segments": [{"type": "line", "to": p} for p in pts + [[0, 0]]]},
            "flags": [], "status": "traced",
            "provenance": {"sheet": "v", "transform": [[1, 0, -40], [0, -1, 50]]}}
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "w.json").write_text(json.dumps(part))
    v = plan_views(tmp_path / "plan.yaml")[0]
    assert v["deviation"]["source"] == "off-ink"
    assert max(v["deviation"]["mm"]) <= 0.1, np.percentile(v["deviation"]["mm"], [50, 95, 100])


def test_off_ink_finds_faint_antialiased_hairlines():
    # The crop as rendered from Topsy's redraw (measured 2026-12-14): paper 255, the red
    # hairlines antialiased to grey 216-231, labels in solid orange (grey about 150).
    from PIL import Image

    from balsa_vectorize.review import _off_ink

    g = np.full((200, 600), 255, np.uint8)
    g[100, 50:550] = 220  # the part's edge, one pixel wide
    g[10:40, 100:500] = 150  # a label above
    g[160:190, 100:500] = 150  # and below
    pts = np.array([[x + 0.5, 100.5] for x in range(60, 540, 10)])
    d = _off_ink(Image.fromarray(g), pts, 0.05, vector=True)
    assert d.max() <= 0.05, d.max()
