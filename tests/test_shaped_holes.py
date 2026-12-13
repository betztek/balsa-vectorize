"""Shaped holes (`outline` instead of `centre` + `diameter_mm`), as imported DXF parts
have them (part-model.md, hole). Geometry is a 2 mm square hole in a 10 mm square part."""

import pytest

from balsa_vectorize.metrics import compare_holes
from balsa_vectorize.part import hole_polylines, transform_part


def _square(x0, y0, size):
    pts = [(x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size), (x0, y0)]
    return {"start": [x0, y0], "segments": [{"type": "line", "to": list(p)} for p in pts]}


def _part():
    return {
        "outline": _square(0.0, 0.0, 10.0),
        "features": [{"type": "hole", "outline": _square(4.0, 4.0, 2.0), "purpose": None}],
    }


def test_shaped_hole_flattens_to_its_outline():
    (poly,) = hole_polylines(_part())
    assert sorted(poly) == sorted([(4.0, 4.0), (6.0, 4.0), (6.0, 6.0), (4.0, 6.0)])


def test_transform_moves_a_shaped_hole():
    moved = transform_part(_part(), [[1, 0, 3], [0, 1, -1]])
    assert moved["features"][0]["outline"]["start"] == pytest.approx([7.0, 3.0])
    assert moved["features"][0]["outline"]["segments"][0]["to"] == pytest.approx([9.0, 3.0])


def test_compare_holes_counts_shaped_holes_it_cannot_pair():
    report = compare_holes(_part(), _part())
    assert report["pairs"] == []
    assert report["shaped"] == {"traced": 1, "truth": 1}
