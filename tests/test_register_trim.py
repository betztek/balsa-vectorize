"""Trimmed registration: one local difference must not slide the whole overlay (RF4 W2,
2026-12-14: the designer's laser part is 1.2 mm shorter at the nose than the drawing;
the plain fit spread that along the rib and every notch looked shifted). Expected values
from the synthetic rib below: the reference is the same outline with its nose cut 1.2 mm
shorter, so a correct fit puts the notches (and everything aft of the nose) at zero."""

import numpy as np

from balsa_vectorize.metrics import register
from balsa_vectorize.review import REVIEW_TRIM


def rib(nose=0.0):
    """A 200 x 20 mm rib, nose at x = nose, with two 2 x 3 mm notches on top."""
    top = [(200, 20), (130, 20), (130, 17), (128, 17), (128, 20), (60, 20), (60, 17),
           (58, 17), (58, 20), (nose, 20)]
    return np.array([(nose, 0), (200, 0), *top], float)


def test_trimmed_fit_keeps_the_notches_on_their_reference():
    traced, ref = rib(0.0), rib(1.2)
    plain = register(traced, ref, allow_mirror=False)
    trimmed = register(traced, ref, allow_mirror=False, trim=REVIEW_TRIM)
    shift_plain = np.asarray(plain["matrix"])[0][2]
    shift_trim = np.asarray(trimmed["matrix"])[0][2]
    assert abs(shift_plain) > 0.2  # the plain fit slides toward the shorter nose
    assert abs(shift_trim) < 0.02, shift_trim
