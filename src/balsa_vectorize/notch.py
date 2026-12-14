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

import itertools
import math

import numpy as np
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from balsa_vectorize.geometry import arc_center, arc_sweep, cut_notches, edge_frame, segment_points
from balsa_vectorize.part import fit_for, notch_cut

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


def _match(width, plan, shape="rect"):
    """(material id, across, other ids) whose computed width is nearest the measured one,
    or None. On a tie (3/32" sheet and 3/32" sq. strip) a strip wins: notches hold spars
    and stringers. The other tied ids are returned so the caller can flag them. A V holds
    a strip set on edge: only strips with a width, across their corners."""
    found = []
    for m in plan.get("materials") or []:  # a plan may not list its stock yet
        fit = fit_for(m["id"], plan)["fit_mm"]
        t = m.get("measured_thickness_mm") or m["nominal_thickness_mm"]
        w = m.get("measured_width_mm") or m.get("width_mm")
        if shape == "v":
            options = [("diagonal", math.hypot(t, w))] if w else []
        else:
            options = [("thickness", t)] + ([("width", w)] if w else [])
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
    """Notches as (first segment index, mouth start, mouth end, depth, width, walls' inward
    direction or None, shorter wall's length). With signs,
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
        walls = None
        if side > 0:
            # The drawn walls' direction, not the mouth's normal: on a sloping edge the
            # walls of a spar notch stand square to the chord, not to the edge. Width is
            # measured square to them, depth along them from the mouth's centre.
            walls = _unit(w_in - w_out)
            width = abs(_cross(m1 - m0, walls))
            depth = float((floor_mid - (m0 + m1) / 2) @ walls)
        if side < 0 and (plan is None or _match(width, plan) is None):
            continue
        found.append((i, m0, m1, depth, width, walls, min(d_in, d_out)))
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
    mouths = {(i + 2) % len(segs): m1 for i, _, m1, *_ in found}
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
        _, m0, _m1, *_ = next(f for f in found if 0 in {(f[0] + k) % len(segs) for k in range(3)})
        start = m0.tolist()
    start, new = _merge_collinear(start, new)
    new = _merge_arcs(start, new, [(m0, m1) for _, m0, m1, *_ in found])

    # Each notch follows its own drawing: its walls are square to its edge (flush to the
    # surface) or turned to a spar axis it shares with other notches, whichever its own
    # drawn walls are nearer. Short walls are too wobbly to take as they are (5 deg on
    # old-print formers); long ones (a slot) are taken as drawn.
    return _features([(m0, m1, depth, width, walls, "rect", SHARED_KEEP_DEG, wall_len)
                      for _, m0, m1, depth, width, walls, wall_len in found],
                     start, new, plan)


OWN_WALLS_MM = 4.0  # walls this long give their own direction, alone (assumed)
SHARED_AXIS_DEG = 3.0  # notch walls this close in direction share one spar axis (assumed)
SHARED_KEEP_DEG = 0.1  # a shared axis's turn from an edge's normal is kept from this (assumed)


def _shared_axis(walls):
    """[(the shared spar axis or None, smallest turn to keep)] per notch. Walls of notches
    that agree within SHARED_AXIS_DEG (as lines: a top and a bottom notch point opposite
    ways) are a candidate common spar axis, the rib's vertical: their mean direction,
    averaged over the group, so one notch's wobble doesn't turn it. Only the largest
    group, and only with 2 or more notches. _features decides per notch whether it
    follows the axis or stays square to its edge."""
    ang = [None if w is None else math.degrees(math.atan2(w[1], w[0])) % 180.0 for w in walls]

    def apart(a, b):
        d = abs(a - b) % 180.0
        return min(d, 180.0 - d)

    best = []
    for a in ang:
        if a is None:
            continue
        group = [k for k, b in enumerate(ang) if b is not None and apart(a, b) <= SHARED_AXIS_DEG]
        if len(group) > len(best):
            best = group
    out = [(None, SKEW_KEEP_DEG)] * len(walls)
    if len(best) < 2:
        return out
    # Mean of axes (directionless): average the doubled angles.
    dbl = sum(complex(math.cos(math.radians(2 * ang[k])), math.sin(math.radians(2 * ang[k])))
              for k in best)
    mean = math.radians(math.degrees(math.atan2(dbl.imag, dbl.real)) / 2)
    axis = np.array([math.cos(mean), math.sin(mean)])
    for k in best:
        w = axis if float(axis @ walls[k]) > 0 else -axis
        out[k] = (w, SHARED_KEEP_DEG)
    return out


def _features(found, start, new, plan):
    """Notch features for (mouth start, mouth end, depth, width, walls' inward direction or
    None, shape, smallest turn to keep, walls' length) on the un-notched outline `start`,
    `new`; the last three are optional. Each rect notch follows its own drawn walls: long
    walls (a slot, OWN_WALLS_MM) as drawn; else square to its edge (flush to the surface)
    or turned to the spar axis it shares with other notches (_shared_axis), whichever its
    walls are nearer; a lone turn only from the smallest turn to keep (SKEW_KEEP_DEG, or
    never when the walls' length is given: short segment walls are too wobbly alone)."""
    notches, flags, ties, turned = [], [], {}, []
    axes = _shared_axis([None if (more and more[0] == "v") else walls
                         for _, _, _, _, walls, *more in found])
    for (m0, m1, depth, width, walls, *more), (shared, _) in zip(found, axes, strict=True):
        shape = more[0] if more else "rect"
        own_len = more[2] if len(more) > 2 else 0.0
        lone_keep = math.inf if len(more) > 2 else (more[1] if len(more) > 1 else SKEW_KEEP_DEG)
        if shape == "v":
            walls = None  # a V's walls aren't parallel; its axis is the edge's normal
        centre = (m0 + m1) / 2
        edge, pos = _locate(centre, start, new)
        if edge is None:
            flags.append(f"notch at {centre.round(2).tolist()} sits on no line or arc edge")
            continue
        match = _match(width, plan, shape)
        notch = {
            "type": "notch",
            "mates": None,
            "edge": edge,
            "position_mm": pos,
            "depth_mm": depth,
        }
        if shape == "v":
            notch["shape"] = "v"
        skew, keep_deg = None, lone_keep
        if walls is not None:
            a = start if edge == 0 else new[edge - 1]["to"]
            _, _, inward = edge_frame(tuple(a), new[edge], pos)
            if own_len >= OWN_WALLS_MM:
                keep_deg = SHARED_KEEP_DEG
            elif shared is not None and _angle(walls, shared) < _angle(walls, inward):
                walls, keep_deg = shared, SHARED_KEEP_DEG
            skew = math.degrees(math.atan2(_cross(inward, walls), float(np.dot(inward, walls))))
        if skew is not None and abs(skew) >= keep_deg:
            notch["angle_deg"] = skew
        if match is None:
            notch["measured_width_mm"] = width
            flags.append(
                f"notch at {centre.round(2).tolist()}: width {width:.3f} mm matches no material"
            )
        else:
            notch["mates"] = match[0]
            if match[1] != "thickness":
                notch["across"] = match[1]
            for other in match[2]:
                ties.setdefault((match[0], other), 0)
                ties[(match[0], other)] += 1
        if "angle_deg" in notch and keep_deg < SKEW_KEEP_DEG:
            turned.append(abs(skew))
        elif "angle_deg" in notch:
            flags.append(
                f"notch at {centre.round(2).tolist()}: walls turned {skew:.0f} deg from square "
                "to the edge, as drawn (angle_deg)"
            )
        notches.append(notch)
    if turned:
        flags.append(f"{len(turned)} notch(es) turned up to {max(turned):.1f} deg from square "
                     "to their edge: walls follow the drawn walls (a common axis, or a long slot's own)")
    for (mid, other), count in sorted(ties.items()):
        flags.append(
            f"{count} notch(es) fit both {mid} and {other} (same size); took {mid} (a strip "
            "wins a tie). Check which the plan means"
        )
    start, new, notches = _off_seam(start, new, notches)
    def cut(fs):
        cut_notches(start, new, [notch_cut(f, plan) for f in fs])

    kept = []
    for f in sorted(notches, key=lambda f: (f["edge"], f["position_mm"])):
        try:
            cut(kept + [f])  # with those kept so far: overlaps on one edge count too
            kept.append(f)
        except ValueError as e:
            flags.append(f"notch {f['position_mm']:.2f} mm along edge {f['edge']} can't be "
                         f"cut ({e}): not kept")
    kept.sort(key=lambda f: notches.index(f))
    return {"outline": {"start": start, "segments": new}, "notches": kept, "flags": flags}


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


def _mouth_side(b, part, stroke_mm):
    """Unit direction of the box's mouth, or None: of the four directions square to its
    minimum rectangle's sides, the one in which the box, moved its own length (plus a
    stroke), leaves the part most. Half or more of it must leave."""
    from shapely.affinity import translate

    rect = np.asarray(b.minimum_rotated_rectangle.exterior.coords)[:4]
    c = rect.mean(axis=0)
    best = None
    for k in range(4):
        mid = (rect[k] + rect[(k + 1) % 4]) / 2
        d = _unit(mid - c)
        shift = d * (2 * float(np.hypot(*(mid - c))) + stroke_mm)
        moved = translate(b, *shift)
        out = moved.difference(part).area / moved.area
        if best is None or out > best[1]:
            best = (d, out)
    return best[0] if best and best[1] >= 0.5 else None


def cut_boxes(outline_mm, boxes_mm, stroke_mm):
    """The outline polyline with notch boxes cut out of it (bv trace --notch-boxes): each box
    drawn inside the part on a continuous outline is a notch to cut. The box is pushed out
    through the outline stroke, square to its mouth side (_mouth_side), so the cut opens
    the mouth; its sides and floor stay where they are drawn. Returns the
    new polyline, same winding as the input."""
    ring = np.asarray(outline_mm, dtype=float)
    part = Polygon(ring).buffer(0)
    sign = 1.0 if Polygon(ring).exterior.is_ccw else -1.0
    for box in boxes_mm:
        b = Polygon(np.asarray(box, dtype=float)).buffer(0)
        if b.is_empty:
            continue
        d = _mouth_side(b, part, stroke_mm)
        if d is None:
            continue
        push = d * (2 * stroke_mm + 0.2)
        pts = np.asarray(b.exterior.coords)
        cut = MultiPoint(np.vstack([pts, pts + push])).convex_hull
        part = part.difference(cut)
        if part.geom_type != "Polygon":
            part = max(part.geoms, key=lambda g: g.area)
    out = orient(part, sign=sign)
    return np.asarray(out.exterior.coords)[:-1]


SHAPE_MARGIN_MM = 0.5  # closing radius: half the widest strip plus this (assumed)
SHAPE_MIN_DEPTH_MM = 0.5  # shallower bites are line wobble, not notches (assumed)
SHAPE_RECT = 0.75  # a notch fills at least this share of its bounding rectangle (assumed)
SHAPE_V_MATCH = 0.2  # a V differs from its triangle by at most this share of its area (assumed)
V_ON_LINE = 0.25  # half a mouth past each corner, the outline is this share of it off the line (assumed)


def _closing_radius(plan):
    """Half the widest notch a strip in the plan could need (or the wall of a V for a
    strip on edge, if longer), plus a margin: closing the outline with a disc this size
    fills every notch, and no concave curve wider than it."""
    mats = [m for m in plan["materials"] if m.get("kind") == "strip"] or plan["materials"]
    reach = 0.0
    for m in mats:
        t = m.get("measured_thickness_mm") or m["nominal_thickness_mm"]
        w = m.get("measured_width_mm") or m.get("width_mm") or 0.0
        fit = fit_for(m["id"], plan)["fit_mm"]
        reach = max(reach, (max(t, w) + fit) / 2)
        if w:
            # A V for the strip on edge, seated to its centre: a disc as wide as its walls
            # are long rests on the mouth corners instead of sliding in.
            reach = max(reach, (math.hypot(t, w) + fit) / math.sqrt(2))
    return reach + SHAPE_MARGIN_MM


def _mouth(ring, outer):
    """First and last point of the longest run of ring points on the closed outline."""
    on = np.array([outer.distance(Point(q)) < 1e-3 for q in ring])
    if on.all() or not on.any():
        return None
    k = int(np.argmin(on))  # start the walk off the outline
    order = [(k + m) % len(ring) for m in range(len(ring))]
    runs, cur = [], []
    for i in order:
        if on[i]:
            cur.append(i)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    run = max(runs, key=lambda r: np.hypot(*(ring[r[-1]] - ring[r[0]])))
    return ring[run[0]], ring[run[-1]]


SHAPE_TURN_DEG = 30  # walls may lean this far from square to the mouth (assumed)
SKEW_KEEP_DEG = 4  # a smaller measured turn is drawing wobble: walls square (assumed)


def _chords(n_poly, centre, axis, span, m0, m1):
    """Median width of the region across `axis`, between a quarter and three quarters of
    the way from the mouth's deeper corner to the region's far end along it; None if it
    has none. Starting past the mouth keeps an oblique mouth from cutting chords short."""
    across = np.array([-axis[1], axis[0]])
    ring = np.asarray(n_poly.exterior.coords)
    far = float(np.max((ring - centre) @ axis))
    near = max(float((m0 - centre) @ axis), float((m1 - centre) @ axis), 0.0)
    if far <= near:
        return None
    big = 4 * (far + span)
    chords = []
    for f in np.linspace(0.25, 0.75, 9):
        p = centre + axis * (near + (far - near) * f)
        cut = n_poly.intersection(LineString([p - across * big, p + across * big]))
        if not cut.is_empty:
            chords.append(cut.length)
    return float(np.median(chords)) if chords else None


def _wall_fit(dense, centre, axis, nrm, m0, m1, deg):
    """(turn deg, axis) refined by a line fitted to each wall: the ring points between a
    fifth and four fifths of the way past the mouth, split by side. Unchanged when a wall
    has too few points."""
    across = np.array([-axis[1], axis[0]])
    along = (dense - centre) @ axis
    near = max(float((m0 - centre) @ axis), float((m1 - centre) @ axis), 0.0)
    far = float(np.max(along))
    band = (along >= near + 0.2 * (far - near)) & (along <= near + 0.8 * (far - near))
    pts = dense[band]
    side = (pts - centre) @ across
    mid = (side.max() + side.min()) / 2 if len(side) else 0.0
    dirs = []
    for wall in (pts[side < mid], pts[side >= mid]):
        if len(wall) < 5:
            return deg, axis
        c = wall.mean(axis=0)
        d = np.linalg.svd(wall - c)[2][0]
        dirs.append(d if d @ axis > 0 else -d)
    d = _unit(dirs[0] + dirs[1])
    turn = math.degrees(math.atan2(_cross(nrm, d), float(nrm @ d)))
    return turn, d


def _bite(n_poly, m0, m1, outer=None):
    """(depth, width, walls' inward direction) of one notch region, or None when it is no
    notch.
    The walls run along the direction, within SHAPE_TURN_DEG of the mouth's inward
    normal, across which the region's middle half (past the mouth) is narrowest; the
    width is the median chord across them (_chords), the turn that direction's angle from
    the normal (counterclockwise positive), the depth the floor's distance from the mouth centre along the walls. The
    part beyond the mouth's deeper corner must fill SHAPE_RECT of its rectangle."""
    u = _unit(m1 - m0)
    nrm = np.array([-u[1], u[0]])  # inward for a counterclockwise outline
    centre = (m0 + m1) / 2
    ring = np.asarray(n_poly.exterior.coords)
    if float(np.max((ring - centre) @ nrm)) < SHAPE_MIN_DEPTH_MM:
        return None
    v = _v_bite(n_poly, ring, m0, m1, centre, nrm, outer)
    if v is not None:
        return v
    span = math.hypot(*(m1 - m0))
    dense = np.asarray(n_poly.segmentize(0.05).exterior.coords)
    best = None
    for deg in range(-SHAPE_TURN_DEG, SHAPE_TURN_DEG + 1):
        a = math.radians(deg)
        axis = np.array([math.cos(a) * nrm[0] - math.sin(a) * nrm[1],
                         math.sin(a) * nrm[0] + math.cos(a) * nrm[1]])
        along = (dense - centre) @ axis
        near = max(float((m0 - centre) @ axis), float((m1 - centre) @ axis), 0.0)
        far = float(np.max(along))
        band = (along >= near + 0.25 * (far - near)) & (along <= near + 0.75 * (far - near))
        if far <= near or band.sum() < 4:
            continue
        side = (dense[band] - centre) @ np.array([-axis[1], axis[0]])
        extent = float(side.max() - side.min())  # narrowest across the walls' direction
        if best is None or extent < best[0]:
            best = (extent, deg, axis)
    if best is None:
        return None
    _, deg, axis = best
    deg, axis = _wall_fit(dense, centre, axis, nrm, m0, m1, deg)
    width = _chords(n_poly, centre, axis, span, m0, m1)
    if width is None:
        return None
    depth = float(np.max((ring - centre) @ axis))
    inner = max(float((m0 - centre) @ axis), float((m1 - centre) @ axis))
    across = np.array([-axis[1], axis[0]])
    big = 4 * (depth + span)
    p = centre + axis * inner
    band = Polygon([p - across * big, p + across * big,
                    p + across * big + axis * big, p - across * big + axis * big])
    body = n_poly.intersection(band)
    if body.is_empty or body.area < SHAPE_RECT * body.minimum_rotated_rectangle.area:
        return None
    if depth < SHAPE_MIN_DEPTH_MM:
        return None
    return depth, width, axis, "rect"


def _v_bite(n_poly, ring, m0, m1, centre, nrm, outer=None):
    """(depth, width, inward normal, "v") when the region is a V: close to the triangle
    of its mouth and its deepest point (SHAPE_V_MATCH of the triangle's area, symmetric
    difference), the apex over the mouth's middle third, and the outline `outer` running
    on along the mouth line past both corners (else it is an inside corner, not a notch).
    The depth runs to where lines fitted to the two walls meet: a traced line rounds the
    apex. Else None."""
    depths = (ring - centre) @ nrm
    apex = ring[int(np.argmax(depths))]
    u = _unit(m1 - m0)
    span = math.hypot(*(m1 - m0))
    off = float((apex - centre) @ u)
    tri = Polygon([m0, m1, apex])
    if tri.area <= 0 or abs(off) > span / 6:
        return None
    if n_poly.symmetric_difference(tri).area > SHAPE_V_MATCH * tri.area:
        return None
    if outer is not None:
        s0, s1 = outer.project(Point(m0)), outer.project(Point(m1))
        for s in (s0 - span / 2, s1 + span / 2):
            q = np.asarray(outer.interpolate(s % outer.length).coords[0])
            if abs(float((q - m0) @ nrm)) > V_ON_LINE * span:
                return None
    depth = float(depths.max())
    dense = np.asarray(n_poly.segmentize(0.05).exterior.coords)
    d = (dense - centre) @ nrm
    side = (dense - centre) @ u
    band = (d >= 0.2 * depth) & (d <= 0.8 * depth)
    lines = []
    for wall in (dense[band & (side < off)], dense[band & (side >= off)]):
        if len(wall) < 5:
            return depth, span, nrm, "v"
        c = wall.mean(axis=0)
        lines.append((c, np.linalg.svd(wall - c)[2][0]))
    (c0, d0), (c1, d1) = lines
    den = _cross(d0, d1)
    if abs(den) > 1e-9:
        meet = c0 + d0 * (_cross(c1 - c0, d1) / den)
        # Noisy walls can meet far off: the rounding is a line width, not a third.
        depth = min(max(depth, float((meet - centre) @ nrm)), 1.5 * depth)
    return depth, span, nrm, "v"


def _bites(outer_poly, part):
    """[(bite polygon, mouth start, mouth end)] for the regions of `outer_poly` outside
    `part`, mouths on outer_poly's boundary in its (counterclockwise) direction."""
    out = []
    bites = outer_poly.difference(part)
    for g in getattr(bites, "geoms", [bites]):
        if g.is_empty or g.geom_type != "Polygon" or g.area < 0.1:
            continue
        g = orient(g, sign=1.0)
        ring = np.asarray(g.segmentize(0.05).exterior.coords)[:-1]
        mouth = _mouth(ring, outer_poly.exterior)
        if mouth is not None:
            # Both rings run counterclockwise with the bite on their left along the mouth:
            # the bite's ring crosses the mouth in the outer ring's direction.
            out.append((g, *(np.asarray(q, float) for q in mouth)))
    return out


def _bridge(ring, m0, m1, width):
    """The closed ring with its mouth from m0 to m1 replaced by the line or circle that
    fits the ring either side of it (a `width` of outline each side). Closing with a disc
    leaves a dent at each mouth; the edge the notch was cut from continues across it."""
    n = len(ring)
    i0 = int(np.argmin(np.hypot(*(ring - m0).T)))
    i1 = int(np.argmin(np.hypot(*(ring - m1).T)))
    span = (i1 - i0) % n
    seglen = float(np.median(np.hypot(*np.diff(ring, axis=0).T))) or 0.05
    k = max(3, round(width / seglen))
    side = np.array([ring[(i0 - m) % n] for m in range(k)]
                    + [ring[(i1 + m) % n] for m in range(k)])
    inside = [(i0 + m) % n for m in range(1, span)]
    a, b = ring[i0], ring[i1]
    u = _unit(b - a)
    nrm = np.array([-u[1], u[0]])
    if np.max(np.abs((side - a) @ nrm)) <= STRAIGHT_MM:
        for q in inside:
            ring[q] = a + u * float((ring[q] - a) @ u)
        return ring
    c, r, worst = _kasa(side)
    for q in inside:
        if worst <= ARC_FIT_MM:
            ring[q] = c + _unit(ring[q] - c) * r
        else:
            ring[q] = a + u * float((ring[q] - a) @ u)
    return ring


def shape_notches(pts_mm, plan):
    """bv trace --notch-shape: notches found from a closed traced polyline (part mm,
    before fitting), for drawings whose notch walls are too short and ragged for the
    fitter. Closing the outline with a disc wider than any strip's notch fills each notch;
    the edge either side is continued across its mouth, and a filled region that is
    roughly rectangular and at least SHAPE_MIN_DEPTH_MM deep is a notch. Other filled
    regions (inside corners, dents) are emptied again. Returns (the
    un-notched outline's points, counterclockwise, without the closing point; [(mouth
    start, mouth end, depth, width, wall turn deg)])."""
    part = Polygon(pts_mm).buffer(0)
    if part.geom_type == "MultiPolygon":
        part = max(part.geoms, key=lambda g: g.area)
    r = _closing_radius(plan)
    closed = part.buffer(r, quad_segs=32).buffer(-r, quad_segs=32)
    if closed.geom_type == "MultiPolygon":
        closed = max(closed.geoms, key=lambda g: g.area)
    closed = orient(Polygon(closed.exterior), sign=1.0).segmentize(0.05)
    ring = np.asarray(closed.exterior.coords)[:-1].copy()
    for _, m0, m1 in _bites(closed, part):
        ring = _bridge(ring, m0, m1, max(math.hypot(*(m1 - m0)), 1.0))
    outer = orient(Polygon(ring).buffer(0), sign=1.0)
    if outer.geom_type == "MultiPolygon":
        outer = max(outer.geoms, key=lambda g: g.area)
    found, keep = [], [part]
    for g, m0, m1 in _bites(outer, part):
        got = _bite(g, m0, m1, outer.exterior)
        if got is not None:
            found.append((m0, m1, *got))
            keep.append(g)
    # Only notches stay filled: a filleted inside corner or a shallow dent goes back to
    # the traced line.
    filled = unary_union(keep).buffer(1e-6).buffer(-1e-6)
    if filled.geom_type == "MultiPolygon":
        filled = max(filled.geoms, key=lambda g: g.area)
    filled = orient(Polygon(filled.exterior), sign=1.0)
    return np.asarray(filled.exterior.coords)[:-1], found


DENSE_MM = 0.1  # spacing of the points a segment is judged by in _smooth_at (assumed)


def _dense(p0, after):
    """Points along a segment after p0 (segment_points), at most DENSE_MM apart: a line
    gives only its end point, which makes a far corner look nearer than the line and lets
    a circle fit three corners."""
    poly = np.vstack([np.asarray(p0, float)[None], np.asarray(after, float)])
    out = []
    for a, b in itertools.pairwise(poly):
        n = max(1, math.ceil(math.hypot(*(b - a)) / DENSE_MM))
        out.extend(a + (b - a) * (k / n) for k in range(1, n + 1))
    return np.asarray(out)


def _smooth_at(m0, m1, start, segs):
    """Rebuild the edge under a notch mouth: the fitted segments under both mouth ends and
    their neighbours, as far as one line (within STRAIGHT_MM) or one circle (ARC_FIT_MM)
    holds them all, become that one line or arc. The fitter often splits a closed mouth
    into short curves, or puts a vertex inside it; a notch needs one line or arc edge.
    Never across the outline's start. Unchanged when no line or circle fits."""
    segs = [dict(s) for s in segs]
    starts = [np.asarray(start, float)] + [np.asarray(s["to"], float) for s in segs[:-1]]
    pts = [_dense(starts[q], segment_points(tuple(starts[q]), segs[q])) for q in range(len(segs))]

    def nearest(p):
        return min(range(len(segs)), key=lambda q: float(np.min(np.hypot(*(pts[q] - p).T))))

    def fit(i, j):
        a, b = starts[i], np.asarray(segs[j]["to"], float)
        run = np.vstack([a] + pts[i: j + 1])
        u = _unit(b - a)
        if np.max(np.abs((run - a) @ np.array([-u[1], u[0]]))) <= STRAIGHT_MM:
            return {"type": "line", "to": b.tolist()}
        c, r, worst = _kasa(run)
        if worst > ARC_FIT_MM or r > 2000.0:
            return None
        ccw = _cross(b - a, c - a) > 0  # centre left of the chord: a counterclockwise arc
        _, sweep = arc_sweep(tuple(a), tuple(b), tuple(c), ccw)
        if abs(sweep) > math.pi:
            return None  # the run turns back on itself: no edge for a notch
        return {"type": "arc", "to": b.tolist(), "radius": r, "ccw": bool(ccw), "large": False}

    i, j = sorted((nearest(m0), nearest(m1)))
    if j - i > len(segs) // 2:
        return segs  # the mouth spans the outline's start
    # A mouth corner near a vertex may lie just past it: take in the neighbour.
    reach = math.hypot(*(np.asarray(m1) - np.asarray(m0)))
    if i > 0 and math.hypot(*(np.asarray(m0) - starts[i])) < reach:
        i -= 1
    if j < len(segs) - 1 and math.hypot(*(np.asarray(m1) - np.asarray(segs[j]["to"]))) < reach:
        j += 1
    if i == j and segs[i]["type"] in ("line", "arc"):
        return segs
    best = fit(i, j)
    if best is None:
        return _bridge_locally(m0, m1, start, segs, starts, pts, i, j)
    grew = True
    while grew:
        grew = False
        for ni, nj in ((i - 1, j), (i, j + 1)):
            if ni < 0 or nj >= len(segs):
                continue
            got = fit(ni, nj)
            if got is not None:
                i, j, best, grew = ni, nj, got, True
    segs[i: j + 1] = [best]
    return segs


LOCAL_MARGIN_MM = 0.5  # a local mouth edge runs this far past each mouth corner (assumed)


def _split_at(p0, seg, q):
    """Segment `seg` from p0, split at point q on it: (first part, second part)."""
    if seg["type"] == "line":
        return {"type": "line", "to": list(q)}, dict(seg)
    first = _arc_to_point(p0, seg, q)
    second = _arc_to_point(q, seg, seg["to"], centre_from=p0)
    return first, second


def _arc_to_point(a, seg, b, centre_from=None):
    """The part of arc `seg` from a to b, both on its circle."""
    c = arc_center(tuple(centre_from if centre_from is not None else a), tuple(seg["to"]),
                   seg["radius"], seg["ccw"], seg["large"])
    _, sweep = arc_sweep(tuple(a), tuple(b), c, seg["ccw"])
    return {"type": "arc", "to": list(b), "radius": seg["radius"], "ccw": seg["ccw"],
            "large": abs(sweep) > math.pi}


def _bridge_locally(m0, m1, start, segs, starts, pts, i, j):
    """Segments i..j (lines or arcs) replaced by: segment i up to LOCAL_MARGIN_MM before
    the mouth, one line or arc across the mouth fitted to the outline there, and segment j
    from LOCAL_MARGIN_MM past it. Unchanged when that fails."""
    if any(segs[q]["type"] not in ("line", "arc") for q in (i, j)):
        return segs

    def walk(q, p, back):
        """Point on segment q LOCAL_MARGIN_MM from its point nearest p, toward its start
        (back) or its end; None if that runs off the segment."""
        poly = pts[q]
        k = int(np.argmin(np.hypot(*(poly - p).T)))
        steps = poly[k::-1] if back else poly[k:]
        run = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(steps, axis=0).T))])
        hit = np.nonzero(run >= LOCAL_MARGIN_MM)[0]
        return steps[hit[0]] if len(hit) and 0 < hit[0] < len(steps) - 1 else None

    q0, q1 = walk(i, m0, True), walk(j, m1, False)
    if q0 is None or q1 is None:
        return segs
    head, _ = _split_at(starts[i], segs[i], q0)
    _, tail = _split_at(starts[j], segs[j], q1)
    k0 = int(np.argmin(np.hypot(*(pts[i] - q0).T)))
    k1 = int(np.argmin(np.hypot(*(pts[j] - q1).T)))
    run = np.vstack([pts[i][k0:]] + pts[i + 1: j] + [pts[j][: k1 + 1]])
    u = _unit(q1 - q0)
    if np.max(np.abs((run - q0) @ np.array([-u[1], u[0]]))) <= STRAIGHT_MM:
        mid = {"type": "line", "to": list(q1)}
    else:
        c, r, worst = _kasa(run)
        if worst > ARC_FIT_MM:
            return segs
        mid = {"type": "arc", "to": list(q1), "radius": r,
               "ccw": bool(_cross(q1 - q0, c - q0) > 0), "large": False}
    out = [dict(s) for s in segs]
    out[i: j + 1] = [head, mid, tail]
    return out


def notches_from_shape(outline, found, plan):
    """{"outline", "notches", "flags"} for notches from shape_notches on a fitted outline
    of the closed polyline. Widths are matched to materials as in detect_notches."""
    start, segs = outline["start"], [dict(s) for s in outline["segments"]]
    for m0, m1, *rest in found:
        segs = _smooth_at(m0, m1, start, segs)
        if rest[-1] == "v":
            segs = _line_at(m0, m1, start, segs)
    return _features(found, start, segs, plan)


def _line_at(m0, m1, start, segs):
    """A V notch is cut only from a line edge: when the mouth lies on a nearly straight
    arc (the fitter often bends a long edge slightly), that arc is split, with one line
    across the mouth (_bridge_locally). Unchanged when the outline there isn't straight
    within STRAIGHT_MM."""
    starts = [np.asarray(start, float)] + [np.asarray(s["to"], float) for s in segs[:-1]]
    pts = [_dense(starts[q], segment_points(tuple(starts[q]), segs[q])) for q in range(len(segs))]
    centre = (np.asarray(m0) + np.asarray(m1)) / 2
    k = min(range(len(segs)), key=lambda q: float(np.min(np.hypot(*(pts[q] - centre).T))))
    if segs[k]["type"] != "arc":
        return segs
    out = _bridge_locally(m0, m1, start, segs, starts, pts, k, k)
    return out if len(out) == len(segs) + 2 and out[k + 1]["type"] == "line" else segs
