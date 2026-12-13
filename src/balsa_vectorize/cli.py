"""Command line entry point.

Every command prints one JSON object on stdout, so an agent can parse it.
Errors are {"error": {"code": ..., "message": ...}} with a non-zero exit code.
"""

import argparse
import json
import sys

from balsa_vectorize import __version__


class _JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        unknown = message.startswith("argument command: invalid choice")
        code = "unknown_command" if unknown else "bad_arguments"
        _emit({"error": {"code": code, "message": message}})
        sys.exit(2)


def _tol(value):
    if value == "auto":
        return value
    try:
        tol = float(value)
    except ValueError:
        tol = 0.0
    if not tol > 0:
        raise argparse.ArgumentTypeError(f"expected auto or a positive number of mm, got {value!r}")
    return tol


def _thicken(value):
    try:
        size = int(value)
    except ValueError:
        size = 0
    if size < 1 or size % 2 == 0:
        raise argparse.ArgumentTypeError(f"expected an odd number of px, 1 or more, got {value!r}")
    return size


def _emit(obj):
    print(json.dumps(obj))


def build_parser():
    parser = _JsonArgumentParser(prog="bv", description=__doc__)
    parser.add_argument("--version", action="store_true", help="print version as JSON")
    sub = parser.add_subparsers(dest="command")
    for name, what in [
        ("synth-rib", "rib R1"),
        ("synth-sheet", "rib R1 and former F1"),
        ("synth-printwood", "former F1 on the sheet's edge and rib R1 (clean only)"),
    ]:
        synth = sub.add_parser(name, help=f"write a synthetic plan with {what}")
        synth.add_argument("--out", required=True, help="plan directory to write")
        synth.add_argument("--dpi", type=int, default=300, help="sheet resolution (default 300)")
        synth.add_argument(
            "--preset", default="clean", choices=["clean", "old-print"], help="degradation"
        )
        synth.add_argument("--seed", type=int, default=0, help="random seed (default 0)")
    tr = sub.add_parser("trace", help="closed centreline outline per part, sheet px (v0, raw)")
    tr.add_argument("image", help="sheet image (PNG)")
    tr.add_argument("--dpi", type=float, help="override the dpi stored in the image")
    tr.add_argument("--fit", action="store_true", help="also fit lines/arcs/cubics, in mm")
    tr.add_argument(
        "--ink",
        choices=["grey", "blue", "red", "green"],
        default="grey",
        help="trace only ink of this colour (default grey: all dark ink)",
    )
    tr.add_argument(
        "--thicken",
        type=_thicken,
        default=1,
        help="darken each pixel's neighbourhood of this odd size, px: hairlines (default 1)",
    )
    tr.add_argument(
        "--transform", help="sheet px -> part mm, JSON 2x3 [[a,b,c],[d,e,f]]; needed with --fit"
    )
    tr.add_argument(
        "--tol",
        type=_tol,
        default="auto",
        help="fit tolerance, mm, or auto (default): from how far the drawing's straight "
        "edges wander",
    )
    tr.add_argument("--plan", help="plan.yaml: with --fit, find notches and match materials")
    tr.add_argument(
        "--notch-signs",
        action="store_true",
        help="with --plan: boxes drawn on the outline, as wide as a material, are notches",
    )
    tr.add_argument(
        "--cells",
        action="store_true",
        help="trace every paper cell on its own (parts sharing lines); all cells returned",
    )
    tr.add_argument(
        "--border",
        action="store_true",
        help="with cells: the image edge closes parts (printwood); flagged",
    )
    cmp = sub.add_parser("compare", help="contour error and notch check: traced part vs truth")
    cmp.add_argument("--plan", required=True, help="plan.yaml (materials and fit)")
    cmp.add_argument("--truth", required=True, help="ground-truth part file")
    cmp.add_argument("--traced", required=True, help="traced part file")
    cmp.add_argument(
        "--register",
        action="store_true",
        help="align the traced part to the truth first (for references in another pose)",
    )
    cmp.add_argument("--scale", action="store_true", help="with --register: fit a scale too")
    return parser


def _compare(args):
    from pathlib import Path

    import yaml

    from balsa_vectorize.metrics import compare_holes, compare_notches, contour_error, register
    from balsa_vectorize.part import outline_polyline, transform_part

    plan = yaml.safe_load(Path(args.plan).read_text())
    truth = json.loads(Path(args.truth).read_text())
    traced = json.loads(Path(args.traced).read_text())
    out = {}
    truth_poly = outline_polyline(truth, plan)
    if args.register:
        r = register(outline_polyline(traced, plan), truth_poly, scale=args.scale)
        out["register"] = {k: r[k] for k in ("matrix", "mirror", "scale")}
        out["contour"] = contour_error(r["points"], truth_poly)
        if r["mirror"]:
            out["notches"] = out["holes"] = None
            out["note"] = "mirrored: notches and holes not compared"
            _emit(out)
            return 0
        traced = transform_part(traced, r["matrix"])
    else:
        out["contour"] = contour_error(outline_polyline(traced, plan), truth_poly)
    out["notches"] = compare_notches(traced, truth, plan)
    out["holes"] = compare_holes(traced, truth)
    _emit(out)
    return 0


def _trace(args):
    from pathlib import Path

    import numpy as np
    from PIL import Image

    from balsa_vectorize.trace import ink_image, trace_cells, trace_sheet

    image = Image.open(args.image)
    dpi = args.dpi or image.info.get("dpi", (None,))[0]
    if not dpi:
        _emit({"error": {"code": "no_dpi", "message": "image states no dpi; pass --dpi"}})
        return 2
    dpi = round(float(dpi), 2)  # PNG stores whole px per metre: 300 dpi reads 299.9994
    grey = ink_image(np.asarray(image.convert("RGB")), args.ink, args.thicken)
    if args.cells or args.border:
        outlines = trace_cells(grey, dpi=dpi, border=args.border)
    else:
        outlines = trace_sheet(grey, dpi=dpi)
    if args.fit:
        from balsa_vectorize.fit import drawing_tolerance, fit_outline, gap_flags
        from balsa_vectorize.holes import fit_hole

        if not args.transform:
            _emit({"error": {"code": "bad_arguments", "message": "--fit needs --transform"}})
            return 2
        t = np.array(json.loads(args.transform), dtype=float)

        def to_mm(pts):
            return np.asarray(pts, dtype=float) @ t[:, :2].T + t[:, 2]

        plan = None
        if args.plan:
            import yaml

            plan = yaml.safe_load(Path(args.plan).read_text())
        for o in outlines:
            untrusted = [q for b in o.get("bridges_px", []) for q in to_mm(b)]
            pts = to_mm(o["outline_px"])
            tol = drawing_tolerance(pts, untrusted) if args.tol == "auto" else args.tol
            o["fit_tol_mm"] = tol
            stroke = o["stroke_px"] * abs(np.linalg.det(t[:, :2])) ** 0.5
            o["outline"] = fit_outline(pts, tol=tol, untrusted=untrusted, stroke_mm=stroke)
            o["flags"] = o["flags"] + gap_flags(pts, [to_mm(b) for b in o.get("bridges_px", [])])
            fitted = [fit_hole(to_mm(h)) for h in o.get("holes_px", [])]
            o["holes"] = [h for h in fitted if h["type"] == "hole"]
            hole_flags = [h["message"] for h in fitted if h["type"] == "flag"]
            if plan is not None:
                from balsa_vectorize.notch import detect_notches

                found = detect_notches(o["outline"], plan, signs=args.notch_signs)
                o["outline"], o["notches"] = found["outline"], found["notches"]
                o["flags"] = o["flags"] + found["flags"]
            o["flags"] = o["flags"] + hole_flags
    _emit({"dpi": dpi, "outlines": outlines})
    return 0


def _synth_rib(args):
    from pathlib import Path

    from balsa_vectorize.degrade import Degrade
    from balsa_vectorize.synth import write_printwood_sheet, write_rib_plan, write_sample_sheet

    out = Path(args.out)
    write = {
        "synth-rib": write_rib_plan,
        "synth-sheet": write_sample_sheet,
        "synth-printwood": write_printwood_sheet,
    }[args.command]
    if args.command == "synth-printwood" and args.preset != "clean":
        _emit({"error": {"code": "bad_arguments", "message": "synth-printwood is clean only"}})
        return 2
    paths = write(out, dpi=args.dpi, degrade=Degrade.preset(args.preset), seed=args.seed)
    _emit(
        {
            "dpi": args.dpi,
            "plan": str(paths["plan"].relative_to(out)),
            "sheet": str(paths["sheet"].relative_to(out)),
            "parts": [str(p.relative_to(out)) for p in paths["parts"]],
            "truth": str(paths["truth"].relative_to(out)),
        }
    )
    return 0


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.version:
        _emit({"version": __version__})
        return 0
    if args.command in ("synth-rib", "synth-sheet", "synth-printwood"):
        return _synth_rib(args)
    if args.command == "trace":
        return _trace(args)
    if args.command == "compare":
        return _compare(args)
    parser.print_help(sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
