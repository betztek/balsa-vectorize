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
    """Pair circular holes by nearest centre; report centre distance and diameter error.
    Shaped holes (an `outline`, from imported parts) are not paired yet, only counted
    under `shaped` when there are any."""

    def circles(part):
        return [h for h in holes(part) if "outline" not in h]

    traced, truth = circles(traced_part), circles(truth_part)
    pairs, extra, missing = _pair(traced, truth, max_pair_mm)
    shaped = {
        "traced": len(holes(traced_part)) - len(traced),
        "truth": len(holes(truth_part)) - len(truth),
    }
    report = [
        {
            "truth": j,
            "traced": i,
            "centre_mm": dist,
            "diameter_error_mm": traced[i]["diameter_mm"] - truth[j]["diameter_mm"],
        }
        for i, j, dist in pairs
    ]
    out = {"pairs": report, "missing": missing, "extra": extra}
    if any(shaped.values()):
        out["shaped"] = shaped
    return out


def _similarity(a, b, scale, w=None):
    """Least-squares rotation (no reflection), shift and optional scale taking a onto b
    (Umeyama), each point weighted by w (default 1)."""
    w = np.ones(len(a)) if w is None else w
    ca, cb = (w[:, None] * a).sum(0) / w.sum(), (w[:, None] * b).sum(0) / w.sum()
    u, s, vt = np.linalg.svd((w[:, None] * (a - ca)).T @ (b - cb))
    d = np.diag([1.0, np.sign(np.linalg.det(u @ vt))])
    rot = (u @ d @ vt).T
    k = float((s * np.diag(d)).sum() / (w[:, None] * (a - ca) ** 2).sum()) if scale else 1.0
    return k, rot, cb - k * rot @ ca


def register(points, reference, scale=False, iterations=80, allow_mirror=True,
             sample_mm=SAMPLE_MM, trim=0.0):
    """Align a traced outline in an unknown pose to a reference outline (both closed
    polylines, mm) by iterative closest points (to the reference's segments) from 24 start angles, mirrored and not.
    With scale, a uniform scale is fitted after the rigid fit converges (it is unstable
    from a cold start). Returns {"points", "matrix" (2x3, points -> reference frame),
    "mirror", "scale"}. allow_mirror=False keeps the handedness (e.g. to measure a
    part's asymmetry against its own mirror image). sample_mm: reference sample spacing
    (the traced outline is sampled 4 times coarser); larger is faster and coarser.
    trim: the final fit leaves out this share of the points farthest from the reference
    (each step), so one local difference (a nose cut shorter) doesn't slide the whole
    outline; it then runs 4 times the iterations (sliding along an edge converges slowly)."""
    src = resample(np.asarray(points, dtype=float), 4 * sample_mm)
    ref = resample(np.asarray(reference, dtype=float), sample_mm)
    tree = spatial.cKDTree(ref)
    nxt, prv = np.roll(ref, -1, axis=0), np.roll(ref, 1, axis=0)

    def foot(q):
        """Closest points on the reference polyline: the nearest vertex's two segments."""
        _, i = tree.query(q)
        best_pt, best_d = ref[i], np.full(len(q), np.inf)
        for a, b in ((prv[i], ref[i]), (ref[i], nxt[i])):
            ab = b - a
            t = np.clip(((q - a) * ab).sum(1) / np.maximum((ab * ab).sum(1), 1e-12), 0, 1)
            f = a + t[:, None] * ab
            d = np.hypot(*(q - f).T)
            closer = d < best_d
            best_pt = np.where(closer[:, None], f, best_pt)
            best_d = np.minimum(d, best_d)
        return best_pt, best_d

    def icp(p, k_on, n, cut=0.0):
        m = np.eye(2)
        t = np.zeros(2)
        for _ in range(n):
            f, d = foot(p @ m.T + t)
            w = (d <= np.quantile(d, 1.0 - cut)).astype(float) if cut else None
            k, rot, shift = _similarity(p, f, k_on, w)
            m, t = k * rot, shift
        return m, t, foot(p @ m.T + t)[1].mean()

    best = None
    for mirror in (False, True) if allow_mirror else (False,):
        flip = np.diag([-1.0, 1.0]) if mirror else np.eye(2)
        p0 = src @ flip.T
        for deg in range(0, 360, 15):
            a = math.radians(deg)
            rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
            start = (p0 - p0.mean(0)) @ rot.T + ref.mean(0)
            m, t, err = icp(start, False, 20)
            if best is None or err < best[0]:
                # Compose: flip, centre-and-rotate, then the ICP result.
                m_all = m @ rot @ flip
                t_all = m @ (ref.mean(0) - rot @ p0.mean(0)) + t
                best = (err, m_all, t_all, mirror)
    _, m_all, t_all, mirror = best
    for k_on in (False, True) if scale else (False,):
        m, t, _ = icp(src @ m_all.T + t_all, k_on, iterations * (4 if trim else 1), trim)
        m_all, t_all = m @ m_all, m @ t_all + t
    out = np.asarray(points, dtype=float) @ m_all.T + t_all
    k = float(np.sqrt(abs(np.linalg.det(m_all))))
    return {
        "points": out,
        "matrix": np.column_stack([m_all, t_all]).tolist(),
        "mirror": mirror,
        "scale": k if scale else 1.0,
    }
