# Status

Updated: 2026-12-12

## Now

Repo set up: package skeleton, `bv` command line, CI (`ci-ok`), part model draft in
`.claude/rules/part-model.md` (proposed, owner review pending; defaults for coordinates,
outline segments and notches added 2026-12-12). Synthetic generator renders one clean rib
(`bv synth-rib`). No vectorizing code yet.

## Next session

1. Contour error metric and notch-width check (Phase 0, below), tested against rib R1.
2. Help the trace tool onto real plans: crop parts from the calibrated Caudron and L-29 sheets.

## Next

Digital plans first; the physical capture rig waits until a part cut from a digital plan
fits (owner, 2026-12-11). Order:

- [x] Phase 0: synthetic generator, clean rib R1 (2026-12-12): outline with line, arc and
      cubic segments, two spar notches, PNG at a stated dpi, plan.yaml + part file.
- [ ] Phase 0: synthetic degradation. More ribs/formers, then degrade them (line wobble, broken lines, hatching, 1–2% per-axis shrink, skew, paper
      tone). Output: image + ground-truth part files. This is the public test suite.
- [ ] Phase 0: contour error metric (mean and max distance in mm between a traced outline
      and ground truth) and a notch-width check.
- [x] PDF intake (2026-12-12): `bv pdf-inventory` (scan/vector/mixed/empty per page, native
      dpi per image axis), `bv pdf-extract` (native resolution, px → page mm transform),
      `bv pdf-paths` (vector paths in page mm with colour). PyMuPDF (docs/DECISIONS.md).
      Run on both balsa-plans PDFs: Caudron 200 dpi scan, L-29 vector.
- [x] Calibration fit (2026-12-12): `bv calibrate` fits per-axis mm per px from reference
      endpoints, removes a stated skew, reports residuals; one-axis references fall back to
      one scale, flagged.
- [x] Measuring tool (2026-12-12): `bv measure-line` fits one drawn straight line in a box
      (endpoints, angle, skew from the nearest axis, thickness), ignoring specks. Gives
      calibration references and sheet skew from tool output.
- [x] `bv measure-circle` (2026-12-12): rim centre, semi-axes per axis and line thickness of a
      drawn circle, ignoring spokes and hubs; with a stated diameter it emits one reference
      per axis.
- [x] First real calibrations (2026-12-12, balsa-plans PR 9): Caudron from its drawn axle
      dimension; L-29 vector page from its stated span. Both single-reference, flagged.
- [x] Crop tool (2026-12-12): `bv crop` resamples a sheet-px box to square paper-mm pixels,
      deskewed, and reports crop px → sheet px and → paper mm. Raster sheets only.
- [x] Vector crop (2026-12-12): `bv pdf-paths --box` keeps the paths that pass through a
      page-mm box.
- [ ] Trace tool: crop → outline → fitted lines/arcs/splines in part-local mm.
- [ ] Notch detector: find notches on a traced outline; emit typed `notch` features.
- [ ] Phase 1: one rib from an Outerzone PDF (private repo) → DXF → laser → fits the spar.
      This is the gate for building the capture rig.
- [ ] Phase 2: whole plan, plus an overlay page to approve or reject each part.
- [ ] When CC or public-domain test files are first needed: revisit the approval rule for
      third-party files in this repo. Kept as "owner approves each" for now (owner, 2026-12-11).

Capture track, software only, in parallel when the digital track is waiting:

- [ ] Synthetic phone-tile simulator (distortion, perspective, lighting, noise, waviness).
- [ ] Marker-anchored stitch, clean-up and QA report, tested on simulated tiles.

After the Phase 1 gate (physical):

- [ ] Printable marker sheets (AprilTag 36h11) and ChArUco target (PDF); lens calibration;
      board survey; rig build (`docs/DESIGN.md` → Capture).

- Later: nesting (Deepnest/SVGnest, rotation 0/180° for grain), 3D assembly + checks
  (build123d → glTF → three.js), rescaling to real stock sizes, airfoil tools, foam plans.

## Blocked

- (none)

## Owner

- [ ] After the Phase 1 gate (a part from a digital plan cut and fitting): build the capture
      rig once Claude has made the marker PDFs: flat board ~4" (100 mm)
      bigger than your largest plan each side, markers printed matte and spray-glued around
      the border, a cover sheet (poster-frame glass or ⅛" (3 mm) acrylic), two side lights,
      an overhead phone mount or rail. Details: `docs/DESIGN.md` → Capture.
- [ ] Review the part model (`.claude/rules/part-model.md`): approve or change.

## Dead ends

- (none yet)

## Done (recent)

- 2026-12-12 Synthetic rib R1 generator (`bv synth-rib`) and part-model defaults.
- 2026-12-12 Cloud environment setup script runs `scripts/setup.sh` for both repos; proven
  on a fresh project-thread container (CLAUDE.md → Environment quirks).
- 2026-12-11 Design rationale written to `docs/DESIGN.md`.
- 2026-12-11 Repo created, MIT license, Claude GitHub App installed, branch auto-delete on (owner).
