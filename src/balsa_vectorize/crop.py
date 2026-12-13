"""Crop a sheet region, resampled to square pixels in paper mm (part-model.md → Calibration).

paper mm = diag(sx, sy) · R(−rotation) · sheet px. The crop is axis-aligned in paper mm and
covers the paper-mm bounding box of the requested sheet-px box.
"""

import math
from pathlib import Path

from PIL import Image

from balsa_vectorize import __version__


class CropError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _sheet_to_paper(mm_per_px, rotation_deg):
    sx, sy = mm_per_px
    t = math.radians(rotation_deg)
    c, s = math.cos(t), math.sin(t)
    # S · R(−t): R(−t) = [[c, s], [−s, c]]
    return [[sx * c, sx * s, 0.0], [-sy * s, sy * c, 0.0]]


def _apply(m, p):
    return (m[0][0] * p[0] + m[0][1] * p[1] + m[0][2],
            m[1][0] * p[0] + m[1][1] * p[1] + m[1][2])


def crop(sheet, box_px, mm_per_px, out, rotation_deg=0.0, out_mm_per_px=None):
    sheet = Path(sheet)
    if not sheet.is_file():
        raise CropError("not_found", f"no such file: {sheet}")
    img = Image.open(sheet)
    if img.mode not in ("L", "RGB"):
        img = img.convert("RGB" if "RGB" in img.mode or img.mode == "P" else "L")
    w, h = img.size

    u0, v0, u1, v1 = box_px
    if u1 <= u0 or v1 <= v0:
        raise CropError("bad_box", f"box {box_px} is empty")
    cu0, cv0, cu1, cv1 = max(u0, 0), max(v0, 0), min(u1, w), min(v1, h)
    if cu1 <= cu0 or cv1 <= cv0:
        raise CropError("box_outside_sheet", f"box {box_px} misses the {w} x {h} px sheet")
    flags = []
    if (cu0, cv0, cu1, cv1) != (u0, v0, u1, v1):
        flags.append(f"box clipped to the sheet: {[cu0, cv0, cu1, cv1]}")

    sx, sy = mm_per_px
    r = float(out_mm_per_px) if out_mm_per_px else min(sx, sy)
    to_paper = _sheet_to_paper(mm_per_px, rotation_deg)
    corners = [_apply(to_paper, p) for p in
               [(cu0, cv0), (cu1, cv0), (cu1, cv1), (cu0, cv1)]]
    x0 = min(c[0] for c in corners)
    y0 = min(c[1] for c in corners)
    x1 = max(c[0] for c in corners)
    y1 = max(c[1] for c in corners)
    out_w = max(1, round((x1 - x0) / r))
    out_h = max(1, round((y1 - y0) / r))

    # crop px (i, j) -> paper mm (x0 + r·i, y0 + r·j) -> sheet px = R(t) · S⁻¹ · mm.
    t = math.radians(rotation_deg)
    c, s = math.cos(t), math.sin(t)
    inv = [[c / sx, -s / sy], [s / sx, c / sy]]
    a, b = inv[0][0] * r, inv[0][1] * r
    d, e = inv[1][0] * r, inv[1][1] * r
    cc = inv[0][0] * x0 + inv[0][1] * y0
    ff = inv[1][0] * x0 + inv[1][1] * y0
    crop_to_sheet = [[a, b, cc], [d, e, ff]]

    fill = 255 if img.mode == "L" else (255, 255, 255)
    result = img.transform((out_w, out_h), Image.Transform.AFFINE, (a, b, cc, d, e, ff),
                           resample=Image.Resampling.BICUBIC, fillcolor=fill)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    dpi = 25.4 / r
    result.save(out, dpi=(dpi, dpi))
    return {
        "file": str(out),
        "sheet": str(sheet),
        "box_px": [cu0, cv0, cu1, cv1],
        "width_px": out_w,
        "height_px": out_h,
        "out_mm_per_px": r,
        "mm_per_px": [sx, sy],
        "rotation_deg": float(rotation_deg),
        "crop_px_to_sheet_px": crop_to_sheet,
        "crop_px_to_paper_mm": [[r, 0.0, x0], [0.0, r, y0]],
        "sheet_px_to_paper_mm": to_paper,
        "tool": "bv crop",
        "version": __version__,
        "flags": flags,
    }
