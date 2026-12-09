"""UI mutation harness (a dev script, not a user command): how many single, deliberate defects in a passing master
do the `sekure ui check` checks catch?

Start from a master that passes the checks. Each mutation adds one CSS rule to a copy of the master:

- divider:      remove a line (a border side, a sharp offset or inset shadow, a thin box or pseudo-element)
- band:         remove the background of a wide, short painted box (a highlighted row)
- border:       remove one side of a bordered box (or its ring shadow)
- background:   remove the background of a painted box
- text colour:  move a text colour by delta E 5
- fill colour:  move a background colour by delta E 5
- weight:       font weight +100
- shift:        move a box 6 px right (translate: no layout change around it)

A mutation that changes no pixels is skipped (not counted). It is caught when the check reports a finding that the
unmutated master does not have, in the mutated element's region or a region around it. Runs in a copy of the run,
so the real run's rounds are untouched.

    SEKURE_HOME=... python -I evals/ui_mutation.py RUN_ID path/to/master.html [--per-kind 6] [--seed 7] [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import random
import re
import secrets
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sekure.ui import capture as cap, check, inspector, lines, match, precision, similarity  # noqa: E402
from sekure.ui.browser import Session  # noqa: E402
from sekure.ui.tokens import delta_e  # noqa: E402

KINDS = ("divider", "band", "border", "background", "text colour", "fill colour", "weight", "shift")
EVERY = ("divider", "band")     # every candidate of these kinds is tried; the others are sampled
NUDGE_DE = 5.0
SHIFT_PX = 6
BAND_MAX_H = 64                 # a band: painted, at most this tall, at least 4x as wide as tall and half its parent
MIN_BOX = 8
SIDES = ("top", "right", "bottom", "left")
CHANGED_LEVELS = 2              # a pixel changed when a channel moved by more than this
CHANGED_PIXELS = 4


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(v))):02x}" for v in rgb[:3])


def nudge(rgb, target: float = NUDGE_DE) -> str:
    """A colour about `target` delta E from rgb: lighter for dark colours, darker for light ones."""
    base = tuple(float(v) for v in rgb[:3])
    sign = 1 if sum(base) / 3 < 128 else -1
    for k in range(1, 256):
        moved = tuple(v + sign * k for v in base)
        if delta_e(moved, base) >= target:
            return _hex(moved)
    return _hex(base)


def _chain(els: list[dict], index: int, roots: dict[int, str]) -> list[str]:
    """The regions around an element, innermost first."""
    out, k = [], index
    while k >= 0:
        if k in roots:
            out.append(roots[k])
        k = els[k]["p"]
    return out


def candidates(master: dict, regions: list) -> dict[str, list[dict]]:
    """Every mutation the master offers, by kind: {"kind", "el", "region", "chain", "rule", "what"}."""
    els = master["els"]
    refs = {r.id: master["refs"][r.id] for r in regions if not r.decorative and r.id in (master.get("refs") or {})}
    owner = precision.owners(master, refs)
    roots = {i: ident for ident, i in refs.items()}
    out: dict[str, list[dict]] = {k: [] for k in KINDS}
    seen: set[tuple] = set()

    def add(kind: str, index: int, rule: str, what: str) -> None:
        if (kind, index, rule) in seen:
            return
        seen.add((kind, index, rule))
        chain = _chain(els, index, roots)
        out[kind].append({"kind": kind, "el": index, "region": chain[0] if chain else "", "chain": chain,
                          "rule": rule, "what": what})

    for ident, index in refs.items():
        groups: dict[tuple, list[dict]] = {}
        for s in lines.segments(master, index, owner, ident):
            groups.setdefault((s["el"], s["src"]), []).append(s)
        for (el, src), segs in groups.items():
            sel = inspector.selector(master, el)
            ring = len({s["side"] for s in segs}) >= 3
            if src == "box":
                rule = f"{sel} {{ content: none !important; }}" if els[el].get("ps") else \
                       f"{sel} {{ visibility: hidden !important; }}"
                add("divider", el, rule, f"{segs[0]['o']} line {round(segs[0]['b'] - segs[0]['a'])} px")
            elif src == "shadow":
                add("border" if ring else "divider", el, f"{sel} {{ box-shadow: none !important; }}",
                    f"{'ring' if ring else 'shadow line'} on {round(els[el]['w'])}x{round(els[el]['h'])}")
            else:
                for s in segs if not ring else segs[:1]:
                    side = SIDES[s["side"]]
                    add("border" if ring else "divider", el, f"{sel} {{ border-{side}-color: transparent !important; }}",
                        f"border-{side} on {round(els[el]['w'])}x{round(els[el]['h'])}")

    for el in els:
        i = el["i"]
        if i not in owner or not inspector._visible(el):
            continue
        sel = inspector.selector(master, i)
        painted = inspector._painted(el["bg"]) and min(el["w"], el["h"]) > lines.EDGE_MAX_PX
        parent = els[el["p"]] if el["p"] >= 0 else el
        if painted and i not in roots and el["w"] >= MIN_BOX and el["h"] >= MIN_BOX:
            band = el["h"] <= BAND_MAX_H and el["w"] >= 4 * el["h"] and el["w"] >= 0.5 * parent["w"]
            add("band" if band else "background", i, f"{sel} {{ background: transparent !important; }}",
                f"{round(el['w'])}x{round(el['h'])} {_hex(el['bg'])}")
            if el["bg"][3] >= 0.99:
                add("fill colour", i, f"{sel} {{ background-color: {nudge(el['bg'])} !important; }}",
                    f"{_hex(el['bg'])} -> {nudge(el['bg'])}")
        if el["t"] and not el.get("ps") and el["c"][3] > 0:
            add("text colour", i, f"{sel} {{ color: {nudge(el['c'])} !important; }}", f"{_hex(el['c'])} -> {nudge(el['c'])}")
            if el["fw"] <= 800:
                add("weight", i, f"{sel} {{ font-weight: {int(el['fw']) + 100} !important; }}",
                    f"{int(el['fw'])} -> {int(el['fw']) + 100}")
        if (el["t"] or el["k"] == cap.KIND_SVG or painted) and not el.get("ap") and i not in roots:
            add("shift", i, f"{sel} {{ translate: {SHIFT_PX}px 0 !important; }}", f"{round(el['w'])}x{round(el['h'])}")
    return out


def sample(found: dict[str, list[dict]], per_kind: int, seed: int) -> list[dict]:
    """Every divider and band; up to `per_kind` of the other kinds, chosen with a fixed seed."""
    rng = random.Random(seed)
    out = []
    for kind in KINDS:
        items = found.get(kind, [])
        out += items if kind in EVERY else rng.sample(items, min(per_kind, len(items)))
    return out


def inject(master: Path, out_dir: Path, rule: str) -> Path:
    """A copy of the master's folder whose page ends its head with the rule."""
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(master.parent, out_dir)
    page = out_dir / master.name
    html = page.read_text(encoding="utf-8")
    page.write_text(re.sub(r"</head>", f"<style>{rule}</style></head>", html, count=1), encoding="utf-8")
    return page


def new_findings(base: dict, report: dict) -> dict[str, list[str]]:
    """Match findings the mutated master has and the baseline does not, per width."""
    out = {}
    for width, result in report["match"]["widths"].items():
        before = set(base["match"]["widths"].get(width, {}).get("findings", []))
        extra = [f for f in result.get("findings", []) if f not in before]
        if extra:
            out[width] = extra
    return out


def _region_of(finding: str) -> str:
    return finding.split(":", 1)[0].split(" (", 1)[0].strip()


def caught(base: dict, report: dict, chain: list[str]) -> list[str]:
    """New findings in the mutated element's region or one around it."""
    return [f"{w}px {f}" for w, found in new_findings(base, report).items() for f in found if _region_of(f) in chain]


DIFF_JS = r"""(async (a) => {
  const load = (src) => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });
  const [p, q] = [await load(a.p), await load(a.q)];
  if (p.naturalWidth !== q.naturalWidth || p.naturalHeight !== q.naturalHeight) return -1;
  const W = p.naturalWidth, H = p.naturalHeight, read = (img) => {
    const c = document.createElement('canvas'); c.width = W; c.height = H;
    const g = c.getContext('2d', {willReadFrequently: true}); g.drawImage(img, 0, 0); return g.getImageData(0, 0, W, H).data;
  };
  const [d, e] = [read(p), read(q)];
  let n = 0;
  for (let k = 0; k < d.length; k += 4)
    if (Math.abs(d[k] - e[k]) > a.t || Math.abs(d[k + 1] - e[k + 1]) > a.t || Math.abs(d[k + 2] - e[k + 2]) > a.t) n++;
  return n;
})(__ARGS__)"""


def changed_pixels(session: Session, a: Path, b: Path) -> int:
    """Pixels that differ between two screenshots (-1 when their sizes differ: everything moved)."""
    args = {"p": similarity._data_uri(a), "q": similarity._data_uri(b), "t": CHANGED_LEVELS}
    session.open("about:blank")
    result = session.eval(DIFF_JS.replace("__ARGS__", json.dumps(args)), timeout=120)
    return int(result) if isinstance(result, (int, float)) else 0


def copy_run(run_id: str) -> str:
    """A copy of the run without its rounds, so mutation rounds leave the real loop alone."""
    source = cap.run_dir(run_id)
    copy = f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
    shutil.copytree(source, cap.run_dir(copy), ignore=shutil.ignore_patterns("rounds"))
    return copy


def rates(results: list[dict]) -> dict[str, dict]:
    """Catch rate per kind and overall, over mutations that changed pixels."""
    table: dict[str, dict] = {}
    for kind in (*KINDS, "overall"):
        tried = [r for r in results if r["changed"] and (kind == "overall" or r["kind"] == kind)]
        if tried:
            hit = sum(1 for r in tried if r["caught"])
            table[kind] = {"tried": len(tried), "caught": hit, "rate": round(100 * hit / len(tried), 1)}
    return table


def run(run_id: str, master: Path, manifest: Path | None, per_kind: int, seed: int, out: Path,
        kinds: tuple[str, ...] = KINDS) -> dict:
    manifest = manifest or master.parent / "manifest.json"
    regions = match.read_manifest(manifest)
    work = copy_run(run_id)
    base = check.check(master, work, manifest)
    widest = max(base["master_shots"], key=int)
    master_cap = json.loads((Path(base["master_shots"][widest]).parent / "master-capture.json").read_text())["widths"][widest]
    plan = [m for m in sample(candidates(master_cap, regions), per_kind, seed) if m["kind"] in kinds]
    results = []
    for n, m in enumerate(plan, 1):
        page = inject(master, out / f"m{n:03d}", m["rule"])
        report = check.check(page, work, manifest)
        with Session() as session:
            moved = {w: changed_pixels(session, Path(base["master_shots"][w]), Path(report["master_shots"][w]))
                     for w in base["master_shots"]}
        did = any(v < 0 or v >= CHANGED_PIXELS for v in moved.values())
        hits = caught(base, report, m["chain"]) if did else []
        results.append({**m, "changed": did, "pixels": moved, "caught": bool(hits), "findings": hits[:3]})
        print(f"{n}/{len(plan)} {m['kind']:<11} {m['region']:<10} {'CAUGHT' if hits else ('missed' if did else 'no change')}"
              f"  {m['what']}", flush=True)
    summary = {"run": run_id, "copy": work, "baseline_passed": base["passed"], "seed": seed, "per_kind": per_kind,
               "rates": rates(results), "results": results}
    out.mkdir(parents=True, exist_ok=True)
    (out / "mutation.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


def render(summary: dict) -> str:
    rows = ["kind         tried  caught  rate"]
    for kind, r in summary["rates"].items():
        rows.append(f"{kind:<12} {r['tried']:>5}  {r['caught']:>6}  {r['rate']:>5.1f}%")
    missed = [r for r in summary["results"] if r["changed"] and not r["caught"]]
    rows += [f"missed: {r['kind']} in {r['region']}: {r['rule']}" for r in missed]
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("run")
    parser.add_argument("master", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--per-kind", type=int, default=6)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--kinds", default=",".join(KINDS))
    parser.add_argument("--out", type=Path, default=Path("mutation-out"))
    args = parser.parse_args(argv)
    summary = run(args.run, args.master, args.manifest, args.per_kind, args.seed, args.out,
                  tuple(k.strip() for k in args.kinds.split(",")))
    print(render(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
