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
    imp = sub.add_parser(
        "import-dxf", help="read a third-party DXF into reference part files (part-model.md)"
    )
    imp.add_argument("dxf", help="DXF file to read")
    imp.add_argument("--out", required=True, help="directory for the part files")
    imp.add_argument("--units", help="drawing units when the file has no $INSUNITS (in, mm, ...)")
    imp.add_argument("--tol-mm", type=float, default=0.05, help="gap closed when chaining (mm)")
    imp.add_argument("--prefix", default="p", help="part id prefix (default p)")
    imp.add_argument(
        "--bridge-mm", type=float, default=0.0, help="bridge holding tabs up to this long (mm)"
    )
    imp.add_argument(
        "--sheet-border",
        action="store_true",
        help="drop outermost rectangles that hold parts (parts-sheet edges)",
    )
    return parser


def _import_dxf(args):
    from pathlib import Path

    from balsa_vectorize.dxf_import import DxfImportError, import_dxf

    try:
        result = import_dxf(
            Path(args.dxf),
            units=args.units,
            tol_mm=args.tol_mm,
            prefix=args.prefix,
            sheet_border=args.sheet_border,
            bridge_mm=args.bridge_mm,
        )
    except DxfImportError as exc:
        _emit({"error": {"code": exc.code, "message": str(exc)}})
        return 1
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for part in result["parts"]:
        (out / f"{part['id']}.json").write_text(json.dumps(part, indent=2) + "\n")
    report = dict(result, parts=[p["id"] for p in result["parts"]])
    report["holes"] = sum(f["type"] == "hole" for p in result["parts"] for f in p["features"])
    report["labels"] = {p["id"]: p["label"] for p in result["parts"] if p["label"]}
    report["out"] = str(out)
    _emit(report)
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
    if args.command == "import-dxf":
        return _import_dxf(args)
    parser.print_help(sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
