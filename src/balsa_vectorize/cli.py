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
    sw = sub.add_parser("synth-wing", help="write a synthetic wing: parts and true assembly")
    sw.add_argument("--out", required=True, help="plan directory to write")
    asm = sub.add_parser("assemble", help="place parts and strips in 3D and check them")
    asm.add_argument("plan_dir", help="plan directory: plan.yaml, parts/, assembly.yaml")
    asm.add_argument("--interference-mm", type=float, default=0.1,
                     help="ignore overlaps thinner than this (default 0.1)")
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
        "--notch-boxes",
        action="store_true",
        help="with --fit: boxes drawn inside a part on a continuous outline (old kit plans' "
        "notches) are cut from it",
    )
    tr.add_argument(
        "--notch-shape",
        action="store_true",
        help="with --fit --plan: find notches from the traced outline's shape before fitting "
        "(small notches drawn with a heavy line on a coarse scan)",
    )
    tr.add_argument(
        "--cells",
        action="store_true",
        help="trace every paper cell on its own (parts sharing lines); all cells returned",
    )
    tr.add_argument(
        "--fill",
        action="store_true",
        help="parts are plain paper on a hatched background, with no outline line",
    )
    tr.add_argument(
        "--border",
        action="store_true",
        help="with cells: the image edge closes parts (printwood); flagged",
    )
    tr.add_argument(
        "--extend-mm",
        type=float,
        default=0.0,
        help="with --cells: line ends that stop short are drawn on, straight, up to this "
        "many mm: to a corner, another line or (with --border) the image edge; flagged",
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
    mc.add_argument(
        "--edge",
        default="center",
        choices=["center", "outer"],
        help="which edge of the rim the stated diameter is to",
    )
    mc.add_argument("--label", default="circle", help="reference label")
    cp = sub.add_parser("fit-coupon", help="strip with one spar notch per fit offset, as DXF")
    cp.add_argument("--out", required=True, help="plan directory to write")
    cp.add_argument("--spar-mm", type=float, default=3.175, help="spar size (default 3.175)")
    cp.add_argument(
        "--offsets", default="-0.2,-0.1,0,0.1,0.2", help="fit offsets, mm, comma separated"
    )
    cp.add_argument("--sheet-mm", type=float, default=1.5875, help="sheet thickness (info)")
    exp = sub.add_parser("export-dxf", help="write part files to a DXF for the laser (mm)")
    exp.add_argument("parts", nargs="+", help="part JSON files, laid out left to right")
    exp.add_argument("--plan", required=True, help="plan.yaml with materials and fit")
    exp.add_argument("--out", required=True, help="DXF file to write")
    exp.add_argument(
        "--entities",
        choices=["polyline", "lines"],
        default="polyline",
        help="one closed LWPOLYLINE per loop (default) or loose LINE and ARC entities",
    )
    exp.add_argument("--tol-mm", type=float, default=0.01, help="cubic chord tolerance (mm)")
    exp.add_argument("--gap-mm", type=float, default=5.0, help="space between parts (mm)")
    exp.add_argument(
        "--draft", action="store_true", help="allow parts the owner hasn't approved (test file)"
    )
    tv = sub.add_parser("trace-vector", help="parts drawn as vector paths in a page-mm box")
    tv.add_argument("pdf", help="PDF file")
    tv.add_argument("--page", type=int, default=1, help="page number, from 1")
    tv.add_argument("--box", required=True, help="x0,y0,x1,y1 in page mm")
    tv.add_argument("--scale", type=float, default=1.0, help="part mm per page mm (calibration)")
    tv.add_argument("--plan", help="plan.yaml: find notches and match materials")
    tv.add_argument("--tol", type=float, default=0.02, help="fit tolerance, mm (default 0.02)")
    tv.add_argument("--ink", choices=["grey", "blue", "red", "green"], default="grey",
                    help="keep only paths stroked in this colour (default grey: all)")
    tv.add_argument("--inner", choices=["holes", "flag"], default="holes",
                    help="loops inside a part: holes (default) or only flagged")
    tv.add_argument("--join-mm", type=float, default=0.05,
                    help="path ends closer than this join, page mm (default 0.05)")
    tv.add_argument("--faces", action="store_true",
                    help="split the drawing into faces where lines cross (lines across parts)")
    tv.add_argument("--merge", action="store_true",
                    help="with --faces: join strips to the largest face and slot arms to its holes")
    tv.add_argument("--notch-max-mm", type=float, default=0.0,
                    help="with --merge: boxes on the outline up to this size (part mm) are cut")
    mp = sub.add_parser("make-part", help="one traced outline to a part file (part-model.md)")
    mp.add_argument("trace", help="bv trace --fit output (JSON file)")
    mp.add_argument("--plan", required=True, help="plan.yaml holding the region")
    mp.add_argument("--region", required=True, help="region id: the part's id, label, qty")
    mp.add_argument("--out", required=True, help="directory for <region id>.json")
    mp.add_argument("--crop", help="bv crop output (JSON file) when the trace ran on a crop")
    mp.add_argument("--outline", type=int, help="outline index (default: the largest)")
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
    rp = sub.add_parser(
        "review-page", help="self-contained HTML page: each part over its plan (REVIEW-PAGE.md)"
    )
    rp.add_argument("plan", help="plan.yaml")
    rp.add_argument("--out", required=True, help="directory for <plan id>.html and index.html")
    rp.add_argument("--parts", help="part files directory (default: the plan's parts/)")
    rp.add_argument(
        "--reference",
        action="append",
        help="reference part directory, repeatable (default: each folder in the plan's reference/)",
    )
    an = sub.add_parser(
        "annotations", help="read a review page's exported marks and verdicts (REVIEW-PAGE.md)"
    )
    an.add_argument("file", help="the JSON file the review page exported")
    an.add_argument("--plan", required=True, help="plan.yaml the page was built from")
    an.add_argument("--parts", help="part files directory (default: the plan's parts/)")
    an.add_argument(
        "--apply",
        action="store_true",
        help="write verdicts into unchanged part files (approve sets status approved)",
    )
    return parser


def _trace_vector(args):
    from pathlib import Path

    import yaml

    from balsa_vectorize.vector_trace import VectorTraceError, trace_vector

    try:
        box = _floats(args.box, 4, "box")
    except ValueError as e:
        _emit({"error": {"code": "bad_arguments", "message": str(e)}})
        return 2
    plan = yaml.safe_load(Path(args.plan).read_text()) if args.plan else None
    try:
        _emit(trace_vector(args.pdf, args.page, box, scale=args.scale, plan=plan, tol=args.tol,
                           ink=args.ink, inner=args.inner, join_mm=args.join_mm,
                           faces=args.faces, merge=args.merge,
                           notch_max_mm=args.notch_max_mm))
    except VectorTraceError as e:
        _emit({"error": {"code": e.code, "message": e.message}})
        return 1
    return 0


def _make_part(args):
    from pathlib import Path

    import yaml

    from balsa_vectorize.make_part import MakePartError, make_part

    plan = yaml.safe_load(Path(args.plan).read_text())
    trace = json.loads(Path(args.trace).read_text())
    crop = json.loads(Path(args.crop).read_text()) if args.crop else None
    try:
        part = make_part(trace, plan, args.region, crop=crop, index=args.outline)
    except MakePartError as e:
        _emit({"error": {"code": e.code, "message": e.message}})
        return 1
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{part['id']}.json"
    path.write_text(json.dumps(part, indent=1) + "\n")
    _emit({"file": str(path), "features": len(part["features"]), "flags": part["flags"]})
    return 0


def _fit_coupon(args):
    from pathlib import Path

    import yaml

    from balsa_vectorize.coupon import fit_coupon
    from balsa_vectorize.dxf_export import export_dxf
    from balsa_vectorize.part import notch_width, notches

    offsets = [float(v) for v in args.offsets.split(",")]
    plan, part = fit_coupon(spar_mm=args.spar_mm, offsets=offsets, sheet_mm=args.sheet_mm)
    out = Path(args.out)
    (out / "parts").mkdir(parents=True, exist_ok=True)
    (out / "out").mkdir(exist_ok=True)
    (out / "plan.yaml").write_text(yaml.safe_dump(plan, sort_keys=False))
    (out / "parts" / "coupon.json").write_text(json.dumps(part, indent=2) + "\n")
    files = []
    for name, mode in (("coupon.dxf", "polyline"), ("coupon-lines.dxf", "lines")):
        export_dxf([part], plan, out / "out" / name, entities=mode)
        files.append(str(out / "out" / name))
    _emit(
        {
            "out": str(out),
            "files": files,
            "offsets_mm": offsets,
            "notch_widths_mm": [notch_width(n, plan) for n in notches(part)],
            "size_mm": [
                part["outline"]["segments"][0]["to"][0],
                part["outline"]["segments"][1]["to"][1],
            ],
        }
    )
    return 0


def _export_dxf(args):
    from pathlib import Path

    import yaml

    from balsa_vectorize.dxf_export import DxfExportError, export_dxf

    plan = yaml.safe_load(Path(args.plan).read_text())
    parts = [json.loads(Path(p).read_text()) for p in args.parts]
    try:
        report = export_dxf(
            parts,
            plan,
            Path(args.out),
            entities=args.entities,
            tol_mm=args.tol_mm,
            gap_mm=args.gap_mm,
            draft=args.draft,
        )
    except DxfExportError as exc:
        _emit({"error": {"code": exc.code, "message": str(exc)}})
        return 1
    _emit(report)
    return 0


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


def _annotations(args):
    from pathlib import Path

    from balsa_vectorize.annotations import AnnotationError, apply_verdicts, read

    try:
        report = read(args.file, args.plan, args.parts)
        if args.apply:
            parts = Path(args.parts) if args.parts else Path(args.plan).parent / "parts"
            report["applied"] = apply_verdicts(report, parts)
    except (AnnotationError, FileNotFoundError) as e:
        _emit({"error": {"code": "bad_annotations", "message": str(e)}})
        return 1
    _emit(report)
    return 0


def _review_page(args):
    from balsa_vectorize.review import ReviewError, build_page

    try:
        _emit(build_page(args.plan, args.out, args.parts, args.reference))
    except (ReviewError, FileNotFoundError) as e:
        _emit({"error": {"code": "review_failed", "message": str(e)}})
        return 1
    return 0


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

    from balsa_vectorize.trace import ink_image, trace_cells, trace_fill, trace_sheet

    image = Image.open(args.image)
    dpi = args.dpi or image.info.get("dpi", (None,))[0]
    if not dpi:
        _emit({"error": {"code": "no_dpi", "message": "image states no dpi; pass --dpi"}})
        return 2
    dpi = round(float(dpi), 2)  # PNG stores whole px per metre: 300 dpi reads 299.9994
    if args.extend_mm < 0 or (args.extend_mm and (args.fill or not (args.cells or args.border))):
        msg = "--extend-mm takes a length of 0 or more, and works only with --cells or --border"
        _emit({"error": {"code": "bad_extend", "message": msg}})
        return 2
    grey = ink_image(np.asarray(image.convert("RGB")), args.ink, args.thicken)
    if args.fill:
        outlines = trace_fill(grey, dpi=dpi)
    elif args.cells or args.border:
        outlines = trace_cells(grey, dpi=dpi, border=args.border, extend_mm=args.extend_mm)
    else:
        outlines = trace_sheet(grey, dpi=dpi, notch_boxes=args.notch_boxes)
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
            if o.get("notch_boxes_px"):
                from balsa_vectorize.notch import cut_boxes

                scale = abs(np.linalg.det(t[:, :2])) ** 0.5
                pts = cut_boxes(pts, [to_mm(b) for b in o["notch_boxes_px"]],
                                o["stroke_px"] * scale)
            shaped = None
            if args.notch_shape and plan is not None:
                from balsa_vectorize.notch import shape_notches

                pts, shaped = shape_notches(pts, plan)
            tol = drawing_tolerance(pts, untrusted) if args.tol == "auto" else args.tol
            if args.tol == "auto" and o.get("rounding_px"):
                # --fill rounds outside corners by rounding_px; don't fit those curves.
                scale = abs(np.linalg.det(t[:, :2])) ** 0.5
                tol = max(tol, 0.6 * o["rounding_px"] * scale)
            o["fit_tol_mm"] = tol
            stroke = o["stroke_px"] * abs(np.linalg.det(t[:, :2])) ** 0.5
            o["outline"] = fit_outline(pts, tol=tol, untrusted=untrusted, stroke_mm=stroke)
            o["flags"] = o["flags"] + gap_flags(pts, [to_mm(b) for b in o.get("bridges_px", [])])
            o["holes"] = []
            for h in o.get("holes_px", []):
                h_mm = to_mm(h)
                circle = fit_hole(h_mm)
                if circle["type"] != "hole":  # not a circle: keep its traced shape
                    circle = {"type": "hole", "outline": fit_outline(h_mm, tol=tol),
                              "purpose": None}
                o["holes"].append(circle)
            if shaped is not None:
                from balsa_vectorize.notch import notches_from_shape

                found = notches_from_shape(o["outline"], shaped, plan)
                o["outline"], o["notches"] = found["outline"], found["notches"]
                o["flags"] = o["flags"] + found["flags"]
            elif plan is not None:
                from balsa_vectorize.notch import detect_notches

                found = detect_notches(o["outline"], plan, signs=args.notch_signs)
                o["outline"], o["notches"] = found["outline"], found["notches"]
                o["flags"] = o["flags"] + found["flags"]
    out = {"dpi": dpi, "outlines": outlines}
    if args.fit:
        out["transform"] = t.tolist()
    _emit(out)
    return 0


def _synth_wing(args):
    from balsa_vectorize.synth_airframe import write_wing_plan

    _emit(write_wing_plan(args.out))
    return 0


def _assemble(args):
    from balsa_vectorize.assembly import check, load_plan_dir

    try:
        plan, parts, assembly = load_plan_dir(args.plan_dir)
    except (OSError, ValueError, KeyError) as e:
        _emit({"error": {"code": "bad_plan", "message": str(e)}})
        return 1
    report = check(plan, parts, assembly, interference_mm=args.interference_mm)
    report["bodies"] = [{k: v for k, v in b.items() if k not in ("solid", "frame")}
                        | {"volume_mm3": round(b["solid"].volume(), 4)}
                        for b in report["bodies"]]
    _emit(report)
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


def _measure_circle(args):
    from balsa_vectorize.measure import MeasureError, measure_circle

    try:
        _emit(
            measure_circle(
                args.sheet,
                _floats(args.box, 4, "box"),
                diameter_mm=args.diameter_mm,
                edge=args.edge,
                label=args.label,
            )
        )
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
        _emit(
            crop(
                args.sheet,
                box,
                scale,
                args.out,
                rotation_deg=args.rotation_deg,
                out_mm_per_px=args.out_mm_per_px,
            )
        )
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
    rotation = args.rotation_deg if args.rotation_deg is not None else data.get("rotation_deg", 0.0)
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


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.version:
        _emit({"version": __version__})
        return 0
    if args.command in ("synth-rib", "synth-sheet", "synth-printwood"):
        return _synth_rib(args)
    if args.command == "synth-wing":
        return _synth_wing(args)
    if args.command == "assemble":
        return _assemble(args)
    if args.command == "import-dxf":
        return _import_dxf(args)
    if args.command == "review-page":
        return _review_page(args)
    if args.command == "annotations":
        return _annotations(args)
    if args.command == "trace-vector":
        return _trace_vector(args)
    if args.command == "make-part":
        return _make_part(args)
    if args.command == "export-dxf":
        return _export_dxf(args)
    if args.command == "fit-coupon":
        return _fit_coupon(args)
    if args.command == "trace":
        return _trace(args)
    if args.command == "compare":
        return _compare(args)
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
