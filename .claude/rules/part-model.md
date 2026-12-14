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
  assembly.yaml        # where parts and strips sit in 3D (proposed; bv assemble)
  truth.yaml           # synthetic plans only: degradation parameters, seed, break points
  out/                 # generated SVG/DXF, nested sheets
```

## plan.yaml

- `id`, `title`, `designer`, `source` (where the scan came from), `license`
- `sheets`: list of `{id, file, page?, image?, kind?, dpi, line_mm?, calibration}`. `file` is
  relative to the plan directory. A sheet from a PDF names the PDF itself plus `page`
  (from 1) and, for a scan page, `image` (the xref `bv pdf-inventory` reports); tools
  extract the image at native resolution on demand, so no derived copy is committed.
  `kind`: `scan` (default) or `vector`; a vector sheet has no pixels and works in page mm. `line_mm`: drawn line
  width, synthetic sheets only. `calibration` =
  `{mm_per_px: [x, y], rotation_deg, isotropic, references, flags}`, `references` being
  the reference dimensions it was fitted to, each `{label, expected_mm, p0_px, p1_px}`
  (Calibration). On a vector sheet, "px" are page mm. Synthetic sheets record the
  generator's distortion instead: `{mm_per_px, rotation_deg, skew_deg, references}` with
  references `{label, expected_mm, measured_px}`. In paper mm (X right, Y down) it is
  M = R(rotation) · K(skew) · S(1/(k·mm_per_px)), k = dpi / 25.4: R(a) = [[cos a, sin a],
  [−sin a, cos a]] (positive = counterclockwise on screen), K(s) = [[1, tan s], [0, 1]],
  S = per-axis scale.
- `regions`: where each part is drawn, before it is traced: `{id, label, sheet, box_px |
  box_mm, material, qty, flags?}` (`flags` carry into the traced part file). Claude's segmentation (a judgment, not a measurement); the
  input for `bv crop` and the tracer. `material` may be the plan's wording until
  `materials` exists.
- `materials`: `{id, kind (sheet|strip|ply), nominal_thickness_mm, measured_thickness_mm?,
  width_mm?, grain}`. Nominal comes from the plan; measured from calipers.
- `fit`: `{default: {fit_mm, kerf_mm}, <material id>: {fit_mm, kerf_mm}}`, mm. A notch
  uses the entry for its mated material, else `default` (assumed, 2026-12-12).
- `notch_walls`: which way traced rect notches' walls run, set by `bv make-part`. A mode,
  or `{default: mode, <part id>: mode}`. `drawn` (default): as the tracer read the
  drawing. `surface`: square to the notch's own edge, flush to the surface. `spar-axis`:
  along the axis the part's notch walls share (their mean, notches within 10 deg of each
  other as lines; others stay as drawn). A slot deeper than 3 widths (a tip or tongue
  slot) stays as drawn in every mode. Anything but `drawn` is a deliberate correction
  of the drawing (a poor drawing, or a re-engineered part): the part records it in
  `provenance.notch_walls` and a flag (owner, 2026-12-14).

## parts/<part-id>.json

| Field | Meaning |
|---|---|
| `id`, `label` | `w3`; label as printed on the plan ("W3") |
| `qty`, `mirror` | how many; whether pairs are mirrored |
| `material` | id from `plan.yaml` |
| `grain_deg` | grain direction relative to the part's x axis |
| `outline` | closed path in mm, part-local coordinates: lines, arcs, cubic splines |
| `features` | list of typed features, below |
| `provenance` | `sheet` id, `transform` (sheet px → part mm, below), `crop_px` `[u0, v0, u1, v1]` (the region's box), `tool`, `version`; traced parts also `fit_tol_mm`; `notch_walls` `{mode, set_by, changed: [{notch, drawn_angle_deg, angle_deg}]}` when plan.yaml corrects the drawn walls (`notch` indexes the part's notches) |
| `status` | `traced` → `verified` → `approved` (only the owner sets `approved`); `generated` for synthetic ground truth; `reference` for a part imported from a third-party CAD file (below) |
| `flags` | open questions, e.g. "outline hidden under hatching at TE" |

Feature types (start small, add when a real plan needs one):

- `notch`: on an outline edge; `mates` (material or part id), `edge`, `position_mm`,
  `depth_mm` (below). Width is computed: mated thickness + fit. Never stored as a number.
- `hole`: `centre` [x, y] and `diameter_mm` for a circle, else `outline` (same format as
  the part outline, counterclockwise; imported DXF parts have shaped holes, 2026-12-13);
  `purpose` (lightening, dowel, wire, or `null` when the plan doesn't say; a traced or
  imported hole starts `null`).
- `slot`: internal through-slot; `mates`, length.
- `mark`: engrave-only line or text (rib position, part label).

## Coordinates

Part-local, mm. Ribs: origin at the leading edge, x along the chord toward the trailing
edge, y up. Other parts state their origin in `flags` until they get a rule of their own
(synthetic former F1: bottom centre, x right, y up).

`bv make-part` (traced parts, 2026-12-13) puts the origin at the outline's bounding-box
lower-left corner, axes as traced, and says so in `flags`. For a flat-bottom rib drawn with
its leading edge on the left that is the rib rule; other ribs are not yet turned to it.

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
- `angle_deg` (optional, default 0): how far the walls turn from the edge's inward normal
  at the notch centre, counterclockwise positive (y up). The walls stay parallel and the
  floor square to them; the width is measured square to the walls, and `depth_mm` runs
  along the walls from the edge at `position_mm` to the floor. Under 80 deg either way.
  Only mouths are checked for overlap, not turned walls. A former's longeron
  notches run along the fuselage, not square to the former's edge (Guillow's half
  formers). `docs/DECISIONS.md`, 2026-12-14.
- `across` (optional): which side of the mated strip crosses the notch, `thickness`
  (default, a spar on edge) or `width` (a spar laid flat). `docs/DECISIONS.md`, 2026-12-12.
- `across: diagonal`: a strip set on edge (turned 45 deg, a leading edge "set on edge"):
  the width is across its corners, sqrt(thickness^2 + width^2). `docs/DECISIONS.md`,
  2026-12-14.
- `shape` (optional): `rect` (default) or `v`. A V's walls run straight from the mouth
  corners (width apart, on the edge) to an apex `depth_mm` in from the edge at
  `position_mm`; seated to its centre a square strip on edge needs depth = width / 2
  (90 deg). Line edges only, no `angle_deg`, no spill past the edge (assumed, 2026-12-14).
- Width = that side of the mated material (`measured_*` when set, else nominal) + fit.
- A traced notch whose width matches no material has `mates: null` and
  `measured_width_mm`, and its part carries a flag, until a person picks the material.

## Fit and kerf

Synthetic parts: fit 0 and kerf 0, so the rendered notch is exactly the spar's thickness.

Export (`bv export-dxf`) cuts notches at mated size + fit. Kerf offset is not implemented
yet: a plan with `kerf_mm` other than 0 is refused (`docs/DECISIONS.md`, 2026-12-13).

Fit and kerf belong to the cut, not the plan (owner, 2026-12-14): they vary per stock
batch, material and machine setup. plan.yaml `fit` stays as a starting default; export will
take per-material, per-setup values that override it (planned, `docs/STATUS.md`).

## Sheet pixels

Pixel coordinates are continuous, origin at the top-left corner of the top-left pixel, x
right, y down; pixel (i, j) covers [i, i+1) × [j, j+1). `provenance.transform` maps sheet
px to part mm as a 2×3 affine matrix `[[a, b, c], [d, e, f]]`: x = a·u + b·v + c,
y = d·u + e·v + f.

## Reference parts (imported)

Parts read from a third-party DXF (a plan's CAD file or laser file) by `bv import-dxf`.
They are ground truth to compare traced parts against; they live in the private plans repo
only, like the plans they come from (assumed, 2026-12-12).

- `status`: `reference`. Only the owner may approve one for cutting, as with any part.
- `provenance`: `{source, kind: "dxf", units, transform, entities, tool, version}`.
  `source`: file name. `units`: `{name, mm_per_unit, from: file|caller}`; a file without
  `$INSUNITS` needs the caller to state its units, never a guess. `transform`: 2×3 affine
  from DXF drawing units to part mm (scale, then translate so the outline's bounding box
  starts at 0, 0). `entities`: DXF handles the outline came from.
- Coordinates: orientation as drawn in the DXF; origin at the bounding box's lower-left
  corner (stated in `flags`). Ribs are not yet turned to the rib rule above.
- `label`: the one TEXT/MTEXT inside the outline, else `null`. Other text inside becomes
  `mark` features.
- Loops close only within a stated tolerance (default 0.05 mm); open paths are reported,
  never forced shut. A loop inside a part is a hole; a loop inside a hole is a new part.
- Laser files leave holding tabs (short uncut gaps). Only when asked (`bridge_mm`) a gap up
  to that length is bridged with a straight line, and only where it continues the path on
  both sides (within 10°). The count and longest bridge are reported.
- Parts-sheet edges (outermost rectangles holding parts) are dropped only when asked
  (`sheet_border`); their sizes are reported.

## Calibration

Paper shrinks differently along each axis, so scale is fitted per axis: a px vector on the
sheet maps to paper mm as mm = diag(sx, sy) · R(−rotation_deg) · px, with `mm_per_px` =
[sx, sy]. `rotation_deg` is the sheet's skew (positive turns the paper's x axis toward +v).
Each reference gives two sheet points from a measuring tool and the length the plan states.
`bv calibrate` fits sx, sy by least squares on relative error and reports each reference's
residual in mm. References that all run along one axis can't separate sx and sy: the fit
falls back to one scale and flags it.

## Vector sheets

A vector PDF page works in page mm: origin at the page's top-left corner, x right, y down,
the same orientation as sheet pixels. `provenance.transform` then maps page mm to part mm,
and `crop_px` is a crop box in page mm. A PDF image's placement on its page is reported by
`bv pdf-extract` as `px_to_page_mm`, in the same 2×3 form.

## assembly.yaml

Proposed 2026-12-14. `bv assemble` reads it (2026-12-14); `views` are not used yet.
Design and checks: `docs/ASSEMBLY.md`.

Model frame: x aft, y right, z up, mm (fuselage station, butt line, water line). Every
number comes from tool output or a dimension the plan states; `source` says which.

```yaml
version: 0
origin: "front of the nose block, on the centreline and the thrust line"
views:
  - id: wing-top
    sheet: s1
    kind: top                  # top | side | front | section
    box_px: [u0, v0, u1, v1]
    axes: [x, y]               # model axes along the view's u and v (sign included: -y)
    transform: [[a, b, c], [d, e, f]]   # sheet px -> those two model axes, mm
    anchors: [{label, axis, model_mm, p_px}]
    residuals_mm: {...}        # from bv fit-view
groups:
  - id: wing-r
    parent: wing               # none: the airframe
    at: [x, y, z]              # group origin in the parent, mm
    rotate: [{axis: x, deg: 4.8, label: dihedral, source: {...}}]
  - id: wing-l
    mirror_of: wing-r          # reflected across y = 0
instances:
  - id: w3-r
    part: w3
    group: wing-r
    at: [x, y, z]              # where the part-local origin lands, group mm
    axes: {x: +x, y: +z}       # part x and y in the group; the normal is x × y
    rotate: []                 # optional turns after axes (incidence, cant)
    source: {view: wing-top, tool, version, measured: {...}}
    flags: []
members:
  - id: spar-r
    material: spar-1/8x1/4
    group: wing-r
    path: [[x, y, z], ...]     # centreline polyline, group mm
    width_dir: [0, 0, 1]       # where the strip's width points at the path start
    roll_deg: 0                # 45: a strip set on edge (V notch)
    source: {from: view+notches | two-views | notches, ...}
    flags: []
```

- A part is extruded through its material's thickness, centred on its mid-plane.
- A mirrored group's instances are the same parts turned over; no second outline.
- Instances of a part equal its `qty` (a mirrored pair counts two), or the part is listed
  under `unplaced: [{part, reason}]`.
- A member's material gives its cross-section; `width_dir` is held square to the path.
- `rotate` turns are about the frame's own axes, applied in order; a group moves to `at`
  in its parent, then turns. A mirrored copy's id is `<id>@<group>`.

## Generated, not traced

Notch and slot widths, kerf offsets and mirrored copies are computed at export. Interpolated
ribs on tapered wings (plan shows root and tip only) are generated from the two drawn ribs
and flagged as generated.
