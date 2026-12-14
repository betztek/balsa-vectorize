"""Synthetic airframes with known 3D geometry: ground truth for the assembly checks
(docs/ASSEMBLY.md). Coordinates are the generator's definitions, never measured.

wing_panel(): rib R1 at six stations in a flat wing panel, top and bottom spars through
its notches, dihedral at the root, the left panel mirrored from the right.
"""

import copy
import json
from pathlib import Path

import yaml

from balsa_vectorize import __version__
from balsa_vectorize.synth import SPAR_MATERIAL, _plan, rib_r1

STATIONS = [20.0, 80.0, 140.0, 200.0, 260.0, 320.0]
SPAR_SPAN = (10.0, 330.0)  # spar ends, panel y; clear of the centreline and the tip rib
DIHEDRAL_DEG = 5.0
WING_AT = [100.0, 0.0, 20.0]
SPAR_X = 50.0  # R1's notch centres
RIB_TOP = 18.0


def _spar_side(plan):
    m = {x["id"]: x for x in plan["materials"]}[SPAR_MATERIAL]
    return m["nominal_thickness_mm"]


def wing_panel():
    """(plan, parts, assembly) for the synthetic wing: dicts as the files hold them."""
    plan = _plan(300, {"id": "synth-wing", "title": "Synthetic wing panel"})
    plan["sheets"] = []  # view sheets come with placement from views (ASSEMBLY.md, A3)
    rib = rib_r1()
    rib["qty"] = 2 * len(STATIONS)
    s = _spar_side(plan)
    spars = {"spar-top": RIB_TOP - s / 2, "spar-bottom": s / 2}
    assembly = {
        "version": 0,
        "origin": "synthetic: wing leading edge root at (100, 0, 20)",
        "views": [],
        "groups": [
            {"id": "wing", "at": list(WING_AT)},
            {
                "id": "wing-r",
                "parent": "wing",
                "at": [0.0, 0.0, 0.0],
                "rotate": [{"axis": "x", "deg": DIHEDRAL_DEG, "label": "dihedral",
                            "source": {"from": "synthetic"}}],
            },
            {"id": "wing-l", "mirror_of": "wing-r"},
        ],
        "instances": [
            {
                "id": f"r1-{i + 1}",
                "part": rib["id"],
                "group": "wing-r",
                "at": [0.0, y, 0.0],
                "axes": {"x": "+x", "y": "+z"},
                "source": {"from": "synthetic"},
            }
            for i, y in enumerate(STATIONS)
        ],
        "members": [
            {
                "id": name,
                "material": SPAR_MATERIAL,
                "group": "wing-r",
                "path": [[SPAR_X, SPAR_SPAN[0], z], [SPAR_X, SPAR_SPAN[1], z]],
                "width_dir": [0.0, 0.0, 1.0],
                "roll_deg": 0.0,
                "source": {"from": "synthetic"},
            }
            for name, z in spars.items()
        ],
        "unplaced": [],
        "flags": [(f"synthetic: exact ground truth from balsa_vectorize.synth_airframe "
                  f"{__version__}")],
    }
    return plan, {rib["id"]: rib}, assembly


def write_wing_plan(out_dir):
    """Write the synthetic wing as a plan directory: plan.yaml, parts/, assembly.yaml."""
    plan, parts, assembly = wing_panel()
    out = Path(out_dir)
    (out / "parts").mkdir(parents=True, exist_ok=True)
    (out / "plan.yaml").write_text(yaml.safe_dump(plan, sort_keys=False))
    (out / "assembly.yaml").write_text(yaml.safe_dump(assembly, sort_keys=False))
    for pid, part in parts.items():
        (out / "parts" / f"{pid}.json").write_text(json.dumps(part, indent=2) + "\n")
    return {"plan": str(out / "plan.yaml"), "assembly": str(out / "assembly.yaml"),
            "parts": sorted(parts)}


def variant(wing, change):
    """A deep copy of (plan, parts, assembly) with `change(plan, parts, assembly)` applied:
    for seeding faults in tests."""
    w = copy.deepcopy(wing)
    change(*w)
    return w
