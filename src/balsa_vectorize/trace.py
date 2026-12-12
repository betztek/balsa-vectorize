"""Trace v0: a sheet image to closed centreline outlines, one per part, in sheet px.

1. Ink = pixels darker than Otsu's threshold; specks smaller than MIN_SPECK_MM2 dropped.
2. Broken lines are bridged: each skeleton endpoint is joined to the nearest skeleton
   pixel within BRIDGE_MM that is not on its own branch. (Endpoint-to-endpoint failed: a
   hatch line meeting a break's end leaves no endpoint there. A morphological closing was
   rejected: wide enough to seal breaks, it also seals a 1/16" (1.6 mm) notch.)
3. Outside = background reachable from the sheet edge. Each other connected region is a
   part: its outline stroke, hatching, holes and all.
4. The stroke's centreline is the level set of distance-from-outside at half the stroke
   width, measured on the outline stroke itself.

Corners come out rounded by about half the stroke width; segment fitting restores them.
"""

import numpy as np
from scipy import ndimage, spatial
from skimage import draw, filters, measure, morphology

BRIDGE_MM = 1.2  # longest gap bridged (assumed; old-print breaks are 0.8 mm before blur)
COS_AHEAD = np.cos(np.radians(35))  # a bridge continues the line within 35 degrees
MIN_SPECK_MM2 = 0.05  # ink blobs smaller than this are noise
MIN_PART_MM2 = 20.0  # enclosed regions smaller than this are not parts (assumed)
MM_PER_IN = 25.4


def ink_mask(image, dpi):
    g = np.asarray(image, dtype=float)
    ink = g < filters.threshold_otsu(g)
    px_per_mm = dpi / MM_PER_IN
    return morphology.remove_small_objects(
        ink, max_size=max(1, round(MIN_SPECK_MM2 * px_per_mm**2))
    )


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


def bridge_gaps(ink, dpi):
    """Join each skeleton endpoint to the nearest skeleton pixel within BRIDGE_MM that is not
    on its own branch, with a line 3 px wide."""
    skeleton = morphology.skeletonize(ink)
    ends = _endpoints(skeleton)
    out = ink.copy()
    if len(ends) == 0:
        return out
    pixels = np.argwhere(skeleton)
    tree = spatial.cKDTree(pixels)
    reach = BRIDGE_MM * dpi / MM_PER_IN
    for end in ends:
        own = _own_branch(skeleton, end, int(2 * reach))
        near = [pixels[k] for k in tree.query_ball_point(end, reach) if tuple(pixels[k]) not in own]
        if not near:
            continue
        # The line's direction at the end: from the branch pixels ~a stroke width back.
        back = [np.array(q) for q, n in own.items() if 3 <= n <= 6]
        target = min(near, key=lambda p: np.hypot(*(p - end)))
        if back:
            heading = end - np.mean(back, axis=0)
            heading /= max(np.hypot(*heading), 1e-9)
            ahead = [
                p for p in near if np.dot(p - end, heading) >= COS_AHEAD * np.hypot(*(p - end))
            ]
            if ahead:
                target = min(ahead, key=lambda p: np.hypot(*(p - end)))
        rr, cc = draw.line(*end, *target)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                out[
                    np.clip(rr + dr, 0, ink.shape[0] - 1), np.clip(cc + dc, 0, ink.shape[1] - 1)
                ] = True
    return out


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


def trace_sheet(image, dpi=300):
    """Outlines of the parts on a sheet: [{"outline_px": [[u, v], ...], "stroke_px": w}]."""
    ink = ink_mask(image, dpi)
    ink = bridge_gaps(ink, dpi)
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
        contours = measure.find_contours(dist_out, half)
        contour = max(contours, key=len)
        # find_contours: (row, col) at pixel centres; sheet px put centres at +0.5.
        uv = np.stack([contour[:, 1] + c0 - 1 + 0.5, contour[:, 0] + r0 - 1 + 0.5], axis=1)
        if np.allclose(uv[0], uv[-1]):
            uv = uv[:-1]
        out.append({"outline_px": uv.tolist(), "stroke_px": 2 * (half - 0.5)})
    return out
