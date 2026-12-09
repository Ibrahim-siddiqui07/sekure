import itertools

import pytest

from sekure.ui import browser as uib
from sekure.ui import capture as cap
from sekure.ui import inspector, lines
from sekure.ui.match import Region

from .canned import element, reply
from .linepages import BANDS, DIVIDERS, page

C = [255, 255, 255, 0.078]


def region(details: list[dict]) -> dict:
    """A 400x200 region at (100, 50) on #212121, with `details` (x, y relative to the region) inside it."""
    els = [element(0, -1, w=800, h=400, bg=[24, 24, 24, 1], eb=[24, 24, 24]),
           element(1, 0, x=100, y=50, w=400, h=200, bg=[33, 33, 33, 1], eb=[33, 33, 33])]
    for k, over in enumerate(details):
        over = dict(over)
        over["x"] = over.get("x", 0) + 100
        over["y"] = over.get("y", 0) + 50
        els.append(element(2 + k, over.pop("p", 1), **{"d": 2, "eb": [33, 33, 33], **over}))
    return cap.sanitize(reply(els, width=800, height=400))


def side(k: int, width: float = 1, colour=C) -> list:
    out = [[0, 0, 0, 0, 0] for _ in range(4)]
    out[k] = [width, *colour]
    return out


HEAD = dict(w=400, h=49)
BODY = dict(y=49, w=400, h=80)


def test_segments_from_border_sides_shadows_and_thin_boxes():
    found = lines.segments(region([dict(HEAD, sd=side(2)), dict(BODY, sl=[[0, 1, 0, 0, *C, 1]]),
                                   dict(y=140, w=300, h=40, sl=[[0, 1, 0, 0, *C, 0]]),
                                   dict(x=20, y=190, w=200, h=1, bg=C), dict(x=380, y=0, w=1, h=10, bg=C)]), 1)
    got = sorted((s["src"], s["o"], s["pos"], s["a"], s["b"], s["w"]) for s in found)
    assert got == [("border", "h", 48.5, 0, 400, 1), ("box", "h", 190.5, 20, 220, 1),
                   ("shadow", "h", 49.5, 0, 400, 1), ("shadow", "h", 180.5, 0, 300, 1)]
    seen = {s["src"]: s["rgb"] for s in found}
    assert seen["border"] == [50, 50, 50]   # white at 7.8% over #212121, as seen


def test_rings_draw_four_edges_and_older_captures_assume_four_sides():
    ring = lines.segments(region([dict(x=10, y=10, w=100, h=60, sl=[[0, 0, 0, 1, *C, 1]])]), 1)
    assert sorted(s["side"] for s in ring) == [0, 1, 2, 3]
    old = region([dict(x=10, y=10, w=100, h=60)])
    del old["els"][2]["sd"]
    old["els"][2].update(bw=1, bc=C)
    assert len(lines.segments(old, 1)) == 4


def test_a_line_drawn_another_way_still_matches():
    ref = lines.segments(region([dict(HEAD, sd=side(2)), BODY]), 1)
    master = lines.segments(region([HEAD, dict(BODY, sl=[[0, 1, 0, 0, *C, 1]])]), 1)
    assert [m is not None for _, m in lines.pair(ref, master, (400, 200), (400, 200))] == [True]
    far = lines.segments(region([HEAD, dict(BODY, y=80, sl=[[0, 1, 0, 0, *C, 1]])]), 1)
    assert [m for _, m in lines.pair(ref, far, (400, 200), (400, 200))] == [None]
    short = lines.segments(region([HEAD, dict(BODY, w=200, sl=[[0, 1, 0, 0, *C, 1]])]), 1)
    assert [m for _, m in lines.pair(ref, short, (400, 200), (400, 200))] == [None]


def test_dom_findings_name_missing_and_wrong_lines_and_trust_the_pixels():
    ref = region([dict(HEAD, sd=side(2)), BODY])
    master = region([HEAD, BODY])
    master["refs"] = {"card": 1}
    found = lines.dom_findings("card (e1)", "card", ref, 1, master, 1, ({}, {}), {2: 2})
    assert len(found) == 1 and "edge missing: horizontal 400 px at y=48" in found[0]
    assert '[data-ref="card"] > :nth-child(1) { border-bottom: 1px solid #323232 }' in found[0]
    pixel = [{"o": "h", "pos": 48.5, "a": 0, "b": 400, "sign": 1, "contrast": 17, "w": 1}]
    assert lines.dom_findings("card (e1)", "card", ref, 1, master, 1, ({}, {}), {}, pixel) == []
    grey = region([dict(HEAD, sd=side(2, 1, [255, 255, 255, 0.3])), BODY])
    grey["refs"] = {"card": 1}
    found = lines.dom_findings("card (e1)", "card", ref, 1, grey, 1, ({}, {}), {})
    assert len(found) == 1 and "edge colour" in found[0] and "want #323232" in found[0]


def test_structure_findings_need_place_sign_and_contrast():
    up = {"o": "h", "pos": 48, "a": 0, "b": 400, "sign": 1, "contrast": 17, "w": 1}
    down = dict(up, pos=49, sign=-1)
    r = [up, down]   # a 1 px lighter line: two opposite edges
    assert lines.structure_findings("card", r, [dict(up, pos=48.5), dict(down, pos=49.5)], (400, 200), (400, 200)) == []
    missing = lines.structure_findings("card", r, [], (400, 200), (400, 200))
    assert len(missing) == 1 and "structure missing: 1px lighter line, horizontal 400 px at y=48" in missing[0]
    half = lines.structure_findings("card", r, [dict(down, pos=49.5)], (400, 200), (400, 200))
    assert len(half) == 1 and "structure missing: edge" in half[0]
    flipped = lines.structure_findings("card", [up], [dict(up, sign=-1)], (400, 200), (400, 200))
    assert "structure missing" in flipped[0]
    weak = lines.structure_findings("card", [up], [dict(up, contrast=8)], (400, 200), (400, 200))
    assert "structure contrast" in weak[0] and "have 8 levels, want 17" in weak[0]


def test_collinear_pieces_join():
    a = {"o": "h", "pos": 10, "a": 0, "b": 100, "sign": 1, "contrast": 10, "w": 1}
    joined = lines.merge([a, dict(a, a=105, b=205, contrast=20), dict(a, pos=30)])
    assert sorted((s["pos"], s["a"], s["b"], s["contrast"]) for s in joined) == [(10, 0, 205, 15), (30, 0, 100, 10)]


def test_each_side_is_masked_where_either_side_is():
    r, m = lines.shared_masks([[10, 20, 5, 5]], [[100, 200, 4, 4]], (0, 0), (50, 60))
    assert r == [[10, 20, 5, 5], [50, 140, 4, 4]]
    assert m == [[100, 200, 4, 4], [60, 80, 5, 5]]


def test_structure_reply_is_checked():
    good = [[[0, 48.5, 0, 400, 1, 17, 1]]]
    assert lines.sanitize(good, 1)[0][0]["o"] == "h"
    for bad in ([[[0, 1, 0, 10, 2, 5, 1]]], [[[2, 1, 0, 10, 1, 5, 1]]], [[[0, 1, 0, 10, 1, 300, 1]]], [[[0, 1]]],
                [[[0, 1, 10, 0, 1, 5, 1]]], "x", [[[0, True, 0, 10, 1, 5, 1]]], [[[0, 1, 0, 10, 1, 5, 0]]]):
        with pytest.raises(lines.LinesError):
            lines.sanitize(bad, 1)


# --- rendering fixtures (real browser): every drawing method caught when missing, any method accepted ---------

@pytest.fixture(scope="module")
def shots(tmp_path_factory):
    import os
    import shutil
    import tempfile

    if shutil.which("agent-browser") is None:
        pytest.skip("agent-browser not installed")
    short = tempfile.mkdtemp(prefix="ab", dir="/tmp")
    old = os.environ.get("AGENT_BROWSER_SOCKET_DIR")
    os.environ["AGENT_BROWSER_SOCKET_DIR"] = short
    tmp = tmp_path_factory.mktemp("lines")
    variants = {"plain": page()}
    variants.update({f"divider {k}": page(divider=k) for k in DIVIDERS})
    variants.update({f"band {k}": page(band=k) for k in BANDS})
    session = uib.Session()
    session.__enter__()
    caps = {}
    try:
        for name, html in variants.items():
            path = tmp / f"{name.replace(' ', '_').replace(':', '')}.html"
            path.write_text(html)
            session.open(path.as_uri())
            session.reduced_motion()
            caps[name] = cap.capture_width(session, 800, '[data-ref="root"]', tmp, with_refs=True, samples=1,
                                           prefix=path.stem + "-")
        yield session, tmp, caps
    finally:
        session.__exit__(None, None, None)
        shutil.rmtree(short, ignore_errors=True)
        if old is None:
            os.environ.pop("AGENT_BROWSER_SOCKET_DIR", None)
        else:
            os.environ["AGENT_BROWSER_SOCKET_DIR"] = old


def _regions(ref: dict) -> list[Region]:
    return [Region(f"e{cap.node_number(ref, ref['refs'][i])}", cap.node_number(ref, ref["refs"][i]), i, False)
            for i in ("card", "code")]


def _compare(shots, ref_name: str, master_name: str, pixels: bool = True, raw: bool = False) -> dict[str, list[str]]:
    from pathlib import Path

    session, tmp, caps = shots
    ref, master = caps[ref_name], caps[master_name]
    found, _, record = lines.check_width(session, tmp, Path(ref["shot"]), Path(master["shot"]), ref, master,
                                         _regions(ref), pixels=pixels)
    if raw:   # the pixel check on its own, before a DOM finding of the same line replaces it in the report
        def size(c, i):
            return c["els"][c["refs"][i]]["w"], c["els"][c["refs"][i]]["h"]
        return {i: lines.structure_findings(i, r["reference"], r["master"], size(ref, i), size(master, i))
                for i, r in record.items()}
    out: dict[str, list[str]] = {"card": [], "code": []}
    for f in found:
        out[f.split(" ")[0]].append(f)
    for ident in ("card", "code"):   # the element and box checks (backgrounds, unpaired painted boxes)
        diffs = inspector.region_diffs(ident, ref, ref["refs"][ident], master, master["refs"][ident])["diffs"]
        out[ident] += [inspector.finding(d) for d in diffs if d["prop"] in ("background-color", "box")]
    return out


DOM_BLIND = {"divider gradient", "band gradient"}


@pytest.mark.parametrize("variant", [f"divider {k}" for k in DIVIDERS] + [f"band {k}" for k in BANDS])
def test_real_each_drawing_method_is_caught_when_the_master_lacks_it(shots, variant):
    where = "card" if variant.startswith("divider") else "code"
    pixels = _compare(shots, variant, "plain", raw=True)
    assert any("structure missing" in f for f in pixels[where]), pixels
    assert _compare(shots, variant, "plain")[where]   # reported once, by whichever check names it best
    dom = _compare(shots, variant, "plain", pixels=False)[where]
    if variant in DOM_BLIND:
        assert dom == []
    else:
        assert dom, f"{variant}: the DOM checks should see it"


def test_real_a_divider_drawn_any_way_matches_one_drawn_any_other_way(shots):
    bad = {}
    for a, b in itertools.permutations(DIVIDERS, 2):
        found = _compare(shots, f"divider {a}", f"divider {b}")["card"]
        if found:
            bad[(a, b)] = found
    assert bad == {}


def test_real_a_band_drawn_any_way_matches_in_pixels(shots):
    bad = {}
    for a, b in itertools.permutations(BANDS, 2):
        found = [f for f in _compare(shots, f"band {a}", f"band {b}")["code"] if "structure" in f or "edge" in f]
        if found:
            bad[(a, b)] = found
    assert bad == {}
    assert _compare(shots, "band background", "band ::before")["code"] == []


def test_real_identical_pages_have_no_line_findings(shots):
    for name in ("plain", "divider border", "band background"):
        assert _compare(shots, name, name) == {"card": [], "code": []}
