"""Parts drawn as vector paths on a PDF page, in the same output form as `bv trace --fit`.

Paths that pass through a page-mm box are chained end to end (as `bv import-dxf` does);
loops lying wholly inside the box are parts, loops inside a part are its holes. Open paths
(hatching, leaders, centrelines) are counted and left out. Outlines are then fitted to
lines, arcs and cubics and searched for notches like a raster trace, so `bv make-part`
takes either."""

import math

import numpy as np

from balsa_vectorize import dxf_import as di
from balsa_vectorize.fit import fit_outline
from balsa_vectorize.geometry import flatten, segment_points
from balsa_vectorize.holes import fit_hole
from balsa_vectorize.pdf import vector_paths

TOL_MM = 0.02  # fit tolerance, part mm: CAD exports flatten curves within about this
JOIN_MM = 0.05  # path ends closer than this join (page mm)
MIN_SIZE_MM = 0.5  # a closed path smaller than this each way is a dot, not a part or hole
SHADED_DOTS = 5  # faces: a part holding this many dots holds a shaded band (assumed)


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


def _densify(pts, step=0.1):
    """Closed polyline with points at most `step` mm apart: a circle fitted to a square's
    four corners alone fits exactly."""
    p = np.asarray(pts, dtype=float)
    out = []
    for a, b in zip(p, np.roll(p, -1, axis=0), strict=True):
        n = max(1, int(np.ceil(np.hypot(*(b - a)) / step)))
        out += [a + (b - a) * k / n for k in range(n)]
    return np.array(out)


def _size(loop):
    x0, y0, x1, y1 = di.exact_bbox(loop["start"], loop["segments"])
    return x1 - x0, y1 - y0


def _chained_parts(pieces, widths, box_mm, join_mm):
    """Parts by chaining path ends: [(outer page pts, [hole page pts], stroke)], dots, info."""
    loops, open_paths, max_gap, branches, _ = di._chain(pieces, join_mm)
    loops = [di._orient(lp, ccw=False) for lp in loops if _inside_box(lp, box_mm, join_mm)]
    dots = [lp for lp in loops if max(_size(lp)) < MIN_SIZE_MM]
    loops = [lp for lp in loops if max(_size(lp)) >= MIN_SIZE_MM]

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
    parts = []
    for i in sorted((i for i in range(len(loops)) if depth[i] % 2 == 0),
                    key=lambda i: -loops[i]["area"]):
        lp = loops[i]
        holes = [flatten(loops[j]["start"], loops[j]["segments"])
                 for j in range(len(loops)) if parent[j] == i]
        stroke = max((widths.get(h, 0.0) for h in lp["handles"]), default=0.0)
        parts.append((flatten(lp["start"], lp["segments"]), holes, stroke))
    info = {"open_paths": len(open_paths), "branch_points": branches,
            "max_gap_closed_mm": max_gap, "dots": len(dots)}
    return parts, info


GRID_MM = 0.01  # faces: path points are snapped to this grid (page mm) before noding


def _normal_at(line, q):
    """Unit normal of a LineString at its point q (the segment q lies on)."""
    import shapely

    d = line.project(q)
    a = line.interpolate(max(d - 1e-3, 0.0))
    b = line.interpolate(min(d + 1e-3, line.length))
    tx, ty = b.x - a.x, b.y - a.y
    n = math.hypot(tx, ty)
    if n == 0:
        c = shapely.get_coordinates(line)
        tx, ty = c[-1] - c[0]
        n = math.hypot(tx, ty) or 1.0
    return -ty / n, tx / n


def _face_parts(pieces, widths, box_mm, join_mm=JOIN_MM, merge=False, notch_max=0.0):
    """Parts as the faces of the noded path network: lines crossing a part, T-junctions and
    duplicate strokes split it into faces instead of breaking the chaining. Faces that are a
    hole in another face are its holes."""
    import shapely
    from shapely.geometry import LineString, MultiLineString, Polygon
    from shapely.ops import polygonize, unary_union

    lines, n_dots, dot_points = [], 0, []
    for start, segs, closed, _, _ in pieces:
        pts, p0 = [tuple(start)], tuple(start)
        for sg in segs:
            pts += segment_points(p0, sg)
            p0 = tuple(sg["to"])
        if closed:
            pts.append(tuple(start))
        if len(pts) < 2:
            continue
        ln = LineString(pts)
        x0, y0, x1, y1 = ln.bounds
        if closed and max(x1 - x0, y1 - y0) < MIN_SIZE_MM:
            n_dots += 1  # a dot (stipple shading): not a part, and no target for a gap below
            dot_points.append(ln.centroid)
            continue
        lines.append(ln)
    # Close small gaps: a line end within join_mm of another line gets a short connector
    # to the nearest point on it (CAD joints that miss by a few hundredths of a mm).
    from shapely.geometry import Point

    bridges = []
    for i, ln in enumerate(lines):
        for end in (Point(ln.coords[0]), Point(ln.coords[-1])):
            best = None
            for j, other in enumerate(lines):
                if j == i:
                    continue
                d = other.distance(end)
                if 0 < d <= join_mm and (best is None or d < best[0]):
                    best = (d, other)
            if best is not None:
                # The connector runs to the foot on the line it meets, and a tick there
                # crosses that line square, 2 grid steps each way, through the foot (a vertex both
                # share, so they stay joined when snapped): snapped to the grid, a
                # T-junction landing between grid points would otherwise miss the line by
                # a hair. The tick's direction is the line's own, not end -> foot: an end a
                # millionth of a mm off the line makes that direction rounding noise.
                q = best[1].interpolate(best[1].project(end))
                ux, uy = _normal_at(best[1], q)
                g = 2 * GRID_MM
                bridges.append(LineString([end, q]))
                bridges.append(LineString([(q.x - ux * g, q.y - uy * g), (q.x, q.y),
                                           (q.x + ux * g, q.y + uy * g)]))
    net = unary_union(shapely.set_precision(MultiLineString(lines + bridges), GRID_MM))
    faces = [f for f in polygonize(net) if f.area > 0]
    x0, y0, x1, y1 = box_mm
    tol = GRID_MM * 2
    faces = [f for f in faces if f.bounds[0] >= x0 - tol and f.bounds[1] >= y0 - tol
             and f.bounds[2] <= x1 + tol and f.bounds[3] <= y1 + tol]
    dots = [f for f in faces if max(f.bounds[2] - f.bounds[0], f.bounds[3] - f.bounds[1])
            < MIN_SIZE_MM]
    faces = [f for f in faces if f not in dots]
    rings = [Polygon(r) for f in faces for r in f.interiors]
    outers = [f for f in faces
              if not any(abs(r.area - f.area) <= 1e-6 * max(f.area, 1e-9) and r.contains(
                  f.representative_point()) for r in rings)]
    stroke = max(widths.values(), default=0.0)
    merged = 0
    if merge and outers:
        outers, merged = _merge_faces(outers, notch_max)
    parts, shaded = [], []
    dot_points += [d.centroid for d in dots]
    for f in sorted(outers, key=lambda f: -f.area):
        shaded.append(sum(f.contains(d) for d in dot_points))
        outer = list(f.exterior.coords)[:-1]
        holes = [list(r.coords)[:-1] for r in f.interiors
                 if max(Polygon(r).bounds[2] - Polygon(r).bounds[0],
                        Polygon(r).bounds[3] - Polygon(r).bounds[1]) >= MIN_SIZE_MM]
        parts.append((outer, holes, stroke))
    info = {"faces": len(outers), "dots": len(dots) + n_dots, "open_paths": None,
            "faces_merged": merged, "dots_inside": shaded}
    return parts, info


def _merge_faces(faces, notch_max=0.0):
    """One part from the largest face: faces touching one of its holes along a line are
    more of that hole (a cross-shaped slot drawn as a box and squares); faces touching its
    outline along a line are more of the part (LE and TE stock strips drawn across it),
    repeated until nothing changes. A face on the outline no bigger than notch_max (page mm)
    each way is a notch drawn as a box, cut out instead. Returns (faces left, merged)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    def shares_edge(a, b):
        return a.boundary.intersection(b.boundary).length > GRID_MM

    rest = sorted(faces, key=lambda f: -f.area)
    body, rest = rest[0], rest[1:]
    voids, merged = [], 0
    changed = True
    while changed:
        changed = False
        holes = [Polygon(r) for r in body.interiors] + voids
        for f in list(rest):
            in_hole = any(shares_edge(f, h) for h in holes) and Polygon(
                body.exterior
            ).contains(f.representative_point())
            small = notch_max > 0 and max(
                f.bounds[2] - f.bounds[0], f.bounds[3] - f.bounds[1]
            ) <= notch_max
            if in_hole or (small and shares_edge(f, body)):
                voids.append(f)
            elif shares_edge(f, body):
                body = unary_union([body, f])
            else:
                continue
            rest.remove(f)
            merged += 1
            changed = True
    if voids:
        body = body.difference(unary_union(voids))
    if body.geom_type != "Polygon":
        body = max(body.geoms, key=lambda g: g.area)
    return [body] + rest, merged


def trace_vector(pdf, page, box_mm, scale=1.0, plan=None, tol=TOL_MM, join_mm=JOIN_MM,
                 ink="grey", inner="holes", faces=False, merge=False, notch_max_mm=0.0):
    """{"outlines": [...], "transform": page mm -> mm (y up), "open_paths": n, ...}.

    ink: keep only stroked paths of this colour (grey: every path). inner: loops inside a
    part become `holes`, or with "flag" are only reported in the part's flags (when what
    they mean is an open question). faces: split the drawing into faces where lines cross
    (see _face_parts) instead of chaining path ends."""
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
    if faces:
        parts, info = _face_parts(pieces, widths, box_mm, join_mm, merge,
                                  notch_max_mm / scale if scale else 0.0)
    else:
        parts, info = _chained_parts(pieces, widths, box_mm, join_mm)
    if not parts:
        raise VectorTraceError("no_closed_path", "no closed path lies wholly inside the box")

    t = np.array([[scale, 0.0, 0.0], [0.0, -scale, 0.0]])

    def to_mm(pts):
        return np.asarray(pts, dtype=float) @ t[:, :2].T + t[:, 2]

    outlines = []
    shaded = info.get("dots_inside") or [0] * len(parts)
    for (page_pts, hole_pts, stroke), n_dots in zip(parts, shaded, strict=True):
        stroke *= scale
        outline = fit_outline(to_mm(page_pts), tol=tol, stroke_mm=stroke or None)
        flags = []
        if n_dots >= SHADED_DOTS:
            flags.append(
                f"{n_dots} shading dots inside the part: a shaded band (sheeting, a section) "
                "may have merged into it through a gap in its line. Check the outline"
            )
        holes = []
        for hp in hole_pts:
            hole_mm = to_mm(hp)
            if inner == "flag":
                lo, hi = hole_mm.min(axis=0), hole_mm.max(axis=0)
                flags.append(
                    f"inner loop {hi[0] - lo[0]:.2f} x {hi[1] - lo[1]:.2f} mm at "
                    f"{((lo + hi) / 2).round(2).tolist()} (mm, as traced): not cut, meaning open"
                )
                continue
            circle = fit_hole(_densify(hole_mm))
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
        **info,
        "ignored_paths": ignored,
    }
