"""Fit a sheet's per-axis scale from reference dimensions (part-model.md → Calibration)."""

import math

# References whose directions spread less than this (in dx² / (dx² + dy²), 0 = along v,
# 1 = along u) can't separate sx from sy; the fit falls back to one scale. 0.5 is about
# 45° of spread (assumed, docs/DECISIONS.md).
MIN_DIRECTION_SPREAD = 0.5


class CalibrationError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _deskewed(ref, rotation_deg):
    (u0, v0), (u1, v1) = ref["p0_px"], ref["p1_px"]
    du, dv = u1 - u0, v1 - v0
    t = math.radians(rotation_deg)
    return du * math.cos(t) + dv * math.sin(t), -du * math.sin(t) + dv * math.cos(t)


def fit(references, rotation_deg=0.0):
    if not references:
        raise CalibrationError("no_references", "calibration needs at least one reference")
    rows = []
    for ref in references:
        dx, dy = _deskewed(ref, rotation_deg)
        length = float(ref["expected_mm"])
        if dx * dx + dy * dy == 0 or length <= 0:
            raise CalibrationError(
                "bad_reference", f"reference {ref.get('label')!r} has zero length")
        rows.append((ref, dx, dy, length))

    fractions = [dx * dx / (dx * dx + dy * dy) for _, dx, dy, _ in rows]
    spread = max(fractions) - min(fractions)
    flags = []
    if spread < MIN_DIRECTION_SPREAD:
        # One scale: minimise sum((s² · |d|² / L² − 1)²).
        c = [(dx * dx + dy * dy) / (L * L) for _, dx, dy, L in rows]
        s2 = sum(c) / sum(ci * ci for ci in c)
        sx2 = sy2 = s2
        isotropic = True
        flags.append(
            "isotropic: the references don't run along both axes, so x and y share one scale")
    else:
        # minimise sum((sx² · dx² / L² + sy² · dy² / L² − 1)²): 2×2 normal equations.
        a = [dx * dx / (L * L) for _, dx, _, L in rows]
        b = [dy * dy / (L * L) for _, _, dy, L in rows]
        saa = sum(x * x for x in a)
        sbb = sum(y * y for y in b)
        sab = sum(x * y for x, y in zip(a, b))
        det = saa * sbb - sab * sab
        sx2 = (sbb * sum(a) - sab * sum(b)) / det
        sy2 = (saa * sum(b) - sab * sum(a)) / det
        isotropic = False
        if sx2 <= 0 or sy2 <= 0:
            raise CalibrationError(
                "inconsistent", "references disagree too much to fit a positive scale")

    sx, sy = math.sqrt(sx2), math.sqrt(sy2)
    out_refs = []
    for ref, dx, dy, length in rows:
        fitted = math.hypot(sx * dx, sy * dy)
        out_refs.append({**ref, "fitted_mm": fitted, "residual_mm": fitted - length})
    res = [r["residual_mm"] for r in out_refs]
    return {
        "mm_per_px": [sx, sy],
        "rotation_deg": float(rotation_deg),
        "isotropic": isotropic,
        "references": out_refs,
        "max_residual_mm": max(abs(r) for r in res),
        "rms_residual_mm": math.sqrt(sum(r * r for r in res) / len(res)),
        "flags": flags,
    }
