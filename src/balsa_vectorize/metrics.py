"""Compare a traced part with ground truth: contour error and notch check (DECISIONS.md)."""

import itertools
import math

import numpy as np
from scipy import spatial

from balsa_vectorize.part import holes, notch_geometry

SAMPLE_MM = 0.05  # sample spacing along an outline
MAX_PAIR_MM = 5.0  # a traced notch further than this from every truth notch is unpaired
_SPLIT_MM = 0.5
_NEAREST = 16


def _closed(poly):
    p = np.asarray(poly, dtype=float)
    return np.vstack([p, p[:1]])


def resample(poly, step=SAMPLE_MM):
    """Points every `step` mm (or closer) along a closed polyline, vertices included."""
    p = _closed(poly)
    out = []
    for a, b in itertools.pairwise(p):
        n = max(1, math.ceil(np.hypot(*(b - a)) / step))
        t = np.arange(n)[:, None] / n
        out.append(a + (b - a) * t)
    return np.vstack(out)


def distances_to(points, poly):
    """Distance from each point to the nearest point on a closed polyline. Segments are
    split to at most _SPLIT_MM and each point is checked exactly against the _NEAREST
    segments with the closest midpoints. That misses the true nearest segment only if more
    than _NEAREST shorter segments crowd closer; the error is then under _SPLIT_MM / 2."""
    p = _closed(poly)
    a, d = [], []
    for s0, s1 in itertools.pairwise(p):
        n = max(1, math.ceil(np.hypot(*(s1 - s0)) / _SPLIT_MM))
        t = np.arange(n)[:, None] / n
        a.append(s0 + (s1 - s0) * t)
        d.append(np.repeat(((s1 - s0) / n)[None, :], n, axis=0))
    a, d = np.vstack(a), np.vstack(d)
    tree = spatial.cKDTree(a + d / 2)
    k = min(_NEAREST, len(a))
    _, idx = tree.query(points, k=k)
    idx = idx.reshape(len(points), k)
    aa, dd = a[idx], d[idx]  # (n, k, 2)
    q = np.asarray(points)[:, None, :]
    t = np.clip(((q - aa) * dd).sum(axis=2) / np.maximum((dd * dd).sum(axis=2), 1e-300), 0, 1)
    return np.sqrt(((q - (aa + t[..., None] * dd)) ** 2).sum(axis=2)).min(axis=1)


def contour_error(traced, truth):
    """Symmetric distance between two closed polylines (mm): mean and max over samples."""
    d = np.concatenate(
        [distances_to(resample(traced), truth), distances_to(resample(truth), traced)]
    )
    return {"mean_mm": float(d.mean()), "max_mm": float(d.max())}


def _pair(traced, truth, max_pair_mm):
    """Greedy nearest pairing by `centre`: [(i, j, distance)], unpaired traced, unpaired truth."""
    candidates = sorted(
        (math.dist(t["centre"], g["centre"]), i, j)
        for i, t in enumerate(traced)
        for j, g in enumerate(truth)
    )
    used_t, used_g, pairs = set(), set(), []
    for dist, i, j in candidates:
        if dist > max_pair_mm or i in used_t or j in used_g:
            continue
        used_t.add(i)
        used_g.add(j)
        pairs.append((i, j, dist))
    pairs.sort(key=lambda p: p[1])
    extra = [t for i, t in enumerate(traced) if i not in used_t]
    missing = [g for j, g in enumerate(truth) if j not in used_g]
    return pairs, extra, missing


def compare_notches(traced_part, truth_part, plan, max_pair_mm=MAX_PAIR_MM):
    """Pair traced notches with truth notches by nearest mouth centre; report errors."""
    traced = notch_geometry(traced_part, plan)
    truth = notch_geometry(truth_part, plan)
    pairs, extra, missing = _pair(traced, truth, max_pair_mm)
    report = []
    for i, j, dist in pairs:
        t, g = traced[i], truth[j]
        cos = max(-1.0, min(1.0, sum(a * b for a, b in zip(t["inward"], g["inward"]))))
        report.append(
            {
                "truth": j,
                "traced": i,
                "centre_mm": dist,
                "width_error_mm": t["width_mm"] - g["width_mm"],
                "depth_error_mm": t["depth_mm"] - g["depth_mm"],
                "angle_error_deg": math.degrees(math.acos(cos)),
            }
        )
    return {"pairs": report, "missing": missing, "extra": extra}


def compare_holes(traced_part, truth_part, max_pair_mm=MAX_PAIR_MM):
    """Pair circular holes by nearest centre; report centre distance and diameter error."""
    traced, truth = holes(traced_part), holes(truth_part)
    pairs, extra, missing = _pair(traced, truth, max_pair_mm)
    report = [
        {
            "truth": j,
            "traced": i,
            "centre_mm": dist,
            "diameter_error_mm": traced[i]["diameter_mm"] - truth[j]["diameter_mm"],
        }
        for i, j, dist in pairs
    ]
    return {"pairs": report, "missing": missing, "extra": extra}
