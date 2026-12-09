"""Lines and bands (UI-2.6): dividers, separators and highlight bars, however a page draws them.

Two views of the same thing, matched the same way:
- DOM segments: border sides, edge and ring box-shadows (blur <= 1), and thin painted boxes or pseudo-elements,
  each as a horizontal or vertical segment with its colour as seen.
- Pixel structures: thin lines and band edges found in the screenshots themselves (text, icons and media masked),
  for paint the DOM data never shows (gradients, canvas, unusual pseudo-elements).
Only numbers cross over from the reference.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from . import capture as cap
from . import inspector
from .browser import Session, UiError
from .similarity import _data_uri
from .tokens import delta_e

EDGE_MAX_PX = 2.5         # thicker than this is a frame or a fill, not a line
MIN_SEGMENT_PX = 24       # shorter lines belong to icons and small controls (the detail inventory's)
LINE_DELTA_E = 3.0        # a matched DOM line's colour as seen
LINE_WIDTH_PX = 0.5       # ...and its width
POS_PX = 4.0              # position on the normalised axis: within max(4 px, 3%)
POS_REL = 0.03
EXTENT_REL = 0.15         # length within 15%; centre along the line within 15% of the region
STRUCT_MIN_PX = 48        # a pixel structure counts when it runs 48 px or 40% of the region
STRUCT_MIN_SHARE = 0.40
MASK_PAD = 2              # text, icon and media boxes are masked with this margin
CROP_PAD = 3              # a region's crop includes its own outer edges
STEP_LEVELS = 6.0         # a luminance step (0-255) this large starts a structure; calibrated, see the spec
RUN_GAP_PX = 2            # unmasked pixels that may break a run (antialiasing)
LINE_ROWS = 4             # opposite edges this close are reported as one thin line
CONTRAST_RATIO = 1.6      # matched structures' contrast within this ratio; calibrated, see the spec
MASTER_STEP = 0.5         # hysteresis: steps are collected at half the step on both sides (so an antialiased edge
                          # sums over the same rows); a reference edge needs a full step at its peak, a master edge
                          # half: a reference line near the threshold is only "missing" when the master lacks it
MERGE_GAP_PX = 8          # collinear pieces of one line (split by a mask or a crossing line) are joined
MAX_STRUCTURES = 120      # per crop
MAX_CROPS = 64

SIDES = ("top", "right", "bottom", "left")


class LinesError(UiError):
    """The structure page answered with something other than structures."""


def _seen(colour: list[float], under: list[float]) -> list[float]:
    return inspector._over(colour, under)


def _sides(el: dict) -> list[tuple[int, float, list[float]]]:
    """(side, width, rgba) of each drawn border side. Captures before schema 8 only kept the widest side: all four
    are assumed then."""
    if "sd" in el:
        return [(k, s[0], s[1:]) for k, s in enumerate(el["sd"]) if s[0] > 0 and s[4] > 0]
    if el.get("bw", 0) > 0 and inspector._painted(el.get("bc", [0, 0, 0, 0])):
        return [(k, el["bw"], el["bc"]) for k in range(4)]
    return []


def _shadow_edges(el: dict) -> list[tuple[int, float, list[float], bool]]:
    """(side, width, rgba, inset) of the edges a sharp box-shadow layer draws: an offset or spread of a pixel or two
    shows as a line on that side, inside the box when inset, outside otherwise."""
    out = []
    layers = el.get("sl")
    if layers is None:   # before schema 8: the one recorded ring
        x, y, blur, spread = el.get("bs", [0, 0, 0, 0])
        layers = [[x, y, blur, spread, *el.get("bsc", [0, 0, 0, 0]), 0]] if spread > 0 and not blur else []
    for x, y, blur, spread, r, g, b, a, inset in layers:
        if blur > 1 or a <= 0:
            continue
        if inset:
            widths = (spread + y, spread - x, spread - y, spread + x)
        else:
            widths = (spread - y, spread + x, spread + y, spread - x)
        for side, width in enumerate(widths):
            if 0 < width <= EDGE_MAX_PX:
                out.append((side, width, [r, g, b, a], bool(inset)))
    return out


def _segment(o: str, pos: float, a: float, b: float, width: float, rgb, el: dict, src: str, side: int | None) -> dict:
    return {"o": o, "pos": round(pos, 2), "a": round(a, 2), "b": round(b, 2), "w": round(width, 2),
            "rgb": [round(v) for v in rgb], "el": el["i"], "src": src, "side": side}


def segments(cap_: dict, index: int, owner: dict | None = None, ident: str = "") -> list[dict]:
    """The region's DOM lines, in region coordinates (origin at the region's top-left)."""
    els = cap_["els"]
    region = els[index]
    ox, oy = region["x"], region["y"]
    members = inspector.region_elements(cap_, index, *((owner, ident) if owner else ()))
    if not any(e["i"] == index for e in members) and inspector._visible(region):
        members = [region, *members]
    out = []
    for el in members:
        x, y, w, h = el["x"] - ox, el["y"] - oy, el["w"], el["h"]
        inside = el["eb"]
        outside = els[el["p"]]["eb"] if el["p"] >= 0 else inside

        def add(side: int, width: float, rgb, src: str, outer: bool = False) -> None:
            if side in (0, 2):
                pos = (y - width / 2 if outer else y + width / 2) if side == 0 else \
                      (y + h + width / 2 if outer else y + h - width / 2)
                out.append(_segment("h", pos, x, x + w, width, rgb, el, src, side))
            else:
                pos = (x + w + width / 2 if outer else x + w - width / 2) if side == 1 else \
                      (x - width / 2 if outer else x + width / 2)
                out.append(_segment("v", pos, y, y + h, width, rgb, el, src, side))

        for side, width, colour in _sides(el):
            add(side, width, _seen(colour, inside), "border")
        for side, width, colour, inset in _shadow_edges(el):
            add(side, width, _seen(colour, inside if inset else outside), "shadow", outer=not inset)
        if not el["t"] and inspector._painted(el["bg"]) and 0 < min(w, h) <= EDGE_MAX_PX:
            if w >= h:
                out.append(_segment("h", y + h / 2, x, x + w, h, el["eb"], el, "box", None))
            else:
                out.append(_segment("v", x + w / 2, y, y + h, w, el["eb"], el, "box", None))
    return [s for s in out if s["b"] - s["a"] >= MIN_SEGMENT_PX]


# --- matching, shared by DOM segments and pixel structures -------------------------------------------------------

def _axes(o: str, size: tuple[float, float]) -> tuple[float, float]:
    """(across, along) extents of the region for a line of orientation o."""
    w, h = max(size[0], 1.0), max(size[1], 1.0)
    return (h, w) if o == "h" else (w, h)


def fits(r: dict, m: dict, r_size: tuple[float, float], m_size: tuple[float, float]) -> float | None:
    """How far apart two lines are (normalised), or None when they can't be the same line: same orientation, position
    within max(4 px, 3%), length within 15% and centre along the line within 15% of the region."""
    if r["o"] != m["o"]:
        return None
    r_across, r_along = _axes(r["o"], r_size)
    m_across, m_along = _axes(m["o"], m_size)
    off = abs(r["pos"] / r_across - m["pos"] / m_across)
    if off > max(POS_PX / r_across, POS_REL):
        return None
    r_len, m_len = (r["b"] - r["a"]) / r_along, (m["b"] - m["a"]) / m_along
    if abs(r_len - m_len) > EXTENT_REL * max(r_len, 1e-6):
        return None
    shift = abs((r["a"] + r["b"]) / 2 / r_along - (m["a"] + m["b"]) / 2 / m_along)
    if shift > EXTENT_REL:
        return None
    return off + shift


def pair(ref: list[dict], master: list[dict], r_size, m_size, accept=None, cost=None) -> list[tuple[dict, dict | None]]:
    """Greedy one-to-one pairing of reference lines with master lines, nearest first; `accept(r, m)` can veto a pair
    (sign of contrast for structures) and `cost(r, m)` is added to the distance (colour, for DOM lines a pixel
    apart)."""
    candidates = []
    for i, r in enumerate(ref):
        for j, m in enumerate(master):
            d = fits(r, m, r_size, m_size)
            if d is not None and (accept is None or accept(r, m)):
                candidates.append((d + (cost(r, m) if cost else 0.0), i, j))
    used_r, used_m, found = set(), set(), {}
    for _, i, j in sorted(candidates):
        if i not in used_r and j not in used_m:
            used_r.add(i)
            used_m.add(j)
            found[i] = master[j]
    return [(r, found.get(i)) for i, r in enumerate(ref)]


def describe(s: dict) -> str:
    if s["o"] == "h":
        where = f"horizontal {s['b'] - s['a']:.0f} px at y={s['pos']:.0f} (x {s['a']:.0f}-{s['b']:.0f})"
    else:
        where = f"vertical {s['b'] - s['a']:.0f} px at x={s['pos']:.0f} (y {s['a']:.0f}-{s['b']:.0f})"
    return where


def _hex(rgb) -> str:
    return inspector._hex(rgb)


def suggest(s: dict, master: dict, m_index: int | None) -> str:
    """Suggested CSS for a missing DOM line on the master element paired with the reference line's element."""
    colour = _hex(s["rgb"])
    if m_index is None:
        return f"draw a {s['w']:g}px {colour} line"
    sel = inspector.selector(master, m_index)
    side = SIDES[s["side"]] if s["side"] is not None else ("bottom" if s["o"] == "h" else "right")
    if s["src"] == "shadow":
        dx, dy = {"top": (0, -1), "right": (1, 0), "bottom": (0, 1), "left": (-1, 0)}[side]
        return f"{sel} {{ box-shadow: {dx * s['w']:g}px {dy * s['w']:g}px 0 0 {colour} }}"
    return f"{sel} {{ border-{side}: {s['w']:g}px solid {colour} }}"


def recolour(m: dict, master: dict, want) -> str:
    """Suggested CSS to give a matched master line the wanted colour (as seen: an opaque value), by how it is drawn."""
    sel, colour = inspector.selector(master, m["el"]), _hex(want)
    if m["src"] == "border":
        return f"{sel} {{ border-{SIDES[m['side']]}-color: {colour} }}"
    if m["src"] == "shadow":
        return f"{sel} {{ box-shadow: <same offsets> {colour} }} /* the layer drawing its {SIDES[m['side']]} edge */"
    return f"{sel} {{ background: {colour} }}"


def dom_findings(name: str, ident: str, ref: dict, r_index: int, master: dict, m_index: int,
                 owners: tuple[dict, dict], element_pairs: dict[int, int], pixel_lines: list[dict] | None = None
                 ) -> list[str]:
    """Each reference DOM line needs a master line (any drawing method) at the same place, with its colour as seen
    within ΔE 3 and width within 0.5 px. A missing line that the master's pixels show anyway (a gradient, say) is
    not a finding."""
    r_region, m_region = ref["els"][r_index], master["els"][m_index]
    r_size, m_size = (r_region["w"], r_region["h"]), (m_region["w"], m_region["h"])
    r_segs = segments(ref, r_index, owners[0], ident)
    m_segs = segments(master, m_index, owners[1], ident)
    out = []
    for r, m in pair(r_segs, m_segs, r_size, m_size, cost=lambda a, b: delta_e(tuple(a["rgb"]), tuple(b["rgb"])) / 200):
        if m is None:
            if pixel_lines is not None and any(fits(r, p, r_size, m_size) is not None for p in pixel_lines):
                continue
            out.append(f"{name}: edge missing: {describe(r)}, {r['w']:g}px {_hex(r['rgb'])} as seen "
                       f"(reference {r['src']}); suggested: {suggest(r, master, element_pairs.get(r['el']))}")
            continue
        distance = delta_e(tuple(m["rgb"]), tuple(r["rgb"]))
        if distance > LINE_DELTA_E:
            out.append(f"{name}: edge colour: {describe(r)}: have {_hex(m['rgb'])}, want {_hex(r['rgb'])} as seen "
                       f"(ΔE {distance:.1f}, limit {LINE_DELTA_E:g}); suggested: {recolour(m, master, r['rgb'])}")
        if abs(m["w"] - r["w"]) > LINE_WIDTH_PX:
            out.append(f"{name}: edge width: {describe(r)}: have {m['w']:g}px, want {r['w']:g}px "
                       f"(on {inspector.selector(master, m['el'])})")
    return out


# --- pixel structures --------------------------------------------------------------------------------------------

STRUCT_JS = r"""/* __SEKURE_STRUCTURES__ __COUNT__ */
(async (args) => {
  const imgs = {};
  for (const id of Object.keys(args.scale)) {
    const i = document.getElementById(id); await i.decode(); imgs[id] = i;
  }
  return args.crops.map(([id, x, y, w, h, masks, keep]) => {
    const step = args.step * args.low;   // steps are collected at the low threshold on both sides, so an
                                         // antialiased edge sums over the same rows; `keep` gates the edge's peak
    const img = imgs[id], s = img.naturalWidth / args.scale[id];
    const cx = Math.max(0, Math.round(x * s)), cy = Math.max(0, Math.round(y * s));
    const W = Math.max(1, Math.min(img.naturalWidth - cx, Math.round(w * s)));
    const H = Math.max(1, Math.min(img.naturalHeight - cy, Math.round(h * s)));
    const c = document.createElement('canvas'); c.width = W; c.height = H;
    const g = c.getContext('2d', {willReadFrequently: true});
    g.drawImage(img, cx, cy, W, H, 0, 0, W, H);
    const d = g.getImageData(0, 0, W, H).data;
    const L = new Float32Array(W * H), M = new Uint8Array(W * H);
    for (let k = 0; k < W * H; k++) L[k] = 0.2126 * d[4 * k] + 0.7152 * d[4 * k + 1] + 0.0722 * d[4 * k + 2];
    for (const [mx, my, mw, mh] of masks) {
      const x0 = Math.max(0, Math.floor((mx - x) * s)), y0 = Math.max(0, Math.floor((my - y) * s));
      const x1 = Math.min(W, Math.ceil((mx + mw - x) * s)), y1 = Math.min(H, Math.ceil((my + mh - y) * s));
      for (let yy = y0; yy < y1; yy++) M.fill(1, yy * W + x0, Math.max(yy * W + x0, yy * W + x1));
    }
    const out = [];
    // o = 0: horizontal (steps between rows), 1: vertical (steps between columns)
    for (const o of [0, 1]) {
      const A = o === 0 ? H : W, B = o === 0 ? W : H;            // A: across positions, B: along positions
      const at = o === 0 ? (a, b) => a * W + b : (a, b) => b * W + a;
      const need = Math.min(args.minPx * s, args.minShare * B);
      const steps = [];
      for (let a = 1; a < A; a++) {
        let run = null, gap = 0;
        const close = () => {
          if (run && run.n >= need) steps.push([a, run.s0, run.s1, run.sign, run.sum / run.n]);
          run = null; gap = 0;
        };
        for (let b = 0; b < B; b++) {
          const p = at(a, b), q = at(a - 1, b);
          if (M[p] || M[q]) continue;
          const dv = L[p] - L[q], sign = dv > 0 ? 1 : -1;
          if (Math.abs(dv) >= step) {
            if (run && run.sign === sign) { run.s1 = b; run.n++; run.sum += Math.abs(dv); gap = 0; continue; }
            close(); run = {sign, s0: b, s1: b, n: 1, sum: Math.abs(dv)}; continue;
          }
          if (run && ++gap > args.gap * s) close();
        }
        close();
      }
      // merge same-sign steps in neighbouring rows (an antialiased edge spreads over two); a thin line is two
      // opposite edges, matched one by one
      steps.sort((p, q) => p[0] - q[0] || p[1] - q[1]);
      const merged = [];
      for (const st of steps) {
        const prev = merged.find(m => m.sign === st[3] && st[0] - m.a1 === 1 && Math.min(m.b1, st[2]) - Math.max(m.b0, st[1]) > 0.5 * (st[2] - st[1]));
        if (prev) { prev.a1 = st[0]; prev.c += st[4]; prev.b0 = Math.min(prev.b0, st[1]); prev.b1 = Math.max(prev.b1, st[2]); }
        else merged.push({a0: st[0], a1: st[0], b0: st[1], b1: st[2], sign: st[3], c: st[4]});
        (prev || merged[merged.length - 1]).peak = Math.max((prev || merged[merged.length - 1]).peak || 0, st[4]);
      }
      for (const m of merged) if (m.peak >= keep) out.push([o, (m.a0 + m.a1) / 2 / s, m.b0 / s, m.b1 / s, m.sign, Math.min(m.c, 255), (m.a1 - m.a0 + 1) / s]);
    }
    return out.slice(0, args.max);
  });
})(__ARGS__)"""


def sanitize(raw: object, count: int) -> list[list[dict]]:
    """[[{"o", "pos", "a", "b", "sign", "contrast", "w"}, ...] per crop]: edges (luminance steps) with w the rows
    the step spreads over."""
    if not isinstance(raw, list) or len(raw) != count:
        raise LinesError("structure reply has the wrong shape")
    out = []
    for crop in raw:
        if not isinstance(crop, list) or len(crop) > MAX_STRUCTURES:
            raise LinesError("structure reply has the wrong shape")
        found = []
        for item in crop:
            if not isinstance(item, list) or len(item) != 7 or any(
                    isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in item):
                raise LinesError("a structure is not seven numbers")
            o, pos, a, b, sign, contrast, width = item
            if o not in (0, 1) or sign not in (-1, 1) or not 0 <= contrast <= 255 or width <= 0 or b < a:
                raise LinesError("structure value out of range")
            found.append({"o": "h" if o == 0 else "v", "pos": round(pos, 2), "a": round(a, 2), "b": round(b, 2),
                          "sign": int(sign), "contrast": round(contrast, 1), "w": round(width, 2)})
        out.append(found)
    return out


def masks(cap_: dict, index: int, nested: list[int]) -> list[list[float]]:
    """Boxes to ignore in a region's crop, in root coordinates: each text's own glyph box (the element box on older
    captures), icons and media (padded 2 px), and nested regions (checked on their own; padded 3 px)."""
    els = cap_["els"]
    region = els[index]
    out = []
    for k in range(index, len(els)):
        el = els[k]
        if k > index and el["d"] <= region["d"]:
            break
        if not inspector._visible(el) or el.get("ps"):
            continue
        box = None
        if el["t"]:
            tb = el.get("tb")
            box = tb if tb and tb[2] > 0 else [el["x"], el["y"], el["w"], el["h"]]
        elif el["k"] in (3, 4):   # icons and media differ by design; gradients and fills stay visible
            box = [el["x"], el["y"], el["w"], el["h"]]
        if box:
            out.append([box[0] - MASK_PAD, box[1] - MASK_PAD, box[2] + 2 * MASK_PAD, box[3] + 2 * MASK_PAD])
    for k in nested:
        el = els[k]
        out.append([el["x"] - CROP_PAD, el["y"] - CROP_PAD, el["w"] + 2 * CROP_PAD, el["h"] + 2 * CROP_PAD])
    return out


def read(session: Session, out_dir: Path, crops: list[tuple[str, tuple, list]], images: dict[str, tuple[Path, float]],
         step: float = STEP_LEVELS) -> list[list[dict]]:
    crops = crops[:MAX_CROPS]
    page = out_dir / "structures.html"
    page.write_text("<!doctype html><html><body>" + "".join(
        f'<img id="{name}" alt="" src="{_data_uri(path)}">' for name, (path, _) in images.items()) + "</body></html>",
        encoding="utf-8")
    session.open(page.resolve().as_uri())
    args = {"crops": [[name, *box, m, step * (MASTER_STEP if name == "master" else 1)] for name, box, m in crops],
            "scale": {k: v[1] for k, v in images.items()}, "step": step, "low": MASTER_STEP, "gap": RUN_GAP_PX,
            "minPx": STRUCT_MIN_PX, "minShare": STRUCT_MIN_SHARE, "max": MAX_STRUCTURES}
    script = STRUCT_JS.replace("__COUNT__", str(len(crops))).replace("__ARGS__", json.dumps(args))
    return sanitize(session.eval(script, timeout=180), len(crops))


def merge(found: list[dict]) -> list[dict]:
    """Join collinear pieces of the same line or edge: same orientation, sign and kind, position within 1.5 px,
    gap up to 8 px. Contrast and position are length-weighted."""
    out: list[dict] = []
    for s in sorted(found, key=lambda s: (s["o"], s["sign"], s["pos"], s["a"])):
        for m in out:
            if m["o"] == s["o"] and m["sign"] == s["sign"] \
                    and abs(m["pos"] - s["pos"]) <= 1.5 and s["a"] - m["b"] <= MERGE_GAP_PX and m["a"] - s["b"] <= MERGE_GAP_PX:
                la, lb = m["b"] - m["a"] or 1, s["b"] - s["a"] or 1
                m.update(pos=round((m["pos"] * la + s["pos"] * lb) / (la + lb), 2),
                         contrast=round((m["contrast"] * la + s["contrast"] * lb) / (la + lb), 1),
                         a=min(m["a"], s["a"]), b=max(m["b"], s["b"]), w=max(m["w"], s["w"]))
                break
        else:
            out.append(dict(s))
    return out


def _contrast_ok(r: dict, m: dict, ratio: float = CONTRAST_RATIO) -> bool:
    if r["sign"] != m["sign"]:
        return False
    lo, hi = sorted((r["contrast"], m["contrast"]))
    return hi <= ratio * max(lo, 1e-6)


def _lines_of(edges: list[dict]) -> list[tuple[dict, dict | None]]:
    """Group edges for reporting: an edge and an opposite one up to 4 px further, overlapping by 60%, are one thin
    line (first edge, second edge); any other edge stands alone (edge, None)."""
    out, used = [], set()
    ordered = sorted(edges, key=lambda e: (e["o"], e["pos"], e["a"]))
    for i, e in enumerate(ordered):
        if i in used:
            continue
        for j in range(i + 1, len(ordered)):
            f = ordered[j]
            if j in used or f["o"] != e["o"] or f["sign"] == e["sign"] or not 0 < f["pos"] - e["pos"] <= LINE_ROWS:
                continue
            if min(e["b"], f["b"]) - max(e["a"], f["a"]) > 0.6 * min(e["b"] - e["a"], f["b"] - f["a"]):
                used.update((i, j))
                out.append((e, f))
                break
        else:
            used.add(i)
            out.append((e, None))
    return out


def structure_findings(name: str, r_lines: list[dict], m_lines: list[dict], r_size, m_size,
                       ratio: float = CONTRAST_RATIO) -> list[str]:
    """Each reference edge needs a master edge at the same place with the same sign and a contrast within the
    ratio. Two missing opposite edges a few pixels apart are reported as one missing line."""
    missing, weak = [], []
    for r, m in pair(r_lines, m_lines, r_size, m_size, lambda a, b: a["sign"] == b["sign"]):
        if m is None:
            missing.append(r)
        elif not _contrast_ok(r, m, ratio):
            weak.append((r, m))
    out = []
    for e, f in _lines_of(missing):
        if f is not None:
            tone = "lighter" if e["sign"] > 0 else "darker"
            line = dict(e, pos=round((e["pos"] + f["pos"]) / 2, 2), a=min(e["a"], f["a"]), b=max(e["b"], f["b"]))
            out.append(f"{name}: structure missing: {f['pos'] - e['pos']:g}px {tone} line, {describe(line)}, "
                       f"{(e['contrast'] + f['contrast']) / 2:.0f} levels (have none)")
        else:
            out.append(f"{name}: structure missing: edge, {describe(e)}, "
                       f"{'lighter' if e['sign'] > 0 else 'darker'} below/right by {e['contrast']:.0f} levels (have none)")
    for r, m in weak:
        out.append(f"{name}: structure contrast: edge, {describe(r)}: have {m['contrast']:.0f} levels, want "
                   f"{r['contrast']:.0f} (ratio limit {ratio:g})")
    return out


def region_crops(cap_: dict, regions_at: dict[str, int], owner: dict[int, str]) -> dict[str, tuple[tuple, list]]:
    """Crop box (padded 3 px, clipped to the root) and masks of each region."""
    els = cap_["els"]
    root = els[0]
    out = {}
    for ident, index in regions_at.items():
        el = els[index]
        if not inspector._visible(el):
            continue
        nested = [k for i2, k in regions_at.items() if i2 != ident and k > index and els[k]["d"] > el["d"]
                  and owner.get(els[k]["p"]) == ident]
        x0, y0 = max(root["x"], el["x"] - CROP_PAD), max(root["y"], el["y"] - CROP_PAD)
        x1 = min(root["x"] + root["w"], el["x"] + el["w"] + CROP_PAD)
        y1 = min(root["y"] + root["h"], el["y"] + el["h"] + CROP_PAD)
        if x1 - x0 < 8 or y1 - y0 < 8:
            continue
        out[ident] = ((x0 - root["x"], y0 - root["y"], x1 - x0, y1 - y0),
                      [[m[0] - root["x"], m[1] - root["y"], m[2], m[3]] for m in masks(cap_, index, nested)])
        # (root is the root element, at 0, 0: element boxes are already in screenshot coordinates)
    return out


def shared_masks(r_masks: list, m_masks: list, r_origin, m_origin) -> tuple[list, list]:
    """Mask each side where either side is masked (text, media, nested regions), mapped through the region origins:
    a line half hidden by an image on one side only would otherwise differ in extent."""
    (rx, ry), (mx, my) = r_origin, m_origin
    return (r_masks + [[x - mx + rx, y - my + ry, w, h] for x, y, w, h in m_masks],
            m_masks + [[x - rx + mx, y - ry + my, w, h] for x, y, w, h in r_masks])


def _shift(lines: list[dict], dx: float, dy: float) -> list[dict]:
    """Crop coordinates to region coordinates."""
    return [{**s, "pos": round(s["pos"] + (dy if s["o"] == "h" else dx), 2),
             "a": round(s["a"] + (dx if s["o"] == "h" else dy), 2), "b": round(s["b"] + (dx if s["o"] == "h" else dy), 2)}
            for s in lines]


def check_width(session: Session, out_dir: Path, ref_shot: Path, master_shot: Path, ref: dict, master: dict,
                regions: list, pixels: bool = True, step: float = STEP_LEVELS, ratio: float = CONTRAST_RATIO,
                structures: bool = True) -> tuple[list[str], dict[str, int], dict]:
    """DOM edge findings for every paired region, and with `pixels` the pixel structures: they excuse a DOM line the
    master draws some other way, and with `structures` their own findings are reported (the widest width)."""
    from . import precision

    in_ref = {r.id: cap.position(ref, r.index) for r in regions
              if not r.decorative and cap.position(ref, r.index) < len(ref["els"])}
    in_master = {r.id: master["refs"][r.id] for r in regions if not r.decorative and r.id in (master.get("refs") or {})}
    both = [i for i in in_ref if i in in_master]
    owners = (precision.owners(ref, in_ref), precision.owners(master, in_master))
    lines: dict[str, tuple[list, list]] = {}
    if both and pixels:
        r_crops = region_crops(ref, {i: in_ref[i] for i in both}, owners[0])
        m_crops = region_crops(master, {i: in_master[i] for i in both}, owners[1])
        ids = [i for i in both if i in r_crops and i in m_crops]
        shared = {i: shared_masks(r_crops[i][1], m_crops[i][1],
                                  (ref["els"][in_ref[i]]["x"], ref["els"][in_ref[i]]["y"]),
                                  (master["els"][in_master[i]]["x"], master["els"][in_master[i]]["y"])) for i in ids}
        jobs = [("ref", r_crops[i][0], shared[i][0]) for i in ids] + [("master", m_crops[i][0], shared[i][1]) for i in ids]
        images = {"ref": (ref_shot, ref["root"]["w"]), "master": (master_shot, master["root"]["w"])}
        found = read(session, out_dir, jobs, images, step) if ids and len(jobs) <= MAX_CROPS else []
        for k, ident in enumerate(ids if found else []):
            r_el, m_el = ref["els"][in_ref[ident]], master["els"][in_master[ident]]
            (rx, ry, _, _), (mx, my, _, _) = r_crops[ident][0], m_crops[ident][0]
            # crops are in root coordinates (the root element sits at 0, 0); lines go to region coordinates
            lines[ident] = (merge(_shift(found[k], rx - r_el["x"], ry - r_el["y"])),
                            merge(_shift(found[len(ids) + k], mx - m_el["x"], my - m_el["y"])))
    findings: list[str] = []
    kinds: dict[str, int] = {}
    record: dict[str, dict] = {}
    for region in regions:
        ident = region.id
        if ident not in both:
            continue
        r_el, m_el = ref["els"][in_ref[ident]], master["els"][in_master[ident]]
        r_size, m_size = (r_el["w"], r_el["h"]), (m_el["w"], m_el["h"])
        name = f"{ident} ({region.label})"
        element_pairs = {p[0]["i"]: p[1]["i"] for p in _element_pairs(ref, in_ref[ident], master, in_master[ident],
                                                                       owners, ident)}
        r_lines, m_lines = lines.get(ident, (None, None))
        edge = dom_findings(name, ident, ref, in_ref[ident], master, in_master[ident], owners, element_pairs, m_lines)
        findings += edge
        if edge:
            kinds["edge"] = kinds.get("edge", 0) + len(edge)
        if r_lines is not None:
            record[ident] = {"reference": r_lines, "master": m_lines}
        if structures and r_lines is not None:
            structure = structure_findings(name, r_lines, m_lines, r_size, m_size, ratio)
            # a structure the DOM check already reported as a missing edge is reported once
            structure = [f for f in structure if not _reported(f, edge)]
            findings += structure
            if structure:
                kinds["structure"] = kinds.get("structure", 0) + len(structure)
    return findings, kinds, record


def _reported(structure: str, edges: list[str]) -> bool:
    """True when a DOM 'edge missing' finding names the same line (same orientation and position within 2 px)."""
    import re

    probe = re.search(r"(horizontal|vertical) (\d+) px at [xy]=(-?\d+)", structure)
    if not probe:
        return False
    for e in edges:
        if "edge missing" not in e:
            continue
        found = re.search(r"(horizontal|vertical) (\d+) px at [xy]=(-?\d+)", e)
        if found and found.group(1) == probe.group(1) and abs(int(found.group(3)) - int(probe.group(3))) <= 2:
            return True
    return False


def _element_pairs(ref: dict, r_index: int, master: dict, m_index: int, owners, ident: str) -> list[tuple]:
    """(reference element, master element) pairs of the region, boxes and texts, from the inspector."""
    out = inspector.region_diffs(ident, ref, r_index, master, m_index, owners=owners)
    by_box = {}
    for p in out["pairs"]:
        if p["ref"] and p["master"]:
            by_box[(p["ref"]["i"], p["master"]["i"])] = 1
    return [({"i": a}, {"i": b}) for a, b in by_box]
