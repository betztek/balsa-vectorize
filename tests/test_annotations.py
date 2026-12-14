"""Owner's review marks (docs/REVIEW-PAGE.md H): the page's coordinate maps, and reading
an exported annotations file back against the plan."""

import json
import re

import numpy as np
import pytest
import yaml

from balsa_vectorize.annotations import AnnotationError, apply_verdicts, read
from balsa_vectorize.metrics import contour_error
from balsa_vectorize.part import outline_polyline
from balsa_vectorize.review import build_page
from balsa_vectorize.synth import write_sample_sheet


def _data(page):
    return json.loads(re.search(
        r'<script id="data" type="application/json">(.*?)</script>', page.read_text(), re.DOTALL
    ).group(1))


@pytest.fixture
def built(tmp_path):
    out = write_sample_sheet(tmp_path / "plan")
    report = build_page(out["plan"], tmp_path / "site")
    from pathlib import Path

    return out, _data(Path(report["page"]))


def _apply(m, pts):
    m = np.asarray(m)
    return np.asarray(pts) @ m[:, :2].T + m[:, 2]


def test_page_maps_marks_to_part_mm_and_sheet_units(built):
    out, data = built
    plan = yaml.safe_load(out["plan"].read_text())
    parts = {p.stem: json.loads(p.read_text()) for p in out["parts"]}
    for p in data["parts"]:
        part = parts[p["id"]]
        truth = outline_polyline(part, plan)
        # Crop px -> part mm lands on the part's own outline.
        assert contour_error(_apply(p["to_part"], p["outline"]), truth)["max_mm"] < 0.01
        # Crop px -> sheet units, then the part's stored sheet transform: the same mm.
        via_sheet = _apply(part["provenance"]["transform"], _apply(p["to_sheet"], p["outline"]))
        assert np.abs(via_sheet - _apply(p["to_part"], p["outline"])).max() < 1e-4
    (s,) = data["sheets"]
    for q in s["parts"]:
        part = parts[q["id"]]
        mm = _apply(part["provenance"]["transform"], _apply(s["to_sheet"], q["pts"]))
        assert contour_error(mm, outline_polyline(part, plan))["max_mm"] < 0.05


def _doc(data, **extra):
    doc = {"format": "bv-review-annotations", "version": 1,
           "plan": {"id": data["plan"]["id"]}, "build": dict(data["build"]),
           "annotations": [], "verdicts": {}}
    doc.update(extra)
    return doc


def test_missing_box_becomes_a_region_and_the_rest_issues(built, tmp_path):
    out, data = built
    hashes = {p["id"]: p["hash"] for p in data["parts"]}
    doc = _doc(data, annotations=[
        {"id": 1, "kind": "missing", "text": "W7", "sheet": "sheet1",
         "at": {"box": [900, 40, 700, 300]}},
        {"id": 2, "kind": "outline", "text": "nose too blunt", "sheet": "sheet1", "part": "r1",
         "at": {"point": [120.5, 80.25]}, "part_mm": {"point": [3.0, 1.5]}},
        {"id": 3, "kind": "missing", "text": "", "sheet": "sheet1", "at": {"point": [5, 5]}},
    ], verdicts={"r1": {"verdict": "approve", "part_hash": hashes["r1"], "date": "2026-12-14"},
                 "f1": {"verdict": "reject", "note": "hole off", "part_hash": hashes["f1"]}})
    f = tmp_path / "notes.json"
    f.write_text(json.dumps(doc))
    r = read(f, out["plan"])
    assert r["build"]["same"] is True and r["warnings"] == []
    (region,) = r["regions"]
    assert region["box_px"] == [700, 40, 900, 300]  # normalised to u0 < u1
    assert region["label"] == "W7" and region["sheet"] == "sheet1"
    assert [i["id"] for i in r["issues"]] == [2, 3]
    assert r["issues"][0]["part_mm"] == {"point": [3.0, 1.5]}
    assert "needs" in r["issues"][1]  # a missing part marked with a pin only
    assert {v["part"]: v["part_unchanged"] for v in r["verdicts"]} == {"r1": True, "f1": True}

    done = apply_verdicts(r, out["plan"].parent / "parts", today="2026-12-15")
    assert sorted(done["changed"]) == ["f1", "r1"]
    r1 = json.loads((out["plan"].parent / "parts" / "r1.json").read_text())
    f1 = json.loads((out["plan"].parent / "parts" / "f1.json").read_text())
    assert r1["status"] == "approved" and "approved (owner, 2026-12-14)" in r1["flags"]
    assert f1["status"] == "traced" and "rejected (owner, 2026-12-15): hole off" in f1["flags"]


def test_a_verdict_on_a_changed_part_is_not_applied(built, tmp_path):
    out, data = built
    hashes = {p["id"]: p["hash"] for p in data["parts"]}
    doc = _doc(data, verdicts={"r1": {"verdict": "approve", "part_hash": hashes["r1"]}})
    f = tmp_path / "notes.json"
    f.write_text(json.dumps(doc))
    path = out["plan"].parent / "parts" / "r1.json"
    part = json.loads(path.read_text())
    part["flags"].append("re-traced")
    path.write_text(json.dumps(part))
    r = read(f, out["plan"])
    assert r["build"]["same"] is False and r["warnings"]
    assert r["verdicts"][0]["part_unchanged"] is False
    done = apply_verdicts(r, out["plan"].parent / "parts")
    assert done["changed"] == [] and done["skipped"][0]["part"] == "r1"
    assert json.loads(path.read_text())["status"] == "generated"


def test_a_file_for_another_plan_is_refused(built, tmp_path):
    out, data = built
    doc = _doc(data)
    doc["plan"]["id"] = "some-other-plan"
    f = tmp_path / "notes.json"
    f.write_text(json.dumps(doc))
    with pytest.raises(AnnotationError, match="some-other-plan"):
        read(f, out["plan"])


def test_cli_reads_and_applies(built, tmp_path, capsys):
    from balsa_vectorize.cli import main

    out, data = built
    hashes = {p["id"]: p["hash"] for p in data["parts"]}
    f = tmp_path / "notes.json"
    f.write_text(json.dumps(_doc(data, verdicts={
        "r1": {"verdict": "approve", "part_hash": hashes["r1"], "date": "2026-12-14"}})))
    assert main(["annotations", str(f), "--plan", str(out["plan"])]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["verdicts"][0]["part"] == "r1" and "applied" not in report
    r1 = out["plan"].parent / "parts" / "r1.json"
    assert json.loads(r1.read_text())["status"] == "generated"  # not without --apply
    assert main(["annotations", str(f), "--plan", str(out["plan"]), "--apply"]) == 0
    assert json.loads(capsys.readouterr().out)["applied"]["changed"] == ["r1"]
    assert json.loads(r1.read_text())["status"] == "approved"
