"""Per-element comparison of a region: pair texts and boxes by position, list both sides, and turn every mismatch
into a have/want record with a suggested CSS declaration. Numbers only: the capture never holds text or DOM.

Used by `sekure ui inspect`, `sekure ui fixlist`, and the gated per-text and per-box checks in `ui check`.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from . import capture as cap
from .tokens import delta_e

SIZE_ROLE = 0.15          # a text pairs with a reference text whose font size is within 15%
BOX_SIZE = 0.25           # a box pairs with a reference box within 25% in width and height
MAX_DISTANCE = 0.35       # ...and whose normalised centre is at most this far (region width and height = 1)
COLOR_DELTA_E = 3.0       # per text, per background and per border colour
SIZE_PX = 0.5
LETTER_SPACING_EM = 0.01
TOKEN_DELTA_E = 2.0       # a suggestion names a token when one is this close to the wanted colour
MAX_PAIRS = 400
HIDDEN_PX = 2             # text in a box under 2 px is visually hidden
PLACE_PX = 4              # a paired element may sit this far from its place in its frame (a 6 px nudge is caught)
PLACE_MAX_PX = 24         # further off, the pair is likely two different elements: inventory and region checks
RULE_PX = 2               # painted boxes this thin are dividers and rules (the inventory's)
INVENTORY_PX = 48         # painted boxes up to this size are the detail inventory's (tiles, dots, badges)
SMOOTHING = {0: "auto", 1: "antialiased", 2: "none"}


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, int(round(v)))):02x}" for v in rgb[:3])


def _over(colour: list[float], under: list[float], opacity: float = 1.0) -> list[float]:
    alpha = (colour[3] if len(colour) > 3 else 1.0) * opacity
    return [colour[k] * alpha + under[k] * (1 - alpha) for k in range(3)]


def _painted(colour: list[float]) -> bool:
    return len(colour) > 3 and colour[3] > 0


def _bordered(el: dict) -> bool:
    if el.get("bw", 0) > 0 and _painted(el.get("bc", [0, 0, 0, 0])):
        return True
    if any(layer[2] <= 1 and (layer[0] or layer[1] or layer[3]) and layer[7] > 0 for layer in el.get("sl", [])):
        return True     # an edge or ring drawn with box-shadow (schema 8)
    x, y, blur, spread = el.get("bs", [0, 0, 0, 0])
    return not (x or y or blur) and spread > 0 and _painted(el.get("bsc", [0, 0, 0, 0]))


def _border(el: dict) -> tuple[float, list[float]]:
    if el.get("bw", 0) > 0 and _painted(el.get("bc", [0, 0, 0, 0])):
        return el["bw"], el["bc"]
    return el.get("bs", [0, 0, 0, 0])[3], el.get("bsc", [0, 0, 0, 0])


def _visible(el: dict) -> bool:
    return bool(el["v"]) and el["op"] > 0 and el["w"] > 0 and el["h"] > 0


def region_elements(cap_: dict, index: int, owner: dict[int, str] | None = None, ident: str = "") -> list[dict]:
    """Visible elements of the region in DOM order, svg insides skipped: the region itself only when it holds text
    (its box is the region check's). With an owner map, elements of nested regions are left to those regions' own
    checks. Visually hidden text (1 px boxes, as screen-reader-only labels use) and everything under an opacity-0
    element are skipped."""
    els = cap_["els"]
    depth = els[index]["d"]
    out, skip = [], None
    for el in els[index:]:
        if el["i"] == index:
            if el["t"] and _visible(el) and min(el["w"], el["h"]) >= HIDDEN_PX:
                out.append(el)
            continue
        if el["d"] <= depth:
            break
        if skip is not None and el["d"] > skip:
            continue
        # svg insides are drawing, not elements; under opacity 0 nothing is on screen (a closed menu, a faded slide)
        skip = el["d"] if el["k"] == 3 or el["op"] == 0 else None
        if owner is not None and owner.get(el["i"]) != ident:
            continue
        if _visible(el) and not (el["t"] and min(el["w"], el["h"]) < HIDDEN_PX):
            out.append(el)
    return out


def _family(cap_: dict, el: dict) -> str:
    fonts = cap_.get("fonts") or []
    if 0 <= el.get("ff", -1) < len(fonts) and fonts[el["ff"]]:
        return fonts[el["ff"]][0]
    return ""


def summary(cap_: dict, el: dict, origin: tuple[float, float]) -> dict:
    """The numbers of one element, colours as seen (alpha composited over the background under it)."""
    width, colour = _border(el)
    out = {"i": el["i"], "box": [round(el["x"] - origin[0]), round(el["y"] - origin[1]), round(el["w"]), round(el["h"])],
           "background": _hex(el["eb"]), "border": f"{width:g}px {_hex(_over(colour, el['eb']))}" if width else "none",
           "radius": round(el["r"], 1), "opacity": el["op"], "shadow": bool(el["sh"])}
    if el["t"]:
        out.update(color=_hex(_over(el["c"], el["eb"], el["op"])), family=_family(cap_, el), size=el["fs"],
                   weight=el["fw"], line_height=el["lh"], letter_spacing=round(el["ls"] / el["fs"], 3) if el["fs"] else 0)
    return out


def _centre(el: dict, region: dict) -> tuple[float, float]:
    return ((el["x"] + el["w"] / 2 - region["x"]) / max(region["w"], 1),
            (el["y"] + el["h"] / 2 - region["y"]) / max(region["h"], 1))


def _pair(ref: list[dict], master: list[dict], r_region: dict, m_region: dict, fits) -> list[tuple]:
    """Greedy one-to-one pairing, nearest normalised centre first. Returns (ref el | None, master el | None)."""
    candidates = []
    for i, a in enumerate(ref[:MAX_PAIRS]):
        ca = _centre(a, r_region)
        for j, b in enumerate(master[:MAX_PAIRS]):
            if fits(a, b):
                distance = math.dist(ca, _centre(b, m_region))
                if distance <= MAX_DISTANCE:
                    candidates.append((round(distance, 6), 0 if _salient(b) else 1, i, j))
    used_r, used_m, pairs = set(), set(), []
    for _, _, i, j in sorted(candidates):
        if i not in used_r and j not in used_m:
            used_r.add(i)
            used_m.add(j)
            pairs.append((ref[i], master[j]))
    pairs += [(a, None) for i, a in enumerate(ref) if i not in used_r]
    pairs += [(None, b) for j, b in enumerate(master) if j not in used_m]
    return pairs


def _text_fits(a: dict, b: dict) -> bool:
    return abs(a["fs"] - b["fs"]) <= SIZE_ROLE * max(a["fs"], b["fs"])


def _salient(el: dict) -> bool:
    """A box a person sees: painted, outlined, a control, an icon or media. Plain wrappers are layout only."""
    return _painted(el["bg"]) or _bordered(el) or el["k"] in (1, 3, 4) or bool(el.get("bi"))


def _line(el: dict) -> bool:
    """A box this thin is a line: the lines check compares it (any drawing method), not the box pairing."""
    return min(el["w"], el["h"]) <= RULE_PX


def _own_box(el: dict) -> bool:
    """A painted box that is not the inventory's (bordered boxes, controls, and painted boxes up to 48 px are
    checked there for presence and position)."""
    return _painted(el["bg"]) and not _bordered(el) and el["k"] not in (1, 3, 4) \
        and max(el["w"], el["h"]) > INVENTORY_PX and min(el["w"], el["h"]) > RULE_PX


def _box_class(el: dict) -> int:
    """Icons and media pair only with their own kind; a control may be drawn as a plain box on the other side."""
    return el["k"] if el["k"] in (3, 4) else 0


def _box_fits(a: dict, b: dict) -> bool:
    return _box_class(a) == _box_class(b) and abs(a["w"] - b["w"]) <= BOX_SIZE * max(a["w"], b["w"], 1) \
        and abs(a["h"] - b["h"]) <= BOX_SIZE * max(a["h"], b["h"], 1)


def selector(cap_: dict, index: int) -> str:
    """A CSS selector for a master element: its nearest data-ref ancestor, then :nth-child steps."""
    els = cap_["els"]
    if els[index].get("ps"):   # painted pseudo-elements are addressed through their parent
        return selector(cap_, els[index]["p"]) + ("::before" if els[index]["ps"] == 1 else "::after")
    names = {i: name for name, i in (cap_.get("refs") or {}).items()}
    children: dict[int, list[int]] = {}
    for el in els:
        if not el.get("ps"):
            children.setdefault(el["p"], []).append(el["i"])
    steps, at = [], index
    while at >= 0 and at not in names:
        parent = els[at]["p"]
        steps.append(f":nth-child({children.get(parent, [at]).index(at) + 1})")
        at = parent
    head = f'[data-ref="{names[at]}"]' if at >= 0 else ":root"
    return " > ".join([head, *reversed(steps)]) if steps else head


def _token(tokens: dict | None, group: str, want) -> str | None:
    for token in (tokens or {}).get(group, []):
        value = token.get("value")
        if group == "colors" and isinstance(value, str) and len(value) == 7:
            rgb = tuple(int(value[k:k + 2], 16) for k in (1, 3, 5))
            if delta_e(rgb, tuple(want)) <= TOKEN_DELTA_E:
                return token["name"]
        if group == "text" and isinstance(token.get("px"), (int, float)) and abs(token["px"] - want) <= SIZE_PX:
            return token["name"]
    return None


def _css(sel: str, prop: str, value: str, have: str, want: str) -> str:
    return f"{sel} {{ {prop}: {value} /* want {want}, have {have} */ }}"


def _label(el: dict, origin: tuple[float, float], kind: str) -> str:
    at = f"at {round(el['x'] - origin[0])},{round(el['y'] - origin[1])}"
    if kind == "text":
        return f"text {el['fs']:g}px/{el['fw']:g} {at}"
    names = {1: "control", 3: "icon", 4: "media"}
    return f"{names.get(_box_class(el), 'box')} {round(el['w'])}x{round(el['h'])} {at}"


def _record(region: str, label: str, sel: str | None, prop: str, have: str, want: str, delta: str,
            css: str | None) -> dict:
    return {"region": region, "el": label, "selector": sel, "prop": prop, "have": have, "want": want,
            "delta": delta, "css": css}


def _colour_diff(region, label, sel, prop, m_rgb, r_rgb, tokens) -> dict | None:
    distance = delta_e(tuple(m_rgb), tuple(r_rgb))
    if distance <= COLOR_DELTA_E:
        return None
    want, have = _hex(r_rgb), _hex(m_rgb)
    name = _token(tokens, "colors", r_rgb)
    value = f"var({name})" if name else f"{want} /* no token within ΔE {TOKEN_DELTA_E:g}: add one */"
    return _record(region, label, sel, prop, have, want, f"ΔE {distance:.1f}, limit {COLOR_DELTA_E:g}",
                   _css(sel, prop, value, have, want) if sel else None)


def _text_diffs(region, r, m, origin, master, tokens) -> list[dict]:
    sel = selector(master, m["i"])
    label = _label(m, origin, "text")
    out = []
    colour = _colour_diff(region, label, sel, "color", _over(m["c"], m["eb"], m["op"]), _over(r["c"], r["eb"], r["op"]),
                          tokens)
    if colour:
        out.append(colour)
    if m["fw"] != r["fw"]:
        out.append(_record(region, label, sel, "font-weight", f"{m['fw']:g}", f"{r['fw']:g}", "",
                           _css(sel, "font-weight", f"{r['fw']:g}", f"{m['fw']:g}", f"{r['fw']:g}")))
    if abs(m["fs"] - r["fs"]) > SIZE_PX:
        name = _token(tokens, "text", r["fs"])
        value = f"var({name})" if name else f"{r['fs']:g}px"
        out.append(_record(region, label, sel, "font-size", f"{m['fs']:g}px", f"{r['fs']:g}px",
                           f"{m['fs'] - r['fs']:+g}px, limit {SIZE_PX:g}px",
                           _css(sel, "font-size", value, f"{m['fs']:g}px", f"{r['fs']:g}px")))
    r_em, m_em = (r["ls"] / r["fs"] if r["fs"] else 0), (m["ls"] / m["fs"] if m["fs"] else 0)
    if abs(m_em - r_em) > LETTER_SPACING_EM:
        want, have = f"{round(r_em, 3):g}em", f"{round(m_em, 3):g}em"
        out.append(_record(region, label, sel, "letter-spacing", have, want,
                           f"{m_em - r_em:+.3f}em, limit {LETTER_SPACING_EM:g}em",
                           _css(sel, "letter-spacing", want, have, want)))
    return out


def _box_diffs(region, r, m, origin, master, tokens) -> list[dict]:
    if not (_painted(r["bg"]) or _painted(m["bg"]) or _bordered(r) or _bordered(m)):
        return []
    sel = selector(master, m["i"])
    label = _label(m, origin, "box")
    out = [_colour_diff(region, label, sel, "background-color", m["eb"], r["eb"], tokens)]
    if _bordered(r) and _bordered(m):
        out.append(_colour_diff(region, label, sel, "border-color", _over(_border(m)[1], m["eb"]),
                                _over(_border(r)[1], r["eb"]), tokens))
    return [d for d in out if d]


def _frame(els: list[dict], i: int, paired) -> int:
    """The nearest ancestor of element i that is paired (the region root always is)."""
    k = els[i]["p"]
    while k >= 0 and k not in paired:
        k = els[k]["p"]
    return k


def _before(els: list[dict], i: int, frame: int, paired) -> int | None:
    """The nearest earlier paired element in the same frame that is not an ancestor of i: the one it flows after."""
    above, k = set(), els[i]["p"]
    while k >= 0:
        above.add(k)
        k = els[k]["p"]
    for j in range(i - 1, frame, -1):
        if j in paired and j not in above and _frame(els, j, paired) == frame:
            return j
    return None


def _offset(a: dict, fa: dict, b: dict, fb: dict, axis: int) -> float:
    """Signed offset of b in its frame against a in its own, on the best-aligned anchor (start, centre or end)."""
    p, size = ("x", "w") if axis == 0 else ("y", "h")
    deltas = [(b[p] + f * b[size] - fb[p] - f * fb[size]) - (a[p] + f * a[size] - fa[p] - f * fa[size])
              for f in (0.0, 0.5, 1.0)]
    return min(deltas, key=abs)


def _placement_diffs(region: str, ref: dict, master: dict, matched: dict[int, int], m_origin) -> list[dict]:
    """Paired elements that sit elsewhere in their frame (the nearest paired ancestor) AND after their previous
    paired neighbour: a nudge or a wrong offset. Flow after wider or narrower copy keeps the gap to the neighbour,
    and centred or end-aligned content keeps one anchor, so neither is a diff. Inline boxes (they move with the
    copy) and approximate pseudo-element boxes are skipped."""
    r_els, m_els = ref["els"], master["els"]
    back = {m: r for r, m in matched.items()}
    out = []
    for r_i, m_i in matched.items():
        a, b = r_els[r_i], m_els[m_i]
        if a.get("ap") or b.get("ap") or 2 in (a["ds"], b["ds"]):
            continue
        fa, fb = _frame(r_els, r_i, matched), _frame(m_els, m_i, back)
        if fa < 0 or fb < 0 or matched.get(fa) != fb:   # the region root, or frames that are not partners
            continue
        pa = _before(r_els, r_i, fa, matched)
        pb = matched.get(pa) if pa is not None else None
        flows = pb is not None and _before(m_els, m_i, fb, back) == pb
        off = []
        for axis, (p, size) in enumerate((("x", "w"), ("y", "h"))):
            delta = _offset(a, r_els[fa], b, m_els[fb], axis)
            # the gap to the neighbour counts along the flow only: across rows (x after a box above) it says nothing
            beside = flows and r_els[pa]["y"] + r_els[pa]["h"] > a["y"]
            if flows and (p == "y" or beside):
                gap = (b[p] - m_els[pb][p] - m_els[pb][size]) - (a[p] - r_els[pa][p] - r_els[pa][size])
                if p == "y" and beside:   # side by side: compare the tops
                    gap = (b["y"] - m_els[pb]["y"]) - (a["y"] - r_els[pa]["y"])
                delta = min(delta, gap, key=abs)
            off.append(round(delta, 1))
        moved = [(axis, d) for axis, d in zip("xy", off) if abs(d) > PLACE_PX]
        if any(abs(d) > PLACE_MAX_PX for d in off):
            continue
        if moved:
            have = ", ".join(f"{axis}{d:+g}" for axis, d in moved)
            want = ", ".join(f"{axis}+0" for axis, _ in moved)
            out.append(_record(region, _label(b, m_origin, "text" if b["t"] else "box"), selector(master, m_i),
                               "placement", have, want, f"px in its frame and after its neighbour, limit {PLACE_PX:g}px",
                               None))
    return out


def _smoothing_diff(region: str, pairs: list[tuple], master: dict) -> dict | None:
    """Font smoothing is inherited and changes every text at once, so it is one diff per region, aimed at the root."""
    off = [(r, m) for r, m in pairs if r.get("sm", 0) != m.get("sm", 0)]
    if not off:
        return None
    r, m = off[0]
    want, have = SMOOTHING[r.get("sm", 0)], SMOOTHING[m.get("sm", 0)]
    sel = '[data-ref="root"]' if "root" in (master.get("refs") or {}) else ":root"
    value = want + ("; -moz-osx-font-smoothing: grayscale" if want == "antialiased" else "")
    return _record(region, f"{len(off)} of {len(pairs)} texts", sel, "-webkit-font-smoothing", have, want,
                   "light-on-dark text renders about a quarter thinner with grayscale antialiasing",
                   _css(sel, "-webkit-font-smoothing", value, have, want))


def region_diffs(region: str, ref: dict, r_index: int, master: dict, m_index: int,
                 tokens: dict | None = None, owners: tuple[dict, dict] | None = None, label: str | None = None,
                 placement: bool = True) -> dict:
    """{"pairs": [...], "diffs": [...]} for one paired region at one width. `owners` (element -> innermost region,
    for each side) keeps nested regions out; `label` names the region in the records (default: its id)."""
    ident, region = region, label or region
    r_region, m_region = ref["els"][r_index], master["els"][m_index]
    r_origin, m_origin = (r_region["x"], r_region["y"]), (m_region["x"], m_region["y"])
    r_els = region_elements(ref, r_index, *((owners[0], ident) if owners else ()))
    m_els = region_elements(master, m_index, *((owners[1], ident) if owners else ()))
    pairs, diffs, both, matched = [], [], [], {r_index: m_index}
    for kind, fits, r_pick, m_pick in (("text", _text_fits, lambda e: e["t"], lambda e: e["t"]),
                                       ("box", _box_fits, lambda e: _salient(e) and not _line(e) and e["i"] != r_index,
                                        lambda e: not _line(e) and e["i"] != m_index)):   # the root is the region style's
        for r, m in _pair([e for e in r_els if r_pick(e)], [e for e in m_els if m_pick(e)], r_region, m_region, fits):
            if kind == "box" and m is not None and r is None and not _salient(m):
                continue    # master wrappers have no reference partner by design
            pairs.append({"kind": kind, "ref": summary(ref, r, r_origin) if r else None,
                          "master": summary(master, m, m_origin) if m else None,
                          "selector": selector(master, m["i"]) if m else None})
            if r and m:
                matched.setdefault(r["i"], m["i"])
                if kind == "text":
                    both.append((r, m))
                    diffs += _text_diffs(region, r, m, m_origin, master, tokens)
                else:
                    diffs += _box_diffs(region, r, m, m_origin, master, tokens)
                continue
            el, origin = (r, r_origin) if r else (m, m_origin)
            if kind == "box" and not _own_box(el):
                continue    # unpaired outlines, controls, icons and small boxes are the inventory's findings
            diffs.append(_record(region, _label(el, origin, kind), selector(master, m["i"]) if m else None,
                                 kind, "missing" if r else "extra", "present" if r else "absent", "unpaired", None))
    if placement:
        diffs += _placement_diffs(region, ref, master, matched, m_origin)
    smoothing = _smoothing_diff(region, both, master)
    if smoothing:
        diffs.append(smoothing)
    return {"pairs": pairs, "diffs": diffs, "matched": matched}


KINDS = {"color": "text colour", "font-weight": "weight", "font-size": "size", "letter-spacing": "letter-spacing",
         "-webkit-font-smoothing": "smoothing", "background-color": "background", "border-color": "border colour",
         "text": "unpaired text", "box": "unpaired box", "placement": "position"}
MAX_FINDINGS = 6          # per region in the check report; `inspect` and `fixlist` list them all


def kind(d: dict) -> str:
    return KINDS.get(d["prop"], d["prop"])


def check_region(name: str, ident: str, ref: dict, r_index: int, master: dict, m_index: int,
                 owners: tuple[dict, dict], placement: bool = True) -> tuple[list[str], dict]:
    """The gated per-element check of one region: findings (capped) and {"pairs": n, "kinds": {kind: count}}."""
    out = region_diffs(ident, ref, r_index, master, m_index, owners=owners, label=name, placement=placement)
    kinds: dict[str, int] = {}
    for d in out["diffs"]:
        kinds[kind(d)] = kinds.get(kind(d), 0) + 1
    found = [finding(d) for d in out["diffs"]]
    if len(found) > MAX_FINDINGS:
        found = found[:MAX_FINDINGS] + [f"{name}: +{len(found) - MAX_FINDINGS} more element differences "
                                        f"(`sekure ui fixlist` lists them all)"]
    return found, {"pairs": sum(1 for p in out["pairs"] if p["ref"] and p["master"]), "kinds": kinds}


def finding(d: dict) -> str:
    if d["prop"] in ("text", "box"):
        where = "has no partner in the master" if d["have"] == "missing" else "has no partner in the reference"
        how = f"texts pair by position and size within {SIZE_ROLE:.0%}" if d["prop"] == "text" \
            else f"painted boxes pair by position and box within {BOX_SIZE:.0%}"
        return f"{d['region']}: {d['el']} {where} ({how})"
    return f"{d['region']}: {d['el']}: {d['prop']} {d['have']} vs reference {d['want']}" + \
        (f" ({d['delta']})" if d["delta"] else "")


# --- reading a run ---------------------------------------------------------------------------------------------

def _latest_round(run_id: str) -> Path:
    rounds = cap.run_dir(run_id) / "rounds"
    done = sorted(p for p in rounds.iterdir() if p.name.isdigit() and (p / "report.json").is_file()) \
        if rounds.is_dir() else []
    if not done:
        raise cap.CaptureError(f"run {run_id} has no checked round yet; run `sekure ui check` first")
    return done[-1]


def _tokens(run_id: str) -> dict:
    path = cap.run_dir(run_id) / "tokens.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def _round_inputs(run_id: str) -> tuple[dict, dict, list, dict, Path]:
    from . import match

    directory = _latest_round(run_id)
    report = json.loads((directory / "report.json").read_text(encoding="utf-8"))
    reference = cap.load_capture(run_id)["widths"]
    master = json.loads((directory / "master-capture.json").read_text(encoding="utf-8"))["widths"]
    regions = []
    if report.get("manifest"):
        path = Path(report["manifest"])
        if not path.is_absolute():   # rounds before UI-2.5 stored it as given on the command line
            beside = Path(report.get("master", "")).parent / path.name
            path = beside if beside.is_file() else path
        try:
            regions = match.load_manifest(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            raise cap.CaptureError(f"cannot read the round's manifest {path}: {exc}") from None
    return reference, master, regions, report, directory


def owners_for(ref: dict, master: dict, regions: list) -> tuple[dict, dict]:
    """Element -> innermost manifest region, on each side."""
    from .precision import owners

    in_ref = {r.id: cap.position(ref, r.index) for r in regions if cap.position(ref, r.index) < len(ref["els"])}
    in_master = {r.id: master["refs"][r.id] for r in regions if r.id in (master.get("refs") or {})}
    return owners(ref, in_ref), owners(master, in_master)


def _widths(reference: dict, master: dict) -> list[str]:
    return sorted(set(reference) & set(master), key=int, reverse=True)


def inspect(run_id: str, region: str, width: str | None = None, at: tuple[float, float] | None = None) -> dict:
    """Every element of one region, both sides, paired; with --at, only pairs whose box contains the point
    (region coordinates)."""
    reference, master, regions, report, directory = _round_inputs(run_id)
    found = next((r for r in regions if r.id == region), None)
    if found is None:
        raise cap.CaptureError(f"region {region!r} is not in the round's manifest")
    width = width or _widths(reference, master)[0]
    if width not in reference or width not in master:
        raise cap.CaptureError(f"width {width} was not captured on both sides")
    m_index = master[width].get("refs", {}).get(region)
    if m_index is None:
        raise cap.CaptureError(f'the master has no data-ref="{region}"')
    out = region_diffs(region, reference[width], cap.position(reference[width], found.index), master[width], m_index, _tokens(run_id),
                       owners_for(reference[width], master[width], regions),
                       placement=width == _widths(reference, master)[0])
    if at:
        def contains(side):
            if not side:
                return False
            x, y, w, h = side["box"]
            return x <= at[0] <= x + w and y <= at[1] <= y + h
        out["pairs"] = [p for p in out["pairs"] if contains(p["ref"]) or contains(p["master"])]
    # lines and bands are measured by the check itself (DOM edges, pixel structures): show the round's findings
    stored = (report.get("match") or {}).get("widths", {}).get(width, {}).get("findings", [])
    out["lines"] = [f for f in stored if f.split(" (", 1)[0].split(":", 1)[0] == region
                    and f.partition(":")[2].strip().startswith(LINE_FINDINGS)]
    return {"run": run_id, "round": directory.name, "region": region, "width": width, **out}


def _side(s: dict | None) -> str:
    if not s:
        return "-"
    x, y, w, h = s["box"]
    parts = [f"{w}x{h} at {x},{y}", f"bg {s['background']}", f"border {s['border']}", f"r {s['radius']:g}"]
    if "color" in s:
        parts = [f"{s['family'] or '?'} {s['size']:g}px/{s['weight']:g} ls {s['letter_spacing']:g}em "
                 f"lh {s['line_height']:g}", f"color {s['color']}", *parts]
    if s["opacity"] != 1:
        parts.append(f"opacity {s['opacity']:g}")
    if s["shadow"]:
        parts.append("shadow")
    return "; ".join(parts)


LINE_FINDINGS = ("edge ", "structure ")


def render_inspect(listing: dict) -> str:
    lines = [f"{listing['region']} at {listing['width']}px (round {listing['round']}): "
             f"{len(listing['pairs'])} pairs, {len(listing['diffs'])} differences"]
    for k, pair in enumerate(listing["pairs"], 1):
        lines.append(f"{k:>3}. {pair['kind']} {pair['selector'] or '(reference only)'}")
        lines.append(f"     ref    {_side(pair['ref'])}")
        lines.append(f"     master {_side(pair['master'])}")
    if listing["diffs"]:
        lines.append("differences (suggested CSS):")
        lines.extend(f"  {finding(d)}" + (f"\n    {d['css']}" if d["css"] else "") for d in listing["diffs"])
    if listing.get("lines"):
        lines.append("lines and bands (from the round's check):")
        lines.extend(f"  {f.split(': ', 1)[1]}" for f in listing["lines"])
    return "\n".join(lines)


def fixlist(run_id: str) -> list[dict]:
    """The latest round as an ordered to-do list: per-element differences (widest width first, each element and
    property once, in manifest order), then every other finding of the report."""
    reference, master, regions, report, _ = _round_inputs(run_id)
    tokens = _tokens(run_id)
    items, seen, texts = [], set(), set()
    for width in _widths(reference, master):
        owned = owners_for(reference[width], master[width], regions)
        for region in regions:
            m_index = master[width].get("refs", {}).get(region.id)
            r_index = cap.position(reference[width], region.index)
            if region.decorative or m_index is None or r_index >= len(reference[width]["els"]):
                continue
            for d in region_diffs(region.id, reference[width], r_index, master[width], m_index, tokens,
                                  owned, placement=width == _widths(reference, master)[0])["diffs"]:
                texts.add(finding(d))
                key = (d["region"], d["selector"] or d["el"], d["prop"])
                if key not in seen:
                    seen.add(key)
                    items.append({**d, "width": width})
    for gate in report.get("gates", []):
        for f in gate.get("findings", []):
            items.append({"other": f"{gate['name']}: {f.get('message', f)}"})
    for f in report.get("font", {}).get("findings", []):
        items.append({"other": f})
    others = set()
    for width, result in (report.get("match") or {}).get("widths", {}).items():
        for f in result.get("findings", []):
            if f not in texts and f not in others:
                others.add(f)
                items.append({"other": f"{width}px {f}" if not f.startswith(("type scale", "spacing")) else f})
    return items


def render_fixlist(items: list[dict]) -> str:
    lines = []
    for k, item in enumerate(items, 1):
        if "other" in item:
            lines.append(f"{k}. {item['other']}")
            continue
        lines.append(f"{k}. {item['region']} > {item['el']}: {item['prop']} have {item['have']} want {item['want']} "
                     f"({item['width']}px)")
        if item["css"]:
            lines.append(f"   {item['css']}")
    return "\n".join(lines) if lines else "nothing to fix"
