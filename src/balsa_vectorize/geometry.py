"""Part outlines (part-model.md): segment maths and flattening to polylines, in mm."""

import math

# Flattening: largest gap between a curve and its chords, mm. Far below a 300 dpi pixel
# (0.085 mm) and below anything a laser cuts.
TOL_MM = 0.001


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def cubic_point(p0, c1, c2, p3, t):
    s = 1 - t
    return (
        s**3 * p0[0] + 3 * s * s * t * c1[0] + 3 * s * t * t * c2[0] + t**3 * p3[0],
        s**3 * p0[1] + 3 * s * s * t * c1[1] + 3 * s * t * t * c2[1] + t**3 * p3[1],
    )


def arc_center(p0, p1, radius, ccw, large):
    """Centre of the circle through p0 and p1, with SVG sweep/large-arc meaning."""
    half = _dist(p0, p1) / 2
    if half == 0:
        raise ValueError("arc end point equals its start")
    if radius < half - 1e-9:
        raise ValueError(f"arc radius {radius} is shorter than half its chord {half}")
    h = math.sqrt(max(radius * radius - half * half, 0.0))
    ux, uy = (p1[0] - p0[0]) / (2 * half), (p1[1] - p0[1]) / (2 * half)
    side = 1 if ccw != large else -1  # minor CCW arc: centre left of the chord
    m = _lerp(p0, p1, 0.5)
    return (m[0] - side * h * uy, m[1] + side * h * ux)


def arc_sweep(p0, p1, center, ccw):
    a0 = math.atan2(p0[1] - center[1], p0[0] - center[0])
    a1 = math.atan2(p1[1] - center[1], p1[0] - center[0])
    if ccw:
        return a0, (a1 - a0) % (2 * math.pi) or 2 * math.pi
    return a0, -((a0 - a1) % (2 * math.pi) or 2 * math.pi)


def segment_points(p0, seg):
    """Points along one segment after p0, ending exactly at seg['to']."""
    end = tuple(seg["to"])
    kind = seg["type"]
    if kind == "line":
        return [end]
    if kind == "cubic":
        c1, c2 = tuple(seg["c1"]), tuple(seg["c2"])
        # |B''| <= 6 L with L the larger second difference of the control points, and a chord
        # over a t-step h strays at most h^2/8 * |B''|: n = sqrt(0.75 L / tol) steps.
        second = max(
            math.hypot(p0[0] - 2 * c1[0] + c2[0], p0[1] - 2 * c1[1] + c2[1]),
            math.hypot(c1[0] - 2 * c2[0] + end[0], c1[1] - 2 * c2[1] + end[1]),
        )
        n = max(8, math.ceil(math.sqrt(0.75 * second / TOL_MM)))
        return [cubic_point(p0, c1, c2, end, i / n) for i in range(1, n)] + [end]
    if kind == "arc":
        r = seg["radius"]
        c = arc_center(p0, end, r, seg["ccw"], seg.get("large", False))
        a0, sweep = arc_sweep(p0, end, c, seg["ccw"])
        # A chord of angle a strays r(1 - cos(a/2)) from the arc.
        n = max(8, math.ceil(abs(sweep) / (2 * math.acos(max(-1.0, 1 - TOL_MM / r)))))
        pts = [
            (c[0] + r * math.cos(a0 + sweep * i / n), c[1] + r * math.sin(a0 + sweep * i / n))
            for i in range(1, n)
        ]
        return pts + [end]
    raise ValueError(f"unknown segment type {kind!r}")


def flatten(start, segments):
    """Closed outline as a polyline; the first point is not repeated at the end."""
    pts = [tuple(start)]
    for seg in segments:
        pts += segment_points(pts[-1], seg)
    if _dist(pts[-1], pts[0]) > 1e-9:
        raise ValueError("outline is not closed: last segment does not end at start")
    return pts[:-1]


def edge_length(p0, seg):
    """Length of a line or arc edge starting at p0."""
    if seg["type"] == "line":
        return _dist(p0, seg["to"])
    if seg["type"] == "arc":
        c = arc_center(p0, tuple(seg["to"]), seg["radius"], seg["ccw"], seg["large"])
        return abs(arc_sweep(p0, tuple(seg["to"]), c, seg["ccw"])[1]) * seg["radius"]
    raise ValueError(f"notches sit on line or arc edges, not on a {seg['type']}")


def edge_frame(p0, seg, s):
    """Point at arc length s along a line or arc edge from p0, with the unit direction of
    travel there and the inward normal (left of travel on a CCW outline)."""
    if seg["type"] == "line":
        end = tuple(seg["to"])
        length = _dist(p0, end)
        t = ((end[0] - p0[0]) / length, (end[1] - p0[1]) / length)
        point = (p0[0] + t[0] * s, p0[1] + t[1] * s)
    elif seg["type"] == "arc":
        r = seg["radius"]
        c = arc_center(p0, tuple(seg["to"]), r, seg["ccw"], seg["large"])
        a0, sweep = arc_sweep(p0, tuple(seg["to"]), c, seg["ccw"])
        sign = 1.0 if sweep > 0 else -1.0
        a = a0 + sign * s / r
        point = (c[0] + r * math.cos(a), c[1] + r * math.sin(a))
        t = (-sign * math.sin(a), sign * math.cos(a))
    else:
        raise ValueError(f"notches sit on line or arc edges, not on a {seg['type']}")
    return point, t, (-t[1], t[0])


def _arc_to(p0, end, seg):
    """The part of arc `seg` (which passes through p0) from p0 to `end`."""
    r = seg["radius"]
    c = arc_center(p0, tuple(seg["to"]), r, seg["ccw"], seg["large"])
    _, sweep = arc_sweep(p0, end, c, seg["ccw"])
    return {"type": "arc", "to": list(end), "radius": r, "ccw": seg["ccw"], "large": abs(sweep) > math.pi}


def _turn(v, deg):
    a = math.radians(deg)
    return (math.cos(a) * v[0] - math.sin(a) * v[1], math.sin(a) * v[0] + math.cos(a) * v[1])


def cut_notches(start, segments, notches):
    """Segments with notches cut in. Each notch is (edge index, position_mm, depth_mm,
    width_mm[, angle_deg[, shape]]), shape "rect" (default) or "v": a V's walls run from
    the mouth corners to an apex `depth` in from the edge's centre point (line edges only,
    walls not turned).

    Notches sit on line or arc edges (part-model.md); the inside is left of travel (CCW).
    The cut is a rectangle square to the edge at the notch's centre: walls along the
    inward normal there, floor `depth` in from the edge's centre point; with angle_deg the
    walls turn that far counterclockwise from the normal. The mouth corners are where the
    walls meet the edge.
    """
    by_edge = {}
    for edge, pos, depth, width, *more in notches:
        angle = more[0] if more else 0.0
        shape = more[1] if len(more) > 1 else "rect"
        by_edge.setdefault(edge, []).append((pos, depth, width, angle, shape))
    out = []
    p0 = tuple(start)
    for i, seg in enumerate(segments):
        end = tuple(seg["to"])
        if i not in by_edge:
            out.append(seg)
            p0 = end
            continue
        length = edge_length(p0, seg)
        last = 0.0
        here = p0
        spill_end = False
        edge_notches = sorted(by_edge[i])
        for k, (pos, depth, width, angle, shape) in enumerate(edge_notches):
            m, t, n = edge_frame(p0, seg, pos)
            if shape not in ("rect", "v"):
                raise ValueError(f"notch at {pos} mm on edge {i}: shape {shape!r}, not rect or v")
            if shape == "v" and (seg["type"] != "line" or angle):
                raise ValueError(f"V notch at {pos} mm on edge {i}: only on a line edge, walls "
                                 "not turned")
            if shape == "v" and not (width / 2 <= pos <= edge_length(p0, seg) - width / 2):
                raise ValueError(f"V notch at {pos} mm on edge {i} runs off the edge")
            if abs(angle) >= 80.0:
                raise ValueError(f"notch at {pos} mm on edge {i}: walls turned {angle} deg, "
                                 "under 80 either way")
            if angle:
                t, n = _turn(t, angle), _turn(n, angle)
            # Along a line edge the mouth spans width / cos(angle); near enough on an arc
            # for the overlap and spill checks.
            half = width / 2 / math.cos(math.radians(angle))
            a, b = pos - half, pos + half
            spill_a = a < 0 and k == 0
            spill_b = b > length and k == len(edge_notches) - 1
            if a < last and not spill_a or b > length and not spill_b:
                raise ValueError(f"notch at {pos} mm on edge {i} overlaps or runs off the edge")
            if (spill_a or spill_b) and seg["type"] != "line":
                raise ValueError(f"notch at {pos} mm on edge {i} runs off the edge (an arc)")
            if spill_a:
                # A notch wider than its edge (a mouth at a kink): its wall cuts back into
                # the edge before, which must be a line, and not across the outline's start.
                prev_start = tuple(out[-2]["to"]) if len(out) >= 2 else tuple(start)
                prev = out[-1] if i > 0 else None
                if prev is None or prev["type"] not in ("line", "arc"):
                    raise ValueError(f"notch at {pos} mm on edge {i} runs off the edge")
                ma = _wall_meets(prev_start, prev, m, t, n, -width / 2, width)
                if ma is None:
                    raise ValueError(f"notch at {pos} mm on edge {i} runs off the edge")
                out[-1] = (
                    {"type": "line", "to": list(ma)} if prev["type"] == "line"
                    else _arc_to(prev_start, ma, prev)
                )
            elif seg["type"] == "line":
                ma = _wall_meets_line(m, t, n, -width / 2, p0, end)
            else:
                ma = _wall_meets_arc(p0, seg, m, t, n, -width / 2)
            if spill_b:
                nxt = segments[i + 1] if i + 1 < len(segments) else None
                if nxt is None or nxt["type"] not in ("line", "arc"):
                    raise ValueError(f"notch at {pos} mm on edge {i} runs off the edge")
                mb = _wall_meets(end, nxt, m, t, n, width / 2, width)
                if mb is None:
                    raise ValueError(f"notch at {pos} mm on edge {i} runs off the edge")
                spill_end = True
            elif seg["type"] == "line":
                mb = _wall_meets_line(m, t, n, width / 2, p0, end)
            else:
                mb = _wall_meets_arc(p0, seg, m, t, n, width / 2)
            if shape == "v":  # one floor point: the apex
                if spill_a or spill_b:
                    raise ValueError(f"V notch at {pos} mm on edge {i} runs off the edge")
                fa = fb = (m[0] + n[0] * depth, m[1] + n[1] * depth)
            else:
                fa = (m[0] - t[0] * width / 2 + n[0] * depth,
                      m[1] - t[1] * width / 2 + n[1] * depth)
                fb = (m[0] + t[0] * width / 2 + n[0] * depth,
                      m[1] + t[1] * width / 2 + n[1] * depth)
            if not spill_a:
                out.append(
                    {"type": "line", "to": list(ma)} if seg["type"] == "line"
                    else _arc_to(here, ma, seg)
                )
            out += [{"type": "line", "to": list(fa)}]
            if fb != fa:
                out += [{"type": "line", "to": list(fb)}]
            out += [{"type": "line", "to": list(mb)}]
            last, here = b, mb
        if not spill_end:
            out.append(
                {"type": "line", "to": list(end)} if seg["type"] == "line"
                else _arc_to(here, end, seg)
            )
        p0 = end
    return out


def _wall_meets(p0, seg, m, t, n, offset, width):
    """Where a notch wall meets the neighbouring line or arc `seg` (starting at p0), within
    one notch width of the joint; None if it misses."""
    if seg["type"] == "line":
        return _wall_meets_line(m, t, n, offset, p0, tuple(seg["to"]))
    try:
        hit = _wall_meets_arc(p0, seg, m, t, n, offset)
    except ValueError:
        return None
    joint = p0 if offset > 0 else tuple(seg["to"])
    return hit if _dist(hit, joint) <= width else None


def _wall_meets_line(m, t, n, offset, a, b):
    """Where the wall through m + offset * t, along n, crosses the segment a-b; None if it
    misses it."""
    q = (m[0] + t[0] * offset, m[1] + t[1] * offset)
    d = (b[0] - a[0], b[1] - a[1])
    den = n[0] * d[1] - n[1] * d[0]
    if abs(den) < 1e-12:
        return None
    # q + k n = a + s d
    s = (n[0] * (q[1] - a[1]) - n[1] * (q[0] - a[0])) / den
    if not -1e-9 <= s <= 1 + 1e-9:
        return None
    return (a[0] + s * d[0], a[1] + s * d[1])


def _wall_meets_arc(p0, seg, m, t, n, offset):
    """Where the wall through m + offset * t, along n, crosses the arc nearest the edge."""
    r = seg["radius"]
    c = arc_center(p0, tuple(seg["to"]), r, seg["ccw"], seg["large"])
    q = (m[0] + t[0] * offset - c[0], m[1] + t[1] * offset - c[1])
    # |q + k n| = r, the root nearest k = 0.
    b = q[0] * n[0] + q[1] * n[1]
    disc = b * b - (q[0] ** 2 + q[1] ** 2 - r * r)
    if disc < 0:
        raise ValueError("notch wider than its arc")
    k = min((-b + math.sqrt(disc), -b - math.sqrt(disc)), key=abs)
    return (q[0] + k * n[0] + c[0], q[1] + k * n[1] + c[1])


def bbox(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)
