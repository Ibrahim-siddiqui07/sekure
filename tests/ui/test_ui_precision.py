import pytest

from sekure.ui import capture as cap
from sekure.ui import match, precision

from .canned import STYLE, section

CARD = {"regions": [{"ref": "e3", "id": "card-1"}]}


def caps(width=1440, styles=None, edit=None, refs=False):
    raw = section(width=width, refs=refs)
    if styles is not None:
        raw["ts"] = styles
    if edit:
        edit(raw["els"])
    return cap.sanitize(raw, with_refs=refs)


def run(master_styles=None, edit_master=None, edit_ref=None, manifest=CARD):
    ref = {"1440": caps(edit=edit_ref)}
    master = {"1440": caps(styles=master_styles, edit=edit_master, refs=True)}
    return match.compare(ref, master, match.load_manifest(manifest))["widths"]["1440"]


def styled(**over):
    keys = ("ff", "fw", "it", "wf", "adv", "ink", "stem")
    base = dict(zip(keys, STYLE))
    base.update(over)
    return [[base[k] for k in keys]]


def test_identical_regions_have_no_precision_findings():
    result = run()
    assert result["findings"] == []
    pair = result["pairs"][0]
    assert pair["type"]["16"]["reference"]["ink"] == pytest.approx(0.2265) and pair["style"]["passed"]


def test_heavier_type_names_region_direction_and_amount():
    result = run(styled(ink=0.2492, stem=0.1062))
    assert result["findings"] == [
        "card-1 (e3): type heavier than the reference: stem +12% (limit 6%; ink +10%, diagnostic)"]


def test_lighter_type_and_small_drift_within_limit():
    assert run(styled(ink=0.2197, stem=0.0920))["findings"] == []  # -3%: inside the 6% limit
    result = run(styled(ink=0.1812, stem=0.0948))
    assert result["findings"] == [], "ink density is a diagnostic, never a gate"
    assert "card-1 (e3): ink density -20% vs the reference (diagnostic, not gated; stem +0%)" in result["notes"]
    result = run(styled(ink=0.2265, stem=0.0850))
    assert result["findings"] == ["card-1 (e3): type lighter than the reference: stem -10% (limit 6%; ink +0%, diagnostic)"]


def test_weight_style_spacing_and_advance():
    def spaced(els):
        els[3]["ls"] = 0.8

    result = run(styled(fw=500, it=1, adv=18.5), edit_master=spaced)
    assert result["findings"] == [
        "card-1 (e3): font-weight 500 vs reference 400",
        "card-1 (e3): italic in the master only",
        "card-1 (e3): letter-spacing +0.050em vs reference +0.000em (limit 0.01em)",
        "card-1 (e3): type wider than the reference by 3.3% (limit 2%)",
        "card-1 (e3): text 16px/400 at 0,0: letter-spacing 0.05em vs reference 0em (+0.050em, limit 0.01em)",
    ]


def test_master_font_not_loaded_is_a_note():
    result = run(styled(wf=0))
    assert result["findings"] == []
    assert "card-1 (e3): no web font matched in the master (reference uses one); check its @font-face" in result["notes"]


def test_region_style_checks():
    def restyle(els):
        els[3].update(eb=[240, 240, 240], c=[90, 40, 48, 1], bw=1, bc=[0, 0, 0, 1], r=16, sh=0, op=0.8)

    result = run(edit_master=restyle)
    assert result["findings"] == [
        "card-1 (e3): text 16px/400 at 0,0: color #785056 vs reference #282830 (ΔE 28.4, limit 3)",
        "card-1 (e3): background #f0f0f0 vs reference #ffffff (ΔE 5.2, limit 3)",
        "card-1 (e3): border 1px vs reference 0px",
        "card-1 (e3): radius 16px vs reference 12px (limit 1px)",
        "card-1 (e3): shadow in the reference only",
        "card-1 (e3): opacity 0.8 vs reference 1",
    ]
    assert result["pairs"][0]["style"]["passed"] is False


def test_border_colour_is_composited_and_icons_compared():
    # icons go inside the last card, so they stay contiguous in DOM order
    def ref_edit(els):
        els[5].update(bw=1, bc=[0, 0, 0, 0.1])
        els.append(dict(els[5], i=len(els), p=5, d=3, k=3, rp=1, t=0, s=-1, w=18, h=18, bw=0))

    def master_edit(els):
        els[5].update(bw=1, bc=[230, 230, 230, 1])   # 10% black over white, written as an opaque colour
        els.append(dict(els[5], i=len(els), p=5, d=3, k=3, rp=1, t=0, s=-1, w=20, h=20, bw=0))

    ref = cap.sanitize(_with(section(), ref_edit))
    master = cap.sanitize(_with(section(refs=True), master_edit), with_refs=True)
    manifest = match.load_manifest({"regions": [{"ref": "e5", "id": "card-3"}]})
    result = match.compare({"1440": ref}, {"1440": master}, manifest)["widths"]["1440"]
    assert result["findings"] == ["card-3 (e5): icons 20x20px vs reference 18x18px (limit 1px)"]


def _with(raw, edit):
    edit(raw["els"])
    raw["total"] = len(raw["els"])
    return raw


def test_old_captures_without_styles_skip_thickness():
    ref = caps()
    for el in ref["els"]:
        del el["s"], el["bw"], el["bc"]
    del ref["ts"]
    result = match.compare({"1440": ref}, {"1440": caps(refs=True)}, match.load_manifest(CARD))["widths"]["1440"]
    assert result["findings"] == [] and result["pairs"][0]["type"] is None


def test_decorative_region_keeps_box_style_but_skips_type():
    manifest = {"regions": [{"ref": "e3", "id": "card-1", "decorative": True}]}
    result = run(styled(ink=0.3), edit_master=lambda els: els[3].update(r=20), manifest=manifest)
    assert result["findings"] == ["card-1 (e3): radius 20px vs reference 12px (limit 1px)"]


def test_dominant_style_is_by_text_area():
    data = cap.sanitize(section())
    data["ts"].append({"ff": 0, "fw": 700, "it": 0, "wf": 1, "adv": 19, "ink": 0.2, "stem": 0.12})
    data["els"][1]["s"] = 1
    assert precision.dominant_style(data, 1)["fw"] == 700
    assert precision.dominant_style(data, 0)["fw"] == 400, "three cards of body text outweigh one heading"
    assert precision.dominant_style(data, 2) is None or precision.dominant_style(data, 2)["fw"] == 400


def test_thickness_is_compared_per_text_size():
    def mixed(els):   # card-1 gets a 24px bold child title; the master's title is heavier, its body is fine
        els.insert(4, dict(els[3], i=4, p=3, d=3, fs=24, fw=700, s=1, h=30, w=200, bw=0, sh=0, r=0, pd=[0, 0, 0, 0]))
        for k, el in enumerate(els):
            el["i"] = k
            if el["p"] >= 4:
                el["p"] += 1
    bold = [0, 700, 0, 1, 18.9, 0.20, 0.12]
    ref = cap.sanitize(_with(section(), mixed) | {"ts": [STYLE, bold]})
    master_raw = _with(section(refs=True), mixed)
    master_raw["refs"] = {"card-1": 3}
    master = cap.sanitize(master_raw | {"ts": [STYLE, [0, 700, 0, 1, 18.9, 0.23, 0.14]]}, with_refs=True)
    result = match.compare({"1440": ref}, {"1440": master}, match.load_manifest(CARD))["widths"]["1440"]
    assert result["findings"] == [
        "card-1 (e3) 24px text: type heavier than the reference: stem +17% (limit 6%; ink +15%, diagnostic)"]
    assert set(result["pairs"][0]["type"]) == {"24", "16"}


def test_calcom_display_cut_fails_thickness_and_a_google_only_pick_still_fails_width():
    """Regression (real numbers): UI-1.5 matched calSans by name to Cal Sans from Google Fonts, the display cut, and
    the body copy came out far too heavy (stem +57%). The best Google-only pick (Inter Tight) passes thickness (stem
    -4%) but is still 3.8% too wide; the official Cal Sans release fixes that (see test_ui_fonts)."""
    import json
    from pathlib import Path

    fixture = json.loads((Path(__file__).parent / "fixtures" / "calcom_type.json").read_text())
    manifest = match.load_manifest(fixture["manifest"])

    def type_of(name):
        result = match.compare({"1440": fixture["reference"]}, {"1440": fixture[name]}, manifest)["widths"]["1440"]
        return result["pairs"][0]["type"]["14"], [f for f in result["findings"] if "type" in f]

    before, before_findings = type_of("display_cut")
    after, after_findings = type_of("measured")
    assert before["ink"] > 0.25 and before["stem"] > 0.5
    assert any("type heavier than the reference: stem +57% (limit 6%; ink +29%, diagnostic)" in f
               for f in before_findings)
    assert abs(after["stem"]) <= precision.THICKNESS_LIMIT
    assert not any("heavier" in f or "lighter" in f for f in after_findings)
    assert any("type wider than the reference by 3.8%" in f for f in after_findings)


def test_calcom_official_text_cut_passes_thickness_and_width():
    """Regression (real numbers): with the font source decision, the official calcom/font release offers every Cal
    Sans cut; measurement picks Cal Sans UI, and the card body text then passes stem (6%) and advance (2%)."""
    import json
    from pathlib import Path

    fixture = json.loads((Path(__file__).parent / "fixtures" / "calcom_type.json").read_text())
    manifest = match.load_manifest(fixture["manifest"])
    result = match.compare({"1440": fixture["reference"]}, {"1440": fixture["official"]}, manifest)["widths"]["1440"]
    info = result["pairs"][0]["type"]["14"]
    assert abs(info["stem"]) <= precision.THICKNESS_LIMIT and abs(info["advance"]) <= precision.ADVANCE_LIMIT
    assert not [f for f in result["findings"] if "type" in f]


def _with_label(raw, label_fw, extra_style=None):
    """card-1 gets a small label (weight label_fw) and a large 400 body, so its dominant 16px style stays 400."""
    from .canned import element

    els = raw["els"]
    card = els[3]
    label = element(4, 3, d=3, x=card["x"] + 24, y=card["y"] + 24, w=60, h=20, t=1, fs=16, fw=label_fw,
                    s=len(raw["ts"]), eb=[255, 255, 255])
    body = element(5, 3, d=3, x=card["x"] + 24, y=card["y"] + 60, w=300, h=200, t=1, fs=16, eb=[255, 255, 255])
    els[4:4] = [label, body]
    for k, el in enumerate(els):
        el["i"] = k
        if k > 5 and el["p"] >= 4:
            el["p"] += 2
    if raw.get("refs"):
        raw["refs"] = {**raw["refs"], "card-2": 6, "card-3": 7}
    raw["total"] = len(els)
    raw["ts"].append(extra_style or [0, label_fw, 0, 1, 18.1488, 0.2613, 0.1146])
    return raw


def test_one_label_one_weight_too_heavy_fails_by_role():
    ref = cap.sanitize(_with_label(section(), 500))
    master = cap.sanitize(_with_label(section(refs=True), 600, [0, 600, 0, 1, 18.1488, 0.2613, 0.1146]),
                          with_refs=True)
    result = match.compare({"1440": ref}, {"1440": master}, match.load_manifest(CARD))["widths"]["1440"]
    assert not any("type heavier" in f for f in result["findings"]), "the dominant 16px style is still 400"
    assert "card-1 (e3): text 16px/600 at 24,24: font-weight 600 vs reference 500" in result["findings"]
    assert not result["passed"]


def test_texts_pair_by_position_when_counts_differ():
    """UI-2.5: the set comparison is gone; the body pairs with the body by position, the label is unpaired."""
    ref = cap.sanitize(_with_label(section(), 500))
    raw = _with_label(section(refs=True), 500)
    raw["els"][5].update(fw=600, ls=0.5)
    del raw["els"][4]
    for k, el in enumerate(raw["els"]):
        el["i"] = k
        if k > 4 and el["p"] >= 4:
            el["p"] -= 1
    raw["refs"] = {**raw["refs"], "card-2": 5, "card-3": 6}
    raw["total"] = len(raw["els"])
    master = cap.sanitize(raw, with_refs=True)
    result = match.compare({"1440": ref}, {"1440": master}, match.load_manifest(CARD))["widths"]["1440"]
    assert [f for f in result["findings"] if "text 16px" in f] == [
        "card-1 (e3): text 16px/600 at 24,60: font-weight 600 vs reference 400",
        "card-1 (e3): text 16px/600 at 24,60: letter-spacing 0.031em vs reference 0em (+0.031em, limit 0.01em)",
        "card-1 (e3): text 16px/500 at 24,24 has no partner in the master (texts pair by position and size within 15%)"]
