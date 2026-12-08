import json
from pathlib import Path

import pytest

from sekure.ui import browser as uib
from sekure.ui import capture as cap
from sekure.ui import match, similarity

from .canned import element, section
from .fakes import tiny_png

MANIFEST = {"regions": [{"ref": "e1", "id": "title"}, {"ref": "e2", "id": "grid"}, {"ref": "e3", "id": "card-1"},
                        {"ref": "e4", "id": "card-2", "decorative": True}]}


def caps():
    return cap.sanitize(section()), cap.sanitize(section(refs=True), with_refs=True)


def test_pairs_skip_decorative_small_and_hidden():
    ref, master = caps()
    master["els"][3]["v"] = 0
    regions = match.load_manifest(MANIFEST)
    assert [r.id for r, *_ in similarity.pairs(ref, master, regions)] == ["title", "grid"]
    ref["els"][1]["h"] = 10
    assert [r.id for r, *_ in similarity.pairs(ref, master, regions)] == ["grid"]


def test_mostly_photo_regions_are_not_gated():
    ref, _ = caps()
    card = ref["els"][3]
    photo = dict(card, i=6, p=3, d=3, k=4, rp=1, t=0, w=card["w"], h=200)
    ref["els"].insert(4, photo)
    for k, el in enumerate(ref["els"]):
        el["i"] = k
    assert similarity.media_share(ref, 3) > similarity.MEDIA_SHARE
    assert similarity.ungated_reason(ref, 3) == "mostly photo or video"
    assert similarity.ungated_reason(ref, 2) == ""


def test_media_share_counts_nested_media_once_and_clips_to_the_region():
    ref, _ = caps()
    card = ref["els"][3]
    picture = dict(card, i=4, p=3, d=3, k=4, rp=1, t=0, x=card["x"] - 500, w=card["w"] + 500, h=60)
    img = dict(picture, i=5, p=4, d=4)
    ref["els"][4:4] = [picture, img]
    for k, el in enumerate(ref["els"]):
        el["i"] = k
    share = similarity.media_share(ref, 3)
    assert share == pytest.approx(60 / card["h"]), "one clipped picture, its img not counted again"


def test_text_only_regions():
    ref, _ = caps()
    assert similarity.text_only(ref, 1) and not similarity.text_only(ref, 3) and not similarity.text_only(ref, 0)
    ref["els"][1]["bi"] = 1
    assert not similarity.text_only(ref, 1)


class FakeSession:
    def __init__(self, reply):
        self.reply, self.scripts, self.opened, self.shots = reply, [], [], []

    def open(self, url):
        self.opened.append(url)

    def viewport(self, w, h):
        pass

    def eval(self, script, timeout=0):
        self.scripts.append(script)
        return self.reply

    def screenshot(self, path, selector=None, full=False):
        path.write_bytes(tiny_png())
        self.shots.append(selector)
        return path


def shots(tmp_path):
    a, b = tmp_path / "ref.png", tmp_path / "master.png"
    a.write_bytes(tiny_png())
    b.write_bytes(tiny_png())
    return a, b


def test_measure_reports_gated_and_text_only(tmp_path):
    ref, master = caps()
    a, b = shots(tmp_path)
    session = FakeSession([0.5, 0.9, 0.97])
    sims = similarity.measure(session, tmp_path, "1440", a, b, ref, master, match.load_manifest(MANIFEST))
    assert sims == {"title": {"ssim": 0.5, "gated": False, "why": "text-only region"}, "grid": {"ssim": 0.9, "gated": True},
                    "card-1": {"ssim": 0.97, "gated": True}}
    page = (tmp_path / "ssim-1440.html").read_text()
    assert page.count("data:image/png;base64,") == 2 and "file:" not in page
    assert "/* __SEKURE_SSIM__ 3 */" in session.scripts[0]


@pytest.mark.parametrize("reply", [None, [0.5], [0.5, 2], [0.5, "x"], [0.5, True], {"a": 1}])
def test_measure_rejects_bad_replies(tmp_path, reply):
    ref, master = caps()
    master["els"][2]["v"] = 0
    a, b = shots(tmp_path)
    with pytest.raises(similarity.SimilarityError):
        similarity.measure(FakeSession(reply), tmp_path, "1440", a, b, ref, master, match.load_manifest(MANIFEST))


def test_measure_refuses_non_png(tmp_path):
    ref, master = caps()
    a, b = shots(tmp_path)
    b.write_text("<html>")
    with pytest.raises(similarity.SimilarityError, match="not a usable PNG"):
        similarity.measure(FakeSession([1, 1, 1]), tmp_path, "1440", a, b, ref, master, match.load_manifest(MANIFEST))


def test_findings_gate_only_non_text_regions():
    result = {"passed": True, "findings": [], "notes": [],
              "pairs": [{"id": "title", "ref": "e1", "passed": True}, {"id": "grid", "ref": "e2", "passed": True},
                        {"id": "card-1", "ref": "e3", "passed": True}]}
    similarity.findings(result, {"title": {"ssim": 0.3, "gated": False, "why": "text-only region"},
                                 "grid": {"ssim": 0.9, "gated": True}, "card-1": {"ssim": 0.62, "gated": True}})
    assert result["findings"] == ["card-1 (e3): looks different from the reference (SSIM 0.62, limit 0.7)"]
    assert result["notes"] == ["title (e1): text-only region, SSIM 0.30 (reported, not gated)"]
    assert not result["passed"] and [p["ssim"] for p in result["pairs"]] == [0.3, 0.9, 0.62]
    assert similarity.zoom_targets(result) == ["card-1", "title", "grid"]
    result["pairs"] += [{"id": f"x-{k}", "ref": f"e{9 + k}", "passed": True, "ssim": 0.99} for k in range(12)]
    assert len(similarity.zoom_targets(result)) == 3
    every = similarity.zoom_targets(result, every=True)   # the judge's width: every region, failing first
    assert every[:3] == ["card-1", "title", "grid"] and len(every) == similarity.MAX_ZOOMS_EVERY == 12


def test_zoom_writes_one_crop_per_region(tmp_path):
    ref, master = caps()
    a, b = shots(tmp_path)
    session = FakeSession(True)
    out = similarity.zoom(session, tmp_path, "1440", a, b, ref, master, match.load_manifest(MANIFEST),
                          ["card-1", "title"])
    assert [Path(p).name for p in out] == ["zoom-1440-title.png", "zoom-1440-card-1.png"]
    assert session.shots == ["#z-0", "#z-1"]
    page = (tmp_path / "zoom-1440.html").read_text()
    assert "scale(1.53846)" in page, "wide crops shrink to fit ZOOM_MAX_PX per side"
    assert "reference card-1" in page and "master title" in page
    assert similarity.zoom(session, tmp_path, "1440", a, b, ref, master, match.load_manifest(MANIFEST), []) == []


PAGE = """<!doctype html><html><body style="margin:0;background:#fff">
<div id="s" style="width:400px;height:200px;position:relative;background:#fff">
<div style="position:absolute;left:{x}px;top:20px;width:160px;height:160px;border-radius:{r}px;background:#246"></div>
<p style="position:absolute;left:220px;top:40px;margin:0;font:16px/1.4 sans-serif">{text}</p></div></body></html>"""


def test_real_ssim_separates_shape_changes_from_copy_changes(tmp_path, real_ab):
    def shoot(name, **kw):
        page = tmp_path / f"{name}.html"
        page.write_text(PAGE.format(**kw))
        with uib.Session() as session:
            session.open(page.as_uri())
            session.viewport(600, 400)
            return session.screenshot(tmp_path / f"{name}.png", selector="#s")

    base = shoot("base", x=20, r=12, text="Placeholder copy one")
    copy = shoot("copy", x=20, r=12, text="Different words here")
    moved = shoot("moved", x=200, r=80, text="Placeholder copy one")
    box = {"els": [element(0, -1, w=400, h=200), element(1, 0, w=400, h=200, bg=[255, 255, 255, 1])],
           "root": {"x": 0, "y": 0, "w": 400, "h": 200}}
    master = dict(box, refs={"card": 1})
    regions = match.load_manifest({"regions": [{"ref": "e1", "id": "card"}]})
    with uib.Session() as session:
        same = similarity.measure(session, tmp_path, "a", base, copy, box, master, regions)["card"]["ssim"]
        other = similarity.measure(session, tmp_path, "b", base, moved, box, master, regions)["card"]["ssim"]
    assert same > 0.9 > other, (same, other)


def test_media_cropped_by_a_small_parent_counts_only_the_visible_part():
    ref, _ = caps()
    card = ref["els"][3]
    circle = dict(card, i=4, p=3, d=3, k=0, rp=0, t=0, x=card["x"] + 10, y=card["y"] + 10, w=64, h=64)
    photo = dict(circle, i=5, p=4, d=4, k=4, rp=1, x=card["x"] - 90, w=256, h=171)
    ref["els"][4:4] = [circle, photo]
    for k, el in enumerate(ref["els"]):
        el["i"] = k
    assert similarity.media_share(ref, 3) == pytest.approx(64 * 64 / (card["w"] * card["h"]))


BLOCKS = """<!doctype html><html><body style="margin:0;background:#eee">
<div id="s" style="width:400px;height:240px;position:relative;background:#fff">
<div style="position:absolute;left:{a}px;top:24px;width:168px;height:192px;border-radius:12px;background:#246"></div>
<div style="position:absolute;left:{b}px;top:{top}px;width:168px;height:{h}px;background:#9ab"></div>
</div></body></html>"""


def test_real_ssim_catches_a_gross_layout_change_without_any_text(tmp_path, real_ab):
    """Layout-level mismatch: the panel and the block swap sides and the block changes shape. No text, so the
    margin does not depend on the system font. Small details (a 2 px divider, one moved icon) are below SSIM's
    resolution at 32 px; the detail inventory (test_ui_inventory.py) catches those from the capture numbers."""
    def shoot(name, **kw):
        page = tmp_path / f"{name}.html"
        page.write_text(BLOCKS.format(**kw))
        with uib.Session() as session:
            session.open(page.as_uri())
            session.viewport(600, 400)
            return session.screenshot(tmp_path / f"{name}.png", selector="#s")

    good = shoot("good", a=24, b=208, top=24, h=192)
    same = shoot("same", a=24, b=208, top=24, h=192)
    wrong = shoot("wrong", a=208, b=24, top=96, h=48)
    box = {"els": [element(0, -1, w=400, h=240), element(1, 0, w=400, h=240, bg=[255, 255, 255, 1])],
           "root": {"x": 0, "y": 0, "w": 400, "h": 240}}
    regions = match.load_manifest({"regions": [{"ref": "e1", "id": "card"}]})
    with uib.Session() as session:
        equal = similarity.measure(session, tmp_path, "a", good, same, box, dict(box, refs={"card": 1}),
                                   regions)["card"]["ssim"]
        other = similarity.measure(session, tmp_path, "b", good, wrong, box, dict(box, refs={"card": 1}),
                                   regions)["card"]["ssim"]
    print(f"same {equal:.3f}, gross layout change {other:.3f}")
    assert equal > 0.99 and other < 0.5 < similarity.SSIM_LIMIT, (equal, other)
