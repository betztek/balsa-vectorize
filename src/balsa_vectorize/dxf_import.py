"""Import closed outlines from a third-party DXF as reference parts (part-model.md).

A plan's CAD or laser file is ground truth to compare traced parts against. This module
reads its geometry into the part model: closed loops become part outlines, loops inside a
part become holes, loops inside a hole become parts again, text inside a part becomes its
label or marks. Arcs stay arcs and cubic splines stay cubics; other curves become cubics.

Nothing is guessed: a file without units needs the caller's units, loops close only within
a stated tolerance, and open paths and unread entity types are reported.
"""

import math
from collections import Counter

import ezdxf
from ezdxf import path as ezpath

from balsa_vectorize import __version__
from balsa_vectorize.geometry import arc_center, arc_sweep, cubic_point

TOOL = "bv import-dxf"

# DXF $INSUNITS codes (AutoCAD DXF reference, HEADER section) -> (name, mm per unit).
UNITS = {
    1: ("in", 25.4),
    2: ("ft", 304.8),
    4: ("mm", 1.0),
    5: ("cm", 10.0),
    6: ("m", 1000.0),
    9: ("mil", 0.0254),
    10: ("yd", 914.4),
}
UNITS_BY_NAME = dict(UNITS.values())

CURVE_TYPES = {"SPLINE", "ELLIPSE"}
TEXT_TYPES = {"TEXT", "MTEXT"}


class DxfImportError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# --- small geometry helpers -------------------------------------------------------------


def _dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _xy(v):
    return (float(v[0]), float(v[1]))


def _reverse_seg(seg, new_to):
    out = dict(seg, to=list(new_to))
    if seg["type"] == "arc":
        out["ccw"] = not seg["ccw"]
    elif seg["type"] == "cubic":
        out["c1"], out["c2"] = seg["c2"], seg["c1"]
    return out


def _arc_points(p0, seg, n):
    c = arc_center(p0, seg["to"], seg["radius"], seg["ccw"], seg.get("large", False))
    a0, sweep = arc_sweep(p0, seg["to"], c, seg["ccw"])
    r = seg["radius"]
    return (
        c,
        a0,
        sweep,
        [
            (c[0] + r * math.cos(a0 + sweep * i / n), c[1] + r * math.sin(a0 + sweep * i / n))
            for i in range(1, n + 1)
        ],
    )


def _coarse(start, segments, n=16):
    """Polygon for containment and orientation tests (not for measuring)."""
    pts = [tuple(start)]
    for seg in segments:
        p0 = pts[-1]
        if seg["type"] == "line":
            pts.append(tuple(seg["to"]))
        elif seg["type"] == "arc":
            pts += _arc_points(p0, seg, n)[3]
        else:
            pts += [
                cubic_point(p0, seg["c1"], seg["c2"], seg["to"], i / n) for i in range(1, n + 1)
            ]
    return pts[:-1]


def _signed_area(pts):
    n = len(pts)
    return (
        sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)) / 2
    )


def _inside(pt, poly):
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _cubic_extrema(a, b, c, d):
    """Parameters in (0, 1) where one coordinate of a cubic Bezier has zero derivative."""
    qa, qb, qc = -a + 3 * b - 3 * c + d, 2 * (a - 2 * b + c), b - a
    if abs(qa) < 1e-12:
        return [-qc / qb] if abs(qb) > 1e-12 and 0 < -qc / qb < 1 else []
    disc = qb * qb - 4 * qa * qc
    if disc < 0:
        return []
    s = math.sqrt(disc)
    return [t for t in ((-qb + s) / (2 * qa), (-qb - s) / (2 * qa)) if 0 < t < 1]


def exact_bbox(start, segments):
    """Bounding box of an outline from its curves, not from a sampling of them."""
    pts = [tuple(start)]
    p0 = tuple(start)
    for seg in segments:
        end = tuple(seg["to"])
        pts.append(end)
        if seg["type"] == "arc":
            c, a0, sweep, _ = _arc_points(p0, seg, 1)
            r = seg["radius"]
            for k in range(-4, 5):
                ang = k * math.pi / 2
                rel = (ang - a0) % (2 * math.pi) if sweep > 0 else (a0 - ang) % (2 * math.pi)
                if 0 < rel < abs(sweep):
                    pts.append((c[0] + r * math.cos(ang), c[1] + r * math.sin(ang)))
        elif seg["type"] == "cubic":
            for axis in (0, 1):
                coords = (p0[axis], seg["c1"][axis], seg["c2"][axis], end[axis])
                for t in _cubic_extrema(*coords):
                    pts.append(cubic_point(p0, seg["c1"], seg["c2"], end, t))
        p0 = end
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


# --- reading entities -------------------------------------------------------------------


def _units(doc, units):
    code = doc.header.get("$INSUNITS", 0)
    in_file = UNITS.get(code)
    if units is not None and units not in UNITS_BY_NAME:
        raise DxfImportError(
            "bad_units", f"unknown units {units!r}; use one of {sorted(UNITS_BY_NAME)}"
        )
    if in_file and units and units != in_file[0]:
        raise DxfImportError(
            "units_conflict", f"file states {in_file[0]} ($INSUNITS={code}), caller said {units}"
        )
    if in_file:
        return {"name": in_file[0], "mm_per_unit": in_file[1], "from": "file"}
    if units:
        return {"name": units, "mm_per_unit": UNITS_BY_NAME[units], "from": "caller"}
    raise DxfImportError(
        "units_unknown", f"$INSUNITS is {code} (unitless or unsupported); pass units"
    )


def _flat(entities):
    """Model-space entities with block references expanded (with their transforms)."""
    for e in entities:
        if e.dxftype() == "INSERT":
            yield from _flat(e.virtual_entities())
        else:
            yield e


def _bulge_seg(p0, p1, bulge, flip):
    """Segment from p0 to p1 for a polyline vertex bulge (tan of a quarter of the angle)."""
    if abs(bulge) < 1e-12:
        return {"type": "line", "to": list(p1)}
    chord = _dist(p0, p1)
    radius = chord * (1 + bulge * bulge) / (4 * abs(bulge))
    ccw = bool((bulge > 0) != flip)
    return {
        "type": "arc",
        "to": list(p1),
        "radius": float(radius),
        "ccw": ccw,
        "large": bool(abs(bulge) > 1),
    }


def _polyline_segs(points, closed, ocs, flip):
    """points: [(x, y, bulge)] in OCS. Returns [(start, seg)] in WCS."""
    wcs = [_xy(ocs.to_wcs((x, y, 0))) for x, y, _ in points]
    bulges = [b for _, _, b in points]
    n = len(points)
    out = []
    for i in range(n if closed else n - 1):
        p0, p1 = wcs[i], wcs[(i + 1) % n]
        if _dist(p0, p1) > 0:
            out.append((p0, _bulge_seg(p0, p1, bulges[i], flip)))
    return out


def _path_segs(p):
    out = []
    cur = _xy(p.start)
    for cmd in p:
        end = _xy(cmd.end)
        if cmd.type == ezpath.Command.LINE_TO:
            seg = {"type": "line", "to": list(end)}
        elif cmd.type == ezpath.Command.CURVE4_TO:
            seg = {
                "type": "cubic",
                "c1": list(_xy(cmd.ctrl1)),
                "c2": list(_xy(cmd.ctrl2)),
                "to": list(end),
            }
        elif cmd.type == ezpath.Command.CURVE3_TO:
            q = _xy(cmd.ctrl)
            c1 = (cur[0] + 2 / 3 * (q[0] - cur[0]), cur[1] + 2 / 3 * (q[1] - cur[1]))
            c2 = (end[0] + 2 / 3 * (q[0] - end[0]), end[1] + 2 / 3 * (q[1] - end[1]))
            seg = {"type": "cubic", "c1": list(c1), "c2": list(c2), "to": list(end)}
        else:  # MOVE_TO: a new sub-path; treat the jump as a gap the chaining sees
            cur = end
            continue
        if _dist(cur, end) > 0 or seg["type"] == "cubic":
            out.append((cur, seg))
        cur = end
    return out


def _read(doc):
    """Returns (pieces, circles, texts, ignored). A piece is (start, [segs], closed, handle)."""
    pieces, texts = [], []
    ignored = Counter()
    for e in _flat(doc.modelspace()):
        kind = e.dxftype()
        handle = e.dxf.get("handle", None) or "virtual"
        if kind == "LINE":
            a, b = _xy(e.dxf.start), _xy(e.dxf.end)
            if _dist(a, b) > 0:
                pieces.append((a, [{"type": "line", "to": list(b)}], False, handle, None))
        elif kind in ("ARC", "CIRCLE"):
            ocs = e.ocs()
            flip = bool(e.dxf.extrusion[2] < 0)
            c = _xy(ocs.to_wcs(e.dxf.center))
            r = float(e.dxf.radius)
            if kind == "CIRCLE":
                a = (c[0] + r, c[1])
                b = (c[0] - r, c[1])
                segs = [
                    {"type": "arc", "to": list(b), "radius": r, "ccw": True, "large": False},
                    {"type": "arc", "to": list(a), "radius": r, "ccw": True, "large": False},
                ]
                pieces.append((a, segs, True, handle, (c, r)))
                continue
            a0, a1 = math.radians(e.dxf.start_angle), math.radians(e.dxf.end_angle)
            sweep = (a1 - a0) % (2 * math.pi) or 2 * math.pi
            oc = e.dxf.center
            pts = [
                _xy(ocs.to_wcs((oc[0] + r * math.cos(t), oc[1] + r * math.sin(t), oc[2])))
                for t in (a0, a0 + sweep / 2, a0 + sweep)
            ]
            ccw = not flip
            segs = [
                {"type": "arc", "to": list(pts[1]), "radius": r, "ccw": ccw, "large": False},
                {"type": "arc", "to": list(pts[2]), "radius": r, "ccw": ccw, "large": False},
            ]
            pieces.append((pts[0], segs, False, handle, None))
        elif kind == "LWPOLYLINE":
            pts = [(x, y, b) for x, y, b in e.get_points("xyb")]
            flip = bool(e.dxf.extrusion[2] < 0)
            elev = e.dxf.elevation
            segs = _polyline_segs(pts, e.closed, _Lifted(e.ocs(), elev), flip)
            if segs:
                pieces.append(_join(segs, e.closed, handle))
        elif kind == "POLYLINE":
            if e.is_2d_polyline:
                pts = [(v.dxf.location[0], v.dxf.location[1], v.dxf.bulge) for v in e.vertices]
                segs = _polyline_segs(pts, e.is_closed, e.ocs(), bool(e.dxf.extrusion[2] < 0))
            elif e.is_3d_polyline:
                pts = [(v.dxf.location[0], v.dxf.location[1], 0.0) for v in e.vertices]
                segs = _polyline_segs(pts, e.is_closed, _Identity, False)
            else:
                ignored[kind + "(mesh)"] += 1
                continue
            if segs:
                pieces.append(_join(segs, e.is_closed, handle))
        elif kind in CURVE_TYPES:
            segs = _path_segs(ezpath.make_path(e))
            if segs:
                closed = _dist(segs[0][0], segs[-1][1]["to"]) < 1e-9
                pieces.append(_join(segs, closed, handle))
        elif kind in TEXT_TYPES:
            text = e.plain_text() if kind == "MTEXT" else e.dxf.text
            texts.append((_xy(e.dxf.insert), text.strip(), handle))
        else:
            ignored[kind] += 1
    return pieces, texts, dict(ignored)


class _Lifted:
    """An LWPOLYLINE's OCS with its points lifted to the polyline's elevation."""

    def __init__(self, ocs, elevation):
        self.ocs, self.elevation = ocs, elevation

    def to_wcs(self, p):
        return self.ocs.to_wcs((p[0], p[1], self.elevation))


class _Identity:
    @staticmethod
    def to_wcs(p):
        return p


def _join(segs, closed, handle):
    start = segs[0][0]
    return (start, [s for _, s in segs], closed, handle, None)


# --- chaining open pieces into loops ----------------------------------------------------


def _scale(pieces, k):
    def sp(p):
        return [p[0] * k, p[1] * k]

    out = []
    for start, segs, closed, handle, circle in pieces:
        new = []
        for s in segs:
            t = dict(s, to=sp(s["to"]))
            if s["type"] == "arc":
                t["radius"] = s["radius"] * k
            elif s["type"] == "cubic":
                t["c1"], t["c2"] = sp(s["c1"]), sp(s["c2"])
            new.append(t)
        circ = ((circle[0][0] * k, circle[0][1] * k), circle[1] * k) if circle else None
        out.append((tuple(sp(start)), new, closed, handle, circ))
    return out


def _piece_end(piece):
    return tuple(piece[1][-1]["to"])


def _reverse_piece(start, segs):
    ends = [tuple(start)] + [tuple(s["to"]) for s in segs]
    rev = [_reverse_seg(segs[k], ends[k]) for k in range(len(segs) - 1, -1, -1)]
    return ends[-1], rev


# Largest angle between a tab gap and the path on either side of it.
TAB_ANGLE_DEG = 10.0


def _unit(v):
    n = math.hypot(v[0], v[1])
    return (v[0] / n, v[1] / n) if n > 0 else (0.0, 0.0)


def _end_tangent(p0, seg):
    """Direction of travel where seg (starting at p0) ends."""
    to = seg["to"]
    if seg["type"] == "line":
        return _unit((to[0] - p0[0], to[1] - p0[1]))
    if seg["type"] == "cubic":
        c = seg["c2"] if _dist(seg["c2"], to) > 1e-9 else seg["c1"]
        return _unit((to[0] - c[0], to[1] - c[1]))
    c = _arc_points(p0, seg, 1)[0]
    r = _unit((to[0] - c[0], to[1] - c[1]))
    return (-r[1], r[0]) if seg["ccw"] else (r[1], -r[0])


def _start_tangent(p0, seg):
    """Direction of travel where seg (starting at p0) starts."""
    if seg["type"] == "cubic":
        c = seg["c1"] if _dist(seg["c1"], p0) > 1e-9 else seg["c2"]
        return _unit((c[0] - p0[0], c[1] - p0[1]))
    if seg["type"] == "line":
        return _end_tangent(p0, seg)
    c = _arc_points(p0, seg, 1)[0]
    r = _unit((p0[0] - c[0], p0[1] - c[1]))
    return (-r[1], r[0]) if seg["ccw"] else (r[1], -r[0])


def _aligned(a, b):
    return a[0] * b[0] + a[1] * b[1] >= math.cos(math.radians(TAB_ANGLE_DEG))


def _last_start(start, segs):
    return tuple(segs[-2]["to"]) if len(segs) > 1 else tuple(start)


def _chain(pieces, tol, bridge_mm=0.0):
    """Join open pieces end to end.

    Ends within tol join directly. With bridge_mm, a gap up to bridge_mm that continues the
    path on both sides (a laser file's holding tab) is bridged with a straight line.
    Returns (loops, open_paths, max_gap, branches, tabs).
    """
    loops, open_paths = [], []
    max_gap = 0.0
    branches = 0
    tabs = []
    open_pieces = []
    for start, segs, closed, handle, circle in pieces:
        if closed:
            gap = _dist(start, _piece_end((start, segs)))
            segs = segs[:-1] + [dict(segs[-1], to=list(start))]
            max_gap = max(max_gap, gap)
            loops.append({"start": start, "segments": segs, "handles": [handle], "circle": circle})
        else:
            open_pieces.append((start, segs, handle))

    cell = max(tol, 1e-6) * 2
    grid = {}

    def key(p):
        return (math.floor(p[0] / cell), math.floor(p[1] / cell))

    for i, (s, segs, _) in enumerate(open_pieces):
        for end_kind, p in (("start", s), ("end", tuple(segs[-1]["to"]))):
            grid.setdefault(key(p), []).append((i, end_kind, p))

    used = [False] * len(open_pieces)

    def near(p):
        kx, ky = key(p)
        found = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i, end_kind, q in grid.get((kx + dx, ky + dy), []):
                    d = _dist(p, q)
                    if not used[i] and d <= tol:
                        found.append((d, i, end_kind))
        return sorted(found)

    def _bridge(start, segs, can_close):
        """Best aligned gap from the path's end: (gap, piece or None, piece start, segs)."""
        end = tuple(segs[-1]["to"])
        out_dir = _end_tangent(_last_start(start, segs), segs[-1])
        best = None
        gap = _dist(end, start)
        if can_close and tol < gap <= bridge_mm:
            g = _unit((start[0] - end[0], start[1] - end[1]))
            if _aligned(out_dir, g) and _aligned(g, _start_tangent(start, segs[0])):
                best = (gap, None, start, None)
        for j, (js, jsegs, _) in enumerate(open_pieces):
            if used[j]:
                continue
            for flip in (False, True):
                ps, psegs = _reverse_piece(js, jsegs) if flip else (tuple(js), jsegs)
                d = _dist(end, ps)
                if not (tol < d <= bridge_mm) or (best and d >= best[0]):
                    continue
                g = _unit((ps[0] - end[0], ps[1] - end[1]))
                if _aligned(out_dir, g) and _aligned(g, _start_tangent(ps, psegs[0])):
                    best = (d, j, ps, psegs)
        return best

    for i0 in range(len(open_pieces)):
        if used[i0]:
            continue
        used[i0] = True
        start, segs, handle = open_pieces[i0]
        segs = [dict(s) for s in segs]
        handles = [handle]
        start = tuple(start)
        closed = False
        for direction in ("forward", "backward"):
            while True:
                end = tuple(segs[-1]["to"])
                if direction == "forward":
                    close_gap = _dist(end, start)
                    cands = near(end)
                    can_close = len(segs) > 1 or segs[0]["type"] != "line"
                    if close_gap <= tol and can_close and (not cands or close_gap <= cands[0][0]):
                        segs[-1]["to"] = list(start)
                        max_gap = max(max_gap, close_gap)
                        closed = True
                        break
                    if not cands:
                        bridge = _bridge(start, segs, can_close) if bridge_mm > 0 else None
                        if bridge is None:
                            break
                        d, j, js, jsegs = bridge
                        tabs.append(d)
                        if j is None:  # the tab closes the loop
                            segs.append({"type": "line", "to": list(start)})
                            closed = True
                            break
                        used[j] = True
                        segs.append({"type": "line", "to": list(js)})
                        segs += [dict(sg) for sg in jsegs]
                        handles.append(open_pieces[j][2])
                        continue
                    if len(cands) > 1:
                        branches += 1
                    d, j, end_kind = cands[0]
                    used[j] = True
                    js, jsegs, jh = open_pieces[j]
                    if end_kind == "end":
                        js, jsegs = _reverse_piece(js, jsegs)
                    jsegs = [dict(s) for s in jsegs]
                    max_gap = max(max_gap, d)
                    segs += jsegs
                    handles.append(jh)
                else:
                    cands = near(start)
                    if not cands:
                        break
                    if len(cands) > 1:
                        branches += 1
                    d, j, end_kind = cands[0]
                    used[j] = True
                    js, jsegs, jh = open_pieces[j]
                    if end_kind == "start":
                        js, jsegs = _reverse_piece(js, jsegs)
                    jsegs = [dict(s) for s in jsegs]
                    jsegs[-1]["to"] = list(start)
                    max_gap = max(max_gap, d)
                    segs = jsegs + segs
                    start = tuple(js)
                    handles.insert(0, jh)
            if closed:
                break
        if closed:
            loops.append({"start": start, "segments": segs, "handles": handles, "circle": None})
        else:
            end = tuple(segs[-1]["to"])
            open_paths.append(
                {
                    "start": list(start),
                    "end": list(end),
                    "gap_mm": _dist(start, end),
                    "entities": handles,
                }
            )
    return loops, open_paths, max_gap, branches, tabs


# --- loops to parts ---------------------------------------------------------------------


def _orient(loop, ccw):
    poly = _coarse(loop["start"], loop["segments"])
    area = _signed_area(poly)
    if (area > 0) != ccw:
        start, segs = _reverse_piece(loop["start"], loop["segments"])
        loop = dict(loop, start=start, segments=segs)
        poly = poly[::-1]
    return dict(loop, poly=poly, area=abs(area))


def _is_rectangle(loop):
    """Four axis-aligned line segments."""
    segs = loop["segments"]
    if len(segs) != 4 or any(sg["type"] != "line" for sg in segs):
        return False
    pts = [loop["start"]] + [sg["to"] for sg in segs]
    return all(
        abs(pts[k][0] - pts[k + 1][0]) < 1e-6 or abs(pts[k][1] - pts[k + 1][1]) < 1e-6
        for k in range(4)
    )


def _holds_any(i, loops):
    return any(
        j != i and lp["area"] < loops[i]["area"] and _inside(lp["poly"][0], loops[i]["poly"])
        for j, lp in enumerate(loops)
    )


def _held(i, loops):
    return any(
        j != i and lp["area"] > loops[i]["area"] and _inside(loops[i]["poly"][0], lp["poly"])
        for j, lp in enumerate(loops)
    )


def _translate(start, segments, dx, dy):
    def t(p):
        return [p[0] + dx, p[1] + dy]

    segs = []
    for s in segments:
        n = dict(s, to=t(s["to"]))
        if s["type"] == "cubic":
            n["c1"], n["c2"] = t(s["c1"]), t(s["c2"])
        segs.append(n)
    return {"start": t(start), "segments": segs}


def import_dxf(path, units=None, tol_mm=0.05, prefix="p", sheet_border=False, bridge_mm=0.0):
    """Read a DXF file. Returns a dict with parts (part-model dicts) and a report.

    sheet_border: outermost axis-aligned rectangles that hold other loops are the edges of
    parts sheets, not parts. They are dropped and their sizes reported.
    bridge_mm: bridge holding tabs up to this long (see _chain).
    """
    try:
        doc = ezdxf.readfile(str(path))
    except (OSError, ezdxf.DXFStructureError) as exc:
        raise DxfImportError("unreadable", f"{path}: {exc}") from exc
    unit = _units(doc, units)
    pieces, texts, ignored = _read(doc)
    k = unit["mm_per_unit"]
    pieces = _scale(pieces, k)
    texts = [((p[0] * k, p[1] * k), s, h) for p, s, h in texts]
    loops, open_paths, max_gap, branches, tabs = _chain(pieces, tol_mm, bridge_mm)

    loops = [_orient(lp, ccw=True) for lp in loops]
    warnings = []
    borders = []
    if sheet_border:
        drop = [
            i
            for i, lp in enumerate(loops)
            if _is_rectangle(lp) and _holds_any(i, loops) and not _held(i, loops)
        ]
        if not drop:
            raise DxfImportError("no_sheet_border", "no outermost rectangle holds other loops")
        for i in drop:
            x0, y0, x1, y1 = exact_bbox(loops[i]["start"], loops[i]["segments"])
            borders.append([x1 - x0, y1 - y0])
        loops = [lp for i, lp in enumerate(loops) if i not in drop]
    elif len(loops) > 1:
        big = max(range(len(loops)), key=lambda i: loops[i]["area"])
        if all(
            _inside(lp["poly"][0], loops[big]["poly"]) for i, lp in enumerate(loops) if i != big
        ):
            warnings.append(
                "one loop holds every other loop, so everything else became its holes; "
                "if it is the edge of a parts sheet, import again with sheet_border"
            )
    for i, lp in enumerate(loops):
        probe = lp["poly"][0]
        lp["parents"] = [
            j
            for j, other in enumerate(loops)
            if j != i and other["area"] > lp["area"] and _inside(probe, other["poly"])
        ]
    for lp in loops:
        lp["depth"] = len(lp["parents"])
    for lp in loops:  # the innermost loop containing this one
        lp["parent"] = max(lp["parents"], key=lambda j: loops[j]["depth"], default=None)

    outers = [i for i, lp in enumerate(loops) if lp["depth"] % 2 == 0]

    def owner(pt):
        best = None
        for i in outers:
            if _inside(pt, loops[i]["poly"]):
                holes = [h for h, lp in enumerate(loops) if lp["parent"] == i and lp["depth"] % 2]
                if any(_inside(pt, loops[h]["poly"]) for h in holes):
                    continue
                if best is None or loops[i]["depth"] > loops[best]["depth"]:
                    best = i
        return best

    text_by_part = {}
    for pt, s, h in texts:
        if s:
            text_by_part.setdefault(owner(pt), []).append((pt, s, h))

    def top_left(i):
        x0, _, _, y1 = exact_bbox(loops[i]["start"], loops[i]["segments"])
        return (-round(y1, 6), round(x0, 6))

    parts = []
    for n, i in enumerate(sorted(outers, key=top_left), start=1):
        lp = loops[i]
        x0, y0, _, _ = exact_bbox(lp["start"], lp["segments"])
        outline = _translate(lp["start"], lp["segments"], -x0, -y0)
        features = []
        handles = list(lp["handles"])
        for h, hl in enumerate(loops):
            if hl["parent"] != i or hl["depth"] % 2 == 0:
                continue
            handles += hl["handles"]
            if hl["circle"]:
                (cx, cy), r = hl["circle"]
                features.append(
                    {
                        "type": "hole",
                        "centre": [cx - x0, cy - y0],
                        "diameter_mm": 2 * r,
                        "purpose": None,
                    }
                )
            else:
                o = _orient(hl, ccw=True)
                features.append(
                    {
                        "type": "hole",
                        "outline": _translate(o["start"], o["segments"], -x0, -y0),
                        "purpose": None,
                    }
                )
        flags = [
            "origin: lower-left corner of the outline's bounding box; orientation as drawn in the DXF"
        ]
        mine = text_by_part.get(i, [])
        label = mine[0][1] if len(mine) == 1 else None
        if len(mine) > 1:
            flags.append(f"{len(mine)} texts inside the outline; no label chosen")
            for pt, s, h in mine:
                features.append({"type": "mark", "text": s, "at": [pt[0] - x0, pt[1] - y0]})
        parts.append(
            {
                "id": f"{prefix}{n}",
                "label": label,
                "qty": 1,
                "mirror": False,
                "material": None,
                "grain_deg": None,
                "outline": outline,
                "features": features,
                "provenance": {
                    "source": getattr(path, "name", str(path)),
                    "kind": "dxf",
                    "units": unit,
                    "transform": [[k, 0.0, -x0], [0.0, k, -y0]],
                    "entities": handles,
                    "tool": TOOL,
                    "version": __version__,
                },
                "status": "reference",
                "flags": flags,
            }
        )
    stray = [{"text": s, "at": list(pt)} for pt, s, h in text_by_part.get(None, [])]
    return {
        "units": unit,
        "parts": parts,
        "open_paths": open_paths,
        "max_gap_closed_mm": max_gap,
        "branch_points": branches,
        "ignored": ignored,
        "stray_text": stray,
        "sheet_borders_mm": borders,
        "tabs_bridged": len(tabs),
        "max_tab_mm": max(tabs, default=0.0),
        "warnings": warnings,
    }
