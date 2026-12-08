"""Eyedropper, region palettes and the media colour check (numbers from screenshots, never the pixels)."""
import pytest

from sekure.ui import browser as uib
from sekure.ui import capture as cap
from sekure.ui import match, palette

from .canned import element, reply
from .fakes import FakeAgentBrowser


@pytest.fixture
def fake(tmp_path, monkeypatch):
    return FakeAgentBrowser(tmp_path, monkeypatch)


def test_buckets_merge_into_a_palette_by_area():
    buckets = [[200, 120, 60, 50], [204, 122, 58, 30], [20, 20, 20, 15], [90, 140, 220, 5]]
    out = palette.merge(buckets, 3)
    assert [c["hex"] for c in out] == ["#c8783c", "#141414", "#5a8cdc"] and out[0]["share"] == 0.8
    assert len(out) == 3 and abs(sum(c["share"] for c in out) - 1.0) < 1e-6
    # shares are of the whole crop, not of the buckets returned (a photo has many more than 32)
    assert palette.merge(buckets, 1, total=200)[0]["share"] == 0.4


def test_reply_is_sanitised():
    for bad in ([[1, [[300, 0, 0, 1]]]], [[1, [["x", 0, 0, 1]]]], [], [[[1, 2, 3, 4]]], [[-1, []]], [[1, [[1, 2, 3, 4]]]]):
        with pytest.raises(palette.PaletteError):
            palette.sanitize(bad, 1)
    assert palette.sanitize([[9, [[1, 2, 3, 4]]]], 1) == [(9.0, [[1.0, 2.0, 3.0, 4.0]])]


def media_caps(master_bg):
    ref = cap.sanitize(reply([element(0, -1, w=800, h=400), element(1, 0, x=100, y=50, w=300, h=300),
                              element(2, 1, d=2, x=120, y=70, w=260, h=150, k=4, rp=1)], width=800, height=400))
    master = cap.sanitize(reply([element(0, -1, w=800, h=400), element(1, 0, x=100, y=50, w=300, h=300),
                                 element(2, 1, d=2, x=120, y=70, w=260, h=150, bg=master_bg)], width=800,
                                height=400, refs={"root": 0, "card-6": 1}), with_refs=True)
    return ref, master


def test_media_placeholder_must_use_the_reference_colours(fake, tmp_path):
    ref, master = media_caps([200, 120, 60, 1])
    regions = match.load_manifest({"regions": [{"ref": "e1", "id": "card-6"}]})
    for name in ("r.png", "m.png"):
        (tmp_path / name).write_bytes(b"\x89PNG fake")
    warm = '[[[200, 120, 60, 92], [30, 30, 30, 8]], [[198, 118, 62, 95], [30, 30, 30, 2]]]'
    fake.env("FAKE_AB_PALETTE", warm)
    with uib.Session() as session:
        found, record = palette.media(session, tmp_path, "800", tmp_path / "r.png", tmp_path / "m.png", ref, master,
                                      regions)
    assert found == [] and record[0]["region"] == "card-6" and record[0]["reference"][0]["hex"] == "#c8783c"
    cold = '[[[200, 120, 60, 92], [30, 30, 30, 8]], [[40, 60, 140, 95], [30, 30, 30, 2]]]'
    fake.env("FAKE_AB_PALETTE", cold)
    with uib.Session() as session:
        found, _ = palette.media(session, tmp_path, "800", tmp_path / "r.png", tmp_path / "m.png", ref, master,
                                 regions)
    assert found[0].startswith("card-6: media 260x150 at 20,20: reference colour #c8783c (92%) is not in the "
                               "master's placeholder (nearest #283c8c, ΔE ")
    assert found[0].endswith("limit 10)")


def test_pick_reads_one_pixel_and_a_region_palette(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "home"))
    fake.env("FAKE_AB_PALETTE", "[[[138, 143, 152, 1]]]")
    run = cap.new_run_id()
    shot = cap.run_dir(run) / "ref" / "1440.png"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(b"\x89PNG fake")
    data = reply([element(0, -1, w=1440, h=500), element(1, 0, x=10, y=10, w=300, h=200)], width=1440, height=500)
    data = {**cap.sanitize(data), "shot": str(shot)}
    cap.write_json(cap.run_dir(run) / "capture.json", {"version": 5, "code": 3, "widths": {"1440": data}})
    assert palette.pick(run, at=(40, 30)) == {"width": "1440", "at": [40, 30], "hex": "#8a8f98", "rgb": [138, 143, 152]}
    fake.env("FAKE_AB_PALETTE", "[[[200, 120, 60, 60], [30, 30, 30, 40]]]")
    out = palette.pick(run, region="e1", count=2)
    assert out["region"] == "e1" and [c["hex"] for c in out["palette"]] == ["#c8783c", "#1e1e1e"]
    with pytest.raises(cap.CaptureError, match="outside"):
        palette.pick(run, at=(5000, 5))


def test_real_palette_and_pixel(tmp_path, real_ab):
    page = tmp_path / "p.html"
    page.write_text('<!doctype html><body style="margin:0"><div id="s" style="width:200px;height:100px;'
                    'background:linear-gradient(90deg,#c87a3c 50%,#2a3c8c 50%)"></div></body>')
    with uib.Session() as session:
        session.open(page.as_uri())
        session.viewport(400, 300)
        shot = session.screenshot(tmp_path / "s.png", selector="#s")
        crops = palette.read(session, tmp_path, [("ref", (0, 0, 200, 100)), ("ref", (10, 10, 1, 1))],
                             {"ref": (shot, 200)})
    total, buckets = crops[0]
    colours = palette.merge(buckets, 2, total)
    assert {c["hex"] for c in colours} == {"#c87a3c", "#2a3c8c"} and colours[0]["share"] == pytest.approx(0.5, abs=0.02)
    assert palette.merge(crops[1][1], 1, crops[1][0])[0]["hex"] == "#c87a3c"


def test_cli_pick(fake, tmp_path, monkeypatch, capsys):
    from sekure import cli

    test_pick_reads_one_pixel_and_a_region_palette(fake, tmp_path, monkeypatch)
    run = next((tmp_path / "home" / "ui").iterdir()).name
    fake.env("FAKE_AB_PALETTE", "[[[138, 143, 152, 1]]]")
    assert cli.main(["ui", "pick", run, "--at", "40,30"]) == 0
    assert capsys.readouterr().out.startswith("#8a8f98 rgb(138, 143, 152)")
    fake.env("FAKE_AB_PALETTE", "[[[200, 120, 60, 60], [30, 30, 30, 40]]]")
    assert cli.main(["ui", "pick", run, "--region", "e1", "--palette", "2"]) == 0
    assert "#c8783c  60%" in capsys.readouterr().out
    assert cli.main(["ui", "pick", run]) == 2
    assert cli.main(["ui", "pick", run, "--at", "9999,1"]) == 2


def test_media_crops_are_cut_to_their_frame(fake, tmp_path):
    """An avatar photo larger than its 24 px round frame: the crop and the placeholder are the frame's size."""
    ref = cap.sanitize(reply([element(0, -1, w=800, h=400), element(1, 0, x=100, y=50, w=300, h=300),
                              element(2, 1, d=2, x=120, y=70, w=24, h=24, r=9999),
                              element(3, 2, d=3, x=100, y=60, w=106, h=70, k=4, rp=1)], width=800, height=400))
    master = cap.sanitize(reply([element(0, -1, w=800, h=400), element(1, 0, x=100, y=50, w=300, h=300),
                                 element(2, 1, d=2, x=120, y=70, w=24, h=24, r=9999, bg=[90, 60, 40, 1])],
                                width=800, height=400, refs={"root": 0, "card-2": 1}), with_refs=True)
    for name in ("r.png", "m.png"):
        (tmp_path / name).write_bytes(b"\x89PNG fake")
    fake.env("FAKE_AB_PALETTE", '[[[90, 60, 40, 500], [20, 20, 20, 76]], [[90, 60, 40, 500], [20, 20, 20, 76]]]')
    regions = match.load_manifest({"regions": [{"ref": "e1", "id": "card-2"}]})
    with uib.Session() as session:
        found, record = palette.media(session, tmp_path, "800", tmp_path / "r.png", tmp_path / "m.png", ref, master,
                                      regions)
    assert found == [] and record[0]["where"] == "media 24x24 at 20,20"


def test_pick_region_reads_only_the_visible_part(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("SEKURE_HOME", str(tmp_path / "home"))
    run = cap.new_run_id()
    shot = cap.run_dir(run) / "ref" / "1440.png"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(b"\x89PNG fake")
    data = reply([element(0, -1, w=1440, h=500), element(1, 0, x=10, y=10, w=24, h=24, r=9999),
                  element(2, 1, d=2, x=0, y=0, w=106, h=70, k=4, rp=1)], width=1440, height=500)
    cap.write_json(cap.run_dir(run) / "capture.json",
                   {"version": 6, "code": 4, "widths": {"1440": {**cap.sanitize(data), "shot": str(shot)}}})
    palette.pick(run, region="e2")
    script = [s for s in fake.scripts() if "__SEKURE_PALETTE__" in s][-1]
    assert '"crops": [["ref", 10, 10, 24, 24]]' in script


def test_media_under_a_transparent_layer_is_not_checked(fake, tmp_path):
    ref = cap.sanitize(reply([element(0, -1, w=800, h=400), element(1, 0, x=100, y=50, w=300, h=300),
                              element(2, 1, d=2, x=120, y=70, w=100, h=100, op=0, v=0),
                              element(3, 2, d=3, x=120, y=70, w=40, h=40, k=4, rp=1)], width=800, height=400))
    master = cap.sanitize(reply([element(0, -1, w=800, h=400), element(1, 0, x=100, y=50, w=300, h=300)],
                                width=800, height=400, refs={"root": 0, "card": 1}), with_refs=True)
    regions = match.load_manifest({"regions": [{"ref": "e1", "id": "card"}]})
    with uib.Session() as session:
        assert palette.media(session, tmp_path, "800", tmp_path / "r.png", tmp_path / "m.png", ref, master,
                             regions) == ([], [])
