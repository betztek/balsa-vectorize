# Status

Updated: 2026-12-11

## Now

Repo set up (PR #1 merged): package skeleton, `bv` command line with `--version`, CI (`ci-ok`), part
model draft in `.claude/rules/part-model.md` (proposed, owner review pending).
No vectorizing code yet.

## Next session

1. Synthetic plan generator (first item under Next): one rib with known outline and two
   spar notches, rendered to a PNG at a stated dpi; ground truth as a part file. Test first.
2. Contour error metric against that ground truth.

## Next

- [ ] Phase 0: synthetic plan generator. Draws ribs/formers with known geometry, then
      degrades them (line wobble, broken lines, hatching, 1–2% per-axis shrink, skew, paper
      tone). Output: image + ground-truth part files. This is the public test suite.
- [ ] Phase 0: contour error metric (mean and max distance in mm between a traced outline
      and ground truth) and a notch-width check.
- [ ] Calibration tool: fit per-axis scale from reference dimensions.
- [ ] Crop tool: region of a sheet at a stated mm-per-px, with the transform recorded.
- [ ] Trace tool: crop → outline → fitted lines/arcs/splines in part-local mm.
- [ ] Notch detector: find notches on a traced outline; emit typed `notch` features.
- [ ] Phase 1: one rib from a real scan (private repo) → DXF → laser → fits the spar.
- [ ] Phase 2: whole plan, plus an overlay page to approve or reject each part.
- [ ] When CC or public-domain test files are first needed: revisit the approval rule for
      third-party files in this repo. Kept as "owner approves each" for now (owner, 2026-12-11).
- Later: nesting (Deepnest/SVGnest, rotation 0/180° for grain), 3D assembly + checks
  (build123d → glTF → three.js), rescaling to real stock sizes, airfoil tools, foam plans.

## Blocked

- (none)

## Owner

- [ ] Optional, when installs get slow: ask a Claude Code session to set the cloud
      environment's setup script to run `scripts/setup.sh`, and record whether it worked
      in CLAUDE.md → Environment quirks.
- [ ] Review the part model (`.claude/rules/part-model.md`): approve or change.

## Dead ends

- (none yet)

## Done (recent)

- 2026-12-11 Setup PR #1 merged. Design rationale written to `docs/DESIGN.md`.
- 2026-12-11 Repo created, MIT license, Claude GitHub App installed, branch auto-delete on (owner).
