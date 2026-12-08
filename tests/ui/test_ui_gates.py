import pytest

from sekure.ui import capture as cap
from sekure.ui import gates

from .canned import element, reply, section

GOOD_CSS = """:root{--c-1:#111;--c-2:#fff;--s-1:16px;--t-1:18px}
main{color:var(--c-1);background:var(--c-2);padding:var(--s-1) 0;margin:0 auto;font-size:var(--t-1);
  border:1px solid var(--c-1);width:100%;max-width:1200px}
a:focus-visible{outline:2px solid var(--c-1)}
.card{transition:transform .2s}
@media (prefers-reduced-motion: reduce){.card{transition:none}}
"""
GOOD_HTML = """<!doctype html>
<html lang="en"><head><link rel="stylesheet" href="master.css"></head>
<body><main data-ref="root"><h1>Title</h1><img src="a.png" alt="">
<label for="e">Email</label><input id="e" type="email"><label>Name <input type="text"></label>
<input type="submit" value="Go"><select aria-label="Plan"><option>A</option></select></main></body></html>
"""


def write_master(tmp_path, html=GOOD_HTML, sheet=GOOD_CSS):
    folder = tmp_path / "m"
    folder.mkdir(exist_ok=True)
    (folder / "master.css").write_text(sheet)
    page = folder / "master.html"
    page.write_text(html)
    return page


def by_name(result):
    return {g.name: g for g in result}


def test_good_master_passes_every_static_gate(tmp_path):
    result = by_name(gates.static_gates(write_master(tmp_path)))
    assert list(result) == ["parse", "tokens", "a11y", "focus", "motion"]
    for gate in result.values():
        assert gate.passed, (gate.name, [f.render() for f in gate.findings])


@pytest.mark.parametrize("decl,expected", [
    ("color:#fff", "literal colour #fff in color"),
    ("background:linear-gradient(red, var(--c-1))", "literal colour red in background"),
    ("box-shadow:0 1px 2px rgb(0 0 0 / .2)", "literal colour rgb() in box-shadow"),
    ("border-color:oklch(0.5 0.1 200)", "literal colour oklch() in border-color"),
    ("margin:12px", "literal 12px in margin"),
    ("padding-inline:1.5rem", "literal 1.5rem in padding-inline"),
    ("gap:2em", "literal 2em in gap"),
    ("font-size:14px", "literal 14px in font-size"),
    ("font:700 18px/1.4 var(--f)", "literal 18px in font"),
    ("padding-top:56.25%", "literal 56.25% in padding-top"),
    ("margin:calc(var(--s-1) + 4px)", "literal 4px in margin"),
    ("color:var(--c, #000)", "literal colour #000 in color"),
])
def test_token_gate_flags_literals(tmp_path, decl, expected):
    page = write_master(tmp_path, sheet=GOOD_CSS + f"\n.x{{{decl}}}\n")
    gate = by_name(gates.static_gates(page))["tokens"]
    assert [f.message for f in gate.findings] == [expected]
    assert gate.findings[0].file == "master.css" and gate.findings[0].line == 8


@pytest.mark.parametrize("decl", [
    "margin:0", "padding:0 auto", "width:100%", "border:1px solid var(--c-1)", "font-family:Red Hat Display",
    "font-weight:700", "line-height:1.5", "--x:#fff", "color:currentColor", "background:transparent",
    "margin:calc(var(--s-1) * 2)", "max-width:1200px", "border-radius:8px", "letter-spacing:-0.02em",
])
def test_token_gate_allows(tmp_path, decl):
    page = write_master(tmp_path, sheet=GOOD_CSS + f"\n.x{{{decl}}}\n")
    assert by_name(gates.static_gates(page))["tokens"].passed


def test_literals_in_style_blocks_and_attributes_have_html_lines(tmp_path):
    html = GOOD_HTML.replace("<h1>Title</h1>", '<h1 style="color:#123">Title</h1>').replace(
        "</head>", "<style>\n.y{\nmargin:3px}</style></head>")
    gate = by_name(gates.static_gates(write_master(tmp_path, html=html)))["tokens"]
    assert sorted((f.file, f.line) for f in gate.findings) == [("master.html", 4), ("master.html", 5)]


def test_keyframes_may_use_literals(tmp_path):
    sheet = GOOD_CSS + "@keyframes k{from{color:#000}to{color:#fff}}"
    assert by_name(gates.static_gates(write_master(tmp_path, sheet=sheet)))["tokens"].passed


def test_parse_gate(tmp_path):
    html = "<html><body><main><div><p>x</span></div><b>open<i id=a></i><i id=a></i></main></body></html>"
    gate = by_name(gates.static_gates(write_master(tmp_path, html=html)))["parse"]
    messages = {f.message for f in gate.findings}
    assert messages == {"missing <!doctype html>", "stray </span>", "<p> is not closed", "<b> is not closed",
                        "duplicate id 'a'"}


def test_parse_gate_reports_css_errors_and_bad_links(tmp_path):
    html = GOOD_HTML.replace("</head>", '<link rel="stylesheet" href="https://cdn.invalid/x.css">'
                             '<link rel="stylesheet" href="../escape.css"><link rel="stylesheet" href="gone.css">'
                             "</head>")
    (tmp_path / "escape.css").write_text("a{}")
    page = write_master(tmp_path, html=html, sheet=GOOD_CSS + "a{color red}")
    messages = [f.message for f in by_name(gates.static_gates(page))["parse"].findings]
    assert any("not a local file" in m for m in messages)
    assert any("outside the master's folder" in m for m in messages)
    assert any("not found" in m for m in messages)
    assert "CSS: expected ':' after color" in messages


def test_a11y_gate(tmp_path):
    html = ("<!doctype html><html><body><div><img src=x><input id=q type=text><textarea></textarea>"
            "<input type=hidden><label for=q>Q</label><input id=z></div></body></html>")
    gate = by_name(gates.static_gates(write_master(tmp_path, html=html)))["a11y"]
    assert sorted(f.message for f in gate.findings) == [
        "<img> without alt", "form control without a label", "form control without a label", "no <main> landmark"]


def test_focus_and_motion_gates(tmp_path):
    sheet = ":root{--d:.2s}.a{animation:spin 1s infinite}.b:focus{outline:0}"
    result = by_name(gates.static_gates(write_master(tmp_path, sheet=sheet)))
    assert [f.message for f in result["focus"].findings] == ["no :focus-visible style"]
    assert result["motion"].findings[0].message.startswith("animation/transition without")
    calm = ":root{--d:0}.a{transition:none}.b{animation-duration:0s}.c:focus-visible{outline:0}"
    result = by_name(gates.static_gates(write_master(tmp_path, sheet=calm)))
    assert result["motion"].passed and result["focus"].passed


def test_missing_master(tmp_path):
    with pytest.raises(FileNotFoundError):
        gates.static_gates(tmp_path / "nope.html")


def test_contrast_ratio_matches_wcag():
    assert gates.contrast_ratio([0, 0, 0, 1], [255, 255, 255]) == pytest.approx(21.0)
    assert gates.contrast_ratio([119, 119, 119, 1], [255, 255, 255]) == pytest.approx(4.48, abs=0.01)
    assert gates.contrast_ratio([0, 0, 0, 0], [255, 255, 255]) == pytest.approx(1.0)


def test_capture_gates_overflow_and_contrast():
    els = [element(0, -1),
           element(1, 0, t=1, c=[150, 150, 150, 1], eb=[255, 255, 255], fs=16),
           element(2, 0, t=1, c=[150, 150, 150, 1], eb=[255, 255, 255], fs=28),
           element(3, 0, t=1, c=[118, 118, 118, 1], eb=[255, 255, 255], fs=19, fw=700),
           element(4, 0, t=1, c=[250, 250, 250, 1], eb=[255, 255, 255], bi=1),
           element(5, 0, t=1, c=[250, 250, 250, 1], eb=[255, 255, 255], v=0)]
    caps = {"390": cap.sanitize(reply(els, width=390, sw=420, refs={"title": 1}), with_refs=True),
            "1440": cap.sanitize(reply(els[:1], width=1440))}
    result = by_name(gates.capture_gates("master.html", caps))
    assert [f.message for f in result["overflow"].findings] == ["390px: page scrolls sideways (420 > 390)"]
    assert [f.message for f in result["contrast"].findings] == ["390px: e1 (title) contrast 2.96 < 4.5",
                                                                "390px: e2 contrast 2.96 < 3.0"]
    assert result["contrast"].notes == ["390px: e4 text over an image or gradient, contrast not checked"]


def test_ref_name_walks_up_to_the_nearest_ref():
    data = cap.sanitize(section(refs=True), with_refs=True)
    data["els"].append({**data["els"][3], "i": 6, "p": 3})
    assert gates.ref_name(data, 6) == "e6 (in card-1)"
    assert gates.ref_name(data, 3) == "e3 (card-1)"


def test_gate_dict_shape():
    gate = gates.Gate("x", [gates.Finding("f", 2, "m")], ["n"])
    assert gate.to_dict() == {"name": "x", "passed": False, "findings": [{"file": "f", "line": 2, "message": "m"}],
                              "notes": ["n"]}
    assert gates.Finding("f", 0, "m").render() == "f: m"


def test_parser_internal_errors_become_a_parse_finding(monkeypatch):
    """Python 3.11.0's html.parser raises AssertionError on input like '<![<![': never crash, report it."""
    parser = gates.parse_master("<!doctype html><main><![<![<![", "m.html")   # must not raise on any version
    assert parser is not None

    def broken(self, data):
        raise AssertionError("expected name token")

    monkeypatch.setattr(gates._MasterParser, "feed", broken)
    parser = gates.parse_master("<!doctype html><main></main>", "m.html")
    assert any("could not be parsed" in f.message for f in parser.parse)


def test_old_html_parser_refuses_large_html_with_a_clear_message(monkeypatch, tmp_path):
    """Python 3.11.0-3.11.13, 3.12.0-3.12.11 and 3.13.0-3.13.5 have a quadratic html.parser (measured)."""
    page = tmp_path / "m.html"
    page.write_text("<!doctype html><main>" + "<p>x</p>" * (17 * 1024 // 8) + "</main>")
    monkeypatch.setattr(gates, "QUADRATIC_PARSER", True)
    parse = next(g for g in gates.static_gates(page) if g.name == "parse")
    assert len(parse.findings) == 1 and "over 16 KB" in parse.findings[0].message
    small = tmp_path / "s.html"
    small.write_text("<!doctype html><main>" + "<p>x</p>" * (15 * 1024 // 8) + "</main>")
    assert next(g for g in gates.static_gates(small) if g.name == "parse").findings == []
    assert "quadratic" in parse.findings[0].message and "3.11.14" in parse.findings[0].message
    monkeypatch.setattr(gates, "QUADRATIC_PARSER", False)
    assert next(g for g in gates.static_gates(page) if g.name == "parse").findings == []


def test_quadratic_parser_versions():
    assert gates.quadratic_parser((3, 11, 0)) and gates.quadratic_parser((3, 11, 13))
    assert not gates.quadratic_parser((3, 11, 14)) and not gates.quadratic_parser((3, 12, 12))
    assert gates.quadratic_parser((3, 12, 11)) and gates.quadratic_parser((3, 13, 5))
    assert not gates.quadratic_parser((3, 13, 6)) and not gates.quadratic_parser((3, 14, 0))
