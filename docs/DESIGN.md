# Design notes

Why the project is built the way it is. Decided in the planning chat of 2026-12-10/11;
items marked (owner) were the owner's call, the rest are proposals that stand until changed.
Whiteboard of the pipeline and roadmap: https://claude.ai/artifact/32DtFYkCUjjyDjH5itdTnr

## Goal and order of work

Turn old paper balsa plans into laser-ready vector parts (owner). Later, in this order:
nesting parts onto sheets, 3D assembly with checks, rescaling with awareness of real stock
sizes, design tools (airfoil swaps), and foam-board plans such as Flite Test (owner).
Phases are in `docs/STATUS.md`.

## Claude decides, tools measure

Vision models read plans well: which lines are cut outlines versus centerlines, hatching or
dimension lines; part labels; "make 2"; material callouts; notes like "W2–W8 interpolate".
They can't place points to 0.01" (0.25 mm). A 36 × 48" sheet at 300 dpi is about 155 MP,
while the model sees roughly 1–2 MP per image, so it only ever works through crops.

So Claude segments regions, labels parts, picks tool settings, judges overlays and flags
ambiguity. Deterministic tools do calibration, cropping with a recorded transform,
tracing (potrace, vtracer or OpenCV), fitting lines/arcs/splines, notch and hole
detection, overlays with a numeric diff, and export. Tools are a command line with JSON
output so they run in cloud sessions with no GUI.

Plans that are already vector PDFs (redrawn plans, all Flite Test plans) take a fast path:
extract the paths, don't trace.

## Digital plans first (owner, 2026-12-11)

The software is proven on plans that are already digital before any money goes into the
capture rig. The gate: one part from a digital plan cut on the laser and fitting its spar.
Capture software (tile simulator, stitching) can progress in parallel on synthetic data.

- Most Outerzone PDFs are scans wrapped in a PDF (assumed; checked per file by the intake
  tool). Extract the embedded image at its native resolution; re-rendering the page loses
  detail. Their scale is often off, which exercises the calibration step on real plans.
- Redrawn plans and Flite Test plans are often vector PDFs: extract the paths (fast path).

## Capture: phone first (owner, 2026-12-11)

Most plans will be photographed with a phone, not scanned (owner). Small plans (up to
11 × 17", 280 × 430 mm) fit in one photo; bigger ones are shot as overlapping tiles and
stitched. A print-shop roll scan stays the accuracy reference for testing the phone
pipeline, not the normal route.

### Why naive stitching isn't enough

Panorama-style stitching chains tile to tile, so small errors add up across a 36" (914 mm)
sheet and nobody can see it. Every tile is instead placed in one fixed coordinate frame set
by markers on a board, and the whole set is solved at once (bundle adjustment). Error then
stays bounded instead of growing with each tile, and the residuals are measurable.

### The rig

- **Marker board**: a flat board (MDF or plywood, ¾" (19 mm)) about 4" (100 mm) bigger
  than the largest plan on each side. AprilTag 36h11 markers about 1¼" (32 mm), every
  4" (100 mm) around the border, printed on matte paper and spray-glued. Each edge tile
  then sees 2–3 markers; the overview photo sees all of them.
- **Survey once**: about 20 overlapping photos of the empty board from varied angles;
  bundle adjustment solves each marker's position. Saved as the board's calibration.
  Exact placement when gluing doesn't matter, rigidity does. Each capture re-checks the
  survey from its own residuals and flags drift.
- **Flatten**: a clear cover sheet (glass or acrylic, ⅛" (3 mm), e.g. a poster frame's
  glazing) over plan and markers together, so both sit at the same depth. Creases and curl
  are the biggest error source without it.
- **Glare**: two lights at about 45° from opposite sides, outside the mirror angle. If the
  cover still reflects: cross-polarize (linear polarizer film on the lights, polarizer on
  the phone, turned 90°).
- **Stand**: an overhead phone mount, or a straight rail bridging the board on two blocks
  that the phone clamp slides along. Roughly square to the board is enough; markers
  correct the rest. Later the CNC knife cutter's gantry can carry the phone.

### Phone settings (Galaxy S26 Ultra, main camera)

- Main 1× camera in its 50 MP mode (8160 × 6120 px). The 200 MP mode leans on heavier
  multi-frame processing for little real gain; use it only if tests show it helps.
- Pro mode: focus locked once per session, low ISO, fixed white balance. Scene optimizer
  and AI enhancement off; they invent detail. No "document scan" mode: it warps the image.
- Timer or Bluetooth shutter, so pressing the button doesn't tilt the phone.
- Tiles about 20 × 15" (500 × 380 mm) each, so about 400 px/in (0.06 mm/px) on paper,
  30% overlap. A 24 × 36" plan is about 9 tiles, plus one overview photo of the whole board.

### Software (capture tools)

1. Lens calibration: ChArUco target, 15–25 photos per phone and mode. Refined during each
   capture's bundle adjustment.
2. Board survey (above).
3. Stitch: undistort each tile, detect markers, match features in overlaps, solve all tile
   poses at once anchored to the surveyed markers, then composite each pixel from the tile
   where it sits nearest the centre (no blending, which ghosts thin lines).
4. Clean-up: flatten lighting and paper tone to a clean grayscale; keep the original too.
5. QA report Claude reads before anything else: marker residuals and disagreement at each
   seam, in mm, with a heat map. Over the limit (proposed 0.15 mm) the capture fails
   closed and names the tiles to reshoot.

Expected result with the cover sheet: 0.1–0.3 mm (0.004–0.012") across a 24 × 36" plan
(estimate, about 60% confident). Without it, creases can add 0.5 mm (0.02") or more locally.

### Testing it

- Synthetic: render a known sheet, simulate phone tiles (lens distortion, perspective,
  lighting gradient, noise, paper waviness), run the pipeline, compare with the known
  geometry. Runs in CI.
- Physical: a laser-engraved grid of known coordinates, photographed on the rig. Laser
  positional accuracy is assumed until checked against a steel rule.
- Reference: one plan both phone-captured and print-shop scanned, to measure the real error.

### Plan distortion still applies

The paper itself is distorted: blueline prints and magazine pull-outs shrink 1–2%,
differently per axis (estimate). After capture, calibration fits X and Y scale separately to
dimensions the plan states (span, grid, stock callouts). Outerzone warns its scans may be
mis-scaled too.

## Verification loop

Cheap checks in code first: the spar line passes through every rib notch; rib heights match
the side view; mirrored pairs match; part count matches the plan; no feature smaller than the
kerf. Then overlays of traced vectors on the scan with a diff in mm. Later, a 3D
assembly places parts and strips from the plan's views, checks seats and interference, and
exports glTF for a three.js viewer; the agent screenshots it headless and the owner views it
on a phone. The viewer is generic and lives here; models load locally, so no plan geometry
goes on a public URL. Design: `docs/ASSEMBLY.md` (manifold3d replaced build123d,
`docs/DECISIONS.md` 2026-12-14).

## Laser specifics

- Output DXF for RDWorks (Ruida controller, CO2 laser). What RDWorks accepts in a DXF is
  assumed until tested.
- Fit and kerf are setup parameters, not plan data (owner, 2026-12-14): they change with
  the stock batch, the material and the machine setup, so they are given at export time
  (per material, per setup) and adjusted on the fly. A plan's `fit` in plan.yaml is only a
  starting default. The fit coupon checks a starting value; nothing waits on it.
- Kerf is compensated at export, per material and setup.
- Balsa sheet thickness varies from nominal; measured thickness wins when present.
- Nesting keeps grain direction: rotations 0/180° only. Use Deepnest or SVGnest before
  writing a nester.

## Rescaling

Outlines scale; stock doesn't. Rescaling means scaling outlines, then re-snapping every
notch and slot to the nearest real stock size plus fit. Weight grows faster than wing area,
so a rescale also needs a material substitution check. This is why the part model stores
what a notch mates with, not its width.

## Foam plans (later)

Flite Test plans use line types for through-cuts, score cuts and 45° bevels. Map those to
operations on the owner's planned knife/needle cutter.

## Test data and licensing

- Main public test suite: synthetic plans with known geometry, degraded to look like old
  prints. No copyright question, exact answers.
- CC-licensed laser-cut glider files exist (often non-commercial or share-alike). They can't
  become MIT code; each needs its license file beside it and owner approval (owner, 2026-12-11).
- US works published 1930 or earlier are public domain as of 2026 (Model Airplane News began
  in 1929). 1931–1963 works are public domain only if not renewed, which takes a records
  check per plan.
- Outerzone (free for personal use), Flite Test and AMA plans: private repo only.

## Running it in Claude Code

Two repos: this one (public, MIT (owner)) and betztek/balsa-plans (private). Either plain
cloud sessions or a Claude Code project with both repos added. Suggested project
instructions for a project:

```
Work in betztek/balsa-vectorize (tools, public) and betztek/balsa-plans (plans, private).
Follow each repo's CLAUDE.md. Nothing from balsa-plans goes into balsa-vectorize.
Propose threads and wait for my go-ahead; at most 2 threads at once.
Durable decisions go in repo files marked (owner, date), not only in project memory.
Commit and push often; a paused sandbox can lose uncommitted work.
```
