"""Inspector: position pairing of text and boxes, per-element diffs with suggested CSS, inspect and fixlist."""
import json

from sekure.ui import capture as cap
from sekure.ui import inspector

from .canned import element, reply

WHITE, GREY, DARK = [242, 242, 242, 1], [138, 143, 152, 1], [17, 17, 17, 1]


def plan(texts: list[dict], boxes: list[dict] | None = None, refs: bool = False) -> dict:
    """A 320x400 card at (100, 50) on a dark root; texts and boxes are placed relative to the card."""
    els = [element(0, -1, w=800, h=600, bg=list(DARK), eb=DARK[:3]),
           element(1, 0, x=100, y=50, w=320, h=400, bg=[30, 30, 30, 1], eb=[30, 30, 30])]
    for over in (boxes or []) + texts:
        over = dict(over)
        over["x"], over["y"] = over.get("x", 0) + 100, over.get("y", 0) + 50
        over.setdefault("eb", [30, 30, 30])
        els.append(element(len(els), over.pop("p", 1), **{"d": 2, **over}))
    return cap.sanitize(reply(els, width=800, height=600, refs={"root": 0, "plan-2": 1} if refs else None),
                        with_refs=refs)


MONTHLY = dict(x=24, y=20, w=60, h=20, t=1, fs=14, fw=500, c=GREY)
YEARLY = dict(x=100, y=20, w=50, h=20, t=1, fs=14, fw=500, c=WHITE)
PRICE = dict(x=24, y=80, w=80, h=40, t=1, fs=36, fw=600, c=WHITE)
SUFFIX = dict(x=110, y=96, w=30, h=20, t=1, fs=14, fw=400, c=GREY)
BODY = dict(x=24, y=140, w=270, h=60, t=1, fs=16, fw=400, c=[180, 180, 180, 1])
REF = [MONTHLY, YEARLY, PRICE, SUFFIX, BODY]


def diffs(ref_texts, master_texts, ref_boxes=None, master_boxes=None, tokens=None):
    ref, master = plan(ref_texts, ref_boxes), plan(master_texts, master_boxes, refs=True)
    return inspector.region_diffs("plan-2", ref, 1, master, master["refs"]["plan-2"], tokens=tokens)


def test_an_element_moved_inside_its_frame_is_a_placement_diff():
    moved = diffs(REF, [MONTHLY, YEARLY, dict(PRICE, x=30), SUFFIX, BODY])["diffs"]
    assert [(d["prop"], d["have"], d["want"]) for d in moved] == [("placement", "x+6", "x+0")]
    assert inspector.kind(moved[0]) == "position"


def test_placement_is_gated_at_the_widest_width_only():
    from sekure.ui import match
    regions = match.load_manifest({"regions": [{"ref": "e1", "id": "plan-2"}]})
    moved = plan([MONTHLY, YEARLY, dict(PRICE, x=30), SUFFIX, BODY], refs=True)
    out = match.compare({"1440": plan(REF), "390": plan(REF)}, {"1440": moved, "390": moved}, regions)
    assert any("placement x+6" in f for f in out["widths"]["1440"]["findings"])
    assert not any("placement" in f for f in out["widths"]["390"]["findings"])


def test_a_text_under_a_wider_neighbour_nudged_sideways_is_a_placement_diff():
    title = dict(x=24, y=20, w=60, h=20, t=1, fs=14, fw=500, c=WHITE)
    body = dict(x=24, y=48, w=270, h=40, t=1, fs=13, fw=400, c=GREY)
    out = diffs([title, body], [dict(title, w=66), dict(body, x=30)])["diffs"]
    assert [(d["prop"], d["have"]) for d in out] == [("placement", "x+6")]
    assert diffs([title, body], [dict(title, w=53), body])["diffs"] == []


def test_flow_after_wider_content_is_not_a_placement_diff():
    wider = diffs(REF, [dict(MONTHLY, w=70), dict(YEARLY, x=110), PRICE, SUFFIX, BODY])["diffs"]
    assert [d["prop"] for d in wider] == []
    centred = diffs(REF, [MONTHLY, YEARLY, PRICE, SUFFIX, dict(BODY, x=34, w=250)])["diffs"]
    assert [d["prop"] for d in centred] == []


def test_far_pairs_are_not_placement_diffs():
    assert diffs(REF, [MONTHLY, YEARLY, dict(PRICE, y=110), SUFFIX, BODY])["diffs"] == []


def test_inline_and_approximate_boxes_have_no_placement():
    assert diffs(REF, [MONTHLY, YEARLY, dict(PRICE, x=30, ds=2), SUFFIX, BODY])["diffs"] == []
    assert diffs(REF, [MONTHLY, YEARLY, dict(PRICE, x=30, ap=1), SUFFIX, BODY])["diffs"] == []


def test_a_master_control_pairs_with_a_plain_reference_box():
    ring = dict(x=24, y=240, w=200, h=34, sl=[[0, 0, 0, 1, 40, 40, 40, 1, 1]])
    out = diffs(REF, REF, [ring], [dict(ring, k=1, sl=[[0, 0, 0, 1, 40, 40, 40, 1, 0]])])
    assert [p["kind"] for p in out["pairs"] if p["ref"] and p["master"] and p["ref"]["box"][1] == 240] == ["box"]


def test_identical_region_has_no_diffs():
    assert diffs(REF, REF)["diffs"] == []


def test_texts_pair_by_position_not_order():
    # the master has its texts in another DOM order; position pairing still pairs MONTHLY with MONTHLY
    out = diffs(REF, [BODY, SUFFIX, PRICE, YEARLY, MONTHLY])
    assert out["diffs"] == []
    assert len([p for p in out["pairs"] if p["kind"] == "text" and p["ref"] and p["master"]]) == 5


def test_inactive_toggle_label_white_against_grey_fails_with_css():
    out = diffs(REF, [dict(MONTHLY, c=WHITE), YEARLY, PRICE, SUFFIX, BODY],
                tokens={"colors": [{"name": "--color-4", "value": "#8a8f98"}]})
    (d,) = out["diffs"]
    assert (d["prop"], d["have"], d["want"]) == ("color", "#f2f2f2", "#8a8f98")
    assert d["selector"] == '[data-ref="plan-2"] > :nth-child(1)'
    assert d["css"] == '[data-ref="plan-2"] > :nth-child(1) { color: var(--color-4) /* want #8a8f98, have #f2f2f2 */ }'
    assert d["el"] == "text 14px/500 at 24,20" and d["delta"].startswith("ΔE ")


def test_price_suffix_weight_and_size_fail_even_when_line_counts_differ():
    out = diffs(REF, [MONTHLY, YEARLY, PRICE, dict(SUFFIX, fw=600, fs=16, x=112),
                      dict(BODY, h=80), dict(BODY, y=230, h=20)])   # one extra text line
    props = {(d["el"].split(" at ")[0], d["prop"]): (d["have"], d["want"]) for d in out["diffs"]}
    assert props[("text 16px/600", "font-weight")] == ("600", "400")
    assert props[("text 16px/600", "font-size")] == ("16px", "14px")
    assert any(d["prop"] == "text" and d["have"] == "extra" for d in out["diffs"])


def test_body_copy_brightness_is_a_colour_diff():
    out = diffs(REF, [MONTHLY, YEARLY, PRICE, SUFFIX, dict(BODY, c=[236, 236, 236, 1])])
    (d,) = out["diffs"]
    assert d["prop"] == "color" and d["want"] == "#b4b4b4" and d["have"] == "#ececec"


def test_text_colour_is_compared_as_seen_over_its_background():
    translucent = dict(BODY, c=[255, 255, 255, 0.6])   # 60% white over #1e1e1e
    out = diffs([MONTHLY, YEARLY, PRICE, SUFFIX, translucent], REF)
    (d,) = out["diffs"]
    assert d["want"] == "#a5a5a5" and d["have"] == "#b4b4b4"


def test_letter_spacing_is_suggested_in_em():
    out = diffs([dict(MONTHLY, ls=0.28)] + REF[1:], REF)
    (d,) = out["diffs"]
    assert d["prop"] == "letter-spacing" and d["want"] == "0.02em" and d["have"] == "0em"


def test_painted_boxes_compare_background_and_border_colour():
    card = dict(x=12, y=240, w=296, h=120, bg=[40, 40, 44, 1], eb=[40, 40, 44], bw=1, bc=[70, 70, 80, 1])
    out = diffs(REF, REF, [card], [dict(card, bg=[25, 60, 140, 1], eb=[25, 60, 140], bc=[200, 200, 200, 1])])
    props = sorted(d["prop"] for d in out["diffs"])
    assert props == ["background-color", "border-color"]
    bg = next(d for d in out["diffs"] if d["prop"] == "background-color")
    assert (bg["have"], bg["want"]) == ("#193c8c", "#28282c") and bg["el"] == "box 296x120 at 12,240"


def test_font_smoothing_is_one_diff_per_region_aimed_at_the_root():
    out = diffs([dict(t, sm=1) for t in REF], REF)
    (d,) = out["diffs"]
    assert (d["prop"], d["have"], d["want"]) == ("-webkit-font-smoothing", "auto", "antialiased")
    assert d["el"] == "5 of 5 texts" and d["selector"] == '[data-ref="root"]'
    assert d["css"] == ('[data-ref="root"] { -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale '
                        '/* want antialiased, have auto */ }')


def test_unpaired_texts_are_diffs_on_both_sides():
    out = diffs(REF, REF[:4])
    assert [(d["prop"], d["have"]) for d in out["diffs"]] == [("text", "missing")]
    assert out["diffs"][0]["el"] == "text 16px/400 at 24,140"


def test_visually_hidden_text_is_not_paired():
    out = diffs(REF + [dict(BODY, w=1, h=1, c=WHITE)], REF)
    assert out["diffs"] == []


def test_text_under_a_transparent_parent_is_not_paired():
    """A closed menu (opacity 0) keeps its options in the DOM; they are not on screen, so they are not compared."""
    menu = dict(x=24, y=230, w=200, h=90, op=0, v=0)
    option = dict(x=30, y=236, w=60, h=16, t=1, fs=13, fw=400, c=WHITE, p=2, d=3)
    assert diffs(REF, REF, [menu, option])["diffs"] == []
    assert diffs(REF, REF, [dict(menu, op=1, v=1), option])["diffs"] != []


def test_nested_regions_are_left_to_their_own_check():
    ref, master = plan(REF), plan([dict(MONTHLY, c=WHITE)] + REF[1:], refs=True)
    # the toggle label belongs to a nested region "toggle": the plan's own check must skip it
    r_owner = {el["i"]: "plan-2" for el in ref["els"][1:]} | {ref["els"][2]["i"]: "toggle"}
    m_owner = {el["i"]: "plan-2" for el in master["els"][1:]} | {master["els"][2]["i"]: "toggle"}
    out = inspector.region_diffs("plan-2", ref, 1, master, 1, owners=(r_owner, m_owner))
    assert out["diffs"] == [] and len(out["pairs"]) == 4


CARD = dict(x=12, y=240, w=296, h=120, bg=[40, 40, 44, 1], eb=[40, 40, 44])
WRAP = dict(x=12, y=240, w=296, h=120)


def test_an_unpainted_wrapper_does_not_steal_the_painted_card():
    out = diffs(REF, REF, [WRAP, dict(CARD, p=2)], [WRAP, dict(CARD, p=2)])
    assert out["diffs"] == []
    out = diffs(REF, REF, [WRAP, dict(CARD, p=2)], [WRAP, dict(CARD, p=2, bg=[25, 60, 140, 1], eb=[25, 60, 140])])
    assert [(d["prop"], d["have"]) for d in out["diffs"]] == [("background-color", "#193c8c")]


def test_a_card_the_master_forgot_to_paint_is_a_background_diff():
    out = diffs(REF, REF, [CARD], [WRAP])
    assert [(d["prop"], d["have"], d["want"]) for d in out["diffs"]] == [("background-color", "#1e1e1e", "#28282c")]


def test_painted_boxes_without_a_partner_are_missing_or_extra():
    big = dict(x=12, y=240, w=296, h=120, bg=[40, 40, 44, 1], eb=[40, 40, 44])
    out = diffs(REF, REF, [big], [])
    assert [(d["prop"], d["have"], d["el"]) for d in out["diffs"]] == [("box", "missing", "box 296x120 at 12,240")]
    out = diffs(REF, REF, [], [big])
    assert [(d["prop"], d["have"]) for d in out["diffs"]] == [("box", "extra")]


def calendar(selected: int) -> list[dict]:
    """Two weeks of 24x24 day cells; one is highlighted."""
    cells = []
    for k in range(14):
        on = k == selected
        colour = [229, 231, 235, 1] if on else [48, 48, 48, 1]
        cells.append(dict(x=20 + 26 * (k % 7), y=240 + 26 * (k // 7), w=24, h=24, r=8, bg=colour, eb=colour[:3]))
    return cells


def test_calendar_pattern_highlight_one_column_off_fails():
    assert diffs(REF, REF, calendar(9), calendar(9))["diffs"] == []
    out = diffs(REF, REF, calendar(9), calendar(10))
    assert sorted((d["el"], d["have"], d["want"]) for d in out["diffs"]) == [
        ("box 24x24 at 72,266", "#303030", "#e5e7eb"), ("box 24x24 at 98,266", "#e5e7eb", "#303030")]


def test_inspect_and_fixlist_read_the_latest_round(tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "home"))
    run = cap.new_run_id()
    ref = plan(REF)
    master = plan([dict(MONTHLY, c=WHITE)] + REF[1:], refs=True)
    cap.write_json(cap.run_dir(run) / "capture.json", {"version": cap.SCHEMA_VERSION, "code": cap.CAPTURE_CODE,
                                                        "widths": {"1440": ref}})
    (cap.run_dir(run) / "tokens.json").write_text(json.dumps({"colors": [{"name": "--color-4", "value": "#8a8f98"}]}))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"regions": [{"ref": "e1", "id": "plan-2"}]}))
    round_dir = cap.run_dir(run) / "rounds" / "01"
    round_dir.mkdir(parents=True)
    cap.write_json(round_dir / "master-capture.json", {"version": cap.SCHEMA_VERSION, "widths": {"1440": master}})
    (round_dir / "report.json").write_text(json.dumps({
        "manifest": str(manifest), "round": 1, "gates": [{"name": "focus", "passed": False, "notes": [],
                                                           "findings": [{"file": "m.html", "line": 0,
                                                                         "message": "no :focus-visible style"}]}],
        "match": {"widths": {"1440": {"findings": [
            "type scale: master 13px has no reference size",
            "plan-2 (e1): edge missing: horizontal 320 px at y=75 (x 0-320), 1px #323232 as seen (reference shadow)",
            "plan-2 (e1): structure missing: 1px lighter line, horizontal 320 px at y=75 (x 0-320), 17 levels (have none)",
            "plan-1 (e0): structure missing: edge, horizontal 40 px at y=5 (x 0-40), darker below/right by 9 levels"]}}}}))
    listing = inspector.inspect(run, "plan-2")
    assert [f.split(":")[1].strip() for f in listing["lines"]] == ["edge missing", "structure missing"]
    assert "lines and bands (from the round's check):" in inspector.render_inspect(listing)
    assert listing["width"] == "1440" and len(listing["pairs"]) == 5 and len(listing["diffs"]) == 1
    text = inspector.render_inspect(listing)
    assert "plan-2 at 1440px" in text and "color: var(--color-4) /* want #8a8f98, have #f2f2f2 */" in text
    items = inspector.fixlist(run)
    assert items[0]["region"] == "plan-2" and items[0]["prop"] == "color"
    rendered = inspector.render_fixlist(items)
    assert rendered.splitlines()[0].startswith("1. plan-2 > text 14px/500 at 24,20: color have #f2f2f2 want #8a8f98")
    assert "focus: no :focus-visible style" in rendered and "type scale: master 13px" in rendered


def test_cli_inspect_pick_fixlist(tmp_path, monkeypatch, capsys):
    from sekure import cli

    test_inspect_and_fixlist_read_the_latest_round(tmp_path, monkeypatch)
    run = next((tmp_path / "home" / "ui").iterdir()).name
    assert cli.main(["ui", "inspect", run, "--region", "plan-2"]) == 0
    assert "want #8a8f98, have #f2f2f2" in capsys.readouterr().out
    assert cli.main(["ui", "inspect", run, "--region", "plan-2", "--at", "30,25", "--json"]) == 0
    listing = json.loads(capsys.readouterr().out)
    assert len(listing["pairs"]) == 1 and listing["pairs"][0]["master"]["color"] == "#f2f2f2"
    assert cli.main(["ui", "fixlist", run]) == 0
    assert capsys.readouterr().out.startswith("1. plan-2 > text 14px/500")
    assert cli.main(["ui", "inspect", run, "--region", "nope"]) == 2
    assert "not in the round's manifest" in capsys.readouterr().err
    assert cli.main(["ui", "inspect", run, "--region", "plan-2", "--at", "x"]) == 2
