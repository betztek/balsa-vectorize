"""Registration: a traced outline in an unknown pose (rotated, moved, maybe mirrored,
maybe a little off in scale) aligned to a reference part before scoring. Expected
transforms are the ones applied here."""

import math

import numpy as np
import pytest

from balsa_vectorize.metrics import contour_error, register
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.synth import materials, rib_r1

PLAN = {"materials": materials(), "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}}}


def pose(points, deg, shift, mirror=False, scale=1.0):
    a = math.radians(deg)
    rot = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    p = np.asarray(points) * ([-1.0, 1.0] if mirror else [1.0, 1.0])
    return scale * p @ rot.T + shift


@pytest.mark.parametrize("deg, mirror", [(0, False), (37, False), (200, True), (-95, True)])
def test_rigid_pose_is_recovered(deg, mirror):
    ref = np.asarray(outline_polyline(rib_r1(), PLAN))
    moved = pose(ref, deg, [400.0, -75.0], mirror)
    r = register(moved, ref)
    assert r["mirror"] is mirror
    assert r["scale"] == 1.0
    assert contour_error(r["points"], ref)["max_mm"] < 0.01
    # The matrix maps the moved points onto the reference.
    m = np.array(r["matrix"])
    back = np.asarray(moved) @ m[:, :2].T + m[:, 2]
    assert np.abs(back - ref).max() < 0.01


def test_scale_is_reported_when_asked():
    ref = np.asarray(outline_polyline(rib_r1(), PLAN))
    moved = pose(ref, 12, [30.0, 40.0], scale=1 / 1.004)  # drawing 0.4% small
    rigid = register(moved, ref)
    assert contour_error(rigid["points"], ref)["max_mm"] > 0.2  # 0.4% of 150 mm shows
    scaled = register(moved, ref, scale=True)
    assert scaled["scale"] == pytest.approx(1.004, abs=2e-4)
    assert contour_error(scaled["points"], ref)["max_mm"] < 0.02


def test_mirror_can_be_ruled_out():
    """An asymmetric part against its own mirror image: allowed, the mirror is found and
    the fit is exact; ruled out, the misfit shows."""
    ref = np.asarray(outline_polyline(rib_r1(), PLAN))
    mirrored = pose(ref, 0, [0.0, 0.0], mirror=True)
    assert contour_error(register(mirrored, ref)["points"], ref)["max_mm"] < 0.01
    kept = register(mirrored, ref, allow_mirror=False)
    assert kept["mirror"] is False
    assert contour_error(kept["points"], ref)["max_mm"] > 1.0


def test_coarse_sampling_still_finds_the_pose():
    """sample_mm=0.5 (ten times coarser, for screening many candidates): the pose is
    still recovered to well under a tenth of a millimetre."""
    ref = np.asarray(outline_polyline(rib_r1(), PLAN))
    moved = pose(ref, 123, [-50.0, 20.0], mirror=True)
    r = register(moved, ref, sample_mm=0.5)
    assert r["mirror"] is True
    assert contour_error(r["points"], ref)["max_mm"] < 0.05
