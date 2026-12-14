"""The review page in a real browser at phone and desktop size (docs/REVIEW-PAGE.md J):
no script errors, the part list renders, a part opens with its layers, toggles work."""

import re
from pathlib import Path

import pytest
from playwright import sync_api
from playwright.sync_api import expect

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
    expect(cards).to_have_count(2)
    expect(page.locator("#detail")).to_be_hidden()  # phone: the list first
    cards.first.click()
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#listpane")).to_be_hidden()
    expect(page.locator("#view image")).to_have_count(2)  # the crop over its whole sheet
    assert page.locator("#view path").count() >= 1
    # Hide the scan: both images leave the drawing.
    page.locator('.chip[data-layer="scan"]').click()
    expect(page.locator("#view image")).to_have_count(0)
    # The phone's back button returns to the list.
    page.go_back()
    expect(page.locator("#listpane")).to_be_visible()
    assert errors == []
    ctx.close()


def test_desktop_two_panes_and_keys(browser, page_url):
    ctx, page, errors = _open(browser, page_url, DESKTOP)
    expect(page.locator("#listpane")).to_be_visible()
    expect(page.locator("#detail")).to_be_visible()  # desktop opens the worst part beside it
    first = page.locator("#dtitle").text_content()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#dtitle")).not_to_have_text(first)
    page.locator("#tab-sheets").click()
    expect(page.locator(".sheet svg path.part")).to_have_count(2)  # holes: path.hole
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


def test_page_works_inside_a_srcdoc_frame(browser, page_url):
    """File previews (Claude's among them) show the page in an iframe's srcdoc, where
    history.pushState throws. Opening a part must still work there."""
    html = Path(page_url.removeprefix("file://")).read_text()
    ctx = browser.new_context(viewport=DESKTOP)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_content("<iframe id='f' style='width:1400px;height:850px'></iframe>")
    page.evaluate("h => { document.getElementById('f').srcdoc = h; }", html)
    frame = page.frame_locator("#f")
    expect(frame.locator(".card")).to_have_count(2)
    frame.locator(".card").nth(1).click()
    expect(frame.locator("#dtitle")).to_have_text(re.compile(r"\S"))
    frame.locator("#next").click()
    assert errors == []
    ctx.close()


def test_whole_sheet_behind_the_part(browser, page_url):
    """Zoomed out, the part sits on its whole sheet with the other parts drawn on it; a
    tap on another part opens it."""
    ctx, page, errors = _open(browser, page_url, DESKTOP)
    expect(page.locator("#view g.context image")).to_have_count(1)
    others = page.locator("#view g.others path")
    expect(others).to_have_count(1)  # two parts on the sheet: the other one
    first = page.locator("#dtitle").text_content()
    page.locator("#whole").click()
    scale = page.locator("#world").evaluate("g => g.transform.baseVal.consolidate().matrix.a")
    assert scale < 1
    others.first.dispatch_event("click")
    expect(page.locator("#dtitle")).not_to_have_text(first)
    page.locator('.chip[data-layer="others"]').click()  # neighbours' outlines off
    expect(page.locator("#view g.others")).to_have_count(0)
    expect(page.locator("#view g.context")).to_have_count(1)
    page.locator('.chip[data-layer="context"]').click()
    expect(page.locator("#view g.context")).to_have_count(0)
    assert errors == []
    ctx.close()


def test_sheet_opens_full_size_in_the_zoomable_view(browser, page_url):
    ctx, page, errors = _open(browser, page_url, PHONE)
    page.locator("#tab-sheets").click()
    page.locator(".open-sheet").first.click()
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#dtitle")).to_have_text("Sheet sheet1 · sheet1.png")
    expect(page.locator("#view image")).to_have_count(1)
    parts = page.locator("#view path.part")
    expect(parts).to_have_count(2)
    page.locator("#view").dispatch_event("dblclick")  # zoom in
    scale = page.locator("#world").evaluate("g => g.transform.baseVal.consolidate().matrix.a")
    assert scale > 1
    parts.first.dispatch_event("click")
    expect(page.locator("#dtitle")).not_to_have_text("Sheet sheet1")
    assert errors == []
    ctx.close()


def test_real_mouse_click_opens_a_part_on_the_sheet(browser, page_url):
    """A real click (pointerdown, pointerup, click), not a dispatched event: the pan/zoom
    handler must not swallow it. Desktop, both the full-size sheet and a part's context."""
    ctx, page, errors = _open(browser, page_url, DESKTOP)
    page.locator("#tab-sheets").click()
    page.locator(".open-sheet").first.click()
    expect(page.locator("#dtitle")).to_have_text("Sheet sheet1 · sheet1.png")
    box = page.locator("#view path.part").first.bounding_box()
    # The outline's inside is clickable too (a near-transparent fill): click its middle.
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    expect(page.locator("#dtitle")).not_to_have_text(re.compile(r"^Sheet "))
    first = page.locator("#dtitle").text_content()
    page.locator("#whole").click()
    other = page.locator("#view g.others path").first.bounding_box()
    page.mouse.click(other["x"] + other["width"] / 2, other["y"] + other["height"] / 2)
    expect(page.locator("#dtitle")).not_to_have_text(first)
    assert errors == []
    ctx.close()
