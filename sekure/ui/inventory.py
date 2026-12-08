"""Detail inventory: the small things SSIM misses at 32 px, measured from capture numbers (no pixels).

Inside each paired region, every visible thin rule, small icon, dot or badge, bordered box and control of the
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


def _kind(el: dict) -> str | None:
    w, h = el["w"], el["h"]
    if el["k"] == 1:
        return "control"
    if el["k"] in (3, 4):
        return "icon" if max(w, h) <= ICON_PX else None
    bordered = 0 < el.get("bw", 0) <= RULE_THICK_PX and _painted(el.get("bc", [0, 0, 0, 0]))  # older captures: none
    if min(w, h) <= RULE_THICK_PX and max(w, h) >= RULE_LONG_PX and (_painted(el["bg"]) or bordered):
        return "divider" if w >= h else "vertical rule"
    if max(w, h) <= DOT_PX and (_painted(el["bg"]) or bordered):
        return "short rule" if min(w, h) <= RULE_THICK_PX and max(w, h) >= 4 * min(w, h) else "dot or badge"
    if bordered:
        return "bordered box"
    return None


def items(cap: dict, owner: dict[int, str], ident: str, index: int) -> list[dict]:
    """The details of region `ident` (root element `index`), positions relative to the region's box."""
    els = cap["els"]
    region = els[index]
    out: list[dict] = []
    skip_below = None   # depth of an svg or media whose insides are its own drawing, not details
    for el in els[index + 1:]:
        if el["d"] <= region["d"]:
            break
        if skip_below is not None:
            if el["d"] > skip_below:
                continue
            skip_below = None
        if el["k"] in (3, 4):
            skip_below = el["d"]
        if owner.get(el["i"]) != ident or not el["v"] or el["op"] <= 0 or el.get("u") or el["w"] <= 0 or el["h"] <= 0:
            continue
        kind = _kind(el)
        item = {"kind": kind, "x": round(el["x"] - region["x"]), "y": round(el["y"] - region["y"]),
                "w": round(el["w"]), "h": round(el["h"])}
        if kind and item not in out:   # a wrapper and its content on the same box are one detail
            out.append(item)
            if len(out) >= MAX_ITEMS:
                break
    return out


def _fits(a: dict, b: dict, tol: tuple[float, float]) -> tuple[bool, bool]:
    size = ICON_SIZE_PX if a["kind"] == "icon" else SIZE_PX
    near = abs(a["x"] - b["x"]) <= tol[0] and abs(a["y"] - b["y"]) <= tol[1]
    return near, abs(a["w"] - b["w"]) <= size and abs(a["h"] - b["h"]) <= size


def _distance(a: dict, b: dict) -> float:
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]) + abs(a["w"] - b["w"]) + abs(a["h"] - b["h"])


def _greedy(ref: list[dict], master: list[dict], ok) -> list[tuple[int, int]]:
    """Pairs of the same kind that pass `ok`, closest first; each item is used once."""
    candidates = sorted((_distance(a, b), i, j) for i, a in enumerate(ref) for j, b in enumerate(master)
                        if a["kind"] == b["kind"] and ok(a, b))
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


def compare(name: str, ref: list[dict], master: list[dict], region: tuple[float, float]) -> list[str]:
    """Findings for one region: details missing, moved, resized or extra in the master."""
    tol = (max(POS_PX, POS_PCT * region[0]), max(POS_PX, POS_PCT * region[1]))
    matched = _greedy(ref, master, lambda a, b: all(_fits(a, b, tol)))
    left_r = [i for i in range(len(ref)) if i not in {p[0] for p in matched}]
    left_m = [j for j in range(len(master)) if j not in {p[1] for p in matched}]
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
    found = compare(name, r_items, m_items, (r_el["w"], r_el["h"]))
    return found, {"reference": len(r_items), "master": len(m_items), "findings": len(found)}
