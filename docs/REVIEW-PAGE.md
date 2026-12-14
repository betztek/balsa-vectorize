# Review page: traced parts over the plan

Spec v1, agreed with the owner 2026-12-14 (project thread "Spec plan overlay viewer").
Not implemented. This is the STATUS "Phase 2 overlay page". Items marked (owner, 2026-12-14)
were the owner's calls; the rest are Claude's recommendations that the owner accepted the same
day. Numbers marked assumed have no source yet.

## Why

`bv compare` gives numbers (mean and max deviation, notch checks) but no picture. Approving a
part for the laser means looking at it on the drawing it came from. Before this spec, the repo
had no way to draw a part over its scan.

## A. Delivery

- One self-contained HTML file per plan (images inlined, no external requests), written to the
  project's shared files. The owner downloads it and opens it from Downloads on Android, where
  scripts, toggles and pinch-zoom work; on desktop it opens directly (owner, 2026-12-14,
  tested with a synthetic test page).
- GitHub doesn't work for this: a private repo shows HTML as source.
- iPhone: the Files app previews HTML without running scripts (user reports, not Apple's
  docs). Not a target.
- Later: Cloudflare Pages with Direct Upload (`wrangler`), behind Cloudflare Access (email
  one-time PIN), so pages open by URL (owner, 2026-12-14; owner todo in balsa-plans STATUS).
  Build output is laid out for that from the start (B).
- The pages hold crops of copyrighted plans: never share a file or URL publicly.

## B. Generation

- `bv review-page plan.yaml --out DIR`, in this repo. Static page: plain JS, no CDN, no new
  runtime dependency.
- Output: `DIR/index.html` (list of plans) and `DIR/<plan-id>.html` (one self-contained page
  per plan). The same directory is the Pages site later.
- In balsa-plans: `plans/<id>/out/review/`, gitignored, rebuilt on demand, so plan images never
  go into git or PRIVATE-CONTENT.md.
- Size: a plan page stays under about 20 MB (Mr Mulligan's 77 parts estimated at 15 MB).

## C. Images

- Per part: native sheet pixels at `provenance.crop_px` plus a 5 mm (0.2 in) margin, not
  resampled, so the overlay maps through the part's stored transform exactly.
- Raster sheets above about 20 px/mm (508 dpi) are downsampled to that (assumed cap), JPEG.
- Vector sheets: the PDF box rasterized at the same density.
- Per sheet: one whole-sheet image at 8 px/mm (203 dpi), at most 12 MP, never above the
  scan's own pixels (both assumed). It sits under each part's crop, so zooming out from a
  part shows the whole sheet with the other parts drawn on it (owner asked, 2026-12-14).
- Sheet images are extracted from the source PDF on demand (`bv pdf-extract`), never committed.

## D. Layers (each with a toggle)

1. Scan, with an opacity slider.
2. Traced outline as it will be cut: notches at mated size + fit, holes, marks.
3. Reference part from the plan's DXF where it ships one (E).
4. Notches: blue when mated, red with `measured_width_mm` when `mates: null`.
5. Origin and axes; grain arrow once `grain_deg` is set.

Lines draw 1.5 screen px wide at any zoom (`vector-effect: non-scaling-stroke`). Part mm map
to sheet px through the inverse of `provenance.transform`.

## E. Reference pairing and placement

Reference parts (`status: reference`, from `bv import-dxf`) have no place on the scan and often
no label.

- Pairing: register each traced outline against every reference part of the plan
  (`metrics.register`, as `bv compare --register`) and keep the lowest mean deviation.
  Flagged, and drawn without a reference layer ("no confident match"), when the runner-up is
  within 20% of the best or the best mean is over 0.5 mm (0.02 in) (both assumed). Exact
  duplicates across DXF files count as one.
- Placement: rotation, shift and mirror from that fit, no scale, so the layer shows shape
  error, not placement, and a calibration error stays visible.
- Each pairing is shown with its score, never applied silently.

## F. Deviation colouring

- Along the traced outline, against the reference where there is one, else "off-ink": where
  the outline leaves the drawn line by more than half its width (catches extended line ends
  and bridged gaps).
- One tolerance slider T, 0.002 to 0.04 in (0.05 to 1 mm), default 0.008 in (0.2 mm)
  (assumed, from the synthetic old-print target of 0.25 mm): green up to T/2, amber up to T,
  red above T (owner asked for a slider, 2026-12-14). The part list re-sorts by the share of
  outline over T. T is remembered (localStorage).

## G. Layout

- Phone: part cards with thumbnails, sorted worst-first, each with mean/max, flag count and
  status. Tap for detail: pinch-zoom and pan, swipe to next and previous, toggle chips at the
  bottom, flags listed under the image. Sheets tab: each sheet opens full size in the same
  zoomable view (owner asked, 2026-12-14); tap a part on it to open that part.
- Works inside an iframe's srcdoc (Claude's file preview), where the URL can't follow the
  open part.
- Desktop (final plan review is likely there; owner, 2026-12-14): two panes, list left and
  part right; wheel zoom, arrow keys for next and previous.

## H. Review notes: verdicts and marks

Built 2026-12-14 (owner asked: a way to tell a session where the issues are and what wasn't
traced, for layouts no tracer will guess; approve and reject folded in).

- Verdicts: per part, Approve or Reject with an optional note. Each carries the part file's
  fingerprint (`part_hash`) and the date.
- Marks: an Annotate toggle in the zoomable view; a tap drops a pin, a drag draws a box, on
  a part or on a whole sheet. Kinds: `outline` (wrong outline), `missing` (a part not
  traced), `notch`, `hole`, `note`; plus free text. Stored in sheet units (scan px, or page
  mm on a vector sheet), and in part mm when made on a part. Shown on every view of that
  sheet.
- Kept in the browser (localStorage, per plan) between visits. Export downloads one JSON
  file; Copy puts it on the clipboard where a preview blocks downloads.
- File: `{format: "bv-review-annotations", version: 1, plan: {id, title}, build: {hash,
  tool}, exported, annotations: [{id, kind, text, sheet, part?, at: {point | box},
  part_mm?: {point | box}, created}], verdicts: {<part id>: {verdict, note, part_hash,
  date}}}`. `build.hash` covers plan.yaml and every part file the page was built from.
- `bv annotations FILE --plan plan.yaml [--apply]`: checks the plan id; warns when the
  parts changed since the build; a `missing` box becomes a region proposal (plan.yaml
  `regions` form, flagged as from the owner's mark); every other mark is an issue to work.
  With `--apply`, verdicts go into part files that are unchanged since the build: approve
  sets `status: approved` and the flag `approved (owner, date)`; reject keeps `traced`
  and adds `rejected (owner, date): note`. The owner's file is the owner's action, so only
  the owner approves.
- Storage on a hosted page (Pages + Access) can replace export later; the file format stays.

## I. Scope

v1 = A to G, read-only, run on Jimmie Allen, Fournier RF4 and Mr Mulligan (private repo).
Later: tap two points to measure; one part before and after a tracer change (regressions).

## J. Done when

- `python -m pytest -q`: on a synthetic old-print sheet, overlay points land within 0.05 px of
  the generator's truth (expected values from the generator, not from the page code).
- Playwright at phone size (390 x 844 px) and desktop size (1440 x 900 px): no console errors,
  the list renders, opening a part shows its layers (owner asked for desktop, 2026-12-14).
- Pages built for the three real plans and opened by the owner.

## Docs and demo

`shot-scraper` (1.12, September 2026, Apache-2.0) for README screenshots and a short demo video
(`shot-scraper video`, a YAML storyboard; `--mp4` through ffmpeg), regenerated by a script, as
a dev-only dependency (owner asked, 2026-12-14). Synthetic plans only, since this repo is
public. Verification stays in pytest + Playwright, which assert results; screenshots only
show them. To check first: Python Playwright 1.63 reuses the session's installed Chromium
(assumed); whether GitHub plays a repo-stored video in a README (else an animated WebP or GIF).

Estimate: 4 to 6 hours of Claude time, one PR per repo (about 75% confident).
