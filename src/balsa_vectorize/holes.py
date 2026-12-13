"""Traced hole loops to circular hole features."""

import numpy as np

MAX_RESIDUAL_MM = 0.2  # farthest a loop point may sit from the fitted circle (assumed)


def fit_hole(points_mm):
    """Least-squares circle (Kasa) through a closed loop, mm. A `hole` feature when every
    point is within MAX_RESIDUAL_MM of the circle, else a `flag` for a person to look at.
    Purpose is unknown from the drawing alone, so it is left None."""
    p = np.asarray(points_mm, dtype=float)
    x, y = p[:, 0], p[:, 1]
    a = np.column_stack([x, y, np.ones(len(p))])
    (bx, by, c), *_ = np.linalg.lstsq(a, x**2 + y**2, rcond=None)
    cx, cy = bx / 2, by / 2
    r = float(np.sqrt(c + cx**2 + cy**2))
    residual = float(np.abs(np.hypot(x - cx, y - cy) - r).max())
    if residual > MAX_RESIDUAL_MM:
        return {
            "type": "flag",
            "message": f"hole near ({cx:.1f}, {cy:.1f}) mm is not a circle "
            f"(off by up to {residual:.2f} mm); needs a shaped-hole outline",
        }
    return {
        "type": "hole",
        "centre": [float(cx), float(cy)],
        "diameter_mm": 2 * r,
        "purpose": None,
        "residual_mm": residual,
    }
