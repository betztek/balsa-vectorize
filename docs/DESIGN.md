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

## Capture

- Default: a print shop's roll-feed wide-format scanner, 300–400 dpi grayscale, about
  $2/sheet (2026). Expected geometric error ~0.1% (estimate).
- Phone photos are good enough for reading a plan, not for cut geometry (0.5–1%+).
- DIY option for fragile plans: a camera on the planned CNC knife cutter's gantry over
  its vacuum table, with a calibration target.
- The paper itself is distorted: blueline prints and magazine pull-outs shrink 1–2%,
  differently per axis (estimate). Calibration fits X and Y scale separately to dimensions
  the plan states (span, grid, stock callouts). Outerzone warns its scans may be mis-scaled.

## Verification loop

Cheap checks in code first: the spar line passes through every rib notch; rib heights match
the side view; mirrored pairs match; part count matches the plan; no feature smaller than the
kerf. Then overlays of traced vectors on the scan with a diff in mm. Later, build123d
(Python CAD on OpenCascade) extrudes and places parts, exports glTF, and a three.js viewer
shows it; the agent screenshots it headless and the owner views it on a phone. The viewer is
generic and lives here; models load locally, so no plan geometry goes on a public URL.

## Laser specifics

- Output DXF for RDWorks (Ruida controller, CO2 laser). What RDWorks accepts in a DXF is
  assumed until tested.
- Kerf is compensated at export, per material.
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
