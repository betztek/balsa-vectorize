"""3D assembly: place parts and strips from assembly.yaml, build solids, check them
(docs/ASSEMBLY.md; schema in .claude/rules/part-model.md).

Model frame: x aft, y right, z up, mm. A flat part is its outline with notches cut and
holes, extruded through its material's thickness and centred on its mid-plane. A member
(strip) is its material's rectangle swept along its centreline polyline.
"""

import itertools
import json
import math
from pathlib import Path

import manifold3d as m3d
import numpy as np
import yaml

from balsa_vectorize.part import hole_polylines, notch_geometry, notches, outline_polyline

TOL_MM = 0.01  # geometric equality: seats closer than this are exact
INTERFERENCE_MM = 0.1  # overlaps thinner than this are noise (ASSEMBLY.md, assumed)
SPAR_LINE_MM = 0.1  # notch floor off its strip's line by more than this: warn (assumed)

_AXES = {"x": 0, "y": 1, "z": 2}


def load_plan_dir(plan_dir):
    """(plan, parts by id, assembly) from a plan directory."""
    d = Path(plan_dir)
    plan = yaml.safe_load((d / "plan.yaml").read_text())
    assembly = yaml.safe_load((d / "assembly.yaml").read_text())
    parts = {}
    for f in sorted((d / "parts").glob("*.json")):
        part = json.loads(f.read_text())
        parts[part["id"]] = part
    return plan, parts, assembly


# --- frames ---------------------------------------------------------------------------

def _rot(axis, deg):
    """Right-handed turn about a model axis, as a 3x3 matrix."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    i = _AXES[axis]
    j, k = (i + 1) % 3, (i + 2) % 3
    r = np.eye(3)
    r[j, j], r[j, k], r[k, j], r[k, k] = c, -s, s, c
    return r


def _turns(rotate):
    r = np.eye(3)
    for t in rotate or []:
        r = r @ _rot(t["axis"], t["deg"])
    return r


def _affine(r, at):
    a = np.eye(4)
    a[:3, :3] = r
    a[:3, 3] = at
    return a


def _dir(name):
    """'+x', '-z' -> unit vector."""
    v = np.zeros(3)
    v[_AXES[name[-1]]] = -1.0 if name.startswith("-") else 1.0
    return v


MIRROR_Y = np.diag([1.0, -1.0, 1.0, 1.0])


def group_frames(assembly):
    """{group id: 4x4 group -> model}. A group's frame is its parent's frame, moved to
    `at`, then turned by `rotate` in order. `mirror_of` reflects that group across y = 0."""
    groups = {g["id"]: g for g in assembly.get("groups", [])}
    done = {}

    def frame(gid, seen=()):
        if gid in done:
            return done[gid]
        if gid in seen:
            raise ValueError(f"assembly: group cycle through {gid!r}")
        g = groups[gid]
        if "mirror_of" in g:
            f = MIRROR_Y @ frame(g["mirror_of"], seen + (gid,))
        else:
            parent = frame(g["parent"], seen + (gid,)) if g.get("parent") else np.eye(4)
            f = parent @ _affine(_turns(g.get("rotate")), g.get("at", [0.0, 0.0, 0.0]))
        done[gid] = f
        return f

    for gid in groups:
        frame(gid)
    return done


def world_point(assembly, group, p):
    """A point in a group's frame, in model mm."""
    f = group_frames(assembly)[group]
    return (f @ np.append(np.asarray(p, float), 1.0))[:3]


def _expand_mirrors(assembly, key):
    """Items of `key` (instances or members) with copies for each mirrored group:
    id `<id>@<group>`."""
    items = list(assembly.get(key, []))
    for g in assembly.get("groups", []):
        if "mirror_of" in g:
            for it in assembly.get(key, []):
                if it["group"] == g["mirror_of"]:
                    c = dict(it)
                    c["id"] = f"{it['id']}@{g['id']}"
                    c["group"] = g["id"]
                    c["mirrored_from"] = it["id"]
                    items.append(c)
    return items


def instance_frame(assembly, inst, frames=None):
    """4x4 part-local -> model: group frame, moved to `at`, `rotate`, then `axes`."""
    frames = frames or group_frames(assembly)
    ax = inst.get("axes", {"x": "+x", "y": "+y"})
    x, y = _dir(ax["x"]), _dir(ax["y"])
    if abs(x @ y) > 1e-9:
        raise ValueError(f"instance {inst['id']}: axes x and y must be square to each other")
    a = np.column_stack([x, y, np.cross(x, y)])
    return frames[inst["group"]] @ _affine(_turns(inst.get("rotate")) @ a, inst["at"])


# --- materials and solids -------------------------------------------------------------

def _materials(plan):
    return {m["id"]: m for m in plan["materials"]}


def _thickness(mat):
    return mat.get("measured_thickness_mm") or mat["nominal_thickness_mm"]


def _width(mat):
    return mat.get("measured_width_mm") or mat.get("width_mm") or _thickness(mat)


def _m3x4(f):
    return [list(map(float, row)) for row in f[:3, :4]]


def part_solid(part, plan):
    """The part in part-local mm: outline with notches cut, minus holes, extruded through
    its thickness, z from -t/2 to t/2."""
    t = _thickness(_materials(plan)[part["material"]])
    cs = m3d.CrossSection([_open(outline_polyline(part, plan))])
    for h in hole_polylines(part):
        cs = cs - m3d.CrossSection([_open(h)])
    return m3d.Manifold.extrude(cs, t).translate((0.0, 0.0, -t / 2))


def _open(pts):
    pts = [tuple(p) for p in pts]
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) < 1e-12:
        pts = pts[:-1]
    return pts


def _member_axes(path_dir, width_dir, roll_deg):
    """Unit tangent u, thickness direction v and width direction w of a strip."""
    u = path_dir / np.linalg.norm(path_dir)
    w = np.asarray(width_dir, float)
    w = w - (w @ u) * u
    if np.linalg.norm(w) < 1e-9:
        raise ValueError("member: width_dir runs along the path")
    w /= np.linalg.norm(w)
    if roll_deg:
        r = math.radians(roll_deg)  # turn w about u (Rodrigues; w is square to u)
        w = w * math.cos(r) + np.cross(u, w) * math.sin(r)
    v = np.cross(w, u)
    return u, v, w


def member_segments(member, plan, frame):
    """Each straight run of a member in model mm: (p0, p1, u, v, w, thickness, width)."""
    mat = _materials(plan)[member["material"]]
    t, wd = _thickness(mat), _width(mat)
    pts = [(frame @ np.append(np.asarray(p, float), 1.0))[:3] for p in member["path"]]
    r = frame[:3, :3]
    wdir = r @ np.asarray(member.get("width_dir", [0.0, 0.0, 1.0]), float)
    out = []
    for p0, p1 in itertools.pairwise(pts):
        u, v, w = _member_axes(p1 - p0, wdir, member.get("roll_deg", 0.0))
        out.append((p0, p1, u, v, w, t, wd))
    return out


def member_solid(segments):
    solid = None
    for p0, p1, u, v, w, t, wd in segments:
        length = float(np.linalg.norm(p1 - p0))
        box = m3d.Manifold.cube((length, t, wd)).translate((0.0, -t / 2, -wd / 2))
        box = box.transform(_m3x4(_affine(np.column_stack([u, v, w]), p0)))
        solid = box if solid is None else solid + box
    return solid


# --- checks ---------------------------------------------------------------------------

def _finding(kind, severity, items, size_mm=None, at=None, **extra):
    f = {"kind": kind, "severity": severity, "items": items}
    if size_mm is not None:
        f["size_mm"] = round(float(size_mm), 4)
    if at is not None:
        f["at_mm"] = [round(float(c), 3) for c in at]
    f.update(extra)
    return f


def _seat(notch, segs, tol):
    """Where a strip crosses the part's plane, relative to the notch: offset along the
    edge, distance in from the edge, and the strip's half extents along both."""
    c, t_dir, n_dir, normal = notch["c"], notch["t"], notch["n"], notch["normal"]
    best = None
    for p0, p1, u, v, w, t, wd in segs:
        denom = (p1 - p0) @ normal
        if abs(denom) < 1e-12:
            continue
        s = ((c - p0) @ normal) / denom
        if s < -1e-9 or s > 1 + 1e-9:
            continue
        p = p0 + s * (p1 - p0)
        d = p - c
        he_t = abs(v @ t_dir) * t / 2 + abs(w @ t_dir) * wd / 2
        he_n = abs(v @ n_dir) * t / 2 + abs(w @ n_dir) * wd / 2
        dt, dn = d @ t_dir, d @ n_dir
        reach = notch["width"] / 2 + he_t + tol
        if abs(dt) > reach or dn < -he_n - tol or dn > notch["depth"] + he_n + tol:
            continue
        if best is None or abs(dt) < abs(best["dt"]):
            best = {"p": p, "dt": dt, "dn": dn, "he_t": he_t, "he_n": he_n}
    return best


def _world_notches(inst_id, part, plan, f):
    r = f[:3, :3]
    normal = r @ np.array([0.0, 0.0, 1.0])
    normal /= np.linalg.norm(normal)
    out = []
    for feat, g in zip(notches(part), notch_geometry(part, plan)):
        n2 = np.array([g["inward"][0], g["inward"][1], 0.0])
        t2 = np.array([g["inward"][1], -g["inward"][0], 0.0])  # direction of travel
        out.append({
            "instance": inst_id, "feature": feat, "mates": feat["mates"],
            "c": (f @ np.array([g["centre"][0], g["centre"][1], 0.0, 1.0]))[:3],
            "n": r @ n2, "t": r @ t2, "normal": normal,
            "width": g["width_mm"], "depth": g["depth_mm"], "shape": g["shape"],
        })
    return out


def _extents(solid, frame):
    """Size of a solid's bounding box along a frame's axes (a rigid frame, or a mirror)."""
    inv = np.linalg.inv(frame)
    bb = solid.transform(_m3x4(inv)).bounding_box()
    return [bb[k + 3] - bb[k] for k in range(3)]


def _bbox_overlap(a, b):
    return all(a[i] < b[i + 3] and b[i] < a[i + 3] for i in range(3))


def _line_residuals(points):
    """Distance of each point from the total-least-squares line through them."""
    p = np.asarray(points)
    c = p.mean(axis=0)
    _, _, vt = np.linalg.svd(p - c)
    d = p - c
    along = d @ vt[0]
    return np.linalg.norm(d - np.outer(along, vt[0]), axis=1)


def check(plan, parts, assembly, interference_mm=INTERFERENCE_MM):
    """Build every solid and run the checks. Returns {findings, seats, bodies, summary}."""
    frames = group_frames(assembly)
    instances = _expand_mirrors(assembly, "instances")
    members = _expand_mirrors(assembly, "members")
    findings, seats, bodies = [], [], []

    member_segs = {}
    for mb in members:
        segs = member_segments(mb, plan, frames[mb["group"]])
        member_segs[mb["id"]] = segs
        p0, _, u, v, w = segs[0][:5]
        bodies.append({"id": mb["id"], "kind": "member", "material": mb["material"],
                       "solid": member_solid(segs),
                       "frame": _affine(np.column_stack([u, v, w]), p0)})

    world_notches = []
    for inst in instances:
        part = parts[inst["part"]]
        f = instance_frame(assembly, inst, frames)
        bodies.append({"id": inst["id"], "kind": "part", "part": part["id"],
                       "material": part["material"], "frame": f,
                       "solid": part_solid(part, plan).transform(_m3x4(f))})
        world_notches += _world_notches(inst["id"], part, plan, f)

    # 1, 2: seats and orphan notches
    by_material = {}
    for mb in members:
        by_material.setdefault(mb["material"], []).append(mb)
    seated = {}
    for wn in world_notches:
        label = [wn["instance"]]
        if wn["shape"] != "rect" or wn["feature"].get("angle_deg", 0.0):
            findings.append(_finding("seat-not-checked", "info", label, at=wn["c"],
                                     reason="v0 checks square rectangular notches only"))
            continue
        best = None
        for mb in by_material.get(wn["mates"], []):
            s = _seat(wn, member_segs[mb["id"]], TOL_MM)
            if s and (best is None or abs(s["dt"]) < abs(best[1]["dt"])):
                best = (mb, s)
        if best is None:
            findings.append(_finding("orphan-notch", "error", label, at=wn["c"],
                                     mates=wn["mates"]))
            continue
        mb, s = best
        items = [wn["instance"], mb["id"]]
        wall = abs(s["dt"]) + s["he_t"] - wn["width"] / 2
        gap = wn["depth"] - (s["dn"] + s["he_n"])
        seats.append({"instance": wn["instance"], "member": mb["id"],
                      "offset_mm": round(float(s["dt"]), 6),
                      "floor_gap_mm": round(float(gap), 6),
                      "proud_mm": round(float(s["he_n"] - s["dn"]), 6)})
        seated.setdefault(mb["id"], []).append(wn["c"] + wn["n"] * wn["depth"])
        if wall > TOL_MM:
            findings.append(_finding("seat-wall", "error", items, wall, s["p"]))
        if gap < -TOL_MM:
            findings.append(_finding("seat-floor-cut", "error", items, -gap, s["p"]))
        elif gap > TOL_MM:
            findings.append(_finding("seat-floor-gap", "warn", items, gap, s["p"]))

    # 3: interference
    touched = set()
    boxes = [b["solid"].bounding_box() for b in bodies]
    for i in range(len(bodies)):
        for j in range(i + 1, len(bodies)):
            if not _bbox_overlap(boxes[i], boxes[j]):
                continue
            inter = bodies[i]["solid"] ^ bodies[j]["solid"]
            vol = inter.volume()
            if vol < 1e-9:
                touched.update((bodies[i]["id"], bodies[j]["id"]))
                continue
            touched.update((bodies[i]["id"], bodies[j]["id"]))
            # The overlap's extents in each body's own frame; the smaller set wins, so a
            # thin overlap is not inflated by a tilt of the model frame.
            dims = min((_extents(inter, bodies[k]["frame"]) for k in (i, j)), key=min)
            if min(dims) > interference_mm:
                bb = inter.bounding_box()
                centre = [(bb[k] + bb[k + 3]) / 2 for k in range(3)]
                findings.append(_finding(
                    "interference", "error", [bodies[i]["id"], bodies[j]["id"]], min(dims),
                    centre, volume_mm3=round(vol, 6), box_mm=[round(d, 4) for d in dims]))

    # 2: strips that touch nothing
    for mb in members:
        if mb["id"] not in seated and mb["id"] not in touched:
            findings.append(_finding("member-loose", "warn", [mb["id"]]))

    # 5: counts
    unplaced = {u["part"] for u in assembly.get("unplaced", [])}
    placed = {}
    for inst in instances:
        placed[inst["part"]] = placed.get(inst["part"], 0) + 1
    for pid, part in parts.items():
        if pid in unplaced:
            continue
        if placed.get(pid, 0) != part["qty"]:
            findings.append(_finding("count", "error", [pid], expected=part["qty"],
                                     found=placed.get(pid, 0)))

    # 7: spar line
    for mid, pts in seated.items():
        if len(pts) < 3:
            continue
        res = _line_residuals(pts)
        k = int(np.argmax(res))
        if res[k] > SPAR_LINE_MM:
            findings.append(_finding("spar-line", "warn", [mid], res[k], pts[k]))

    summary = {s: sum(1 for f in findings if f["severity"] == s)
               for s in ("error", "warn", "info")}
    return {"findings": findings, "seats": seats, "bodies": bodies, "summary": summary}
