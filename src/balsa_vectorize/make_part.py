"""One traced outline (`bv trace --fit` output) to a part file (part-model.md)."""

import numpy as np

from balsa_vectorize import __version__
from balsa_vectorize.geometry import flatten
from balsa_vectorize.part import transform_part


class MakePartError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def _affine(m):
    a = np.eye(3)
    a[:2, :] = np.asarray(m, dtype=float)
    return a


def _area(points):
    p = np.asarray(points, dtype=float)
    x, y = p[:, 0], p[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def pick_outline(outlines, index=None):
    """The outline to keep: `index` if given, else the one enclosing the most area (a crop
    can hold stray letters and specks). Returns (outline, flags)."""
    fitted = [o for o in outlines if "outline" in o]
    if not fitted:
        raise MakePartError("no_fit", "trace output has no fitted outline (run with --fit)")
    if index is not None:
        if not 0 <= index < len(outlines) or "outline" not in outlines[index]:
            raise MakePartError("bad_outline", f"no fitted outline {index}")
        return outlines[index], []
    best = max(fitted, key=lambda o: _area(o["outline_px"]))
    flags = []
    if len(fitted) > 1:
        flags.append(
            f"trace held {len(fitted)} outlines; kept the largest. Check nothing else "
            "belongs to this part"
        )
    return best, flags


def make_part(trace, plan, region_id, crop=None, index=None):
    """Part dict from a trace and a plan.yaml region. Origin: the outline's bounding box
    lower-left corner, x right, y up as traced (a flat-bottom rib drawn with its leading
    edge on the left then follows the rib rule). provenance.transform maps sheet px to
    part mm; with `crop` (bv crop output) the trace ran on the crop's pixels."""
    regions = {r["id"]: r for r in plan.get("regions", [])}
    if region_id not in regions:
        raise MakePartError("unknown_region", f"plan.yaml has no region {region_id!r}")
    region = regions[region_id]
    if "transform" not in trace:
        raise MakePartError("no_transform", "trace output states no transform (run --fit)")
    traced, flags = pick_outline(trace["outlines"], index)

    part = {
        "id": region["id"],
        "label": region.get("label"),
        "qty": region.get("qty", 1),
        "mirror": region.get("mirror", False),
        "material": region.get("material"),
        "grain_deg": region.get("grain_deg"),
        "outline": traced["outline"],
        "features": list(traced.get("notches", [])) + [
            {k: h[k] for k in ("type", "centre", "diameter_mm", "outline", "purpose") if k in h}
            for h in traced.get("holes", [])
        ],
    }
    lo = np.asarray(flatten(part["outline"]["start"], part["outline"]["segments"])).min(axis=0)
    shift = [[1.0, 0.0, -lo[0]], [0.0, 1.0, -lo[1]]]
    part = transform_part(part, shift)

    to_part = _affine(shift) @ _affine(trace["transform"])
    if crop is not None:
        to_part = to_part @ np.linalg.inv(_affine(crop["crop_px_to_sheet_px"]))
    box = region.get("box_px") or region.get("box_mm")
    flags = list(region.get("flags", [])) + flags + list(traced.get("flags", []))
    flags.append("origin: bounding box lower-left corner, x and y as traced (y up)")
    if part["grain_deg"] is None:
        flags.append("grain direction not set")
    part.update(
        {
            "status": "traced",
            "flags": flags,
            "provenance": {
                "sheet": region.get("sheet"),
                "transform": to_part[:2, :].tolist(),
                "crop_px": box,
                "tool": "bv trace + bv make-part",
                "version": __version__,
                "fit_tol_mm": traced.get("fit_tol_mm"),
            },
        }
    )
    return part
