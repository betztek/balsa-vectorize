"""Values computed from the part model (part-model.md), never stored in part files."""


def fit_for(material_id, plan):
    fit = plan["fit"]
    return fit.get(material_id, fit["default"])


def notch_width(notch, plan):
    """Mated material's thickness (measured if known, else nominal) + its fit allowance."""
    mated = {m["id"]: m for m in plan["materials"]}[notch["mates"]]
    thickness = mated.get("measured_thickness_mm") or mated["nominal_thickness_mm"]
    return thickness + fit_for(notch["mates"], plan)["fit_mm"]
