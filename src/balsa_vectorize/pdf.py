"""PDF intake: page inventory, native-resolution image extraction, vector paths.

Sheet coordinates (part-model.md → Sheet pixels, Vector sheets): page mm, origin at the
page's top-left corner, x right, y down. Image pixels: origin at the image's top-left
corner, x right, y down.
"""

import itertools
import math
from pathlib import Path

import pymupdf

MM_PER_PT = 25.4 / 72.0


class IntakeError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _open(path):
    path = Path(path)
    if not path.is_file():
        raise IntakeError("not_found", f"no such file: {path}")
    try:
        return pymupdf.open(path)
    except Exception as e:  # MuPDF raises its own types for unreadable files
        raise IntakeError("unreadable", f"{path}: {e}") from e


def _page(doc, page):
    if not 1 <= page <= doc.page_count:
        raise IntakeError("bad_page", f"page {page} not in 1..{doc.page_count}")
    return doc[page - 1]


def _mm(v):
    return v * MM_PER_PT


def _pt_mm(p):
    return [_mm(p.x), _mm(p.y)]


def _px_to_page_mm(info):
    """2x3 affine from image px to page mm.

    MuPDF's `transform` maps the image's unit square to the page, in points with y down,
    the image's first row at unit y = 0. So px (u, v) -> unit (u / W, v / H) -> page.
    """
    a, b, c, d, e, f = info["transform"]
    w, h = info["width"], info["height"]
    return [
        [_mm(a) / w, _mm(c) / h, _mm(e)],
        [_mm(b) / w, _mm(d) / h, _mm(f)],
    ]


def _image_entry(doc, info):
    a, b, c, d, _, _ = info["transform"]
    w, h = info["width"], info["height"]
    x_len_in = math.hypot(a, b) / 72.0  # length on the page of the image's x edge
    y_len_in = math.hypot(c, d) / 72.0
    extracted = doc.extract_image(info["xref"]) if info["xref"] else {}
    x0, y0, x1, y1 = info["bbox"]
    return {
        "xref": info["xref"],
        "width_px": w,
        "height_px": h,
        "dpi": [w / x_len_in, h / y_len_in],
        "bbox_mm": [_mm(x0), _mm(y0), _mm(x1), _mm(y1)],
        "axis_aligned": (abs(b) < 1e-6 and abs(c) < 1e-6) or (abs(a) < 1e-6 and abs(d) < 1e-6),
        "format": extracted.get("ext"),
        "colorspace": extracted.get("colorspace"),
        "bpc": extracted.get("bpc"),
        "has_mask": bool(extracted.get("smask")),
    }


_SEGMENT_KIND = {"l": "line", "c": "cubic", "re": "line", "qu": "line"}
_SEGMENTS_PER_ITEM = {"l": 1, "c": 1, "re": 4, "qu": 4}


def inventory(path):
    """Per page: size, kind (scan | vector | mixed | empty), images, vector path counts."""
    doc = _open(path)
    pages = []
    for page in doc:
        images = [_image_entry(doc, i) for i in page.get_image_info(xrefs=True)]
        drawings = page.get_drawings()
        segments = {}
        for d in drawings:
            for item in d["items"]:
                kind = _SEGMENT_KIND.get(item[0], item[0])
                segments[kind] = segments.get(kind, 0) + _SEGMENTS_PER_ITEM.get(item[0], 1)
        if images and drawings:
            kind = "mixed"
        elif images:
            kind = "scan"
        elif drawings:
            kind = "vector"
        else:
            kind = "empty"
        pages.append(
            {
                "page": page.number + 1,
                "size_mm": [_mm(page.rect.width), _mm(page.rect.height)],
                "rotation": page.rotation,
                "kind": kind,
                "images": images,
                "vector": {"paths": len(drawings), "segments": segments},
                "words": len(page.get_text("words")),
            }
        )
    return {"file": str(path), "page_count": doc.page_count, "pages": pages}


def extract_image(path, page, out_dir, index=None):
    """Write one embedded image at its native resolution, without re-rendering the page.

    JPEG (and other passthrough formats) keep their original bytes; lossless images are
    written as PNG with the same pixels. `index` picks an image on the page (0-based);
    default is the one with the most pixels.
    """
    doc = _open(path)
    pg = _page(doc, page)
    infos = [i for i in pg.get_image_info(xrefs=True) if i["xref"]]
    if not infos:
        raise IntakeError("no_image", f"page {page} has no embedded image")
    if index is None:
        info = max(infos, key=lambda i: i["width"] * i["height"])
    elif 0 <= index < len(infos):
        info = infos[index]
    else:
        raise IntakeError("bad_image", f"image {index} not in 0..{len(infos) - 1}")

    entry = _image_entry(doc, info)
    raw = doc.extract_image(info["xref"])
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{Path(path).stem}-p{page}-x{info['xref']}"
    if raw["ext"] == "png":
        # MuPDF decoded the stream and re-wrote it as PNG: same pixels. Re-save via Pillow
        # only to stamp the dpi, which PNG readers use.
        import io

        from PIL import Image

        img = Image.open(io.BytesIO(raw["image"]))
        out = out_dir / f"{stem}.png"
        img.save(out, dpi=tuple(entry["dpi"]))
    else:
        out = out_dir / f"{stem}.{raw['ext']}"
        out.write_bytes(raw["image"])
    return {
        "file": str(out),
        "format": raw["ext"],
        "width_px": info["width"],
        "height_px": info["height"],
        "dpi": entry["dpi"],
        "axis_aligned": entry["axis_aligned"],
        "px_to_page_mm": _px_to_page_mm(info),
        "page": page,
        "page_size_mm": [_mm(pg.rect.width), _mm(pg.rect.height)],
        "has_mask": entry["has_mask"],
    }


def _close(a, b, tol=1e-6):
    return abs(a[0] - b[0]) < tol and abs(a[1] - b[1]) < tol


def _subpaths(drawing):
    """Split one MuPDF drawing into continuous subpaths of line/cubic segments."""
    subs = []
    cur = None

    def start(p):
        nonlocal cur
        cur = {"start": p, "segments": [], "closed": False}
        subs.append(cur)

    for item in drawing["items"]:
        op = item[0]
        if op in ("re", "qu"):
            if op == "re":
                r = item[1]
                corners = [r.tl, r.tr, r.br, r.bl]
            else:
                q = item[1]
                corners = [q.ul, q.ur, q.lr, q.ll]
            pts = [_pt_mm(p) for p in corners]
            start(pts[0])
            cur["segments"] = [{"type": "line", "to": p} for p in pts[1:] + pts[:1]]
            cur["closed"] = True
            cur = None
            continue
        p0 = _pt_mm(item[1])
        if cur is None or not _close(cur["segments"][-1]["to"] if cur["segments"]
                                     else cur["start"], p0):
            start(p0)
        if op == "l":
            cur["segments"].append({"type": "line", "to": _pt_mm(item[2])})
        elif op == "c":
            cur["segments"].append(
                {"type": "cubic", "c1": _pt_mm(item[2]), "c2": _pt_mm(item[3]),
                 "to": _pt_mm(item[4])}
            )
        else:
            raise IntakeError("unknown_path_item", f"path item {op!r}")
    for s in subs:
        if s["segments"] and _close(s["segments"][-1]["to"], s["start"]):
            s["closed"] = True
    if drawing.get("closePath") and subs:
        last = subs[-1]
        if not last["closed"]:
            last["segments"].append({"type": "line", "to": last["start"]})
            last["closed"] = True
    return subs


def _rgb(c):
    return None if c is None else [float(v) for v in c]


def _line_hits_box(p, q, box):
    """Liang-Barsky: does segment p-q meet the box?"""
    x0, y0, x1, y1 = box
    t0, t1 = 0.0, 1.0
    dx, dy = q[0] - p[0], q[1] - p[1]
    for d, lo, hi in ((dx, x0 - p[0], x1 - p[0]), (dy, y0 - p[1], y1 - p[1])):
        if d == 0:
            if lo > 0 or hi < 0:
                return False
            continue
        a, b = lo / d, hi / d
        if a > b:
            a, b = b, a
        t0, t1 = max(t0, a), min(t1, b)
        if t0 > t1:
            return False
    return True


def _touches(sub, box):
    """True if the subpath passes through the box. Cubics are flattened to 64 chords."""
    from balsa_vectorize.geometry import cubic_point

    prev = sub["start"]
    for seg in sub["segments"]:
        if seg["type"] == "cubic":
            pts = [cubic_point(prev, seg["c1"], seg["c2"], seg["to"], k / 64)
                   for k in range(65)]
        else:
            pts = [prev, seg["to"]]
        if any(_line_hits_box(a, b, box) for a, b in itertools.pairwise(pts)):
            return True
        prev = seg["to"]
    return False


def vector_paths(path, page, box_mm=None):
    """Every drawn path on a page as subpaths in page mm, with stroke, fill and width.

    With `box_mm` [x0, y0, x1, y1], only subpaths that pass through the box (vector crop).
    """
    doc = _open(path)
    pg = _page(doc, page)
    paths = []
    for d in pg.get_drawings():
        style = {
            "stroke": _rgb(d.get("color")),
            "fill": _rgb(d.get("fill")),
            "width_mm": _mm(d["width"]) if d.get("width") is not None else None,
        }
        for s in _subpaths(d):
            if box_mm is None or _touches(s, box_mm):
                paths.append({**style, **s})
    return {
        "file": str(path),
        "page": page,
        "size_mm": [_mm(pg.rect.width), _mm(pg.rect.height)],
        "box_mm": box_mm,
        "paths": paths,
    }
