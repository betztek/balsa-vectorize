"""Trace v0: a sheet image to closed centreline outlines, one per part, in sheet px.

1. Ink = pixels darker than halfway between paper and ink grey; specks smaller than MIN_SPECK_MM2 dropped.
2. Broken lines are bridged: each skeleton endpoint is joined to the nearest skeleton
   pixel within BRIDGE_MM that is not on its own branch. A loose piece under DASH_MM is
   bridged from only if each of its ends has a long piece straight ahead (an outline
   fragment); otherwise it is a dash and stays loose. (Endpoint-to-endpoint failed: a
   hatch line meeting a break's end leaves no endpoint there. A morphological closing was
   rejected: wide enough to seal breaks, it also seals a 1/16" (1.6 mm) notch.)
3. Outside = background reachable from the sheet edge. Each other connected region is a
   part: its outline stroke, hatching, holes and all.
4. The stroke's centreline is the level set of distance-from-outside at half the stroke
   width. The width is the ink mass in a band along the outline over the band's length,
   from grey levels, so it isn't quantized to whole pixels.

5. Holes: a paper region inside a part that doesn't touch the outline stroke and is
   wider than MIN_HOLE_MM across. Its stroke's centreline is the level set of
   distance-from-the-hole at half the stroke width, refined like the outline.

Corners come out rounded by about half the stroke width; segment fitting restores them.
"""

import math

import numpy as np
from scipy import ndimage, spatial
from skimage import draw, filters, measure, morphology

BRIDGE_MM = 1.2  # longest gap bridged (assumed; old-print breaks are 0.8 mm before blur)
COS_AHEAD = np.cos(np.radians(35))  # a bridge continues the line within 35 degrees
DASH_MM = 3.0  # loose ink shorter than this may be a dash, or a dashed corner (assumed)
DASH_TURN_DEG = 20.0  # dashes of one line run the same way within this (assumed)
MIN_SPECK_MM2 = 0.05  # ink blobs smaller than this are noise
MIN_PART_MM2 = 20.0  # enclosed regions smaller than this are not parts (assumed)
PRONG_K = 1.3  # attached ink this many times one line's thickness is merged lines (assumed)
MIN_HOLE_MM = 2.0  # narrower paper regions are hatching gaps, not holes (assumed)
NOTCH_BOX_MIN_MM = 0.8  # notch boxes (--notch-boxes): a cell this long or longer (assumed)
NOTCH_BOX_MAX_MM = 15.0  # ... and no longer than this; larger cells are part body (assumed)
MM_PER_IN = 25.4
ZOOM = 4  # sub-pixel refinement of each part's outline
MAX_ZOOMED_PX = 40e6  # larger crops refine less (memory); at 600 dpi 1 px is 0.04 mm


def ink_mask(image, dpi):
    """(ink, threshold): ink pixels and the grey level that splits them from paper."""
    g = np.asarray(image, dtype=float)
    # Otsu only separates paper from ink; the threshold is their midpoint, where an
    # anti-aliased edge pixel is half covered. (Otsu's own threshold sat high on clean
    # sheets, counting 48%-covered pixels as ink and moving every edge ~0.5 px outward.)
    otsu = filters.threshold_otsu(g)
    # Ink level from the darkest tenth: blurred edges and thin hatching read lighter.
    paper, ink_level = np.median(g[g > otsu]), np.percentile(g[g <= otsu], 10)
    threshold = (paper + ink_level) / 2
    ink = g < threshold
    px_per_mm = dpi / MM_PER_IN
    ink = morphology.remove_small_objects(ink, max_size=max(1, round(MIN_SPECK_MM2 * px_per_mm**2)))
    return ink, threshold


_NEIGHBOURS = [(dr, dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if dr or dc]


def _endpoints(skeleton):
    neighbours = ndimage.convolve(skeleton.astype(np.uint8), np.ones((3, 3)), mode="constant")
    return np.argwhere(skeleton & (neighbours == 2))  # itself + one neighbour


def _own_branch(skeleton, start, steps):
    """Skeleton pixels within `steps` moves of `start` along the skeleton, each with its
    move count."""
    seen = {tuple(start): 0}
    frontier = [tuple(start)]
    rows, cols = skeleton.shape
    for step in range(1, steps + 1):
        nxt = []
        for r, c in frontier:
            for dr, dc in _NEIGHBOURS:
                q = (r + dr, c + dc)
                if 0 <= q[0] < rows and 0 <= q[1] < cols and skeleton[q] and q not in seen:
                    seen[q] = step
                    nxt.append(q)
        frontier = nxt
    return seen


def _line_fragments(plans, pieces, is_long):
    """Short pieces that belong to a line: {piece: bool}. A short piece qualifies when each
    of its ends faces, straight ahead, a long piece, or another short piece running the same
    way (within DASH_TURN_DEG, end to end); and every piece so chained qualifies too. A
    broken outline's fragment, or a dashed stretch of outline, chains to long pieces; a
    dashed box turns at its corners, so it doesn't."""
    ends = {}
    for end, _, ahead in plans:
        ends.setdefault(int(pieces[tuple(end)]), []).append((np.asarray(end, float), ahead))
    direction = {}
    for piece, es in ends.items():
        if len(es) == 2:
            d = es[1][0] - es[0][0]
            direction[piece] = d / max(np.hypot(*d), 1e-9)

    def same_way(a, b):
        return a in direction and b in direction and abs(direction[a] @ direction[b]) >= (
            np.cos(np.radians(DASH_TURN_DEG))
        )

    ok = {p: len(es) == 2 for p, es in ends.items() if not is_long[p]}
    changed = True
    while changed:  # drop pieces with an end facing nothing usable, until none is left
        changed = False
        for p in [q for q, good in ok.items() if good]:
            for _, ahead in ends[p]:
                if ahead and is_long[ahead]:
                    continue
                if ahead and ok.get(ahead) and same_way(p, ahead):
                    continue
                ok[p] = False
                changed = True
                break
    return ok


def bridge_gaps(ink, dpi):
    """Join each skeleton endpoint to the nearest skeleton pixel within BRIDGE_MM that is not
    on its own branch, with a line 3 px wide. Returns (ink, [(end, target)]) in (row, col)."""
    skeleton = morphology.skeletonize(ink)
    ends = _endpoints(skeleton)
    out = ink.copy()
    bridges = []
    if len(ends) == 0:
        return out, bridges
    pixels = np.argwhere(skeleton)
    tree = spatial.cKDTree(pixels)
    reach = BRIDGE_MM * dpi / MM_PER_IN
    # Dashes (a dashed notch sign, a centre line) stay loose: joined, they'd close shapes
    # the plan leaves open. A short piece is bridged from only when it is part of a line
    # between long pieces (_line_fragments): a broken outline's fragment, or a dashed
    # stretch of outline.
    pieces, _ = ndimage.label(skeleton, structure=np.ones((3, 3)))
    is_long = np.bincount(pieces.ravel()) >= DASH_MM * dpi / MM_PER_IN
    plans = []  # (end, target, piece straight ahead: its label, or 0)
    for end in ends:
        own = _own_branch(skeleton, end, int(2 * reach))
        near = [pixels[k] for k in tree.query_ball_point(end, reach) if tuple(pixels[k]) not in own]
        if not near:
            plans.append((end, None, False))
            continue
        # The line's direction at the end: from the branch pixels ~a stroke width back.
        back = [np.array(q) for q, n in own.items() if 3 <= n <= 6]
        target = min(near, key=lambda p: np.hypot(*(p - end)))
        piece_ahead = 0
        if back:
            heading = end - np.mean(back, axis=0)
            heading /= max(np.hypot(*heading), 1e-9)
            ahead = [
                p for p in near if np.dot(p - end, heading) >= COS_AHEAD * np.hypot(*(p - end))
            ]
            if ahead:
                target = min(ahead, key=lambda p: np.hypot(*(p - end)))
                piece_ahead = int(pieces[tuple(target)])
        plans.append((end, target, piece_ahead))
    fragment = _line_fragments(plans, pieces, is_long)
    for end, target, _ in plans:
        piece = pieces[tuple(end)]
        if target is None or not (is_long[piece] or fragment[piece]):
            continue
        bridges.append((end, target))
        rr, cc = draw.line(*end, *target)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                out[
                    np.clip(rr + dr, 0, ink.shape[0] - 1), np.clip(cc + dc, 0, ink.shape[1] - 1)
                ] = True
    return out, bridges


def outside_mask(ink):
    """Background reachable from the sheet edge."""
    return _from_edge(~ink)


def _from_edge(background):
    labels, _ = ndimage.label(background)
    edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    return np.isin(labels, edge[edge > 0])


def stroke_half_width(ink, region, dist_out):
    """Half the outline stroke's width, px, as the EDT of the ink measures it (pixel-centre
    distances, so biased by +0.5 px exactly like dist_out)."""
    stroke = ink & region
    d_ink = ndimage.distance_transform_edt(stroke)
    ridge = morphology.skeletonize(stroke)
    # Ridge pixels whose nearest non-ink is the outside belong to the outline stroke.
    on_outline = ridge & (np.abs(dist_out - d_ink) < 1.0)
    vals = d_ink[on_outline]
    return float(np.median(vals)) if len(vals) else 1.0


def stroke_width_grey(grey, region, dist_out, half):
    """Outline stroke width, px, from grey levels: ink mass in a band along the outline
    divided by the band's length. Not quantized to whole pixels like the binary EDT."""
    outside = ~region
    near_out = outside & (ndimage.distance_transform_edt(outside) <= 2)
    band_in = region & (dist_out <= 2 * half + 1.5)
    paper = np.median(grey[near_out]) if near_out.any() else grey.max()
    ink_level = np.percentile(grey[band_in], 2)
    if paper - ink_level < 1e-6:
        return None
    r = np.clip((paper - grey) / (paper - ink_level), 0, 1)
    mass = r[band_in | near_out].sum()
    contours = measure.find_contours(dist_out, half)
    if not contours:
        return None
    c = max(contours, key=len)
    length = np.hypot(*np.diff(c, axis=0).T).sum()
    return mass / length if length > 0 else None


def trim_attached(region, ink, dist_out, width):
    """The part without lines that touch its outline from outside (leaders, text).

    The part's inside is its paper past the outline stroke (ink isn't used: next to a
    leader the stroke's own distance from outside is raised). Pieces of region more than
    a stroke width (+1.5 px) from the inside are dropped when they reach well past it.
    Pieces whose ink is thicker than one line (PRONG_K) are kept: two lines merged where
    the part is thinner than its line. Returns (trimmed region, dropped pixels, number of
    such pieces kept)."""
    inside = region & ~ink & (dist_out > width + 1)
    # The inside grows from the widest paper across ink up to one stroke thick:
    # hatching and a hole's stroke are crossed; a letter's counter (the hole in O, B, 8)
    # sits behind the outline stroke and a letter stroke, so a label stays outside.
    labels, n = ndimage.label(inside)
    if n:
        ids = np.arange(1, n + 1)
        wide = np.asarray(ndimage.maximum(ndimage.distance_transform_edt(inside), labels, ids))
        keep = ids == ids[np.argmax(wide)]
        for _ in range(50):
            gap = ndimage.distance_transform_edt(~np.isin(labels, ids[keep]))
            near = np.asarray(ndimage.minimum(gap, labels, ids)) <= width + 1.5
            if (near & ~keep).sum() == 0:
                break
            keep |= near
        inside = np.isin(labels, ids[keep])
    if not inside.any():
        return region, np.zeros_like(region), 0
    d_in = ndimage.distance_transform_edt(~inside)
    beyond = region & (d_in > width + 1.5)
    # A convex corner's stroke reaches up to sqrt 2 x (width + 1) from the inside; only
    # pieces reaching further than that are attached lines.
    labels, _ = ndimage.label(beyond, structure=np.ones((3, 3)))
    attached = np.unique(labels[beyond & (d_in > 1.5 * (width + 1) + 1)])
    attached = attached[attached > 0]
    # A prong: where a part is thinner than its line (two prongs either side of a slot),
    # its two lines merge into solid ink thicker than one line. That ink is the part's
    # material; a leader or a letter is one line thick. Kept, and reported.
    d_ink = ndimage.distance_transform_edt(ink & region)
    ridge = morphology.skeletonize(beyond)
    one_line = width / 2 + 0.5  # the EDT's half width of one line (pixel-centre bias)
    # The thick end counts (a prong tapers to one line at its tip): the 90th percentile
    # of the piece's ridge, not its median.
    prongs = [k for k in attached
              if np.percentile(d_ink[ridge & (labels == k)] if (ridge & (labels == k)).any()
                               else [0.0], 90) >= PRONG_K * one_line]
    attached = np.setdiff1d(attached, prongs)
    trimmed = ndimage.binary_fill_holes(region & ~np.isin(labels, attached))
    return trimmed, region & ~trimmed, len(prongs)


def _refined_distance(grey, region, ink, bridged, threshold, dropped=None):
    """Distance from outside, in px, at ZOOM x resolution: the grey crop is upsampled
    bilinearly (pixel areas aligned) and split at the same threshold, so edges fall where
    pixels are half covered instead of on whole-pixel boundaries. Bridges are kept."""
    z = ZOOM
    g = ndimage.zoom(grey, z, order=1, grid_mode=True, mode="nearest")
    block = np.ones((z, z), dtype=bool)
    # Bridges grow a pixel so no sliver of paper slips past them at the finer scale, and
    # the 1x region's interior stays inside whatever the finer threshold says.
    bridges = ndimage.binary_dilation(bridged & ~ink) & region
    ink_z = (g < threshold) | np.kron(bridges, block)
    inside = ~_from_edge(~ink_z) & np.kron(ndimage.binary_dilation(region, iterations=2), block)
    inside |= np.kron(ndimage.binary_erosion(region, iterations=2), block)
    if dropped is not None:
        inside &= ~np.kron(dropped, block)
    return ndimage.distance_transform_edt(inside) / z


def _to_sheet(contour, r0, c0, z=ZOOM):
    """find_contours (row, col) at z x sub-pixel centres -> sheet px (corner origin),
    thinned to 0.05 px, open (no repeated first point)."""
    contour = measure.approximate_polygon(contour, tolerance=0.05 * z)
    uv = np.stack([(contour[:, 1] + 0.5) / z + c0 - 1, (contour[:, 0] + 0.5) / z + r0 - 1], axis=1)
    return uv[:-1] if np.allclose(uv[0], uv[-1]) else uv


def _zoom_for(shape):
    return max(1, min(ZOOM, int((MAX_ZOOMED_PX / (shape[0] * shape[1])) ** 0.5)))


def _loop_around(g, cell, bridges, threshold, width, beyond=None, z=ZOOM):
    """Centreline of the stroke around a paper cell, in crop (row, col) at ZOOM x: the
    level set of distance from the cell's paper (refined at z x) at half the stroke
    width. `g` is the crop's grey at z x; `beyond` marks crop pixels outside the image,
    where the loop runs along the image edge instead."""
    block = np.ones((z, z), dtype=bool)
    # The cell's paper at the finer scale, within a pixel or two of the 1x cell.
    white = (g >= threshold) & ~np.kron(bridges, block)
    white &= np.kron(ndimage.binary_dilation(cell, iterations=2), block)
    core = np.kron(ndimage.binary_erosion(cell, iterations=2), block)
    if beyond is not None:
        white &= ~np.kron(beyond, block)
    lab, _ = ndimage.label(white | core)
    keep = np.unique(lab[core])
    fine = np.isin(lab, keep[keep > 0])
    d = ndimage.distance_transform_edt(~fine) / z
    if beyond is not None:
        d[np.kron(beyond, block)] = 1e6
    contours = measure.find_contours(d, width / 2 + 0.5 / z)
    return max(contours, key=len) if contours else None


def _holes(grey, reg, ink, raw, dist_out, width, threshold, px_per_mm, r0, c0, boxes=False):
    """Centreline loops of the holes in one part's crop, sheet px. With boxes, also the
    loops of notch boxes: small paper cells standing on the outline stroke from inside,
    other than the part's body (the largest cell). Returns (holes, boxes)."""
    paper = reg & ~ink
    labels, n = ndimage.label(paper)
    sizes = ndimage.sum(paper, labels, range(1, n + 1)) if n else []
    body = int(np.argmax(sizes)) + 1 if n else 0
    g = None
    loops, box_loops = [], []
    for k in range(1, n + 1):
        hole = labels == k
        if dist_out[hole].min() <= width + 1.5:  # touches the outline stroke
            if not boxes or k == body:
                continue
            rows, cols = np.nonzero(hole)
            extent = max(rows.max() - rows.min(), cols.max() - cols.min()) + 1
            if not (NOTCH_BOX_MIN_MM * px_per_mm <= extent <= NOTCH_BOX_MAX_MM * px_per_mm):
                continue
            if g is None:
                g = ndimage.zoom(grey, ZOOM, order=1, grid_mode=True, mode="nearest")
                bridges = ndimage.binary_dilation(ink & ~raw) & reg
            loop = _loop_around(g, hole, bridges, threshold, width)
            if loop is not None:
                box_loops.append(_to_sheet(loop, r0, c0).tolist())
            continue
        if 2 * ndimage.distance_transform_edt(hole).max() < MIN_HOLE_MM * px_per_mm:
            continue
        if g is None:
            g = ndimage.zoom(grey, ZOOM, order=1, grid_mode=True, mode="nearest")
            bridges = ndimage.binary_dilation(ink & ~raw) & reg
        loop = _loop_around(g, hole, bridges, threshold, width)
        if loop is not None:
            loops.append(_to_sheet(loop, r0, c0).tolist())
    return loops, box_loops


INKS = ("grey", "blue", "red", "green")


def ink_image(rgb, ink="grey", thicken=1):
    """Grey image to trace from an RGB sheet: "grey" is luminance (ITU-R 601, as PIL's "L");
    a colour keeps only ink of that colour, as 255 minus how far its channel stands above
    the other two (black, white and other colours become paper). `thicken` (odd, px): a
    minimum filter of that size, for hairlines a renderer breaks into specks."""
    rgb = np.asarray(rgb)
    if ink == "grey":
        from PIL import Image

        grey = np.asarray(Image.fromarray(rgb.astype(np.uint8), "RGB").convert("L"))
    else:
        c = rgb.astype(int)
        k = {"red": 0, "green": 1, "blue": 2}[ink]
        others = np.max(np.delete(c, k, axis=2), axis=2)
        grey = (255 - np.clip(c[..., k] - others, 0, 255)).astype(np.uint8)
    if thicken > 1:
        grey = ndimage.minimum_filter(grey, size=thicken)
    return grey


def trace_sheet(image, dpi=300, notch_boxes=False):
    """Outlines of the parts on a sheet: [{"outline_px": [[u, v], ...], "stroke_px": w,
    "bridges_px": [[[u0, v0], [u1, v1]], ...], "holes_px": [[[u, v], ...], ...], "flags": [...]}], in sheet px.
    With notch_boxes, each part also gets "notch_boxes_px": boxes drawn inside it on its
    outline (an old kit plan's notches), for the caller to cut."""
    raw, threshold = ink_mask(image, dpi)
    ink, bridges = bridge_gaps(raw, dpi)
    outside = outside_mask(ink)
    labels, n = ndimage.label(~outside)
    px_per_mm = dpi / MM_PER_IN
    out = []
    for i in range(1, n + 1):
        region = labels == i
        if region.sum() < MIN_PART_MM2 * px_per_mm**2:
            continue
        rows, cols = np.nonzero(region)
        r0, r1 = max(rows.min() - 2, 0), rows.max() + 3
        c0, c1 = max(cols.min() - 2, 0), cols.max() + 3
        reg = np.pad(region[r0:r1, c0:c1], 1)
        dist_out = ndimage.distance_transform_edt(reg)
        half = stroke_half_width(np.pad(ink[r0:r1, c0:c1], 1), reg, dist_out)
        grey = np.pad(np.asarray(image, dtype=float)[r0:r1, c0:c1], 1, mode="edge")
        width = stroke_width_grey(grey, reg, dist_out, half)
        if width is None:
            width = 2 * (half - 0.5)
        reg, dropped, prongs = trim_attached(reg, np.pad(ink[r0:r1, c0:c1], 1), dist_out, width)
        dist_out = ndimage.distance_transform_edt(reg)
        crop = (slice(r0, r1), slice(c0, c1))
        fine = _refined_distance(
            np.pad(np.asarray(image, dtype=float)[crop], 1, mode="constant", constant_values=255),
            reg,
            np.pad(raw[crop], 1),
            np.pad(ink[crop], 1),
            threshold,
            dropped,
        )
        # EDT measures to sub-pixel centres: + half a sub-pixel.
        contours = measure.find_contours(fine, width / 2 + 0.5 / ZOOM)
        if not contours:  # an enclosed sliver thinner than half a stroke: not a part
            continue
        uv = _to_sheet(max(contours, key=len), r0, c0)
        holes, boxes = _holes(
            np.pad(np.asarray(image, dtype=float)[crop], 1, mode="constant", constant_values=255),
            reg,
            np.pad(ink[crop], 1),
            np.pad(raw[crop], 1),
            dist_out,
            width,
            threshold,
            px_per_mm,
            r0,
            c0,
            boxes=notch_boxes,
        )
        # Bridged breaks: where the outline is drawn by us, not by the plan. (row, col) of
        # pixel centres -> sheet px.
        mine = [
            [[float(c + 0.5), float(r + 0.5)] for r, c in pair]
            for pair in bridges
            if region[tuple((np.asarray(pair[0]) + np.asarray(pair[1])) // 2)]
        ]
        flags = []
        if prongs:
            flags.append(f"{prongs} prong(s) kept where two lines merge into ink thicker than "
                         "one line (a part thinner than its line, e.g. beside a slot); check "
                         "they are not a bold label or mark touching the outline")
        if rows.min() == 0 or cols.min() == 0 or rows.max() == labels.shape[0] - 1 or (
            cols.max() == labels.shape[1] - 1
        ):
            flags.append("part touches the image edge: its outline may be cut off; crop wider")
        out.append(
            {
                "outline_px": uv.tolist(),
                "stroke_px": float(width),
                "bridges_px": mine,
                "holes_px": holes,
                "flags": flags,
                **({"notch_boxes_px": boxes} if notch_boxes else {}),
            }
        )
    return out


EXTEND_LEAD_MM = 1.5  # a line end's direction: from its skeleton this far back (assumed)


def _line_ends(skel, lead_px):
    """[(end point (row, col), unit direction out of the line)] for skeleton ends whose
    branch runs at least lead_px without a junction (shorter ones are spurs at corners
    and blobs); the direction is the line fitted to the branch, up to 3 x lead_px of it,
    as far as it stays within 2 px of the line through its first lead_px."""
    rows, cols = skel.shape
    count = ndimage.convolve(skel.astype(int), np.ones((3, 3), int), mode="constant") - 1
    out = []
    for r, c in np.argwhere(skel & (count == 1)):
        path, prev, cur = [(r, c)], None, (r, c)
        while len(path) <= 3 * lead_px:
            nxt = [(cur[0] + i, cur[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1)
                   if (i or j) and 0 <= cur[0] + i < rows and 0 <= cur[1] + j < cols
                   and skel[cur[0] + i, cur[1] + j] and (cur[0] + i, cur[1] + j) != prev
                   and (cur[0] + i, cur[1] + j) not in path[-3:]]
            if len(nxt) != 1:
                break
            prev, cur = cur, nxt[0]
            path.append(cur)
        if len(path) <= lead_px:
            continue
        pts = np.array(path, float)
        # The line over the first lead, then over as much more of the branch as stays on
        # it (up to 3 leads): a corner further back would turn the direction.
        lead = pts[: int(lead_px) + 1]
        d = np.linalg.svd(lead - lead.mean(axis=0))[2][0]
        off = np.abs((pts - lead.mean(axis=0)) @ np.array([-d[1], d[0]]))
        n = len(pts) if (off <= 2.0).all() else max(len(lead), int(np.argmax(off > 2.0)))
        pts = pts[:n]
        d = np.linalg.svd(pts - pts.mean(axis=0))[2][0]
        if d @ (pts[0] - pts[-1]) < 0:
            d = -d
        out.append((pts[0], d))
    return out


def extend_ends(ink, reach_px, lead_px, edge=True):
    """Ink with line ends that stop short drawn on, at the line's width, along their
    direction: two ends whose continuations meet within reach_px (a corner left open, or
    a straight line broken) are drawn to their meeting point, and two near-parallel ends
    that point at each other within 20 deg (a curve meeting a line nearly end on) are
    joined end to end; else an end whose
    continuation meets other ink, or (with edge) the image edge, within reach_px is drawn
    to it. Returns (ink, mask of the drawn-on ink (not 1-2 px breaks closed),
    number of ends extended)."""
    rows, cols = ink.shape
    # Hairline breaks first (a scan dropout 1-2 px wide): pinholes beside one fork the
    # skeleton, so neither bridge_gaps nor the line ends below find an end there.
    closed = ndimage.binary_closing(ink, structure=np.ones((3, 3)), border_value=0)
    hair = closed & ~ink
    ink = ink | hair
    skel = morphology.skeletonize(ink)
    d_ink = ndimage.distance_transform_edt(ink)
    half = float(np.median(d_ink[skel])) if skel.any() else 1.0
    # A ragged scanned line skeletonizes into spurs all along it; smooth the ink first.
    size = 2 * max(1, round(0.7 * half)) + 1
    ends = _line_ends(morphology.skeletonize(ndimage.median_filter(ink, size=size)), lead_px)
    targets = {}
    pairs = []
    for a in range(len(ends)):
        for b in range(a + 1, len(ends)):
            (p, u), (q, v) = ends[a], ends[b]
            if np.hypot(*(q - p)) > 2 * reach_px:
                continue
            gap = q - p
            m = np.array([u, -v]).T
            parallel = abs(np.linalg.det(m)) < math.sin(math.radians(30))
            # A straight line broken: near parallel, facing, on one line.
            on_line = (parallel and u @ v < -0.95 and gap @ u > 0 and gap @ v < 0
                       and np.hypot(*gap) <= reach_px and abs(_cross2(u, gap)) <= half + 1)
            # Or, near parallel, each end points at the other, off line (a curve meeting a
            # straight line nearly end on). Either way joined end to end.
            if on_line or (parallel and _facing(p, u, q, v, reach_px)):
                pairs.append((float(np.hypot(*gap)), a, b, (p + q) / 2))
                continue
            if parallel:
                continue
            t1, t2 = np.linalg.solve(m, gap)
            if 0 < t1 <= reach_px and 0 < t2 <= reach_px:  # a corner left open
                pairs.append((max(t1, t2), a, b, p + u * t1))
    for _, a, b, x in sorted(pairs, key=lambda e: e[0]):
        if a not in targets and b not in targets:
            targets[a] = targets[b] = x
    rays = {}
    for k, (p, u) in enumerate(ends):
        if k in targets:
            continue
        for t in np.arange(half + 2.0, reach_px + 1.0, 0.5):
            x = p + u * t
            i, j = round(float(x[0])), round(float(x[1]))
            if not (0 <= i < rows and 0 <= j < cols):
                if edge:
                    rays[k] = (1, p + u * (t + 1.0))
                break
            if ink[i, j]:
                rays[k] = (0, x)
                break
    # An end that another end's extension runs past is already at its corner (that line
    # stopped short, this one didn't): drawing it on too would leave a spur. Rays that meet
    # ink go first, shortest first; rays to the image edge after them.
    rank = {k: (e, float(np.hypot(*(x - ends[k][0])))) for k, (e, x) in rays.items()}
    rays = {k: x for k, (_, x) in rays.items()}
    for k in sorted(rays, key=rank.get):
        p = ends[k][0]
        if all(_seg_dist(p, ends[j][0], x) > 2 * half + 2 for j, x in targets.items()):
            targets[k] = rays[k]
    added = np.zeros_like(ink)
    for k, x in targets.items():
        p = ends[k][0]
        steps = int(np.ceil(np.hypot(*(x - p)) * 2)) + 1
        for t in np.linspace(0.0, 1.0, steps):
            i, j = (p + (x - p) * t).round().astype(int)
            if 0 <= i < rows and 0 <= j < cols:
                added[i, j] = True
    added = ndimage.binary_dilation(added, structure=morphology.disk(max(1, round(half))))
    added &= ~ink  # the hairline closing is in ink already: bridged, like bridge_gaps
    return ink | added, added, len(targets)


FACING_COS = math.cos(math.radians(20))


def _facing(p, u, q, v, reach_px):
    """Ends p (pointing u) and q (pointing v) each point at the other within 20 deg, and
    are within reach_px. Callers use it only for near-parallel ends (their lines within
    30 deg); ends further turned meet at a corner."""
    gap = q - p
    dist = float(np.hypot(*gap))
    if dist == 0 or dist > reach_px:
        return False
    g = gap / dist
    return bool(u @ g >= FACING_COS and -(v @ g) >= FACING_COS)


def _seg_dist(p, a, b):
    """Distance from point p to segment a-b."""
    ab = b - a
    t = float(np.clip((p - a) @ ab / max(float(ab @ ab), 1e-12), 0.0, 1.0))
    return float(np.hypot(*(p - a - ab * t)))


def _cross2(a, b):
    return float(a[0] * b[1] - a[1] * b[0])


def trace_cells(image, dpi=300, border=False, extend_mm=0.0):
    """Parts as paper cells: each region of paper enclosed by ink is traced on its own,
    by the stroke around it. For sheets where parts share lines, or where the sheet's
    edge is a part's edge (printwood: with border=True, cells touching the image edge are
    closed along it and flagged). Every cell is returned, scrap between parts included,
    with `inside_of`: the cell that surrounds it across one stroke, if only one does (a
    hole's paper is inside its part's; a part's is inside the scrap's). Which cells are
    parts, holes or scrap is the caller's decision. With extend_mm, line ends that stop
    short (of a corner, another line or the image edge) are first drawn on (extend_ends:
    kit printwood leaves corners open); cells beside an extension are flagged.
    [{"cell", "outline_px", "stroke_px", "inside_of", "flags"}], sheet px."""
    grey = np.asarray(image, dtype=float)
    raw, threshold = ink_mask(grey, dpi)
    ink, _ = bridge_gaps(raw, dpi)
    px_per_mm = dpi / MM_PER_IN
    extended = np.zeros_like(ink)
    if extend_mm > 0:
        ink, extended, _ = extend_ends(ink, extend_mm * px_per_mm,
                                       max(3, round(EXTEND_LEAD_MM * px_per_mm)), edge=border)
    labels, n = ndimage.label(~ink)
    rows, cols = labels.shape
    edge = set(np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])))
    d_ink = ndimage.distance_transform_edt(ink)
    ridge = morphology.skeletonize(ink)
    half = float(np.median(d_ink[ridge])) if ridge.any() else 1.0
    m = int(np.ceil(4 * half)) + 4
    objects = ndimage.find_objects(labels)
    cells, widths = [], []
    for i in range(1, n + 1):
        sl = objects[i - 1]
        if sl is None or (labels[sl] == i).sum() < MIN_PART_MM2 * px_per_mm**2:
            continue
        touches = i in edge
        if touches and not border:
            continue
        r0, r1 = sl[0].start - m, sl[0].stop + m
        c0, c1 = sl[1].start - m, sl[1].stop + m
        win = (slice(max(r0, 0), min(r1, rows)), slice(max(c0, 0), min(c1, cols)))
        pad = ((max(-r0, 0), max(r1 - rows, 0)), (max(-c0, 0), max(c1 - cols, 0)))
        crop = {
            "grey": np.pad(grey[win], pad, mode="edge"),
            "cell": np.pad(labels[win] == i, pad),
            "labels": np.pad(labels[win], pad),
            "ink": np.pad(ink[win], pad),
            "bridged": np.pad(ink[win] & ~raw[win], pad),
            "extended": np.pad(extended[win], pad),
            "beyond": np.pad(np.zeros(labels[win].shape, bool), pad, constant_values=True),
        }
        cells.append((i, touches, r0, c0, crop))
        if not touches:  # stroke width from grey ink mass, on cells drawn all round
            near = ndimage.distance_transform_edt(~crop["cell"]) <= 2 * half + 1.5
            reg = ndimage.binary_fill_holes(crop["cell"] | (crop["ink"] & near))
            w = stroke_width_grey(crop["grey"], reg, ndimage.distance_transform_edt(reg), half)
            if w:
                widths.append(w)
    width = float(np.median(widths)) if widths else 2 * (half - 0.5)
    out = []
    for i, touches, r0, c0, crop in cells:
        z = _zoom_for(crop["grey"].shape)
        g_z = ndimage.zoom(crop["grey"].astype(np.float32), z, order=1, grid_mode=True, mode="nearest")
        loop = _loop_around(
            g_z,
            crop["cell"],
            ndimage.binary_dilation(crop["bridged"]),
            threshold,
            width,
            crop["beyond"] if touches else None,
            z,
        )
        del g_z
        if loop is None:
            continue
        # Paper just across the stroke around this cell: which cells border it.
        across = ndimage.binary_dilation(crop["cell"], iterations=int(np.ceil(width)) + 2)
        around = set(np.unique(crop["labels"][across & ~crop["ink"] & ~crop["cell"]])) - {0}
        flags = []
        if touches:
            flags.append(
                "closed by the sheet border: an edge runs along the image edge; its position "
                "comes from the scan's crop, not from the drawing"
            )
        if (across & crop["extended"]).any():
            flags.append(
                "line ends extended: drawn lines stop short of a corner, a line or the image "
                "edge; the extended stretch is straight on from the line's end, not drawn"
            )
        out.append(
            {
                "cell": int(i),
                # Crop (row, col) -> sheet px; _to_sheet expects a 1 px pad on the crop.
                "outline_px": _to_sheet(loop, r0 + 1, c0 + 1, z).tolist(),
                "stroke_px": width,
                "around": around,
                "touches": touches,
                "flags": flags,
            }
        )
    loops = {o["cell"]: np.asarray(o["outline_px"]) for o in out}
    for o in out:
        around = o.pop("around")
        o["inside_of"] = None
        if not o.pop("touches") and len(around) == 1:
            (j,) = around
            if j in loops and measure.points_in_poly(loops[o["cell"]][:1], loops[j])[0]:
                o["inside_of"] = int(j)
    return out


FILL_FLAG = ("traced as a light region on a hatched background (--fill): the edge is where "
             "paper meets hatch, not a drawn line's centre")


def trace_fill(image, dpi=300, gap_mm=None):
    """Parts printed as plain paper on a hatched or tinted background, with no outline line
    (old plans' rib templates): the light regions not touching the image edge. The hatch is
    closed into solid background by a morphological closing of the dark pixels (a disk as
    wide as the hatch's gaps, measured in the image's edge band unless gap_mm is given), which rounds the part's outside corners by gap_mm / 2 at most; the edge is
    then found sub-pixel at half the paper level (skimage find_contours on a 1 px blur).
    Same output form as trace_sheet; stroke_px is 0."""
    from skimage import measure, morphology

    g = np.asarray(image, dtype=float) / 255.0
    dark = g < 0.5
    if gap_mm is None:
        # The hatch's own gaps, measured where only background is: the image's edge band.
        # Half a gap is the light pixels' distance to the nearest dark one.
        dist = ndimage.distance_transform_edt(~dark)
        band = np.zeros_like(dark)
        k = max(3, round(1.5 * dpi / MM_PER_IN))
        band[:k], band[-k:], band[:, :k], band[:, -k:] = True, True, True, True
        light_band = dist[band & ~dark]
        half = float(np.percentile(light_band, 95)) if light_band.size else 1.0
        r = max(1, int(np.ceil(half)) + 1)
    else:
        r = max(1, round(gap_mm * dpi / MM_PER_IN / 2))
    solid = ndimage.binary_closing(dark, structure=morphology.disk(r), border_value=1)
    s = ndimage.gaussian_filter(np.where(solid, 0.0, g), 1.0)
    paper = float(np.percentile(s, 99))
    background = 0.0
    level = (paper + background) / 2
    light = s > level
    labels, n = ndimage.label(light)
    edge = set(np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])))
    px_per_mm = dpi / MM_PER_IN
    out = []
    for i in range(1, n + 1):
        if i in edge:
            continue
        region = labels == i
        if region.sum() < MIN_PART_MM2 * px_per_mm**2:
            continue
        rows, cols = np.nonzero(region)
        r0, r1 = max(rows.min() - 3, 0), min(rows.max() + 4, s.shape[0])
        c0, c1 = max(cols.min() - 3, 0), min(cols.max() + 4, s.shape[1])
        win = np.where(ndimage.binary_dilation(region[r0:r1, c0:c1], iterations=2),
                       s[r0:r1, c0:c1], min(background, level - 0.01))
        contours = measure.find_contours(np.pad(win, 1, constant_values=background), level)
        # find_contours gives (row, col) at pixel centres; sheet px have centres at +0.5.
        loops = [np.column_stack([c[:, 1] - 1 + c0 + 0.5, c[:, 0] - 1 + r0 + 0.5])
                 for c in contours if len(c) > 8 and np.allclose(c[0], c[-1])]
        if not loops:
            continue

        def area(p):
            x, y = p[:, 0], p[:, 1]
            return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))

        loops.sort(key=area, reverse=True)
        outer, inner = loops[0], loops[1:]
        holes = [h[:-1].tolist() for h in inner if area(h) >= 0.5 * px_per_mm**2]
        out.append(
            {
                "outline_px": outer[:-1].tolist(),
                "stroke_px": 0.0,
                "rounding_px": float(r),
                "bridges_px": [],
                "holes_px": holes,
                "flags": [FILL_FLAG],
            }
        )
    return out
