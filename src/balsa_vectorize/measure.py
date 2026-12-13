"""Measure one drawn straight line inside a box on a sheet image.

Dark pixels (Otsu threshold within the box) are fitted with a principal-axis line, then
refitted using only pixels near that line, so specks and stray marks drop out. Pixel
coordinates follow part-model.md → Sheet pixels (pixel centres at i + 0.5).
"""

import math
from pathlib import Path

from PIL import Image

MIN_CONTRAST = 40  # grey levels between darkest and lightest pixel in the box (assumed)
MIN_PIXELS = 10


class MeasureError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _otsu(hist):
    total = sum(hist)
    sum_all = sum(i * h for i, h in enumerate(hist))
    w0 = sum0 = 0
    best, best_t = -1.0, 128
    for t in range(256):
        w0 += hist[t]
        if w0 == 0:
            continue
        w1 = total - w0
        if w1 == 0:
            break
        sum0 += t * hist[t]
        m0, m1 = sum0 / w0, (sum_all - sum0) / w1
        between = w0 * w1 * (m0 - m1) ** 2
        if between > best:
            best, best_t = between, t
    return best_t


def _fit(points):
    n = len(points)
    mu = sum(p[0] for p in points) / n
    mv = sum(p[1] for p in points) / n
    suu = sum((p[0] - mu) ** 2 for p in points) / n
    svv = sum((p[1] - mv) ** 2 for p in points) / n
    suv = sum((p[0] - mu) * (p[1] - mv) for p in points) / n
    theta = 0.5 * math.atan2(2 * suv, suu - svv)  # principal axis
    return (mu, mv), (math.cos(theta), math.sin(theta))


def _dark_pixels(sheet, box_px):
    sheet = Path(sheet)
    if not sheet.is_file():
        raise MeasureError("not_found", f"no such file: {sheet}")
    img = Image.open(sheet).convert("L")
    w, h = img.size
    u0, v0, u1, v1 = (round(x) for x in box_px)
    u0, v0, u1, v1 = max(u0, 0), max(v0, 0), min(u1, w), min(v1, h)
    if u1 <= u0 or v1 <= v0:
        raise MeasureError("bad_box", f"box {box_px} misses the {w} x {h} px sheet")
    region = img.crop((u0, v0, u1, v1))
    rw = u1 - u0
    data = region.tobytes()
    if max(data) - min(data) < MIN_CONTRAST:
        raise MeasureError("no_line", f"box {box_px} holds no dark line (no contrast)")
    t = _otsu(region.histogram())
    dark = [(u0 + i % rw + 0.5, v0 + i // rw + 0.5) for i, val in enumerate(data) if val <= t]
    if len(dark) < MIN_PIXELS:
        raise MeasureError("no_line", f"box {box_px} holds under {MIN_PIXELS} dark pixels")
    return sheet, [u0, v0, u1, v1], t, dark


def measure_line(sheet, box_px):
    sheet, box, t, dark = _dark_pixels(sheet, box_px)
    u0, v0, u1, v1 = box
    pts = dark
    band = None
    for _ in range(3):
        (mu, mv), (du, dv) = _fit(pts)
        offs = [(p[0] - mu) * -dv + (p[1] - mv) * du for p in dark]
        along = [(p[0] - mu) * du + (p[1] - mv) * dv for p in dark]
        if band is None:
            length0 = max(along) - min(along)
            band = max(3.0, 3.0 * len(dark) / max(length0, 1.0))
        keep = [i for i, o in enumerate(offs) if abs(o) <= band]
        if len(keep) < MIN_PIXELS:
            raise MeasureError("no_line", f"box {box_px}: no straight line found")
        pts = [dark[i] for i in keep]
        inl_along = [along[i] for i in keep]
        length = max(inl_along) - min(inl_along)
        band = max(3.0, 1.5 * len(pts) / max(length, 1.0))

    (mu, mv), (du, dv) = _fit(pts)
    along = [(p[0] - mu) * du + (p[1] - mv) * dv for p in pts]
    offs = [(p[0] - mu) * -dv + (p[1] - mv) * du for p in pts]
    tmin, tmax = min(along), max(along)
    length = tmax - tmin
    angle = math.degrees(math.atan2(dv, du))
    if angle <= -90:
        angle += 180
    elif angle > 90:
        angle -= 180
    skew = angle if abs(angle) <= 45 else angle - math.copysign(90, angle)
    flags = []
    thickness = len(pts) / max(length, 1.0)
    rms = math.sqrt(sum(o * o for o in offs) / len(offs))
    if rms > thickness:  # wider spread than a line of this thickness should have
        flags.append("dark pixels spread wider than one line; box may hold several marks")
    return {
        "sheet": str(sheet),
        "box_px": [u0, v0, u1, v1],
        "p0_px": [mu + tmin * du, mv + tmin * dv],
        "p1_px": [mu + tmax * du, mv + tmax * dv],
        "length_px": length,
        "angle_deg": angle,
        "skew_deg": skew,
        "thickness_px": thickness,
        "rms_offset_px": rms,
        "dark_px": len(dark),
        "outliers_px": len(dark) - len(pts),
        "threshold": t,
        "flags": flags,
    }


def _fit_ellipse(points):
    """Axis-aligned ellipse A·u² + C·v² + D·u + E·v = 1 by least squares (centred, scaled)."""
    n = len(points)
    cu = sum(p[0] for p in points) / n
    cv = sum(p[1] for p in points) / n
    k = max(max(abs(p[0] - cu), abs(p[1] - cv)) for p in points) or 1.0
    rows = [((p[0] - cu) / k, (p[1] - cv) / k) for p in points]
    feats = [(x * x, y * y, x, y) for x, y in rows]
    ata = [[sum(f[i] * f[j] for f in feats) for j in range(4)] for i in range(4)]
    atb = [sum(f[i] for f in feats) for i in range(4)]
    a, c, d, e = _solve(ata, atb)
    if a <= 0 or c <= 0:
        raise MeasureError("no_circle", "dark pixels don't form an ellipse")
    xc, yc = -d / (2 * a), -e / (2 * c)
    g = 1 + a * xc * xc + c * yc * yc
    return (cu + xc * k, cv + yc * k), (math.sqrt(g / a) * k, math.sqrt(g / c) * k)


def _solve(m, b):
    """Gaussian elimination with partial pivoting for a small dense system."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(m)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-12:
            raise MeasureError("no_circle", "dark pixels don't form an ellipse")
        m[col], m[piv] = m[piv], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            for cc in range(col, n + 1):
                m[r][cc] -= f * m[col][cc]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][cc] * x[cc] for cc in range(r + 1, n))) / m[r][r]
    return x


def _offsets(points, centre, axes):
    (uc, vc), (a, b) = centre, axes
    mean_r = (a + b) / 2
    return [(math.hypot((p[0] - uc) / a, (p[1] - vc) / b) - 1) * mean_r for p in points]


def measure_circle(sheet, box_px, diameter_mm=None, edge="center", label="circle"):
    """Fit the rim of a drawn circle: centre, centre-line semi-axes (u, v), line thickness.

    Starts from the outermost dark pixel of each row and column (the rim's outside, so
    spokes and hubs inside don't count), then refits on dark pixels near that ellipse.
    """
    sheet, box, t, dark = _dark_pixels(sheet, box_px)
    rows, cols = {}, {}
    for p in dark:
        lo, hi = rows.get(p[1], (p, p))
        rows[p[1]] = (min(lo, p), max(hi, p))
        lo, hi = cols.get(p[0], (p, p, ))
        cols[p[0]] = (min(lo, p, key=lambda q: q[1]), max(hi, p, key=lambda q: q[1]))
    outer = [q for pair in rows.values() for q in pair] + [q for pair in cols.values()
                                                            for q in pair]
    centre, axes = _fit_ellipse(outer)
    band = max(3.0, 0.08 * (axes[0] + axes[1]) / 2)
    pts = dark
    for _ in range(4):
        offs = _offsets(dark, centre, axes)
        pts = [p for p, o in zip(dark, offs) if -2 * band <= o <= band]
        if len(pts) < MIN_PIXELS:
            raise MeasureError("no_circle", f"box {box_px}: no circle found")
        centre, axes = _fit_ellipse(pts)
        perimeter = math.pi * (axes[0] + axes[1])
        thickness = len(pts) / perimeter
        band = max(2.0, 1.5 * thickness)
        # keep the band centred on the line from now on
        offs = _offsets(dark, centre, axes)
        pts = [p for p, o in zip(dark, offs) if abs(o) <= band]
        centre, axes = _fit_ellipse(pts)
    offs = _offsets(pts, centre, axes)
    thickness = len(pts) / (math.pi * (axes[0] + axes[1]))
    rms = math.sqrt(sum(o * o for o in offs) / len(offs))
    outer_axes = [axes[0] + thickness / 2, axes[1] + thickness / 2]
    out = {
        "sheet": str(sheet),
        "box_px": box,
        "centre_px": list(centre),
        "semi_axes_px": list(axes),
        "outer_semi_axes_px": outer_axes,
        "thickness_px": thickness,
        "rms_offset_px": rms,
        "rim_px": len(pts),
        "dark_px": len(dark),
        "threshold": t,
        "flags": [],
    }
    if rms > thickness:
        out["flags"].append("rim pixels spread wider than one line; check the box")
    if diameter_mm is not None:
        if edge not in ("center", "outer"):
            raise MeasureError("bad_edge", f"edge must be center or outer, not {edge!r}")
        a, b = outer_axes if edge == "outer" else axes
        uc, vc = centre
        out["edge"] = edge
        out["references"] = [
            {"label": f"{label} (u diameter)", "expected_mm": diameter_mm,
             "p0_px": [uc - a, vc], "p1_px": [uc + a, vc]},
            {"label": f"{label} (v diameter)", "expected_mm": diameter_mm,
             "p0_px": [uc, vc - b], "p1_px": [uc, vc + b]},
        ]
    return out
