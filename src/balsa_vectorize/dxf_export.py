"""Part files -> a DXF for the laser (`bv export-dxf`).

Notches are cut from the outline here (width = mated material + fit, part-model.md), so
the file holds exactly what the laser should cut. Which DXF entities a laser program
reads is assumed, not sourced (docs/DECISIONS.md, 2026-12-13 laser DXF): DXF R2000, mm,
everything on layer CUT, each loop either one closed LWPOLYLINE (arcs as exact bulges,
cubics as chords) or loose LINE and ARC entities. Circular holes are CIRCLEs.
"""

import math

import ezdxf

from balsa_vectorize import __version__
from balsa_vectorize.geometry import arc_center, arc_sweep, bbox, cubic_point, cut_notches, flatten
from balsa_vectorize.part import fit_for, notch_width, notches

CUT_LAYER = "CUT"
CUT_COLOR = 1  # red, AutoCAD colour index
OK_STATUS = ("approved", "generated")


class DxfExportError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _check_fit(parts, plan):
    if "fit" not in plan or "default" not in plan["fit"]:
        raise DxfExportError("no_fit", "plan.yaml has no fit.default {fit_mm, kerf_mm}")
    mated = {n["mates"] for p in parts for n in notches(p)}
    for mid in sorted(mated | {"default"}):
        if fit_for(mid, plan).get("kerf_mm", 0.0):
            raise DxfExportError(
                "kerf_unsupported",
                f"kerf offset for {mid!r} is not implemented: set kerf_mm 0 and compensate "
                "in the laser software, or wait for kerf support",
            )


def _cut_segments(part, plan):
    o = part["outline"]
    cuts = [
        (n["edge"], n["position_mm"], n["depth_mm"], notch_width(n, plan), n.get("angle_deg", 0.0))
        for n in notches(part)
    ]
    try:
        return cut_notches(o["start"], o["segments"], cuts)
    except ValueError as exc:
        raise DxfExportError("bad_part", f"{part['id']}: {exc}") from exc


def _cubic_chords(p0, seg, tol_mm):
    """Chord end points for a cubic, deviation <= tol_mm: a chord over a t-step h strays at
    most h^2/8 * max|B''| and |B''| <= 6 L, L the larger second difference of the control
    points, so n = sqrt(0.75 L / tol) steps suffice."""
    c1, c2, end = tuple(seg["c1"]), tuple(seg["c2"]), tuple(seg["to"])
    second = max(
        math.hypot(p0[0] - 2 * c1[0] + c2[0], p0[1] - 2 * c1[1] + c2[1]),
        math.hypot(c1[0] - 2 * c2[0] + end[0], c1[1] - 2 * c2[1] + end[1]),
    )
    n = max(1, math.ceil(math.sqrt(0.75 * second / tol_mm)))
    return [cubic_point(p0, c1, c2, end, i / n) for i in range(1, n)] + [end]


def _write_loop(msp, start, segments, shift, mode, tol_mm, attribs):
    dx, dy = shift

    def mv(p):
        return (p[0] + dx, p[1] + dy)

    p0 = tuple(start)
    verts = []  # (x, y, bulge) for the polyline
    count = 0
    for seg in segments:
        end = tuple(seg["to"])
        kind = seg["type"]
        if kind == "line":
            verts.append((*mv(p0), 0.0))
            if mode == "lines":
                msp.add_line(mv(p0), mv(end), dxfattribs=attribs)
                count += 1
        elif kind == "arc":
            c = arc_center(p0, end, seg["radius"], seg["ccw"], seg.get("large", False))
            a0, sweep = arc_sweep(p0, end, c, seg["ccw"])
            verts.append((*mv(p0), math.tan(sweep / 4)))
            if mode == "lines":
                a1 = math.degrees(a0 + sweep)
                s, e = (math.degrees(a0), a1) if sweep > 0 else (a1, math.degrees(a0))
                msp.add_arc(mv(c), seg["radius"], s, e, dxfattribs=attribs)
                count += 1
        elif kind == "cubic":
            q = p0
            for r in _cubic_chords(p0, seg, tol_mm):
                verts.append((*mv(q), 0.0))
                if mode == "lines":
                    msp.add_line(mv(q), mv(r), dxfattribs=attribs)
                    count += 1
                q = r
        else:
            raise DxfExportError("bad_part", f"unknown segment type {kind!r}")
        p0 = end
    if mode == "polyline":
        msp.add_lwpolyline(verts, format="xyb", close=True, dxfattribs=attribs)
        count = 1
    return count


def export_dxf(parts, plan, path, entities="polyline", tol_mm=0.01, gap_mm=5.0, draft=False):
    """Write parts side by side (left to right, `gap_mm` apart, bottoms at y 0) to `path`.
    Returns a report: per part its place, size, computed notch widths and holes."""
    if entities not in ("polyline", "lines"):
        raise DxfExportError("bad_entities", "entities must be 'polyline' or 'lines'")
    if tol_mm <= 0:
        raise DxfExportError("bad_tolerance", "tol_mm must be > 0")
    _check_fit(parts, plan)
    warnings = []
    for p in parts:
        if p.get("status") not in OK_STATUS:
            msg = f"{p['id']}: status {p.get('status')!r}, not approved by the owner"
            if not draft:
                raise DxfExportError("not_approved", msg + " (use --draft for a test file)")
            warnings.append(msg)

    doc = ezdxf.new("R2000")
    doc.header["$INSUNITS"] = 4  # mm
    doc.header["$MEASUREMENT"] = 1  # metric
    doc.layers.add(CUT_LAYER, color=CUT_COLOR)
    msp = doc.modelspace()
    attribs = {"layer": CUT_LAYER}

    cursor, report, written = 0.0, [], 0
    for p in parts:
        segs = _cut_segments(p, plan)
        x0, y0, x1, y1 = bbox(flatten(p["outline"]["start"], segs))
        shift = (cursor - x0, -y0)
        written += _write_loop(msp, p["outline"]["start"], segs, shift, entities, tol_mm, attribs)
        holes = 0
        for f in p.get("features", []):
            if f["type"] == "hole" and "outline" in f:
                o = f["outline"]
                written += _write_loop(
                    msp, o["start"], o["segments"], shift, entities, tol_mm, attribs
                )
                holes += 1
            elif f["type"] == "hole":
                cx, cy = f["centre"]
                msp.add_circle(
                    (cx + shift[0], cy + shift[1]), f["diameter_mm"] / 2, dxfattribs=attribs
                )
                written += 1
                holes += 1
            elif f["type"] != "notch":
                warnings.append(f"{p['id']}: {f['type']} feature not exported")
        report.append(
            {
                "id": p["id"],
                "label": p.get("label"),
                "qty": p.get("qty", 1),
                "mirror": p.get("mirror", False),
                "material": p.get("material"),
                "status": p.get("status"),
                "at_mm": [cursor, 0.0],
                "size_mm": [x1 - x0, y1 - y0],
                "notch_widths_mm": [notch_width(n, plan) for n in notches(p)],
                "holes": holes,
            }
        )
        cursor += (x1 - x0) + gap_mm
    if any(p.get("qty", 1) != 1 or p.get("mirror") for p in parts):
        warnings.append("one copy of each part written; qty and mirror are in the report")
    doc.saveas(path)
    return {
        "file": str(path),
        "units": "mm",
        "dxf_version": "R2000",
        "entities": entities,
        "tol_mm": tol_mm,
        "entity_count": written,
        "draft": draft,
        "tool": "bv export-dxf",
        "version": __version__,
        "parts": report,
        "warnings": warnings,
    }
