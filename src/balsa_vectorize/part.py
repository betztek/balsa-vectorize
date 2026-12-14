"""Values computed from the part model (part-model.md), never stored in part files."""

import math

from balsa_vectorize.geometry import cut_notches, edge_frame, flatten


def fit_for(material_id, plan):
    fit = plan["fit"]
    return fit.get(material_id, fit["default"])


def notch_width(notch, plan):
    """Mated material's thickness or width (per `across`, measured if known) + its fit.
    A notch that mates nothing yet (`mates: null`) keeps the width traced from the drawing."""
    if notch["mates"] is None:
        return notch["measured_width_mm"]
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
        p0, _ = edge_ends(part["outline"], n["edge"])
        seg = part["outline"]["segments"][n["edge"]]
        centre, _, inward = edge_frame(p0, seg, n["position_mm"])
        a = math.radians(n.get("angle_deg", 0.0))
        inward = (math.cos(a) * inward[0] - math.sin(a) * inward[1],
                  math.sin(a) * inward[0] + math.cos(a) * inward[1])
        out.append(
            {
                "centre": list(centre),
                "inward": list(inward),  # left of travel on a CCW outline
                "width_mm": notch_width(n, plan),
                "depth_mm": n["depth_mm"],
            }
        )
    return out


def outline_polyline(part, plan):
    """The part's outline with its notches cut, flattened to a closed polyline in mm."""
    o = part["outline"]
    cuts = [
        (n["edge"], n["position_mm"], n["depth_mm"], notch_width(n, plan), n.get("angle_deg", 0.0))
        for n in notches(part)
    ]
    return flatten(o["start"], cut_notches(o["start"], o["segments"], cuts))


def holes(part):
    return [f for f in part["features"] if f["type"] == "hole"]


def hole_polylines(part):
    """Holes flattened to closed polylines, part mm: a circle as two CCW half arcs, a
    shaped hole as its outline."""
    out = []
    for h in holes(part):
        if "outline" in h:
            out.append(flatten(h["outline"]["start"], h["outline"]["segments"]))
            continue
        cx, cy = h["centre"]
        r = h["diameter_mm"] / 2
        segs = [
            {"type": "arc", "to": [cx - r, cy], "radius": r, "ccw": True, "large": False},
            {"type": "arc", "to": [cx + r, cy], "radius": r, "ccw": True, "large": False},
        ]
        out.append(flatten([cx + r, cy], segs))
    return out


def transform_part(part, matrix):
    """A copy of the part moved by a 2x3 similarity [[a, b, c], [d, e, f]] (rotation,
    uniform scale, shift). Lengths along the outline scale with it; notch widths don't,
    they come from the materials. A mirror would reverse the outline's direction, so it
    is refused."""
    import copy

    (a, b, c), (d, e, f) = matrix
    det = a * e - b * d
    if det <= 0:
        raise ValueError("transform_part: mirrored or degenerate matrix")
    k = math.sqrt(det)

    def move(p):
        return [a * p[0] + b * p[1] + c, d * p[0] + e * p[1] + f]

    def move_outline(outline):
        outline["start"] = move(outline["start"])
        for seg in outline["segments"]:
            for key in ("to", "c1", "c2"):
                if key in seg:
                    seg[key] = move(seg[key])
            if "radius" in seg:
                seg["radius"] *= k

    out = copy.deepcopy(part)
    move_outline(out["outline"])
    for feat in out.get("features", []):
        if feat["type"] == "hole" and "outline" in feat:
            move_outline(feat["outline"])
        elif feat["type"] == "hole":
            feat["centre"] = move(feat["centre"])
            feat["diameter_mm"] *= k
        elif feat["type"] == "notch":
            feat["position_mm"] *= k
            feat["depth_mm"] *= k
    return out
