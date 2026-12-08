"""One round of the port gate: render the master and the served port at each width, then compare them.

- Pixels: `agent-browser diff screenshot` of the port's root against the master's, at most PIXEL_LIMIT_PCT differing.
- Where: the diff image's red pixels counted inside each data-ref box (in a local canvas page, no Pillow).
- Boxes: every data-ref of the master must exist in the port within BOX_PX on x, y, width and height.
- Precision: the Part A thickness and style checks with the master as the reference.
- Text elements: the port renders the master's own content, so its text elements pair one to one in reading order
  within each region: size, weight, italic, measured thickness, letter-spacing, colour and 1 px position.
- Gates: overflow and contrast from the port's capture. The static gates read HTML and CSS files and do not apply to
  components (TSX), so they are listed under "not_run".
"""
from __future__ import annotations

from collections import Counter

import json
import re
import shutil
import time
from pathlib import Path

from . import capture as cap
from . import check as master_check
from . import gates, match, precision, similarity
from .tokens import delta_e
from .browser import Session
from .port import ROUTE, PortError, Server, build_env, consent_text, detect

PIXEL_LIMIT_PCT = 1.0
BOX_PX = 1.0
TEXT_SIZE_PX = 0.5          # per text element: font size within half a pixel...
MAX_TEXT_FINDINGS = 4       # ...and at most this many text findings per region, then a count
ROUND_LIMIT = 5
MAX_FINDINGS_SHOWN = 10
HOT_REGIONS = 5
NOT_RUN = ["token discipline and HTML parse read the master's HTML and CSS files; they ran on the master only. The "
           "port's landmarks, alt text and labels come from its rendered DOM, visible focus from computed style after "
           "focusing each element, and reduced motion from its loaded stylesheet rules (the capture's anti-flake CSS "
           "zeroes computed animation values, so they can't be read from computed style)"]
MAX_DOM_NAMES = 20
DOM_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")

REDPX_JS = r"""/* __SEKURE_REDPX__ __COUNT__ */ (async () => {
  const a = __ARGS__;
  const img = document.getElementById('diff');
  await img.decode();
  const c = document.createElement('canvas');
  c.width = img.naturalWidth; c.height = img.naturalHeight;
  const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(img, 0, 0);
  const s = img.naturalWidth / a.rootW;
  return a.boxes.map(([x, y, w, h]) => {
    const x0 = Math.max(0, Math.round(x * s)), y0 = Math.max(0, Math.round(y * s));
    const x1 = Math.min(c.width, Math.round((x + w) * s)), y1 = Math.min(c.height, Math.round((y + h) * s));
    if (x1 <= x0 || y1 <= y0) return 0;
    const d = g.getImageData(x0, y0, x1 - x0, y1 - y0).data;
    let red = 0;
    for (let i = 0; i < d.length; i += 4) if (d[i] >= 200 && d[i + 1] <= 80 && d[i + 2] <= 80) red++;
    return Math.round(red / ((x1 - x0) * (y1 - y0)) * 10000) / 100;
  });
})()"""


# The port is the user's own code, so its DOM may be read. Only counts and data-ref ids (or tag names) come back.
PORT_DOM_JS = r"""/* __SEKURE_PORT_A11Y__ */ (() => {
  const q = s => [...document.querySelectorAll(s)];
  const where = el => { const r = el.closest('[data-ref]'); return r ? r.getAttribute('data-ref') : el.tagName.toLowerCase(); };
  const labelled = c => (c.labels && c.labels.length) || c.getAttribute('aria-label') || c.getAttribute('aria-labelledby') || c.title;
  const out = {main: q('main,[role=main]').length,
    img: q('img').filter(i => !i.hasAttribute('alt')).map(where),
    controls: q('input:not([type=hidden]):not([type=submit]):not([type=button]),select,textarea').filter(c => !labelled(c)).map(where),
    focusables: q('a[href],button,input:not([type=hidden]),select,textarea,[tabindex]:not([tabindex="-1"])').length,
    focusVisible: 0, animated: 0, reducedMotion: 0};
  // motion counts only rules that style an element on this page: an app-wide stylesheet may hold other pages' classes
  const used = sel => { try { return !!document.querySelector(sel.replace(/:(hover|focus|focus-visible|active)/g, '')); }
                        catch (e) { return true; } };
  const walk = (rules, outer) => { for (const r of rules) {
    const sel = r.selectorText ? (r.selectorText.includes('&') && outer ? r.selectorText.replace(/&/g, outer) : r.selectorText) : outer;
    if (r.selectorText && r.selectorText.includes(':focus-visible')) out.focusVisible = 1;
    if (r.conditionText && r.conditionText.includes('prefers-reduced-motion')) out.reducedMotion = 1;
    if (r.style && sel) { const a = r.style.animationName, tp = r.style.transitionProperty, td = r.style.transitionDuration;
      if (((a && a !== 'none') || (tp && tp !== 'none' && td && td !== '0s')) && used(sel)) out.animated = 1; }
    if (r.cssRules) walk(r.cssRules, sel); } };
  for (const sheet of document.styleSheets) { let rules = null; try { rules = sheet.cssRules; } catch (e) {} if (rules) walk(rules, ''); }
  // computed style: focus each element (as a keyboard would) and look for a visible change; at most 40 elements
  const look = el => { const s = getComputedStyle(el);
    return [s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0 ? 'o' : '', s.boxShadow, s.borderColor,
            s.backgroundColor, s.color, s.textDecorationLine].join('|'); };
  out.unfocused = [];
  const before = document.activeElement;
  for (const el of q('a[href],button,input:not([type=hidden]),select,textarea,[tabindex]:not([tabindex="-1"])').slice(0, 40)) {
    if (!el.getClientRects().length) continue;
    const idle = look(el);
    el.focus({preventScroll: true, focusVisible: true});
    if (document.activeElement === el && look(el) === idle) out.unfocused.push(where(el));
    el.blur();
  }
  if (before && before.focus) before.focus({preventScroll: true});
  return out;
})()"""


def port_dom(session: Session) -> dict:
    raw = session.eval(PORT_DOM_JS)
    raw = raw if isinstance(raw, dict) else {}
    names = lambda v: [n if isinstance(n, str) and DOM_NAME.fullmatch(n) else "(element)"  # noqa: E731
                       for n in (v if isinstance(v, list) else [])][:MAX_DOM_NAMES]
    count = lambda v: int(v) if isinstance(v, (int, float)) and 0 <= v <= 1e6 else 0  # noqa: E731
    return {"main": count(raw.get("main")), "img": names(raw.get("img")), "controls": names(raw.get("controls")),
            "focusables": count(raw.get("focusables")), "focusVisible": 1 if raw.get("focusVisible") else 0,
            "animated": 1 if raw.get("animated") else 0, "reducedMotion": 1 if raw.get("reducedMotion") else 0,
            "unfocused": names(raw.get("unfocused"))}


def dom_gates(dom: dict) -> list[gates.Gate]:
    """The master's HTML/CSS quality gates, on the port's rendered DOM: a port must not drop what the master had."""
    a11y, focus, motion = gates.Gate("a11y"), gates.Gate("focus"), gates.Gate("motion")
    add = lambda gate, msg: gate.findings.append(gates.Finding("port", 0, msg))  # noqa: E731
    if not dom["main"]:
        add(a11y, "no <main> landmark")
    for name in dom["img"]:
        add(a11y, f"image without alt text in {name}")
    for name in dom["controls"]:
        add(a11y, f"form control without a label in {name}")
    if dom["focusables"] and not dom["focusVisible"]:
        add(focus, f"{dom['focusables']} focusable elements but no :focus-visible style")
    for name, n in Counter(dom.get("unfocused", [])).items():
        add(focus, f"no visible focus indicator (computed style after focus) on {n} element{'s' if n > 1 else ''} in {name}")
    if dom["animated"] and not dom["reducedMotion"]:
        add(motion, "animations or transitions without @media (prefers-reduced-motion)")
    return [a11y, focus, motion]


def _round_dir(run_id: str) -> tuple[int, Path]:
    rounds = cap.run_dir(run_id) / "port-rounds"
    rounds.mkdir(parents=True, exist_ok=True)
    # only finished rounds count: a build or server failure leaves its folder (and server.log) for the next try
    done = [int(p.name) for p in rounds.iterdir() if p.name.isdigit() and (p / "report.json").is_file()]
    number = max(done, default=0) + 1
    directory = rounds / f"{number:02d}"
    if directory.is_dir():
        shutil.rmtree(directory)
    directory.mkdir()
    return number, directory


def _reword(name: str, text: str) -> str:
    """Precision messages say master vs reference; here the master is the reference and the port is compared."""
    if not text.startswith(name):
        return text
    rest = text[len(name):].replace("master", "\0").replace("reference", "master").replace("\0", "port")
    return name + rest


def _pairs(master: dict, port: dict) -> tuple[list[tuple[str, int, int]], list[str]]:
    m_refs, p_refs = master.get("refs", {}), port.get("refs", {})
    found, missing = [], []
    for ident, m_index in sorted(m_refs.items(), key=lambda item: item[1]):
        if ident in p_refs:
            found.append((ident, m_index, p_refs[ident]))
        else:
            missing.append(ident)
    return found, missing


def _boxes(ident: str, m: dict, p: dict) -> list[str]:
    out = []
    for key, label in (("x", "x"), ("y", "y"), ("w", "width"), ("h", "height")):
        delta = p[key] - m[key]
        if abs(delta) > BOX_PX:
            out.append(f"{ident}: {label} off by {abs(delta):g}px (limit {BOX_PX:g}px)")
    return out


def _owners(cap: dict) -> dict[int, str]:
    """Element index -> the innermost data-ref region that contains it."""
    owner: dict[int, str] = {}
    refs = cap.get("refs", {})
    for ident, index in sorted(refs.items(), key=lambda item: (cap["els"][item[1]]["d"], item[1])):
        owner[index] = ident
        for k in match.subtree(cap, index):
            owner[k] = ident
    return owner


def _texts(cap: dict, owner: dict[int, str], ident: str) -> list[dict]:
    return [el for el in cap["els"] if owner.get(el["i"]) == ident and el["v"] and el["t"]]


def _text_diffs(m: dict, p: dict, master: dict, port: dict, m_at: tuple, p_at: tuple) -> list[str]:
    out = []
    if abs(p["fs"] - m["fs"]) > TEXT_SIZE_PX:
        out.append(f"font-size {p['fs']:g}px vs master {m['fs']:g}px")
    if p["fw"] != m["fw"]:
        out.append(f"font-weight {p['fw']:g} vs master {m['fw']:g}")
    m_ts = master["ts"][m["s"]] if 0 <= m["s"] < len(master["ts"]) else None
    p_ts = port["ts"][p["s"]] if 0 <= p["s"] < len(port["ts"]) else None
    if m_ts and p_ts:
        if p_ts["it"] != m_ts["it"]:
            out.append(f"italic in the {'port' if p_ts['it'] else 'master'} only")
        elif p["fw"] == m["fw"]:
            ink, stem = precision._rel(p_ts["ink"], m_ts["ink"]), precision._rel(p_ts["stem"], m_ts["stem"])
            if abs(stem) > precision.THICKNESS_LIMIT:
                out.append(precision.thickness_text(stem, ink, "the master"))
    m_ls, p_ls = m["ls"] / max(m["fs"], 1.0), p["ls"] / max(p["fs"], 1.0)
    if abs(p_ls - m_ls) > precision.LETTER_SPACING_EM:
        out.append(f"letter-spacing {p_ls:+.3f}em vs master {m_ls:+.3f}em")
    m_col, p_col = precision._over(m["c"], m["eb"]), precision._over(p["c"], p["eb"])
    distance = delta_e(tuple(p_col), tuple(m_col))
    if distance > precision.COLOR_DELTA_E:
        out.append(f"colour {precision._hex(p_col)} vs master {precision._hex(m_col)} (ΔE {distance:.1f}, "
                   f"limit {precision.COLOR_DELTA_E:g})")
    moved = max(abs((p["x"] - p_at[0]) - (m["x"] - m_at[0])), abs((p["y"] - p_at[1]) - (m["y"] - m_at[1])))
    if moved > BOX_PX:
        out.append(f"moved {round(moved, 2):g}px (limit {BOX_PX:g}px)")
    if max(abs(p["w"] - m["w"]), abs(p["h"] - m["h"])) > BOX_PX:
        out.append(f"size {p['w']:g}x{p['h']:g}px vs master {m['w']:g}x{m['h']:g}px (limit {BOX_PX:g}px)")
    return out


def text_elements(ident: str, master: dict, mi: int, port: dict, pi: int, m_owner: dict, p_owner: dict) -> list[str]:
    """The port renders the master's own content, so its text elements pair one to one in reading order. This
    catches a single label one weight too heavy, which the region's dominant style hides."""
    m_list, p_list = _texts(master, m_owner, ident), _texts(port, p_owner, ident)
    if len(m_list) != len(p_list):
        return [f"{ident}: {len(p_list)} text elements in the port vs {len(m_list)} in the master"]
    m_root, p_root = master["els"][mi], port["els"][pi]
    m_at, p_at = (m_root["x"], m_root["y"]), (p_root["x"], p_root["y"])
    out = []
    for k, (m, p) in enumerate(zip(m_list, p_list), 1):
        label = f"{ident}: text {k} ({m['fs']:g}px at {m['x'] - m_at[0]:.0f},{m['y'] - m_at[1]:.0f})"
        out.extend(f"{label}: {diff}" for diff in _text_diffs(m, p, master, port, m_at, p_at))
    if len(out) > MAX_TEXT_FINDINGS:
        out = out[:MAX_TEXT_FINDINGS] + [f"{ident}: +{len(out) - MAX_TEXT_FINDINGS} more text differences"]
    return out


def compare_width(master: dict, port: dict) -> dict:
    """Boxes, precision and missing refs for one width (pixels are added by the caller)."""
    findings: list[str] = []
    notes: list[str] = []
    found, missing = _pairs(master, port)
    findings += [f"{ident}: data-ref missing in the port" for ident in missing]
    m_owner, p_owner = _owners(master), _owners(port)
    for ident, mi, pi in found:
        m, p = master["els"][mi], port["els"][pi]
        if m["v"] and not p["v"]:
            findings.append(f"{ident}: hidden in the port")
            continue
        findings += _boxes(ident, m, p)
        _, type_findings, type_notes, _ = precision.thickness(ident, master, mi, port, pi)
        _, style_findings, _ = precision.style(ident, master, mi, port, pi)
        findings += [_reword(ident, f) for f in type_findings + style_findings]
        findings += text_elements(ident, master, mi, port, pi, m_owner, p_owner)
        for note in type_notes:
            note = _reword(ident.split(" ")[0], note)
            # in the port a missing web font means the repo-local font did not load: that is a failure
            (findings if "no web font matched in the port" in note else notes).append(note)
    return {"findings": findings, "notes": notes, "pairs": [ident for ident, _, _ in found]}


def region_diff(session: Session, out_dir: Path, width: str, diff_image: Path, master: dict,
                idents: list[str]) -> dict[str, float]:
    refs = master.get("refs", {})
    boxes = [[master["els"][refs[i]][k] for k in ("x", "y", "w", "h")] for i in idents]
    if not boxes:
        return {}
    page = out_dir / f"port-redpx-{width}.html"
    page.write_text(f'<!doctype html><html><body><img id="diff" alt="" src="{similarity._data_uri(diff_image)}">'
                    "</body></html>", encoding="utf-8")
    session.open(page.resolve().as_uri())
    script = REDPX_JS.replace("__COUNT__", str(len(boxes))).replace(
        "__ARGS__", json.dumps({"boxes": boxes, "rootW": master["root"]["w"]}))
    raw = session.eval(script, timeout=120)
    values = raw if isinstance(raw, list) and len(raw) == len(boxes) else [None] * len(boxes)
    return {ident: (float(v) if isinstance(v, (int, float)) and 0 <= v <= 100 else 0.0)
            for ident, v in zip(idents, values)}


def _dims(mismatch: dict) -> str:
    try:
        a, e = mismatch["actual"], mismatch["expected"]
        return f"port is {a['width']:g}x{a['height']:g}px, master {e['width']:g}x{e['height']:g}px; no pixel diff"
    except (KeyError, TypeError):
        return "port and master screenshots differ in size; no pixel diff"


def check(project: Path, run_id: str, master: Path, route: str, build: bool = True,
          session_factory=Session, server_factory=None, run_project: bool = False, keep_env: bool = False) -> dict:
    if not ROUTE.fullmatch(route or ""):
        raise PortError(f"route must be a plain path like /sekure-preview, not {route!r}")
    started = time.monotonic()
    stack = detect(project)
    if not run_project:
        raise PortError(consent_text(stack))
    env, withheld = build_env(keep_env)
    reference = cap.load_capture(run_id)
    widths = sorted((int(w) for w in reference["widths"]), reverse=True)
    number, directory = _round_dir(run_id)
    serve = server_factory or Server
    results: dict[str, dict] = {}
    with session_factory() as session:
        master_caps = master_check.capture_master(session, master, widths, directory)
        with serve(stack, project, directory / "server.log", build=build, env=env) as url:
            session.open(url + route)
            session.reduced_motion()
            port_caps, diffs = {}, {}
            for width in widths:
                key = str(width)
                port_caps[key] = cap.capture_width(session, width, master_check.MASTER_ROOT, directory,
                                                   with_refs=True, samples=1, prefix="port-")
                diffs[key] = session.diff(Path(master_caps[key]["shot"]), directory / f"port-diff-{key}.png",
                                          selector=master_check.MASTER_ROOT)
            dom = port_dom(session)
        for width in widths:
            key = str(width)
            result = compare_width(master_caps[key], port_caps[key])
            diff = diffs[key]
            pct = float(diff.get("mismatchPercentage") or 0.0)
            image = directory / f"port-diff-{key}.png"
            regions: dict[str, float] = {}
            if diff.get("dimensionMismatch"):
                pct = 100.0
                result["findings"].insert(0, _dims(diff["dimensionMismatch"]))
                image = None
            else:
                if pct > PIXEL_LIMIT_PCT:
                    result["findings"].insert(0, f"pixels differ from the master: {pct:.2f}% (limit "
                                                 f"{PIXEL_LIMIT_PCT:g}%)")
                if image.is_file():
                    regions = region_diff(session, directory, key, image, master_caps[key], result["pairs"])
                elif pct == 0:
                    regions = {ident: 0.0 for ident in result["pairs"]}
                    result["notes"].append("pixel-identical to the master (no diff image is written)")
                    image = None
            hot = sorted(((v, i) for i, v in regions.items() if i != "root" and v > 0), key=lambda x: (-x[0], x[1]))
            if hot:
                result["notes"].insert(0, "most different regions: "
                                       + ", ".join(f"{i} {v:.1f}%" for v, i in hot[:HOT_REGIONS]))
            result.update(diff_pct=round(pct, 2), diff_image=str(image) if image else None, regions=regions,
                          passed=not result["findings"])
            results[key] = result
    port_gates = dom_gates(dom) + gates.capture_gates("port", port_caps)
    failing = {}
    for key, result in results.items():
        named = {f.split(":", 1)[0].split(" ", 1)[0] for f in result["findings"]}
        named |= {i for i, v in result["regions"].items() if v > PIXEL_LIMIT_PCT}
        order = list(master_caps[key].get("refs", {}))
        failing[key] = [i for i in sorted(order, key=lambda i: master_caps[key]["refs"][i])
                        if i in named and i != "root"]
    report = {
        "round": number, "limit": ROUND_LIMIT, "run": run_id, "project": str(project.resolve()),
        "stack": stack.describe(), "route": route, "master": str(master.resolve()),
        "env": {"withheld": withheld, "kept": keep_env},
        "limits": {"pixel_pct": PIXEL_LIMIT_PCT, "box_px": BOX_PX, "thickness": precision.THICKNESS_LIMIT,
                   "advance": precision.ADVANCE_LIMIT, "delta_e": precision.COLOR_DELTA_E},
        "widths": results, "failing_regions": failing, "gates": [g.to_dict() for g in port_gates],
        "not_run": NOT_RUN,
        "passed": all(r["passed"] for r in results.values()) and all(g.passed for g in port_gates),
        "seconds": round(time.monotonic() - started, 1),
    }
    cap.write_json(directory / "port-capture.json", {"version": cap.SCHEMA_VERSION, "code": cap.CAPTURE_CODE, "widths": port_caps})
    cap.write_json(directory / "master-capture.json", {"version": cap.SCHEMA_VERSION, "code": cap.CAPTURE_CODE, "widths": master_caps})
    (directory / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    return report


def render(report: dict) -> str:
    verdict = "PASS" if report["passed"] else "FAIL"
    lines = [f"sekure ui port-check: round {report['round']}/{report['limit']}, run {report['run']}: {verdict} "
             f"({report['seconds']}s)", f"stack: {report['stack']}; route {report['route']}"]
    if report["round"] >= report["limit"]:
        lines.append("round limit reached: stop refining and report what is left.")
    env = report.get("env") or {}
    if env.get("kept"):
        lines.append("env: passed in full to the build and server (--keep-env)")
    elif env.get("withheld"):
        lines.append(f"env: {env['withheld']} secret-looking variables withheld from the build and server "
                     "(--keep-env passes them)")
    lines.append("gates: " + " | ".join(g["name"] + (" ok" if g["passed"] else f" FAIL ({len(g['findings'])})")
                                        for g in report["gates"]))
    lines.extend(f"  not run: {n}" for n in report["not_run"])
    for width, result in report["widths"].items():
        lines.append(f"  {width}px: diff {result['diff_pct']:.2f}% (limit {report['limits']['pixel_pct']:g}%) "
                     f"{'ok' if result['passed'] else 'FAIL'}; failing regions: "
                     f"{', '.join(report['failing_regions'].get(width, [])) or 'none'}")
        for finding in result["findings"][:MAX_FINDINGS_SHOWN]:
            lines.append(f"    {finding}")
        if len(result["findings"]) > MAX_FINDINGS_SHOWN:
            lines.append(f"    +{len(result['findings']) - MAX_FINDINGS_SHOWN} more in report.json")
        lines.extend(f"    note: {n}" for n in result["notes"][:3])
    lines.append("diff images (red = differs from the master):")
    for width, result in report["widths"].items():
        none = "pixel-identical, no diff image" if result["diff_pct"] == 0 else "none (sizes differ)"
        lines.append(f"  {width}px: {result['diff_image'] or none}")
    return "\n".join(lines)
