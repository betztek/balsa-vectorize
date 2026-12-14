"""A fitted segment must not sag off the drawn line, even within the fit tolerance.

The tolerance is sized to the pen's wobble (`--tol auto`: 3 x its RMS), so a straight line
laid over a gentle curve can pass it everywhere while sitting off the curve for many mm:
the Jimmie Allen root rib's bottom, 0.13 mm off over 10 mm (balsa-plans, 2026-12-14).
Wobble averages out along the line, or (slow wobble) peaks near 1.4 x its RMS, under
half the tolerance; a wrong shape doesn't. Truth: the synthetic curve
before wobble is added."""

import math

import numpy as np

from balsa_vectorize.fit import BIAS_SHARE, fit_outline
from balsa_vectorize.geometry import flatten
from balsa_vectorize.metrics import distances_to


def part(sag, rng):
    """Closed polyline, CCW: a 40 x 10 mm box whose bottom bows down by `sag` at its
    middle (circular arc), with wobble along the bottom. Returns (wobbly, true bottom)."""
    x = np.linspace(0.0, 40.0, 801)
    r = (20.0**2 + sag**2) / (2 * sag)
    y = -(np.sqrt(r**2 - (x - 20.0) ** 2) - (r - sag))  # 0 at the ends, -sag mid
    bottom = np.c_[x, y]
    # Wobble: smooth noise, 0.03 mm RMS over about 0.5 mm.
    n = rng.normal(0, 1, len(x))
    k = np.exp(-0.5 * (np.arange(-20, 21) / 5.0) ** 2)
    w = np.convolve(n, k / k.sum(), mode="same")
    w *= 0.03 / w.std()
    wobbly = bottom + np.c_[np.zeros_like(x), w]
    poly = np.vstack([wobbly, [[40.0, 10.0], [0.0, 10.0]]])
    return poly, bottom


def test_a_line_does_not_stand_in_for_a_shallow_curve():
    rng = np.random.default_rng(3)
    poly, bottom = part(0.10, rng)
    out = fit_outline(poly, tol=0.12)  # as --tol auto gave the Jimmie Allen ribs
    fitted = np.asarray(flatten(out["start"], out["segments"]))
    inner = bottom[(bottom[:, 0] > 2) & (bottom[:, 0] < 38)]
    err = distances_to(inner, fitted)
    assert err.max() <= BIAS_SHARE * 0.12 + 0.005, err.max()


def test_wobble_alone_still_fits_one_line():
    rng = np.random.default_rng(4)
    poly, _ = part(1e-6, rng)
    out = fit_outline(poly, tol=0.12)
    assert len(out["segments"]) == 4
    assert all(s["type"] == "line" for s in out["segments"])
    assert not math.isnan(out["start"][0])
