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


def measure_line(sheet, box_px):
    sheet = Path(sheet)
    if not sheet.is_file():
        raise MeasureError("not_found", f"no such file: {sheet}")
    img = Image.open(sheet).convert("L")
    w, h = img.size
    u0, v0, u1, v1 = (int(round(x)) for x in box_px)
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
