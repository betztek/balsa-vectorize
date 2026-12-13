"""Degradations that make a synthetic sheet look like an old print (STATUS → Phase 0).

Paper distortion is an affine map whose exact inverse is recorded, so ground truth stays
exact. Drawing faults (wobble, breaks, hatching) and scan effects (tone, noise, blur) only
change the image.
"""

import dataclasses
import itertools
import math

import numpy as np


@dataclasses.dataclass(frozen=True)
class Degrade:
    shrink: tuple = (1.0, 1.0)  # paper scale per axis (0.985 = 1.5% shrink)
    skew_deg: float = 0.0  # shear of the paper's Y axis toward X
    rotate_deg: float = 0.0  # positive = counterclockwise as seen on screen
    wobble_mm: float = 0.0  # largest sideways drift of a drawn line
    wobble_wavelength_mm: float = 15.0
    breaks: int = 0  # gaps in the drawn outline
    break_mm: float = 1.0
    hatch_mm: float = 0.0  # 45 degree hatching inside the part, this far apart; 0 = none
    hatch_line_mm: float = 0.15
    leaders: int = 0  # annotation lines touching each outline from outside
    leader_mm: float = 8.0
    notch_signs: bool = False  # draw notches as boxes standing on the uncut outline
    notch_marks: int = 0  # dashed 3-sided boxes standing on each outline (old plans' notch sign)
    mark_mm: tuple = (1.6, 2.4)  # the box's width along the edge and height outward
    dash_mm: tuple = (0.8, 0.5)  # dash and gap lengths
    letters: int = 0  # "O"s touching each outline from outside (a label's letter)
    letter_mm: float = 2.0  # the O's outer diameter, ink included
    paper: float = 255.0  # grey levels
    ink: float = 0.0
    gradient: float = 0.0  # paper grey change from left edge to right edge
    noise: float = 0.0  # standard deviation, grey levels
    blur_px: float = 0.0  # Gaussian blur radius, sheet pixels

    @classmethod
    def preset(cls, name):
        if name == "clean":
            return cls()
        if name == "old-print":
            return cls(
                shrink=(0.985, 0.992),
                skew_deg=0.15,
                rotate_deg=0.4,
                wobble_mm=0.08,
                breaks=6,
                break_mm=0.8,
                hatch_mm=2.0,
                paper=232.0,
                ink=35.0,
                gradient=12.0,
                noise=6.0,
                blur_px=0.8,
            )
        raise ValueError(f"unknown preset {name!r}; known: clean, old-print")

    def as_dict(self):
        d = dataclasses.asdict(self)
        d["shrink"] = list(self.shrink)
        d["mark_mm"], d["dash_mm"] = list(self.mark_mm), list(self.dash_mm)
        return d


def paper_matrix(d):
    """M = R(rotation) @ K(skew) @ S(shrink), acting on paper mm with Y down."""
    a, s = math.radians(d.rotate_deg), math.radians(d.skew_deg)
    r = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
    k = np.array([[1.0, math.tan(s)], [0.0, 1.0]])
    return r @ k @ np.diag(d.shrink)


def densify(poly, step=0.1):
    """Closed polyline -> points at most `step` mm apart (vertices kept), arc length s, total."""
    p = np.asarray(poly, dtype=float)
    q = np.roll(p, -1, axis=0)
    pts = []
    for a, b in zip(p, q, strict=True):
        n = max(1, math.ceil(np.hypot(*(b - a)) / step))
        pts.append(a + (b - a) * (np.arange(n)[:, None] / n))
    pts = np.vstack(pts)
    seg = np.hypot(*(np.roll(pts, -1, axis=0) - pts).T)
    s = np.concatenate([[0.0], np.cumsum(seg)[:-1]])
    return pts, s, float(seg.sum())


def wobble(pts, s, amplitude, wavelength, rng):
    """Shift each point sideways by a smooth drift bounded by `amplitude`."""
    t = np.roll(pts, -1, axis=0) - np.roll(pts, 1, axis=0)
    t /= np.maximum(np.hypot(*t.T), 1e-12)[:, None]
    normal = np.stack([-t[:, 1], t[:, 0]], axis=1)
    f1, f2 = rng.uniform(0, 2 * math.pi, 2)
    w = amplitude * (
        0.7 * np.sin(2 * math.pi * s / wavelength + f1)
        + 0.3 * np.sin(2 * math.pi * s / (0.37 * wavelength) + f2)
    )
    return pts + normal * w[:, None]


def pick_breaks(total, count, length, rng):
    """Break centres (arc length) at least two break lengths apart round the loop."""
    centres = []
    for _ in range(1000 * max(count, 1)):
        if len(centres) == count:
            break
        c = rng.uniform(0, total)
        if all(min(abs(c - o), total - abs(c - o)) >= 2 * length for o in centres):
            centres.append(c)
    if len(centres) < count:
        raise ValueError(f"no room for {count} breaks of {length} mm on a {total:.1f} mm outline")
    return sorted(centres)


def split_at_breaks(pts, s, total, centres, length):
    """Open pieces of the loop with each break's points removed."""
    keep = np.ones(len(s), dtype=bool)
    for c in centres:
        gap = np.abs(s - c)
        keep &= np.minimum(gap, total - gap) >= length / 2
    if keep.all():
        return [(pts, True)]
    first = int(np.argmin(keep))  # rotate so the loop starts inside a break
    pts, keep = np.roll(pts, -first, axis=0), np.roll(keep, -first)
    pieces, run = [], []
    for p, k in zip(pts, keep, strict=True):
        if k:
            run.append(p)
        elif run:
            pieces.append((np.array(run), False))
            run = []
    if run:
        pieces.append((np.array(run), False))
    return pieces


def point_at(pts, s, c):
    return [float(np.interp(c, s, pts[:, 0])), float(np.interp(c, s, pts[:, 1]))]


def leader_lines(pts, s, total, n, length, rng, tries=200):
    """n straight lines, each touching the closed CCW outline `pts` from outside at a
    random point and leaving at 30 to 150 degrees to the edge, clear of the part beyond
    their first 2 mm and at least 3 mm from each other. Returns [(anchor, line)], part mm."""
    from scipy import spatial

    tree = spatial.cKDTree(pts)
    out, samples = [], []
    for _ in range(tries):
        if len(out) == n:
            break
        c = rng.uniform(0, total)
        anchor = np.array(point_at(pts, s, c))
        ahead = np.array(point_at(pts, s, (c + 0.2) % total))
        tangent = (ahead - anchor) / max(np.hypot(*(ahead - anchor)), 1e-12)
        a = math.radians(rng.uniform(30, 150))  # from the tangent, turning right = outside
        direction = math.cos(a) * tangent + math.sin(a) * np.array([tangent[1], -tangent[0]])
        line = np.array([anchor, anchor + length * direction])
        far = anchor + np.linspace(2.0, length, 40)[:, None] * direction
        whole = anchor + np.linspace(0.0, length, 60)[:, None] * direction
        apart = all(spatial.distance.cdist(whole, seen).min() > 3.0 for seen in samples)
        if tree.query(far)[0].min() > 0.8 and apart:
            samples.append(whole)
            out.append((anchor.tolist(), line))
    return out


def letter_rings(pts, s, total, n, diameter, line_mm, rng, tries=200):
    """n circles (an "O": a letter with a counter) whose ink joins the closed CCW
    outline `pts` from outside, at random points 3 mm or more apart and clear of the
    part elsewhere. Circle radius is the stroke centreline's. Returns [(anchor, centre,
    radius)], part mm."""
    from scipy import spatial

    tree = spatial.cKDTree(pts)
    r = (diameter - line_mm) / 2
    out = []
    for _ in range(tries):
        if len(out) == n:
            break
        c = rng.uniform(0, total)
        anchor = np.array(point_at(pts, s, c))
        ahead = np.array(point_at(pts, s, (c + 0.2) % total))
        tangent = (ahead - anchor) / max(np.hypot(*(ahead - anchor)), 1e-12)
        outward = np.array([tangent[1], -tangent[0]])
        # The O's ink overlaps the outline stroke's by half a line, so they join.
        centre = anchor + (r + line_mm / 2) * outward
        clear = tree.query(centre)[0] >= r + line_mm / 2 - 1e-6
        apart = all(np.hypot(*(anchor - a)) >= 3.0 for a, _, _ in out)
        if clear and apart:
            out.append((anchor.tolist(), centre.tolist(), r))
    return out


def notch_marks(pts, s, total, n, size, dash, rng, tries=200):
    """n dashed boxes, open toward the part, standing on the closed CCW outline `pts`
    from outside (an old plan's sign for a notch to cut), 5 mm or more apart and clear of
    the part. Returns [(anchor, [dash polylines])], part mm."""
    from scipy import spatial

    tree = spatial.cKDTree(pts)
    w, h = size
    on, off = dash
    out = []
    for _ in range(tries):
        if len(out) == n:
            break
        c = rng.uniform(0, total)
        anchor = np.array(point_at(pts, s, c))
        ahead = np.array(point_at(pts, s, (c + 0.2) % total))
        t = (ahead - anchor) / max(np.hypot(*(ahead - anchor)), 1e-12)
        nrm = np.array([t[1], -t[0]])  # outward
        corners = [anchor - w / 2 * t, anchor - w / 2 * t + h * nrm, anchor + w / 2 * t + h * nrm,
                   anchor + w / 2 * t]
        top = corners[1] + np.linspace(0, 1, 20)[:, None] * (corners[2] - corners[1])
        if tree.query(top)[0].min() < 0.8 * h or any(np.hypot(*(anchor - a)) < 5 for a, _ in out):
            continue
        dashes = []
        for a, b in itertools.pairwise(corners):
            length = np.hypot(*(b - a))
            u = (b - a) / length
            x = 0.0
            while x < length:
                dashes.append(np.array([a + x * u, a + min(x + on, length) * u]))
                x += on + off
        out.append((anchor.tolist(), dashes))
    return out


def hatch_lines(poly, spacing):
    """45 degree lines over the polyline's bounding box, `spacing` mm apart (part mm)."""
    p = np.asarray(poly, dtype=float)
    d = np.array([1.0, 1.0]) / math.sqrt(2)
    n = np.array([1.0, -1.0]) / math.sqrt(2)
    lo, hi = p.min(axis=0), p.max(axis=0)
    corners = np.array([lo, [hi[0], lo[1]], [lo[0], hi[1]], hi])
    cn, cd = corners @ n, corners @ d
    out = []
    for c in np.arange(math.floor(cn.min() / spacing) * spacing, cn.max() + spacing, spacing):
        out.append(np.array([c * n + cd.min() * d, c * n + cd.max() * d]))
    return out
