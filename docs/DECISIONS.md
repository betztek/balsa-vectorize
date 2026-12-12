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
