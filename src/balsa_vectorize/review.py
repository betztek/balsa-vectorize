"""Review page: each part drawn over the plan it was traced from (docs/REVIEW-PAGE.md).

A plan's page is one self-contained HTML file: per part a crop of the sheet (native pixels,
downsampled only above the density cap), the outline as it will be cut, its holes and
notches, the reference part from the plan's DXF where one matches, and a deviation per
outline sample. The page's script only draws what is computed here.
"""

import base64
import html
import io
import json
import math
from importlib import resources
from pathlib import Path

import numpy as np
import yaml
from PIL import Image
from scipy import ndimage

from balsa_vectorize import __version__
from balsa_vectorize.annotations import build_hash, part_hash
from balsa_vectorize.geometry import flatten
from balsa_vectorize.metrics import contour_error, distances_to, register, resample
from balsa_vectorize.part import hole_polylines, notch_geometry, notches, outline_polyline

DENSITY_CAP = 20.0  # image px per part mm, about 508 dpi (assumed, REVIEW-PAGE.md C)
MAX_PART_PX = 4_000_000  # pixels per part image (assumed): big formers stay a few MB
MARGIN_MM = 5.0  # around the outline's bounding box
SAMPLE_MM = 0.25  # outline sample spacing on the page
SHEET_DENSITY = 8.0  # whole-sheet image, px per part mm (assumed): context behind each part
SHEET_MAX_PX = 12_000_000  # pixels per sheet image (assumed): phones decode it
OVERVIEW_SAMPLE_MM = 1.0
JPEG_QUALITY = 80
SHEET_JPEG_QUALITY = 75
PAGE_MAX_PX = 4_000_000  # pixels per context-only PDF page (no parts on it; assumed)
WEAK_MM = 0.5  # a best reference match with a larger mean is no match (assumed)
TIE_RATIO = 0.2  # a different runner-up this close to the best makes the match ambiguous
CANDIDATES = 4  # references registered per part, picked by area and perimeter
REVIEW_TRIM = 0.05  # the overlay's fit leaves out the worst 5% of points (assumed): one
# local difference (RF4 W2's laser nose, 1.2 mm short) must not slide the whole outline
SCREEN_MM = 0.5  # sample spacing when screening candidates (metrics.register)
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}


class ReviewError(Exception):
    pass


# --- Sheets ---------------------------------------------------------------------------


class _RasterSheet:
    """A scan: sheet units are its pixels."""

    def __init__(self, image):
        self.image = image if image.mode in ("L", "RGB") else image.convert(
            "RGB" if image.mode in ("RGBA", "P", "CMYK") else "L")

    @property
    def size_units(self):
        return self.image.size

    def render(self, box, px_per_unit):
        """Crop box [u0, v0, u1, v1] (sheet px) at px_per_unit <= 1. Returns the image and
        the 2x3 map from sheet units to its pixels."""
        w, h = self.image.size
        u0, v0 = max(0, math.floor(box[0])), max(0, math.floor(box[1]))
        u1, v1 = min(w, math.ceil(box[2])), min(h, math.ceil(box[3]))
        img = self.image.crop((u0, v0, u1, v1))
        sx = sy = 1.0
        if px_per_unit < 1.0:
            nw = max(1, round((u1 - u0) * px_per_unit))
            nh = max(1, round((v1 - v0) * px_per_unit))
            img = img.resize((nw, nh), Image.Resampling.BOX)
            sx, sy = nw / (u1 - u0), nh / (v1 - v0)
        return img, np.array([[sx, 0.0, -u0 * sx], [0.0, sy, -v0 * sy]])


class _VectorSheet:
    """A vector PDF page: sheet units are page mm (part-model.md, Vector sheets)."""

    def __init__(self, path, page):
        import pymupdf

        self.doc = pymupdf.open(path)
        self.page = self.doc[page - 1]
        r = self.page.rect
        self.size_units = (r.width * 25.4 / 72, r.height * 25.4 / 72)

    def render(self, box, px_per_unit):
        import pymupdf

        w, h = self.size_units
        u0, v0 = max(0.0, box[0]), max(0.0, box[1])
        u1, v1 = min(w, box[2]), min(h, box[3])
        pt = 72 / 25.4
        zoom = px_per_unit / pt
        pix = self.page.get_pixmap(
            matrix=pymupdf.Matrix(zoom, zoom),
            clip=pymupdf.Rect(u0 * pt, v0 * pt, u1 * pt, v1 * pt),
            alpha=False,
        )
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        sx, sy = pix.width / (u1 - u0), pix.height / (v1 - v0)
        return img, np.array([[sx, 0.0, -u0 * sx], [0.0, sy, -v0 * sy]])


def _pdf_image(path, page, xref):
    import pymupdf

    doc = pymupdf.open(path)
    xrefs = [i[0] for i in doc[page - 1].get_images(full=True)]
    if xref is None:
        raise ReviewError(f"{path} page {page}: sheet names no image (its xref)")
    if xref not in xrefs:
        raise ReviewError(f"{path} page {page}: no image with xref {xref} (has {xrefs})")
    return Image.open(io.BytesIO(doc.extract_image(xref)["image"]))


def _open_sheet(plan_dir, sheet):
    path = plan_dir / sheet["file"]
    if path.suffix.lower() in _IMAGE_SUFFIXES:
        return _RasterSheet(Image.open(path))
    if path.suffix.lower() == ".pdf":
        page = sheet.get("page", 1)
        if sheet.get("kind", "scan") == "vector":
            return _VectorSheet(path, page)
        return _RasterSheet(_pdf_image(path, page, sheet.get("image")))
    raise ReviewError(f"sheet {sheet['id']}: can't read {path.name}")


# --- Geometry ---------------------------------------------------------------------------


def _affine(m, pts):
    m = np.asarray(m, dtype=float)
    return np.asarray(pts, dtype=float) @ m[:, :2].T + m[:, 2]


def _invert(m):
    m = np.asarray(m, dtype=float)
    a = np.linalg.inv(m[:, :2])
    return np.column_stack([a, -a @ m[:, 2]])


def _compose(outer, inner):
    """outer after inner, both 2x3."""
    o, i = np.asarray(outer, dtype=float), np.asarray(inner, dtype=float)
    return np.column_stack([o[:, :2] @ i[:, :2], o[:, :2] @ i[:, 2] + o[:, 2]])


def _area_perimeter(poly):
    p = np.asarray(poly, dtype=float)
    q = np.roll(p, -1, axis=0)
    area = 0.5 * abs(float((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum()))
    return area, float(np.hypot(*(q - p).T).sum())


def _notch_shapes(part, plan):
    out = []
    for feat, g in zip(notches(part), notch_geometry(part, plan), strict=True):
        m, n = np.asarray(g["centre"]), np.asarray(g["inward"])
        t = np.array([n[1], -n[0]])
        w, d = g["width_mm"] / 2, g["depth_mm"]
        if g["shape"] == "v":
            poly = [m - w * t, m + d * n, m + w * t]
        else:
            poly = [m - w * t, m - w * t + d * n, m + w * t + d * n, m + w * t]
        mated = feat["mates"] is not None
        label = feat["mates"] if mated else f"{g['width_mm']:.2f} mm, no material"
        out.append({"poly": poly, "mated": mated, "label": label})
    return out


# --- References --------------------------------------------------------------------------


def _load_references(dirs, plan):
    refs = []
    for d in dirs:
        d = Path(d)
        for f in sorted(d.glob("*.json")):
            if f.name.endswith(".report.json"):
                continue
            part = json.loads(f.read_text())
            if "outline" not in part:
                continue
            try:
                poly = np.asarray(outline_polyline(part, plan))
            except (KeyError, ValueError):
                o = part["outline"]
                poly = np.asarray(flatten(o["start"], o["segments"]))
            area, perim = _area_perimeter(poly)
            refs.append({"id": part["id"], "label": part.get("label"), "set": d.name,
                         "poly": poly, "area": area, "perimeter": perim})
    return refs


def _same_shape(a, b):
    if a["label"] and a["label"] == b["label"]:
        return True
    return (abs(a["area"] - b["area"]) <= 1e-3 * a["area"]
            and abs(a["perimeter"] - b["perimeter"]) <= 1e-3 * a["perimeter"])


def _match_reference(poly, refs):
    """Best reference for a traced outline (part mm): candidates by area and perimeter,
    then registered (rotation, shift, mirror, no scale). Returns the match with its
    placement in part mm, or None when there are no references."""
    if not refs:
        return None
    area, perim = _area_perimeter(poly)

    def gap(r):
        return abs(math.log(r["area"] / area)) + abs(math.log(r["perimeter"] / perim))

    scored = []
    for r in sorted(refs, key=gap)[:CANDIDATES]:  # screened coarsely, the best refined
        reg = register(poly, r["poly"], sample_mm=SCREEN_MM)
        err = contour_error(reg["points"], r["poly"])
        scored.append((err["mean_mm"], err["max_mm"], r, reg))
    scored.sort(key=lambda s: s[0])
    best = scored[0][2]
    reg = register(poly, best["poly"], trim=REVIEW_TRIM)
    err = contour_error(reg["points"], best["poly"])
    mean, mx = err["mean_mm"], err["max_mm"]
    out = {"id": best["id"], "label": best["label"], "set": best["set"],
           "mean_mm": round(mean, 4), "max_mm": round(mx, 4), "mirror": bool(reg["mirror"])}
    runner = next((s for s in scored[1:] if not _same_shape(s[2], best)), None)
    if runner:
        out["runner_up"] = {"id": runner[2]["id"], "label": runner[2]["label"],
                            "mean_mm": round(runner[0], 4)}
    ambiguous = runner is not None and runner[0] <= mean * (1 + TIE_RATIO) + 0.005
    out["confident"] = bool(mean <= WEAK_MM and not ambiguous)
    if out["confident"]:
        out["poly_part_mm"] = _affine(_invert(reg["matrix"]), best["poly"])
    elif ambiguous:
        out["why"] = f"runner-up {runner[2]['id']} within {TIE_RATIO:.0%} of the best"
    else:
        out["why"] = f"best mean {mean:.2f} mm is over {WEAK_MM} mm"
    return out


# --- Views ------------------------------------------------------------------------------


VECTOR_INK_STEP = 20  # on a vector render, ink is this much darker than the paper (assumed)


def _off_ink(image, pts_px, mm_per_px, vector=False):
    """Distance from each point to the nearest ink, mm (0 on the drawn line), to within a
    pixel. Ink: pixels darker than Otsu's threshold of the crop; on a vector render, any
    pixel VECTOR_INK_STEP darker than the paper (its hairlines render faint, antialiased,
    lighter than Otsu's threshold when dark labels share the crop). The distance is taken
    to the ink pixel's edge (its centre less half a pixel)."""
    from skimage.filters import threshold_otsu

    gray = np.asarray(image.convert("L"), dtype=float)
    if vector:
        ink = gray < float(np.percentile(gray, 99)) - VECTOR_INK_STEP
    else:
        ink = gray < threshold_otsu(gray)
    dist = ndimage.distance_transform_edt(~ink)
    p = np.asarray(pts_px, dtype=float)
    d = ndimage.map_coordinates(dist, [p[:, 1] - 0.5, p[:, 0] - 0.5], order=1, mode="nearest")
    return np.maximum(d - 0.5, 0.0) * mm_per_px


def _part_view(part, plan, sheet, refs):
    t = np.asarray(part["provenance"]["transform"], dtype=float)  # sheet units -> part mm
    to_sheet = _invert(t)
    mm_per_unit = math.sqrt(abs(np.linalg.det(t[:, :2])))
    poly = np.asarray(outline_polyline(part, plan))
    samples = resample(poly, SAMPLE_MM)
    corners = _affine(to_sheet, [[x, y] for x in (poly[:, 0].min(), poly[:, 0].max())
                                 for y in (poly[:, 1].min(), poly[:, 1].max())])
    margin = MARGIN_MM / mm_per_unit
    box = [*(corners.min(axis=0) - margin), *(corners.max(axis=0) + margin)]
    density = 1.0 / mm_per_unit  # sheet units per part mm
    side_units = (box[2] - box[0], box[3] - box[1])
    px_per_unit = min(DENSITY_CAP / density,
                      math.sqrt(MAX_PART_PX / (side_units[0] * side_units[1])))
    if isinstance(sheet, _RasterSheet):
        px_per_unit = min(1.0, px_per_unit)
    image, to_img = sheet.render(box, px_per_unit)
    part_to_img = _compose(to_img, to_sheet)
    mm_per_px = 1.0 / math.sqrt(abs(np.linalg.det(part_to_img[:, :2])))

    def px(pts):
        return _affine(part_to_img, pts)

    outline_px = px(samples)
    review_flags = []
    match = _match_reference(poly, refs)
    if match and match["confident"]:
        placed = match.pop("poly_part_mm")
        dev = distances_to(samples, placed)
        match["outline_px"] = px(placed).tolist()
        source = "reference"
    else:
        dev = _off_ink(image, outline_px, mm_per_px, vector=isinstance(sheet, _VectorSheet))
        source = "off-ink"
        if match:
            review_flags.append(f"no confident reference: {match['why']}")
    return {
        "id": part["id"],
        "label": part.get("label"),
        "status": part.get("status"),
        "qty": part.get("qty"),
        "material": part.get("material"),
        "flags": list(part.get("flags", [])),
        "review_flags": review_flags,
        "sheet": part["provenance"]["sheet"],
        "image": image,
        "mm_per_image_px": mm_per_px,
        "outline_px": outline_px.tolist(),
        "holes_px": [px(resample(h, SAMPLE_MM)).tolist() for h in hole_polylines(part)],
        "notches": [dict(n, poly=px(n["poly"]).tolist()) for n in _notch_shapes(part, plan)],
        "axes_px": px([[0, 0], [10, 0], [0, 10]]).tolist(),
        "deviation": {"source": source, "mm": [float(d) for d in dev]},
        "reference": match,
        "sheet_px": _affine(to_sheet, resample(poly, OVERVIEW_SAMPLE_MM)).tolist(),
        "sheet_holes": [_affine(to_sheet, resample(h, OVERVIEW_SAMPLE_MM)).tolist()
                        for h in hole_polylines(part)],
        "sheet_to_image": to_img,
        "mm_per_unit": mm_per_unit,
        # For marks made on the page (annotations): its image px to part mm, to sheet units.
        "image_to_part": _invert(part_to_img),
        "image_to_sheet": _invert(to_img),
    }


def _default_reference_dirs(plan_dir):
    root = plan_dir / "reference"
    if not root.is_dir():
        return []
    return sorted(d for d in root.iterdir() if d.is_dir())


def plan_views(plan_path, parts_dir=None, reference_dirs=None):
    """One view per part file of the plan, sorted by id."""
    return _views(plan_path, parts_dir, reference_dirs)[0]


def _views(plan_path, parts_dir=None, reference_dirs=None):
    """Views, the opened sheets by id, and the plan. Sheets are opened once each."""
    plan_path = Path(plan_path)
    plan_dir = plan_path.parent
    plan = yaml.safe_load(plan_path.read_text())
    parts_dir = Path(parts_dir) if parts_dir else plan_dir / "parts"
    if reference_dirs is None:
        reference_dirs = _default_reference_dirs(plan_dir)
    refs = _load_references(reference_dirs, plan)
    sheets = {s["id"]: s for s in plan.get("sheets", [])}
    opened = {}
    views = []
    for f in sorted(parts_dir.glob("*.json")):
        part = json.loads(f.read_text())
        sid = part.get("provenance", {}).get("sheet")
        if sid not in sheets or "transform" not in part["provenance"]:
            continue
        if sid not in opened:
            opened[sid] = _open_sheet(plan_dir, sheets[sid])
        view = _part_view(part, plan, opened[sid], refs)
        view["hash"] = part_hash(f)
        views.append(view)
    views.sort(key=lambda v: v["id"])
    return views, opened, plan


# --- Page -------------------------------------------------------------------------------


def _jpeg_uri(image, quality=JPEG_QUALITY):
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=quality, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _matrix(m, nd=8):
    return [[round(float(x), nd) for x in row] for row in np.asarray(m).tolist()]


def _round(pts, nd=2):
    return [[round(x, nd), round(y, nd)] for x, y in pts]


def _sheet_image(sheet, views):
    """The whole sheet at SHEET_DENSITY (never above the scan's own pixels, at most
    SHEET_MAX_PX), with each part's outline on it, and each part's map from this image to
    its crop (part id -> 2x3)."""
    w, h = sheet.size_units
    mm_per_unit = float(np.mean([v["mm_per_unit"] for v in views]))
    px_per_unit = min(SHEET_DENSITY * mm_per_unit, math.sqrt(SHEET_MAX_PX / (w * h)))
    if isinstance(sheet, _RasterSheet):
        px_per_unit = min(1.0, px_per_unit)
    image, to_img = sheet.render([0, 0, w, h], px_per_unit)
    from_img = _invert(to_img)
    data = {
        "to_sheet": _matrix(from_img),
        "image": _jpeg_uri(image, SHEET_JPEG_QUALITY),
        "width": image.width,
        "height": image.height,
        "px_per_mm": round(px_per_unit / mm_per_unit, 4),
        "parts": [{"id": v["id"], "pts": _round(_affine(to_img, v["sheet_px"]), 1),
                   "holes": [_round(_affine(to_img, h), 1) for h in v["sheet_holes"]]}
                  for v in views],
    }
    return data, {v["id"]: _compose(v["sheet_to_image"], from_img) for v in views}


def _other_pages(plan_dir, plan):
    """Every page of the plan's PDFs under source/ that no sheet names, for context
    (owner, 2026-12-14: show all the plan's pages), each at most PAGE_MAX_PX pixels."""
    import pymupdf

    used = {((plan_dir / s["file"]).resolve(), s.get("page", 1)) for s in plan.get("sheets", [])}
    out = []
    for pdf in sorted((plan_dir / "source").glob("*.pdf")) if (plan_dir / "source").is_dir() else []:
        doc = pymupdf.open(pdf)
        for i, page in enumerate(doc, start=1):
            if (pdf.resolve(), i) in used:
                continue
            w_mm, h_mm = page.rect.width * 25.4 / 72, page.rect.height * 25.4 / 72
            px_per_mm = min(SHEET_DENSITY, math.sqrt(PAGE_MAX_PX / (w_mm * h_mm)))
            pix = page.get_pixmap(matrix=pymupdf.Matrix(px_per_mm * 25.4 / 72,
                                                        px_per_mm * 25.4 / 72), alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            out.append({"id": f"{pdf.stem}-p{i}", "title": f"{pdf.name} page {i}",
                        "image": _jpeg_uri(img, SHEET_JPEG_QUALITY), "width": img.width,
                        "height": img.height, "px_per_mm": round(px_per_mm, 4), "parts": []})
    return out


def _page_part(v, context):
    dev = v["deviation"]["mm"]
    ref = v["reference"]
    if ref and "outline_px" in ref:
        ref = dict(ref, outline_px=_round(ref["outline_px"]))
    return {
        "id": v["id"],
        "label": v["label"],
        "status": v["status"],
        "qty": v["qty"],
        "material": v["material"],
        "sheet": v["sheet"],
        "flags": v["flags"],
        "review_flags": v["review_flags"],
        "image": _jpeg_uri(v["image"]),
        "width": v["image"].width,
        "height": v["image"].height,
        "mm_per_px": round(v["mm_per_image_px"], 6),
        "outline": _round(v["outline_px"]),
        "dev": [round(d, 3) for d in dev],
        "dev_source": v["deviation"]["source"],
        "dev_mean": round(float(np.mean(dev)), 4),
        "dev_max": round(float(np.max(dev)), 4),
        "holes": [_round(h) for h in v["holes_px"]],
        "notches": [dict(n, poly=_round(n["poly"])) for n in v["notches"]],
        "axes": _round(v["axes_px"]),
        "reference": ref,
        "context": {"matrix": _matrix(context)},
        "hash": v["hash"],
        "to_part": _matrix(v["image_to_part"]),
        "to_sheet": _matrix(v["image_to_sheet"]),
    }


def _template():
    return resources.files("balsa_vectorize").joinpath("review_page.html").read_text()


def _write_index(out_dir):
    pages = []
    for f in sorted(out_dir.glob("*.html")):
        if f.name == "index.html":
            continue
        head = f.read_text(errors="replace")[:4000]
        start, end = head.find("<title>"), head.find("</title>")
        title = head[start + 7 : end] if 0 <= start < end else f.stem
        pages.append(f'<li><a href="{html.escape(f.name)}">{title}</a></li>')
    (out_dir / "index.html").write_text(
        "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>Plan review pages</title><style>body{font:16px system-ui,sans-serif;"
        "margin:16px}li{margin:10px 0}</style></head><body><h1>Plan review pages</h1><ul>"
        + "".join(pages) + "</ul></body></html>\n"
    )


def build_page(plan_path, out_dir, parts_dir=None, reference_dirs=None):
    """Write <out_dir>/<plan id>.html and refresh <out_dir>/index.html. Returns a report."""
    views, sheets, plan = _views(plan_path, parts_dir, reference_dirs)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sheet_data, context = [], {}
    for sid in sorted({v["sheet"] for v in views}):
        d, maps = _sheet_image(sheets[sid], [v for v in views if v["sheet"] == sid])
        spec = next((s for s in plan.get("sheets", []) if s["id"] == sid), {})
        name = Path(spec.get("file", "")).name
        title = f"Sheet {sid} · {name}" + (
            f" page {spec.get('page', 1)}" if name.lower().endswith(".pdf") else "")
        sheet_data.append(dict(d, id=sid, title=title))
        context.update(maps)
    data = {
        "plan": {"id": plan["id"], "title": plan.get("title", plan["id"])},
        "tool": {"name": "bv review-page", "version": __version__},
        "build": {"hash": build_hash(plan_path, {v["id"]: v["hash"] for v in views})},
        "tolerance_mm": 0.2,
        "sheets": sheet_data + _other_pages(Path(plan_path).parent, plan),
        "parts": [_page_part(v, context[v["id"]]) for v in views],
    }
    title = html.escape(f"Review: {data['plan']['title']}")
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    page = out_dir / f"{plan['id']}.html"
    page.write_text(_template().replace("__TITLE__", title).replace("__DATA__", payload))
    _write_index(out_dir)
    return {
        "page": str(page),
        "index": str(out_dir / "index.html"),
        "bytes": page.stat().st_size,
        "parts": [
            {
                "id": p["id"],
                "label": p["label"],
                "deviation": p["dev_source"],
                "mean_mm": p["dev_mean"],
                "max_mm": p["dev_max"],
                "reference": (
                    {k: p["reference"][k] for k in ("id", "set", "confident", "mean_mm")}
                    if p["reference"] else None
                ),
            }
            for p in data["parts"]
        ],
    }
