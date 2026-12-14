# Decisions

Questions Claude decided without asking, so work could continue (owner, 2026-12-12: decide,
log the question, reasoning and decision, review later). Each entry is open for the
owner's review until marked otherwise. Rolling one back is cheap; say which.

Format: `## YYYY-MM-DD <question>` then Options, Decision, Why, and Status.

## 2026-12-12 Which side of a rectangular spar crosses the notch?

- Options: (A) always the thickness; (B) always the width; (C) the notch says which.
- Decision: C. A notch takes an optional `across`: `thickness` (default) or `width`. Its
  computed width is that dimension of the mated material + fit.
- Why: the same 1/8 × 1/4" (3.2 × 6.4 mm) spar sits on edge in one model and flat in
  another, so the material alone can't decide. Default `thickness` matches a spar on edge,
  the common case for main spars (assumed). The notch detector can check `across` against
  the notch width measured in the scan and flag a mismatch.
- Status: Claude, owner review pending.

## 2026-12-12 Synthetic parts: a status of their own, or a flag?

- Options: (A) status `generated`; (B) a normal status plus a `synthetic` flag.
- Decision: A, plus a flag naming the generator.
- Why: `generated` sits outside traced → verified → approved, so a synthetic part can never
  drift into the cut list by being marked verified.
- Status: Claude, owner review pending.

## 2026-12-12 Part-model assumptions in PR 7

- Fit for a notch comes from the mated material's `fit` entry, else `default`. Notches only
  on line edges. Pixel and transform conventions as in `.claude/rules/part-model.md`.
- Status: accepted (owner, 2026-12-12: PR 7 approved).

## 2026-12-12 Merging during the autonomous run

- Options: (A) Claude merges its own PRs once `ci-ok` is green; (B) one PR per session,
  kept open for the owner.
- Decision: B. Work continues on the session branch; nothing waits on the merge.
- Why: CLAUDE.md requires the owner's ask for each merge, and the owner's go-ahead named the
  PRs open at the time. B costs nothing in speed. Revisit if parallel threads start
  conflicting badly.
- Status: Claude, owner review pending.

## 2026-12-12 Contour error metric: what is measured?

- Options: (A) one-way, traced → truth; (B) symmetric, both directions.
- Decision: B. Sample each closed outline every 0.05 mm (0.002") along its length; take each
  sample's distance to the other outline. Report mean over all samples and max (the
  Hausdorff distance), in mm. Outlines include their notches.
- Why: one-way distance misses a missing piece (a traced outline that skips a notch is
  close to the truth everywhere, but the truth's notch floor is far from it). The metric
  only measures; pass thresholds belong to each test. Starting threshold for tracer tests:
  max 0.25 mm (0.01"), the point-placement limit in `docs/DESIGN.md` (assumed adequate
  until a test cut says otherwise).
- Status: Claude, owner review pending.

## 2026-12-12 Notch check: what is compared?

- Options: (A) compare notch features by edge index; (B) compare notch geometry in part
  coordinates.
- Decision: B. Each notch becomes a mouth centre point, an inward direction, a width
  (computed) and a depth. Traced notches are paired with the nearest truth notch; the check
  reports centre distance, width error, depth error and angle error, and lists truth
  notches with no partner and traced notches with no partner.
- Why: a traced outline is segmented differently from the truth, so edge indexes and
  positions along edges don't line up. Width error catches the costly mistake: a notch
  mated to the wrong spar size.
- Status: Claude, owner review pending.

## 2026-12-12 Degraded synthetic sheets: how to keep ground truth exact?

- Decision: paper distortion (per-axis shrink, skew, rotation) is one affine map applied to
  the whole sheet, margins included, as real paper shrinks. Its exact inverse is the part's
  `provenance.transform`, and plan.yaml's calibration states the true scale, rotation and
  skew (`skew_deg` added to the model). Drawing faults (wobble, breaks, hatching) and scan
  effects (paper tone, gradient, noise, blur) change only pixels. Break locations go in
  `truth.yaml`, with the seed and every parameter.
- Why: a calibration or tracing tool is scored against plan.yaml and the part file, so
  both must be the true answer. Skew is needed because sheet-fed scanners shear (assumed);
  the model had only scale and rotation.
- Order: M = R · K · S, positive rotation counterclockwise on screen. Arbitrary but fixed,
  and written in part-model.md.
- Status: Claude, owner review pending.

## 2026-12-12 The `old-print` preset's numbers

- Decision: shrink 1.5% × 0.8%, skew 0.15°, rotation 0.4°, wobble 0.08 mm (0.003"),
  6 breaks of 0.8 mm (0.03"), 45° hatching every 2 mm (0.08"), paper grey 232 with a
  12-level gradient, ink grey 35, noise σ 6, blur 0.8 px at 300 dpi.
- Why: shrink in STATUS's 1–2% range; the rest are guesses at a worn blueprint copy, all
  assumed. Replace with values measured on the Phase 1 Outerzone scans once those exist.
  Hatching inside a rib is harsher than most plans draw; it is there to stress the tracer.
- Status: Claude, owner review pending.

## 2026-12-12 Holes and multi-part sheets in the synthetic suite

- Holes: circular only, `centre` + `diameter_mm` + `purpose`; compared by nearest centre
  (centre distance, diameter error, missing, extra), like notches. Shaped holes wait for a
  plan that has one (part-model.md: "start small").
- Former F1's origin: bottom centre, x right, y up, stated in its `flags`. A general
  former rule waits for real formers; this one is only for the synthetic part.
- Several parts per sheet: each part has a placement (origin position on the paper, angle)
  and its own `provenance.transform`. F1 is drawn at 15° because real plans draw parts at
  angles to fit the sheet. Breaks apply per part outline, never to holes; wobble applies
  to both.
- plan.yaml calibration references: one per part, its x extent, measured along the part's
  x axis on the sheet.
- Status: Claude, owner review pending.

## 2026-12-12 Trace v0: how to seal broken lines without sealing notches

- Options: (A) morphological closing; (B) bridge skeleton endpoint to endpoint;
  (C) bridge each endpoint to the nearest skeleton pixel not on its own branch, preferring
  one straight ahead.
- Decision: C, bridging up to 1.2 mm (0.05").
- Why: A, wide enough to seal a 0.8 mm (0.03") break after blur, also seals a 1/16"
  (1.6 mm) notch, whose clear width between drawn walls is about 1.3 mm: the worst
  possible failure. B missed breaks where a hatch line meets the break's end, which leaves
  no endpoint. A test now guards 1/16" notches on clean and old-print sheets.
- Status: Claude, owner review pending.

## 2026-12-12 Trace v0 acceptance limits changed after the first run

- Set before running: clean max 0.1 mm; old-print max 0.35 mm, mean 0.05 mm.
- Changed to: clean max 0.15 mm; old-print max 0.3 mm and mean 0.08 mm more than 1.5 mm
  from a recorded break, and max 1.0 mm near one.
- Why: the first limits left out known error sources. Concave corners round by
  (sqrt 2 - 1) × half the stroke, binarization costs a pixel (0.085 mm at 300 dpi), and
  wobble of ±0.08 mm alone averages 0.045 mm. Bridges at breaks cut corners by up to
  0.7 mm. These are raw-contour limits. The tighter targets (clean 0.1 mm, old-print
  0.25 mm everywhere) move to the fitted outline, where fitting restores corners and
  rides over break dents. Flagged because moving a limit after seeing results deserves a
  second look.
- Status: Claude, owner review pending.

## 2026-12-12 Image libraries for tracing

- Decision: scipy (BSD-3-Clause) for distance transforms and labelling, scikit-image
  (BSD-3-Clause) for skeletons, Otsu and sub-pixel contours (marching squares).
- Why: scikit-image's `find_contours` gives sub-pixel level sets; OpenCV's contours are
  whole-pixel. Both are standard and well maintained.
- Status: Claude, owner review pending.

## 2026-12-12 Generator fix: Pillow's wide lines were off the ground truth

- Found: Pillow's `line(width=…)` drew strokes up to 0.33 px (0.028 mm) off the true line,
  depending on direction. Every image test inherited that error.
- Decision: draw strokes by exact coverage (distance from each pixel centre to the stroke,
  one-pixel ramp). Measured offset now at most 0.035 px. No supersampling needed.
- Status: Claude; a bug fix, no review needed beyond the PR.

## 2026-12-12 Tracer threshold and sub-pixel edges

- Found: Otsu's threshold sat high on clean sheets, so a 48%-covered pixel counted as ink
  and every edge moved ~0.5 px outward. With that fixed, each straight edge still had a
  fixed sub-pixel error of up to ±0.5 px from where it fell on the pixel grid.
- Decision: threshold halfway between paper grey (median) and ink grey (darkest tenth of
  the ink class). Then, per part, upsample the grey crop 4× (bilinear, pixel areas
  aligned) and take the distance transform there. Measured bias: under 0.01 mm clean,
  ~0.02 mm old-print.
- Status: Claude, owner review pending.

## 2026-12-12 Segment fitting

- Decision: corners by sharpness (turn within 0.6 mm vs within 1.2 mm), placed where lines
  fitted beside them intersect; spans between corners as a line, else an arc, else the
  longest line or arc inside and recurse, else cubics (Schneider). Tolerance 0.05 mm.
  A fit may leave out short runs (each ≤ 1.5 mm, together < 20%) so a bridged break
  doesn't force segments. Corners closer than 0.8 mm merge; spans under 1.5 mm are lines.
- The tracer reports where it bridged breaks; the fitter ignores outline within 1 mm of a
  bridge, so it places corners and fits spans from what the plan actually drew.
- Results on synthetic sheets: clean max ≤ 0.1 mm with notch corners within 0.05 mm;
  old-print max ≤ 0.25 mm on 3 seeds × 2 sheets. Mutation check: placing corners at the
  raw contour instead of the line intersection fails 5 of 10 fit tests.
- Known limits: at 0.05 mm tolerance a worn line's ±0.08 mm wobble can turn a long
  straight edge into very flat arcs (accurate, but not one line). A tolerance adapted to
  the drawing's measured noise would fix that; not done yet.
- Status: Claude, owner review pending.

## 2026-12-12 Notch detector

- Decision: a notch is three near-straight segments (each within 0.1 mm of its chord): a
  wall in along the inward normal, a floor along the edge, a wall out, each within 12°,
  the shorter wall at least 60% of the longer. They become the mouth line, merged with
  collinear neighbours into one edge. Width matches a material's thickness, or width
  (sets `across: width`), plus fit, within 0.15 mm (0.006").
- A notch matching no material gets `mates: null`, `measured_width_mm` and a flag. That
  stores a width, against part-model.md's rule, but only on a flagged notch, so a person
  can see what was measured and decide; it never reaches a cut file unresolved.
- Ties go to `thickness`. Notches on curves aren't detected (part-model: line edges only).
- Status: Claude, owner review pending.

## 2026-12-12 Holes in the tracer

- Question: which enclosed paper regions inside a part are holes? Decision: a region that
  doesn't touch the outline stroke and is at least 2 mm (0.08") across. The part's body
  touches the outline; hatching gaps (2 mm (0.08") spacing on the synthetic sheets) are
  narrower or touch it too. Assumed; a real plan with dense cross-hatching around a small
  hole could break it.
- Its stroke's centreline is found like the outline's (sub-pixel, same stroke width), then
  fitted as a circle (least squares). A loop more than 0.2 mm (0.008") off its circle is
  not called a hole: it becomes a flag ("not a circle"), since the model has no shaped
  holes yet.
- `purpose` is `null` on traced holes: a drawing rarely says lightening vs dowel vs wire,
  and guessing would hide the question. Part model updated.
- Results: F1's Ø20 mm hole, clean: centre 0.0001 mm, diameter +0.002 mm; old-print
  (seeds 1–4): centre ≤ 0.005 mm, diameter −0.04 mm. R1 (hatched): no false holes.
  Mutation checks: dropping the outline-touch rule or the half-stroke offset fails the tests.
- Status: Claude, owner review pending.

## 2026-12-12 First real-plan check, and what it changed

- Question: does the tracer hold up on a real plan? Checked on a 900 dpi bitmap flattened
  from CAD (private repo, balsa-plans), against the plan's own CAD drawing: 1 rib and 5
  formers cropped by hand, traced, fitted, aligned to the CAD lines with scale.
  Result: mean 0.02–0.06 mm, max 0.07–0.26 mm per part (one notch corner 0.45 mm). The
  bitmap is 0.1–0.5% smaller than the CAD: calibration's job, not the tracer's.
- The plan's separate cut-file DXF differs from its own drawing by up to ~1.3 mm (a rib's
  notch positions). So a supplied laser/parts DXF is a reference, not ground truth for
  the drawing; compare against the drawing's own CAD where there is one.
- Found and fixed: (1) a crop that cut through a part's stroke gave a plausible but wrong
  outline (0.3 mm off along a whole edge). The tracer now flags a part touching the image
  edge. (2) Reference parts come in another pose: `bv compare --register [--scale]` aligns
  first (closest-point ICP from 24 angles, mirrored and not; scale fitted only after the
  rigid fit, since a cold-start scale fit shrinks).
- Found: text or leader lines touching an outline from outside become part of it (a label
  under a former bulged its outline); fixed in the next entry. Kit printwood sheets leave edges on the
  sheet border undrawn, so those parts aren't closed shapes; in STATUS.
- Status: Claude, owner review pending.

## 2026-12-12 Lines and letters touching an outline

- Question: how to keep leader lines and label text that touch an outline from outside
  out of the part? (Found on the real plan: a label under a former bulged its outline.)
- Decision: find the part's inside (its paper past the outline stroke), grown from the
  widest paper across ink no thicker than one stroke (+1.5 px), so hatching and a hole's
  stroke are crossed but a letter's counter, behind the outline stroke and a letter
  stroke, is not. Pieces of the part further than a stroke (+1.5 px) from the inside that
  reach past a convex corner's reach (1.5 × (stroke + 1 px) + 1 px) are dropped; anything
  they enclosed is dropped with them, anything the outline encloses is kept.
- Synthetic test data: `Degrade.leaders` (lines touching at 30–150°) and `Degrade.letters`
  (an "O" overlapping the outline stroke). Limits: as without them, except within 1.5 mm
  of a letter: 0.25 mm clean (up to 1.5 px of the letter stays on the stroke edge).
  Mutation checks: without trimming 6 of 10 tests fail; counting all paper as inside
  fails all 4 letter tests.
- Known limits: a letter whose strokes are much thinner than the outline's can still be
  crossed into; leader lines that cross each other next to an outline enclose paper and
  stay. Real plan after the fix: the label is gone; other parts unchanged or better
  (a former crossed by a leader: max 0.16 → 0.10 mm vs CAD).
- Status: Claude, owner review pending.

## 2026-12-12 Printwood and parts sharing lines: tracing paper cells

- Question: printwood (parts printed on a wood sheet) leaves a part's edge on the sheet's
  border undrawn, and nested parts can share lines; the outline tracer needs each part
  closed and apart. Decision: a second mode, `bv trace --cells [--border]`: every paper
  cell enclosed by ink is traced by the stroke around it (same sub-pixel method as
  holes). With `--border`, cells touching the image edge close along it and are flagged:
  that edge's position comes from the crop, not the drawing.
- All cells are returned, scrap included, each with `inside_of` (the one cell across a
  stroke that surrounds it: a hole inside its part, a part inside the scrap). Claude
  decides which cells are parts; the tool doesn't guess.
- Synthetic: `bv synth-printwood` (F1 on the sheet's bottom edge, undrawn; R1 inside),
  clean and with scan tone/noise/blur: same raw limits as closed parts (0.15 / 0.3 mm),
  F1's hole within 0.05 / 0.15 mm. Mutation: no closing along the edge fails 2 of 3.
- Real printwood scan (private repo): its lines stop 1–5 mm short of the image edge,
  and short of any one rectangle, so the wood's edge isn't in the scan; every part's
  paper joins the scrap. `--border` needs the image cropped to the wood edge first, and
  that edge isn't measurable here. Next step if printwood matters: extend lines that end
  near a stated border box out to it.
- Large crops refine less (sub-pixel zoom capped at 40 M px): a full 600 dpi page ran
  out of memory at 4x.
- Status: Claude, owner review pending.

## 2026-12-12 Dashed notch signs and short pieces

- Question: old plans draw a notch to cut as a dashed box standing on the outline (the
  stringer's section). Bridging closed the dashes into a tab. Decision: a loose piece
  under 3 mm (DASH_MM, assumed: a dash, or a dashed corner's L) is bridged from only when
  each of its ends has a long piece straight ahead, as an outline fragment between two
  breaks does; otherwise it stays loose and trims off as an attached line. Long pieces
  bridge as before, to anything, short pieces included.
- Synthetic: `Degrade.notch_marks` (dashed boxes, 1.6 x 2.4 mm, dashes 0.8 / 0.5 mm).
  Limits as for letters. The first rule (never bridge from short pieces) broke an
  old-print sheet: an outline fragment between two close breaks lost its bridges and the
  part leaked; the fragment rule fixed it.
- Real scan (1938 plan, 200 dpi, private repo): its notch boxes are nearly solid "∩"
  shapes over 3 mm, so they still close into tabs there. Formers without them trace with
  a left-right asymmetry (outline vs its own mirror image) of 0.08–0.10 mm mean, 0.29–0.84
  mm max. The fix that plan needs is semantic: turn tabs of a stringer's width into
  notches, which also needs notches on arcs (part-model: line edges only). In STATUS.
- Also: a region with no centreline (thinner than half a stroke) no longer crashes the
  tracer (found on that scan with bridging off; defensive, no synthetic case).
- Status: Claude, owner review pending.

## 2026-12-13 Notches on arcs, and notch signs as notches

- Question: a former's stringer notches sit on its curved top, and the part model allowed
  notches on line edges only. Decision: `edge` may be an arc; `position_mm` runs along the
  arc. Shape: a rectangle square to the edge at the notch centre, walls parallel (a
  stringer has parallel sides; radial walls would make the notch wider at its mouth than
  the stringer), mouth corners where the walls meet the arc. part-model.md updated.
  Assumed; no plan states it, and at these sizes (1/16 in (1.6 mm) notch, 30 mm (1.2 in)
  radius) the mouth's sagitta is 0.01 mm, below kerf.
- Detection: after a notch is taken out, its mouth, the curves either side and any short
  corner pieces the fitter left (lines under twice the mouth width) become one arc when
  one circle (least squares) fits all their points within 0.15 mm (ARC_FIT_MM, assumed:
  three times the fit tolerance) and they are not straight. A notch is placed on the
  nearest line or arc edge within 0.25 mm of its mouth centre (LOCATE_MM).
- Question: old plans draw a notch to cut as a box standing on the uncut outline (Caudron
  1911 formers, private repo). Decision: `detect_notches(..., signs=True)` /
  `bv trace --notch-signs` also reads a tab (out, across, back in) as a notch when its
  width matches a material; any other tab is outline (a former's whole body is a "tab"
  50 mm wide on its arc's chord). Off by default: whether a plan draws notches this way is
  Claude's call per plan, never the tool's guess.
- Fitter change: a corner next to another corner (a notch floor 1/16 in (1.6 mm) wide) was
  read as an arc, because the doubled window reached the neighbour. The doubled window now
  widens one side at a time and takes the smaller turn. Mutation: the old window fails the
  old-print case where it mattered.
- Synthetic: former F2 (`write_former_plan`, r = 30 mm top arc, three 1/16 in stringer
  notches), drawn cut and as signs; clean, and old-print seeds 1-5. Limits as for
  straight notches (0.15 / 0.3 mm). Exact fitted outline: 0.04 mm, because the fitter lets
  short runs stray past its tolerance (its dent allowance).
- Known limit: in old-print, a gap within 3 mm of a notch (a drawn break, or one the
  tracer bridged) leaves its corners untrusted, and the notch is missed: 5 of 15 cut
  notches and 3 of 15 signs on F2's five seeds. Missed, never misplaced: the tests allow a miss only next to a gap and check
  the outline away from gaps. Next if it matters: flag a bridged gap that sits where the
  outline turns.
- Status: Claude, owner review pending.

## 2026-12-13 Fit tolerance from the drawing

- Question: at the fixed 0.05 mm, worn or hand-drawn lines fit as runs of short pieces
  (old-print R1: 31–39 segments where the truth has 14; a 1938 hand-drawn former: 72).
  Decision: `bv trace --fit` takes `--tol auto` (default) or a number of mm. Auto: three
  times the RMS distance of the drawing's straight edges (spans of at least 8 mm (5/16 in)
  between corners, within 0.3 mm of one line, trusted points only) from their lines, kept
  within 0.05–0.2 mm (0.002–0.008 in). No straight edge: 0.05 mm. Each outline reports
  `fit_tol_mm`. The factor 3, the span length and the 0.2 mm cap are assumed.
- Why straight edges: a straight edge is the one shape whose true form is known without
  the plan; how far the drawn one wanders is the drawing's error. A local noise measure
  (residual of 1 mm windows) could not tell clean from old-print (0.005 mm both): old-print
  wobble is slow (15 mm wavelength).
- Synthetic: wobbly squares (sine of amplitude A: RMS A/sqrt(2)) give 3A/sqrt(2); a half
  disc's arc is not measured; clean sheets keep 0.05 mm. Old-print seeds 1-3: auto picks
  0.11–0.13 mm, at least a third fewer segments, R1 17–18 and F1 13–15 (truth 14 and 12),
  errors within the trace limits (mean 0.024–0.045 mm, max 0.10–0.19 mm; at 0.05 mm: mean
  0.029–0.033, max 0.10–0.19 mm). The cost: up to 0.015 mm more mean error on R1's curves.
- Real scan (Caudron formers, private repo): auto picks 0.11–0.2 mm, segments drop 2–4x,
  and the stringer boxes on F-4, F-5 and F-7 now fit as three straight sides.
- Status: Claude, owner review pending.

## 2026-12-13 Flag gaps where the outline turns

- Question: a notch or corner inside a bridged gap is lost without a trace (former F2,
  old-print: 5 of 15 cut notches missed). Decision: `bv trace --fit` flags each bridged
  gap whose trusted outline 1.5 mm (1/16 in) either side points in directions more than
  17.5 deg apart (half the corner angle): "gap at [x, y] where the outline turns N deg".
  A person or Claude looks there; the tool doesn't guess what hid in it.
- Synthetic: squares with a gap on a corner (flagged) and mid-edge (not), a 30 mm circle
  (not); one bridge reported from both ends flags once. F2 old-print seeds 1-5: every
  missed cut notch has a flag within 3 mm. Drawn as signs, 2 of 3 misses are flagged:
  the third's break sat where the box wall carries the line on, so nothing was bridged.
- Cost: small parts with many breaks get several flags (F2 seed 1: 5); the sample sheet's
  larger parts get 0–2 per sheet.
- Status: Claude, owner review pending.

## 2026-12-13 Round noses are not corners

- Question: a vector-drawn rib (L-29 W1, private repo) has a leading-edge nose of about
  0.5 mm (0.02 in) radius. The fitter read it as a corner and put the corner where the
  lines either side meet: 0.37 mm (0.015 in) off the drawn path. Decision: with the stroke
  width known, a corner whose trace misses that meeting point by more than a sharp
  corner's rounding, (w/2)(1/sin(t/2) - 1) for interior angle t, plus twice the fit
  tolerance, is a drawn curve and is fitted as one. `bv trace --fit` passes the traced
  stroke width; library calls without it behave as before.
- Formula: a sharp corner drawn with stroke w traces as an arc of radius w/2 round the
  paper wedge's tip (the centreline is w/2 outside the paper). Slack of 2x the tolerance
  (assumed): at 1x (TOL_MM only) old-print corners and notches were dropped (F1 seed 3:
  0 of 2 notches, 0.80 mm max); at 2x every synthetic result matches the run without
  the check.
- Synthetic: 40 deg wedge with a 0.5 mm fillet stays round (0.06 mm); the same wedge
  traced sharp with a 0.13 mm stroke keeps its corner at the vertex.
- Real (L-29 W1 rasterized from its vector PDF at 300 and 600 dpi, blue ink only,
  hairlines thickened to 3 px; checked against the PDF's own paths): raw trace mean
  0.023 / 0.015 mm, max 0.053 / 0.034 mm; fit max 0.39 / 0.37 mm before, 0.056 / 0.069
  mm after.
- Status: Claude, owner review pending.

## 2026-12-13 Dashed stretches of outline

- Question: the dash rule (short pieces stay loose unless each end faces a long piece)
  left an outline open where a stretch of it is dashed: a hidden line, or (L-29 W4,
  private repo) a blue rib edge under black dashes, whose blue-only image is dashed.
  Decision: a short piece is bridged when each of its ends faces, straight ahead, a long
  piece or another such short piece running the same way within 20 deg (DASH_TURN_DEG,
  assumed), and every piece chained to it qualifies too. A dashed line between two pieces
  of outline closes; a dashed box turns at its corners and stays loose; a dashed line
  ending in nothing stays loose.
- Synthetic: a 40 mm (1 9/16 in) square with one side dashed (2.0 / 0.8 mm and 1.5 / 0.6
  mm) traces within 0.15 mm. Mutation: chaining without the same-way test fails 6 dashed
  notch-mark tests.
- Real: L-29 W4 now closes; raw trace 0.015 / 0.053 mm, fit max 0.079 mm against the PDF.
- Status: Claude, owner review pending.

## 2026-12-13 Ink colour and hairlines in bv trace

- Question: a plan that draws parts in a colour over other ink (L-29 ribs in blue over the
  black wing, private repo) traces as a tangle in grey. Decision: `bv trace --ink
  {grey,blue,red,green}`: a colour keeps only ink whose channel stands above the other
  two (255 minus the excess), so black, white and other colours become paper. Default grey
  is the old luminance (PIL "L"), unchanged.
- Hairlines rendered from a vector PDF are one pixel wide at any dpi; anti-aliasing breaks
  them into specks the bridging leaves alone. `--thicken N` (odd, px) darkens each pixel's
  N x N neighbourhood first. Claude passes it when the stroke is a hairline; the tool
  doesn't guess.
- Also: an invalid option value (e.g. `--ink mauve`) now reports `bad_arguments`, not
  `unknown_command`.
- Real: `bv trace --ink blue --thicken 3 --fit` on L-29 W1 at 600 dpi gives the scratch
  result (12 segments, tolerance 0.05 mm, no flags).
- Status: Claude, owner review pending.

## 2026-12-12 Which PDF library for intake?

- Options: (A) PyMuPDF (AGPL-3.0 or commercial); (B) pikepdf (MPL-2.0) plus pdfminer.six
  (MIT); (C) poppler's `pdfimages` as a command (GPL).
- Decision: A.
- Why: one library does all three intake jobs. It reports each image's placement
  matrix (dpi and px → page mm, rotated placements included), extracts images without
  re-rendering (JPEG bytes unchanged, lossless images with the same pixels), decodes
  JBIG2/CCITT scans, and returns vector paths with stroke colour (the L-29 plan draws its
  ribs in blue). B needs two libraries and hand-written path and image decoding; C does
  images only. The owner's rule is better tool wins, license a weak tiebreaker (owner,
  2026-12-11). AGPL attaches when someone distributes or serves a modified program; this
  repo stays MIT and only depends on it (assumed, not legal advice). Rollback: replace
  `balsa_vectorize/pdf.py`; its tests are library-independent except the fixture builder.
- Status: Claude, owner review pending.

## 2026-12-12 Commit extracted scan images to balsa-plans, or extract on demand?

- Options: (A) commit each extracted sheet PNG; (B) the sheet entry names the PDF, page and
  image, and tools extract on demand.
- Decision: B (`.claude/rules/part-model.md` → plan.yaml `sheets`).
- Why: extraction is lossless and repeatable, so a committed copy only doubles repo size
  (the Caudron sheet is 1.3 MB; larger plans run to tens of MB) and adds a second file to
  keep in `PRIVATE-CONTENT.md`.
- Status: Claude, owner review pending.

## 2026-12-12 Sheet coordinates for vector PDF pages

- Options: (A) page mm with y down, like sheet pixels; (B) PDF points with y up, as PDF
  stores them.
- Decision: A (`.claude/rules/part-model.md` → Vector sheets).
- Why: crop and trace then work the same on scan and vector sheets: only the unit changes.
  Points with y up would need a second code path and invite sign errors.
- Status: Claude, owner review pending.

## 2026-12-12 Calibration: how references are stored and fitted

- Options for a reference: (A) one measured length in px, as the part model first said;
  (B) its two endpoints in sheet px.
- Decision: B, `{label, expected_mm, p0_px, p1_px}`. Fit sx², sy² by least squares on
  relative error; report each reference's residual in mm.
- Why: a bare px length can't tell which axis it runs along, so it can't separate the two
  scales, and paper shrinks 1–2% differently per axis (DESIGN.md). Relative error lets a
  30" (762 mm) span and a 4" (102 mm) depth count equally.
- Status: Claude, owner review pending.

## 2026-12-12 Calibration with references along one axis only

- Options: (A) error; (B) fall back to one shared scale and flag it.
- Decision: B. One scale when the references' directions spread under about 45°
  (`MIN_DIRECTION_SPREAD`), with an `isotropic` flag in the output.
- Why: many plans state only a span. A flagged single scale still gets work going and the
  flag reminds the reviewer that y may be off by the paper's extra shrink (about 1%,
  estimate). The flag goes into plan.yaml with the calibration, so it isn't lost.
- Status: Claude, owner review pending.

## 2026-12-12 Crop: resample to paper mm, or cut raw sheet pixels?

- Options: (A) cut the sheet's pixels as they are and record the box; (B) resample to
  square pixels in paper mm, axis-aligned with the deskewed paper, and record the transforms.
- Decision: B, bicubic, default output resolution the finer of the two axes (no detail
  lost). A box partly off the sheet is clipped and flagged; a box wholly off is an error.
- Why: the tracer and the notch detector then measure in true paper mm in every direction,
  with no per-axis correction inside them. Resampling softens edges by a fraction of a
  pixel (0.03 mm at 200 dpi, estimate); the transforms stay exact, and `crop_px_to_sheet_px`
  lets a check go back to the original pixels. Revisit if the trace error metric shows
  resampling costs accuracy.
- Status: Claude, owner review pending.

## 2026-12-12 Where is a part's drawing located before it is traced?

- Options: (A) part files with no outline yet; (B) a `regions` list in plan.yaml.
- Decision: B (`.claude/rules/part-model.md` → plan.yaml).
- Why: a part file's outline must come from the tracer, so an outline-less part file would
  be half a part. Regions hold Claude's segmentation (label, box, material, qty) and feed
  `bv crop` and the tracer. First use: balsa-plans Caudron formers and L-29 ribs.
- Status: Claude, owner review pending.

## 2026-12-13 Laser DXF: which version, units and entities?

- Question: what DXF does the owner's laser software (RDWorks) read correctly? No source
  found for RDWorks' supported entities. Its DXF unit is a setting under Config >
  Import/Export, and a mismatch scales parts by 25.4 (Thunder Laser support article "Why
  does the graphic size that imported to RDWorks different from its original size").
- Options: (A) R12 LINE/ARC only; (B) R2000, one closed LWPOLYLINE per loop, arcs as
  bulges; (C) B by default, A on request.
- Decision: C. `bv export-dxf` writes R2000 with `$INSUNITS` 4 (mm) on layer CUT; default
  `--entities polyline`, fallback `--entities lines` (LINE + ARC). Circular holes are
  CIRCLE. Cubics become chords within `--tol-mm` (default 0.01 mm, ~1/10 of a kerf).
- Why: a closed loop is one object for the laser's cut order and inside-first rules, and
  arcs stay exact; loose LINE/ARC is the most widely read form if polylines fail. All
  assumed until the owner's test import (balsa-plans STATUS → Owner).
- Also: kerf offset is not implemented; a plan with `kerf_mm` ≠ 0 is refused rather than
  cut undersize. Parts not `approved` (or synthetic `generated`) need `--draft`. One copy
  per part; qty and mirror are reported, not laid out (nesting comes later).
- Status: Claude, owner review pending; the test cut settles the entity choice.

## 2026-12-13 How to find the fit allowance before any plan part is approved?

- Options: (A) wait for an approved rib and adjust after a failed fit; (B) a coupon:
  one strip, one notch per fit offset, cut once.
- Decision: B, `bv fit-coupon` (default offsets −0.2, −0.1, 0, +0.1, +0.2 mm around a
  1/8" (3.175 mm) spar, notches as deep as the spar, a hole at the tight end). The snug
  notch's offset becomes the plan's `fit_mm`; it includes the kerf, since export doesn't
  offset for kerf yet. Offsets ±0.2 mm assume a balsa kerf near 0.1–0.2 mm (assumed, no
  measurement yet); widen `--offsets` if all five fit or none does.
- Why: synthetic, so it needs no approval and no plan; one cut tests the RDWorks import,
  units, circles and the fit at once.
- Status: Claude, owner review pending.

## 2026-12-13 Trace output to part files: where is the origin?

- Question: `bv make-part` needs a part-local origin. The rib rule (LE origin, x along the
  chord) needs to know which end is the leading edge and where the chord runs.
- Options: (A) bounding-box lower-left, axes as traced; (B) find the LE and chord
  automatically; (C) the caller states LE side and chord.
- Decision: A for now, stated in each part's flags. For a flat-bottom rib drawn LE-left (both
  real ribs so far and synthetic R1) it equals the rib rule. B or C when a plan draws a rib
  the other way round or an undercambered rib needs its chord.
- Also: provenance.transform composes the trace transform with `bv crop`'s
  crop px → sheet px, so it maps sheet px to part mm as part-model.md says. A trace with
  several outlines keeps the largest and flags it.
- Status: Claude, owner review pending.

## 2026-12-13 Same-size materials: which does a notch mate?

- Question: Jimmie Allen lists 3/32" sheet and 3/32" sq. strip; a 2.38 mm notch fits both,
  and the matcher took whichever came first (the sheet).
- Decision: a strip wins a tie; the part gets one flag naming the other material.
- Why: notches hold spars and stringers (strip). A sheet tab into a notch exists (a keel),
  so it stays a flag for a person rather than a silent rule.
- Status: Claude, owner review pending.

## 2026-12-13 A notch wider than its drawn mouth at a bend in the outline

- Question: on a real rib a notch sat where the bottom edge bends, so the fitter made the
  mouth its own 2.37 mm edge. The mated strip (2.38 mm, plus fit later) is wider, and the
  renderer refused it. What should the cut look like?
- Decision: the notch stays square to its own edge at its centre (part-model.md); where a
  wall falls past the edge's end it cuts back into the neighbouring edge, which must be a
  line (else refused). The detector also starts the outline at a vertex with no notch on
  either side, so no notch needs to cut across the outline's start.
- Why: keeps the notch's meaning (centre, width from material, depth) unchanged as fit
  grows; the neighbour is trimmed by a fraction of a mm. Arcs as neighbours wait for a plan
  that needs them.
- Status: Claude, owner review pending.

## 2026-12-13 Pillow's image-size guard

- Pillow refuses images over ~179 Mpx as possible decompression bombs; a real 900 dpi plan
  page is 425 Mpx. Decision: raise the limit to a 36 × 48 in (914 × 1219 mm) sheet at
  900 dpi (1.4 Gpx), not remove it. The files are ones the user chose.

## 2026-12-13 Parts from vector plans: own chaining, or through the DXF importer?

- Question: a vector PDF draws parts as paths. Turn them into parts like a DXF import
  (loops are parts as they are), or like a trace (fit, find notches)?
- Decision: `bv trace-vector` chains the paths in a box with the DXF importer's chaining,
  keeps loops wholly inside the box (smaller than 0.5 mm each way: CAD dots, dropped),
  then fits and finds notches like `bv trace --fit`, with the same output. So
  `bv make-part` takes either, and notches get meaning (mated material) instead of
  staying outline wiggles.
- Fit tolerance 0.02 mm (CAD exports flatten curves within about that). `--ink` keeps one
  stroke colour (L-29: blue ribs over a black wing); `--inner flag` reports loops inside a
  part instead of cutting them, for open questions (L-29 spar squares).
- Result: Fournier RF4 ribs W3–W20 within 0.04 mm mean, 0.19 mm max of the designer's laser
  file (private repo).
- Status: Claude, owner review pending.

## 2026-12-13 Notch walls into a neighbouring arc

- Extends the "notch at a bend" rule: a wall past its edge's end may cut into a
  neighbouring arc as well as a line, within one notch width of the joint. RF4 rib W8 has
  a notch where an arc meets a line, 0.03 mm past the line's start.

## 2026-12-13 Lines across a part: faces, and a new dependency (Shapely)

- Question: Topsy's ribs carry a solid TE-stock line and spar-slot boxes, with T-junctions
  and duplicate strokes; RF4 W1/W2 a sheeting line. Chaining path ends can't close them.
- Options: (A) write noding and face-finding ourselves; (B) Shapely (GEOS): node the
  network (`unary_union`), `polygonize` it into faces.
- Decision: B, behind `bv trace-vector --faces`. Points are snapped to a 0.01 mm grid
  first so near-miss joints node. A face that is another face's hole is its hole, not a
  part. Which faces make the part stays Claude's call per plan (make-part takes the
  largest by default, or `--outline N`).
- Dependency: shapely >= 2.0, BSD-3-Clause (package metadata `License-Expression`). The
  better tool for planar geometry by a wide margin; license permissive.
- Also fixed: a hole drawn as a few straight lines (a square) was fitted as a circle,
  because a circle passes exactly through four corners. Holes are now densified first.
- Status: Claude, owner review pending.

## 2026-12-13: Joining faces into one part (`--merge`)

- Question: after `--faces`, a rib is several faces (body, LE and TE strips, slot arms
  split off by the spar box). Which faces make the part?
- Options: (A) leave it to `--outline N` per face; (B) a rule: the largest face is the
  body; a face sharing an edge with one of its holes (inside its outline) joins the hole;
  a face sharing an edge with the body and no larger than `--notch-max-mm` each way is cut
  as a notch; any other face sharing an edge with the body joins it.
- Decision: B behind `--merge`, off by default. Whether strips belong to a rib is a
  per-plan judgment (Topsy: wing ribs yes, tailplane rib no, both checked against the
  original scan); the flag makes it explicit.
- Status: Claude, owner review pending.

## 2026-12-13: Paper parts on a hatched background (`bv trace --fill`)

- Question: old Aeromodeller rib templates (Topsy) print each part as plain paper on a
  diagonal hatch, often with no continuous outline line. How to trace them?
- Options: (A) blur and threshold (rounded corners, 3 mm error and lost notches in the
  synthetic test); (B) close the dark pixels with a disk a little over half the hatch
  gap, then threshold midway between paper and background.
- Decision: B. The hatch gap is measured from the light pixels in a 1.5 mm band along the
  crop edge (95th percentile of distance to ink, plus 1 px), since a fixed 0.6 mm left a
  real scan's hatch open. Outside corners round by that radius, so `--tol auto` is at
  least 0.6 of it. The edge is the paper side of any drawn line, and parts say so.
- Limit: paper narrower than about twice the radius is lost (STATUS, Dead ends).
- Also: raster `--fit` now keeps a hole that is not a circle as a shaped hole, as
  `trace-vector` and `import-dxf` already do, instead of dropping it with a flag.
- Status: Claude, owner review pending.

## 2026-12-14: Notches on scanned kit plans (`--notch-boxes`, `--notch-shape`, `angle_deg`)

- Question: Guillow's half formers (Mosquito, 200 dpi, 0.5 mm line) have 3/32" notches
  whose walls are only a few line widths long. The fitter rounds or splits them, and the
  three-segment detector found 2 to 6 of each former's 7 to 9. Some notches are drawn as
  a box behind a continuous outline, some inside a closed dashed spar box, and the
  longeron notches run along the fuselage, not square to the former's edge.
- Options: (A) tune the fitter's corner constants; (B) find notches on the traced
  polyline before fitting: close it with a disc wider than any strip's notch, continue
  the edge across each mouth, keep rectangular filled regions as notches; (C) B plus a
  notch angle in the part model for walls turned from square.
- Decision: C. `--notch-shape` (opt-in), `--notch-boxes` (opt-in; a box is cut square to
  the side where it leaves the part), and `angle_deg` on a notch (part-model.md). A turn
  under 4 deg is taken as drawing wobble (synthetic square notches measure within 0.5 deg).
  Shape constants are assumed: closing radius = half the widest strip + 0.5 mm, depth at
  least 0.5 mm, the part past the mouth fills 75% of its rectangle, walls within 30 deg.
- Result: on the Mosquito scan B4, B6, B7 get 8 notches each, B5 7, B2 6, B1 and B3 5.
  A mouth across a real corner is still dropped with a flag.
- Also: both detectors now drop, with a flag, a notch that `cut_notches` refuses (with
  its angle, together with the notches already kept on its edge), so a part file never
  holds a notch that export would refuse. The full test suite kept all its notches.
- Status: Claude, owner review pending.

## 2026-12-14: Printwood line ends that stop short (`--extend-mm`)

- Question: Mr Mulligan's kit printwood (sheet 303A, 600 dpi) leaves every corner open
  by about 2.5 mm and stops lines short of the sheet's edge, so no part's paper is closed
  and `--cells` returns only scrap. STATUS had this as "extend to a stated border box".
- Options: (A) a border box the caller states; (B) draw each line end on, straight, to
  where it meets another end's continuation (a corner), the end facing it (a broken
  line), other ink, or the image edge, within a reach the caller states.
- Decision: B, `--extend-mm` with `--cells`. No box to state, and it also closes open
  corners, which A doesn't. Each cell beside a drawn-on stretch is flagged; the stretch
  is straight, not drawn, so a curved line that stops short is closed by a chord.
- Rules (assumed, from the one real sheet): an end needs 1.5 mm of line without a
  junction (the end direction is a line fit over up to 4.5 mm of it); the ink is median
  filtered before finding ends (a ragged scan skeleton has a spur every few px); two
  rays make a corner only if they cross at 30 deg or more; rays that meet ink go before
  rays to the image edge, and an end that another end's stretch already runs past is
  left alone (it is at its corner; drawing it on left a spur to the edge); 1 to 2 px
  breaks are closed first (3 x 3 closing: pinholes beside a break fork the skeleton, so
  no end is found there).
- Added 2026-12-14 (sheet 303E ribs stayed open): two ends that each point at the
  other within 30 deg are joined end to end, even off line (a curved lower surface
  meeting the trailing-edge line nearly end on); an end's direction is fitted only over
  the stretch that stays within 2 px of its first 1.5 mm, so a short line after a corner
  no longer points the extension round the corner.
- Result: on 303A all 8 parts close at `--extend-mm 8` (one corner needed 6.3 mm: its
  arc fades out before the base line). The "303A" label leaves a 7.7 x 5.3 mm cell
  inside its "0": which cells are parts stays the caller's call.
- Status: Claude, owner review pending.

## 2026-12-14: Sharp points (rib trailing edges) restored by the fitter

- Question: Mr Mulligan sheet 303E's rib trailing edges (about 20 deg) came out 1.0 to
  1.4 mm short of the kit DXF's points, a few up to 3.8 mm. Two causes in `fit.py`: the
  kink test took a hairpin (a turn near 180 deg) for a kink (it compared unoriented
  lines), and the round-nose test (2026-12-13) allowed only the ideal set-back, while on
  a scan the last sliver of paper inside a point is lost, setting the trace back further.
- Decision: the kink test uses the turn of the lines oriented with the travel; the
  corner may sit as far from its trace as the allowed set-back (was 1 mm at most); and at
  points sharper than 30 deg the allowed set-back assumes paper under 0.3 mm wide (at most
  the stroke) is lost, and no corner sits more than 5 mm from its trace:
  (w/2 + 0.15)/sin(t/2) - w/2. 0.3 mm is what 303E's tips measure (assumed from one
  sheet); the 30 deg limit keeps round noses round (40 deg r 0.5 mm and 100 deg r 1 mm,
  also at a 0.2 mm fit tolerance).
- Result on 303E: 15 of 18 ribs' worst point went from 1.0-1.8 mm to 0.2-0.7 mm. Three
  stay 2.0-3.8 mm: their traced tips are blunt (about 1.5 mm across), not points.
- Status: Claude, owner review pending.

## 2026-12-14: V notches in the part model

- Question: KK Cadet's leading edge is a 1/8 in square strip "set on edge" (turned 45
  deg), seated in a V cut into each rib's nose. The model's notch is a rectangle.
- Options: (A) a new feature type; (B) a `shape` on `notch` (`rect` | `v`) and a third
  `across`, `diagonal`, so the width still comes from the mated strip.
- Decision: B. The width stays computed (across the strip's corners + fit), the depth is
  stored as for any notch, and everything that handles notches (compare, export) keeps
  working. A V only on a line edge, walls not turned, not spilling past its edge: the
  cases a traced nose needs first. Detection is not done yet (STATUS).
- Status: Claude, owner review pending.

## 2026-12-14: Finding V notches when tracing (`--notch-shape`)

- Question: how does `bv trace --notch-shape` tell a V from a rectangle, and from an
  inside corner, which is also a filled triangle?
- Decision: a filled region is a V when it differs from the triangle of its mouth and
  its deepest point by at most 20% of the triangle's area, the apex lies over the mouth's
  middle third, and the outline half a mouth past each corner stays within a quarter of
  the mouth of the mouth line (an inside corner turns away). Its depth runs to where
  lines fitted to the two walls meet (a traced line rounds the apex). The width matches
  only strips with a width, across their corners. The closing disc grows to the wall
  length of the widest such V (seated to its centre) plus the margin, so it rests on the
  mouth corners instead of sliding in. A V whose mouth lies on a nearly straight arc
  (the fitter bends long edges) gets one line across the mouth. Thresholds assumed;
  checked on synthetic 3/32 in V notches (three seeds) and the existing shape tests.
- Also fixed: `_smooth_at` judged lines by their end points only, so a mouth on a
  straight edge could merge a whole rectangle into one degenerate line.
- Status: Claude, owner review pending.

## 2026-12-14: 3D assembly, model frame and groups

- Question: which 3D frame do placed parts live in, and how do wing panels with dihedral
  get placed from a top view that draws them flat?
- Options: (A) glTF's frame (Y up, +Z forward) throughout; (B) the aircraft station frame
  (x aft, y right, z up, mm), converted at export; a wing panel (C) placed directly in the
  airframe frame, or (D) laid out flat in its own group frame and turned by the dihedral.
- Decision: B and D. Origin per plan, stated in words; default nose front, centreline,
  thrust line.
- Why: plans dimension stations aft from the nose and heights from a datum, so B keeps
  measured numbers as they are drawn; only the exporter knows about glTF. D matches how a
  plan draws a panel and how it is built (flat on the board, then joined), so top-view
  stations need no trigonometry and a dihedral change is one number.
- Status: Claude, owner review pending.

## 2026-12-14: 3D assembly, geometry library (manifold3d + trimesh, not build123d)

- Question: `docs/DESIGN.md` and STATUS named build123d → glTF → three.js. Which library
  builds the solids and runs the interference check?
- Options: (A) build123d (Apache-2.0, exact B-rep on OpenCascade; its `cadquery-ocp`
  wheel is 67 MB); (B) manifold3d (Apache-2.0, about 1 MB wheel, guaranteed-manifold mesh
  booleans) for solids and trimesh (MIT) for `.glb`.
- Decision: B. Licenses and sizes from PyPI, 2026-12-14.
- Why: every solid here is a flat outline extruded or a rectangle swept along a polyline,
  and the checks need overlap volumes to 0.1 mm, not exact surfaces. Mesh booleans are
  fast and robust at that; the kernel is a sixtieth the size. Tried: a rib slab crossed by
  a spar gave the exact overlap volume, and trimesh wrote the `.glb`. What B gives up is
  STEP export for CAD; add build123d as an optional extra if that is ever wanted.
- Status: Claude, owner review pending. Roll back by switching A2 to build123d; nothing is
  built yet.

## 2026-12-14: 3D assembly, where placements and strip paths come from

- Question: how is each part's 3D position found, and what fills gaps the views leave?
- Decision: Claude names views and boxes; tools measure stations, angles and lines; stated
  plan dimensions (tip height, washout) count as sources. A rib's height with no side view
  or note uses the building-board rule (flat bottom on z = 0, else chord line on z = 0),
  flagged as assumed. A strip's path comes from a view plus notches, two views (lofting),
  or notches alone; when two sources exist their difference is a check, not averaged.
- Why: the same rule as part tracing (no coordinates read by eye), and a flagged default
  keeps the pipeline moving on plans that draw no wing section.
- Status: Claude, owner review pending.

## 2026-12-14: 3D assembly, check thresholds and viewing

- Question: when is an overlap an error, when is a view mismatch worth reporting, and how
  does the owner see a model from a copyrighted plan?
- Decision: interference over 0.1 mm beyond the designed fit is an error; projected-view
  residuals over 0.5 mm (about a drawn line width) warn. Review PNGs (top, side, front,
  three-quarter, overlays) rendered headless and posted in the thread; an interactive
  viewer per plan only as a private artifact; the generic viewer here loads three.js
  pinned from npm, not vendored.
- Why: thresholds assumed, to revisit after the first real plan. PNGs work on a phone with
  nothing installed; plan geometry never goes on a public URL (`docs/DESIGN.md`).
- Status: Claude, owner review pending.

## 2026-12-14: 3D assembly A1-A2 details

- Question: what A1 and A2 build first, and how a check measures what it reports.
- Decisions: (1) A1 writes no view sheets; they move to A3, where the view tools are
  their first consumer and their check. (2) An overlap's size is its smallest extent along
  either body's own axes, not the model frame's: a 1.6 mm rib overlap read 1.86 mm on the
  tilted wing panel's world box. (3) Symmetry holds by construction for `mirror_of`
  groups, so no check until a plan places sides separately. (4) The spar line is fitted
  through the floors of the notches each strip seats in, so it needs a placed strip; a
  strip from notches alone is A3 (`bv fit-member`). (5) Seats are checked for square
  rectangular notches only; V and turned notches are reported as not checked.
- Why: smallest useful first step that a real plan can use, with every expected value in
  the tests worked by hand.
- Status: Claude, owner review pending.

## 2026-12-14: Review page v1 details (`bv review-page`)

- Question: what the first review page measures and how it picks what to show, where
  `docs/REVIEW-PAGE.md` leaves it open.
- Decisions: (1) Each part's image is cropped around its outline's bounding box plus 5 mm
  (0.2 in), not around `crop_px`: some regions are whole pages (printwood cells,
  synthetic sheets). (2) Downsampling: 20 px/mm (508 dpi) and at most 4 MP per part
  image, both assumed; box filter, so the overlay keeps the exact pixel map. (3)
  "Off-ink": distance from each outline sample to the nearest pixel darker than the
  crop's Otsu threshold, taken to that pixel's edge (centre less half a pixel); known to
  about a pixel. Colour scans (blue ink) are read as grey. (4) Reference pairing:
  the 4 references closest in area and perimeter are registered (rotation, shift, mirror,
  no scale) at a coarse 0.5 mm sampling, and the best is registered again at full
  sampling (Mr Mulligan's 77 parts: about 4 min, from over 15); ambiguous when a different shape (another label,
  or area or perimeter off by more than 0.1%) is within 20% + 0.005 mm of the best; weak
  over 0.5 mm. Both thresholds assumed. (5) Deviation against a confident reference is the
  distance from each traced sample to the placed reference outline (one-sided). (6) The
  browser check runs in CI: Playwright for Python, dev dependency (Apache-2.0).
- Why: exact overlay first (tested against the drawn line's centre on a distorted synthetic
  sheet, under 0.05 px); the rest are the cheapest rules that agree with the hand pairings
  in balsa-plans (Jimmie Allen root rib: wr4, 0.047 mm mean, as in its check notes).
- Status: Claude, owner review pending.

## 2026-12-14: Review page, whole sheets

- Question: how much of the sheet to carry so a part can be seen in context, within the
  20 MB page budget a phone downloads.
- Decision: one image per sheet at 8 px/mm (203 dpi), at most 12 MP, JPEG quality 75; each
  part stores the 2x3 map from it to its crop, and the crop (20 px/mm) draws on top, so a
  part stays sharp and the sheet around it is coarser. Both numbers assumed.
- Why: 8 px/mm keeps a 0.3 mm drawn line about 2 px wide, readable when zoomed out; Mr
  Mulligan's five sheets add a few MB. Tiled pyramids would be sharper everywhere but need
  many files or a server.
- Status: Claude, owner review pending.

## 2026-12-14: Rib tracing errors from the owner's overlay review

The owner reviewed the overlay pages and flagged four errors (RF4 W1, Jimmie Allen root and
tip ribs, private repo). Each had its own cause; each fix has a synthetic test.

- **Vector junctions.** Question: why did RF4 W1's sheeting band merge into the rib?
  Its sheeting line ends on the notch line to a millionth of a mm. The gap-closing
  connector took its direction from end to foot, which at that distance is rounding
  noise; it pointed back up the line, and after snapping to the 0.01 mm grid nothing met.
  Decision: the connector runs to the foot, and a tick through the foot crosses the line
  square to it, 0.02 mm each way. Also: a part face holding 5 or more stipple dots is
  flagged (a shaded band merged in); 5 assumed.
- **Notch walls.** Question: square to the edge, or as drawn? A rib's spar notches are
  drawn square to the chord; on a top edge sloping 2-3 deg, "square to the edge" tilted
  them (the Jimmie Allen parts DXF has them square to the chord). Decision: the detector
  measures each notch's walls; notches whose walls agree within 3 deg share one axis (their
  mean), kept from 0.1 deg of turn; a notch with walls 4 mm or longer (a slot) keeps its
  own. A lone short notch stays square to its edge (one notch's 2 mm walls wobble 5 deg
  on old-print scans). 3 deg, 4 mm and 0.1 deg assumed.
- **Prongs.** Question: is attached ink thicker than the line part material? Where a part
  is thinner than its drawn line (prongs beside a tip slot), its two lines merge, and the
  leader-trimming step cut the prongs off. Decision: an attached piece whose ridge is at
  least 1.3 lines thick at its 90th percentile is kept, and flagged (a bold letter or an
  arrowhead touching the outline would be kept too). Leaders and letters are one line
  thick. 1.3 assumed; prongs under half a line thick are still cut (synthetic, 600 dpi).
- **No sag.** Question: what may a fitted segment do inside the tolerance? `--tol auto` is
  3 x the wobble's RMS (0.12 mm on the Jimmie Allen ribs), and one segment sat 0.13 mm off
  a gently curved edge for about 10 mm. Decision: besides the max-deviation rule, the
  running median of the signed residuals over 3 mm must stay within 0.6 x the tolerance
  (at least 0.05 mm). Slow wobble peaks at about 1.4 x RMS (0.47 x tolerance) and passes.
  Evidence (old-print sample sheet, seeds 1-3, auto tolerance): mean error to the truth
  r1 0.041-0.045 -> 0.028 mm, f1 0.023-0.031 -> 0.025-0.027 mm; r1 segments 17-18 -> 26-31. The
  segment-count test now asks for fewer segments than the fixed tolerance and at most
  2.4 x the truth's count (was 2/3 and 1.3 x). 0.6 and 3 mm assumed.
- Results on the real parts (balsa-plans D49): RF4 W1 0.17 -> 0.04 mm mean, 1.29 -> 0.19
  mm max vs the laser file; Jimmie Allen tip rib 0.12 -> 0.045 mm mean, 2.89 -> 0.50 mm
  max (the 0.50 is a stray zig-zag in the designer's DXF); root rib 0.047 -> 0.030 mm.
- Status: Claude, owner review pending.

## 2026-12-14: notch walls flush to the surface, and a plan.yaml override

- **Notch walls follow each notch's drawing.** The owner, after the review above: "The
  spar notches should be generally be flush to the surface like in w1", while the
  Jimmie Allen's chord-square notches "match the print". The shared-axis rule above turned
  RF4 W1/W2's flush notches up to 2.9 deg. Decision: per notch, its measured walls pick
  the nearer of two candidates, square to its own edge or the shared axis (when 2+
  notches agree within 3 deg); long walls (4 mm+) keep their own; on the shape path
  (`--notch-shape`) a lone notch keeps a turn of 4 deg or more as before. Synthetic
  tests: flush notches on edges 1.5 deg apart stay square on both paths.
- **`notch_walls` override in plan.yaml** (owner, 2026-12-14: "an option to force flush to
  edge (or spar axis) either drawing wide or only for certain parts ... to correct a poor
  drawing ... or just to update and-or reengineer a design"). Modes `drawn` (default),
  `surface`, `spar-axis`; plan-wide or per part; applied by `bv make-part`. A correction is
  recorded in `provenance.notch_walls` (each changed notch's drawn and new angle) and a
  flag, which the review page lists. `spar-axis` groups walls within 10 deg (assumed). A
  notch deeper than 3 widths is a slot (the Jimmie Allen tip slot, 5 widths) and keeps
  its drawn walls in every mode (3 assumed): forcing a tip slot flush would turn it off
  the tip's line. Part model updated first (`.claude/rules/part-model.md`).
- **Off-ink deviation on vector sheets.** Building review pages for every plan showed
  Topsy and L-29 parts 5 to 30 mm "off ink" while on their lines: their hairlines render
  faint (grey 216-231) next to solid labels, and Otsu's threshold (204) took only the
  labels as ink. Decision: on a vector render, ink is anything 20 grey levels darker than
  the paper (its 99th percentile); scans keep Otsu. Topsy W2 mean 5.57 -> 0.004 mm. 20
  assumed.
- Status: Claude, owner review pending.

## 2026-12-14: Review notes (annotations and verdicts)

- Question: how marks made on a static, offline review page get back to a session, and how
  a verdict is kept from approving a part that changed after the owner looked at it.
- Decisions: (1) One exported JSON file (download, or copy where downloads are blocked);
  marks kept in localStorage meanwhile. (2) Marks in sheet units, the frame every tool
  shares, plus part mm when made on a part. (3) Each verdict carries a hash of the part
  file; `bv annotations --apply` writes only verdicts whose part is unchanged, and never
  without `--apply`. (4) A `missing` box becomes a region proposal, not a region: Claude
  still segments and traces it. (5) Kinds kept to five; free text carries the rest.
- Why: works on a downloaded file on a phone with no server; the hash rule keeps "only the
  owner approves" true for the part as cut.
- Status: Claude, owner review pending.

## 2026-12-14: review page after the owner's look at every plan

- **Holes on the whole-sheet view.** The owner: the Mosquito's cutouts were traced "but
  it doesn't show on the full view which is misleading". Each part's holes now go on the
  sheet image too (sheet view, Sheets tab, and the other parts behind a part).
- **Every PDF page.** The owner: "the html should show all the PDF pages, not just the ones
  that geometry was pulled out of". Every page of the plan's `source/*.pdf` that no sheet
  names is added to the Sheets tab, context only, at most 4 MP each (assumed: keeps a
  page with several printwood sheets near its old size).
- **Trimmed overlay fit.** RF4 W2's laser part is 1.2 mm shorter at the nose than the
  drawing; the least-squares fit spread that along the rib and the notches looked
  shifted ("way off"). The review page's final fit to the reference now leaves out the
  worst 5% of points each step (`register(trim=)`). Synthetic test: a 1.2 mm shorter
  nose keeps the notches at 0 (plain fit: 0.4 mm off). 10% stalled and 20% left out the
  trailing edge too, so 5% (assumed). RF4 W2 mean 0.084 -> 0.058 mm, the nose 1.56 mm max.
- Status: Claude, owner review pending.
