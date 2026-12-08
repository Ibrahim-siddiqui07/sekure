"""Precision checks per paired region: type thickness (ink and stem measured on canvas) and box style.

Every number comes from the numbers-only capture. Each check is a named limit and produces a finding that names the
region, the direction and the size of the difference.
"""
from __future__ import annotations

from collections import Counter

from .tokens import delta_e

THICKNESS_LIMIT = 0.06     # stem width may differ by 6% (ink density is reported, never gated)
ADVANCE_LIMIT = 0.02       # advance width of the sample string may differ by 2%
LETTER_SPACING_EM = 0.01
COLOR_DELTA_E = 3.0
BORDER_PX = 0.5
RADIUS_PX = 1.0
OPACITY_DELTA = 0.05
ICON_PX = 1.0
MAX_ROLE_FINDINGS = 4      # ...and at most this many role findings per region, then a count
MAX_TYPE_SIZES = 3         # thickness is compared for the reference's three largest text sizes (by area) per region
SIZE_MATCH = 0.10          # a master text size pairs with a reference size within 10%


def _region(cap: dict, index: int) -> list[dict]:
    els = cap["els"]
    depth = els[index]["d"]
    out = [els[index]]
    for el in els[index + 1:]:
        if el["d"] <= depth:
            break
        out.append(el)
    return [el for el in out if el["v"] and not el.get("u")]


def _text(cap: dict, index: int) -> list[dict]:
    return [el for el in _region(cap, index) if el["t"]]


def _sizes(cap: dict, index: int) -> dict[float, dict]:
    """Text in a region grouped by font size: area, and area per style index."""
    styles = cap.get("ts") or []
    groups: dict[float, dict] = {}
    for el in _text(cap, index):
        if not 0 <= el.get("s", -1) < len(styles):
            continue
        group = groups.setdefault(round(el["fs"]), {"area": 0.0, "styles": Counter(), "ls": Counter()})
        area = el["w"] * el["h"]
        group["area"] += area
        group["styles"][el["s"]] += area
        group["ls"][round(el["ls"] / el["fs"], 3) if el["fs"] > 0 else 0.0] += area
    return groups


def _top(counter: Counter):
    return min(counter, key=lambda k: (-counter[k], k))


def dominant_style(cap: dict, index: int) -> dict | None:
    """The text style covering the most area in a region (None when the capture has no styles or no text)."""
    area: Counter = Counter()
    for group in _sizes(cap, index).values():
        area.update(group["styles"])
    return cap["ts"][_top(area)] if area else None


def _rel(master: float, ref: float) -> float:
    return master / ref - 1 if ref > 0 else 0.0


def thickness_text(stem: float, ink: float, other: str) -> str:
    return (f"type {'heavier' if stem > 0 else 'lighter'} than {other}: stem {stem:+.0%} "
            f"(limit {THICKNESS_LIMIT:.0%}; ink {ink:+.0%}, diagnostic)")


def _compare_style(label: str, r: dict, m: dict, r_ls: float, m_ls: float) -> tuple[dict, list, list, list]:
    findings, notes = [], []
    if m["fw"] != r["fw"]:
        findings.append(f"{label}: font-weight {m['fw']:g} vs reference {r['fw']:g}")
    if m["it"] != r["it"]:
        findings.append(f"{label}: italic in the {'master' if m['it'] else 'reference'} only")
    if abs(m_ls - r_ls) > LETTER_SPACING_EM + 1e-9:
        findings.append(f"{label}: letter-spacing {m_ls:+.3f}em vs reference {r_ls:+.3f}em "
                        f"(limit {LETTER_SPACING_EM:g}em)")
    if r["wf"] and not m["wf"]:
        notes.append(f"{label}: no web font matched in the master (reference uses one); check its @font-face")
    advance = _rel(m["adv"], r["adv"])
    if abs(advance) > ADVANCE_LIMIT:
        findings.append(f"{label}: type {'wider' if advance > 0 else 'narrower'} than the reference by "
                        f"{abs(advance):.1%} (limit {ADVANCE_LIMIT:.0%})")
    # Thickness gates on stem width only. Ink per advance moves with width too, which advance already gates, so it
    # is reported as a diagnostic and never gates.
    ink, stem = _rel(m["ink"], r["ink"]), _rel(m["stem"], r["stem"])
    if abs(stem) > THICKNESS_LIMIT:
        findings.append(f"{label}: {thickness_text(stem, ink, 'the reference')}")
    elif abs(ink) > THICKNESS_LIMIT:
        notes.append(f"{label}: ink density {ink:+.0%} vs the reference (diagnostic, not gated; stem {stem:+.0%})")
    info = {"reference": r, "master": m, "ink": round(ink, 4), "stem": round(stem, 4), "advance": round(advance, 4)}
    scores = [max(0.0, 1.0 - abs(stem) / THICKNESS_LIMIT / 2),
              max(0.0, 1.0 - abs(advance) / ADVANCE_LIMIT / 2)]
    return info, findings, notes, scores


def thickness(name: str, ref: dict, r_index: int, master: dict, m_index: int) -> tuple[dict | None, list, list, list]:
    """Per font size (the reference's largest MAX_TYPE_SIZES), compare the dominant style on both sides: weight,
    italic, letter-spacing, advance width, ink density and stem width."""
    r_groups, m_groups = _sizes(ref, r_index), _sizes(master, m_index)
    if not r_groups or not m_groups:
        return None, [], [], []
    findings, notes, scores, sizes = [], [], [], {}
    ranked = sorted(r_groups, key=lambda s: (-r_groups[s]["area"], s))[:MAX_TYPE_SIZES]
    single = len(r_groups) == 1 and len(m_groups) == 1
    for size in sorted(ranked, reverse=True):
        partner = min(m_groups, key=lambda s: (abs(s - size), s))
        if not single and abs(partner - size) > SIZE_MATCH * size:
            continue  # the type-scale check reports sizes with no partner
        r_group, m_group = r_groups[size], m_groups[partner]
        label = name if single else f"{name} {size:g}px text"
        info, f, n, s = _compare_style(label, ref["ts"][_top(r_group["styles"])], master["ts"][_top(m_group["styles"])],
                                       _top(r_group["ls"]), _top(m_group["ls"]))
        sizes[f"{size:g}"] = info
        findings += f
        notes += n
        scores += s
    if not sizes:
        return None, [], [], []
    return sizes, findings, notes, scores


def _hex(rgb) -> str:
    return "#" + "".join(f"{int(round(v)):02x}" for v in rgb[:3])


def _over(color: list[float], under: list[float]) -> list[float]:
    alpha = color[3] if len(color) > 3 else 1.0
    return [color[k] * alpha + under[k] * (1 - alpha) for k in range(3)]


def _text_colour(cap: dict, index: int) -> list[float] | None:
    area: dict[tuple, float] = {}
    for el in _text(cap, index):
        key = tuple(round(v) for v in _over(el["c"], el["eb"]))
        area[key] = area.get(key, 0.0) + el["w"] * el["h"]
    if not area:
        return None
    return list(min(area, key=lambda k: (-area[k], k)))


def _icon(cap: dict, index: int) -> tuple[float, float] | None:
    sizes = Counter((round(el["w"]), round(el["h"])) for el in _region(cap, index) if el.get("k") == 3)
    if not sizes:
        return None
    return min(sizes, key=lambda s: (-sizes[s], s))


def _colour_finding(name: str, what: str, m: list[float], r: list[float]) -> str | None:
    distance = delta_e(tuple(m), tuple(r))
    if distance > COLOR_DELTA_E:
        return f"{name}: {what} {_hex(m)} vs reference {_hex(r)} (ΔE {distance:.1f}, limit {COLOR_DELTA_E:g})"
    return None


def style(name: str, ref: dict, r_index: int, master: dict, m_index: int,
          decorative: bool = False) -> tuple[dict, list, list]:
    """Background, text colour, border, radius, shadow, opacity and icon size of a paired region."""
    r, m = ref["els"][r_index], master["els"][m_index]
    found: list[str | None] = [_colour_finding(name, "background", m["eb"], r["eb"])]
    if not decorative:
        r_text, m_text = _text_colour(ref, r_index), _text_colour(master, m_index)
        if r_text and m_text:
            found.append(_colour_finding(name, "text colour", m_text, r_text))
    r_bw, m_bw = r.get("bw", 0), m.get("bw", 0)
    if abs(m_bw - r_bw) > BORDER_PX:
        found.append(f"{name}: border {m_bw:g}px vs reference {r_bw:g}px")
    elif r_bw > 0 and m_bw > 0:
        found.append(_colour_finding(name, "border colour", _over(m["bc"], m["eb"]), _over(r["bc"], r["eb"])))
    if abs(m["r"] - r["r"]) > RADIUS_PX:
        found.append(f"{name}: radius {m['r']:g}px vs reference {r['r']:g}px (limit {RADIUS_PX:g}px)")
    if m["sh"] != r["sh"]:
        found.append(f"{name}: shadow in the {'master' if m['sh'] else 'reference'} only")
    if abs(m["op"] - r["op"]) > OPACITY_DELTA:
        found.append(f"{name}: opacity {m['op']:g} vs reference {r['op']:g}")
    if not decorative:
        r_icon, m_icon = _icon(ref, r_index), _icon(master, m_index)
        if r_icon and m_icon and max(abs(m_icon[0] - r_icon[0]), abs(m_icon[1] - r_icon[1])) > ICON_PX:
            found.append(f"{name}: icons {m_icon[0]:g}x{m_icon[1]:g}px vs reference {r_icon[0]:g}x{r_icon[1]:g}px "
                         f"(limit {ICON_PX:g}px)")
    findings = [f for f in found if f]
    checks = 7 if not decorative else 5
    return {"passed": not findings, "failed": len(findings)}, findings, [1.0 - len(findings) / checks]


def owners(cap: dict, refs: dict[str, int]) -> dict[int, str]:
    """Element index -> the innermost region (of `refs`, id -> index) that contains it."""
    owner: dict[int, str] = {}
    els = cap["els"]
    for ident, index in sorted(((i, x) for i, x in refs.items() if 0 <= x < len(els)),
                               key=lambda item: (els[item[1]]["d"], item[1])):
        owner[index] = ident
        depth, k = els[index]["d"], index + 1
        while k < len(els) and els[k]["d"] > depth:
            owner[k] = ident
            k += 1
    return owner


def region_texts(cap: dict, owner: dict[int, str], ident: str) -> list[dict]:
    return [el for el in cap["els"] if owner.get(el["i"]) == ident and el["v"] and el["t"]]


def _size_groups(texts: list[dict]) -> list[tuple[float, list[dict]]]:
    """Text elements grouped by font size (within SIZE_MATCH), largest first; each group in DOM order."""
    groups: list[tuple[float, list[dict]]] = []
    for el in sorted(texts, key=lambda e: (-e["fs"], e["i"])):
        for size, members in groups:
            if abs(el["fs"] - size) <= SIZE_MATCH * size:
                members.append(el)
                break
        else:
            groups.append((el["fs"], [el]))
    return [(size, sorted(members, key=lambda e: e["i"])) for size, members in groups]


def _em(el: dict) -> float:
    return el["ls"] / max(el["fs"], 1.0)


def text_roles(name: str, r_texts: list[dict], m_texts: list[dict]) -> tuple[list[str], list[str]]:
    """Pair a region's text elements by role: by font size (largest first), then in DOM order, and compare weight and
    letter-spacing one to one. This catches a single label one weight off, which the dominant style hides. When a
    size has a different number of elements on each side (different copy), the weights and letter-spacings used at
    that size are compared as sets instead, so one missing line does not shift every pair. Sizes themselves are
    gated by the type scale."""
    m_groups = _size_groups(m_texts)
    findings, notes = [], []
    for size, r_els in _size_groups(r_texts):
        m_els = next((g for s, g in m_groups if abs(s - size) <= SIZE_MATCH * size), None)
        if not m_els:
            continue
        label = f"{name}: {size:g}px text"
        if len(r_els) == len(m_els):
            for k, (r, m) in enumerate(zip(r_els, m_els), 1):
                diffs = []
                if m["fw"] != r["fw"]:
                    diffs.append(f"font-weight {m['fw']:g} vs reference {r['fw']:g}")
                if abs(_em(m) - _em(r)) > LETTER_SPACING_EM + 1e-9:
                    diffs.append(f"letter-spacing {_em(m):+.3f}em vs reference {_em(r):+.3f}em")
                if diffs:
                    findings.append(f"{label} {k} of {len(r_els)}: " + "; ".join(diffs))
            continue
        notes.append(f"{label}: {len(m_els)} elements vs {len(r_els)} in the reference, so weights and spacing are "
                     "compared as sets")
        r_weights = sorted({r["fw"] for r in r_els})
        for weight in sorted({m["fw"] for m in m_els} - set(r_weights)):
            findings.append(f"{label}: font-weight {weight:g} in the master; the reference uses "
                            f"{', '.join(f'{w:g}' for w in r_weights)} at this size")
        r_ls = sorted({round(_em(r), 3) for r in r_els})
        for value in sorted({round(_em(m), 3) for m in m_els}):
            if all(abs(value - v) > LETTER_SPACING_EM + 1e-9 for v in r_ls):
                findings.append(f"{label}: letter-spacing {value:+.3f}em in the master; the reference uses "
                                f"{', '.join(f'{v:+.3f}em' for v in r_ls)} at this size")
    if len(findings) > MAX_ROLE_FINDINGS:
        findings = findings[:MAX_ROLE_FINDINGS] + [f"{name}: +{len(findings) - MAX_ROLE_FINDINGS} more text "
                                                   "differences by role"]
    return findings, notes
