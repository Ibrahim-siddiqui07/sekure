from pathlib import Path
import json

import pytest

from sekure import cli
from sekure.ui import capture as cap
from sekure.ui import check as uck

from .canned import section
from .conftest import FakeFontServer
from .fakes import FakeAgentBrowser
from .test_ui_gates import GOOD_CSS
from .test_ui_match import MANIFEST

MASTER_HTML = """<!doctype html>
<html lang="en"><head><link rel="stylesheet" href="tokens.css"><link rel="stylesheet" href="master.css"></head>
<body><main data-ref="root"><h1 data-ref="title">Plans</h1></main></body></html>
"""
WIDTHS = (1440, 768, 390)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    fake = FakeAgentBrowser(tmp_path, monkeypatch)
    fake.set_captures({str(w): section(width=w) for w in WIDTHS},
                      {str(w): section(width=w, refs=True) for w in WIDTHS})
    return fake


def run_id_from(out):
    return out.split()[1].rstrip(":")


def make_master(tmp_path, manifest=MANIFEST):
    folder = tmp_path / "master"
    folder.mkdir(exist_ok=True)
    (folder / "master.html").write_text(MASTER_HTML)
    (folder / "master.css").write_text(GOOD_CSS)
    (folder / "tokens.css").write_text(":root{}")
    if manifest is not None:
        (folder / "manifest.json").write_text(json.dumps(manifest))
    return folder


def test_capture_tokens_check_end_to_end(fake, tmp_path, capsys, monkeypatch):
    assert cli.main(["ui", "capture", "https://example.invalid/", "--selector", "#pricing"]) == 0
    out = capsys.readouterr().out
    run = run_id_from(out)
    assert "1440px: section 1440x520, 6 elements, 0 unstable, flake [0.0, 0.0]%" in out
    assert "at 1440, 768, 390px" in out and out.index("  768px:") < out.index("  390px:")
    assert f"next: sekure ui tokens {run}" in out
    folder = make_master(tmp_path)
    server = FakeFontServer()
    monkeypatch.setattr("sekure.ui.fonts._open", server)
    assert cli.main(["ui", "tokens", run, "--out", str(folder)]) == 0
    assert (folder / "tokens.css").read_text().startswith("/* Generated")
    assert "@font-face" in (folder / "tokens.css").read_text()
    assert "font: Inter (OFL-1.1): weights 400, 700" in capsys.readouterr().out
    capsys.readouterr()
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run]) == 0
    out = capsys.readouterr().out
    assert f"round 1/5, run {run}: PASS" in out
    assert "gates: parse ok | tokens ok | a11y ok | focus ok | motion ok | overflow ok | contrast ok" in out
    assert "match: score 100/100" in out
    report = json.loads((cap.run_dir(run) / "rounds" / "01" / "report.json").read_text())
    assert report["passed"] and set(report["images"]) == {"1440", "768", "390"}
    stored = json.loads((cap.run_dir(run) / "rounds" / "01" / "master-capture.json").read_text())
    assert stored["widths"]["1440"]["refs"]["card-1"] == 3
    for path in report["images"].values():
        assert path.startswith(str(cap.run_dir(run))) and path.endswith(".png")
    compare = (cap.run_dir(run) / "rounds" / "01" / "compare-390.html").read_text()
    assert "reference 390px" in compare and (cap.run_dir(run) / "ref" / "390.png").as_uri() in compare
    assert report["ssim"]["1440"]["card-1"] == {"ssim": 0.97, "gated": True}
    assert "zoom-1440-card-1.png" in [Path(z).name for z in report["zooms"]["1440"]]   # every region at 1440
    assert "zoomed crops (2x, reference left):" in out
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["round"] == 2


def test_check_fails_a_region_that_looks_different(fake, tmp_path, capsys, monkeypatch):
    fake.set_captures({str(w): section(width=w) for w in WIDTHS}, {str(w): section(width=w, refs=True) for w in WIDTHS})
    run = cap.capture("https://example.invalid/", "#s")
    folder = make_master(tmp_path)
    fake.env("FAKE_AB_SSIM", "0.4")
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run]) == 1
    out = capsys.readouterr().out
    assert "card-1 (e3): looks different from the reference (SSIM 0.40, limit 0.7)" in out
    assert "title (e1): text-only region, SSIM 0.40 (reported, not gated)" in out


def test_check_fails_with_exit_1_and_lists_findings(fake, tmp_path, capsys):
    fake.set_captures({str(w): section(width=w) for w in WIDTHS},
                      {str(w): section(width=w, refs=True, shift=80) for w in WIDTHS})
    run = cap.capture("https://example.invalid/", "#s")
    folder = make_master(tmp_path)
    (folder / "master.css").write_text(GOOD_CSS + ".z{margin:7px}")
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run]) == 1
    out = capsys.readouterr().out
    assert ": FAIL" in out and "tokens FAIL (1)" in out and "master.css:7: literal 7px in margin" in out
    assert "card-1 (e3): position off by 5.6% / 80px (limits 2%, 16px)" in out


def test_check_counts_findings_by_kind_and_raises_the_round_limit_for_large_sections(fake, tmp_path, capsys):
    fake.set_captures({str(w): section(width=w) for w in WIDTHS},
                      {str(w): section(width=w, refs=True, shift=80) for w in WIDTHS})
    run = cap.capture("https://example.invalid/", "#s")
    folder = make_master(tmp_path)
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run, "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["limit"] == 5 and report["kinds"]["position"] >= 1
    assert report["kinds"] == {k: v for k, v in report["kinds"].items() if v}
    assert uck.round_limit({"widths": {"1440": {"els": [{}] * 151}}}) == 8
    assert uck.round_limit({"widths": {"1440": {"els": [{}] * 150}, "390": {"els": [{}] * 10}}}) == 5


def test_check_gates_media_colours(fake, tmp_path, capsys):
    from .canned import element, reply

    def caps(refs, media):
        els = [element(0, -1, w=1440, h=520), element(1, 0, x=100, y=50, w=300, h=300, eb=[30, 30, 30]),
               element(2, 1, **{"d": 2, "x": 120, "y": 70, "w": 260, "h": 150, "eb": [30, 30, 30], **media})]
        return {str(w): reply(els, width=w, height=520, refs={"root": 0, "card": 1} if refs else None)
                for w in WIDTHS}
    fake.set_captures(caps(False, {"k": 4, "rp": 1}), caps(True, {"bg": [40, 60, 140, 1], "eb": [40, 60, 140]}))
    run = cap.capture("https://example.invalid/", "#s")
    folder = make_master(tmp_path, manifest={"regions": [{"ref": "e1", "id": "card"}]})
    fake.env("FAKE_AB_PALETTE", "[[[200, 120, 60, 95], [30, 30, 30, 5]], [[40, 60, 140, 100]]]")
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run, "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    found = report["match"]["widths"]["1440"]["findings"]
    assert any(f.startswith("card: media 260x150 at 20,20: reference colour #c8783c (95%)") for f in found)
    assert report["kinds"]["media"] == 3 and report["media"]["1440"][0]["reference"][0]["hex"] == "#c8783c"


def test_check_without_manifest_says_so(fake, tmp_path, capsys):
    run = cap.capture("https://example.invalid/", "#s")
    folder = make_master(tmp_path, manifest=None)
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run]) == 0
    assert "no manifest.json, so no region pairs were compared" in capsys.readouterr().out


def test_master_without_root_is_a_usage_error(fake, tmp_path, capsys):
    fake.set_captures({str(w): section(width=w) for w in WIDTHS}, {"*": {"missing": 1}})
    run = cap.capture("https://example.invalid/", "#s")
    folder = make_master(tmp_path)
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run]) == 2
    assert 'no element with data-ref="root"' in capsys.readouterr().err
    assert fake.commands()[-1] == "close"


@pytest.mark.parametrize("argv,needle", [
    (["ui", "tokens", "../../etc"], "invalid run id"),
    (["ui", "tokens", "20260101-000000-abcdef"], "has no capture"),
    (["ui", "check", "nope.html", "--run", "bad"], "invalid run id"),
])
def test_usage_errors_exit_2(fake, capsys, argv, needle):
    assert cli.main(argv) == 2
    assert needle in capsys.readouterr().err


def test_bad_manifest_exit_2(fake, tmp_path, capsys):
    run = cap.capture("https://example.invalid/", "#s")
    folder = make_master(tmp_path, manifest={"regions": [{"ref": "card", "id": "x"}]})
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run]) == 2
    assert "ref is e<N>" in capsys.readouterr().err


def test_tool_failures_exit_2(fake, capsys):
    fake.env("FAKE_AB_FAIL_CMD", "open")
    assert cli.main(["ui", "capture", "https://example.invalid/"]) == 2
    assert "agent-browser open failed: boom open" in capsys.readouterr().err


def test_missing_agent_browser_exit_2(monkeypatch, capsys):
    monkeypatch.setattr("shutil.which", lambda name: None)
    for argv in (["ui", "capture", "https://x.invalid/"], ["ui", "roots", "https://x.invalid/"],
                 ["ui", "check", "m.html", "--run", "20260101-000000-abcdef"]):
        assert cli.main(argv) == 2
        assert "sekure setup" in capsys.readouterr().err


def test_roots_command(fake, capsys):
    fake.set_roots({"v": 1, "ph": 3000, "roots": [{"path": [1, 4], "x": 0, "y": 2900, "w": 1440, "h": 700}]})
    assert cli.main(["ui", "roots", "https://example.invalid/"]) == 0
    out = capsys.readouterr().out
    assert "r1 (tile 2): y=2900 1440x700  body > :nth-child(1) > :nth-child(4)" in out
    assert "labelled tiles (view the one each section is on):" in out and "roots-2.png" in out
    assert "--run " + run_id_from(out) in out


def test_render_flags_the_round_limit_and_truncates():
    report = {"round": 5, "limit": 5, "run": "r", "passed": False, "seconds": 1.0, "manifest": None,
              "gates": [{"name": "tokens", "passed": False, "notes": ["n1"],
                         "findings": [{"file": "a.css", "line": k, "message": "m"} for k in range(1, 12)]}],
              "match": {"score": 50, "missing_widths": ["390"], "widths": {"1440": {
                  "passed": False, "score": 50, "type": {"reference": [16], "master": [16]},
                  "findings": [f"f{k}" for k in range(10)], "notes": ["moved"]}}},
              "images": {"1440": "/x/compare-1440.png"}}
    text = uck.render(report)
    assert "round limit reached" in text and "+3 more tokens findings" in text and "+2 more in report.json" in text
    assert "390: not captured for the master" in text and "note: n1" in text and "note: moved" in text


def test_ui_check_real_browser(tmp_path, real_ab, capsys):
    """Reference and master are the same local page, so the master must match itself."""
    folder = make_master(tmp_path, manifest={"regions": [{"ref": "e1", "id": "title"}]})
    page = (folder / "master.html").as_uri()
    run = cap.capture(page, '[data-ref="root"]', widths=(800,))
    assert cli.main(["ui", "tokens", run, "--out", str(folder), "--no-font"]) == 0
    capsys.readouterr()
    code = cli.main(["ui", "check", str(folder / "master.html"), "--run", run])
    out = capsys.readouterr().out
    assert code == 0, out
    report = json.loads((cap.run_dir(run) / "rounds" / "01" / "report.json").read_text())
    assert report["match"]["score"] == 100
    png = report["images"]["800"]
    assert open(png, "rb").read(8) == b"\x89PNG\r\n\x1a\n"


def test_tokens_with_an_unknown_forced_font_is_a_usage_error(fake, tmp_path, capsys):
    run = cap.capture("https://example.invalid/", "#s")
    assert cli.main(["ui", "tokens", run, "--no-font", "--font", "Comic Sans MS"]) == 2
    assert "not in the font table" in capsys.readouterr().err
    assert cli.main(["ui", "tokens", run, "--no-font", "--font", "Inter Tight"]) == 0
    assert "Inter Tight (OFL-1.1, forced" in capsys.readouterr().out


def test_font_unavailable_fails_until_the_gap_is_accepted(fake, tmp_path, capsys):
    from sekure.ui import tokens

    odd = {}
    for w in WIDTHS:
        odd[str(w)] = section(width=w)
        odd[str(w)]["ts"] = [[0, 400, 0, 1, 30.0, 0.2265, 0.0948]]   # far wider than any font in the table
    fake.set_captures(odd, {str(w): section(width=w, refs=True) for w in WIDTHS})
    run = cap.capture("https://example.invalid/", "#s")
    folder = make_master(tmp_path)
    tokens.write_tokens(run, None)
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run]) == 1
    out = capsys.readouterr().out
    assert "font: FAIL" in out and "font-unavailable: no available font matches Inter within the limits" in out
    assert "the closest is " in out and "advance -" in out and f"sekure ui tokens {run} --font <family>" in out
    assert "--accept-font-gap" in out
    tokens.write_tokens(run, None, font="Inter")   # the master renders Inter, so its gap is the one to accept
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run, "--accept-font-gap"]) == 0
    out = capsys.readouterr().out
    assert "font: gap accepted by the user (--accept-font-gap)" in out
    report = json.loads(sorted((cap.run_dir(run) / "rounds").glob("*/report.json"))[-1].read_text())
    assert report["font"]["accepted"] and report["font"]["findings"]
    notes = [n for r in report["match"]["widths"].values() for n in r["notes"]]
    assert any(n.startswith("accepted font gap: ") and "narrower" in n for n in notes)



def test_accepting_the_font_gap_only_covers_text_in_the_unfitting_font():
    matched = {"missing_widths": [], "passed": False, "widths": {"1440": {
        "passed": False, "notes": [],
        "findings": ["a (e1) 12px text: type wider than the reference by 20.0% (limit 2%)",
                     "a (e1) 14px text: type heavier than the reference: stem +30% (limit 6%; ink +20%, diagnostic)",
                     "b (e9): type lighter than the reference: stem -9% (limit 6%; ink -6%, diagnostic)"],
        "pairs": [{"id": "a", "ref": "e1", "type": {"12": {"master": {"ff": 1}}, "14": {"master": {"ff": 0}}}},
                  {"id": "b", "ref": "e9", "type": {"12": {"master": {"ff": 1}}}}]}}}
    caps = {"1440": {"fonts": [["Cal Sans UI", "sans-serif"], ["JetBrains Mono", "ui-monospace"]]}}
    uck.accept_font_gap(matched, caps, {"JetBrains Mono"})
    result = matched["widths"]["1440"]
    assert result["findings"] == [
        "a (e1) 14px text: type heavier than the reference: stem +30% (limit 6%; ink +20%, diagnostic)"]
    assert len(result["notes"]) == 2 and all(n.startswith("accepted font gap: ") for n in result["notes"])
    assert not result["passed"] and not matched["passed"]


def test_check_warns_when_the_reference_predates_a_measurement_fix(fake, tmp_path, capsys):
    run = cap.capture("https://example.invalid/", "#pricing")
    folder = make_master(tmp_path)
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run]) == 0
    assert "recapture recommended" not in capsys.readouterr().out
    path = cap.run_dir(run) / "capture.json"
    data = json.loads(path.read_text())
    del data["code"]                                    # captured before capture codes existed
    path.write_text(json.dumps(data))
    assert cli.main(["ui", "check", str(folder / "master.html"), "--run", run]) == 0   # a warning, not a failure
    out = capsys.readouterr().out
    assert "warning: the reference was captured before these measurement fixes" in out
    assert "border width from any side (f73be5f)" in out and "box-shadow rings" in out
    assert "recapture recommended" in out


def test_stale_warning_names_unmeasured_thickness_on_old_schema_references():
    old = {"version": 3, "widths": {"1440": {"els": []}}}
    warning = " ".join(uck.stale_capture(old))
    assert "thickness not measured: recapture" in warning and "schema 3" in warning
    assert "border width from any side (f73be5f)" in warning
    assert "thickness not measured" in " ".join(uck.stale_capture({"version": 3}))
    current = {"version": cap.SCHEMA_VERSION, "code": cap.CAPTURE_CODE, "widths": {"1440": {"els": [], "ts": []}}}
    assert uck.stale_capture(current) == []
