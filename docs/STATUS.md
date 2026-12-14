# Status

Updated: 2026-12-14

## Now

Repo set up: package skeleton, `bv` command line, CI (`ci-ok`), part model draft in
`.claude/rules/part-model.md` (proposed, owner review pending; defaults for coordinates,
outline segments and notches added 2026-12-12). Synthetic generator renders one clean rib
and a two-part sheet (`bv synth-rib`, `bv synth-sheet`, clean or `--preset old-print`);
`bv compare` scores a traced part against ground truth. No vectorizing
code yet. Decisions Claude made without asking: `docs/DECISIONS.md` (owner review).

## Next session

0. Nothing on the roadmap waits on the fit coupon (owner, 2026-12-14): fit and kerf are
   setup parameters at export. Order for the next sprint: export-time fit/kerf and kerf
   offset; slots sized from stock; setting a notch's material; Phase 2 overlay page;
   phone-tile simulator; marker stitch and QA; nesting. Plan follow-ups in balsa-plans.
1. Caudron formers (private repo): their stringer boxes fit as tabs with `--tol auto`,
   but measure about 0.85 of 1/16 in (1.6 mm) at the sheet's scale; `--notch-signs`
   waits for that scale question (private note).
2. L-29 part files (`bv trace --ink blue --thicken 3`, private repo note) once the spar
   boxes' meaning is settled: notches to cut, or spar positions only.
3. Lines across a part: done for RF4 W1/W2 (2026-12-14). `--faces` no longer joins line
   ends onto stipple dots, and connectors overshoot grid snapping.
4. Guillow's-style notches on scans: done 2026-12-14 (`--notch-boxes`, `--notch-shape`,
   notch `angle_deg`). Left: a notch whose mouth spans a real corner (a line meeting an
   arc at an angle) is dropped with a flag; drawn widths on the Mosquito scan run 0.15 to
   0.25 mm over the strip, so they keep `mates: null` for a person to pick.
5. V notches: a leading edge "set on edge" (a square strip turned 45 deg, KK Cadet ribs)
   sits in a V notch. Part model, cutting and DXF export done 2026-12-14 (`shape: v`,
   `across: diagonal`). `bv trace --notch-shape` finds them (2026-12-14, synthetic
   only). Left: try it on KK Cadet's ribs; the segment-based detector (without
   `--notch-shape`) still finds only rectangles; V notches on arc edges; a V within
   half its width of a corner is dropped without a flag.
6. Sharp points (rib trailing edges): the fitter restores them (2026-12-14, DECISIONS).
   Left: a traced tip that comes out blunt (about 1.5 mm across, 3 of Mr Mulligan
   303E's 18 ribs) is not extended to a point.

## Next

Digital plans first; the physical capture rig waits until a part cut from a digital plan
fits (owner, 2026-12-11). Order:

- [x] Phase 0: synthetic generator, clean rib R1 (2026-12-12): outline with line, arc and
      cubic segments, two spar notches, PNG at a stated dpi, plan.yaml + part file.
- [x] Phase 0: degradation of rib R1 (2026-12-12): shrink, skew, rotation (true inverse
      recorded), wobble, breaks, hatching, paper tone, noise, blur; seeded; `truth.yaml`.
- [x] Phase 0: former F1 (lightening hole, longeron notches) and a two-part sheet with
      per-part placement and angle (2026-12-12); hole check in `bv compare`. Originally:
      more parts, with the same degradations (line wobble, broken lines, hatching, 1–2% per-axis shrink, skew, paper
      tone). Output: image + ground-truth part files. This is the public test suite.
- [x] Phase 0: contour error metric (symmetric mean and max, mm) and notch check (centre,
      width, depth, angle; missing and extra notches), `bv compare` (2026-12-12).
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
      Done for outer outlines (2026-12-12): sheet image → centreline per part (sub-pixel,
      breaks bridged) → lines/arcs/cubics in mm with sharp corners (`bv trace --fit`).
      Synthetic: clean ≤ 0.1 mm, old-print ≤ 0.25 mm. Circular holes (2026-12-12):
      centre and diameter within 0.05 mm clean, 0.15 mm old-print. First real plan
      (CAD-flattened bitmap, 2026-12-12): mean ≤ 0.06 mm, max ≤ 0.26 mm vs its CAD.
      Lines and letters touching an outline are trimmed off (2026-12-12).
      Paper-cell mode for printwood and shared lines: `bv trace --cells --border`.
      Line ends that stop short (open corners, a line short of the image edge, hairline
      scan breaks) drawn on with `--extend-mm` (2026-12-14): Mr Mulligan sheet 303A, all
      8 parts close at 8 mm.
      Dashed notch signs stay loose. Real scan (Caudron formers): asymmetry 0.08 mm mean.
- [x] Notch detector (2026-12-12): fitted outline → un-notched outline + `notch` features,
      matched to materials (`across` too); unmatched widths flagged. `bv trace --plan`.
- [x] Trace to part file (2026-12-13): `bv make-part` turns one traced outline and a plan.yaml
      region into `parts/<id>.json`, provenance from sheet px. First real part: Jimmie Allen
      root rib, 0.05 mm mean vs the designer's parts DXF.
- [x] Vector plans to parts (2026-12-13): `bv trace-vector` (paths in a box → chained loops →
      fitted outline, notches, holes; `--ink`, `--inner flag`). Fournier RF4 ribs within
      0.04 mm mean of the designer's laser file.
- [x] Vector parts with lines across them (2026-12-13): `--faces` (Shapely noding and
      polygonize). Inner lines that only partly meet the outline still open (RF4 W1, W2).
- [x] Faces into one part (2026-12-13): `--merge` joins strips to the largest face and slot
      arms to its holes; `--notch-max-mm` cuts small boxes on the outline as notches. Topsy
      ribs W2–W5 and tailplane rib.
- [x] Paper parts on a hatched background (2026-12-13): `bv trace --fill` (morphological
      closing, gap from the hatch itself). Topsy's original scan: chords within 0.5 mm of
      the redraw. Raster `--fit` now keeps non-circular holes as shaped holes.
- [ ] Phase 1: one rib from an Outerzone PDF (private repo) → DXF → laser → fits the spar.
      This is the gate for building the capture rig (owner, 2026-12-11). DXF export done
      (2026-12-13, `bv export-dxf`); the rib part files exist. Only the owner's cut is
      left. The fit coupon is optional: it gives a starting fit, nothing waits on it.
- [ ] Fit and kerf as setup parameters at export (owner, 2026-12-14): per material and
      per machine setup, given when exporting and changed on the fly per batch; plan.yaml
      `fit` is only the default.
- [ ] Kerf offset at export (refused for now when `kerf_mm` ≠ 0).
- [ ] Phase 2: whole plan, plus an overlay page to approve or reject each part.
      Review page spec v1 agreed (owner, 2026-12-14): `docs/REVIEW-PAGE.md`
      (`bv review-page`, self-contained HTML per plan; approve/reject is v2).
      v1 proof of concept done (2026-12-14): `bv review-page` (crops, layers, reference
      pairing, off-ink, tolerance slider, phone and desktop layout, Playwright in CI).
      Whole sheet behind each part and full-size sheets (2026-12-14).
      Review notes (2026-12-14): Annotate marks, Approve/Reject, export, `bv annotations`.
      Left: README shots with shot-scraper, colour-ink off-ink.
- [ ] When CC or public-domain test files are first needed: revisit the approval rule for
      third-party files in this repo. Kept as "owner approves each" for now (owner, 2026-12-11).

Capture track, software only, in parallel when the digital track is waiting:

- [ ] Synthetic phone-tile simulator (distortion, perspective, lighting, noise, waviness).
- [ ] Marker-anchored stitch, clean-up and QA report, tested on simulated tiles.

After the Phase 1 gate (physical):

- [ ] Printable marker sheets (AprilTag 36h11) and ChArUco target (PDF); lens calibration;
      board survey; rig build (`docs/DESIGN.md` → Capture).

3D assembly track (design `docs/ASSEMBLY.md`, 2026-12-14), a parallel track: A1 and A2
start now, ahead of nesting (owner, 2026-12-14). Parts and strips placed in 3D from the
plan's views, checked against each other and the views, rendered for the phone.

- [x] Design: frame, placement from views, assembly.yaml schema (part-model.md), checks,
      render pipeline (2026-12-14).
- [x] A1: synthetic wing (2026-12-14, `bv synth-wing`): rib R1 at six stations a side,
      top and bottom spars, 5 deg dihedral, left panel mirrored; true assembly.yaml.
- [x] A2: `bv assemble` (2026-12-14): solids (manifold3d) and checks: seat (wall, floor),
      orphan notches, loose strips, interference, counts, spar line. Seeded faults found
      with hand-worked sizes and volumes. Symmetry holds by construction (`mirror_of`).
      Only square rectangular notches are seat-checked (V and turned: info).
- [ ] A3: placement from views: synthetic top, side and front view sheets (moved from A1:
      no consumer before A3), `bv fit-view`, `bv view-stations`, `bv view-path`,
      `bv fit-member`, projected-view check. Synthetic wing, then fuselage.
- [ ] A4: render: `.glb` (trimesh), review PNGs and overlays, three.js viewer.
- [ ] A5: first real plan (private repo), wing first.

- Later: nesting (Deepnest/SVGnest, rotation 0/180° for grain), rescaling to real stock
  sizes, airfoil tools, foam plans.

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

- 2026-12-13 Thin prongs narrower than the drawn line (Jimmie Allen tip rib's slotted
  leading edge): the ink there is one solid wedge with no paper inside, so a paper-cell
  tracer can't see the prong tips (traced 2 mm short). Fixing it means tracing the ink's
  skeleton instead, a different tracer. Not worth it while such parts are rare and the
  plan ships a parts DXF; flag such parts instead.
- 2026-12-13 `--fill` loses paper narrower than about twice its closing radius (about
  1.3 mm on Topsy's 200 dpi scan) between a slot and the edge: the slot reads as a notch
  or merges with the outside. A hatch-direction-aware closing would gain at most a factor
  of 1.4. Not worth it while scans like this come with a redraw; check such slots by eye.

## Done (recent)

- 2026-12-14: review page: holes on the whole-sheet view, every PDF page in the Sheets tab,
  overlay fit leaves out the worst 5% (DECISIONS 2026-12-14). Left (tracer): `--fill`
  lets a drawn line from a slot to the edge split the part (Topsy W2, W4 from the scan),
  and finds no notches on the Topsy tailplane rib; a cells trace of KK Cadet T1 runs about
  2 mm past the drawn trailing end.

- 2026-12-14: notch walls follow each notch's drawing (flush to its edge unless it shares a
  spar axis); plan.yaml `notch_walls` (drawn / surface / spar-axis, plan-wide or per part)
  forces them, recorded on the part; review page off-ink fixed for faint vector lines.
  DECISIONS 2026-12-14. Left: 3D assembly check that flags ribs whose notches along one
  spar disagree in direction (proposed by the owner's thread, not built).

- 2026-12-14 Rib tracing errors from the owner's overlay review (DECISIONS 2026-12-14):
  vector T-junctions survive grid snapping, a part holding shading dots is flagged;
  spar notch walls follow the drawn walls (shared axis, or a long slot's own); prongs
  thinner than the line are kept; fitted segments may not sag off the line.
  Left: a narrow slot whose mouth is under 1.2 mm of paper is bridged shut by the gap
  bridger (seen on a synthetic slot only); prongs under half a line thick are still cut.

- 2026-12-14 3D assembly design (`docs/ASSEMBLY.md`), assembly.yaml schema proposed.
- 2026-12-14 `bv synth-wing`, `bv assemble` (A1, A2). New dependency: manifold3d (Apache-2.0).

- 2026-12-14 `bv trace --notch-boxes`, `--notch-shape`; notch `angle_deg` (walls turned
  from square, part model, render, export).

- 2026-12-14 `--faces`: line ends close onto lines, not stipple dots; RF4 W1/W2 traced.

- 2026-12-13 `trace-vector --merge`, `--notch-max-mm`; `bv trace --fill`; raster shaped
  holes; compare no longer crashes on an unmatched traced notch.

- 2026-12-13 `bv trace-vector`: parts from vector PDFs; notch walls into neighbouring arcs.

- 2026-12-13 `bv make-part` (trace → part file); 900 dpi pages open; a strip wins a
  same-size tie with a sheet (flagged); notches at a bend in the outline render.

- 2026-12-13 Fit coupon (`bv fit-coupon`): a strip with spar notches at size −0.2 to
  +0.2 mm; one test cut gives the fit allowance, kerf included.
- 2026-12-13 Laser DXF export (`bv export-dxf`): R2000, mm, layer CUT, notches at mated
  size + fit, closed polylines or loose lines and arcs; unapproved parts need `--draft`.
- 2026-12-13 DXF import (`bv import-dxf`): a plan's CAD or laser DXF → reference part files
  (`status: reference`) to compare traced parts against. Lines, arcs, bulged polylines,
  splines, ellipses, blocks; holes, labels, units from `$INSUNITS` or the caller; holding
  tabs and parts-sheet edges on request. New dependency: ezdxf (MIT). Tried on three
  private plans' files: 128, 77 and 147 parts.
- 2026-12-13 `bv trace --ink <colour> --thicken N` (colour separation, hairlines).
- 2026-12-13 Dashed stretches of outline close the part.
- 2026-12-13 Round noses stay curves when the stroke is known (L-29 W1 fit 0.07 mm).
- 2026-12-13 Gaps where the outline turns are flagged (`bv trace --fit`).
- 2026-12-13 Fit tolerance from the drawing (`bv trace --tol auto`, the default).
- 2026-12-13 Notches on arc edges (cut, render, detect); notch signs as notches
  (`--notch-signs`); fitter keeps adjacent notch corners.
- 2026-12-12 Dashed notch signs not bridged into tabs; synthetic notch marks.
- 2026-12-12 Cell tracing (`--cells --border`), synthetic printwood sheet.
- 2026-12-12 Leaders and letters touching outlines trimmed; synthetic leaders and letters.
- 2026-12-12 Real-plan check; image-edge flag; `bv compare --register`.
- 2026-12-12 Holes in the tracer (circle fit; non-circles flagged).
- 2026-12-12 Notch detector.
- 2026-12-12 Segment fitting, sub-pixel tracing, exact synthetic renderer.
- 2026-12-12 Trace v0 (raw centreline outlines), scipy + scikit-image.
- 2026-12-12 Former F1, holes, two-part synthetic sheet (`bv synth-sheet`).
- 2026-12-12 Synthetic degradation (`--preset old-print`), truth.yaml.
- 2026-12-12 Contour error metric, notch check, `bv compare`; decision log started.
- 2026-12-12 Synthetic rib R1 generator (`bv synth-rib`) and part-model defaults.
- 2026-12-12 Cloud environment setup script runs `scripts/setup.sh` for both repos; proven
  on a fresh project-thread container (CLAUDE.md → Environment quirks).
- 2026-12-11 Design rationale written to `docs/DESIGN.md`.
- 2026-12-11 Repo created, MIT license, Claude GitHub App installed, branch auto-delete on (owner).
