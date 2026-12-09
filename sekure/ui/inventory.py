"""Detail inventory: the small things SSIM misses at 32 px, measured from capture numbers (no pixels).

Inside each paired region, every visible thin rule, small icon, tile, dot or badge, bordered box (a border or a
box-shadow ring up to 2 px) and control of the
reference needs a master partner of the same kind at the same place (relative to the region) and of the same size.
Each one left over on either side is a finding that names the region, the kind and where it is.
"""
from __future__ import annotations

RULE_THICK_PX = 2.0     # a rule is at most 2 px thick...
RULE_LONG_PX = 24.0     # ...and at least 24 px long
ICON_PX = 48.0          # svg, img, canvas and other media up to 48 px on their longer side
DOT_PX = 24.0           # painted boxes up to 24 px: status dots, small badges
POS_PX = 8.0            # a partner sits within max(8 px, 3% of the region) on each axis...
POS_PCT = 0.03
SIZE_PX = 2.0           # ...and is within 2 px in width and height
ICON_SIZE_PX = 4.0      # (icons 4 px: icon sets differ slightly in their boxes)
MAX_ITEMS = 150         # per region and side, in DOM order; keeps the pairing bounded
MAX_FINDINGS = 6        # per region and width; the rest are counted


def _painted(colour: list[float]) -> bool:
    return colour[3] > 0


def _bordered(el: dict) -> bool:
    """A border of at most 2 px, or a box-shadow ring drawn like one (zero offsets and blur, spread up to 2 px)."""
    if 0 < el.get("bw", 0) <= RULE_THICK_PX and _painted(el.get("bc", [0, 0, 0, 0])):   # older captures: none
        return True
    x, y, blur, spread = el.get("bs", [0, 0, 0, 0])
    return not (x or y or blur) and 0 < spread <= RULE_THICK_PX and _painted(el.get("bsc", [0, 0, 0, 0]))


def _kind(el: dict, has_text: bool) -> str | None:
    w, h = el["w"], el["h"]
    if el["k"] == 1:
        return "control"
    if el["k"] in (3, 4):
        return "icon" if max(w, h) <= ICON_PX else None
    bordered = _bordered(el)
    painted = _painted(el["bg"]) or bordered
    if min(w, h) <= RULE_THICK_PX and max(w, h) >= RULE_LONG_PX and painted:
        return "divider" if w >= h else "vertical rule"
    if max(w, h) <= DOT_PX and painted:
        return "short rule" if min(w, h) <= RULE_THICK_PX and max(w, h) >= 4 * min(w, h) else "dot or badge"
    if max(w, h) <= ICON_PX and painted and not has_text:
        return "tile"
    if bordered:
        return "bordered box"
    return None


def _text_below(els: list[dict]) -> list[bool]:
    """Per element: it or anything inside it has text (one pass from the end; parents come before children)."""
    flag = [bool(el["t"]) for el in els]
    for el in reversed(els):
        if flag[el["i"]] and 0 <= el["p"] < len(els):
            flag[el["p"]] = True
    return flag


def _visible(el: dict) -> bool:
    return bool(el["v"]) and el["op"] > 0 and not el.get("u") and el["w"] > 0 and el["h"] > 0


def items(cap: dict, owner: dict[int, str], ident: str, index: int) -> list[dict]:
    """The details of region `ident` (root element `index`), positions relative to the region's box."""
    els = cap["els"]
    region = els[index]
    text = _text_below(els)
    out: list[dict] = []
    skip_below = None   # depth of an svg or media whose insides are its own drawing, not details
    for el in els[index + 1:]:
        if el["d"] <= region["d"]:
            break
        if skip_below is not None:
            if el["d"] > skip_below:
                continue
            skip_below = None
        if el["k"] in (3, 4) or el["op"] == 0:   # nothing under opacity 0 is on screen
            skip_below = el["d"]
        if owner.get(el["i"]) != ident or not _visible(el):
            continue
        kind = _kind(el, text[el["i"]])
        item = {"kind": kind, "x": round(el["x"] - region["x"]), "y": round(el["y"] - region["y"]),
                "w": round(el["w"]), "h": round(el["h"]), "text": text[el["i"]]}
        if el.get("ap"):
            item["ap"] = 1   # an in-flow pseudo-element: its place is a guess (the parent's content box)
        if kind and item not in out:   # a wrapper and its content on the same box are one detail
            out.append(item)
            if len(out) >= MAX_ITEMS:
                break
    return out


def boxes(cap: dict, owner: dict[int, str], ident: str, index: int) -> list[dict]:
    """Every visible element box of the region, whatever its kind: a master control may pair with any of them."""
    els = cap["els"]
    region = els[index]
    text = _text_below(els)
    return [{"kind": "box", "x": round(el["x"] - region["x"]), "y": round(el["y"] - region["y"]),
             "w": round(el["w"]), "h": round(el["h"]), "text": text[el["i"]]}
            for el in els[index + 1:index + 1 + 2000] if owner.get(el["i"]) == ident and _visible(el)][:MAX_ITEMS * 4]


TEXT_WIDTH_KINDS = ("control", "bordered box", "dot or badge")   # with text inside, their width follows the copy


def _fits(a: dict, b: dict, tol: tuple[float, float]) -> tuple[bool, bool]:
    size = ICON_SIZE_PX if a["kind"] in ("icon", "tile") or b["kind"] in ("icon", "tile") else SIZE_PX
    near = abs(a["x"] - b["x"]) <= tol[0] and abs(a["y"] - b["y"]) <= tol[1]
    width_free = a.get("text") and b.get("text") and (a["kind"] in TEXT_WIDTH_KINDS or b["kind"] in TEXT_WIDTH_KINDS)
    return near, (width_free or abs(a["w"] - b["w"]) <= size) and abs(a["h"] - b["h"]) <= size


def _distance(a: dict, b: dict) -> float:
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]) + abs(a["w"] - b["w"]) + abs(a["h"] - b["h"])


LOOK_ALIKE = ({"tile", "icon"},)   # a painted tile around an icon and an svg drawn at the same box look the same


def _same_kind(a: dict, b: dict, alike: bool) -> bool:
    return a["kind"] == b["kind"] or (alike and any({a["kind"], b["kind"]} == group for group in LOOK_ALIKE))


def _greedy(ref: list[dict], master: list[dict], ok, alike: bool = False) -> list[tuple[int, int]]:
    """Pairs of the same kind (or look-alike kinds, with `alike`) that pass `ok`, closest first; each item once."""
    candidates = sorted((_distance(a, b), i, j) for i, a in enumerate(ref) for j, b in enumerate(master)
                        if _same_kind(a, b, alike) and ok(a, b))
    used_r: set[int] = set()
    used_m: set[int] = set()
    pairs = []
    for _, i, j in candidates:
        if i not in used_r and j not in used_m:
            used_r.add(i)
            used_m.add(j)
            pairs.append((i, j))
    return pairs


def _moved(dx: float, dy: float) -> str:
    parts = []
    if dx:
        parts.append(f"{abs(dx):.0f} px {'right' if dx > 0 else 'left'}")
    if dy:
        parts.append(f"{abs(dy):.0f} px {'down' if dy > 0 else 'up'}")
    return " and ".join(parts)


def compare(name: str, ref: list[dict], master: list[dict], region: tuple[float, float],
            ref_boxes: list[dict] = ()) -> list[str]:
    """Findings for one region: details missing, moved, resized or extra in the master."""
    tol = (max(POS_PX, POS_PCT * region[0]), max(POS_PX, POS_PCT * region[1]))
    # an approximate box (in-flow pseudo-element) has no known place: it pairs by kind and size only
    matched = _greedy(ref, master, lambda a, b: all(_fits(a, b, tol)) or ((a.get("ap") or b.get("ap")) and _fits(a, b, tol)[1]),
                      alike=True)
    left_r = [i for i in range(len(ref)) if i not in {p[0] for p in matched}]
    left_m = [j for j in range(len(master)) if j not in {p[1] for p in matched}]
    # a master control may pair with any reference element of the same box (the reference may draw it as a div)
    for j in list(left_m):
        b = master[j]
        if b["kind"] == "control" and any(all(_fits(dict(box, kind="control"), b, tol)) for box in ref_boxes):
            left_m.remove(j)
            left_r = [i for i in left_r if not all(_fits(dict(ref[i], kind="control"), b, tol))]
    findings = []
    # what is left: same place but another size is "resized"; same size elsewhere is "moved"; the rest is
    # missing or extra (a far item of another size is a different detail, not this one moved)
    for i, j in _greedy([ref[i] for i in left_r], [master[j] for j in left_m], lambda a, b: any(_fits(a, b, tol))):
        a, b = ref[left_r[i]], master[left_m[j]]
        if _fits(a, b, tol)[0]:
            findings.append(f"{name}: {a['kind']} is {b['w']}x{b['h']} px, reference {a['w']}x{a['h']} px "
                            f"(at x={a['x']}, y={a['y']})")
        else:
            findings.append(f"{name}: {a['kind']} moved {_moved(b['x'] - a['x'], b['y'] - a['y'])} "
                            f"(reference x={a['x']}, y={a['y']}; master x={b['x']}, y={b['y']})")
        left_r[i] = left_m[j] = -1
    for i in left_r:
        if i >= 0:
            a = ref[i]
            findings.append(f"{name}: {a['kind']} missing at x={a['x']}, y={a['y']} ({a['w']}x{a['h']} px in the reference)")
    for j in left_m:
        if j >= 0:
            b = master[j]
            findings.append(f"{name}: extra {b['kind']} at x={b['x']}, y={b['y']} (not in the reference)")
    if len(findings) > MAX_FINDINGS:
        rest = len(findings) - MAX_FINDINGS
        findings = findings[:MAX_FINDINGS] + [f"{name}: {rest} more detail differences (rules, icons, dots, controls)"]
    return findings


def region(name: str, ident: str, ref: dict, r_index: int, r_owner: dict[int, str],
           master: dict, m_index: int, m_owner: dict[int, str]) -> tuple[list[str], dict]:
    """Inventory findings for one paired region, plus the item counts per side for the report."""
    r_items = items(ref, r_owner, ident, r_index)
    m_items = items(master, m_owner, ident, m_index)
    r_el = ref["els"][r_index]
    found = compare(name, r_items, m_items, (r_el["w"], r_el["h"]), boxes(ref, r_owner, ident, r_index))
    return found, {"reference": len(r_items), "master": len(m_items), "findings": len(found)}
