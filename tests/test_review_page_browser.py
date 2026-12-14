"""The review page in a real browser at phone and desktop size (docs/REVIEW-PAGE.md J):
no script errors, the part list renders, a part opens with its layers, toggles work."""

import pytest
from playwright import sync_api

from balsa_vectorize.degrade import Degrade
from balsa_vectorize.review import build_page
from balsa_vectorize.synth import write_sample_sheet

PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1440, "height": 900}


@pytest.fixture(scope="module")
def page_url(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("review")
    out = write_sample_sheet(tmp / "plan", degrade=Degrade.preset("old-print"))
    report = build_page(out["plan"], tmp / "site")
    return "file://" + report["page"]


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _open(browser, url, viewport):
    ctx = browser.new_context(viewport=viewport, has_touch=viewport is PHONE)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(url)
    return ctx, page, errors


def test_phone_list_then_part(browser, page_url):
    ctx, page, errors = _open(browser, page_url, PHONE)
    cards = page.locator(".card")
    assert cards.count() == 2
    assert not page.locator("#detail").is_visible()  # phone: the list first
    cards.first.click()
    assert page.locator("#detail").is_visible()
    assert not page.locator("#listpane").is_visible()
    assert page.locator("#view image").count() == 1
    assert page.locator("#view path").count() >= 1
    # Hide the scan: its image leaves the drawing.
    page.locator('.chip[data-layer="scan"]').click()
    assert page.locator("#view image").count() == 0
    # Back to the list (the phone's back button goes through the URL hash too).
    page.go_back()
    assert page.locator("#listpane").is_visible()
    assert errors == []
    ctx.close()


def test_desktop_two_panes_and_keys(browser, page_url):
    ctx, page, errors = _open(browser, page_url, DESKTOP)
    assert page.locator("#listpane").is_visible()
    assert page.locator("#detail").is_visible()  # desktop opens the worst part beside the list
    first = page.locator("#dtitle").text_content()
    page.keyboard.press("ArrowRight")
    assert page.locator("#dtitle").text_content() != first
    page.locator("#tab-sheets").click()
    assert page.locator(".sheet svg path").count() == 2
    assert errors == []
    ctx.close()


def test_tolerance_slider_recolours(browser, page_url):
    ctx, page, errors = _open(browser, page_url, DESKTOP)

    def red_paths():
        return page.locator('#view path[stroke="var(--bad)"]').count()

    page.locator("#tol").fill("0")  # T = 0.05 mm: an old-print trace shows red somewhere
    tight = red_paths()
    page.locator("#tol").fill("100")  # T = 1 mm
    loose = red_paths()
    assert tight > loose
    assert "1.00 mm" in page.locator("#tolv").text_content()
    assert errors == []
    ctx.close()
