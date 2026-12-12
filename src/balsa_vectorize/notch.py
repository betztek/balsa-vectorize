"""Notch detector: a fitted outline -> the outline without notches, plus `notch` features.

A notch is three near-straight segments in a row: a wall going in along the edge's inward
normal, a floor along the edge, and a wall coming back out. The three are replaced by the
mouth (a line across the opening), and that line merges with collinear neighbours into one
edge. The measured width is matched to a material's thickness (or width: `across`) plus
fit; a notch matching no material keeps `mates: null`, its `measured_width_mm` and a flag,
so a person decides. Widths are never stored for matched notches (part-model.md).
"""

import math

import numpy as np

from balsa_vectorize.geometry import segment_points
from balsa_vectorize.part import fit_for

ANGLE_TOL_DEG = 12.0  # walls and floor against the edge's normal and direction
STRAIGHT_MM = 0.1  # a segment straying less than this from its chord counts as straight
WIDTH_TOL_MM = 0.15  # measured notch width vs material + fit
DEPTH_RATIO = 0.6  # the shorter wall is at least this share of the longer
COLLINEAR_DEG = 2.0
COLLINEAR_MM = 0.05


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
    """(material id, across) whose computed width is nearest the measured one, or None."""
    best = None
    for m in plan["materials"]:
        fit = fit_for(m["id"], plan)["fit_mm"]
        options = [("thickness", m.get("measured_thickness_mm") or m["nominal_thickness_mm"])]
        if m.get("width_mm"):
            options.append(("width", m.get("measured_width_mm") or m["width_mm"]))
        for across, size in options:
            err = abs(size + fit - width)
            if err <= WIDTH_TOL_MM and (best is None or err < best[0] - 1e-9):
                best = (err, m["id"], across)
    return None if best is None else best[1:]


def _find(outline):
    """Notches as (first segment index, mouth start, mouth end, depth, width)."""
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
        if (
            _angle(w_in, nrm) > ANGLE_TOL_DEG
            or _angle(floor, u) > ANGLE_TOL_DEG
            or _angle(w_out, -nrm) > ANGLE_TOL_DEG
        ):
            continue
        d_in = float((ends[0][1] - m0) @ nrm)
        d_out = float((ends[2][0] - m1) @ nrm)
        if min(d_in, d_out) <= 0 or min(d_in, d_out) < DEPTH_RATIO * max(d_in, d_out):
            continue
        floor_mid = (ends[1][0] + ends[1][1]) / 2
        depth = float((floor_mid - m0) @ nrm)
        width = float(np.hypot(*(m1 - m0)))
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


def detect_notches(outline, plan):
    """{"outline": un-notched outline, "notches": [notch features], "flags": [...]}"""
    segs = outline["segments"]
    found = _find(outline)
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
    starts = [np.asarray(start, float)] + [np.asarray(s["to"], float) for s in new[:-1]]

    notches, flags = [], []
    for _, m0, m1, depth, width in found:
        centre = (m0 + m1) / 2
        edge, pos = None, None
        for k, s in enumerate(new):
            if s["type"] != "line":
                continue
            a, b = starts[k], np.asarray(s["to"], float)
            u = _unit(b - a)
            t = float((centre - a) @ u)
            if -1e-6 <= t <= math.hypot(*(b - a)) + 1e-6 and abs(_cross(u, centre - a)) < 0.05:
                edge, pos = k, t
                break
        if edge is None:
            flags.append(f"notch at {centre.round(2).tolist()} sits on no straight edge")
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
        notches.append(notch)
    return {"outline": {"start": start, "segments": new}, "notches": notches, "flags": flags}


def _cross(a, b):
    return float(a[0] * b[1] - a[1] * b[0])
