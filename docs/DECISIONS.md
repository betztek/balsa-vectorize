# Decisions

Questions Claude decided without asking, so work could continue (owner, 2026-12-12: decide,
log the question, reasoning and decision, review later). Each entry is open for the
owner's review until marked otherwise. Rolling one back is cheap; say which.

Format: `## YYYY-MM-DD <question>` then Options, Decision, Why, and Status.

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
