"""Values computed from the part model (part-model.md), never stored in part files."""

import math

from balsa_vectorize.geometry import cut_notches, flatten


def fit_for(material_id, plan):
    fit = plan["fit"]
    return fit.get(material_id, fit["default"])


def notch_width(notch, plan):
    """Mated material's thickness or width (per `across`, measured if known) + its fit."""
    mated = {m["id"]: m for m in plan["materials"]}[notch["mates"]]
    across = notch.get("across", "thickness")
    if across == "thickness":
        size = mated.get("measured_thickness_mm") or mated["nominal_thickness_mm"]
    elif across == "width":
        size = mated.get("measured_width_mm") or mated["width_mm"]
    else:
        raise ValueError(f"notch across must be 'thickness' or 'width', not {across!r}")
    return size + fit_for(notch["mates"], plan)["fit_mm"]


def notches(part):
    return [f for f in part["features"] if f["type"] == "notch"]


def edge_ends(outline, index):
    """Start and end point of outline segment `index`."""
    segs = outline["segments"]
    start = outline["start"] if index == 0 else segs[index - 1]["to"]
    return tuple(start), tuple(segs[index]["to"])


def notch_geometry(part, plan):
    """Each notch as mouth centre, unit inward direction, width and depth, in part mm."""
    out = []
    for n in notches(part):
        p0, p1 = edge_ends(part["outline"], n["edge"])
        length = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        ux, uy = (p1[0] - p0[0]) / length, (p1[1] - p0[1]) / length
        t = n["position_mm"]
        out.append(
            {
                "centre": [p0[0] + ux * t, p0[1] + uy * t],
                "inward": [-uy, ux],  # left of travel on a CCW outline
                "width_mm": notch_width(n, plan),
                "depth_mm": n["depth_mm"],
            }
        )
    return out


def outline_polyline(part, plan):
    """The part's outline with its notches cut, flattened to a closed polyline in mm."""
    o = part["outline"]
    cuts = [
        (n["edge"], n["position_mm"], n["depth_mm"], notch_width(n, plan)) for n in notches(part)
    ]
    return flatten(o["start"], cut_notches(o["start"], o["segments"], cuts))


def holes(part):
    return [f for f in part["features"] if f["type"] == "hole"]


def hole_polylines(part):
    """Circular holes flattened to closed polylines (two CCW half arcs each), part mm."""
    out = []
    for h in holes(part):
        cx, cy = h["centre"]
        r = h["diameter_mm"] / 2
        segs = [
            {"type": "arc", "to": [cx - r, cy], "radius": r, "ccw": True, "large": False},
            {"type": "arc", "to": [cx + r, cy], "radius": r, "ccw": True, "large": False},
        ]
        out.append(flatten([cx + r, cy], segs))
    return out
