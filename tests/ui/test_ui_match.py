import json

import pytest

from sekure.ui import capture as cap
from sekure.ui import match

from .canned import element, reply, section

MANIFEST = {"regions": [{"ref": "e1", "id": "title"}, {"ref": "e2", "id": "grid"},
                        {"ref": "e3", "id": "card-1"}, {"ref": "e4", "id": "card-2"}, {"ref": "e5", "id": "card-3"}]}


def ref_caps(**kw):
    return {str(w): cap.sanitize(section(width=w, **kw)) for w in (1440, 390)}


def master_caps(**kw):
    return {str(w): cap.sanitize(section(width=w, refs=True, **kw), with_refs=True) for w in (1440, 390)}


def test_identical_captures_pass_with_full_score():
    result = match.compare(ref_caps(), master_caps(), match.load_manifest(MANIFEST))
    assert result["passed"] and result["score"] == 100
    w = result["widths"]["1440"]
    assert w["passed"] and w["findings"] == [] and len(w["pairs"]) == 5


def test_shifted_box_fails_at_the_right_pair():
    result = match.compare(ref_caps(), master_caps(shift=60), match.load_manifest(MANIFEST))
    w = result["widths"]["1440"]
    assert not result["passed"] and not w["passed"]
    failing = [p["id"] for p in w["pairs"] if not p["passed"]]
    assert failing == ["card-1"]
    assert w["findings"] == ["card-1 (e3): position off by 4.2% / 60px (limits 2%, 16px)"]
    assert w["worst"][0].startswith("card-1")
    assert 0 < result["score"] < 100


def test_size_and_root_height_are_checked():
    result = match.compare(ref_caps(), master_caps(card_h=500), match.load_manifest(MANIFEST))
    findings = result["widths"]["1440"]["findings"]
    assert any(f.startswith("section height off by") for f in findings)
    assert any(f.startswith("grid (e2): size off by") for f in findings)


def test_missing_data_ref_is_a_finding():
    caps = master_caps()
    for c in caps.values():
        del c["refs"]["card-3"]
    result = match.compare(ref_caps(), caps, match.load_manifest(MANIFEST))
    assert "card-3 (e5): data-ref missing in the master" in result["widths"]["390"]["findings"]
    assert not result["passed"]


def test_column_count_must_match():
    result = match.compare(ref_caps(), master_caps(), match.load_manifest(MANIFEST))
    assert result["passed"]
    caps = master_caps()
    caps["1440"]["els"][2]["cl"] = 2
    result = match.compare(ref_caps(), caps, match.load_manifest(MANIFEST))
    assert result["widths"]["1440"]["findings"] == ["grid (e2): 2 columns, reference has 3"]


def test_a_side_without_columns_is_not_a_container():
    caps = master_caps()
    caps["1440"]["els"][2]["cl"] = 0
    result = match.compare(ref_caps(), caps, match.load_manifest(MANIFEST))
    assert result["passed"]
    assert result["widths"]["1440"]["pairs"][1]["cols"] is None


def test_type_scale_compared_by_ratio():
    result = match.compare(ref_caps(heading_fs=48), master_caps(heading_fs=40), match.load_manifest(MANIFEST))
    findings = result["widths"]["1440"]["findings"]
    assert "type scale: reference 48px has no master size within 10% (nearest 40px)" in findings
    assert "type scale: master 40px has no reference size within 10% (nearest 48px)" in findings
    ok = match.compare(ref_caps(heading_fs=48), master_caps(heading_fs=46), match.load_manifest(MANIFEST))
    findings = ok["widths"]["1440"]["findings"]
    assert not [f for f in findings if f.startswith("type scale")]
    # the scale tolerates 10%; each paired text's own size does not (UI-2.5)
    assert [f for f in findings if "font-size" in f] == [
        "title (e1): text 46px/700 at 0,0: font-size 46px vs reference 48px (-2px, limit 0.5px)"]


def test_spacing_rhythm_compares_recurring_values():
    ref = {"1440": cap.sanitize(reply([element(0, -1, w=1440, h=600)] + [
        element(k, 0, pd=[24, 24, 24, 24]) for k in range(1, 4)]))}
    master = {"1440": cap.sanitize(reply([element(0, -1, w=1440, h=600)] + [
        element(k, 0, pd=[40, 40, 40, 40]) for k in range(1, 4)], refs={}), with_refs=True)}
    result = match.compare(ref, master, match.load_manifest({"regions": []}))
    assert "spacing: reference 24px recurs but the master has nothing within 15% (nearest 40px)" in \
        result["widths"]["1440"]["findings"]


def test_hidden_and_unstable_elements():
    ref = ref_caps()
    ref["390"]["els"][5]["v"] = 0
    ref["1440"]["els"][4]["u"] = 1
    master = master_caps(shift=200)
    master["390"]["els"][5]["v"] = 0
    manifest = match.load_manifest({"regions": [{"ref": "e4", "id": "card-2"}, {"ref": "e5", "id": "card-3"}]})
    result = match.compare(ref, master, manifest)
    assert result["widths"]["1440"]["notes"] == ["card-2 (e4): moves between reference samples, box not scored"]
    assert result["widths"]["390"]["findings"] == []
    master["390"]["els"][5]["v"] = 1
    result = match.compare(ref, master, manifest)
    assert result["widths"]["390"]["findings"] == ["card-3 (e5): visible in the master but hidden in the reference"]
    ref["390"]["els"][5]["v"] = 1
    master["390"]["els"][5]["v"] = 0
    result = match.compare(ref, master, manifest)
    assert result["widths"]["390"]["findings"] == ["card-3 (e5): hidden in the master"]


def test_unknown_reference_index():
    manifest = match.load_manifest({"regions": [{"ref": "e99", "id": "card-1"}]})
    result = match.compare(ref_caps(), master_caps(), manifest)
    assert "card-1 (e99): no such element in the reference capture" in result["widths"]["1440"]["findings"]


def test_only_common_widths_are_compared():
    master = master_caps()
    del master["390"]
    result = match.compare(ref_caps(), master, match.load_manifest(MANIFEST))
    assert set(result["widths"]) == {"1440"}
    assert result["missing_widths"] == ["390"] and not result["passed"]


@pytest.mark.parametrize("bad", [
    [], {"regions": "x"}, {"regions": [{"ref": "card", "id": "a"}]}, {"regions": [{"ref": "e1", "id": "a b"}]},
    {"regions": [{"ref": "e1", "id": "a"}, {"ref": "e2", "id": "a"}]}, {"regions": [{"ref": "e1"}]},
    {"regions": [{"ref": "e1", "id": "a"}] * 201},
])
def test_bad_manifests(bad):
    with pytest.raises(match.ManifestError):
        match.load_manifest(bad)


def test_manifest_from_file(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(MANIFEST))
    assert match.read_manifest(path)[0] == match.Region("e1", 1, "title", False)
    path.write_text("{")
    with pytest.raises(match.ManifestError):
        match.read_manifest(path)
    with pytest.raises(match.ManifestError):
        match.read_manifest(tmp_path / "gone.json")


def test_result_is_deterministic():
    a = match.compare(ref_caps(), master_caps(shift=30, heading_fs=44), match.load_manifest(MANIFEST))
    b = match.compare(ref_caps(), master_caps(shift=30, heading_fs=44), match.load_manifest(MANIFEST))
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def tall(heading_h, extra=0.0):
    els = [element(0, -1, w=390, h=2600 + extra),
           element(1, 0, x=16, y=72, w=358, h=heading_h, fs=34, lh=36, t=1),
           element(2, 0, x=16, y=72 + heading_h + 56, w=358, h=300)]
    return els


def test_one_extra_heading_line_in_a_tall_section_fails_on_pixels():
    ref = {"390": cap.sanitize(reply(tall(72), width=390, height=2600))}
    master = {"390": cap.sanitize(reply(tall(108, 36), width=390, height=2636,
                                        refs={"title": 1, "body": 2}), with_refs=True)}
    manifest = match.load_manifest({"regions": [{"ref": "e1", "id": "title"}, {"ref": "e2", "id": "body"}]})
    findings = match.compare(ref, master, manifest)["widths"]["390"]["findings"]
    assert "title (e1): size off by 1.3% / 36px (limits 5%, 16px)" in findings
    assert "body (e2): position off by 1.3% / 36px (limits 2%, 16px)" in findings
    assert "section height off by 1.4% / 36px (2636 vs 2600px, limits 5%, 16px)" in findings


def test_sixteen_pixels_is_still_inside_the_limit():
    ref = {"390": cap.sanitize(reply(tall(72), width=390, height=2600))}
    master = {"390": cap.sanitize(reply(tall(88, 16), width=390, height=2616,
                                        refs={"title": 1, "body": 2}), with_refs=True)}
    manifest = match.load_manifest({"regions": [{"ref": "e1", "id": "title"}, {"ref": "e2", "id": "body"}]})
    assert match.compare(ref, master, manifest)["passed"]


# ---------- content density ----------

def card(i, parent, x, y, w, h, kids, kinds=(), d=1):
    """A card element followed by `kids` descendants: text rows, plus one element per extra kind."""
    out = [element(i, parent, d=d, x=x, y=y, w=w, h=h, bg=[30, 30, 30, 1])]
    n = i + 1
    for k in range(kids):
        out.append(element(n, i, d=d + 1, x=x + 8, y=y + 8 + 20 * k, w=w - 16, h=16, t=1, fs=14))
        n += 1
    for kind in kinds:
        extra = {"svg": dict(k=3), "img": dict(k=4, rp=1), "control": dict(k=1), "list": dict(k=2)}[kind]
        out.append(element(n, i, d=d + 1, x=x + 8, y=y + h - 30, w=20, h=20, **extra))
        n += 1
    return out


def density_caps(ref_kids, ref_kinds, master_kids, master_kinds, decorative=False):
    ref = [element(0, -1, w=1440, h=800)] + card(1, 0, 0, 0, 600, 400, ref_kids, ref_kinds)
    master = [element(0, -1, w=1440, h=800)] + card(1, 0, 0, 0, 600, 400, master_kids, master_kinds)
    manifest = match.load_manifest({"regions": [{"ref": "e1", "id": "card", "decorative": decorative}]})
    return ({"1440": cap.sanitize(reply(ref, height=800))},
            {"1440": cap.sanitize(reply(master, height=800, refs={"card": 1}), with_refs=True)}, manifest)


def test_density_passes_when_content_is_comparable():
    ref, master, manifest = density_caps(10, ("svg", "control"), 6, ("svg", "control"))
    result = match.compare(ref, master, manifest)
    findings = result["widths"]["1440"]["findings"]
    # since UI-2.5 the four reference texts without a partner are element findings; density itself passes
    assert [f for f in findings if "has no partner" not in f] == [], findings
    assert len(findings) == 4
    density = result["widths"]["1440"]["pairs"][0]["density"]
    assert density["ref"] == 12 and density["master"] == 8
    assert density["kinds"] == {"reference": ["control", "graphic", "rows", "text"],
                                "master": ["control", "graphic", "rows", "text"]}


def test_box_only_card_fails_density():
    ref, master, manifest = density_caps(20, ("svg", "img", "control"), 2, ())
    findings = match.compare(ref, master, manifest)["widths"]["1440"]["findings"]
    assert "card (e1): content too sparse: 2 elements vs 23 in the reference (needs at least 40%)" in findings
    assert "card (e1): missing control, graphic, rows content that the reference has" in findings


def test_repeated_children_count_as_rows():
    els = [element(0, -1, w=1440, h=800), element(1, 0, w=600, h=400)]
    els += [element(2 + k, 1, d=2, x=10 + 60 * k, y=10, w=50, h=30) for k in range(3)]
    kinds = match.content_kinds(cap.sanitize(reply(els, height=800)), 1)
    assert kinds["kinds"] == ["rows"] and kinds["count"] == 3 and kinds["depth"] == 1


def test_decorative_regions_skip_density_type_and_spacing():
    ref, master, manifest = density_caps(20, ("svg",), 1, (), decorative=True)
    ref["1440"]["els"][2]["fs"] = 11
    result = match.compare(ref, master, manifest)
    assert result["passed"], result["widths"]["1440"]["findings"]
    assert result["widths"]["1440"]["pairs"][0]["density"] is None
    assert 11 not in result["widths"]["1440"]["type"]["reference"]


def test_small_regions_only_check_kinds():
    ref, master, manifest = density_caps(2, (), 1, ())
    findings = match.compare(ref, master, manifest)["widths"]["1440"]["findings"]
    assert [f for f in findings if "has no partner" not in f] == [], findings
    ref, master, manifest = density_caps(2, ("svg",), 1, ())
    assert not match.compare(ref, master, manifest)["passed"]


def test_decorative_must_be_boolean():
    with pytest.raises(match.ManifestError, match="decorative"):
        match.load_manifest({"regions": [{"ref": "e1", "id": "a", "decorative": "yes"}]})


def test_ui1_round5_wireframe_card_fails_density_but_nothing_else():
    """Regression: this box-only card passed UI-1 at score 100. Its boxes still match; density rejects it."""
    from pathlib import Path

    fixture = json.loads((Path(__file__).parent / "fixtures" / "wireframe_card.json").read_text())
    result = match.compare({"1440": fixture["reference"]}, {"1440": fixture["master"]},
                           match.load_manifest(fixture["manifest"]))
    findings = result["widths"]["1440"]["findings"]
    assert not result["passed"]
    assert "card-1 (e1): content too sparse: 10 elements vs 35 in the reference (needs at least 40%)" in findings
    assert "card-1 (e1): missing graphic content that the reference has" in findings
    boxes = [f for f in findings if "off by" in f or "columns" in f]
    assert boxes == [], "its boxes match; density (and, since UI-2, region style) is what rejects it"
    assert "card-1 (e1): shadow in the reference only" in findings
