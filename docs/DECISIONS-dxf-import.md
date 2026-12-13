# Decisions: DXF import (2026-12-12)

The owner asked Claude to work on its own and log the questions it would have asked
(owner, 2026-12-12). Say "undo Xn" to reverse one. Kept in its own file so parallel
threads' decision logs don't collide; fold into `DECISIONS.md` when convenient.

- **X1. Library: ezdxf** (MIT; its dependencies numpy BSD-3, fonttools MIT, pyparsing MIT,
  typing_extensions PSF). The most complete Python DXF reader: OCS, blocks, splines,
  bulges, and a `path` module that turns splines into exact Béziers. No contender close.
- **X2. Imported parts get `status: reference`**, a new status in the part model. They are
  ground truth for comparison, not traced parts; cutting one still needs the owner's
  approval. Changed `.claude/rules/part-model.md` first.
- **X3. Units: never guessed.** `$INSUNITS` when the file has it; otherwise the caller must
  say, or the import fails with `units_unknown`. Caller units that contradict the file are
  an error (`units_conflict`), not an override.
- **X4. Part-local origin**: lower-left of the outline's bounding box, orientation as drawn,
  stated in `flags`; the transform is recorded. Turning ribs to the rib rule (LE at origin)
  waits until a comparison needs it.
- **X5. Curves are kept exact**: arcs stay arcs (including polyline bulges and mirrored
  arcs from a negative extrusion), cubic splines stay cubics; other curves (higher-degree
  splines, ellipses) become cubic Béziers via ezdxf.
- **X6. Chaining tolerance 0.05 mm by default.** Hand-traced files (Mr Mulligan) have joins
  up to 0.11 mm; the caller raises the tolerance per file and the largest gap closed is
  reported. Open paths are reported, never forced shut.
- **X7. Holding tabs** (laser files leave short uncut gaps) are bridged only on request
  (`--bridge-mm`) and only when the gap continues the path on both sides within 10°.
  Without the angle test, nearby notch walls would join. Fournier RF4: 6 mm closes 147
  parts; looked right in a render of every part.
- **X8. Parts-sheet edges** (outermost axis-aligned rectangles holding parts) are dropped
  only on request (`--sheet-border`); without it a warning says when one loop holds all.
- **X9. Text**: one TEXT/MTEXT inside a part becomes its label; several become `mark`
  features with a flag. Text outside every part is reported as `stray_text`.
- **X10. DWG**: not read here. A plan session converts DWG to DXF with LibreDWG's
  `dwg2dxf` (GPL-3.0, conda-forge build 0.9.3, run as a separate program, not a dependency
  of this package). Only its `-m` (entities only) output reads cleanly in ezdxf; the units
  are then taken from `$INSUNITS` in its full output. One of three DWGs tried failed to
  convert (Fournier RF4 plot file, a newer format).
- **X11. Hole key on merge with main** (2026-12-13): main's part model spells it
  `centre`; the importer now writes `centre` too. Imported parts also have shaped holes
  (`outline`), which main's code assumed away: `hole_polylines` and `transform_part` now
  handle them, and `compare_holes` pairs circles only and counts shaped holes under
  `shaped` (present only when there are any, so existing reports don't change). Scoring
  shaped holes waits until a traced part has one.
