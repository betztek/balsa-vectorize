# Part data model

Status: proposed 2026-12-11, owner review pending. Version 0.
Defaults below (coordinates, outline segments, notches, synthetic fit) shown to the owner
2026-12-12; the owner may still change them.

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
  truth.yaml           # synthetic plans only: degradation parameters, seed, break points
  out/                 # generated SVG/DXF, nested sheets
```

## plan.yaml

- `id`, `title`, `designer`, `source` (where the scan came from), `license`
- `sheets`: list of `{id, file, dpi, line_mm?, calibration}`. `file` is relative to the
  plan directory. `line_mm`: drawn line width, synthetic sheets only. `calibration` =
  `{mm_per_px: [x, y], rotation_deg, skew_deg, references}`, `references` being the
  reference dimensions it was fitted to, each `{label, expected_mm, measured_px}`.
  The paper's distortion, in paper mm (X right, Y down), is M = R(rotation) · K(skew) ·
  S(1/(k·mm_per_px)), k = dpi / 25.4: R(a) = [[cos a, sin a], [−sin a, cos a]] (positive
  = counterclockwise on screen), K(s) = [[1, tan s], [0, 1]], S = per-axis scale.
- `materials`: `{id, kind (sheet|strip|ply), nominal_thickness_mm, measured_thickness_mm?,
  width_mm?, grain}`. Nominal comes from the plan; measured from calipers.
- `fit`: `{default: {fit_mm, kerf_mm}, <material id>: {fit_mm, kerf_mm}}`, mm. A notch
  uses the entry for its mated material, else `default` (assumed, 2026-12-12).

## parts/<part-id>.json

| Field | Meaning |
|---|---|
| `id`, `label` | `w3`; label as printed on the plan ("W3") |
| `qty`, `mirror` | how many; whether pairs are mirrored |
| `material` | id from `plan.yaml` |
| `grain_deg` | grain direction relative to the part's x axis |
| `outline` | closed path in mm, part-local coordinates: lines, arcs, cubic splines |
| `features` | list of typed features, below |
| `provenance` | `sheet` id, `transform` (sheet px → part mm, below), `crop_px` `[u0, v0, u1, v1]`, `tool`, `version` |
| `status` | `traced` → `verified` → `approved` (only the owner sets `approved`); `generated` for synthetic ground truth |
| `flags` | open questions, e.g. "outline hidden under hatching at TE" |

Feature types (start small, add when a real plan needs one):

- `notch`: on an outline edge; `mates` (material or part id), `edge`, `position_mm`,
  `depth_mm` (below). Width is computed: mated thickness + fit. Never stored as a number.
- `hole`: `centre` [x, y], `diameter_mm`, `purpose` (lightening, dowel, wire, or `null`
  when the plan doesn't say; a traced hole starts `null`). Circular only for now; a
  shaped hole gets an `outline` when a plan needs one.
- `slot`: internal through-slot; `mates`, length.
- `mark`: engrave-only line or text (rib position, part label).

## Coordinates

Part-local, mm. Ribs: origin at the leading edge, x along the chord toward the trailing
edge, y up. Other parts state their origin in `flags` until they get a rule of their own
(synthetic former F1: bottom centre, x right, y up).

## Outline

```json
"outline": {
  "start": [150.0, 0.0],
  "segments": [
    {"type": "line", "to": [150.0, 2.0]},
    {"type": "cubic", "c1": [110.0, 8.0], "c2": [80.0, 18.0], "to": [60.0, 18.0]},
    {"type": "arc", "to": [5.0, 0.0], "radius": 5.0, "ccw": true, "large": false}
  ]
}
```

- Closed: the last segment's `to` equals `start`. Counterclockwise (y up), so the part's
  inside is left of the direction of travel.
- `line`: straight to `to`.
- `cubic`: cubic Bézier with control points `c1`, `c2`, ending at `to`.
- `arc`: circular arc to `to` with `radius`. `ccw` is the direction of travel; `large`
  picks the arc over 180°. Same meaning as SVG's sweep and large-arc flags.
- The outline is the part without notches; notches are cut from it at render and export.

## Notches

- `edge`: index into `outline.segments`: a line or an arc (a former's stringer notches sit
  on its curved top). A notch on a cubic is an error until a plan needs one.
- `position_mm`: distance along the edge from its start to the notch centre line, along
  the arc for an arc edge.
- `depth_mm`: normal to the edge, into the part. On an arc the notch is a rectangle square
  to the edge at its centre (walls parallel to the radius there, not radial); its mouth
  corners sit where the walls meet the arc. `docs/DECISIONS.md`, 2026-12-13.
- `across` (optional): which side of the mated strip crosses the notch, `thickness`
  (default, a spar on edge) or `width` (a spar laid flat). `docs/DECISIONS.md`, 2026-12-12.
- Width = that side of the mated material (`measured_*` when set, else nominal) + fit.
- A traced notch whose width matches no material has `mates: null` and
  `measured_width_mm`, and its part carries a flag, until a person picks the material.

## Fit and kerf

Synthetic parts: fit 0 and kerf 0, so the rendered notch is exactly the spar's thickness.

## Sheet pixels

Pixel coordinates are continuous, origin at the top-left corner of the top-left pixel, x
right, y down; pixel (i, j) covers [i, i+1) × [j, j+1). `provenance.transform` maps sheet
px to part mm as a 2×3 affine matrix `[[a, b, c], [d, e, f]]`: x = a·u + b·v + c,
y = d·u + e·v + f.

## Generated, not traced

Notch and slot widths, kerf offsets and mirrored copies are computed at export. Interpolated
ribs on tapered wings (plan shows root and tip only) are generated from the two drawn ribs
and flagged as generated.
