"""Synthetic plans with known geometry: the ground truth for the public test suite.

write_rib_plan writes a plan directory (part-model.md): plan.yaml, sheets/sheet1.png and
parts/r1.json. The sheet is drawn from the part file and plan.yaml, so the image and the
ground truth can't disagree.
"""

import json
from pathlib import Path

import numpy as np
import yaml

from balsa_vectorize import __version__
from balsa_vectorize.degrade import (
    Degrade,
    densify,
    hatch_lines,
    paper_matrix,
    pick_breaks,
    point_at,
    split_at_breaks,
    wobble,
)
from balsa_vectorize.geometry import bbox, flatten
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.render import LINE_MM, MM_PER_IN, render_sheet

MARGIN_MM = 10.0
RIB_MATERIAL = "balsa-1-16"
SPAR_MATERIAL = "spruce-1-8-sq"


def materials():
    return [
        {"id": RIB_MATERIAL, "kind": "sheet", "nominal_thickness_mm": 1.5875, "grain": "length"},
        {
            "id": SPAR_MATERIAL,
            "kind": "strip",
            "nominal_thickness_mm": 3.175,
            "width_mm": 3.175,
            "grain": "length",
        },
    ]


def rib_r1():
    """Rib R1: flat-bottom rib, chord 150 mm, LE arc, two cubic surfaces, top flat.

    Spar notches centred at x = 50 on the top flat (runs x 60 -> 40) and the bottom line
    (runs x 5 -> 150), each as deep as the spar.
    """
    return {
        "id": "r1",
        "label": "R1",
        "qty": 1,
        "mirror": False,
        "material": RIB_MATERIAL,
        "grain_deg": 0.0,
        "outline": {
            "start": [150.0, 0.0],
            "segments": [
                {"type": "line", "to": [150.0, 2.0]},
                {"type": "cubic", "c1": [110.0, 8.0], "c2": [80.0, 18.0], "to": [60.0, 18.0]},
                {"type": "line", "to": [40.0, 18.0]},
                {"type": "cubic", "c1": [20.0, 18.0], "c2": [0.0, 14.0], "to": [0.0, 5.0]},
                {"type": "arc", "to": [5.0, 0.0], "radius": 5.0, "ccw": True, "large": False},
                {"type": "line", "to": [150.0, 0.0]},
            ],
        },
        "features": [
            {
                "type": "notch",
                "mates": SPAR_MATERIAL,
                "edge": 2,
                "position_mm": 10.0,
                "depth_mm": 3.175,
            },
            {
                "type": "notch",
                "mates": SPAR_MATERIAL,
                "edge": 5,
                "position_mm": 45.0,
                "depth_mm": 3.175,
            },
        ],
        "status": "generated",
        "flags": ["synthetic: exact ground truth from balsa_vectorize.synth"],
    }


def write_rib_plan(out_dir, dpi=300, degrade=None, seed=0):
    """Write plan.yaml, sheets/sheet1.png, parts/r1.json and truth.yaml (degradation and
    break locations). `degrade` defaults to a clean sheet; `seed` makes it repeatable."""
    d = degrade or Degrade()
    rng = np.random.default_rng(seed)
    out_dir = Path(out_dir)
    (out_dir / "sheets").mkdir(parents=True, exist_ok=True)
    (out_dir / "parts").mkdir(exist_ok=True)
    part = rib_r1()
    plan = _plan(dpi)

    # Undistorted sheet = bounding box of the un-notched outline (notches only cut
    # inward) + margin, in paper mm (X right, Y down). Distortion M acts on paper mm.
    o = part["outline"]
    x0, y0, x1, y1 = bbox(flatten(o["start"], o["segments"]))
    w0, h0 = x1 - x0 + 2 * MARGIN_MM, y1 - y0 + 2 * MARGIN_MM
    k = dpi / MM_PER_IN
    m = paper_matrix(d)
    corners = np.array([[0, 0], [w0, 0], [0, h0], [w0, h0]], dtype=float) @ m.T * k
    t = -corners.min(axis=0)
    size = tuple(int(c) for c in np.ceil(corners.max(axis=0) + t))
    # Part mm -> sheet px: [u, v] = a @ [x, y] + b
    a = k * m @ np.diag([1.0, -1.0])
    b = k * m @ np.array([MARGIN_MM - x0, y1 + MARGIN_MM]) + t
    a_inv = np.linalg.inv(a)

    def to_px(pts):
        return np.asarray(pts, dtype=float) @ a.T + b

    sheet = plan["sheets"][0]
    sheet["calibration"] = {
        "mm_per_px": [1 / (k * d.shrink[0]), 1 / (k * d.shrink[1])],
        "rotation_deg": d.rotate_deg,
        "skew_deg": d.skew_deg,
        "references": [
            {
                "label": "R1 chord",
                "expected_mm": x1 - x0,
                "measured_px": float(np.hypot(*(a @ [x1 - x0, 0.0]))),
            }
        ],
    }
    part["provenance"] = {
        "sheet": sheet["id"],
        "transform": np.hstack([a_inv, (-a_inv @ b)[:, None]]).tolist(),
        "crop_px": [0, 0, size[0], size[1]],
        "tool": "balsa_vectorize.synth",
        "version": __version__,
    }

    poly = outline_polyline(part, plan)
    breaks = []
    if d.wobble_mm or d.breaks:
        pts, s, total = densify(poly)
        drawn = wobble(pts, s, d.wobble_mm, d.wobble_wavelength_mm, rng) if d.wobble_mm else pts
        centres = pick_breaks(total, d.breaks, d.break_mm, rng) if d.breaks else []
        breaks = [point_at(pts, s, c) for c in centres]
        strokes = [
            (to_px(p), closed)
            for p, closed in split_at_breaks(drawn, s, total, centres, d.break_mm)
        ]
    else:
        strokes = [(to_px(poly), True)]
    hatch = []
    if d.hatch_mm:
        hatch = [(to_px(poly), [to_px(line) for line in hatch_lines(poly, d.hatch_mm)])]
    tone = {
        "paper": d.paper,
        "ink": d.ink,
        "gradient": d.gradient,
        "noise": d.noise,
        "blur_px": d.blur_px,
    }
    image = render_sheet(size, dpi, strokes, hatch, d.hatch_line_mm, tone, rng)

    sheet_path = out_dir / sheet["file"]
    image.save(sheet_path, dpi=(dpi, dpi))
    plan_path = out_dir / "plan.yaml"
    plan_path.write_text(yaml.safe_dump(plan, sort_keys=False))
    part_path = out_dir / "parts" / f"{part['id']}.json"
    part_path.write_text(json.dumps(part, indent=2) + "\n")
    truth_path = out_dir / "truth.yaml"
    truth = {"seed": seed, "degrade": d.as_dict(), "breaks": breaks}
    truth_path.write_text(yaml.safe_dump(truth, sort_keys=False))
    return {"plan": plan_path, "sheet": sheet_path, "parts": [part_path], "truth": truth_path}


def _plan(dpi):
    return {
        "id": "synthetic-rib",
        "title": "Synthetic rib R1",
        "designer": "balsa-vectorize synth",
        "source": f"generated by balsa_vectorize.synth {__version__}",
        "license": "MIT",
        "sheets": [{"id": "sheet1", "file": "sheets/sheet1.png", "dpi": dpi, "line_mm": LINE_MM}],
        "materials": materials(),
        "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}},
    }
