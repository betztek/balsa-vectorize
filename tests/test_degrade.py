"""Degraded synthetic sheets. Expected values come from the stated degradation parameters
and plain affine maths, written out here independently of the generator.

Paper frame: mm on the sheet before distortion, X right, Y down, origin at the sheet's
top-left corner; rib point (x, y) sits at X = x + margin, Y = 18 - y + margin.
Distortion, in that frame: M = R(rotation) @ K(skew) @ S(shrink_x, shrink_y), with
R(a) = [[cos a, sin a], [-sin a, cos a]] (positive = counterclockwise as seen on screen,
Y being down) and K(s) = [[1, tan s], [0, 1]]. Pixels = k * M @ (X, Y) + t, k = dpi / 25.4,
t shifting the distorted sheet's corners to start at 0.
"""

import json
import math

import numpy as np
import pytest
import yaml
from PIL import Image

from balsa_vectorize.synth import Degrade, write_rib_plan

DPI = 300
K = DPI / 25.4
MARGIN = 10.0
W0, H0 = 150 + 2 * MARGIN, 18 + 2 * MARGIN  # undistorted sheet, mm

ON_OUTLINE = [(100.0, 0.0), (150.0, 1.0), (97.5, 12.25), (43.0, 18.0), (12.5, 14.875)]


def matrix(shrink=(1.0, 1.0), skew_deg=0.0, rotate_deg=0.0):
    a, s = math.radians(rotate_deg), math.radians(skew_deg)
    r = np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])
    sk = np.array([[1.0, math.tan(s)], [0.0, 1.0]])
    return r @ sk @ np.diag(shrink)


def forward(m):
    corners = np.array([[0, 0], [W0, 0], [0, H0], [W0, H0]], dtype=float) @ m.T * K
    t = -corners.min(axis=0)
    size = tuple(int(c) for c in np.ceil(corners.max(axis=0) + t))

    def to_px(x, y):
        return K * m @ np.array([x + MARGIN, 18 - y + MARGIN]) + t

    return to_px, size


def make(tmp_path, seed=1, **kw):
    out = write_rib_plan(tmp_path, dpi=DPI, degrade=Degrade(**kw), seed=seed)
    sheet = np.asarray(Image.open(out["sheet"]), dtype=float)
    return out, sheet


def grey(sheet, uv):
    return sheet[math.floor(uv[1]), math.floor(uv[0])]


@pytest.mark.parametrize(
    "geom",
    [
        {"shrink": (0.98, 0.99)},
        {"rotate_deg": 0.5},
        {"skew_deg": 0.3},
        {"shrink": (0.985, 0.992), "skew_deg": -0.2, "rotate_deg": -0.7},
    ],
    ids=["shrink", "rotate", "skew", "all"],
)
def test_paper_distortion_moves_ink_and_provenance_inverts_it(tmp_path, geom):
    out, sheet = make(tmp_path, **geom)
    to_px, size = forward(matrix(**geom))
    assert sheet.shape == (size[1], size[0])
    for p in ON_OUTLINE:
        assert grey(sheet, to_px(*p)) < 128, p
    part = json.loads(out["parts"][0].read_text())
    tr = np.array(part["provenance"]["transform"])
    for p in ON_OUTLINE:
        uv = to_px(*p)
        assert tr @ [uv[0], uv[1], 1.0] == pytest.approx(p, abs=1e-9)


def test_calibration_states_true_scale_rotation_and_skew(tmp_path):
    out, _ = make(tmp_path, shrink=(0.98, 0.99), skew_deg=0.3, rotate_deg=0.5)
    cal = yaml.safe_load(out["plan"].read_text())["sheets"][0]["calibration"]
    # One part mm along x spans 0.98 * k px; along y 0.99 * k px.
    assert cal["mm_per_px"] == pytest.approx([1 / (0.98 * K), 1 / (0.99 * K)])
    assert cal["rotation_deg"] == pytest.approx(0.5)
    assert cal["skew_deg"] == pytest.approx(0.3)


def test_wobble_stays_within_its_amplitude_and_is_there(tmp_path):
    a = 0.2
    _, sheet = make(tmp_path, wobble_mm=a)
    to_px, _ = forward(matrix())
    devs = []
    for x in np.arange(60.0, 140.0, 0.5):  # bottom line, clear of the notch at x = 50
        u, v = to_px(x, 0.0)
        rows = np.arange(math.floor(v - K), math.ceil(v + K))  # +-1 mm
        ink = 255 - sheet[rows, math.floor(u)]
        centre = (ink * (rows + 0.5)).sum() / ink.sum()
        devs.append(abs(centre - v) / K)
    assert max(devs) <= a + 0.5 / K  # half a pixel for sampling
    assert max(devs) >= a / 2


def test_breaks_leave_paper_at_each_recorded_centre(tmp_path):
    out, sheet = make(tmp_path, breaks=5, break_mm=1.0)
    truth = yaml.safe_load(out["truth"].read_text())
    assert len(truth["breaks"]) == 5
    to_px, _ = forward(matrix())
    for b in truth["breaks"]:
        assert b["part"] == "r1"
        assert grey(sheet, to_px(*b["at"])) > 200, b


def dark_fraction(sheet, to_px, x0, x1, y0, y1):
    (u0, v0), (u1, v1) = to_px(x0, y1), to_px(x1, y0)
    box = sheet[math.floor(v0) : math.ceil(v1), math.floor(u0) : math.ceil(u1)]
    return (box < 128).mean()


def test_hatching_fills_the_part_only(tmp_path):
    _, sheet = make(tmp_path, hatch_mm=2.0, hatch_line_mm=0.2)
    to_px, _ = forward(matrix())
    # 0.2 mm lines every 2 mm cover about a tenth of the part's inside.
    assert 0.05 < dark_fraction(sheet, to_px, 65, 85, 4, 10) < 0.2
    assert dark_fraction(sheet, to_px, -8, -2, 2, 16) == 0  # margin
    assert dark_fraction(sheet, to_px, 125, 140, 12, 16) == 0  # above the TE surface


def test_paper_tone_ink_tone_and_noise(tmp_path):
    _, sheet = make(tmp_path, paper=230, ink=40, noise=5.0)
    to_px, _ = forward(matrix())
    (u0, v0), (u1, v1) = to_px(-8, 16), to_px(-2, 2)
    margin = sheet[math.floor(v0) : math.ceil(v1), math.floor(u0) : math.ceil(u1)]
    assert margin.mean() == pytest.approx(230, abs=1.0)
    assert margin.std() == pytest.approx(5.0, abs=0.5)
    assert grey(sheet, to_px(100.0, 0.0)) < 128


def test_same_seed_same_sheet_other_seed_differs(tmp_path):
    kw = {"wobble_mm": 0.1, "breaks": 3, "noise": 4.0}
    _, a = make(tmp_path / "a", seed=7, **kw)
    _, b = make(tmp_path / "b", seed=7, **kw)
    _, c = make(tmp_path / "c", seed=8, **kw)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_old_print_preset_keeps_the_outline_where_the_truth_says(tmp_path):
    out = write_rib_plan(tmp_path, dpi=DPI, degrade=Degrade.preset("old-print"), seed=3)
    sheet = np.asarray(Image.open(out["sheet"]), dtype=float)
    part = json.loads(out["parts"][0].read_text())
    inv = np.vstack([np.array(part["provenance"]["transform"]), [0, 0, 1]])
    fwd = np.linalg.inv(inv)
    truth = yaml.safe_load(out["truth"].read_text())
    breaks = np.array([b["at"] for b in truth["breaks"]])
    for p in ON_OUTLINE:
        if np.hypot(*(breaks - p).T).min() < 2.0:
            continue  # a break may sit here
        u, v, _ = fwd @ [p[0], p[1], 1.0]
        assert grey(sheet, (u, v)) < 128, p


def test_leaders_touch_the_outline_from_outside(tmp_path):
    from skimage.measure import points_in_poly

    from balsa_vectorize.metrics import distances_to
    from balsa_vectorize.part import outline_polyline
    from balsa_vectorize.synth import materials, rib_r1

    out, sheet = make(tmp_path, leaders=4)
    truth = yaml.safe_load(out["truth"].read_text())
    assert len(truth["leaders"]) == 4
    plan = {"materials": materials(), "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}
    poly = np.asarray(outline_polyline(rib_r1(), plan))
    to_px, _ = forward(matrix())
    for lead in truth["leaders"]:
        at, end = np.array(lead["at"]), np.array(lead["to"])
        assert distances_to([at], poly)[0] < 0.01  # on the outline
        mid = (at + end) / 2
        assert not points_in_poly([mid], poly)[0]  # outside the part
        assert grey(sheet, to_px(*mid)) < 128  # drawn
    ats = np.array([lead["at"] for lead in truth["leaders"]])
    assert min(np.hypot(*(a - b)) for i, a in enumerate(ats) for b in ats[i + 1 :]) >= 3.0
