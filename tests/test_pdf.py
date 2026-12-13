"""PDF intake. Expected values come from how each synthetic PDF is built, worked by hand.

Sheet coordinates (part-model.md): page mm, origin at the page's top-left corner, x right,
y down; 1 in = 25.4 mm = 72 pt.

Synthetic PDF, 5 pages, each 10 x 8 in (254 x 203.2 mm):
  1. scan: 400 x 300 px gray image (lossless) in a 4 x 3 in box at (1, 1) in -> 100 dpi.
  2. vector: black line (1, 1)-(3, 1) in, 0.72 pt (0.254 mm) wide; blue 1 x 0.5 in
     rectangle at (4, 2) in; a cubic (1, 4) -> (2, 3) (3, 3) -> (4, 4) in.
  3. mixed: 300 x 300 px JPEG in a 2 x 2 in box at (1, 1) in -> 150 dpi, plus one line.
  4. empty.
  5. rotated scan: 200 x 100 px image turned 90 degrees into a 0.5 x 2 in box at (1, 1)
     in. Its 200 px edge runs along the 2 in side -> 100 dpi; its 100 px edge along the
     0.5 in side -> 200 dpi.
"""

import io
import json
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from balsa_vectorize import pdf
from balsa_vectorize.cli import main

PT = 72.0
MM = 25.4


def _rect(x, y, w, h):
    return pymupdf.Rect(x * PT, y * PT, (x + w) * PT, (y + h) * PT)


def _gray(w, h):
    """Distinct values everywhere, so any resampling or re-encoding shows."""
    img = Image.new("L", (w, h))
    img.putdata([(3 * u + 7 * v) % 251 for v in range(h) for u in range(w)])
    return img


def _png(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _jpeg():
    buf = io.BytesIO()
    _gray(300, 300).save(buf, format="JPEG", quality=80)
    return buf.getvalue()


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    doc = pymupdf.open()
    w, h = 10 * PT, 8 * PT

    p = doc.new_page(width=w, height=h)
    p.insert_image(_rect(1, 1, 4, 3), stream=_png(_gray(400, 300)))

    p = doc.new_page(width=w, height=h)
    p.draw_line((1 * PT, 1 * PT), (3 * PT, 1 * PT), color=(0, 0, 0), width=0.72)
    p.draw_rect(_rect(4, 2, 1, 0.5), color=(0, 0, 1), width=0.72)
    p.draw_bezier((1 * PT, 4 * PT), (2 * PT, 3 * PT), (3 * PT, 3 * PT), (4 * PT, 4 * PT),
                  color=(0, 0, 0), width=0.72)

    p = doc.new_page(width=w, height=h)
    p.insert_image(_rect(1, 1, 2, 2), stream=_jpeg())
    p.draw_line((5 * PT, 5 * PT), (6 * PT, 5 * PT), color=(0, 0, 0), width=0.72)

    doc.new_page(width=w, height=h)

    p = doc.new_page(width=w, height=h)
    p.insert_image(_rect(1, 1, 0.5, 2), stream=_png(_marked(200, 100)), rotate=90,
                   keep_proportion=False)

    path = tmp_path_factory.mktemp("pdf") / "sample.pdf"
    doc.save(path)
    return path


def _marked(w, h):
    """White image, black 4 x 4 px block in the top-left corner."""
    img = Image.new("L", (w, h), 255)
    for u in range(4):
        for v in range(4):
            img.putpixel((u, v), 0)
    return img


@pytest.fixture(scope="module")
def inv(sample):
    return pdf.inventory(sample)


def test_inventory_page_sizes_in_mm(inv):
    assert len(inv["pages"]) == 5
    for page in inv["pages"]:
        assert page["size_mm"] == pytest.approx([254.0, 203.2])


def test_inventory_kinds(inv):
    assert [p["kind"] for p in inv["pages"]] == ["scan", "vector", "mixed", "empty", "scan"]


def test_scan_page_reports_native_size_and_dpi(inv):
    (img,) = inv["pages"][0]["images"]
    assert (img["width_px"], img["height_px"]) == (400, 300)
    assert img["dpi"] == pytest.approx([100.0, 100.0])
    assert img["bbox_mm"] == pytest.approx([25.4, 25.4, 127.0, 101.6])
    assert img["axis_aligned"] is True


def test_rotated_image_dpi_follows_the_image_axes(inv):
    (img,) = inv["pages"][4]["images"]
    assert (img["width_px"], img["height_px"]) == (200, 100)
    assert img["dpi"] == pytest.approx([100.0, 200.0])
    assert img["bbox_mm"] == pytest.approx([25.4, 25.4, 38.1, 76.2])


def test_vector_page_counts_paths_and_segment_types(inv):
    v = inv["pages"][1]["vector"]
    assert v["paths"] == 3
    assert v["segments"] == {"line": 5, "cubic": 1}  # line + 4 rectangle sides; 1 cubic
    assert inv["pages"][1]["images"] == []


def test_extract_lossless_image_returns_the_original_pixels(sample, tmp_path):
    out = pdf.extract_image(sample, page=1, out_dir=tmp_path)
    assert out["format"] == "png"
    got = Image.open(out["file"])
    assert got.size == (400, 300)
    assert got.convert("L").tobytes() == _gray(400, 300).tobytes()
    assert got.info["dpi"] == pytest.approx((100, 100), abs=0.01)


def test_extract_jpeg_passes_the_stream_through_unchanged(sample, tmp_path):
    out = pdf.extract_image(sample, page=3, out_dir=tmp_path)
    assert out["format"] == "jpeg"
    assert Path(out["file"]).read_bytes() == _jpeg()


def test_extract_reports_px_to_page_mm_transform(sample, tmp_path):
    t = pdf.extract_image(sample, page=1, out_dir=tmp_path)["px_to_page_mm"]
    # 100 dpi: 0.254 mm per px, origin at the box's top-left corner (25.4, 25.4) mm.
    assert t[0] == pytest.approx([0.254, 0.0, 25.4])
    assert t[1] == pytest.approx([0.0, 0.254, 25.4])


def test_rotated_transform_puts_pixel_00_where_the_renderer_draws_it(sample, tmp_path):
    """Independent check: MuPDF's renderer, not our matrix, says where the black block is."""
    t = pdf.extract_image(sample, page=5, out_dir=tmp_path)["px_to_page_mm"]
    centre_px = (2.0, 2.0)  # centre of the 4 x 4 px block
    x = t[0][0] * centre_px[0] + t[0][1] * centre_px[1] + t[0][2]
    y = t[1][0] * centre_px[0] + t[1][1] * centre_px[1] + t[1][2]

    doc = pymupdf.open(sample)
    zoom = 4.0  # 288 dpi render
    pix = doc[4].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
    samples, stride = pix.samples, pix.stride  # .samples copies the buffer on each access
    dark = [(i, j) for j in range(pix.height) for i in range(pix.width)
            if samples[j * stride + i] < 128]
    assert dark, "renderer drew no dark pixels"
    cx = sum(i + 0.5 for i, _ in dark) / len(dark) / zoom / PT * MM
    cy = sum(j + 0.5 for _, j in dark) / len(dark) / zoom / PT * MM
    assert (x, y) == pytest.approx((cx, cy), abs=0.1)


def test_extract_refuses_a_page_without_images(sample, tmp_path):
    with pytest.raises(pdf.IntakeError) as e:
        pdf.extract_image(sample, page=2, out_dir=tmp_path)
    assert e.value.code == "no_image"


def test_vector_paths_in_page_mm(sample):
    paths = pdf.vector_paths(sample, page=2)["paths"]
    line, rect, curve = paths
    assert line["stroke"] == [0.0, 0.0, 0.0]
    assert line["width_mm"] == pytest.approx(0.254)
    assert line["start"] == pytest.approx([25.4, 25.4])
    assert [s["type"] for s in line["segments"]] == ["line"]
    assert line["segments"][0]["to"] == pytest.approx([76.2, 25.4])

    assert rect["stroke"] == [0.0, 0.0, 1.0]
    assert rect["closed"] is True
    corners = [rect["start"]] + [s["to"] for s in rect["segments"]]
    xs = sorted({round(c[0], 3) for c in corners})
    ys = sorted({round(c[1], 3) for c in corners})
    assert xs == pytest.approx([101.6, 127.0]) and ys == pytest.approx([50.8, 63.5])

    (cub,) = curve["segments"]
    assert cub["type"] == "cubic"
    assert curve["start"] == pytest.approx([25.4, 101.6])
    assert cub["c1"] == pytest.approx([50.8, 76.2])
    assert cub["c2"] == pytest.approx([76.2, 76.2])
    assert cub["to"] == pytest.approx([101.6, 101.6])


def test_cli_inventory_prints_json(sample, capsys):
    assert main(["pdf-inventory", str(sample)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [p["kind"] for p in out["pages"]][:2] == ["scan", "vector"]


def test_cli_missing_file_is_a_json_error(tmp_path, capsys):
    assert main(["pdf-inventory", str(tmp_path / "nope.pdf")]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "not_found"


def test_vector_paths_in_a_box_keeps_only_paths_that_touch_it(sample):
    # Box round the blue rectangle (101.6..127 x 50.8..63.5 mm) only.
    got = pdf.vector_paths(sample, page=2, box_mm=[95, 45, 130, 70])["paths"]
    assert [p["stroke"] for p in got] == [[0.0, 0.0, 1.0]]
    # The cubic peaks at y = 101.6 - 0.75 * 25.4 = 82.55 mm (x = 63.5): a box over the peak
    # catches it; one between the peak and its control points (y = 76.2) doesn't.
    got = pdf.vector_paths(sample, page=2, box_mm=[55, 80, 70, 84])["paths"]
    assert [s["type"] for p in got for s in p["segments"]] == ["cubic"]
    assert pdf.vector_paths(sample, page=2, box_mm=[55, 76, 70, 81])["paths"] == []
    assert pdf.vector_paths(sample, page=2, box_mm=[200, 150, 250, 200])["paths"] == []


def test_cli_pdf_paths_box(sample, capsys):
    assert main(["pdf-paths", str(sample), "--page", "2", "--box", "95,45,130,70"]) == 0
    assert len(json.loads(capsys.readouterr().out)["paths"]) == 1


def test_a_line_crossing_a_small_box_counts_though_both_ends_are_outside(sample):
    # The black line runs (25.4, 25.4) -> (76.2, 25.4) mm; a 0.2 mm box sits on it.
    got = pdf.vector_paths(sample, page=2, box_mm=[50.0, 25.3, 50.2, 25.5])["paths"]
    assert len(got) == 1 and got[0]["stroke"] == [0.0, 0.0, 0.0]
