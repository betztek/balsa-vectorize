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


def cut_notches(start, segments, notches):
    """Segments with notches cut in. Each notch is (edge index, position_mm, depth_mm, width_mm).

    Notches sit on line edges only (part-model.md); the inside is left of travel (CCW).
    """
    by_edge = {}
    for edge, pos, depth, width in notches:
        by_edge.setdefault(edge, []).append((pos, depth, width))
    out = []
    p0 = tuple(start)
    for i, seg in enumerate(segments):
        end = tuple(seg["to"])
        if i not in by_edge:
            out.append(seg)
            p0 = end
            continue
        if seg["type"] != "line":
            raise ValueError(f"notch on edge {i}: only line edges take notches, not {seg['type']}")
        length = _dist(p0, end)
        ux, uy = (end[0] - p0[0]) / length, (end[1] - p0[1]) / length
        nx, ny = -uy, ux  # inward normal for a CCW outline
        last = 0.0
        for pos, depth, width in sorted(by_edge[i]):
            a, b = pos - width / 2, pos + width / 2
            if a < last or b > length:
                raise ValueError(f"notch at {pos} mm on edge {i} overlaps or runs off the edge")
            ma = (p0[0] + ux * a, p0[1] + uy * a)
            mb = (p0[0] + ux * b, p0[1] + uy * b)
            out += [
                {"type": "line", "to": list(ma)},
                {"type": "line", "to": [ma[0] + nx * depth, ma[1] + ny * depth]},
                {"type": "line", "to": [mb[0] + nx * depth, mb[1] + ny * depth]},
                {"type": "line", "to": list(mb)},
            ]
            last = b
        out.append({"type": "line", "to": list(end)})
        p0 = end
    return out


def bbox(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)
