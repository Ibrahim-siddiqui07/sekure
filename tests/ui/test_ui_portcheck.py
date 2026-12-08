import contextlib
import json
import os
import sys
import time
from pathlib import Path

import pytest

from sekure import cli
from sekure.ui import capture as cap
from sekure.ui import port, portcheck

from .canned import section
from .fakes import FakeAgentBrowser
from .test_ui_cli import MASTER_HTML
from .test_ui_port import NEXT_V4, project

WIDTHS = (1440, 768, 390)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    fake = FakeAgentBrowser(tmp_path, monkeypatch)
    master = {str(w): section(width=w, refs=True) for w in WIDTHS}
    fake.set_captures({str(w): section(width=w) for w in WIDTHS}, master, master)
    return fake


@contextlib.contextmanager
def fake_server(*_args, **_kwargs):
    yield "http://127.0.0.1:9"


def setup(tmp_path):
    root = project(tmp_path, **NEXT_V4)
    run = cap.new_run_id()
    cap.write_json(cap.run_dir(run) / "capture.json",
                   {"version": cap.SCHEMA_VERSION, "widths": {str(w): cap.sanitize(section(width=w)) for w in WIDTHS}})
    master = tmp_path / "master" / "master.html"
    master.parent.mkdir()
    master.write_text(MASTER_HTML)
    return root, run, master


def check(tmp_path, **kw):
    root, run, master = setup(tmp_path)
    kw.setdefault("run_project", True)
    return portcheck.check(root, run, master, "/sekure-preview", server_factory=fake_server, **kw)


def test_identical_port_passes_with_diff_and_region_numbers(fake, tmp_path):
    report = check(tmp_path)
    assert report["passed"], report
    for width in ("1440", "768", "390"):
        result = report["widths"][width]
        assert result["diff_pct"] == 0.0 and result["passed"]
        assert set(result["regions"]) == {"root", "title", "grid", "card-1", "card-2", "card-3"}
        assert result["diff_image"].endswith(f"port-diff-{width}.png")
    assert "token discipline and HTML parse" in report["not_run"][0]
    assert [g["name"] for g in report["gates"]] == ["a11y", "focus", "motion", "overflow", "contrast"]
    assert all(g["passed"] for g in report["gates"])
    calls = fake.calls()
    opened = [c[-1] for c in calls if c[0] == "open"]
    assert "http://127.0.0.1:9/sekure-preview" in opened
    diffs = [c for c in calls if c[0] == "diff"]
    assert all(c[c.index("--selector") + 1] == '[data-ref="root"]' for c in diffs)


def test_pixel_diff_over_one_percent_fails_and_names_hot_regions(fake, tmp_path):
    fake.env("FAKE_AB_MISMATCH", "2.5")
    fake.env("FAKE_AB_REDPX", "4.0")
    report = check(tmp_path)
    result = report["widths"]["1440"]
    assert not report["passed"] and not result["passed"]
    assert "pixels differ from the master: 2.50% (limit 1%)" in result["findings"]
    assert result["regions"]["card-1"] == 4.0
    assert any(n.startswith("most different regions: ") and "card-1 4.0%" in n for n in result["notes"])


def test_size_mismatch_is_a_finding_not_a_crash(fake, tmp_path):
    fake.env("FAKE_AB_DIM", "1")
    report = check(tmp_path)
    result = report["widths"]["1440"]
    assert not report["passed"] and result["diff_pct"] == 100.0 and result["diff_image"] is None
    assert "port is 1440x700px, master 1440x520px; no pixel diff" in result["findings"]
    assert result["regions"] == {}


def test_boxes_within_1px_and_precision_against_the_master(fake, tmp_path):
    master = {str(w): section(width=w, refs=True) for w in WIDTHS}
    shifted = {str(w): section(width=w, refs=True, shift=1.5) for w in WIDTHS}
    for cap_ in shifted.values():
        cap_["els"][4]["fw"] = 700
        cap_["ts"].append([0, 700, 0, 1, 18.5, 0.30, 0.13])
        cap_["els"][4]["s"] = 1
        cap_["els"][5].update(r=4)
    fake.set_captures({str(w): section(width=w) for w in WIDTHS}, master, shifted)
    report = check(tmp_path)
    found = report["widths"]["1440"]["findings"]
    assert "card-1: x off by 1.5px (limit 1px)" in found
    assert any(f.startswith("card-2: font-weight 700 vs master 400") for f in found)
    assert any(f.startswith("card-2: type heavier than the master") for f in found)
    assert "card-3: radius 4px vs master 12px (limit 1px)" in found
    assert report["failing_regions"]["1440"] == ["card-1", "card-2", "card-3"]


def test_missing_ref_in_the_port_and_missing_local_font(fake, tmp_path):
    master = {str(w): section(width=w, refs=True) for w in WIDTHS}
    port_caps = {str(w): section(width=w, refs=True) for w in WIDTHS}
    for cap_ in port_caps.values():
        del cap_["refs"]["card-3"]
        cap_["ts"][0][3] = 0
    fake.set_captures({str(w): section(width=w) for w in WIDTHS}, master, port_caps)
    report = check(tmp_path)
    result = report["widths"]["1440"]
    assert "card-3: data-ref missing in the port" in result["findings"]
    assert any("no web font matched in the port (master uses one)" in f for f in result["findings"])


def test_round_limit_and_rendering(fake, tmp_path):
    root, run, master = setup(tmp_path)
    for _ in range(portcheck.ROUND_LIMIT):
        report = portcheck.check(root, run, master, "/p", server_factory=fake_server, run_project=True)
    assert report["round"] == portcheck.ROUND_LIMIT
    text = portcheck.render(report)
    assert text.startswith(f"sekure ui port-check: round 5/5, run {run}: PASS")
    assert "round limit reached" in text and "1440px: diff 0.00% (limit 1%) ok" in text
    assert "diff images (red = differs from the master):" in text


def test_route_must_be_a_plain_path(fake, tmp_path):
    root, run, master = setup(tmp_path)
    with pytest.raises(port.PortError, match="route"):
        portcheck.check(root, run, master, "http://evil.example/", server_factory=fake_server, run_project=True)


def test_cli_port_and_port_check(fake, tmp_path, capsys, monkeypatch):
    root, run, master = setup(tmp_path)
    from sekure.ui import tokens
    tokens.write_tokens(run, None)
    assert cli.main(["ui", "port", str(root), "--run", run]) == 0
    out = capsys.readouterr().out
    assert "stack: Next.js 16.0.7, Tailwind CSS v4" in out and "app/sekure/theme.css" in out
    monkeypatch.setattr(portcheck, "Server", fake_server)
    fake.env("FAKE_AB_MISMATCH", "3")
    assert cli.main(["ui", "port-check", str(root), "--run", run, "--master", str(master),
                     "--route", "/sekure-preview", "--run-project"]) == 1
    assert "pixels differ from the master: 3.00%" in capsys.readouterr().out
    assert cli.main(["ui", "port", str(tmp_path / "nowhere"), "--run", run]) == 2
    assert "no package.json" in capsys.readouterr().err


# ---------- the build-and-serve lifecycle, with a stand-in for the project's CLI ----------

FAKE_NEXT = r'''#!{python}
import http.server, os, sys
if sys.argv[1] == "build":
    sys.exit(int(os.environ.get("FAKE_NEXT_BUILD_EXIT", "0")))
if os.environ.get("FAKE_NEXT_DIE"):
    sys.exit(3)
port = int(sys.argv[sys.argv.index("-p") + 1])
assert sys.argv[sys.argv.index("-H") + 1] == "127.0.0.1"
open(os.environ["FAKE_NEXT_PID"], "w").write(str(os.getpid()))
http.server.HTTPServer(("127.0.0.1", port), http.server.SimpleHTTPRequestHandler).serve_forever()
'''


def with_fake_next(tmp_path, monkeypatch):
    root = project(tmp_path, **NEXT_V4)
    tool = root / "node_modules" / ".bin" / "next"
    tool.parent.mkdir(parents=True)
    tool.write_text(FAKE_NEXT.replace("{python}", sys.executable))
    tool.chmod(0o755)
    monkeypatch.setenv("FAKE_NEXT_PID", str(tmp_path / "pid"))
    return root


def test_server_builds_serves_locally_and_stops_the_process_group(tmp_path, monkeypatch):
    root = with_fake_next(tmp_path, monkeypatch)
    with port.Server(port.detect(root), root, tmp_path / "log.txt") as url:
        assert url.startswith("http://127.0.0.1:")
        pid = int((tmp_path / "pid").read_text())
        os.kill(pid, 0)
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_server_reports_build_failures_and_early_exits(tmp_path, monkeypatch):
    root = with_fake_next(tmp_path, monkeypatch)
    monkeypatch.setenv("FAKE_NEXT_BUILD_EXIT", "1")
    with pytest.raises(port.PortError, match="build failed"):
        with port.Server(port.detect(root), root, tmp_path / "log.txt"):
            pass
    monkeypatch.delenv("FAKE_NEXT_BUILD_EXIT")
    monkeypatch.setenv("FAKE_NEXT_DIE", "1")
    with pytest.raises(port.PortError, match="exited early"):
        with port.Server(port.detect(root), root, tmp_path / "log.txt"):
            pass


def test_server_needs_installed_dependencies(tmp_path):
    root = project(tmp_path, **NEXT_V4)
    with pytest.raises(port.PortError, match="install the project's dependencies"):
        port.commands(port.detect(root), root, 4000)


def test_real_diff_and_red_pixel_count_per_region(tmp_path, real_ab):
    from sekure.ui import browser as uib
    from .canned import element

    page = '<!doctype html><body style="margin:0"><div id="s" style="width:400px;height:200px;background:#fff">' \
           '<div style="margin-left:{x}px;width:100px;height:100px;background:#123"></div></div>'
    (tmp_path / "a.html").write_text(page.format(x=0))
    (tmp_path / "b.html").write_text(page.format(x=50))
    with uib.Session() as session:
        session.open((tmp_path / "a.html").as_uri())
        session.viewport(600, 400)
        base = session.screenshot(tmp_path / "a.png", selector="#s")
        session.open((tmp_path / "b.html").as_uri())
        diff = session.diff(base, tmp_path / "d.png", selector="#s")
        master = {"els": [element(0, -1, w=400, h=200), element(1, 0, w=200, h=100), element(2, 0, x=200, w=200, h=200)],
                  "root": {"x": 0, "y": 0, "w": 400, "h": 200}, "refs": {"left": 1, "right": 2}}
        regions = portcheck.region_diff(session, tmp_path, "t", tmp_path / "d.png", master, ["left", "right"])
    assert diff["mismatchPercentage"] == pytest.approx(12.5, abs=0.5)
    assert regions["left"] == pytest.approx(50.0, abs=2) and regions["right"] == 0.0


def test_commands_use_absolute_paths_for_a_relative_project(tmp_path, monkeypatch):
    root = with_fake_next(tmp_path, monkeypatch)
    monkeypatch.chdir(tmp_path)
    build, serve = port.commands(port.detect(Path(root.name)), Path(root.name), 4000)
    assert Path(build[0]).is_absolute() and serve[-4:] == ["-H", "127.0.0.1", "-p", "4000"]


def test_a_round_that_fails_to_serve_does_not_use_up_a_round(fake, tmp_path):
    root, run, master = setup(tmp_path)

    @contextlib.contextmanager
    def broken(*_a, **_k):
        raise port.PortError("build failed (exit 1)")
        yield

    with pytest.raises(port.PortError):
        portcheck.check(root, run, master, "/p", server_factory=broken, run_project=True)
    assert portcheck.check(root, run, master, "/p", server_factory=fake_server, run_project=True)["round"] == 1


def test_identical_screenshots_have_no_diff_image(fake, tmp_path):
    fake.env("FAKE_AB_REAL_DIFF", "1")
    report = check(tmp_path)
    result = report["widths"]["390"]
    assert report["passed"] and result["diff_image"] is None
    assert result["regions"] == {k: 0.0 for k in ("root", "title", "grid", "card-1", "card-2", "card-3")}
    assert "pixel-identical to the master (no diff image is written)" in result["notes"]
    assert "390px: pixel-identical, no diff image" in portcheck.render(report)


def with_card_text(cap_, title_fw=500, title_style=None, body_dx=0.0):
    """card-1 gets a small 500 title and a large 400 body, so its dominant 16px style stays 400."""
    from .canned import element

    els = cap_["els"]
    card = els[3]
    title = element(4, 3, d=3, x=card["x"] + 24, y=card["y"] + 24, w=60, h=20, t=1, fs=16, fw=title_fw,
                    s=title_style if title_style is not None else 1, eb=[255, 255, 255])
    body = element(5, 3, d=3, x=card["x"] + 24 + body_dx, y=card["y"] + 60, w=300, h=200, t=1, fs=16,
                   eb=[255, 255, 255])
    els[4:4] = [title, body]
    for k, el in enumerate(els):
        el["i"] = k
        if k > 5 and el["p"] >= 4:
            el["p"] += 2
    cap_["refs"] = {**cap_["refs"], "card-2": 6, "card-3": 7}
    cap_["total"] = len(els)
    cap_["ts"].append([0, 500, 0, 1, 18.1488, 0.2613, 0.1146])
    cap_["ts"].append([0, 600, 0, 1, 18.4, 0.29, 0.13])
    return cap_


def test_a_small_text_one_weight_too_heavy_is_caught_per_element(fake, tmp_path):
    master = {str(w): with_card_text(section(width=w, refs=True)) for w in WIDTHS}
    heavy = {str(w): with_card_text(section(width=w, refs=True), title_fw=600, title_style=2, body_dx=2)
             for w in WIDTHS}
    fake.set_captures({str(w): section(width=w) for w in WIDTHS}, master, heavy)
    report = check(tmp_path)
    found = report["widths"]["1440"]["findings"]
    assert not any("type heavier" in f for f in found), "the dominant 16px style is still 400"
    assert "card-1: text 2 (16px at 24,24): font-weight 600 vs master 500" in found
    assert "card-1: text 3 (16px at 24,60): moved 2px (limit 1px)" in found
    assert report["failing_regions"]["1440"] == ["card-1"]


def test_text_count_mismatch_is_reported_once(fake, tmp_path):
    master = {str(w): with_card_text(section(width=w, refs=True)) for w in WIDTHS}
    fewer = {str(w): section(width=w, refs=True) for w in WIDTHS}
    fake.set_captures({str(w): section(width=w) for w in WIDTHS}, master, fewer)
    found = check(tmp_path)["widths"]["1440"]["findings"]
    assert "card-1: 1 text elements in the port vs 3 in the master" in found



def test_port_dom_quality_gates_fail_when_accessibility_is_dropped(fake, tmp_path):
    fake.env("FAKE_AB_PORT_A11Y", json.dumps({"main": 0, "img": ["plan-1"], "controls": ["form", "x<y"],
                                               "focusables": 3, "focusVisible": 0, "animated": 1,
                                               "reducedMotion": 0, "unfocused": ["plan-1", "plan-1"]}))
    report = check(tmp_path)
    assert not report["passed"]
    found = {g["name"]: [f["message"] for f in g["findings"]] for g in report["gates"]}
    assert found["a11y"] == ["no <main> landmark", "image without alt text in plan-1",
                             "form control without a label in form", "form control without a label in (element)"]
    assert found["focus"] == ["3 focusable elements but no :focus-visible style",
                              "no visible focus indicator (computed style after focus) on 2 elements in plan-1"]
    assert found["motion"] == ["animations or transitions without @media (prefers-reduced-motion)"]
    assert "gates: a11y FAIL (4) | focus FAIL (2) | motion FAIL (1)" in portcheck.render(report)


def test_real_port_dom_gates(tmp_path, real_ab):
    from sekure.ui import browser as uib

    page = tmp_path / "p.html"
    page.write_text('<!doctype html><html><head><style>a{transition:color .2s}.unused{animation:spin 1s}</style></head><body>'
                    '<div data-ref="hero"><img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">'
                    '<input type="text"><label>Name <input type="text"></label><a href="#x">x</a></div></body></html>')
    with uib.Session() as session:
        session.open(page.as_uri())
        result = portcheck.port_dom(session)
    assert result == {"main": 0, "img": ["hero"], "controls": ["hero"], "focusables": 3, "focusVisible": 0,
                      "animated": 1, "reducedMotion": 0, "unfocused": []}


def test_real_port_dom_focus_is_read_from_computed_style_after_focus(tmp_path, real_ab):
    """outline:none with nothing in its place leaves no visible focus; the browser default ring or a custom
    :focus-visible ring both count."""
    from sekure.ui import browser as uib

    page = tmp_path / "p.html"
    page.write_text('<!doctype html><html><head><style>.bare{outline:none}.ring:focus-visible{outline:none;'
                    'box-shadow:0 0 0 2px #36f}</style></head><body><main data-ref="cta"><button>a</button>'
                    '<button class="bare">b</button><button class="bare ring">c</button></main></body></html>')
    with uib.Session() as session:
        session.open(page.as_uri())
        result = portcheck.port_dom(session)
    assert result["unfocused"] == ["cta"] and result["focusVisible"] == 1


def test_real_port_dom_ignores_motion_rules_that_style_nothing_on_the_page(tmp_path, real_ab):
    from sekure.ui import browser as uib

    page = tmp_path / "p.html"
    page.write_text('<!doctype html><html><head><style>.other-page{transition:color .2s}</style></head><body><main>'
                    '<a href="#x">x</a></main></body></html>')
    with uib.Session() as session:
        session.open(page.as_uri())
        assert portcheck.port_dom(session)["animated"] == 0


FAKE_GROUP = r'''#!{python}
import os, socket, subprocess, sys, time
mode = os.environ["FAKE_MODE"]
# a long-lived child in the same process group, like a Next.js worker
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
open(os.environ["FAKE_PIDS"], "a").write(f"{os.getpid()} {child.pid}\n")
if sys.argv[1] == "build":
    if mode == "slow-build":
        time.sleep(60)
    sys.exit(0)
if mode == "die":
    sys.exit(3)
p = int(sys.argv[sys.argv.index("-p") + 1])
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", p)); s.listen(5)
reply = b"garbage\r\n\r\n" if mode == "garbage" else b"HTTP/1.0 200 OK\r\nContent-Length: 2\r\n\r\nok"
while True:
    c, _ = s.accept(); c.recv(4096); c.sendall(reply); c.close()
'''


def group_project(tmp_path, monkeypatch, mode):
    root = project(tmp_path, **NEXT_V4)
    tool = root / "node_modules" / ".bin" / "next"
    tool.parent.mkdir(parents=True)
    tool.write_text(FAKE_GROUP.replace("{python}", sys.executable))
    tool.chmod(0o755)
    monkeypatch.setenv("FAKE_MODE", mode)
    monkeypatch.setenv("FAKE_PIDS", str(tmp_path / "pids"))
    return root


def all_pids(tmp_path):
    return [int(p) for line in (tmp_path / "pids").read_text().split("\n") if line for p in line.split()]


def gone(pids, wait=5.0):
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        alive = []
        for pid in pids:
            try:
                os.kill(pid, 0)
                alive.append(pid)
            except ProcessLookupError:
                pass
        if not alive:
            return True
        time.sleep(0.1)
    for pid in alive:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, 9)
    return False


def test_server_answering_garbage_is_a_port_error_and_its_whole_group_stops(tmp_path, monkeypatch):
    root = group_project(tmp_path, monkeypatch, "garbage")
    with pytest.raises(port.PortError, match="not a valid HTTP response"):
        with port.Server(port.detect(root), root, tmp_path / "log.txt"):
            pass
    assert gone(all_pids(tmp_path))


def test_server_that_dies_early_still_has_its_children_stopped(tmp_path, monkeypatch):
    root = group_project(tmp_path, monkeypatch, "die")
    with pytest.raises(port.PortError, match="exited early"):
        with port.Server(port.detect(root), root, tmp_path / "log.txt"):
            pass
    assert gone(all_pids(tmp_path))


def test_build_timeout_stops_the_whole_build_group(tmp_path, monkeypatch):
    root = group_project(tmp_path, monkeypatch, "slow-build")
    monkeypatch.setattr(port, "BUILD_TIMEOUT", 1.0)
    with pytest.raises(port.PortError, match="build took longer"):
        with port.Server(port.detect(root), root, tmp_path / "log.txt"):
            pass
    assert gone(all_pids(tmp_path))


def test_sigterm_to_the_holder_stops_the_server_group(tmp_path, monkeypatch):
    import signal
    import subprocess

    root = group_project(tmp_path, monkeypatch, "serve")
    code = (f"import sys, time; sys.path.insert(0, {str(Path(port.__file__).parents[2])!r})\n"
            "from pathlib import Path\nfrom sekure.ui import port\n"
            f"root = Path({str(root)!r})\n"
            f"with port.Server(port.detect(root), root, Path({str(tmp_path / 'log.txt')!r})) as url:\n"
            "    print('ready', flush=True); time.sleep(60)\n")
    holder = subprocess.Popen([sys.executable, "-I", "-c", code], stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline().strip() == "ready"
    holder.send_signal(signal.SIGTERM)
    assert holder.wait(timeout=20) != 0
    assert gone(all_pids(tmp_path))


def test_exit_cleanup_kills_the_group_even_after_the_leader_exited(tmp_path, monkeypatch):
    root = group_project(tmp_path, monkeypatch, "serve")
    server = port.Server(port.detect(root), root, tmp_path / "log.txt")
    server.__enter__()
    leader, child = all_pids(tmp_path)[-2:]
    os.kill(leader, 9)
    server.proc.wait()
    server.__exit__(None, None, None)
    assert gone([child])


@pytest.mark.parametrize("error", ["http", "similarity"])
def test_cli_maps_http_and_similarity_errors_to_exit_2_without_a_traceback(tmp_path, monkeypatch, capsys, error):
    import http.client

    from sekure.ui import browser as uib, similarity

    def boom(*a, **k):
        raise http.client.BadStatusLine("garbage") if error == "http" else similarity.SimilarityError("bad png")

    monkeypatch.setattr(uib, "require_tool", lambda: None)
    monkeypatch.setattr(portcheck, "check", boom)
    assert cli.main(["ui", "port-check", str(tmp_path), "--run", "x", "--master", "m.html", "--run-project"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("sekure: ") and "Traceback" not in err and len(err.strip().splitlines()) == 1


def test_port_check_needs_explicit_consent_to_run_project_code(fake, tmp_path, capsys, monkeypatch):
    root, run, master = setup(tmp_path)
    with pytest.raises(port.PortError, match="--run-project"):
        portcheck.check(root, run, master, "/sekure-preview", server_factory=fake_server)
    from sekure.ui import browser as uib
    monkeypatch.setattr(uib, "require_tool", lambda: None)
    assert cli.main(["ui", "port-check", str(root), "--run", run, "--master", str(master)]) == 2
    err = capsys.readouterr().err
    assert "runs the project's own code" in err and "next build" in err and "ask the user" in err
    assert not (cap.run_dir(run) / "port-rounds").exists() or not any((cap.run_dir(run) / "port-rounds").iterdir())


def test_secret_looking_variables_are_withheld_from_the_build_unless_kept(fake, tmp_path, monkeypatch):
    for name in ("GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY", "NPM_AUTH", "DB_PASSWORD", "GCP_CREDENTIALS", "API_KEY"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("SEKURE_PLAIN", "y")
    env, dropped = port.build_env(keep=False)
    assert dropped >= 6 and "GITHUB_TOKEN" not in env and "API_KEY" not in env and env["SEKURE_PLAIN"] == "y"
    assert "PATH" in env and "HOME" in env
    assert port.build_env(keep=True)[1] == 0
    seen = {}

    @contextlib.contextmanager
    def spy(*args, **kwargs):
        seen.update(kwargs)
        yield "http://127.0.0.1:9"

    root, run, master = setup(tmp_path)
    report = portcheck.check(root, run, master, "/sekure-preview", server_factory=spy, run_project=True)
    assert "GITHUB_TOKEN" not in seen["env"] and report["env"] == {"withheld": dropped, "kept": False}
    assert f"env: {dropped} secret-looking variables withheld from the build and server" in portcheck.render(report)
    report = portcheck.check(root, run, master, "/sekure-preview", server_factory=spy, run_project=True,
                             keep_env=True)
    assert seen["env"]["GITHUB_TOKEN"] == "x" and report["env"] == {"withheld": 0, "kept": True}
