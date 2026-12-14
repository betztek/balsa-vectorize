# 3D assembly

Status: design 2026-12-14; A1 and A2 implemented 2026-12-14. Data model: `.claude/rules/part-model.md`
→ assembly.yaml. Decisions made writing this: `docs/DECISIONS.md`, 2026-12-14 entries
starting "3D assembly". Roadmap: `docs/STATUS.md` → 3D assembly track.

## What it is for

Place every digitized part and every strip (spars, longerons, leading and trailing edges,
stringers) in one 3D model of the airframe, so that:

1. Code checks the parts against each other before balsa is cut: every notch has its
   strip, every strip sits in its notches, nothing passes through anything, part counts
   match the plan.
2. Code checks the parts against the plan's own views: a rib's chord matches its length in
   the top view, a former's height matches the side view at its station.
3. The owner can look at the airframe on a phone.
4. Later goals get a model to work on: rescaling to real stock sizes, airfoil swaps,
   weight and balance.

It reproduces the plan's airframe and reports where parts and plan disagree. It designs
nothing.

## Inputs

- Part files (`parts/*.json`): flat outlines with notches and holes, materials, quantities.
- `plan.yaml`: materials (thickness, width), sheets with their calibration.
- The plan's views. Most plans draw a top view of the wing and tail (often one wing panel),
  a side view of the fuselage, and sometimes a front view (dihedral) and sections. Plus
  notes: "1 1/2 in under each tip", "3 deg washout", "build flat on the board".

## Model frame

The usual aircraft station system: x aft (fuselage station), y right (butt line), z up
(water line), mm. Right-handed. Origin per plan, stated in assembly.yaml in words, with the
drawn feature that fixes it in each view. Default: x = 0 at the fuselage's foremost point
(nose block or firewall face), y = 0 on the centreline, z = 0 on the thrust line, else the
plan's datum line, else the fuselage's lowest point under the wing's leading edge.

glTF is right-handed with +Y up and the model's front facing +Z (glTF 2.0 spec,
"Coordinate System and Units"); the exporter converts.

## Groups

The airframe is a tree of groups, each with a transform to its parent: airframe →
fuselage, wing → wing-r and wing-l, stab, fin. A wing panel is laid out in its own flat
frame exactly as the top view draws it (x aft, y outboard, z up from the building board),
and the panel's transform to its parent turns it up by the dihedral about the root.
That is how the plan draws it and how it is built: flat on the board, then joined at an
angle. Polyhedral is one more group level. A mirrored group (`mirror_of`, reflected
across y = 0) makes the other side.

## Placing a flat part

A flat part is its outline with notches cut and holes, extruded through its material's
thickness, centred on its mid-plane. An instance names the part, its group, where the
part-local origin lands (`at`), and where the part's x and y axes point in the group
(`axes`), plus optional turns (`rotate`). Typical cases:

| Part | part x → | part y → | at |
|---|---|---|---|
| wing rib | +x (aft) | +z (up) | its leading edge, at its station |
| former | +y (right) | +z (up) | its origin (F1: bottom centre), at its station |
| fuselage side | +x (aft) | +z (up) | y = ± half the fuselage width |

A reflected prism is the same prism turned over, so a mirrored instance is the same cut
part flipped. A part marked `mirror: true` needs no second outline; only engraved marks
would read backwards on one of the pair, which export handles.

## Where placements come from

The rule for parts holds here: Claude decides, tools measure. Every number in
assembly.yaml comes from tool output or from a dimension the plan states, with its
source recorded; none is read off an image by eye. Claude says which drawing is which view
and which way it faces, which drawn strip is which part (boxes, as `regions` do for
tracing), and which notes apply.

### View fit

Each view gets a transform from sheet px to the two model axes it shows, built from the
sheet's calibration (paper mm) and anchors: drawn features whose model coordinate is
known. The centreline is y = 0 in a top view; the thrust or datum line is z = 0 in a side
view; the nose is x = 0 in both. Views that share an axis (top and side share x) must put
a shared anchor at the same coordinate; the fit reports the mismatch in mm. New tool:
`bv fit-view`.

### Stations

A top view draws a rib as a strip one rib thickness wide (two lines) or as one line,
running from the leading edge to the trailing edge. `bv view-stations` takes Claude's box
for each part in a view and measures the strip's centre line: its station, its angle
(a root rib canted for dihedral), its width as drawn, and its length between the
leading-edge and trailing-edge lines. Station and angle place the part; width and length
become checks (against material thickness and the part's chord). Formers are measured the
same way in the side view, which also gives the height of the former's bottom.

A top view says nothing about a rib's height or incidence. In order of preference:

1. a side view or wing section that draws the ribs on a datum (measured);
2. a plan note (washout shim under the tip, undercamber jig);
3. the building-board rule: a rib with a flat bottom sits on z = 0 of its panel frame;
   other ribs put their chord line (leading edge to trailing edge) on z = 0. Flagged as
   assumed.

Dihedral comes from the front view (`bv measure-line` gives the panel's angle) or from the
stated tip height, turned into an angle by the tool from the stated numbers.

### Strips (members)

Spars, longerons, leading and trailing edges, stringers and cap strips are stock strips,
not laser-cut parts. A member is a material, a group, a centreline path (a polyline in
group mm), and the direction its width points (a spar on edge: up; `roll_deg` 45 for a
strip set on edge in a V notch). Its path comes from one of:

- **One view plus notches.** A wing spar is a line in the top view (its x along the
  span); its height comes from the notches of the placed ribs it runs through.
- **Two views.** A longeron is a curve in the side view (x, z) and in the top view (x, y).
  Resampling both on their shared x gives the 3D path, the old two-view lofting method.
  The tool reports where the two disagree (mostly their ends).
- **Notches only.** A straight line, or one per panel, fitted through the matching notches
  of the placed parts, for a strip no view draws clearly.

When a strip has both a view path and a notch fit, the difference between them is the
spar check. New tools: `bv view-path` (an open drawn line in a box → polyline in view mm;
vector plans through `bv pdf-paths`, raster through the centreline tracer) and
`bv fit-member`.

## Checks

`bv assemble` reads the parts and assembly.yaml, builds the solids and reports in JSON
and text, like `bv compare`. Each finding: kind, parts, location (model mm), size (mm),
severity (error, warn, info).

1. **Seat.** Each notch has a member of its mated material crossing the part's plane
   through the notch mouth. Off-centre by more than the fit allows, the strip hits a wall
   (error). Short of the floor or past it (warn, error once it cuts into the part). How
   far the strip stands proud of the edge is reported only: plans differ (flush under
   sheeting, proud under cap strips).
2. **Orphans.** A notch with no strip (error). A strip crossing a part where it has no
   notch, slot or hole (error: they collide). A strip that touches no part (warn).
3. **Interference.** Any two solids overlapping by more than 0.004 in (0.1 mm) beyond the
   designed fit, from the intersection of each pair whose bounding boxes meet; reported
   with location, volume and the overlap's smallest extent, measured along each body's
   own axes (the smaller wins, so the model frame's tilt doesn't inflate it). Seats at
   fit 0 touch without volume; overlaps under the threshold are numerical noise.
4. **Views.** The model projected into each view, compared with what is drawn: station
   residuals, rib chord against drawn length, strip width against material, former height
   and width against side and top views at its station, member path against the drawn
   line. Mean and max in mm. Over 0.02 in (0.5 mm), about one drawn line width, is a warn.
5. **Counts.** Instances per part equal its `qty` (a mirrored pair counts two). Every part
   is placed or listed as not placed with a reason (v0 does not place gussets).
6. **Symmetry.** A `mirror_of` group is its source reflected, so it matches by
   construction. A check returns when a plan places both sides separately.
7. **Spar line.** The floors of the notches a strip seats in lie on one straight line
   (a total-least-squares fit); the worst residual over 0.004 in (0.1 mm) warns. This is the "spar passes through every rib notch" check from `docs/DESIGN.md`,
   and it works before any view is measured.

Thresholds are assumed; revisit them after the first real plan.

## Rendering

- **Geometry**: manifold3d (Apache-2.0). Each part's 2D outline with notches and holes is
  extruded; each member's rectangle is swept along its path; check 3 intersects pairs.
  Curves are flattened to 0.0004 in (0.01 mm) chord error (assumed fine for checks at
  0.1 mm). Tried 2026-12-14: a 1.6 mm rib slab crossed by a 3.2 × 6.4 mm spar gave an
  intersection of 20.48 mm³, exactly the overlap box.
- **Export**: glTF binary (`.glb`) through trimesh (MIT), one node per instance and member,
  named by id and coloured by material.
- **Review images**: headless Chromium renders top, side, front and three-quarter views to
  PNG with three.js (MIT), plus overlays: the model projected onto each plan view with the
  findings marked. Claude reads these, and the owner sees them in the thread.
- **Interactive viewer**: a generic three.js page in this repo that opens a local `.glb`;
  three.js comes pinned from npm, not vendored. For a real plan the private repo builds a
  self-contained page shared as a private Claude artifact, never on a public URL. Whether
  that page may load three.js from a CDN is unchecked (assumed; check in A4).

## Testing

A synthetic airframe from our own generator: a straight wing panel of R1 ribs (then a
tapered one with interpolated ribs) with spar, leading and trailing edges; then F1 formers
in a box fuselage with curved longerons. The generator writes the parts, the true
assembly.yaml and the top, side and front view sheets, clean and `--preset old-print`.

- Placement from views within 0.004 in (0.1 mm) of truth clean, 0.01 in (0.25 mm)
  old-print, the tracer's targets.
- Seeded faults are found: a rib shifted 0.08 in (2 mm), a notch moved by its width, a
  missing notch, a spar one size too thick, a former too tall. The true assembly reports
  nothing.
- Interference volumes against boxes computed by hand.

Expected values come from the generator's geometry, never from the code's output.

## Phases

Rough size, about 50% confident: one session each, A3 two.

- **A1** Schema and synthetic airframe (wing panel first): parts, true assembly.yaml. Done
  2026-12-14 (`bv synth-wing`).
- **A2** `bv assemble`: solids and checks 1–3, 5 and 7 on the true assembly. Done
  2026-12-14. Seats are checked for square rectangular notches only.
- **A3** From views: synthetic view sheets, `bv fit-view`, `bv view-stations`, `bv view-path`, `bv fit-member`,
  check 4. Synthetic wing, then fuselage.
- **A4** Render: `.glb`, review PNGs, overlays, viewer.
- **A5** First real plan (private repo): a vector plan with a designer parts file, wing
  first; then a raster scan.

Not in v0: sheeting and planking bent over formers or ribs, gussets, wire, dowels, wing
joiners, carved blocks and sanded leading-edge profiles, covering. Weight and balance is
cheap once volumes exist (it needs each material's density) and comes after A4.
