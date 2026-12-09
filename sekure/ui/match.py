"""Structural score: how closely the master's regions, type scale, spacing and columns follow the reference.

Thresholds are uncalibrated starting points. The gate is pass/fail per width; the 0-100 score is context only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import NamedTuple

from .. import fsutil
from . import capture as cap
from . import inventory, inspector, precision
from .tokens import SPACE_ABS, SPACE_REL, TEXT_ABS, TEXT_REL, cluster

POSITION_LIMIT_PCT = 2.0  # % of the section's width/height...
SIZE_LIMIT_PCT = 5.0      # % of the section's width/height; also the section height itself...
ABS_LIMIT_PX = 16.0       # ...and never more than 16 px either way (a % of a tall section hides a whole line)
TYPE_RATIO = 0.10         # each font size needs a partner within 10%
SPACING_RATIO = 0.15      # each recurring spacing value needs a partner within 15%...
SPACING_SLACK_PX = 2.0    # ...or 2 px
RHYTHM_MIN_COUNT = 2      # a spacing value must recur to count as rhythm
DENSITY_MIN_RATIO = 0.4   # a region needs at least 40% of the reference's descendant count...
DENSITY_MIN_ELEMENTS = 5  # ...when the reference region has at least this many descendants
ROW_MIN_ITEMS = 3         # this many same-height children on one line or column make a row/list
ALIGN_PX = 1.0
MAX_REGIONS = 200
MAX_MANIFEST_BYTES = 256 * 1024
WORST = 3

REF = re.compile(r"e(\d{1,5})")
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class ManifestError(ValueError):
    """manifest.json is missing or malformed."""


class Region(NamedTuple):
    label: str          # e<N> from the reference map
    index: int
    id: str             # data-ref in the master
    decorative: bool    # illustration: boxes are checked, its insides are not


def load_manifest(data: object) -> list[Region]:
    """Regions from {"regions": [{"ref": "e12", "id": "card-1", "decorative": false}]}."""
    if not isinstance(data, dict) or not isinstance(data.get("regions"), list):
        raise ManifestError('manifest must be {"regions": [{"ref": "e<N>", "id": "<data-ref>"}]}')
    regions = data["regions"]
    if len(regions) > MAX_REGIONS:
        raise ManifestError(f"manifest has more than {MAX_REGIONS} regions")
    out, seen = [], set()
    for region in regions:
        if not isinstance(region, dict) or not isinstance(region.get("ref"), str) \
                or not isinstance(region.get("id"), str):
            raise ManifestError("each region needs a string ref and id")
        found = REF.fullmatch(region["ref"])
        if not found or not ID.fullmatch(region["id"]):
            raise ManifestError(f"bad region {region['ref']!r} -> {region['id']!r} (ref is e<N> from the map)")
        if region["id"] in seen:
            raise ManifestError(f"data-ref {region['id']!r} used twice")
        decorative = region.get("decorative", False)
        if not isinstance(decorative, bool):
            raise ManifestError(f"decorative must be true or false for {region['id']!r}")
        seen.add(region["id"])
        out.append(Region(region["ref"], int(found.group(1)), region["id"], decorative))
    return out


def read_manifest(path: Path) -> list[Region]:
    try:
        raw = fsutil.read_capped(path, MAX_MANIFEST_BYTES)
    except (OSError, ValueError) as exc:
        raise ManifestError(f"{path}: {exc}") from exc
    if raw is None:
        raise ManifestError(f"{path} not found")
    try:
        return load_manifest(json.loads(raw))
    except ValueError as exc:
        raise ManifestError(f"{path}: {exc}") from exc


def _metric(delta: float, limit: float) -> float:
    return max(0.0, 1.0 - delta / (2 * limit))


def _over(pct: float, px: float, limit_pct: float) -> float:
    """How far past its limits a delta is: 1.0 at the stricter of the % and px limits."""
    return max(pct / limit_pct, px / ABS_LIMIT_PX)


def _box(el: dict, root: dict) -> tuple[float, float, float, float]:
    w, h = max(root["w"], 1.0), max(root["h"], 1.0)
    return el["x"] / w * 100, el["y"] / h * 100, el["w"] / w * 100, el["h"] / h * 100


def _usable(cap: dict, skip: frozenset[int] = frozenset()):
    return (el for el in cap["els"] if el["v"] and not el["u"] and el["i"] not in skip)


def subtree(cap: dict, index: int) -> range:
    """Descendants of an element: capture order is DOM pre-order, so they follow it contiguously."""
    els = cap["els"]
    depth = els[index]["d"]
    end = index + 1
    while end < len(els) and els[end]["d"] > depth:
        end += 1
    return range(index + 1, end)


def _has_rows(kids: list[dict]) -> bool:
    by_line: dict[tuple, int] = {}
    for kid in kids:
        for key in (("top", round(kid["y"] / ALIGN_PX), round(kid["h"] / ALIGN_PX)),
                    ("left", round(kid["x"] / ALIGN_PX), round(kid["h"] / ALIGN_PX))):
            by_line[key] = by_line.get(key, 0) + 1
    return any(n >= ROW_MIN_ITEMS for n in by_line.values())


def content_kinds(cap: dict, index: int) -> dict:
    """Visible descendants of a region: how many, how deep, and which kinds of content they hold."""
    els = cap["els"]
    base = els[index]["d"]
    kinds: set[str] = set()
    kids: dict[int, list[dict]] = {}
    count = depth = 0
    for i in (index, *subtree(cap, index)):
        el = els[i]
        if not el["v"] or el.get("ps"):   # pseudo-element paint is checked as boxes, not counted as content
            continue
        if i != index:
            count += 1
            depth = max(depth, el["d"] - base)
            kids.setdefault(el["p"], []).append(el)
        kind = el.get("k", 0)
        if el["t"]:
            kinds.add("text")
        if el["rp"] or kind in (3, 4):
            kinds.add("graphic")
        if kind == 1:
            kinds.add("control")
        if kind == 2:
            kinds.add("rows")
    if any(_has_rows(group) for group in kids.values()):
        kinds.add("rows")
    return {"count": count, "depth": depth, "kinds": sorted(kinds)}


def _density(name: str, ref: dict, r_index: int, master: dict, m_index: int) -> tuple[dict, list[str], list[float]]:
    r, m = content_kinds(ref, r_index), content_kinds(master, m_index)
    info = {"ref": r["count"], "master": m["count"], "depth": [r["depth"], m["depth"]],
            "kinds": {"reference": r["kinds"], "master": m["kinds"]}}
    findings, scores = [], []
    if r["count"] >= DENSITY_MIN_ELEMENTS:
        need = DENSITY_MIN_RATIO * r["count"]
        scores.append(min(1.0, m["count"] / need))
        if m["count"] < need:
            findings.append(f"{name}: content too sparse: {m['count']} elements vs {r['count']} in the reference "
                            f"(needs at least {DENSITY_MIN_RATIO:.0%})")
    missing = sorted(set(r["kinds"]) - set(m["kinds"]))
    scores.append(1.0 - len(missing) / max(len(r["kinds"]), 1))
    if missing:
        findings.append(f"{name}: missing {', '.join(missing)} content that the reference has")
    return info, findings, scores


def _decorative_insides(cap: dict, indices: list[int]) -> frozenset[int]:
    skip: set[int] = set()
    for index in indices:
        if 0 <= index < len(cap["els"]):
            skip.update(subtree(cap, index))
    return frozenset(skip)


def _nearest(value: float, others: list[float]) -> float | None:
    return min(others, key=lambda o: (abs(o - value), o)) if others else None


def _type_sizes(cap: dict, skip: frozenset[int] = frozenset()) -> list[float]:
    return [round(v, 1) for v, _ in cluster([(el["fs"], 1.0) for el in _usable(cap, skip) if el["t"]],
                                            TEXT_REL, TEXT_ABS)]


def _rhythm(cap: dict, skip: frozenset[int] = frozenset()) -> list[float]:
    values = [(v, 1.0) for el in _usable(cap, skip) for v in (*el["pd"], *el["gp"]) if v > 0]
    return [round(v, 1) for v, n in cluster(values, SPACE_REL, SPACE_ABS) if n >= RHYTHM_MIN_COUNT]


def _type_findings(ref: dict, master: dict, skip: tuple[frozenset, frozenset]) -> tuple[list[str], list[float]]:
    findings, scores = [], []
    r_sizes, m_sizes = _type_sizes(ref, skip[0]), _type_sizes(master, skip[1])
    for side, mine, theirs, other in (("reference", r_sizes, m_sizes, "master"),
                                      ("master", m_sizes, r_sizes, "reference")):
        for value in mine:
            near = _nearest(value, theirs)
            delta = abs(near - value) / value if near is not None and value else 1.0
            scores.append(1.0 if delta <= TYPE_RATIO else _metric(delta * 100, TYPE_RATIO * 100))
            if delta > TYPE_RATIO:
                findings.append(f"type scale: {side} {value:g}px has no {other} size within {TYPE_RATIO:.0%} "
                                f"(nearest {f'{near:g}px' if near is not None else 'none'})")
    return findings, scores


def _spacing_findings(ref: dict, master: dict, skip: tuple[frozenset, frozenset]) -> tuple[list[str], list[float]]:
    findings, scores = [], []
    r_rhythm, m_rhythm = _rhythm(ref, skip[0]), _rhythm(master, skip[1])
    for side, mine, theirs, other in (("reference", r_rhythm, m_rhythm, "master"),
                                      ("master", m_rhythm, r_rhythm, "reference")):
        for value in mine:
            near = _nearest(value, theirs)
            gap = abs(near - value) if near is not None else value
            ok = near is not None and (gap / value <= SPACING_RATIO or gap <= SPACING_SLACK_PX)
            scores.append(1.0 if ok else _metric(gap / value * 100, SPACING_RATIO * 100))
            if not ok:
                findings.append(f"spacing: {side} {value:g}px recurs but the {other} has nothing within "
                                f"{SPACING_RATIO:.0%} (nearest {f'{near:g}px' if near is not None else 'none'})")
    return findings, scores


def _count(kinds: dict[str, int], kind: str, found: list[str]) -> None:
    if found:
        kinds[kind] = kinds.get(kind, 0) + len(found)


def _pair(region: Region, ref: dict, master: dict, owned: tuple[dict, dict] = ({}, {}),
          widest: bool = True) -> tuple[dict, list[str], list[str], list[float]]:
    label, index, ident = region.label, cap.position(ref, region.index), region.id
    name = f"{ident} ({label})"
    pair = {"id": ident, "ref": label, "pos": None, "size": None, "pos_px": None, "size_px": None, "cols": None,
            "density": None, "type": None, "style": None, "details": None, "elements": None, "decorative": region.decorative, "passed": True}
    findings: list[str] = []
    notes: list[str] = []
    if index >= len(ref["els"]):
        return {**pair, "passed": False}, [f"{name}: no such element in the reference capture"], notes, [0.0]
    r_el = ref["els"][index]
    m_index = master.get("refs", {}).get(ident)
    if m_index is None:
        return {**pair, "passed": False}, [f"{name}: data-ref missing in the master"], notes, [0.0]
    m_el = master["els"][m_index]
    if not r_el["v"]:
        if m_el["v"]:
            return {**pair, "passed": False}, [f"{name}: visible in the master but hidden in the reference"], notes, [0.0]
        return pair, findings, notes, []
    if not m_el["v"]:
        return {**pair, "passed": False}, [f"{name}: hidden in the master"], notes, [0.0]
    scores: list[float] = []
    kinds: dict[str, int] = {}
    pair["kinds"] = kinds
    if r_el["u"]:
        notes.append(f"{name}: moves between reference samples, box not scored")
    else:
        rx, ry, rw, rh = _box(r_el, ref["root"])
        mx, my, mw, mh = _box(m_el, master["root"])
        pos, size = max(abs(mx - rx), abs(my - ry)), max(abs(mw - rw), abs(mh - rh))
        pos_px = max(abs(m_el["x"] - r_el["x"]), abs(m_el["y"] - r_el["y"]))
        size_px = max(abs(m_el["w"] - r_el["w"]), abs(m_el["h"] - r_el["h"]))
        pair.update(pos=round(pos, 2), size=round(size, 2), pos_px=round(pos_px, 1), size_px=round(size_px, 1))
        for kind, pct, px, limit in (("position", pos, pos_px, POSITION_LIMIT_PCT), ("size", size, size_px, SIZE_LIMIT_PCT)):
            over = _over(pct, px, limit)
            scores.append(max(0.0, 1.0 - over / 2))
            if over > 1:
                kinds[kind] = kinds.get(kind, 0) + 1
                findings.append(f"{name}: {kind} off by {pct:.1f}% / {px:.0f}px (limits {limit:g}%, {ABS_LIMIT_PX:g}px)")
    if r_el["cl"] and m_el["cl"]:  # cl = 0 means "not a container", not "zero columns"
        pair["cols"] = [r_el["cl"], m_el["cl"]]
        scores.append(1.0 if r_el["cl"] == m_el["cl"] else 0.0)
        if r_el["cl"] != m_el["cl"]:
            kinds["columns"] = 1
            findings.append(f"{name}: {m_el['cl']} columns, reference has {r_el['cl']}")
    if not region.decorative:
        pair["density"], density_findings, density_scores = _density(name, ref, index, master, m_index)
        findings += density_findings
        _count(kinds, "density", density_findings)
        scores += density_scores
        pair["type"], type_findings, type_notes, type_scores = precision.thickness(name, ref, index, master, m_index)
        findings += type_findings
        _count(kinds, "type thickness", type_findings)
        notes += type_notes
        scores += type_scores
        element_findings, pair["elements"] = inspector.check_region(name, ident, ref, index, master, m_index, owned,
                                                                         placement=widest)
        findings += element_findings
        for kind, count in pair["elements"]["kinds"].items():
            kinds[kind] = kinds.get(kind, 0) + count
        scores.append(1.0 if not element_findings else 0.0)
        detail_findings, pair["details"] = inventory.region(name, ident, ref, index, owned[0], master, m_index, owned[1])
        findings += detail_findings
        _count(kinds, "inventory", detail_findings)
        scores.append(1.0 if not detail_findings else 0.0)
    pair["style"], style_findings, style_scores = precision.style(name, ref, index, master, m_index,
                                                                  region.decorative)
    findings += style_findings
    _count(kinds, "region style", style_findings)
    scores += style_scores
    pair["passed"] = not findings
    return pair, findings, notes, scores


def compare_width(ref: dict, master: dict, regions: list[Region], widest: bool = True) -> dict:
    """`widest`: placement inside frames is gated only at the widest width (narrower ones reflow with the copy)."""
    findings: list[str] = []
    notes: list[str] = []
    scores: list[float] = []
    ref_h, master_h = max(ref["root"]["h"], 1.0), master["root"]["h"]
    height_px = abs(master_h - ref_h)
    height = height_px / ref_h * 100
    over = _over(height, height_px, SIZE_LIMIT_PCT)
    scores.append(max(0.0, 1.0 - over / 2))
    kinds: dict[str, int] = {}
    if over > 1:
        kinds["section height"] = 1
        findings.append(f"section height off by {height:.1f}% / {height_px:.0f}px ({master_h:.0f} vs {ref_h:.0f}px, "
                        f"limits {SIZE_LIMIT_PCT:g}%, {ABS_LIMIT_PX:g}px)")
    pairs = []
    skip = (_decorative_insides(ref, [cap.position(ref, r.index) for r in regions if r.decorative]),
            _decorative_insides(master, [master.get("refs", {}).get(r.id, -1) for r in regions if r.decorative]))
    in_ref = {r.id: cap.position(ref, r.index) for r in regions
              if not r.decorative and cap.position(ref, r.index) < len(ref["els"])}
    in_master = {r.id: master["refs"][r.id] for r in regions if not r.decorative and r.id in master.get("refs", {})}
    owned = (precision.owners(ref, in_ref), precision.owners(master, in_master))
    for region in regions:
        pair, pair_findings, pair_notes, pair_scores = _pair(region, ref, master, owned, widest)
        if "kinds" not in pair:     # missing or hidden: the region could not be compared
            _count(kinds, "region missing", pair_findings)
        for kind, count in pair.pop("kinds", {}).items():
            kinds[kind] = kinds.get(kind, 0) + count
        pairs.append(pair)
        findings += pair_findings
        notes += pair_notes
        scores += pair_scores
    for part, kind in ((_type_findings, "type scale"), (_spacing_findings, "spacing")):
        part_findings, part_scores = part(ref, master, skip)
        _count(kinds, kind, part_findings)
        findings += part_findings
        scores += part_scores
    badness = sorted((_over(p["pos"], p["pos_px"], POSITION_LIMIT_PCT) + _over(p["size"], p["size_px"], SIZE_LIMIT_PCT),
                      p["id"], p) for p in pairs if p["pos"] is not None)
    worst = [f"{p['id']} ({p['ref']}): pos {p['pos']}% / {p['pos_px']}px, size {p['size']}% / {p['size_px']}px"
             for _, _, p in reversed(badness[-WORST:])]
    return {"passed": not findings, "score": round(100 * sum(scores) / len(scores)) if scores else 100,
            "findings": findings, "notes": notes, "pairs": pairs, "worst": worst, "kinds": kinds,
            "type": {"reference": _type_sizes(ref, skip[0]), "master": _type_sizes(master, skip[1])},
            "spacing": {"reference": _rhythm(ref, skip[0]), "master": _rhythm(master, skip[1])}}


def compare(ref_caps: dict[str, dict], master_caps: dict[str, dict], regions: list[Region]) -> dict:
    widths = sorted(set(ref_caps) & set(master_caps), key=int, reverse=True)
    missing = sorted(set(ref_caps) - set(master_caps), key=int, reverse=True)
    per = {w: compare_width(ref_caps[w], master_caps[w], regions, widest=w == widths[0]) for w in widths}
    scores = [r["score"] for r in per.values()]
    return {"passed": bool(per) and not missing and all(r["passed"] for r in per.values()),
            "score": round(sum(scores) / len(scores)) if scores else 0, "widths": per, "missing_widths": missing,
            "limits": {"position_pct": POSITION_LIMIT_PCT, "size_pct": SIZE_LIMIT_PCT, "abs_px": ABS_LIMIT_PX,
                       "type_ratio": TYPE_RATIO, "density_ratio": DENSITY_MIN_RATIO,
                       "spacing_ratio": SPACING_RATIO}}
