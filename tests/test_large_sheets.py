"""Real plan sheets are big: Pillow's decompression-bomb guard must not refuse them."""


def test_a_900_dpi_sheet_36_by_48_in_is_not_refused():
    from PIL import Image

    import balsa_vectorize  # noqa: F401  (sets the limit)

    # Largest plan sheet we expect: 36 x 48 in (914 x 1219 mm) at 900 dpi (CAD-flattened
    # bitmaps, e.g. a private test plan's 23652 x 17964 px page).
    assert Image.MAX_IMAGE_PIXELS >= (36 * 900) * (48 * 900)
