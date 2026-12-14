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


def _plan_dir(page_url):
    """The synthetic plan behind the module's page: <tmp>/plan next to <tmp>/site."""
    return Path(page_url.removeprefix("file://")).parent.parent / "plan"


def test_marks_and_verdicts_export_and_read_back(browser, page_url, tmp_path):
    """Box a part on the full-size sheet as missing, pin a part, approve it, export: the
    file reads back with `bv annotations`, the box around the part's place on the sheet."""
    import json

    import numpy as np
    import yaml

    from balsa_vectorize.annotations import read
    from balsa_vectorize.part import outline_polyline

    ctx, page, errors = _open(browser, page_url, DESKTOP)
    page.evaluate("localStorage.clear()")
    page.reload()
    page.locator("#tab-sheets").click()
    page.locator(".open-sheet").first.click()
    page.locator("#annotate").click()
    target = page.locator("#view path.part").nth(1)  # parts are drawn in id order: f1, r1
    # The outline's own box (Playwright's bounding_box adds the stroke).
    box = target.evaluate(
        "e => { const r = e.getBoundingClientRect();"
        " return {x: r.left, y: r.top, width: r.width, height: r.height}; }")
    page.mouse.move(box["x"], box["y"])
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=4)
    page.mouse.move(box["x"] + box["width"], box["y"] + box["height"], steps=4)
    page.mouse.up()
    expect(page.locator("#annform")).to_be_visible()
    expect(page.locator("#annkind")).to_have_value("missing")
    page.locator("#anntext").fill("R1 again")
    page.locator("#annsave").click()
    expect(page.locator("#view .note")).to_have_count(1)
    expect(page.locator("#dtitle")).to_have_text("Sheet sheet1 · sheet1.png")  # annotating didn't navigate

    # A part: pin it, approve it.
    page.locator("#annotate").click()  # off, so a click opens the part
    page.locator("#view path.part").nth(1).dispatch_event("click")
    expect(page.locator("#dtitle")).to_have_text("R1 · r1")
    page.locator("#annotate").click()
    stage = page.locator("#view").bounding_box()
    page.mouse.click(stage["x"] + stage["width"] / 2, stage["y"] + stage["height"] / 2)
    page.locator("#annkind").select_option("note")
    page.locator("#anntext").fill("check the nose")
    page.locator("#annsave").click()
    page.locator(".verdict .approve").click()
    expect(page.locator(".verdict .approve.on")).to_have_count(1)

    # Kept across a reload.
    page.reload()
    expect(page.locator("#notecount")).to_have_text("2 marks, 1 verdict")

    with page.expect_download() as dl:
        page.locator("#export").click()
    f = tmp_path / "notes.json"
    dl.value.save_as(f)
    assert errors == []
    ctx.close()

    plan_path = _plan_dir(page_url) / "plan.yaml"
    r = read(f, plan_path)
    assert r["build"]["same"] and r["warnings"] == []
    (region,) = r["regions"]
    assert region["label"] == "R1 again"
    # The box sits on R1's place on the sheet: its outline in sheet px, from the part's
    # stored transform (the generator's), to within a few px (the screen's resolution).
    plan = yaml.safe_load(plan_path.read_text())
    part = json.loads((plan_path.parent / "parts" / "r1.json").read_text())
    m = np.asarray(part["provenance"]["transform"])
    inv = np.linalg.inv(m[:, :2])
    px = (np.asarray(outline_polyline(part, plan)) - m[:, 2]) @ inv.T
    expected = [*px.min(axis=0), *px.max(axis=0)]
    assert np.abs(np.asarray(region["box_px"]) - expected).max() < 8
    (note,) = r["issues"]
    assert note["kind"] == "note" and note["part"] == "r1"
    # The pin's part mm and sheet px are the same point.
    sheet_px = np.asarray(note["point"])
    assert np.allclose(m[:, :2] @ sheet_px + m[:, 2], note["part_mm"]["point"], atol=1e-3)
    assert r["verdicts"][0]["verdict"] == "approve" and r["verdicts"][0]["part_unchanged"]
