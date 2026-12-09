"""The mutation harness (evals/ui_mutation.py): candidates, sampling, injection and catch counting."""
from evals import ui_mutation as mut
from sekure.ui import capture as cap
from sekure.ui import match
from sekure.ui.tokens import delta_e

from .canned import element, reply

MANIFEST = match.load_manifest({"regions": [{"ref": "e1", "id": "card"}]})
LINE = [255, 255, 255, 0.08]


def card() -> dict:
    els = [
        element(0, -1, w=800, h=400),
        element(1, 0, x=100, y=50, w=400, h=240, bg=[33, 33, 33, 1]),
        element(2, 1, d=2, x=120, y=70, w=360, h=40, sd=[[0, 0, 0, 0, 0], [0, 0, 0, 0, 0], [1, *LINE], [0, 0, 0, 0, 0]]),
        element(3, 1, d=2, x=100, y=130, w=400, h=22, bg=[48, 48, 48, 1]),                       # a band
        element(4, 1, d=2, x=120, y=170, w=120, h=40, sl=[[0, 0, 0, 1, *LINE, 1]]),            # a ring
        element(5, 1, d=2, x=120, y=220, w=200, h=20, t=1, c=[200, 200, 200, 1], fw=400),      # text
        element(6, 1, d=2, x=300, y=170, w=120, h=60, bg=[10, 10, 10, 1]),                       # a tile
    ]
    return cap.sanitize(reply(els, width=800, height=400, refs={"card": 1}), with_refs=True)


def test_nudge_moves_a_colour_by_delta_e_5():
    for rgb in ([33, 33, 33], [240, 240, 240], [232, 96, 42]):
        moved = mut.nudge(rgb)
        value = tuple(int(moved[k:k + 2], 16) for k in (1, 3, 5))
        assert 5 <= delta_e(value, tuple(rgb)) < 6.5


def test_candidates_cover_every_kind_with_a_rule():
    found = mut.candidates(card(), MANIFEST)
    by = {k: [(m["el"], m["rule"]) for m in v] for k, v in found.items()}
    assert (2, '[data-ref="card"] > :nth-child(1) { border-bottom-color: transparent !important; }') in by["divider"]
    assert [el for el, _ in by["band"]] == [3]
    assert (4, '[data-ref="card"] > :nth-child(3) { box-shadow: none !important; }') in by["border"]
    assert [el for el, _ in by["background"]] == [6]
    assert {el for el, _ in by["fill colour"]} == {3, 6}
    assert [el for el, _ in by["text colour"]] == [5] and by["weight"] == [(5, by["weight"][0][1])]
    assert "font-weight: 500" in by["weight"][0][1]
    assert 1 not in {el for el, _ in by["shift"]} and {5, 6} <= {el for el, _ in by["shift"]}
    assert all(m["chain"] == ["card"] for v in found.values() for m in v)


def test_sample_keeps_every_divider_and_band_and_is_repeatable():
    found = mut.candidates(card(), MANIFEST)
    one = mut.sample(found, 1, seed=3)
    assert [m["kind"] for m in one].count("divider") == len(found["divider"])
    assert [m["kind"] for m in one].count("fill colour") == 1
    assert one == mut.sample(found, 1, seed=3)


def test_inject_adds_the_rule_to_a_copy(tmp_path):
    src = tmp_path / "m"
    src.mkdir()
    (src / "master.html").write_text("<html><head><link rel=stylesheet href=master.css></head><body></body></html>")
    (src / "master.css").write_text("body{}")
    page = mut.inject(src / "master.html", tmp_path / "out", ".a { color: red; }")
    assert "<style>.a { color: red; }</style></head>" in page.read_text()
    assert (tmp_path / "out" / "master.css").is_file() and "<style>" not in (src / "master.html").read_text()


def test_only_new_findings_in_the_regions_around_the_element_count():
    base = {"match": {"widths": {"800": {"findings": ["card (e1): old"]}}}}
    report = {"match": {"widths": {"800": {"findings": ["card (e1): old", "card (e1): new", "other (e9): new"]}}}}
    assert mut.caught(base, report, ["card"]) == ["800px card (e1): new"]
    assert mut.caught(base, report, ["inner"]) == []


def test_rates_count_only_mutations_that_changed_pixels():
    results = [{"kind": "band", "changed": True, "caught": True}, {"kind": "band", "changed": False, "caught": False},
               {"kind": "shift", "changed": True, "caught": False}]
    table = mut.rates(results)
    assert table["band"] == {"tried": 1, "caught": 1, "rate": 100.0}
    assert table["overall"] == {"tried": 2, "caught": 1, "rate": 50.0}
