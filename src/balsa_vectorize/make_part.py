"""One traced outline (`bv trace --fit` output) to a part file (part-model.md)."""

import math

import numpy as np

from balsa_vectorize import __version__
from balsa_vectorize.geometry import cut_notches, edge_frame, flatten
from balsa_vectorize.part import edge_ends, notch_cut, notch_width, notches, transform_part

NOTCH_WALLS = ("drawn", "surface", "spar-axis")
SPAR_AXIS_DEG = 10.0  # notch walls this close (as lines) share a spar axis (assumed)
SLOT_RATIO = 3.0  # a notch deeper than this many widths is a slot: walls stay as drawn (assumed)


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


def _walls_mode(plan, part_id):
    """(mode, where plan.yaml set it) from plan.yaml notch_walls."""
    cfg = plan.get("notch_walls", "drawn")
    if isinstance(cfg, dict):
        if part_id in cfg:
            mode, where = cfg[part_id], f"plan.yaml notch_walls.{part_id}"
        else:
            mode, where = cfg.get("default", "drawn"), "plan.yaml notch_walls"
    else:
        mode, where = cfg, "plan.yaml notch_walls"
    if mode not in NOTCH_WALLS:
        raise MakePartError("bad_notch_walls",
                            f"notch_walls {mode!r} for {part_id}: one of {', '.join(NOTCH_WALLS)}")
    return mode, where


def _frame(part, n):
    p0, _ = edge_ends(part["outline"], n["edge"])
    _, _, inward = edge_frame(p0, part["outline"]["segments"][n["edge"]], n["position_mm"])
    return math.degrees(math.atan2(inward[1], inward[0]))


def _spar_axis(dirs):
    """Indices of the largest group of wall directions (deg) within SPAR_AXIS_DEG of each
    other as lines, and their mean axis (deg, mod 180); ([], None) under 2."""
    def apart(a, b):
        d = abs(a - b) % 180.0
        return min(d, 180.0 - d)

    best = []
    for a in dirs:
        group = [k for k, b in enumerate(dirs) if apart(a, b) <= SPAR_AXIS_DEG]
        if len(group) > len(best):
            best = group
    if len(best) < 2:
        return [], None
    c = sum(complex(math.cos(math.radians(2 * dirs[k])), math.sin(math.radians(2 * dirs[k])))
            for k in best)
    return best, math.degrees(math.atan2(c.imag, c.real)) / 2


def align_notches(part, plan):
    """Apply plan.yaml notch_walls to the part's rect notches, in place (part-model.md).
    A mode other than drawn is a correction of the drawing: recorded in
    provenance.notch_walls and a flag. Returns the part."""
    mode, where = _walls_mode(plan, part["id"])
    if mode == "drawn":
        return part
    ns = [n for n in notches(part) if n.get("shape", "rect") == "rect"
          and n["depth_mm"] <= SLOT_RATIO * notch_width(n, plan)]
    slots = sum(1 for n in notches(part) if n.get("shape", "rect") == "rect") - len(ns)
    normal = [_frame(part, n) for n in ns]
    drawn = [n.get("angle_deg", 0.0) for n in ns]
    if mode == "surface":
        target = [0.0] * len(ns)
    else:
        group, axis = _spar_axis([a + d for a, d in zip(normal, drawn, strict=True)])
        target = list(drawn)
        for k in group:
            # The axis, pointing into the part like the notch's own walls.
            t = (axis - normal[k] + 90.0) % 180.0 - 90.0
            target[k] = t
    flags = [f for f in part.get("flags", [])
             if "from square to their edge" not in f and "as drawn (angle_deg)" not in f]
    if mode == "spar-axis" and len(ns) >= 2 and target == drawn:
        flags.append("notch walls: spar-axis asked, but no 2 notches share an axis; as drawn")
    changed = []
    for n, a0, a1 in zip(ns, drawn, target, strict=True):
        if abs(a1) < 1e-9:
            n.pop("angle_deg", None)
        else:
            n["angle_deg"] = a1
        if abs(a1 - a0) > 1e-9:
            changed.append({"notch": notches(part).index(n), "drawn_angle_deg": a0,
                            "angle_deg": a1 if abs(a1) >= 1e-9 else 0.0})
    o = part["outline"]
    try:
        cut_notches(o["start"], o["segments"], [notch_cut(n, plan) for n in notches(part)])
    except ValueError as e:
        raise MakePartError("notch_walls_cut", f"notch_walls {mode}: notches can't be cut "
                            f"({e})") from e
    if slots:
        flags.append(f"notch walls: {slots} slot(s) deeper than {SLOT_RATIO:g} widths kept "
                     "as drawn (a tip or tongue slot, not a spar notch)")
    part["flags"] = flags
    part.setdefault("provenance", {})["notch_walls"] = {"mode": mode, "set_by": where,
                                                        "changed": changed}
    if changed:
        most = max(abs(c["angle_deg"] - c["drawn_angle_deg"]) for c in changed)
        flags.append(f"notch walls: {mode} ({where}), not as drawn: {len(changed)} notch(es) "
                     f"turned up to {most:.1f} deg from the drawing")
    else:
        flags.append(f"notch walls: {mode} ({where}); the drawing already had them so")
    return part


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
    return align_notches(part, plan)
