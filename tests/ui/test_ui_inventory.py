"""Detail inventory: thin rules, icons, dots and controls inside each paired region, matched one to one."""
import pytest

from sekure.ui import browser as uib
from sekure.ui import capture as cap
from sekure.ui import inventory, match

from .canned import element, reply

MANIFEST = match.load_manifest({"regions": [{"ref": "e1", "id": "card"}]})
SVG = dict(k=3, rp=1)


def card(details: list[dict], refs: bool = False, text: str = "") -> dict:
    """A 400x240 card at (100, 50) in the section, with `details` (x, y relative to the card) inside it."""
    els = [element(0, -1, w=800, h=400), element(1, 0, x=100, y=50, w=400, h=240, bg=[255, 255, 255, 1], r=12)]
    for k, over in enumerate(details):
        over = dict(over)
        over["x"] = over.get("x", 0) + 100
        over["y"] = over.get("y", 0) + 50
        els.append(element(2 + k, over.pop("p", 1), **{"d": 2, **over}))
    if text:
        els.append(element(len(els), 1, d=2, x=124, y=154, w=340, h=40, t=1))
    raw = reply(els, width=800, height=400, refs={"card": 1} if refs else None)
    return cap.sanitize(raw, with_refs=refs)


ICON = dict(SVG, x=24, y=24, w=32, h=32)
DIVIDER = dict(x=24, y=84, w=352, h=2, bg=[187, 187, 187, 1])
BUTTON = dict(k=1, x=24, y=196, w=120, h=32, bg=[20, 40, 80, 1], r=8, t=1)
DOT = dict(x=360, y=24, w=8, h=8, bg=[0, 160, 80, 1], r=4)
FULL = [ICON, DIVIDER, BUTTON, DOT]


def findings(ref_details, master_details, text=("", "")):
    ref, master = card(ref_details, text=text[0]), card(master_details, refs=True, text=text[1])
    found = match.compare({"800": ref}, {"800": master}, MANIFEST)["widths"]["800"]["findings"]
    return [f for f in found if "placement" not in f]   # the element check's own nudge rule (test_ui_inspector)


def test_items_are_classified_by_kind():
    cap_ = card(FULL + [dict(x=200, y=100, w=1, h=60, bg=[0, 0, 0, 1]),            # vertical rule
                        dict(x=24, y=120, w=200, h=40, bw=1, bc=[0, 0, 0, 0.1]),   # bordered box
                        dict(SVG, x=24, y=120, w=120, h=80),                         # large media: not a detail
                        dict(x=300, y=120, w=20, h=20),                             # unpainted: nothing to see
                        dict(x=24, y=100, w=10, h=1, bg=[0, 0, 0, 1]),               # under 24 px: a short rule
                        dict(x=300, y=200, w=2, h=2, bg=[0, 0, 0, 1]),               # 2x2: a dot, not a rule
                        dict(ICON)])                                                 # same box twice: one detail
    owner = {i: "card" for i in range(1, len(cap_["els"]))}
    kinds = [(it["kind"], it["x"], it["y"]) for it in inventory.items(cap_, owner, "card", 1)]
    assert kinds == [("icon", 24, 24), ("divider", 24, 84), ("control", 24, 196), ("dot or badge", 360, 24),
                     ("vertical rule", 200, 100), ("bordered box", 24, 120), ("short rule", 24, 100),
                     ("dot or badge", 300, 200)]


def test_same_details_pass_and_copy_changes_do_not_matter():
    assert findings(FULL, FULL) == []
    assert findings(FULL, FULL, text=("x", "y")) == []


def test_divider_missing_names_region_kind_and_position():
    out = [f for f in findings(FULL, [ICON, BUTTON, DOT]) if "divider" in f]
    assert out == ["card (e1): divider missing at x=24, y=84 (352x2 px in the reference)"]


def test_icon_moved_names_direction_and_distance():
    moved = dict(ICON, x=38)
    out = [f for f in findings(FULL, [moved, DIVIDER, BUTTON, DOT]) if "icon" in f]
    assert out == ["card (e1): icon moved 14 px right (reference x=24, y=24; master x=38, y=24)"]
    out = [f for f in findings(FULL, [dict(ICON, x=20, y=10), DIVIDER, BUTTON, DOT]) if "icon" in f]
    assert out == ["card (e1): icon moved 4 px left and 14 px up (reference x=24, y=24; master x=20, y=10)"]


def test_an_approximate_pseudo_box_pairs_by_size_not_place():
    # an in-flow ::after has no measurable box: the capture puts it at its parent's content box (ap = 1)
    guess = dict(DOT, x=24, y=150, ps=2, ap=1)
    assert [f for f in findings(FULL, [ICON, DIVIDER, BUTTON, guess]) if "dot" in f] == []
    assert [f for f in findings([ICON, DIVIDER, BUTTON, guess], FULL) if "dot" in f] == []
    big = dict(guess, w=30, h=30)
    assert any("missing" in f or "extra" in f for f in findings(FULL, [ICON, DIVIDER, BUTTON, big]))


def test_small_drift_within_tolerance_passes():
    # max(8 px, 3% of the region): 12 px across a 400 px card, 8 px down a 240 px card
    assert findings(FULL, [dict(ICON, x=35, y=31), DIVIDER, BUTTON, DOT]) == []


def test_size_limits_are_2px_and_4px_for_icons():
    icon = [dict(ICON, kind="icon")]
    assert inventory.compare("c", icon, [dict(icon[0], w=36, h=28)], (400, 240)) == []
    assert inventory.compare("c", icon, [dict(icon[0], w=37)], (400, 240)) == ["c: icon is 37x32 px, reference 32x32 px (at x=24, y=24)"]
    assert findings(FULL, [ICON, dict(DIVIDER, w=354, h=1), BUTTON, DOT]) == []
    out = findings(FULL, [ICON, dict(DIVIDER, w=357), BUTTON, DOT])
    assert out == ["card (e1): divider is 357x2 px, reference 352x2 px (at x=24, y=84)"]
    out = findings(FULL, [ICON, dict(DIVIDER, h=5), BUTTON, DOT])   # over 2 px thick is a bar, not a rule
    assert out == ["card (e1): box 352x5 at 24,84 has no partner in the reference (painted boxes pair by position "
                   "and box within 25%)", "card (e1): divider missing at x=24, y=84 (352x2 px in the reference)"]


def test_extra_master_detail_is_a_finding():
    out = findings(FULL, FULL + [dict(DOT, x=24, y=160)])
    assert out == ["card (e1): extra dot or badge at x=24, y=160 (not in the reference)"]


def test_kind_must_match():
    out = findings(FULL, [dict(ICON, k=0, rp=0, w=20, h=20, bg=[0, 0, 0, 1]), DIVIDER, BUTTON, DOT])
    assert "card (e1): icon missing at x=24, y=24 (32x32 px in the reference)" in out
    assert "card (e1): extra dot or badge at x=24, y=24 (not in the reference)" in out


def test_findings_per_region_are_capped():
    many = [dict(DOT, kind="dot or badge", x=10 + 20 * k, y=200) for k in range(12)]
    out = inventory.compare("card", many, [], (400, 240))
    assert len(out) == inventory.MAX_FINDINGS + 1 and out[-1] == "card: 6 more detail differences (rules, icons, dots, controls)"


def test_svg_insides_hidden_and_unstable_elements_are_skipped():
    shape = dict(x=28, y=28, w=8, h=8, bg=[0, 0, 0, 1], p=2, d=3)   # drawn inside the svg: part of the icon
    ref = card([ICON, shape, DIVIDER, BUTTON, DOT])
    els = ref["els"]
    els.append(dict(els[6], i=len(els), v=0))
    els.append(dict(els[6], i=len(els), op=0))
    els.append(dict(els[6], i=len(els), u=1))
    owner = {i: "card" for i in range(1, len(els))}
    assert [it["kind"] for it in inventory.items(ref, owner, "card", 1)] == ["icon", "divider", "control", "dot or badge"]


def test_decorative_regions_have_no_inventory():
    ref, master = card(FULL), card([], refs=True)
    manifest = match.load_manifest({"regions": [{"ref": "e1", "id": "card", "decorative": True}]})
    assert match.compare({"800": ref}, {"800": master}, manifest)["widths"]["800"]["findings"] == []


CARD = """<!doctype html><html><body style="margin:0;background:#eee">
<div id="s" style="width:400px;height:240px;position:relative;background:#fff;border-radius:12px">
<svg style="position:absolute;left:{icon}px;top:24px" width="32" height="32"><rect width="32" height="32" rx="8"
 fill="#246"/></svg>
<p style="position:absolute;left:72px;top:28px;margin:0;font:600 18px/1.3 sans-serif;color:#111">{heading}</p>
{divider}
<p style="position:absolute;left:24px;top:104px;width:340px;margin:0;font:14px/1.5 sans-serif;color:#555">{text}</p>
</div></body></html>"""
RULE = '<div style="position:absolute;left:24px;right:24px;top:84px;height:2px;background:#bbb"></div>'


def test_real_inventory_on_the_synthetic_card(tmp_path, real_ab):
    """The details SSIM misses at 32 px: a missing 2 px divider (SSIM 0.994) and a moved icon (0.868)."""
    def capture(name, refs=False, **kw):
        values = dict(icon=24, heading="Feature title", divider=RULE,
                      text="A short line that explains this feature in neutral words for the card.")
        values.update(kw)
        page = tmp_path / f"{name}.html"
        page.write_text(CARD.format(**values).replace('id="s"', 'id="s" data-ref="card"' if refs else 'id="s"'))
        (tmp_path / name).mkdir(exist_ok=True)
        with uib.Session() as session:
            session.open(page.as_uri())
            return cap.capture_width(session, 600, "#s", tmp_path / name, with_refs=refs)

    manifest = match.load_manifest({"regions": [{"ref": "e0", "id": "card"}]})
    ref = capture("ref")

    def check(**kw):
        return match.compare({"600": ref}, {"600": capture("m", refs=True, **kw)}, manifest)["widths"]["600"]

    copy = check(heading="Other label", text="Different placeholder words go here, about as long.")
    assert not [f for f in copy["findings"] if "missing" in f or "moved" in f or "extra" in f], copy["findings"]
    assert "card (e0): divider missing at x=24, y=84 (352x2 px in the reference)" in check(divider="")["findings"]
    assert "card (e0): icon moved 320 px right (reference x=24, y=24; master x=344, y=24)" in check(icon=344)["findings"]


def test_a_far_item_of_another_size_is_missing_plus_extra_not_moved():
    a = [{"kind": "dot or badge", "x": 10, "y": 150, "w": 24, "h": 24}]
    b = [{"kind": "dot or badge", "x": 300, "y": 90, "w": 14, "h": 14}]
    assert inventory.compare("p", a, b, (700, 300)) == [
        "p: dot or badge missing at x=10, y=150 (24x24 px in the reference)",
        "p: extra dot or badge at x=300, y=90 (not in the reference)"]


RING = dict(bs=[0, 0, 0, 1], bsc=[0, 0, 0, 0.1])


def test_a_box_shadow_ring_counts_as_a_border_of_its_width():
    outline = dict(x=24, y=120, w=200, h=40, bw=1, bc=[0, 0, 0, 0.1])
    ringed = dict(x=24, y=120, w=200, h=40, **RING)
    assert findings(FULL + [outline], FULL + [ringed]) == []
    assert findings(FULL + [ringed], FULL + [outline]) == []
    rule = dict(x=24, y=170, w=300, h=1, bs=[0, 0, 0, 1], bsc=[0, 0, 0, 1])   # a ring around a 1 px line
    cap_ = card([rule, dict(x=24, y=120, w=200, h=40, bs=[0, 4, 8, 0], bsc=[0, 0, 0, 0.2]),      # drop shadow
                 dict(x=24, y=60, w=200, h=40, bs=[0, 0, 0, 4], bsc=[0, 0, 0, 1])])                # 4 px: too thick
    owner = {i: "card" for i in range(1, len(cap_["els"]))}
    assert [it["kind"] for it in inventory.items(cap_, owner, "card", 1)] == ["divider"]


def test_master_control_pairs_with_any_reference_element_of_the_same_box():
    plain = dict(x=24, y=196, w=120, h=32, t=1)             # the reference draws its button as a plain div
    assert findings(FULL[:2] + [plain, DOT], FULL) == []
    out = findings(FULL[:2] + [dict(plain, y=150), DOT], FULL)
    assert out == ["card (e1): extra control at x=24, y=196 (not in the reference)"]


def test_controls_and_pills_with_text_compare_height_and_position_not_width():
    pill = dict(x=24, y=120, w=132, h=34, bw=1, bc=[0, 0, 0, 0.2], t=1)
    assert findings(FULL + [pill], [ICON, DIVIDER, dict(BUTTON, w=150), DOT, dict(pill, w=160)]) == []
    out = findings(FULL + [pill], [ICON, DIVIDER, dict(BUTTON, h=36), DOT, dict(pill, h=30)])
    assert out == ["card (e1): control is 120x36 px, reference 120x32 px (at x=24, y=196)",
                   "card (e1): bordered box is 132x30 px, reference 132x34 px (at x=24, y=120)"]
    filled = dict(pill, bw=0, bc=[0, 0, 0, 0], bg=[240, 240, 240, 1], x=17, w=139, h=32)   # filled, not bordered
    out = findings(FULL + [pill], FULL + [filled])
    assert out == ["card (e1): bordered box missing at x=24, y=120 (132x34 px in the reference)"]


def test_text_free_painted_tiles_of_25_to_48px_are_their_own_kind():
    tile = dict(x=300, y=120, w=40, h=40, bg=[20, 40, 80, 1], r=10)
    cap_ = card([tile, dict(tile, x=200, t=1), dict(tile, x=100, w=49)])
    owner = {i: "card" for i in range(1, len(cap_["els"]))}
    assert [it["kind"] for it in inventory.items(cap_, owner, "card", 1)] == ["tile"]
    assert findings(FULL + [tile], FULL + [dict(tile, w=44, h=36)]) == []
    assert findings(FULL + [tile], FULL + [dict(tile, w=45)]) == [
        "card (e1): tile is 45x40 px, reference 40x40 px (at x=300, y=120)"]


def test_a_tile_around_an_icon_pairs_with_an_svg_of_the_same_box():
    tile = dict(x=82, y=180, w=32, h=32, bg=[20, 40, 80, 1], r=16)
    svg = dict(SVG, x=82, y=181, w=32, h=32)
    assert findings(FULL + [tile], FULL + [svg]) == []
    assert findings(FULL + [svg], FULL + [tile]) == []
    out = findings(FULL + [tile], FULL + [dict(svg, w=24, h=24)])   # beyond the 4 px icon tolerance
    assert "card (e1): tile missing at x=82, y=180 (32x32 px in the reference)" in out


def test_details_under_an_opacity_0_layer_are_not_items():
    faded = dict(x=200, y=100, w=120, h=80, op=0, v=0)
    tile = dict(x=210, y=110, w=35, h=35, bg=[36, 36, 36, 1], r=9999, p=6, d=3)
    owner = {k: "card" for k in range(1, 8)}
    for layer, seen in ((faded, False), (dict(faded, op=1, v=1), True)):
        ref = card(FULL + [layer, tile])
        found = [i for i in inventory.items(ref, owner, "card", 1) if (i["x"], i["y"]) == (210, 110)]
        assert bool(found) is seen
