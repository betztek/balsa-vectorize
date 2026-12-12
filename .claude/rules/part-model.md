# Part data model

Status: proposed 2026-12-11, owner review pending. Version 0.

The part model is the source of truth. SVG and DXF are outputs generated from it,
never edited by hand and never read back as input.

## Why it carries meaning, not just lines

A notch stored as "a 1.6 mm gap at x=12" breaks when the spar changes. A notch stored as
"mates spar `main-spar`, width = that spar's thickness + fit" survives a material change
or a rescale. Later goals (3D assembly checks, rescaling to real stock sizes, airfoil
swaps) depend on this.

## Files per plan

```
<plan-id>/
  plan.yaml            # source sheets, calibration, materials, stock list
  parts/<part-id>.json # one file per distinct part
  assembly.yaml        # where parts sit relative to each other (later phase)
  out/                 # generated SVG/DXF, nested sheets
```

## plan.yaml

- `id`, `title`, `designer`, `source` (where the scan came from), `license`
- `sheets`: list of `{id, file, dpi, calibration}`. `calibration` = per-axis scale
  (mm per px in X and Y), rotation, and the reference dimensions it was fitted to,
  each with `{label, expected_mm, measured_px}`.
- `materials`: `{id, kind (sheet|strip|ply), nominal_thickness_mm, measured_thickness_mm?,
  width_mm?, grain}`. Nominal comes from the plan; measured from calipers.
- `fit`: default fit allowance and kerf per material, mm.

## parts/<part-id>.json

| Field | Meaning |
|---|---|
| `id`, `label` | `w3`; label as printed on the plan ("W3") |
| `qty`, `mirror` | how many; whether pairs are mirrored |
| `material` | id from `plan.yaml` |
| `grain_deg` | grain direction relative to the part's x axis |
| `outline` | closed path in mm, part-local coordinates: lines, arcs, cubic splines |
| `features` | list of typed features, below |
| `provenance` | sheet id, the transform from sheet px to part mm, crop box, tool + version |
| `status` | `traced` → `verified` → `approved` (only the owner sets `approved`) |
| `flags` | open questions, e.g. "outline hidden under hatching at TE" |

Feature types (start small, add when a real plan needs one):

- `notch`: on an outline edge; `mates` (material or part id), `depth_mm`, `position`
  along the edge. Width is computed: mated thickness + fit. Never stored as a number.
- `hole`: centre, diameter or outline; `purpose` (lightening, dowel, wire).
- `slot`: internal through-slot; `mates`, length.
- `mark`: engrave-only line or text (rib position, part label).

## Generated, not traced

Notch and slot widths, kerf offsets and mirrored copies are computed at export. Interpolated
ribs on tapered wings (plan shows root and tip only) are generated from the two drawn ribs
and flagged as generated.
