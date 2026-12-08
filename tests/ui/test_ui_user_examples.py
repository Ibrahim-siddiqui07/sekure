"""Regression from the user's eye check of the pricing proof (UI-2.5): numbers captured from the real reference and
the UI-2 master (tests/ui/fixtures/pricing_plan2.json, plan-2 only, no text or images). Each example fails on the
master as it was and passes once the master is fixed."""
import copy
import json
from pathlib import Path

from sekure.ui import match

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "pricing_plan2.json").read_text())


def check(master):
    result = match.compare({"1440": FIXTURE["reference"]}, {"1440": master},
                           match.load_manifest(FIXTURE["manifest"]))["widths"]["1440"]
    return result["findings"]


def fixed():
    master = copy.deepcopy(FIXTURE["master"])
    for el in master["els"]:
        el["sm"] = 1                                   # -webkit-font-smoothing: antialiased on the root
        if el["t"] and el["fs"] == 18:
            el["c"] = [217, 215, 212, 1]               # the price suffix in the muted text colour
        if el["t"] and el["fs"] == 12:
            el["ls"] = 0.24                            # 0.02em on the toggle labels
    return master


def test_toggle_labels_and_body_copy_render_lighter_in_the_reference():
    """"Option A" white where "Monthly" is grey, and brighter, bolder body copy: the computed colours are equal
    (#d9d7d4); the reference draws all its text with grayscale antialiasing, the master did not."""
    before = check(FIXTURE["master"])
    assert "plan-2 (e3): 14 of 14 texts: -webkit-font-smoothing auto vs reference antialiased (light-on-dark text " \
           "renders about a quarter thinner with grayscale antialiasing)" in before
    assert not [f for f in check(fixed()) if "smoothing" in f]


def test_price_suffix_colour():
    """"/ unit" brighter and heavier than "/mo": both are 18px/500; the master's is #faf8f5 against #d9d7d4."""
    finding = "plan-2 (e3): text 18px/500 at 107,98: color #faf8f5 vs reference #d9d7d4 (ΔE 11.6, limit 3)"
    assert finding in check(FIXTURE["master"])
    assert not [f for f in check(fixed()) if "18px" in f]


def test_toggle_label_letter_spacing():
    assert "plan-2 (e3): text 12px/500 at 172,22: letter-spacing 0em vs reference 0.02em (-0.020em, limit 0.01em)" \
        in check(FIXTURE["master"])
    assert not [f for f in check(fixed()) if "text 12px" in f]


def test_the_old_set_fallback_would_have_passed_the_suffix():
    """Before UI-2.5 text colour was one dominant colour per region and weights were compared as sets: the region's
    dominant text colour is the same on both sides, so the suffix colour went unreported."""
    texts = [el for el in FIXTURE["master"]["els"] if el["t"]]
    assert sum(1 for el in texts if el["c"][:3] == [217, 215, 212]) > len(texts) / 2
