"""Parts drawn as vector paths on a PDF page, in the same output form as `bv trace --fit`.

Paths that pass through a page-mm box are chained end to end (as `bv import-dxf` does);
loops lying wholly inside the box are parts, loops inside a part are its holes. Open paths
(hatching, leaders, centrelines) are counted and left out. Outlines are then fitted to
lines, arcs and cubics and searched for notches like a raster trace, so `bv make-part`
takes either."""

import numpy as np

from balsa_vectorize import dxf_import as di
from balsa_vectorize.fit import fit_outline
from balsa_vectorize.geometry import flatten
from balsa_vectorize.holes import fit_hole
from balsa_vectorize.pdf import vector_paths

TOL_MM = 0.02  # fit tolerance, part mm: CAD exports flatten curves within about this
JOIN_MM = 0.05  # path ends closer than this join (page mm)
MIN_SIZE_MM = 0.5  # a closed path smaller than this each way is a dot, not a part or hole


class VectorTraceError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def _inside_box(loop, box, tol):
    x0, y0, x1, y1 = di.exact_bbox(loop["start"], loop["segments"])
    return x0 >= box[0] - tol and y0 >= box[1] - tol and x1 <= box[2] + tol and y1 <= box[3] + tol


INK_MARGIN = 0.3  # how much a colour channel must exceed the others to count as that ink


def _ink_ok(rgb, ink):
    """Whether a stroke colour [r, g, b] (0-1) is the asked ink. grey: any colour."""
    if ink == "grey":
        return True
    if rgb is None:
        return False
    r, g, b = rgb
    own = {"red": (r, (g, b)), "green": (g, (r, b)), "blue": (b, (r, g))}[ink]
    return own[0] - max(own[1]) > INK_MARGIN


def _size(loop):
    x0, y0, x1, y1 = di.exact_bbox(loop["start"], loop["segments"])
    return x1 - x0, y1 - y0


def trace_vector(pdf, page, box_mm, scale=1.0, plan=None, tol=TOL_MM, join_mm=JOIN_MM,
                 ink="grey", inner="holes"):
    """{"outlines": [...], "transform": page mm -> mm (y up), "open_paths": n, ...}.

    ink: keep only stroked paths of this colour (grey: every path). inner: loops inside a
    part become `holes`, or with "flag" are only reported in the part's flags (when what
    they mean is an open question)."""
    paths = vector_paths(pdf, page, box_mm)["paths"]
    pieces, widths, ignored = [], {}, 0
    for k, p in enumerate(paths):
        if not p["segments"]:
            continue
        if not _ink_ok(p.get("stroke"), ink):
            ignored += 1
            continue
        pieces.append((tuple(p["start"]), p["segments"], bool(p.get("closed")), f"p{k}", None))
        widths[f"p{k}"] = p.get("width_mm") or 0.0
    loops, open_paths, max_gap, branches, _ = di._chain(pieces, join_mm)
    loops = [di._orient(lp, ccw=False) for lp in loops if _inside_box(lp, box_mm, join_mm)]
    dots = [lp for lp in loops if max(_size(lp)) < MIN_SIZE_MM]
    loops = [lp for lp in loops if max(_size(lp)) >= MIN_SIZE_MM]
    if not loops:
        raise VectorTraceError("no_closed_path", "no closed path lies wholly inside the box")

    def holder(i):
        """Index of the smallest loop holding loop i, or None."""
        best = None
        for j, other in enumerate(loops):
            if j != i and other["area"] > loops[i]["area"] and di._inside(
                loops[i]["poly"][0], other["poly"]
            ) and (best is None or other["area"] < loops[best]["area"]):
                best = j
        return best

    parent = [holder(i) for i in range(len(loops))]
    depth = []
    for i in range(len(loops)):
        d, j = 0, parent[i]
        while j is not None:
            d, j = d + 1, parent[j]
        depth.append(d)

    t = np.array([[scale, 0.0, 0.0], [0.0, -scale, 0.0]])

    def to_mm(pts):
        return np.asarray(pts, dtype=float) @ t[:, :2].T + t[:, 2]

    outlines = []
    for i in sorted((i for i in range(len(loops)) if depth[i] % 2 == 0),
                    key=lambda i: -loops[i]["area"]):
        lp = loops[i]
        page_pts = flatten(lp["start"], lp["segments"])
        stroke = max((widths.get(h, 0.0) for h in lp["handles"]), default=0.0) * scale
        outline = fit_outline(to_mm(page_pts), tol=tol, stroke_mm=stroke or None)
        flags = []
        holes = []
        for j in range(len(loops)):
            if parent[j] != i:
                continue
            hole_mm = to_mm(flatten(loops[j]["start"], loops[j]["segments"]))
            if inner == "flag":
                lo, hi = hole_mm.min(axis=0), hole_mm.max(axis=0)
                flags.append(
                    f"inner loop {hi[0] - lo[0]:.2f} x {hi[1] - lo[1]:.2f} mm at "
                    f"{((lo + hi) / 2).round(2).tolist()} (mm, as traced): not cut, meaning open"
                )
                continue
            circle = fit_hole(hole_mm)
            if circle["type"] == "hole" and circle["residual_mm"] <= tol:
                holes.append(circle)
            else:
                holes.append({"type": "hole", "outline": fit_outline(hole_mm, tol=tol),
                              "purpose": None})
        notches = []
        if plan is not None:
            from balsa_vectorize.notch import detect_notches

            found = detect_notches(outline, plan)
            outline, notches = found["outline"], found["notches"]
            flags += found["flags"]
        outlines.append(
            {
                "outline_px": [list(p) for p in page_pts],
                "outline": outline,
                "notches": notches,
                "holes": holes,
                "flags": flags,
                "fit_tol_mm": tol,
                "stroke_px": stroke / scale if scale else 0.0,
            }
        )
    return {
        "file": str(pdf),
        "page": page,
        "box_mm": list(box_mm),
        "transform": t.tolist(),
        "outlines": outlines,
        "open_paths": len(open_paths),
        "dots": len(dots),
        "ignored_paths": ignored,
        "branch_points": branches,
        "max_gap_closed_mm": max_gap,
    }
