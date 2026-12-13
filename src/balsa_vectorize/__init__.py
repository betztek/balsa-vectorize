__version__ = "0.0.1"

# Pillow refuses images over ~179 Mpx as possible decompression bombs. Plan sheets are
# that big: a 36 x 48 in (914 x 1219 mm) sheet at 900 dpi is 1.4 Gpx. The tools open files
# the user chose, so the guard is raised to that size, not removed.
MAX_SHEET_PIXELS = (36 * 900) * (48 * 900)

try:
    from PIL import Image as _Image

    _Image.MAX_IMAGE_PIXELS = max(_Image.MAX_IMAGE_PIXELS or 0, MAX_SHEET_PIXELS)
except ImportError:  # pragma: no cover
    pass
