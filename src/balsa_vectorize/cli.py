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
        code = "unknown_command" if "invalid choice" in message else "bad_arguments"
        _emit({"error": {"code": code, "message": message}})
        sys.exit(2)


def _emit(obj):
    print(json.dumps(obj))


def build_parser():
    parser = _JsonArgumentParser(prog="bv", description=__doc__)
    parser.add_argument("--version", action="store_true", help="print version as JSON")
    sub = parser.add_subparsers(dest="command")
    synth = sub.add_parser("synth-rib", help="write synthetic rib R1: plan.yaml, sheet PNG, part")
    synth.add_argument("--out", required=True, help="plan directory to write")
    synth.add_argument("--dpi", type=int, default=300, help="sheet resolution (default 300)")
    inv = sub.add_parser("pdf-inventory", help="per page: size, scan/vector/mixed, images, dpi")
    inv.add_argument("pdf")
    ext = sub.add_parser("pdf-extract", help="write a page's embedded image at native resolution")
    ext.add_argument("pdf")
    ext.add_argument("--page", type=int, required=True, help="page number, from 1")
    ext.add_argument("--out", required=True, help="directory to write the image to")
    ext.add_argument("--image", type=int, help="image index on the page (default: largest)")
    paths = sub.add_parser("pdf-paths", help="a page's vector paths in page mm")
    paths.add_argument("pdf")
    paths.add_argument("--page", type=int, required=True, help="page number, from 1")
    paths.add_argument("--box", help="x0,y0,x1,y1 in page mm: only paths through it")
    cal = sub.add_parser("calibrate", help="fit per-axis mm per px from reference dimensions")
    cal.add_argument("references", help='JSON file: {"references": [...], "rotation_deg"?}')
    cal.add_argument("--rotation-deg", type=float, help="sheet skew; overrides the file")
    cr = sub.add_parser("crop", help="crop a sheet region to square pixels in paper mm")
    cr.add_argument("sheet", help="sheet image (PNG/JPEG), e.g. from pdf-extract")
    cr.add_argument("--box", required=True, help="u0,v0,u1,v1 in sheet px")
    cr.add_argument("--mm-per-px", required=True, help="sx,sy from calibrate")
    cr.add_argument("--rotation-deg", type=float, default=0.0, help="sheet skew")
    cr.add_argument("--out-mm-per-px", type=float, help="output resolution (default: finer axis)")
    cr.add_argument("--out", required=True, help="crop PNG to write")
    ml = sub.add_parser("measure-line", help="endpoints, angle and skew of a drawn straight line")
    ml.add_argument("sheet", help="sheet image (PNG/JPEG)")
    ml.add_argument("--box", required=True, help="u0,v0,u1,v1 in sheet px round the line")
    mc = sub.add_parser("measure-circle", help="centre and semi-axes of a drawn circle's rim")
    mc.add_argument("sheet", help="sheet image (PNG/JPEG)")
    mc.add_argument("--box", required=True, help="u0,v0,u1,v1 in sheet px round the circle")
    mc.add_argument("--diameter-mm", type=float, help="stated diameter: adds 2 references")
    mc.add_argument("--edge", default="center", choices=["center", "outer"],
                    help="which edge of the rim the stated diameter is to")
    mc.add_argument("--label", default="circle", help="reference label")
    return parser


def _measure_circle(args):
    from balsa_vectorize.measure import MeasureError, measure_circle

    try:
        _emit(measure_circle(args.sheet, _floats(args.box, 4, "box"),
                             diameter_mm=args.diameter_mm, edge=args.edge, label=args.label))
    except ValueError as e:
        _emit({"error": {"code": "bad_arguments", "message": str(e)}})
        return 2
    except MeasureError as e:
        _emit({"error": {"code": e.code, "message": e.message}})
        return 1
    return 0


def _measure_line(args):
    from balsa_vectorize.measure import MeasureError, measure_line

    try:
        _emit(measure_line(args.sheet, _floats(args.box, 4, "box")))
    except ValueError as e:
        _emit({"error": {"code": "bad_arguments", "message": str(e)}})
        return 2
    except MeasureError as e:
        _emit({"error": {"code": e.code, "message": e.message}})
        return 1
    return 0


def _floats(text, n, name):
    try:
        vals = [float(x) for x in text.split(",")]
    except ValueError:
        vals = []
    if len(vals) != n:
        raise ValueError(f"--{name} needs {n} comma-separated numbers, got {text!r}")
    return vals


def _crop(args):
    from balsa_vectorize.crop import CropError, crop

    try:
        box = _floats(args.box, 4, "box")
        scale = _floats(args.mm_per_px, 2, "mm-per-px")
        _emit(crop(args.sheet, box, scale, args.out, rotation_deg=args.rotation_deg,
                   out_mm_per_px=args.out_mm_per_px))
    except ValueError as e:
        _emit({"error": {"code": "bad_arguments", "message": str(e)}})
        return 2
    except CropError as e:
        _emit({"error": {"code": e.code, "message": e.message}})
        return 1
    return 0


def _calibrate(args):
    from pathlib import Path

    from balsa_vectorize.calibrate import CalibrationError, fit

    path = Path(args.references)
    if not path.is_file():
        _emit({"error": {"code": "not_found", "message": f"no such file: {path}"}})
        return 1
    data = json.loads(path.read_text())
    rotation = args.rotation_deg if args.rotation_deg is not None else data.get(
        "rotation_deg", 0.0)
    try:
        _emit(fit(data["references"], rotation_deg=rotation))
    except CalibrationError as e:
        _emit({"error": {"code": e.code, "message": e.message}})
        return 1
    return 0


def _pdf(args):
    from balsa_vectorize import pdf

    try:
        if args.command == "pdf-inventory":
            _emit(pdf.inventory(args.pdf))
        elif args.command == "pdf-extract":
            _emit(pdf.extract_image(args.pdf, args.page, args.out, index=args.image))
        else:
            box = _floats(args.box, 4, "box") if args.box else None
            _emit(pdf.vector_paths(args.pdf, args.page, box_mm=box))
    except ValueError as e:
        _emit({"error": {"code": "bad_arguments", "message": str(e)}})
        return 2
    except pdf.IntakeError as e:
        _emit({"error": {"code": e.code, "message": e.message}})
        return 1
    return 0


def _synth_rib(args):
    from pathlib import Path

    from balsa_vectorize.synth import write_rib_plan

    out = Path(args.out)
    paths = write_rib_plan(out, dpi=args.dpi)
    _emit(
        {
            "dpi": args.dpi,
            "plan": str(paths["plan"].relative_to(out)),
            "sheet": str(paths["sheet"].relative_to(out)),
            "parts": [str(p.relative_to(out)) for p in paths["parts"]],
        }
    )
    return 0


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.version:
        _emit({"version": __version__})
        return 0
    if args.command == "synth-rib":
        return _synth_rib(args)
    if args.command == "measure-circle":
        return _measure_circle(args)
    if args.command == "measure-line":
        return _measure_line(args)
    if args.command == "crop":
        return _crop(args)
    if args.command == "calibrate":
        return _calibrate(args)
    if args.command in ("pdf-inventory", "pdf-extract", "pdf-paths"):
        return _pdf(args)
    parser.print_help(sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
