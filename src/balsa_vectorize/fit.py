"""Fit a closed polyline (part mm, from the tracer) with part-model segments.

1. Resample every STEP_MM. Corners are points where the outline turns at least
   CORNER_DEG within WINDOW_MM, and turns nearly as much within that window as within
   twice it (a corner's turn is concentrated; an arc's grows with the window). Candidates
   closer than MERGE_MM are one corner; spans shorter than MIN_SPAN_MM are straight.
2. Each corner is placed where lines fitted to the straight stretches either side meet,
   skipping EXCLUDE_MM next to it, which tracing rounds off. A corner whose two lines are
   nearly parallel is dropped: it was a kink, such as a bridged break.
3. Each span between corners becomes a line, else one arc. Otherwise the longest line or
   arc anywhere in it is taken out and the rest fitted the same way; what holds no line or
   arc becomes cubic Béziers (Schneider's method, split at the worst point until they fit). A fit is accepted when it is within
   TOL_MM everywhere except short dents (bridged breaks), so they don't force extra
   segments.
"""

import math

import numpy as np
from scipy import ndimage, optimize

STEP_MM = 0.05
WINDOW_MM = 0.6
CORNER_DEG = 35.0
SHARPNESS = 0.7  # turn within WINDOW / turn within 2 x WINDOW, at least
EXCLUDE_MM = 0.4
LEAD_MM = 1.5
TOL_MM = 0.05  # how far a segment may stray from the traced line
MERGE_MM = 0.8  # corner candidates closer than this are one corner (1/16" notches: 1.6 mm)
MIN_SPAN_MM = 1.5  # spans shorter than this between corners are straight
UNTRUSTED_MM = 1.0  # outline this close to a bridged break is ignored
LEAD_SEARCH_MM = 4.0  # how far to look for trusted outline to place a corner
DENT_MM = 1.5  # longest stretch allowed out of tolerance (a bridged break)
DENT_SHARE = 0.2
BIAS_SHARE = 0.6  # a segment may stray this share of the tolerance on average (assumed)
BIAS_WINDOW_MM = 3.0
MAX_DEV_MM = 1.0
MAX_DEPTH = 8
MIN_LINE_MM = 2.0  # shortest line, inside a smooth span, worth its own segment
MIN_ARC_MM = 3.0
MAX_ARC_RADIUS_MM = 2000.0
AUTO_SPAN_MM = 8.0  # straight spans at least this long measure the drawing's wobble
AUTO_STRAIGHT_MM = 0.3  # a span straying further from its line is not a straight edge
AUTO_K = 3.0  # tolerance = AUTO_K x the wobble's RMS
AUTO_MAX_MM = 0.2
ROUND_K = 2.0  # a corner's trace may miss its sharp rounding by this many fit tolerances
LOST_PAPER_MM = 0.3  # on a scan, paper narrower than this inside a sharp point is lost (assumed)
LOST_BELOW_DEG = 30.0  # ... at points sharper than this (interior angle)
MAX_SETBACK_MM = 5.0  # a corner sits at most this far from its traced tip


def _resample(poly, step):
    p = np.asarray(poly, dtype=float)
    q = np.vstack([p, p[:1]])
    seg = np.hypot(*np.diff(q, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    n = max(8, int(s[-1] / step))
    t = np.linspace(0, s[-1], n, endpoint=False)
    return np.stack([np.interp(t, s, q[:, 0]), np.interp(t, s, q[:, 1])], axis=1), s[-1] / n


def _signed_area(p):
    q = np.roll(p, -1, axis=0)
    return 0.5 * float(np.sum(p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]))


def _turn(p, k, k2=None):
    """Turn at each point between the chords k points back and k2 (default k) ahead."""
    a = p - np.roll(p, k, axis=0)
    b = np.roll(p, -(k if k2 is None else k2), axis=0) - p
    return np.abs(np.arctan2(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0], (a * b).sum(axis=1)))


def _corner_candidates(p, step):
    k = max(2, round(WINDOW_MM / step))
    t1 = _turn(p, k)
    # Widen the window one side at a time: a corner next to another (a notch's floor) keeps
    # its turn on the side away from its neighbour, where widening both sides would reach
    # the neighbour and look like an arc.
    t2 = np.minimum(_turn(p, 2 * k, k), _turn(p, k, 2 * k))
    ok = (t1 >= math.radians(CORNER_DEG)) & (t1 >= SHARPNESS * t2)
    n = len(p)
    m = max(k, round(MERGE_MM / step))
    out = []
    for i in sorted(np.nonzero(ok)[0], key=lambda i: -t2[i]):  # strongest first
        if all(min((i - j) % n, (j - i) % n) > m for j in out):
            out.append(int(i))
    return sorted(out)


def _fit_line(pts):
    """Total least squares line: (centroid, unit direction), one trimming pass."""
    for _ in range(2):
        c = pts.mean(axis=0)
        _, _, vt = np.linalg.svd(pts - c)
        d = vt[0]
        res = np.abs((pts - c) @ np.array([-d[1], d[0]]))
        keep = res <= max(3 * np.median(res), 1e-9)
        if keep.sum() < 3 or keep.all():
            break
        pts = pts[keep]
    return c, d


def _intersect(c1, d1, c2, d2):
    m = np.array([d1, -d2]).T
    if abs(np.linalg.det(m)) < 1e-9:
        return None
    t = np.linalg.solve(m, c2 - c1)
    return c1 + t[0] * d1


def _lead(p, trust, i, direction, ex, want, limit):
    """Up to `want` trusted points walking from corner i (skipping `ex`), at most `limit`
    steps or LEAD_SEARCH_MM, whichever is nearer. None if fewer than 3."""
    n = len(p)
    reach = min(limit, round(LEAD_SEARCH_MM / STEP_MM))
    got = [(i + direction * m) % n for m in range(ex, reach) if trust[(i + direction * m) % n]]
    got = got[:want]
    return p[got] if len(got) >= 3 else None


def _sharp_gap(stroke, turn, lost=0.0):
    """How far a traced sharp corner's centreline misses the true vertex: (w/2)(1/sin(t/2)
    - 1), t the interior angle (pi - turn). The centreline rounds on an arc of radius w/2
    about the tip of the paper wedge. With `lost`: the wedge's last sliver of paper, under
    that width, is gone (a scan's blur), so its tip is a further (lost/2)/sin(t/2) back."""
    s = max(math.sin((math.pi - turn) / 2), 1e-6)
    return (stroke / 2 + lost / 2) / s - stroke / 2


def _place_corners(p, step, idx, trust, stroke=None, slack=TOL_MM):
    """Corner points, dropping kinks. Returns [(index, point)].

    Leads stop at trusted neighbouring corners only, so kinks inside a bridged break don't
    box each other in. A corner without trusted leads is kept only if it is trusted itself.
    With the stroke width known (mm), a corner whose trace misses the lines' meeting point
    by more than a sharp corner's rounding (_sharp_gap, + ROUND_K x the fit tolerance) is a
    drawn curve, such as a rib's nose, and stays one.
    """
    n = len(p)
    ex, lead = round(EXCLUDE_MM / step), round(LEAD_MM / step)
    anchors = [i for i in idx if trust[i]]
    placed = []
    for i in idx:
        others = [a for a in anchors if a != i]
        prev_gap = min(((i - a) % n for a in others), default=n)
        next_gap = min(((a - i) % n for a in others), default=n)
        before = _lead(p, trust, i, -1, ex, lead, prev_gap // 2)
        after = _lead(p, trust, i, +1, ex, lead, next_gap // 2)
        if before is None or after is None:
            if trust[i]:
                placed.append((i, p[i]))
            continue
        c1, d1 = _fit_line(before)
        c2, d2 = _fit_line(after)
        # The lines oriented with the travel: in to the corner, then out of it. A hairpin (a
        # rib's trailing edge) turns nearly 180 deg; only a small turn is a kink.
        d1 = d1 if d1 @ (before[0] - before[-1]) >= 0 else -d1
        d2 = d2 if d2 @ (after[-1] - after[0]) >= 0 else -d2
        turn = abs(math.atan2(_cross(d1, d2), float(d1 @ d2)))
        if turn < math.radians(CORNER_DEG / 2):
            continue  # nearly straight through: a kink, not a corner
        x = _intersect(c1, d1, c2, d2)
        reach = 1.0  # how far the corner may sit from its trace
        if stroke is not None and x is not None:
            near = p[[(i + m) % n for m in range(-lead, lead + 1)]]
            gap = float(np.min(np.hypot(*(near - x).T)))
            # The lost sliver matters at sharp points; at blunter corners it would only blur
            # the line between a corner and a rib's round nose.
            sharp = math.pi - turn < math.radians(LOST_BELOW_DEG)
            lost = min(LOST_PAPER_MM, stroke) if sharp else 0.0
            allowed = min(_sharp_gap(stroke, turn, lost) + ROUND_K * slack, MAX_SETBACK_MM)
            if gap > allowed:
                continue  # round: a curve, not a corner
            reach = max(reach, min(allowed + 0.5, MAX_SETBACK_MM))  # sharp points sit further
        placed.append((i, x if x is not None and np.hypot(*(x - p[i])) < reach else p[i]))
    merged = []
    for i, x in placed:
        if not any(np.hypot(*(x - y)) < MERGE_MM for _, y in merged):
            merged.append((i, x))
    return merged


def _accept(res, tol=TOL_MM, step=STEP_MM):
    """Within TOL_MM everywhere except short runs (bridged-break dents): each run at most
    DENT_MM long, all together under DENT_SHARE of the points, none beyond MAX_DEV_MM.
    `res` is signed (side of the segment). And no sag: over any BIAS_WINDOW_MM, the
    running median of the signed residuals stays within BIAS_SHARE of the tolerance (and
    at least TOL_MM). An auto tolerance is 3 x the wobble's RMS; slow wobble peaks at
    about 1.4 x RMS, so it passes, while a segment off the line's shape by more (a line
    laid over a shallow curve) doesn't. A median, so a dent shorter than half the window
    doesn't count."""
    if len(res) == 0:
        return True
    signed = np.asarray(res, dtype=float)
    res = np.abs(signed)
    win = round(BIAS_WINDOW_MM / step)
    if len(signed) > win and np.isfinite(signed).all():
        run = ndimage.median_filter(signed, size=win, mode="nearest")[win // 2: -(win // 2)]
        if np.abs(run).max() > max(BIAS_SHARE * tol, TOL_MM):
            return False
    bad = res > tol
    if not bad.any():
        return True
    if res.max() > MAX_DEV_MM or bad.mean() > DENT_SHARE:
        return False
    edges = np.flatnonzero(np.diff(np.concatenate([[0], bad.astype(int), [0]])))
    runs = edges[1::2] - edges[::2]
    return bool(runs.max() * step <= DENT_MM)


def _line_residuals(p0, p1, data):
    d = p1 - p0
    length = np.hypot(*d)
    if length < 1e-9:
        return np.hypot(*(data - p0).T)
    u = d / length
    t = np.clip((data - p0) @ u, 0, length)
    side = np.where(_cross(u, (data - p0).T) < 0, -1.0, 1.0)
    return side * np.hypot(*(data - (p0 + t[:, None] * u)).T)


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _fit_arc(p0, p1, data):
    """Arc from p0 to p1 through the data, or None. Returns (segment, residuals)."""
    if len(data) < 3:
        return None
    m, chord = (p0 + p1) / 2, p1 - p0
    half = np.hypot(*chord) / 2
    if half < 1e-6:
        return None
    nrm = np.array([-chord[1], chord[0]]) / (2 * half)

    def residuals(t):  # signed: outside the circle positive
        c = m + t * nrm
        return np.hypot(*(data - c).T) - np.hypot(*(p0 - c))

    def cost(t):
        r = np.abs(residuals(t))
        return float(np.sum(np.minimum(r, 5 * TOL_MM) ** 2))

    mid = data[len(data) // 2]
    # Circle through p0, mid, p1: centre on the bisector at t0.
    denom = 2 * ((mid - m) @ nrm)
    if abs(denom) < 1e-12:
        return None
    t0 = (np.sum((mid - m) ** 2) - half**2) / denom
    span = max(abs(t0), half)
    t = optimize.minimize_scalar(cost, bracket=(t0 - 0.1 * span, t0 + 0.1 * span)).x
    c = m + t * nrm
    r = float(np.hypot(*(p0 - c)))
    if r > 1000 * half:
        return None  # flat enough to be a line
    bulge = _cross(chord, mid - p0)
    centre_side = _cross(chord, c - p0)
    seg = {
        "type": "arc",
        "to": p1.tolist(),
        "radius": r,
        "ccw": bool(bulge < 0),
        "large": bool(np.sign(bulge) == np.sign(centre_side) and abs(centre_side) > 1e-9),
    }
    # Data must lie on this arc's side of the chord, not on the rest of the circle.
    res = residuals(t)
    res = np.where(np.sign(_cross(chord, (data - p0).T)) == np.sign(bulge), res, np.inf)
    return seg, res


def _bezier(ctrl, u):
    u = u[:, None]
    s = 1 - u
    return s**3 * ctrl[0] + 3 * s * s * u * ctrl[1] + 3 * s * u * u * ctrl[2] + u**3 * ctrl[3]


def _bezier_d(ctrl, u):
    u = u[:, None]
    s = 1 - u
    return 3 * (
        s * s * (ctrl[1] - ctrl[0]) + 2 * s * u * (ctrl[2] - ctrl[1]) + u * u * (ctrl[3] - ctrl[2])
    )


def _bezier_dd(ctrl, u):
    u = u[:, None]
    return 6 * ((1 - u) * (ctrl[2] - 2 * ctrl[1] + ctrl[0]) + u * (ctrl[3] - 2 * ctrl[2] + ctrl[1]))


def _end_tangent(p0, data):
    """Unit tangent leaving p0 into the data, from the first LEAD_MM of it."""
    near = data[np.hypot(*(data - p0).T) <= LEAD_MM]
    if len(near) < 2:
        near = data[: max(2, len(data) // 4)]
    c, d = _fit_line(np.vstack([p0, near]))
    return d if (c - p0) @ d >= 0 else -d


def _fit_cubic(p0, p1, data, t0, t1):
    pts = np.vstack([p0, data, p1])
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    u = s / s[-1]
    dist = np.hypot(*(p1 - p0))
    ctrl = None
    for _ in range(6):
        b0, b1, b2, b3 = (1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u**3
        a1, a2 = t0[None, :] * b1[:, None], t1[None, :] * b2[:, None]
        cmat = np.array([[np.sum(a1 * a1), np.sum(a1 * a2)], [np.sum(a1 * a2), np.sum(a2 * a2)]])
        tmp = pts - (p0[None, :] * (b0 + b1)[:, None] + p1[None, :] * (b2 + b3)[:, None])
        x = np.array([np.sum(a1 * tmp), np.sum(a2 * tmp)])
        try:
            al1, al2 = np.linalg.solve(cmat, x)
        except np.linalg.LinAlgError:
            al1 = al2 = dist / 3
        if al1 < 1e-6 * dist or al2 < 1e-6 * dist:
            al1 = al2 = dist / 3
        ctrl = np.array([p0, p0 + al1 * t0, p1 + al2 * t1, p1])
        diff = _bezier(ctrl, u) - pts
        d1, d2 = _bezier_d(ctrl, u), _bezier_dd(ctrl, u)
        den = (d1 * d1).sum(axis=1) + (diff * d2).sum(axis=1)
        u = np.clip(u - np.where(np.abs(den) > 1e-12, (diff * d1).sum(axis=1) / den, 0.0), 0, 1)
    off = pts - _bezier(ctrl, u)
    tan = _bezier_d(ctrl, u)
    side = np.where(tan[:, 0] * off[:, 1] - tan[:, 1] * off[:, 0] < 0, -1.0, 1.0)
    res = (side * np.hypot(*off.T))[1:-1]  # signed: left of the curve positive
    return ctrl, res


def _fit_cubics(p0, p1, data, t0, t1, tol, depth=0):
    ctrl, res = _fit_cubic(p0, p1, data, t0, t1)
    if _accept(res, tol) or depth >= MAX_DEPTH or len(data) < 8:
        return [
            {"type": "cubic", "c1": ctrl[1].tolist(), "c2": ctrl[2].tolist(), "to": p1.tolist()}
        ]
    k = int(np.argmax(np.abs(res)))
    k = min(max(k, 3), len(data) - 4)
    split = data[k]
    tc = data[k + 1] - data[k - 1]
    tc = tc / max(np.hypot(*tc), 1e-12)
    return _fit_cubics(p0, split, data[:k], t0, -tc, tol, depth + 1) + _fit_cubics(
        split, p1, data[k + 1 :], tc, t1, tol, depth + 1
    )


def _circle3(a, b, c):
    """Centre and radius of the circle through three points, or None if collinear."""
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-12:
        return None
    aa, bb, cc = a @ a, b @ b, c @ c
    ux = (aa * (b[1] - c[1]) + bb * (c[1] - a[1]) + cc * (a[1] - b[1])) / d
    uy = (aa * (c[0] - b[0]) + bb * (a[0] - c[0]) + cc * (b[0] - a[0])) / d
    centre = np.array([ux, uy])
    return centre, float(np.hypot(*(a - centre)))


def _fits(kind, pts, i, j, tol):
    if kind == "line":
        return _accept(_line_residuals(pts[i], pts[j], pts[i + 1 : j]), tol)
    circle = _circle3(pts[i], pts[(i + j) // 2], pts[j])
    if circle is None or circle[1] > MAX_ARC_RADIUS_MM:
        return False
    c, r = circle
    return _accept(np.hypot(*(pts[i + 1 : j] - c).T) - r, tol)


def _longest(kind, pts, i, tol, min_pts):
    """Largest j with pts[i..j] fitting `kind`, by doubling then bisection."""
    n = len(pts)
    if i + min_pts >= n or not _fits(kind, pts, i, i + min_pts, tol):
        return None
    lo, step = i + min_pts, min_pts
    while lo + step < n and _fits(kind, pts, i, lo + step, tol):
        lo += step
        step *= 2
    hi = min(lo + step, n)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if _fits(kind, pts, i, mid, tol):
            lo = mid
        else:
            hi = mid
    return lo


def _longest_primitive(pts, tol):
    """(i, j, kind) of the longest line or arc anywhere in pts, if long enough."""
    best = None
    stride = max(1, len(pts) // 60)
    for kind, min_mm in (("line", MIN_LINE_MM), ("arc", MIN_ARC_MM)):
        min_pts = max(3, round(min_mm / STEP_MM))
        for i in range(0, len(pts) - min_pts, stride):
            j = _longest(kind, pts, i, tol, min_pts)
            if j is not None and (best is None or j - i > best[1] - best[0]):
                best = (i, j, kind)
    return best


def _primitive(kind, pts, i, j):
    if kind == "line":
        return {"type": "line", "to": pts[j].tolist()}
    arc = _fit_arc(pts[i], pts[j], pts[i + 1 : j])
    if arc is None:
        return {"type": "line", "to": pts[j].tolist()}
    return arc[0]


def _fit_run(pts, tol, depth=0):
    """Segments from pts[0] to pts[-1] through the points between."""
    p0, p1, data = pts[0], pts[-1], pts[1:-1]
    if _accept(_line_residuals(p0, p1, data), tol):
        return [{"type": "line", "to": p1.tolist()}]
    arc = _fit_arc(p0, p1, data)
    if arc is not None and _accept(arc[1], tol):
        return [arc[0]]
    if len(data) < 4:
        return [{"type": "line", "to": p1.tolist()}]
    best = _longest_primitive(pts, tol) if depth < MAX_DEPTH else None
    if best is None:
        return _fit_cubics(p0, p1, data, _end_tangent(p0, data), _end_tangent(p1, data[::-1]), tol)
    i, j, kind = best
    left = _fit_run(pts[: i + 1], tol, depth + 1) if i > 0 else []
    right = _fit_run(pts[j:], tol, depth + 1) if j < len(pts) - 1 else []
    return left + [_primitive(kind, pts, i, j)] + right


def _prepare(poly, untrusted):
    p, step = _resample(poly, STEP_MM)
    if _signed_area(p) < 0:
        p = p[::-1].copy()
    trust = np.ones(len(p), dtype=bool)
    for q in untrusted:
        trust &= np.hypot(*(p - np.asarray(q, float)).T) > UNTRUSTED_MM
    return p, step, trust


def drawing_tolerance(poly, untrusted=()):
    """Fit tolerance for this drawing, mm: AUTO_K times the RMS distance of its straight
    edges (spans between corners, at least AUTO_SPAN_MM, within AUTO_STRAIGHT_MM of one
    line) from their lines, kept within [TOL_MM, AUTO_MAX_MM]. A hand-drawn or worn line
    wanders; a segment may stray as far. No straight edge: TOL_MM."""
    p, step, trust = _prepare(poly, untrusted)
    n = len(p)
    corners = _place_corners(p, step, _corner_candidates(p, step), trust)
    ex = round(EXCLUDE_MM / step)
    residuals = []
    for j, (i, _) in enumerate(corners):
        gap = (corners[(j + 1) % len(corners)][0] - i) % n or n
        if gap * step < AUTO_SPAN_MM:
            continue
        idx = [(i + m) % n for m in range(ex, gap - ex)]
        q = p[[k for k in idx if trust[k]]]
        if len(q) < 3:
            continue
        c, d = _fit_line(q)
        r = (q - c) @ np.array([-d[1], d[0]])
        if np.abs(r).max() <= AUTO_STRAIGHT_MM:
            residuals.append(r)
    if not residuals:
        return TOL_MM
    rms = float(np.sqrt(np.mean(np.concatenate(residuals) ** 2)))
    return min(max(AUTO_K * rms, TOL_MM), AUTO_MAX_MM)


def gap_flags(poly, bridges):
    """Flags for bridged gaps where the outline turns: the trusted outline LEAD_MM either
    side of the gap's untrusted zone points in directions more than CORNER_DEG / 2 apart.
    A corner or a notch may hide in such a gap; its shape there is the tracer's guess."""
    bridges = [np.asarray(b, float) for b in bridges if len(b)]
    p, step, trust = _prepare(poly, [q for b in bridges for q in b])
    n, lead = len(p), round(LEAD_MM / step)
    flags, seen = [], []
    for b in bridges:
        centre = b.mean(axis=0)
        if any(np.hypot(*(centre - c)) < 0.1 for c in seen):
            continue  # the tracer can report one bridge twice, once from each end
        seen.append(centre)
        k = int(np.argmin(np.hypot(*(p - centre).T)))
        i0, i1 = k, k
        while not trust[i0 % n] and k - i0 < n:
            i0 -= 1
        while not trust[i1 % n] and i1 - k < n:
            i1 += 1
        before = p[[(i0 - m) % n for m in range(lead)][::-1]]
        after = p[[(i1 + m) % n for m in range(lead)]]
        d0, d1 = before[-1] - before[0], after[-1] - after[0]
        angle = math.degrees(abs(math.atan2(_cross(d0, d1), float(d0 @ d1))))
        if angle > CORNER_DEG / 2:
            flags.append(
                f"gap at {np.round(centre, 1).tolist()} where the outline turns {angle:.0f} deg: "
                "shape there is the tracer's guess (a corner or notch may hide in it)"
            )
    return flags


def fit_outline(poly, tol=TOL_MM, untrusted=(), stroke_mm=None):
    """Closed polyline in part mm -> {"start": [x, y], "segments": [...]}, counterclockwise.
    `tol`: how far a fitted segment may stray from the polyline, mm. `untrusted`: points
    (mm) the tracer drew itself, such as bridged breaks; outline within UNTRUSTED_MM of
    them is not used to fit or to place corners. `stroke_mm`: the drawn line width; with
    it, round noses stay curves (_place_corners)."""
    p, step, trust = _prepare(poly, untrusted)
    n = len(p)
    corners = _place_corners(p, step, _corner_candidates(p, step), trust, stroke_mm, tol)
    if not corners:
        corners = [(0, p[0]), (n // 2, p[n // 2])]  # smooth closed curve: two spans
        ex = 0
    else:
        ex = round(EXCLUDE_MM / step)
    segments = []
    for j, (i, pt) in enumerate(corners):
        i2, pt2 = corners[(j + 1) % len(corners)]
        gap = (i2 - i) % n or n
        idx = [(i + m) % n for m in range(ex, gap - ex + 1)]
        idx = [q for q in idx if trust[q]] or idx
        if gap * step < MIN_SPAN_MM:
            segments.append({"type": "line", "to": np.asarray(pt2, float).tolist()})
            continue
        pts = np.vstack([pt, p[idx], pt2])
        segments += _fit_run(pts, tol)
    start = np.asarray(corners[0][1], float).tolist()
    segments[-1]["to"] = start
    return {"start": start, "segments": segments}
