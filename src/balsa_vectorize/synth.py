"""Synthetic plans with known geometry: the ground truth for the public test suite.

write_rib_plan writes a plan directory (part-model.md): plan.yaml, sheets/sheet1.png and
parts/r1.json. The sheet is drawn from the part file and plan.yaml, so the image and the
ground truth can't disagree.
"""

import json
import math
from pathlib import Path

import numpy as np
import yaml

from balsa_vectorize import __version__
from balsa_vectorize.degrade import (
    Degrade,
    densify,
    hatch_lines,
    leader_lines,
    letter_rings,
    notch_marks,
    paper_matrix,
    pick_breaks,
    point_at,
    split_at_breaks,
    wobble,
)
from balsa_vectorize.geometry import bbox, flatten
from balsa_vectorize.part import hole_polylines, notch_geometry, outline_polyline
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


def former_f1():
    """Former F1: 40 x 55 mm, round top, two longeron notches, one lightening hole."""
    return {
        "id": "f1",
        "label": "F1",
        "qty": 1,
        "mirror": False,
        "material": RIB_MATERIAL,
        "grain_deg": 90.0,
        "outline": {
            "start": [-20.0, 0.0],
            "segments": [
                {"type": "line", "to": [20.0, 0.0]},
                {"type": "line", "to": [20.0, 35.0]},
                {"type": "arc", "to": [-20.0, 35.0], "radius": 20.0, "ccw": True, "large": False},
                {"type": "line", "to": [-20.0, 0.0]},
            ],
        },
        "features": [
            {
                "type": "notch",
                "mates": SPAR_MATERIAL,
                "edge": 1,
                "position_mm": 10.0,
                "depth_mm": 3.175,
            },
            {
                "type": "notch",
                "mates": SPAR_MATERIAL,
                "edge": 3,
                "position_mm": 25.0,
                "depth_mm": 3.175,
            },
            {"type": "hole", "centre": [0.0, 22.0], "diameter_mm": 20.0, "purpose": "lightening"},
        ],
        "status": "generated",
        "flags": [
            "synthetic: exact ground truth from balsa_vectorize.synth",
            "origin: bottom centre, x right, y up",
        ],
    }


FORMER_MATERIAL = "balsa-3-32"
STRINGER_MATERIAL = "balsa-1-16-sq"


def former_materials():
    return [
        {"id": FORMER_MATERIAL, "kind": "sheet", "nominal_thickness_mm": 2.38125, "grain": "length"},
        {
            "id": STRINGER_MATERIAL,
            "kind": "strip",
            "nominal_thickness_mm": 1.5875,
            "width_mm": 1.5875,
            "grain": "length",
        },
    ]


def former_f2():
    """Former F2: 50 mm flat bottom, 8 mm sides, round top (r 30 mm, centre (0, -8.58)),
    three 1/16 in stringer notches on the arc: at its top and 12 mm either side."""
    r, half = 30.0, 25.0
    top = r * 2 * math.asin(half / r) / 2  # arc length to the top
    return {
        "id": "f2",
        "label": "F2",
        "qty": 1,
        "mirror": False,
        "material": FORMER_MATERIAL,
        "grain_deg": 90.0,
        "outline": {
            "start": [-25.0, 0.0],
            "segments": [
                {"type": "line", "to": [25.0, 0.0]},
                {"type": "line", "to": [25.0, 8.0]},
                {"type": "arc", "to": [-25.0, 8.0], "radius": r, "ccw": True, "large": False},
                {"type": "line", "to": [-25.0, 0.0]},
            ],
        },
        "features": [
            {"type": "notch", "mates": STRINGER_MATERIAL, "edge": 2, "position_mm": top + dx,
             "depth_mm": 1.5875}
            for dx in (-12.0, 0.0, 12.0)
        ],
        "status": "generated",
        "flags": ["origin: bottom centre, x right, y up"],
    }


def write_former_plan(out_dir, dpi=300, degrade=None, seed=0):
    """Former F2 alone, with its stringer notches on the arc."""
    meta = {"id": "synthetic-former", "title": "Synthetic former F2"}
    return write_plan(out_dir, meta, [(former_f2(), (0.0, 0.0), 0.0)], dpi, degrade, seed,
                      former_materials())


def write_rib_plan(out_dir, dpi=300, degrade=None, seed=0):
    """Rib R1 alone on a sheet."""
    meta = {"id": "synthetic-rib", "title": "Synthetic rib R1"}
    return write_plan(out_dir, meta, [(rib_r1(), (0.0, 0.0), 0.0)], dpi, degrade, seed)


def write_sample_sheet(out_dir, dpi=300, degrade=None, seed=0):
    """Rib R1 and former F1 (drawn at 15 degrees) on one sheet."""
    meta = {"id": "synthetic-sheet", "title": "Synthetic sheet: R1 and F1"}
    placed = [(rib_r1(), (0.0, 0.0), 0.0), (former_f1(), (190.0, 5.0), 15.0)]
    return write_plan(out_dir, meta, placed, dpi, degrade, seed)


PRINTWOOD_IN = (8.0, 2.5)  # sheet size, inches


def write_printwood_sheet(out_dir, dpi=300, degrade=None, seed=0):
    """A printwood-style sheet: F1 with its flat bottom edge on the sheet's bottom edge,
    where it isn't drawn (the wood's edge is the part's edge), and R1 inside, drawn whole.
    The image is the sheet exactly. Degrade: tone, noise and blur only."""
    out_dir = Path(out_dir)
    (out_dir / "parts").mkdir(parents=True, exist_ok=True)
    (out_dir / "sheets").mkdir(parents=True, exist_ok=True)
    d = degrade or Degrade()
    rng = np.random.default_rng(seed)
    k = dpi / MM_PER_IN
    w_mm, h_mm = (x * MM_PER_IN for x in PRINTWOOD_IN)
    size = (round(PRINTWOOD_IN[0] * dpi), round(PRINTWOOD_IN[1] * dpi))
    plan = _plan(dpi, {"id": "synthetic-printwood", "title": "Synthetic printwood: F1, R1"})
    plan["sheets"][0]["calibration"] = {
        "mm_per_px": [1 / k, 1 / k],
        "rotation_deg": 0.0,
        "skew_deg": 0.0,
        "references": [],
    }
    plan["sheets"][0]["border_mm"] = [w_mm, h_mm]
    # Sheet mm, X right and Y up from the bottom-left corner: offset of each part's origin.
    placed = [(former_f1(), (25.0, 0.0)), (rib_r1(), (48.0, 25.0))]
    strokes, part_paths = [], []
    for part, (ox, oy) in placed:
        # Part mm -> px: u = k (x + ox), v = k (h - y - oy).
        a = np.array([[k, 0.0], [0.0, -k]])
        b = np.array([k * ox, k * (h_mm - oy)])
        a_inv = np.linalg.inv(a)

        def to_px(pts, a=a, b=b):
            return np.asarray(pts, dtype=float) @ a.T + b

        poly = np.asarray(outline_polyline(part, plan))
        # Edges on the border aren't drawn: open the loop there.
        on_edge = np.abs(poly[:, 1] + oy) < 1e-9
        both = on_edge & np.roll(on_edge, -1)  # segment i -> i+1 lies on the border
        if both.any():
            i = int(np.flatnonzero(both)[0])
            strokes.append((to_px(np.roll(poly, -(i + 1), axis=0)), False))
            part["flags"] = ["edge on the sheet border: not drawn on the plan"]
        else:
            strokes.append((to_px(poly), True))
        strokes += [(to_px(h), True) for h in hole_polylines(part)]
        part["status"] = "generated"
        part["provenance"] = {
            "sheet": "sheet1",
            "transform": np.hstack([a_inv, (-a_inv @ b)[:, None]]).tolist(),
            "crop_px": [0, 0, size[0], size[1]],
            "tool": "balsa_vectorize.synth",
            "version": __version__,
        }
        path = out_dir / "parts" / f"{part['id']}.json"
        path.write_text(json.dumps(part, indent=2) + "\n")
        part_paths.append(path)
    tone = {"paper": d.paper, "ink": d.ink, "gradient": d.gradient, "noise": d.noise,
            "blur_px": d.blur_px}
    image = render_sheet(size, dpi, strokes, (), d.hatch_line_mm, tone, rng)
    sheet_path = out_dir / plan["sheets"][0]["file"]
    image.save(sheet_path, dpi=(dpi, dpi))
    plan_path = out_dir / "plan.yaml"
    plan_path.write_text(yaml.safe_dump(plan, sort_keys=False))
    truth_path = out_dir / "truth.yaml"
    truth_path.write_text(yaml.safe_dump({"seed": seed, "degrade": d.as_dict(), "breaks": []}))
    return {"plan": plan_path, "sheet": sheet_path, "parts": part_paths, "truth": truth_path}


def _screen_rotation(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])


def write_plan(out_dir, meta, placed, dpi=300, degrade=None, seed=0, plan_materials=None):
    """Write a synthetic plan: plan.yaml, sheets/sheet1.png, parts/<id>.json, truth.yaml.

    placed: [(part, at, angle_deg)]: the part's origin sits at paper mm `at` (X right,
    Y down), the part turned `angle_deg` counterclockwise on screen. The sheet is the
    parts' bounding box plus margin. `degrade` defaults to clean; `seed` makes it repeatable.
    """
    d = degrade or Degrade()
    rng = np.random.default_rng(seed)
    out_dir = Path(out_dir)
    (out_dir / "sheets").mkdir(parents=True, exist_ok=True)
    (out_dir / "parts").mkdir(exist_ok=True)
    plan = _plan(dpi, meta)
    if plan_materials is not None:
        plan["materials"] = plan_materials

    # Part mm -> paper mm before shifting: at + R(angle) @ (x, -y). Notches only cut inward,
    # so the un-notched outlines bound the drawing.
    flip = np.diag([1.0, -1.0])
    lin = [_screen_rotation(angle) @ flip for _, _, angle in placed]
    extents = np.vstack(
        [
            np.asarray(flatten(p["outline"]["start"], p["outline"]["segments"])) @ l.T + at
            for (p, at, _), l in zip(placed, lin, strict=True)
        ]
    )
    lo, hi = extents.min(axis=0), extents.max(axis=0)
    shift = MARGIN_MM - lo
    w0, h0 = hi - lo + 2 * MARGIN_MM
    k = dpi / MM_PER_IN
    m = paper_matrix(d)
    corners = np.array([[0, 0], [w0, 0], [0, h0], [w0, h0]], dtype=float) @ m.T * k
    t = -corners.min(axis=0)
    size = tuple(int(c) for c in np.ceil(corners.max(axis=0) + t))

    sheet = plan["sheets"][0]
    sheet["calibration"] = {
        "mm_per_px": [1 / (k * d.shrink[0]), 1 / (k * d.shrink[1])],
        "rotation_deg": d.rotate_deg,
        "skew_deg": d.skew_deg,
        "references": [],
    }
    strokes, hatch, breaks, leaders, letters, marks = [], [], [], [], [], []
    part_paths = []
    for (part, at, _), l in zip(placed, lin, strict=True):
        # Part mm -> sheet px: [u, v] = a @ [x, y] + b
        a = k * m @ l
        b = k * m @ (np.asarray(at, dtype=float) + shift) + t
        a_inv = np.linalg.inv(a)

        def to_px(pts, a=a, b=b):
            return np.asarray(pts, dtype=float) @ a.T + b

        o = part["outline"]
        x0, _, x1, _ = bbox(flatten(o["start"], o["segments"]))
        sheet["calibration"]["references"].append(
            {
                "label": f"{part['label']} x extent",
                "expected_mm": x1 - x0,
                "measured_px": float(np.hypot(*(a @ [x1 - x0, 0.0]))),
            }
        )
        part["provenance"] = {
            "sheet": sheet["id"],
            "transform": np.hstack([a_inv, (-a_inv @ b)[:, None]]).tolist(),
            "crop_px": [0, 0, size[0], size[1]],
            "tool": "balsa_vectorize.synth",
            "version": __version__,
        }

        if d.notch_signs:  # the uncut outline, each notch a box standing on it
            o = part["outline"]
            poly = flatten(o["start"], o["segments"])
            for g in notch_geometry(part, plan):
                m, n = np.asarray(g["centre"]), np.asarray(g["inward"])
                t = np.array([n[1], -n[0]])
                w, h = g["width_mm"] / 2, g["depth_mm"]
                box = [m - w * t, m - w * t - h * n, m + w * t - h * n, m + w * t]
                strokes.append((to_px(box), False))
        else:
            poly = outline_polyline(part, plan)
        hole_polys = hole_polylines(part)
        for loop, n_breaks in [(poly, d.breaks)] + [(h, 0) for h in hole_polys]:
            if not (d.wobble_mm or n_breaks):
                strokes.append((to_px(loop), True))
                continue
            pts, s, total = densify(loop)
            drawn = wobble(pts, s, d.wobble_mm, d.wobble_wavelength_mm, rng) if d.wobble_mm else pts
            centres = pick_breaks(total, n_breaks, d.break_mm, rng) if n_breaks else []
            breaks += [{"part": part["id"], "at": point_at(pts, s, c)} for c in centres]
            for piece, closed in split_at_breaks(drawn, s, total, centres, d.break_mm):
                strokes.append((to_px(piece), closed))
        if d.leaders:
            pts, s, total = densify(poly)
            for anchor, line in leader_lines(pts, s, total, d.leaders, d.leader_mm, rng):
                strokes.append((to_px(line), False))
                leaders.append({"part": part["id"], "at": anchor, "to": line[1].tolist()})
        if d.notch_marks:
            pts, s, total = densify(poly)
            for anchor, dashes in notch_marks(
                pts, s, total, d.notch_marks, d.mark_mm, d.dash_mm, rng
            ):
                strokes += [(to_px(dash), False) for dash in dashes]
                marks.append({"part": part["id"], "at": anchor})
        if d.letters:
            pts, s, total = densify(poly)
            rings = letter_rings(pts, s, total, d.letters, d.letter_mm, LINE_MM, rng)
            for anchor, centre, r in rings:
                a = np.linspace(0, 2 * np.pi, 73)[:-1]
                ring = np.asarray(centre) + r * np.c_[np.cos(a), np.sin(a)]
                strokes.append((to_px(ring), True))
                letters.append({"part": part["id"], "at": anchor, "centre": centre})
        if d.hatch_mm:
            lines = [to_px(line) for line in hatch_lines(poly, d.hatch_mm)]
            hatch.append((to_px(poly), [to_px(h) for h in hole_polys], lines))

        part_path = out_dir / "parts" / f"{part['id']}.json"
        part_path.write_text(json.dumps(part, indent=2) + "\n")
        part_paths.append(part_path)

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
    truth_path = out_dir / "truth.yaml"
    truth = {"seed": seed, "degrade": d.as_dict(), "breaks": breaks}
    if leaders:
        truth["leaders"] = leaders
    if letters:
        truth["letters"] = letters
    if marks:
        truth["notch_marks"] = marks
    truth_path.write_text(yaml.safe_dump(truth, sort_keys=False))
    return {"plan": plan_path, "sheet": sheet_path, "parts": part_paths, "truth": truth_path}


def _plan(dpi, meta):
    return {
        "id": meta["id"],
        "title": meta["title"],
        "designer": "balsa-vectorize synth",
        "source": f"generated by balsa_vectorize.synth {__version__}",
        "license": "MIT",
        "sheets": [{"id": "sheet1", "file": "sheets/sheet1.png", "dpi": dpi, "line_mm": LINE_MM}],
        "materials": materials(),
        "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}},
    }
