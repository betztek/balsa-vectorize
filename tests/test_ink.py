"""Ink colour separation: a plan drawing parts in one colour over another (L-29 ribs in
blue over the black wing) traces the coloured part alone. Expected values: our own
drawing's geometry; pure colours map to full ink, white and other colours to paper."""

import json
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw

from balsa_vectorize.trace import ink_image

DPI = 300
PX = DPI / 25.4


def test_ink_image_keeps_only_the_named_colour():
    rgb = np.array([[[0, 0, 255], [255, 255, 255], [0, 0, 0], [255, 0, 0]]], np.uint8)
    assert ink_image(rgb, "blue")[0].tolist() == [0, 255, 255, 255]
    assert ink_image(rgb, "red")[0].tolist() == [255, 255, 255, 0]
    assert ink_image(rgb, "grey")[0].tolist() == [29, 255, 0, 76]  # ITU-R 601 luma, as PIL


def test_thicken_darkens_one_pixel_round():
    rgb = np.full((5, 5, 3), 255, np.uint8)
    rgb[2, 2] = 0
    g = ink_image(rgb, "grey", thicken=3)
    assert (g[1:4, 1:4] == 0).all() and g[0].min() == 255


def test_trace_ink_blue_ignores_black_lines_over_the_part(tmp_path):
    n = int(60 * PX)
    im = Image.new("RGB", (n, n), (255, 255, 255))
    d = ImageDraw.Draw(im)
    a, b = 10 * PX, 50 * PX
    d.line([(a, a), (a, b), (b, b), (b, a), (a, a)], fill=(0, 0, 255), width=3)
    d.line([(0, 30 * PX), (n, 30 * PX)], fill=(0, 0, 0), width=3)  # black, across the part
    d.line([(20 * PX, 0), (20 * PX, n)], fill=(0, 0, 0), width=3)
    path = tmp_path / "sheet.png"
    im.save(path, dpi=(DPI, DPI))
    result = subprocess.run(
        [sys.executable, "-m", "balsa_vectorize", "trace", str(path), "--ink", "blue"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    (o,) = json.loads(result.stdout)["outlines"]
    p = np.asarray(o["outline_px"]) / PX
    assert np.allclose(p.min(axis=0), [10.04, 10.04], atol=0.15)
    assert np.allclose(p.max(axis=0), [50.04, 50.04], atol=0.15)


def test_trace_rejects_an_unknown_ink(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "balsa_vectorize", "trace", "x.png", "--ink", "mauve"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2
    assert json.loads(result.stdout)["error"]["code"] == "bad_arguments"


@pytest.mark.parametrize("bad", ["2", "0", "x"])
def test_thicken_must_be_an_odd_positive_size(bad):
    result = subprocess.run(
        [sys.executable, "-m", "balsa_vectorize", "trace", "x.png", "--thicken", bad],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2
