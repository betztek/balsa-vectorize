"""Notch detector: a fitted outline -> the outline without notches, plus `notch` features.

A notch is three near-straight segments in a row: a wall going in along the edge's inward
normal, a floor along the edge, and a wall coming back out. The three are replaced by the
mouth (a line across the opening), and that line merges with collinear neighbours into one
edge; on a curved edge, the curves either side and the mouth become one arc when one circle
fits them. A notch's position is measured along the edge its mouth centre lies on, line or
arc. With `signs`, a box standing on the outline whose width matches a material (an old
plan's way of drawing a notch to cut) is a notch too. The measured width is matched to a
material's thickness (or width: `across`) plus fit; a notch matching no material keeps
`mates: null`, its `measured_width_mm` and a flag, so a person decides. Widths are never stored for matched notches (part-model.md).
"""

import math

import numpy as np

from balsa_vectorize.geometry import arc_center, arc_sweep, segment_points
from balsa_vectorize.part import fit_for

ANGLE_TOL_DEG = 12.0  # walls and floor against the edge's normal and direction
STRAIGHT_MM = 0.1  # a segment straying less than this from its chord counts as straight
WIDTH_TOL_MM = 0.15  # measured notch width vs material + fit
DEPTH_RATIO = 0.6  # the shorter wall is at least this share of the longer
COLLINEAR_DEG = 2.0
COLLINEAR_MM = 0.05
ARC_FIT_MM = 0.15  # one circle through a curved edge either side of a notch mouth
LOCATE_MM = 0.25  # a notch's mouth centre lies this close to the edge it sits on


def _unit(v):
    n = math.hypot(*v)
    return np.asarray(v, dtype=float) / n if n > 0 else np.zeros(2)


def _straight(p0, seg):
    pts = np.asarray(segment_points(tuple(p0), seg))
    a, b = np.asarray(p0, float), np.asarray(seg["to"], float)
    d = b - a
    length = math.hypot(*d)
    if length == 0:
        return False
    off = np.abs((pts - a) @ np.array([-d[1], d[0]]) / length)
    return bool(off.max() <= STRAIGHT_MM)


def _angle(u, v):
    return math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(u, v))))))


def _starts(outline):
    pts = [np.asarray(outline["start"], float)]
    for s in outline["segments"][:-1]:
        pts.append(np.asarray(s["to"], float))
    return pts


def _match(width, plan):
    """(material id, across, other ids) whose computed width is nearest the measured one,
    or None. On a tie (3/32" sheet and 3/32" sq. strip) a strip wins: notches hold spars
    and stringers. The other tied ids are returned so the caller can flag them."""
    found = []
    for m in plan["materials"]:
        fit = fit_for(m["id"], plan)["fit_mm"]
        options = [("thickness", m.get("measured_thickness_mm") or m["nominal_thickness_mm"])]
        if m.get("width_mm"):
            options.append(("width", m.get("measured_width_mm") or m["width_mm"]))
        for across, size in options:
            err = abs(size + fit - width)
            if err <= WIDTH_TOL_MM:
                found.append((err, m.get("kind") != "strip", m["id"], across))
    if not found:
        return None
    least = min(f[0] for f in found)
    tied = sorted(f for f in found if f[0] - least <= 1e-9)
    _, _, mid, across = min(tied, key=lambda f: (f[1], f[0]))
    others = sorted({f[2] for f in tied} - {mid})
    return mid, across, others


def _find(outline, signs=False, plan=None):
    """Notches as (first segment index, mouth start, mouth end, depth, width). With signs,
    tabs too: three straight segments going out, across and back in (a notch drawn as a
    box standing on the edge); their height is the depth. A tab counts only when its width
    matches a material in the plan: a wider one is part of the outline (a former's body)."""
    segs = outline["segments"]
    starts = _starts(outline)
    n = len(segs)
    found, used = [], set()
    for i in range(n):
        idx = [(i + k) % n for k in range(3)]
        if used & set(idx):
            continue
        ends = [(starts[j], np.asarray(segs[j]["to"], float)) for j in idx]
        if not all(_straight(a, segs[j]) for (a, _), j in zip(ends, idx, strict=True)):
            continue
        m0, m1 = ends[0][0], ends[2][1]
        u = _unit(m1 - m0)
        nrm = np.array([-u[1], u[0]])  # inward for a counterclockwise outline
        w_in, floor, w_out = (_unit(b - a) for a, b in ends)
        side = None
        for k in (1, -1) if signs else (1,):  # 1: cut into the part; -1: a box on it
            if (
                _angle(w_in, k * nrm) <= ANGLE_TOL_DEG
                and _angle(floor, u) <= ANGLE_TOL_DEG
                and _angle(w_out, -k * nrm) <= ANGLE_TOL_DEG
            ):
                side = k
        if side is None:
            continue
        nrm = side * nrm
        d_in = float((ends[0][1] - m0) @ nrm)
        d_out = float((ends[2][0] - m1) @ nrm)
        if min(d_in, d_out) <= 0 or min(d_in, d_out) < DEPTH_RATIO * max(d_in, d_out):
            continue
        floor_mid = (ends[1][0] + ends[1][1]) / 2
        depth = float((floor_mid - m0) @ nrm)
        width = float(np.hypot(*(m1 - m0)))
        if side < 0 and (plan is None or _match(width, plan) is None):
            continue
        found.append((i, m0, m1, depth, width))
        used |= set(idx)
    return found


def _merge_collinear(start, segs):
    """Merge runs of collinear lines, including across the outline's start."""

    def collinear(a, s1, s2):
        if s1["type"] != "line" or s2["type"] != "line":
            return False
        b, c = np.asarray(s1["to"], float), np.asarray(s2["to"], float)
        if _angle(_unit(b - a), _unit(c - b)) > COLLINEAR_DEG:
            return False
        d = c - a
        return abs(float((b - a) @ np.array([-d[1], d[0]]))) / math.hypot(*d) <= COLLINEAR_MM

    start = np.asarray(start, float)
    out = []
    for s in segs:
        a = np.asarray(out[-2]["to"], float) if len(out) >= 2 else start
        if out and collinear(a, out[-1], s):
            out[-1] = {"type": "line", "to": list(s["to"])}
        else:
            out.append(dict(s))
    # The start itself may sit inside a straight run.
    while len(out) > 2:
        before = np.asarray(out[-2]["to"], float)
        if collinear(before, out[-1], out[0]):
            start = before
            out[0] = {"type": "line", "to": list(out[0]["to"])}
            out.pop()
        else:
            break
    return start.tolist(), out


def _circle(a, seg):
    c = arc_center(tuple(a), tuple(seg["to"]), seg["radius"], seg["ccw"], seg["large"])
    return np.asarray(c, float), seg["radius"]


def _kasa(pts):
    """Least-squares circle (centre, radius, max residual) through the points."""
    x, y = pts[:, 0], pts[:, 1]
    A = np.column_stack([x, y, np.ones(len(pts))])
    sol, *_ = np.linalg.lstsq(A, x * x + y * y, rcond=None)
    c = sol[:2] / 2
    r = math.sqrt(sol[2] + c @ c)
    return c, r, float(np.max(np.abs(np.hypot(*(pts - c).T) - r)))


def _merge_arcs(start, segs, mouths):
    """Rebuild a curved edge across each notch mouth: the mouth, the curves either side of
    it and any short lines between (the fitter's corner pieces) become one arc when one
    circle fits all their points within ARC_FIT_MM. Runs crossing the outline's start are
    left alone; their notch is then flagged, not guessed."""
    segs = [dict(s) for s in segs]
    for m0, m1 in mouths:
        starts = [np.asarray(start, float)] + [np.asarray(s["to"], float) for s in segs[:-1]]
        # The mouth's line: it may have merged with a collinear neighbour.
        k = next((j for j, s in enumerate(segs) if s["type"] == "line"
                  and (np.allclose(starts[j], m0) or np.allclose(s["to"], m1))
                  and _off_line(starts[j], s["to"], m0) <= COLLINEAR_MM
                  and _off_line(starts[j], s["to"], m1) <= COLLINEAR_MM), None)
        if k is None:
            continue
        short = 2 * math.hypot(*(np.asarray(m1) - np.asarray(m0)))

        def reach(j, step, starts=starts, short=short):
            while 0 <= j < len(segs) and segs[j]["type"] == "line" and (
                math.hypot(*(np.asarray(segs[j]["to"]) - starts[j])) < short
            ):
                j += step
            return j if 0 <= j < len(segs) and segs[j]["type"] in ("arc", "cubic") else None

        i, j = reach(k - 1, -1), reach(k + 1, 1)
        if i is None or j is None:
            continue
        pts = np.vstack([np.asarray(segment_points(tuple(starts[q]), segs[q]), float)
                         for q in range(i, j + 1)])
        a, b = starts[i], np.asarray(segs[j]["to"], float)
        u = _unit(b - a)
        if np.max(np.abs((pts - a) @ np.array([-u[1], u[0]]))) <= STRAIGHT_MM:
            continue  # a straight edge with wavy neighbours: the mouth stays a line
        c, r, worst = _kasa(np.vstack([a, pts]))
        if worst > ARC_FIT_MM:
            continue
        ccw = _cross(np.asarray(m1) - m0, c - np.asarray(m0)) > 0  # centre left of travel
        _, sweep = arc_sweep(tuple(a), tuple(b), tuple(c), ccw)
        segs[i: j + 1] = [{"type": "arc", "to": b.tolist(), "radius": r, "ccw": bool(ccw),
                           "large": abs(sweep) > math.pi}]
    return segs


def _off_line(a, b, p):
    a, b, p = (np.asarray(q, float) for q in (a, b, p))
    return abs(_cross(_unit(b - a), p - a))


def _locate(centre, start, segs):
    """(edge index, distance along it) of the line or arc edge nearest the point, within
    LOCATE_MM; else (None, None)."""
    starts = [np.asarray(start, float)] + [np.asarray(s["to"], float) for s in segs[:-1]]
    best = (LOCATE_MM, None, None)
    for k, s in enumerate(segs):
        a, b = starts[k], np.asarray(s["to"], float)
        if s["type"] == "line":
            u = _unit(b - a)
            t = float((centre - a) @ u)
            if -1e-6 <= t <= math.hypot(*(b - a)) + 1e-6:
                d = abs(_cross(u, centre - a))
                if d <= best[0]:
                    best = (d, k, t)
        elif s["type"] == "arc":
            c, r = _circle(a, s)
            a0, sweep = arc_sweep(tuple(a), tuple(b), tuple(c), s["ccw"])
            ang = math.atan2(centre[1] - c[1], centre[0] - c[0])
            turn = (ang - a0) % (2 * math.pi) if sweep > 0 else (a0 - ang) % (2 * math.pi)
            d = abs(math.hypot(*(centre - c)) - r)
            if turn <= abs(sweep) + 1e-9 and d <= best[0]:
                best = (d, k, turn * r)
    return best[1:]


def detect_notches(outline, plan, signs=False):
    """{"outline": un-notched outline, "notches": [notch features], "flags": [...]}

    With signs, boxes standing on the outline (an old plan's way of drawing a notch to
    cut) become notches too: Claude's call per plan, never the default."""
    segs = outline["segments"]
    found = _find(outline, signs, plan)
    drop = {(i + k) % len(segs) for i, *_ in found for k in range(3)}
    mouths = {(i + 2) % len(segs): m1 for i, _, m1, _, _ in found}
    new = []
    for j, s in enumerate(segs):
        if j in drop:
            if j in mouths:
                new.append({"type": "line", "to": mouths[j].tolist()})
            continue
        new.append(dict(s))
    start = outline["start"]
    if 0 in drop and 0 not in mouths:
        # The outline started inside a notch: start from that notch's mouth instead.
        _, m0, m1, *_ = next(f for f in found if 0 in {(f[0] + k) % len(segs) for k in range(3)})
        start = m0.tolist()
    start, new = _merge_collinear(start, new)
    new = _merge_arcs(start, new, [(m0, m1) for _, m0, m1, _, _ in found])

    notches, flags, ties = [], [], {}
    for _, m0, m1, depth, width in found:
        centre = (m0 + m1) / 2
        edge, pos = _locate(centre, start, new)
        if edge is None:
            flags.append(f"notch at {centre.round(2).tolist()} sits on no line or arc edge")
            continue
        match = _match(width, plan)
        notch = {
            "type": "notch",
            "mates": None,
            "edge": edge,
            "position_mm": pos,
            "depth_mm": depth,
        }
        if match is None:
            notch["measured_width_mm"] = width
            flags.append(
                f"notch at {centre.round(2).tolist()}: width {width:.3f} mm matches no material"
            )
        else:
            notch["mates"] = match[0]
            if match[1] == "width":
                notch["across"] = "width"
            for other in match[2]:
                ties.setdefault((match[0], other), 0)
                ties[(match[0], other)] += 1
        notches.append(notch)
    for (mid, other), count in sorted(ties.items()):
        flags.append(
            f"{count} notch(es) fit both {mid} and {other} (same size); took {mid} (a strip "
            "wins a tie). Check which the plan means"
        )
    start, new, notches = _off_seam(start, new, notches)
    return {"outline": {"start": start, "segments": new}, "notches": notches, "flags": flags}


def _off_seam(start, segs, notches):
    """Start the outline at a vertex with no notch on either side. A notch on the first or
    last edge may need to cut into the edge across the start (a mouth at a kink), which
    rendering can't do."""
    n = len(segs)
    busy = {f["edge"] for f in notches}
    if not busy & {0, n - 1}:
        return start, segs, notches
    j = next((j for j in range(1, n) if not busy & {j - 1, j}), None)
    if j is None:
        return start, segs, notches
    new_start = list(segs[j - 1]["to"])
    moved = [{**f, "edge": (f["edge"] - j) % n} for f in notches]
    return new_start, segs[j:] + segs[:j], moved


def _cross(a, b):
    return float(a[0] * b[1] - a[1] * b[0])


def cut_boxes(outline_mm, boxes_mm, stroke_mm):
    """The outline polyline with notch boxes cut out of it (bv trace --notch-boxes): each box
    drawn inside the part on a continuous outline is a notch to cut. The box is pushed out
    through the outline stroke (along the direction from its centre to the nearest outline
    point) so the cut opens the mouth; its sides and floor stay where they are drawn.
    Returns the new polyline, same winding as the input."""
    from shapely.geometry import LineString, MultiPoint, Polygon
    from shapely.geometry.polygon import orient
    from shapely.ops import nearest_points

    ring = np.asarray(outline_mm, dtype=float)
    part = Polygon(ring).buffer(0)
    sign = 1.0 if Polygon(ring).exterior.is_ccw else -1.0
    edge = LineString(np.vstack([ring, ring[:1]]))
    for box in boxes_mm:
        b = Polygon(np.asarray(box, dtype=float)).buffer(0)
        if b.is_empty:
            continue
        c = b.centroid
        near = nearest_points(edge, c)[0]
        v = np.array([near.x - c.x, near.y - c.y])
        reach = float(np.hypot(*v))
        if reach == 0:
            continue
        push = v / reach * (2 * stroke_mm + 0.2)
        pts = np.asarray(b.exterior.coords)
        cut = MultiPoint(np.vstack([pts, pts + push])).convex_hull
        part = part.difference(cut)
        if part.geom_type != "Polygon":
            part = max(part.geoms, key=lambda g: g.area)
    out = orient(part, sign=sign)
    return np.asarray(out.exterior.coords)[:-1]
