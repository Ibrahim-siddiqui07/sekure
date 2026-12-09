"""One round of the match loop: capture the master, run the gates and the structural match, render side-by-sides."""
from __future__ import annotations

import html
import json
import time
from pathlib import Path

from . import capture as cap
from . import fonts as fontlib
from . import gates, lines, match, palette, similarity
from .browser import Session

MASTER_ROOT = '[data-ref="root"]'
ROUND_LIMIT = 5
LARGE_ROUND_LIMIT = 8      # ...for sections over LARGE_SECTION elements (UI-2.5)
LARGE_SECTION = 150
COMPARE_WIDTH = 1000
COMPARE_HEIGHT = 600
MAX_FINDINGS_SHOWN = 8
FONT_GAP_FINDINGS = ("type heavier than", "type lighter than", "type wider than", "type narrower than")


def font_findings(run_id: str) -> list[str]:
    """font-unavailable: the run's chosen font cannot meet the stem and advance limits (from tokens.json)."""
    path = cap.run_dir(run_id) / "tokens.json"
    if not path.is_file():
        return []
    out = []
    for font in json.loads(path.read_text(encoding="utf-8")).get("font", []):
        gap = font.get("gap")
        if not gap or gap.get("fits", True):
            continue
        named = next((n for n in font.get("captured", []) if n not in fontlib.GENERIC), font["family"])
        how = ("the font chosen with --font is " + gap["family"] if font.get("reason") == "forced"
               else f"no available font matches {named} within the limits; the closest is {gap['family']}")
        out.append(f"font-unavailable: {how}: stem {gap['stem']:+.0%}, advance {gap['advance']:+.1%} at weight "
                   f"{gap['weight']} (limits 6%, 2%; ink {gap['ink']:+.0%}, diagnostic). Fix: "
                   f"`sekure ui tokens {run_id} --font <family>`, or supply the brand font's own licensed files; "
                   "or accept the gap explicitly with --accept-font-gap.")
    return out


def unfit_families(run_id: str) -> set[str]:
    path = cap.run_dir(run_id) / "tokens.json"
    if not path.is_file():
        return set()
    return {f["family"] for f in json.loads(path.read_text(encoding="utf-8")).get("font", [])
            if f.get("gap") and not f["gap"].get("fits", True) and f.get("family")}


def _gap_labels(pair: dict, fonts: list, unfit: set[str]) -> set[str]:
    """Finding labels of the pair's text sizes that the master renders in a font whose gap was accepted."""
    labels = set()
    name = f"{pair['id']} ({pair['ref']})"
    for size, info in (pair.get("type") or {}).items():
        ff = info.get("master", {}).get("ff", -1)
        family = fonts[ff][0] if 0 <= ff < len(fonts) and fonts[ff] else None
        if family in unfit:
            labels.add(f"{name} {size}px text")
            if len(pair["type"]) == 1:
                labels.add(name)
    return labels


def accept_font_gap(matched: dict, master_caps: dict, unfit: set[str]) -> None:
    """The user accepted the font gap. Stem and advance findings on text the master renders in an unfitting font
    become notes; everything else, including stem and advance on text in a fitting font, still gates."""
    for width, result in matched["widths"].items():
        fonts = master_caps.get(width, {}).get("fonts", [])
        labels = set().union(*(_gap_labels(p, fonts, unfit) for p in result.get("pairs", []))) if result.get(
            "pairs") else set()
        kept = []
        for finding in result["findings"]:
            if any(kind in finding for kind in FONT_GAP_FINDINGS) and finding.split(":", 1)[0] in labels:
                result["notes"].append(f"accepted font gap: {finding}")
            else:
                kept.append(finding)
        result["findings"] = kept
        result["passed"] = not kept
    matched["passed"] = bool(matched["widths"]) and not matched["missing_widths"] and \
        all(r["passed"] for r in matched["widths"].values())


def round_limit(reference: dict) -> int:
    """5 rounds, or 8 when the reference section has more than 150 elements at any width."""
    size = max((len(w.get("els", [])) for w in reference.get("widths", {}).values()), default=0)
    return LARGE_ROUND_LIMIT if size > LARGE_SECTION else ROUND_LIMIT


def kinds(report: dict) -> dict[str, int]:
    """Findings by kind over all widths: gates by name, the font gap, and the match's own kinds."""
    out: dict[str, int] = {}
    for gate in report["gates"]:
        if gate["findings"]:
            out[f"gate {gate['name']}"] = len(gate["findings"])
    if report["font"]["findings"] and not report["font"]["accepted"]:
        out["font"] = len(report["font"]["findings"])
    for result in report["match"]["widths"].values():
        for kind, count in result.get("kinds", {}).items():
            out[kind] = out.get(kind, 0) + count
    return dict(sorted(out.items()))


def next_round(run_id: str) -> tuple[int, Path]:
    rounds = cap.run_dir(run_id) / "rounds"
    rounds.mkdir(parents=True, exist_ok=True)
    taken = [int(p.name) for p in rounds.iterdir() if p.name.isdigit()]
    number = max(taken, default=0) + 1
    directory = rounds / f"{number:02d}"
    directory.mkdir()
    return number, directory


def _compare_page(ref_shot: Path, master_shot: Path, width: str) -> str:
    def column(title: str, shot: Path) -> str:
        return (f'<figure><figcaption>{html.escape(title)}</figcaption>'
                f'<img src="{html.escape(shot.resolve().as_uri())}" alt=""></figure>')

    return ("<!doctype html><html><head><style>"
            "body{margin:0;padding:12px;background:#d7d7db;font:600 13px/1.4 system-ui,sans-serif;color:#111;"
            "display:grid;grid-template-columns:1fr 1fr;gap:12px;align-items:start}"
            "figure{margin:0}figcaption{margin:0 0 6px}img{display:block;max-width:100%;height:auto;"
            "outline:1px solid #888}</style></head><body>"
            + column(f"reference {width}px", ref_shot) + column(f"master {width}px", master_shot)
            + "</body></html>")


def render_compare(session: Session, ref_shot: Path, master_shot: Path, width: str, out_dir: Path) -> Path:
    page = out_dir / f"compare-{width}.html"
    page.write_text(_compare_page(ref_shot, master_shot, width), encoding="utf-8")
    session.open(page.resolve().as_uri())
    session.viewport(COMPARE_WIDTH, COMPARE_HEIGHT)
    session.eval("Promise.all([...document.images].map(i => i.decode().catch(() => 0))).then(() => true)")
    return session.screenshot(out_dir / f"compare-{width}.png", full=True)


def capture_master(session: Session, master: Path, widths: list[int], out_dir: Path) -> dict[str, dict]:
    session.open(master.resolve().as_uri())
    session.reduced_motion()
    caps = {}
    for width in widths:
        caps[str(width)] = cap.capture_width(session, width, MASTER_ROOT, out_dir, with_refs=True, samples=1,
                                             prefix="master-")
    return caps


def check(master: Path, run_id: str, manifest: Path | None = None,
          session_factory: cap.SessionFactory = Session, accept_gap: bool = False) -> dict:
    started = time.monotonic()
    reference = cap.load_capture(run_id)
    warnings = stale_capture(reference)
    manifest = manifest or master.parent / "manifest.json"
    regions = match.read_manifest(manifest) if manifest.is_file() else []
    static = gates.static_gates(master)
    number, directory = next_round(run_id)
    widths = sorted((int(w) for w in reference["widths"]), reverse=True)
    images = {}
    with session_factory() as session:
        try:
            master_caps = capture_master(session, master, widths, directory)
        except cap.CaptureError as exc:
            if "matched nothing" in str(exc):
                raise cap.CaptureError(f'{master.name} has no element with data-ref="root" (the section root)') from exc
            raise
        for width in widths:
            key = str(width)
            images[key] = str(render_compare(session, Path(reference["widths"][key]["shot"]),
                                             Path(master_caps[key]["shot"]), key, directory))
        matched = match.compare(reference["widths"], master_caps, regions)
        sims, zooms, media, structures = {}, {}, {}, {}
        for key, result in matched["widths"].items():
            ref_shot, master_shot = Path(reference["widths"][key]["shot"]), Path(master_caps[key]["shot"])
            sims[key] = similarity.measure(session, directory, key, ref_shot, master_shot,
                                           reference["widths"][key], master_caps[key], regions)
            before = len(result["findings"])
            similarity.findings(result, sims[key])
            if len(result["findings"]) > before:
                result["kinds"]["ssim"] = len(result["findings"]) - before
            media_findings, media[key] = palette.media(session, directory, key, ref_shot, master_shot,
                                                       reference["widths"][key], master_caps[key], regions)
            if media_findings:
                result["findings"] += media_findings
                result["kinds"]["media"] = len(media_findings)
                result["passed"] = False
            line_findings, line_kinds, structures[key] = lines.check_width(
                session, directory, ref_shot, master_shot, reference["widths"][key], master_caps[key], regions,
                structures=key == str(widths[0]))
            if line_findings:
                result["findings"] += line_findings
                for kind, count in line_kinds.items():
                    result["kinds"][kind] = result["kinds"].get(kind, 0) + count
                result["passed"] = False
            zooms[key] = similarity.zoom(session, directory, key, ref_shot, master_shot, reference["widths"][key],
                                         master_caps[key], regions,
                                         similarity.zoom_targets(result, every=key == str(widths[0])))
        matched["passed"] = matched["passed"] and all(r["passed"] for r in matched["widths"].values())
        matched["limits"]["ssim"] = similarity.SSIM_LIMIT
    font_gap = font_findings(run_id)
    if font_gap and accept_gap:
        accept_font_gap(matched, master_caps, unfit_families(run_id))
    result_gates = static + gates.capture_gates(master.name, master_caps)
    report = {
        "round": number, "limit": round_limit(reference), "run": run_id, "master": str(master.resolve()), "warnings": warnings,
        "manifest": str(manifest.resolve()) if regions else None,
        "gates": [g.to_dict() for g in result_gates], "match": matched,
        "font": {"findings": font_gap, "accepted": bool(font_gap and accept_gap)},
        "passed": all(g.passed for g in result_gates) and matched["passed"] and (not font_gap or accept_gap),
        "images": images, "ssim": sims, "zooms": zooms, "media": media, "structures": structures,
        "reference": {w: v["shot"] for w, v in reference["widths"].items()},
        "master_shots": {w: v["shot"] for w, v in master_caps.items()},
        "seconds": round(time.monotonic() - started, 1),
    }
    report["kinds"] = kinds(report)
    cap.write_json(directory / "master-capture.json", {"version": cap.SCHEMA_VERSION, "code": cap.CAPTURE_CODE, "widths": master_caps})
    (directory / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True), encoding="utf-8")
    return report


def stale_capture(reference: dict) -> list[str]:
    """A warning (never a failure) when the reference was captured before a fix that changes measurements."""
    code = reference.get("code", 1)
    code = code if isinstance(code, int) and not isinstance(code, bool) else 1
    fixes = [cap.CAPTURE_FIXES[c] for c in range(code + 1, cap.CAPTURE_CODE + 1) if c in cap.CAPTURE_FIXES]
    out = []
    widths = reference.get("widths") or {}
    version = reference.get("version")
    old_schema = isinstance(version, int) and not isinstance(version, bool) and version < 4   # text styles came in 4
    if old_schema or any(isinstance(w, dict) and "ts" not in w for w in widths.values()):
        out.append(f"the reference has no text styles (schema {reference.get('version', '?')}), so type thickness "
                   "and width were skipped: thickness not measured: recapture (sekure ui capture).")
    if fixes:
        out.append(f"the reference was captured before these measurement fixes: {'; '.join(fixes)}. The master is "
                   "captured with the current code, so the two can differ for that reason alone; recapture "
                   "recommended (sekure ui capture, then rerun check).")
    return out


def render(report: dict) -> str:
    verdict = "PASS" if report["passed"] else "FAIL"
    lines = [f"sekure ui check: round {report['round']}/{report['limit']}, run {report['run']}: {verdict} "
             f"({report['seconds']}s)"]
    if report["round"] >= report["limit"]:
        lines.append("round limit reached: stop refining and report what is left.")
    lines.append(f"next: sekure ui fixlist {report['run']} (have/want per element, with suggested CSS)"
                 if not report["passed"] else "next: judge the side-by-sides below")
    lines.extend(f"warning: {w}" for w in report.get("warnings", []))
    summary = " | ".join(g["name"] + (" ok" if g["passed"] else f" FAIL ({len(g['findings'])})")
                         for g in report["gates"])
    lines.append(f"gates: {summary}")
    if report.get("kinds"):
        lines.append("findings by kind: " + ", ".join(f"{k} {v}" for k, v in report["kinds"].items()))
    for gate in report["gates"]:
        shown = gate["findings"][:MAX_FINDINGS_SHOWN]
        for f in shown:
            lines.append("  " + gates.Finding(**f).render())
        if len(gate["findings"]) > len(shown):
            lines.append(f"  +{len(gate['findings']) - len(shown)} more {gate['name']} findings in report.json")
        lines.extend(f"  note: {n}" for n in gate["notes"][:3])
    font = report.get("font", {"findings": []})
    if font["findings"]:
        lines.append("font: gap accepted by the user (--accept-font-gap)" if font["accepted"] else "font: FAIL")
        lines.extend(f"  {f}" for f in font["findings"])
    matched = report["match"]
    lines.append(f"match: score {matched['score']}/100 (context only; the gate is pass/fail per width)"
                 + ("" if report["manifest"] else "; no manifest.json, so no region pairs were compared"))
    for width in matched["missing_widths"]:
        lines.append(f"  {width}: not captured for the master")
    for width, result in matched["widths"].items():
        lines.append(f"  {width}px: {'ok' if result['passed'] else 'FAIL'} score {result['score']}"
                     f"; type ref {result['type']['reference']} vs master {result['type']['master']}")
        for finding in result["findings"][:MAX_FINDINGS_SHOWN]:
            lines.append(f"    {finding}")
        if len(result["findings"]) > MAX_FINDINGS_SHOWN:
            lines.append(f"    +{len(result['findings']) - MAX_FINDINGS_SHOWN} more in report.json")
        lines.extend(f"    note: {n}" for n in result["notes"][:3])
    lines.append("side-by-side images for the judge pass (reference left, master right):")
    lines.extend(f"  {width}px: {path}" for width, path in report["images"].items())
    zooms = report.get("zooms") or {}
    if any(zooms.values()):
        lines.append("zoomed crops (2x, reference left): failing regions and the 3 least similar; look here for "
                     "weight, icon style, borders and alignment")
        for width, paths in zooms.items():
            lines.extend(f"  {width}px: {path}" for path in paths)
    return "\n".join(lines)
