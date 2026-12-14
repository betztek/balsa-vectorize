"""Review annotations: what the owner marked on a review page (docs/REVIEW-PAGE.md H).

The page exports one JSON file: verdicts per part (approve, reject) and marks (a pin or a
box, a kind, a note) in sheet units and, when made on a part, in part mm. This module reads
that file against the plan as it is now: a "missing" box becomes a region proposal for
plan.yaml, other marks become issues, and verdicts can be applied to the part files.
"""

import datetime
import hashlib
import json
from pathlib import Path

import yaml

FORMAT = "bv-review-annotations"
VERSION = 1
KINDS = ("outline", "missing", "notch", "hole", "note")
VERDICTS = ("approve", "reject")


class AnnotationError(Exception):
    pass


def part_hash(path):
    """Fingerprint of one part file as the page was built from it."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def build_hash(plan_path, part_hashes):
    """Fingerprint of a plan's review build: plan.yaml and every part file in it."""
    h = hashlib.sha256(Path(plan_path).read_bytes())
    for pid in sorted(part_hashes):
        h.update(f"\n{pid}:{part_hashes[pid]}".encode())
    return h.hexdigest()[:16]


def _parts(parts_dir):
    return {json.loads(f.read_text())["id"]: f for f in sorted(Path(parts_dir).glob("*.json"))}


def _box(b):
    if not (isinstance(b, list) and len(b) == 4 and all(isinstance(x, int | float) for x in b)):
        raise AnnotationError(f"box must be [u0, v0, u1, v1], got {b!r}")
    u0, v0, u1, v1 = (float(x) for x in b)
    return [min(u0, u1), min(v0, v1), max(u0, u1), max(v0, v1)]


def _point(p):
    if not (isinstance(p, list) and len(p) == 2 and all(isinstance(x, int | float) for x in p)):
        raise AnnotationError(f"point must be [u, v], got {p!r}")
    return [float(p[0]), float(p[1])]


def read(path, plan_path, parts_dir=None):
    """Check an exported annotations file against the plan and sort its contents.

    Returns {plan, build: {file, now, same}, verdicts, regions, issues, warnings}."""
    plan_path = Path(plan_path)
    plan = yaml.safe_load(plan_path.read_text())
    parts_dir = Path(parts_dir) if parts_dir else plan_path.parent / "parts"
    try:
        doc = json.loads(Path(path).read_text())
    except json.JSONDecodeError as e:
        raise AnnotationError(f"not JSON: {e}") from e
    if doc.get("format") != FORMAT or doc.get("version") != VERSION:
        raise AnnotationError(f"not a {FORMAT} v{VERSION} file")
    if doc.get("plan", {}).get("id") != plan["id"]:
        raise AnnotationError(
            f"file is for plan {doc.get('plan', {}).get('id')!r}, not {plan['id']!r}")
    files = _parts(parts_dir)
    hashes = {pid: part_hash(f) for pid, f in files.items()}
    now = build_hash(plan_path, hashes)
    sheets = {s["id"]: s for s in plan.get("sheets", [])}
    warnings = []
    if doc.get("build", {}).get("hash") != now:
        warnings.append("the parts changed since this page was built: check each mark")

    verdicts = []
    for pid, v in sorted(doc.get("verdicts", {}).items()):
        if v.get("verdict") not in VERDICTS:
            raise AnnotationError(f"part {pid}: verdict must be one of {VERDICTS}")
        current = hashes.get(pid)
        verdicts.append({
            "part": pid,
            "verdict": v["verdict"],
            "note": v.get("note") or "",
            "date": v.get("date"),
            "part_unchanged": current is not None and current == v.get("part_hash"),
            "exists": pid in files,
        })

    regions, issues = [], []
    for a in doc.get("annotations", []):
        kind = a.get("kind")
        if kind not in KINDS:
            raise AnnotationError(f"annotation {a.get('id')}: kind must be one of {KINDS}")
        sid = a.get("sheet")
        if sid not in sheets:
            raise AnnotationError(f"annotation {a.get('id')}: no sheet {sid!r} in the plan")
        at = a.get("at", {})
        entry = {"id": a.get("id"), "kind": kind, "text": a.get("text") or "", "sheet": sid,
                 "part": a.get("part")}
        if "box" in at:
            entry["box"] = _box(at["box"])
        elif "point" in at:
            entry["point"] = _point(at["point"])
        else:
            raise AnnotationError(f"annotation {a.get('id')}: needs at.box or at.point")
        if "part_mm" in a:
            pm = a["part_mm"]
            entry["part_mm"] = {"box": _box(pm["box"])} if "box" in pm else \
                {"point": _point(pm["point"])}
        if entry["part"] and entry["part"] not in files:
            warnings.append(f"annotation {entry['id']}: part {entry['part']!r} no longer exists")
        if kind == "missing" and "box" in entry:
            vector = sheets[sid].get("kind") == "vector"
            regions.append({
                "id": f"ann-{entry['id']}",
                "label": entry["text"] or None,
                "sheet": sid,
                ("box_mm" if vector else "box_px"): [round(x, 2) for x in entry["box"]],
                "material": None,
                "qty": None,
                "flags": [(f"from the owner's review mark {entry['id']}: "
                           f"{entry['text'] or 'missing part'}")],
            })
        else:
            if kind == "missing":
                entry["needs"] = "a box around the part, to trace it"
            issues.append(entry)
    return {
        "plan": plan["id"],
        "build": {"file": doc.get("build", {}).get("hash"), "now": now,
                  "same": doc.get("build", {}).get("hash") == now},
        "verdicts": verdicts,
        "regions": regions,
        "issues": issues,
        "warnings": warnings,
    }


def apply_verdicts(report, parts_dir, today=None):
    """Write the owner's verdicts into the part files. Only for parts unchanged since the
    page was built: a verdict on an older trace says nothing about the new one.
    approve: status approved, flag "approved (owner, date)". reject: status traced, flag
    "rejected (owner, date): note". Returns the part ids changed and the ones skipped."""
    today = today or datetime.date.today().isoformat()
    files = _parts(parts_dir)
    changed, skipped = [], []
    for v in report["verdicts"]:
        if not (v["exists"] and v["part_unchanged"]):
            skipped.append({"part": v["part"], "why": "changed or gone since the page was built"})
            continue
        f = files[v["part"]]
        part = json.loads(f.read_text())
        date = v["date"] or today
        note = f": {v['note']}" if v["note"] else ""
        flags = [x for x in part.get("flags", [])
                 if not x.startswith(("approved (owner", "rejected (owner"))]
        if v["verdict"] == "approve":
            part["status"] = "approved"
            flags.append(f"approved (owner, {date}){note}")
        else:
            part["status"] = "traced"
            flags.append(f"rejected (owner, {date}){note}")
        part["flags"] = flags
        f.write_text(json.dumps(part, indent=2) + "\n")
        changed.append(v["part"])
    return {"changed": changed, "skipped": skipped}
