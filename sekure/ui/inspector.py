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
    x, y, blur, spread = el.get("bs", [0, 0, 0, 0])
    return not (x or y or blur) and spread > 0 and _painted(el.get("bsc", [0, 0, 0, 0]))


def _border(el: dict) -> tuple[float, list[float]]:
    if el.get("bw", 0) > 0 and _painted(el.get("bc", [0, 0, 0, 0])):
        return el["bw"], el["bc"]
    return el.get("bs", [0, 0, 0, 0])[3], el.get("bsc", [0, 0, 0, 0])


def _visible(el: dict) -> bool:
    return bool(el["v"]) and el["op"] > 0 and el["w"] > 0 and el["h"] > 0


def region_elements(cap_: dict, index: int) -> list[dict]:
    """Visible elements inside the region (not the region itself), in DOM order, svg insides skipped."""
    els = cap_["els"]
    depth = els[index]["d"]
    out, skip = [], None
    for el in els[index + 1:]:
        if el["d"] <= depth:
            break
        if skip is not None and el["d"] > skip:
            continue
        skip = el["d"] if el["k"] == 3 else None
        if _visible(el):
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
                    candidates.append((distance, i, j))
    used_r, used_m, pairs = set(), set(), []
    for _, i, j in sorted(candidates):
        if i not in used_r and j not in used_m:
            used_r.add(i)
            used_m.add(j)
            pairs.append((ref[i], master[j]))
    pairs += [(a, None) for i, a in enumerate(ref) if i not in used_r]
    pairs += [(None, b) for j, b in enumerate(master) if j not in used_m]
    return pairs


def _text_fits(a: dict, b: dict) -> bool:
    return abs(a["fs"] - b["fs"]) <= SIZE_ROLE * max(a["fs"], b["fs"])


def _box_class(el: dict) -> int:
    return el["k"] if el["k"] in (1, 3, 4) else 0


def _box_fits(a: dict, b: dict) -> bool:
    return _box_class(a) == _box_class(b) and abs(a["w"] - b["w"]) <= BOX_SIZE * max(a["w"], b["w"], 1) \
        and abs(a["h"] - b["h"]) <= BOX_SIZE * max(a["h"], b["h"], 1)


def selector(cap_: dict, index: int) -> str:
    """A CSS selector for a master element: its nearest data-ref ancestor, then :nth-child steps."""
    els = cap_["els"]
    names = {i: name for name, i in (cap_.get("refs") or {}).items()}
    children: dict[int, list[int]] = {}
    for el in els:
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
    return _record(region, label, sel, prop, have, want, f"ΔE {distance:.1f} (limit {COLOR_DELTA_E:g})",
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
        out.append(_record(region, label, sel, "font-weight", f"{m['fw']:g}", f"{r['fw']:g}", "weight",
                           _css(sel, "font-weight", f"{r['fw']:g}", f"{m['fw']:g}", f"{r['fw']:g}")))
    if abs(m["fs"] - r["fs"]) > SIZE_PX:
        name = _token(tokens, "text", r["fs"])
        value = f"var({name})" if name else f"{r['fs']:g}px"
        out.append(_record(region, label, sel, "font-size", f"{m['fs']:g}px", f"{r['fs']:g}px",
                           f"{m['fs'] - r['fs']:+g}px (limit {SIZE_PX:g}px)",
                           _css(sel, "font-size", value, f"{m['fs']:g}px", f"{r['fs']:g}px")))
    r_em, m_em = (r["ls"] / r["fs"] if r["fs"] else 0), (m["ls"] / m["fs"] if m["fs"] else 0)
    if abs(m_em - r_em) > LETTER_SPACING_EM:
        want, have = f"{round(r_em, 3):g}em", f"{round(m_em, 3):g}em"
        out.append(_record(region, label, sel, "letter-spacing", have, want,
                           f"{m_em - r_em:+.3f}em (limit {LETTER_SPACING_EM:g}em)",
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


def region_diffs(region: str, ref: dict, r_index: int, master: dict, m_index: int,
                 tokens: dict | None = None) -> dict:
    """{"pairs": [...], "diffs": [...]} for one paired region at one width."""
    r_region, m_region = ref["els"][r_index], master["els"][m_index]
    r_origin, m_origin = (r_region["x"], r_region["y"]), (m_region["x"], m_region["y"])
    r_els, m_els = region_elements(ref, r_index), region_elements(master, m_index)
    pairs, diffs = [], []
    for kind, fits, pick in (("text", _text_fits, lambda e: e["t"]), ("box", _box_fits, lambda e: not e["t"])):
        for r, m in _pair([e for e in r_els if pick(e)], [e for e in m_els if pick(e)], r_region, m_region, fits):
            pairs.append({"kind": kind, "ref": summary(ref, r, r_origin) if r else None,
                          "master": summary(master, m, m_origin) if m else None,
                          "selector": selector(master, m["i"]) if m else None})
            if kind == "text" and r and m:
                diffs += _text_diffs(region, r, m, m_origin, master, tokens)
            elif kind == "text":
                el, origin = (r, r_origin) if r else (m, m_origin)
                diffs.append(_record(region, _label(el, origin, "text"), selector(master, m["i"]) if m else None,
                                     "text", "missing" if r else "extra", "present" if r else "absent",
                                     "unpaired", None))
            elif r and m:
                diffs += _box_diffs(region, r, m, m_origin, master, tokens)
    return {"pairs": pairs, "diffs": diffs}


def finding(d: dict) -> str:
    if d["prop"] == "text":
        where = "has no partner in the master" if d["have"] == "missing" else "has no partner in the reference"
        return f"{d['region']}: {d['el']} {where} (texts pair by position and size within {SIZE_ROLE:.0%})"
    return f"{d['region']}: {d['el']}: {d['prop']} {d['have']} vs reference {d['want']} ({d['delta']})"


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
    manifest = report.get("manifest")
    regions = match.load_manifest(json.loads(Path(manifest).read_text(encoding="utf-8"))) if manifest else []
    return reference, master, regions, report, directory


def _widths(reference: dict, master: dict) -> list[str]:
    return sorted(set(reference) & set(master), key=int, reverse=True)


def inspect(run_id: str, region: str, width: str | None = None, at: tuple[float, float] | None = None) -> dict:
    """Every element of one region, both sides, paired; with --at, only pairs whose box contains the point
    (region coordinates)."""
    reference, master, regions, _, directory = _round_inputs(run_id)
    found = next((r for r in regions if r.id == region), None)
    if found is None:
        raise cap.CaptureError(f"region {region!r} is not in the round's manifest")
    width = width or _widths(reference, master)[0]
    if width not in reference or width not in master:
        raise cap.CaptureError(f"width {width} was not captured on both sides")
    m_index = master[width].get("refs", {}).get(region)
    if m_index is None:
        raise cap.CaptureError(f'the master has no data-ref="{region}"')
    out = region_diffs(region, reference[width], found.index, master[width], m_index, _tokens(run_id))
    if at:
        def contains(side):
            if not side:
                return False
            x, y, w, h = side["box"]
            return x <= at[0] <= x + w and y <= at[1] <= y + h
        out["pairs"] = [p for p in out["pairs"] if contains(p["ref"]) or contains(p["master"])]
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
    return "\n".join(lines)


def fixlist(run_id: str) -> list[dict]:
    """The latest round as an ordered to-do list: per-element differences (widest width first, each element and
    property once, in manifest order), then every other finding of the report."""
    reference, master, regions, report, _ = _round_inputs(run_id)
    tokens = _tokens(run_id)
    items, seen, texts = [], set(), set()
    for width in _widths(reference, master):
        for region in regions:
            m_index = master[width].get("refs", {}).get(region.id)
            if region.decorative or m_index is None or region.index >= len(reference[width]["els"]):
                continue
            for d in region_diffs(region.id, reference[width], region.index, master[width], m_index, tokens)["diffs"]:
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
