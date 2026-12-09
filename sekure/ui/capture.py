"""Clean-room capture of a page section: numbers and font-family names only, stored under sekure_home().

The capture script runs inside an untrusted page, which can patch any browser API. So nothing it returns is trusted:
every reply is rebuilt here from a strict numeric schema, and font names are cut down to a tight charset.
"""
from __future__ import annotations

import json
import math
import re
import secrets
import time
from pathlib import Path
from typing import Callable

from .. import paths
from .browser import Session
from .fonts import MEASURE_JS, METRIC_SAMPLE

WIDTHS = (1440, 768, 390)
VIEWPORT_HEIGHTS = {1440: 900, 768: 1024, 390: 844}
DEFAULT_HEIGHT = 900
SAMPLES = 3
SAMPLE_DELAY_MS = 300
MAX_ELEMENTS = 2000
MAX_PSEUDO = 200        # painted ::before/::after kept per capture, as elements of their own
MAX_LAYERS = 3          # box-shadow layers kept per element, edges and rings first
STABLE_PX = 1.0
CAPTURE_TIMEOUT = 60.0
MAX_FONTS = 32
MAX_FONT_STACK = 4
MAX_ROOTS = 80
LABEL_MIN_AREA = 0.004
LABEL_MAX_DEPTH = 8
MAX_LABELS = 90
LABEL_PX = 11
ROOT_LABEL_PX = 22
TILE_HEIGHT = 2000        # roots map tiles: 1440x2000, so labels survive downscaling to ~1000 px
MAX_TILES = 12
SCHEMA_VERSION = 8
# Capture code: bumped when a fix changes what is measured, so `ui check` can warn about older references.
CAPTURE_CODE = 6
CAPTURE_FIXES = {2: "border width from any side (f73be5f)",
                 3: "box-shadow rings captured with offsets, blur and spread (schema 5)",
                 4: "font smoothing captured (schema 6)",
                 5: "text size as rendered under transforms and zoom (schema 7)",
                 6: "border sides, shadow layers, pseudo-element paint and text boxes (schema 8)"}
MAX_STYLES = 48         # distinct (family, weight, style) text styles measured per capture
LIMIT = 1e6
RADIUS_CLAMP = 9999.0     # Chrome reports "infinite" pill radii as 33554400px
MAX_SCALE = 20.0          # rendered over laid-out width: transforms and CSS zoom

RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")
FONT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 \-]{0,31}")
REF_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
FONT_WORDS = 3

INT_KEYS = ("i", "p", "d", "v", "bi", "sh", "ds", "po", "cl", "t", "rp", "ff", "k", "s", "sm", "ps", "ap")
KIND_CONTROL, KIND_LIST, KIND_SVG, KIND_MEDIA = 1, 2, 3, 4   # element kind codes ("k"), from tag names and roles
NUM_KEYS = ("x", "y", "w", "h", "fs", "fw", "lh", "ls", "op", "sc")
LIST_KEYS = {"c": 4, "bg": 4, "eb": 3, "pd": 4, "mg": 4, "gp": 2, "bc": 4, "bs": 4, "bsc": 4, "tb": 4}
ELEMENT_KEYS = frozenset(INT_KEYS + NUM_KEYS + ("r", "bw", "sd", "sl") + tuple(LIST_KEYS))
COLOR_KEYS = ("c", "bg", "eb", "bc", "bsc")
STYLE_KEYS = ("ff", "fw", "it", "wf", "adv", "ink", "stem")

CAPTURE_JS = r"""/* __SEKURE_CAPTURE__ */
(async (args) => {
  __MEASURE__
  if (args.delay) await new Promise(r => setTimeout(r, args.delay));
  const root = args.selector ? document.querySelector(args.selector) : document.body;
  if (!root) return {missing: 1};
  const cv = document.createElement('canvas'); cv.width = 1; cv.height = 1;
  const cx = cv.getContext('2d', {willReadFrequently: true});
  const cache = new Map();
  const rgba = (s) => {
    if (cache.has(s)) return cache.get(s);
    cx.clearRect(0, 0, 1, 1); cx.fillStyle = '#000'; cx.fillStyle = s; cx.fillRect(0, 0, 1, 1);
    const d = cx.getImageData(0, 0, 1, 1).data;
    const out = [d[0], d[1], d[2], Math.round(d[3] / 255 * 1000) / 1000];
    cache.set(s, out); return out;
  };
  const r2 = (v) => Math.round(v * 100) / 100;
  const num = (s) => { const v = parseFloat(s); return Number.isFinite(v) ? r2(v) : 0; };
  const DISPLAY = {none: 0, block: 1, inline: 2, 'inline-block': 3, flex: 4, 'inline-flex': 5, grid: 6, 'inline-grid': 7};
  const POSITION = {static: 0, relative: 1, absolute: 2, fixed: 3, sticky: 4};
  const SMOOTHING = {antialiased: 1, none: 2};   // auto and subpixel-antialiased are 0
  const REPLACED = new Set(['IMG', 'SVG', 'svg', 'VIDEO', 'CANVAS', 'PICTURE', 'IFRAME']);
  const CONTROL_TAGS = new Set(['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON']);
  const CONTROL_ROLES = new Set(['button', 'switch', 'checkbox', 'radio', 'combobox', 'slider', 'tab', 'textbox']);
  const LIST_TAGS = new Set(['UL', 'OL', 'DL', 'TABLE', 'TBODY']);
  const LIST_ROLES = new Set(['list', 'listbox', 'table', 'grid', 'menu', 'tablist']);
  const MEDIA = new Set(['IMG', 'VIDEO', 'CANVAS', 'PICTURE', 'IFRAME']);
  const kindOf = (el) => {
    const role = el.getAttribute('role') || '';
    if (CONTROL_TAGS.has(el.tagName) || CONTROL_ROLES.has(role)) return 1;
    if (LIST_TAGS.has(el.tagName) || LIST_ROLES.has(role)) return 2;
    if (el.tagName === 'svg' || el.tagName === 'SVG') return 3;
    if (MEDIA.has(el.tagName)) return 4;
    return 0;
  };
  // border sides [width, r, g, b, a] (top, right, bottom, left) and box-shadow layers [x, y, blur, spread, r, g, b,
  // a, inset], edges and rings (blur <= 1) first; geometry as rendered (times the render scale)
  const paint = (cs, sc) => {
    const sd = [['Top'], ['Right'], ['Bottom'], ['Left']].map(([s]) => {
      const st = cs[`border${s}Style`], w = num(cs[`border${s}Width`]);
      return st === 'none' || st === 'hidden' || w <= 0 ? [0, 0, 0, 0, 0] : [r2(w * sc), ...rgba(cs[`border${s}Color`])];
    });
    const edges = [], soft = [];
    if (cs.boxShadow && cs.boxShadow !== 'none') {
      for (const layer of cs.boxShadow.split(/,(?![^(]*\))/)) {
        const cm = layer.match(/[a-z-]+\([^)]*\)|#[0-9a-f]+/i);
        const col = cm ? rgba(cm[0]) : [0, 0, 0, 0];
        const rest = cm ? layer.replace(cm[0], ' ') : layer;
        const ns = rest.match(/-?[\d.]+px|\b0\b/g) || [];
        const g = [0, 1, 2, 3].map(k => k < ns.length ? num(ns[k]) : 0);
        if (col[3] <= 0 || (!g[0] && !g[1] && !g[2] && !g[3])) continue;
        (g[2] <= 1 ? edges : soft).push([...g.map(n => r2(n * sc)), ...col, /\binset\b/.test(rest) ? 1 : 0]);
      }
    }
    return {sd, sl: edges.concat(soft).slice(0, args.maxLayers)};
  };
  const painted = (cs, pt) => rgba(cs.backgroundColor)[3] > 0 || cs.backgroundImage !== 'none'
    || pt.sd.some(s => s[0] > 0 && s[4] > 0) || pt.sl.length > 0;
  // a ::before/::after box: absolute and fixed ones from their insets against the containing block; any other
  // sits in the parent's content box (approximate: flagged)
  const pseudoBox = (el, b, cs, pcs, sc) => {
    const box = (s) => ['Left', 'Right', 'Top', 'Bottom'].map(k => num(s[`border${k}Width`]) + num(s[`padding${k}`]));
    const pb = box(pcs), extra = pcs.boxSizing === 'border-box' ? [0, 0] : [pb[0] + pb[1], pb[2] + pb[3]];
    const pw = num(pcs.width), ph = num(pcs.height);
    if (pcs.position === 'absolute' || pcs.position === 'fixed') {
      const left = parseFloat(pcs.left), top = parseFloat(pcs.top);
      if (Number.isFinite(left) && Number.isFinite(top)) {
        let hx = 0, hy = 0;
        if (pcs.position === 'absolute') {
          const own = cs.position !== 'static' || cs.transform !== 'none';
          const host = own ? el : (el.offsetParent || root), hb = own ? b : host.getBoundingClientRect();
          const hcs = own ? cs : getComputedStyle(host);
          hx = hb.left + num(hcs.borderLeftWidth) * sc; hy = hb.top + num(hcs.borderTopWidth) * sc;
        }
        return [hx + left * sc, hy + top * sc, (pw + extra[0]) * sc, (ph + extra[1]) * sc, 0];
      }
    }
    const own = box(cs);
    const cw = b.width - (own[0] + own[1]) * sc, ch = b.height - (own[2] + own[3]) * sc;
    return [b.left + own[0] * sc, b.top + own[2] * sc, pw > 0 ? (pw + extra[0]) * sc : cw,
            ph > 0 ? (ph + extra[1]) * sc : ch, 1];
  };
  // the tight box of an element's own text nodes, from DOM ranges (empty when it holds none)
  const range = document.createRange();
  const textBox = (el) => {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const n of el.childNodes) {
      if (n.nodeType !== 3 || !/\S/.test(n.data)) continue;
      range.selectNodeContents(n);
      for (const q of range.getClientRects()) {
        if (q.width <= 0 || q.height <= 0) continue;
        x0 = Math.min(x0, q.left); y0 = Math.min(y0, q.top); x1 = Math.max(x1, q.right); y1 = Math.max(y1, q.bottom);
      }
    }
    return x1 > x0 ? [r2(x0 - rr.left), r2(y0 - rr.top), r2(x1 - x0), r2(y1 - y0)] : [0, 0, 0, 0];
  };
  const blend = (top, under) => [0, 1, 2].map(k => Math.round(top[k] * top[3] + under[k] * (1 - top[3])));
  const chain = [];
  for (let a = root.parentElement; a; a = a.parentElement) chain.push(a);
  let rootUnder = [255, 255, 255], rootImg = 0;
  for (let k = chain.length - 1; k >= 0; k--) {
    const cs = getComputedStyle(chain[k]);
    rootUnder = blend(rgba(cs.backgroundColor), rootUnder);
    if (cs.backgroundImage !== 'none') rootImg = 1;
  }
  const rr = root.getBoundingClientRect();
  const all = root.getElementsByTagName('*');
  const nodes = [root];
  for (let k = 0; k < all.length && nodes.length <= args.cap; k++) nodes.push(all[k]);
  const index = new Map(), under = [], img = [], els = [], fonts = [], fontIdx = new Map(), refs = {};
  const styles = [], styleIdx = new Map();
  let pseudos = 0;
  for (let n = 0; n < nodes.length; n++) {
    const el = nodes[n], i = els.length;   // output index: painted pseudo-elements take slots of their own
    index.set(el, i);
    const p = n === 0 ? -1 : (index.has(el.parentElement) ? index.get(el.parentElement) : -1);
    const cs = getComputedStyle(el);
    const b = el.getBoundingClientRect();
    // rendered over laid-out width: a transform or CSS zoom draws text at a size its computed style doesn't show
    const lw = el.offsetWidth;
    // offsetWidth is whole pixels: within 1 px of the parent's scale the gap is rounding, so that scale stands
    const inherited = p >= 0 ? els[p].sc : 1;
    let sc = lw > 0 && Math.abs(b.width - inherited * lw) > 1 ? b.width / lw : inherited;
    sc = Math.abs(sc - 1) <= 0.02 ? 1 : Math.min(Math.max(r2(sc), 0.01), 20);
    const bg = rgba(cs.backgroundColor);
    under[i] = blend(bg, p >= 0 ? under[p] : rootUnder);
    img[i] = (p >= 0 ? img[p] : rootImg) || (cs.backgroundImage !== 'none' ? 1 : 0);
    const v = cs.display !== 'none' && cs.visibility === 'visible' && b.width > 0 && b.height > 0 && num(cs.opacity) > 0 ? 1 : 0;
    let t = 0;
    for (const n of el.childNodes) { if (n.nodeType === 3 && /\S/.test(n.data)) { t = 1; break; } }
    let ff = -1;
    const fam = String(cs.fontFamily).slice(0, 200);
    if (fontIdx.has(fam)) ff = fontIdx.get(fam);
    else if (fonts.length < args.maxFonts) { ff = fonts.length; fontIdx.set(fam, ff); fonts.push(fam); }
    let s = -1;
    if (t && v && ff >= 0) {
      const italic = cs.fontStyle === 'normal' ? 0 : 1, key = `${italic}|${cs.fontWeight}|${ff}`;
      if (styleIdx.has(key)) s = styleIdx.get(key);
      else if (styles.length < args.maxStyles) {
        s = styles.length; styleIdx.set(key, s); styles.push([ff, num(cs.fontWeight), italic, fam]);
      }
    }
    const sides = [[cs.borderTopWidth, cs.borderTopColor, cs.borderTopStyle], [cs.borderRightWidth, cs.borderRightColor, cs.borderRightStyle],
                   [cs.borderBottomWidth, cs.borderBottomColor, cs.borderBottomStyle], [cs.borderLeftWidth, cs.borderLeftColor, cs.borderLeftStyle]];
    let bw = 0, bc = [0, 0, 0, 0];
    const pt = paint(cs, sc);
    for (const [sw, sc, st] of sides) {
      const wv = num(sw);
      if (wv > bw && st !== 'none' && st !== 'hidden') { bw = wv; bc = rgba(sc); }
    }
    // box-shadow: x, y, blur, spread and colour of the first visible ring (zero offsets and blur), else of the
    // first visible layer; Tailwind draws outlines this way
    let bs = [0, 0, 0, 0], bsc = [0, 0, 0, 0];
    if (cs.boxShadow && cs.boxShadow !== 'none') {
      let first = null, ring = null;
      for (const layer of cs.boxShadow.split(/,(?![^(]*\))/)) {
        const cm = layer.match(/[a-z-]+\([^)]*\)|#[0-9a-f]+/i);
        const col = cm ? rgba(cm[0]) : [0, 0, 0, 0];
        const ns = (cm ? layer.replace(cm[0], ' ') : layer).match(/-?[\d.]+px|\b0\b/g) || [];
        const v = [0, 1, 2, 3].map(k => k < ns.length ? num(ns[k]) : 0);
        if (col[3] <= 0 || (!v[0] && !v[1] && !v[2] && !v[3])) continue;
        if (!first) first = [v, col];
        if (!ring && !v[0] && !v[1] && !v[2] && v[3] > 0) ring = [v, col];
      }
      const pick = ring || first;
      if (pick) { bs = pick[0]; bsc = pick[1]; }
    }
    const ds = Object.hasOwn(DISPLAY, cs.display) ? DISPLAY[cs.display] : 8;
    let cl = 0;
    if (v && ds >= 4 && ds <= 7) {
      let top = Infinity; const tops = [];
      for (const ch of el.children) {
        const ccs = getComputedStyle(ch);
        if (ccs.display === 'none' || ccs.position === 'absolute' || ccs.position === 'fixed') continue;
        const cb = ch.getBoundingClientRect();
        if (cb.width > 0 && cb.height > 0) { tops.push(cb.top); if (cb.top < top) top = cb.top; }
      }
      for (const tp of tops) if (Math.abs(tp - top) <= 2) cl++;
    }
    els.push({i, p, d: p >= 0 ? els[p].d + 1 : 0, v,
      x: r2(b.left - rr.left), y: r2(b.top - rr.top), w: r2(b.width), h: r2(b.height),
      c: rgba(cs.color), bg, eb: under[i], bi: img[i],
      fs: r2(num(cs.fontSize) * sc), fw: num(cs.fontWeight), lh: cs.lineHeight === 'normal' ? 0 : r2(num(cs.lineHeight) * sc),
      ls: cs.letterSpacing === 'normal' ? 0 : r2(num(cs.letterSpacing) * sc),
      pd: [num(cs.paddingTop), num(cs.paddingRight), num(cs.paddingBottom), num(cs.paddingLeft)],
      mg: [num(cs.marginTop), num(cs.marginRight), num(cs.marginBottom), num(cs.marginLeft)],
      gp: [cs.rowGap === 'normal' ? 0 : num(cs.rowGap), cs.columnGap === 'normal' ? 0 : num(cs.columnGap)],
      r: num(cs.borderTopLeftRadius), sh: cs.boxShadow !== 'none' ? 1 : 0, ds,
      po: Object.hasOwn(POSITION, cs.position) ? POSITION[cs.position] : 0, cl, t,
      rp: REPLACED.has(el.tagName) ? 1 : 0, op: num(cs.opacity), ff, k: kindOf(el), s, bw, bc, bs, bsc,
      sm: SMOOTHING[cs.webkitFontSmoothing] || 0, sc, ps: 0, ap: 0, sd: pt.sd, sl: pt.sl, tb: t ? textBox(el) : [0, 0, 0, 0]});
    if (args.withRefs && el.hasAttribute('data-ref')) refs[el.getAttribute('data-ref')] = i;
    // painted ::before/::after: synthetic children (their content text is never read)
    for (const [which, code] of [['::before', 1], ['::after', 2]]) {
      if (pseudos >= args.maxPseudo || !v) break;
      const pcs = getComputedStyle(el, which);
      if (pcs.content === 'none' || pcs.content === 'normal' || pcs.display === 'none') continue;
      const ppt = paint(pcs, sc);
      if (!painted(pcs, ppt)) continue;
      const [qx, qy, qw, qh, ap] = pseudoBox(el, b, cs, pcs, sc);
      if (!(qw > 0 && qh > 0) || pcs.visibility !== 'visible' || num(pcs.opacity) <= 0) continue;
      const k = els.length, pbg = rgba(pcs.backgroundColor);
      under[k] = blend(pbg, under[i]);
      img[k] = img[i] || (pcs.backgroundImage !== 'none' ? 1 : 0);
      let pbw = 0, pbc = [0, 0, 0, 0];
      for (const s of ppt.sd) if (s[0] > pbw) { pbw = s[0]; pbc = s.slice(1); }
      const ring = ppt.sl.find(l => !l[0] && !l[1] && !l[2] && l[3] > 0) || ppt.sl[0];
      els.push({i: k, p: i, d: els[i].d + 1, v: 1, x: r2(qx - rr.left), y: r2(qy - rr.top), w: r2(qw), h: r2(qh),
        c: rgba(pcs.color), bg: pbg, eb: under[k], bi: img[k], fs: els[i].fs, fw: els[i].fw, lh: 0, ls: 0,
        pd: [0, 0, 0, 0], mg: [0, 0, 0, 0], gp: [0, 0], r: num(pcs.borderTopLeftRadius), sh: ppt.sl.length ? 1 : 0,
        ds: Object.hasOwn(DISPLAY, pcs.display) ? DISPLAY[pcs.display] : 8,
        po: Object.hasOwn(POSITION, pcs.position) ? POSITION[pcs.position] : 0, cl: 0, t: 0, rp: 0,
        op: num(pcs.opacity), ff, k: 0, s: -1, bw: pbw, bc: pbc, bs: ring ? ring.slice(0, 4) : [0, 0, 0, 0],
        bsc: ring ? ring.slice(4, 8) : [0, 0, 0, 0], sm: els[i].sm, sc, ps: code, ap, sd: ppt.sd, sl: ppt.sl,
        tb: [0, 0, 0, 0]});
      pseudos++;
    }
  }
  const SAMPLE = args.metricSample;
  const r3 = (v) => Number.isFinite(v) ? Math.round(v * 1000) / 1000 : 0;
  const fm = fonts.map(f => {
    cx.font = '10px sans-serif';
    cx.font = `400 100px ${f}`;
    return [r3(cx.measureText(SAMPLE).width / 100), r3(cx.measureText('x').actualBoundingBoxAscent / 100),
            r3(cx.measureText('H').actualBoundingBoxAscent / 100)];
  });
  const ts = [];
  for (const [f, w, it, fam] of styles) ts.push([f, w, it, ...await sekureMeasure(fam, w, it, SAMPLE)]);
  const de = document.documentElement;
  const out = {v: 8, fm, ts, vp: {w: innerWidth, h: innerHeight, sw: de.scrollWidth, cw: de.clientWidth},
    root: {x: r2(rr.left + scrollX), y: r2(rr.top + scrollY), w: r2(rr.width), h: r2(rr.height)},
    total: all.length + 1, fonts, els};
  if (args.withRefs) out.refs = refs;
  return out;
})(__ARGS__)"""

ROOTS_JS = r"""/* __SEKURE_ROOTS__ */
(() => {
  const out = [], vw = innerWidth;
  const near = (a, b) => Math.abs(a.top - b.top) <= 2 && Math.abs(a.height - b.height) <= 2 && Math.abs(a.width - b.width) <= 2;
  const walk = (el, path, parent, depth) => {
    if (depth > 6) return;
    let k = 0;
    for (const ch of el.children) {
      k++;
      if (out.length >= __MAX__) return;
      const cs = getComputedStyle(ch), b = ch.getBoundingClientRect();
      if (cs.display === 'none' || b.width <= 0 || b.height <= 0) continue;
      const p = path.concat([k]);
      const keep = b.width >= vw * 0.6 && b.height >= 120 && b.height <= 6000 && !(parent && near(b, parent));
      if (keep) out.push({path: p, x: Math.round(b.left + scrollX), y: Math.round(b.top + scrollY), w: Math.round(b.width), h: Math.round(b.height)});
      walk(ch, p, b, depth + 1);
    }
  };
  walk(document.body, [], null, 1);
  return {v: 1, roots: out, ph: Math.round(document.documentElement.scrollHeight)};
})()"""

CAPTURE_JS = CAPTURE_JS.replace("__MEASURE__", MEASURE_JS)

MAP_ON_JS = r"""((boxes) => {
  const layer = document.createElement('div');
  layer.id = '__sekure_ui_map';
  layer.style.cssText = 'position:absolute;left:0;top:0;width:0;height:0;z-index:2147483647;pointer-events:none';
  for (const [label, x, y, w, h, hue, size] of boxes) {
    const box = document.createElement('div');
    box.style.cssText = `position:absolute;left:${x}px;top:${y}px;width:${w}px;height:${h}px;outline:2px solid hsl(${hue} 90% 45%);outline-offset:-2px`;
    const tag = document.createElement('span');
    tag.textContent = label;
    tag.style.cssText = `position:absolute;left:0;top:0;font:700 ${size}px/1.3 monospace;color:#fff;background:hsl(${hue} 90% 30%);padding:0 3px`;
    box.appendChild(tag);
    layer.appendChild(box);
  }
  document.documentElement.appendChild(layer);
  return true;
})(__BOXES__)"""

MAP_OFF_JS = "(() => { const m = document.getElementById('__sekure_ui_map'); if (m) m.remove(); return true; })()"


class CaptureError(ValueError):
    """The page answered with something outside the numeric capture schema, or the section was not found."""


# ---------- runs ----------

def ui_home() -> Path:
    return paths.sekure_home() / "ui"


def new_run_id(now: float | None = None) -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(time.time() if now is None else now))
    return f"{stamp}-{secrets.token_hex(3)}"


def run_dir(run_id: str) -> Path:
    if not RUN_ID.fullmatch(run_id):
        raise CaptureError(f"invalid run id {run_id!r}")
    return ui_home() / run_id


def load_capture(run_id: str) -> dict:
    path = run_dir(run_id) / "capture.json"
    if not path.is_file():
        raise CaptureError(f"run {run_id} has no capture; run `sekure ui capture` first")
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), sort_keys=True), encoding="utf-8")


# ---------- sanitizing ----------

def _number(value: object, low: float = -LIMIT, high: float = LIMIT) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise CaptureError("capture value is not a finite number")
    if not low <= value <= high:
        raise CaptureError("capture value out of range")
    return value


def _integer(value: object, low: float = -LIMIT, high: float = LIMIT) -> int:
    number = _number(value, low, high)
    if number != int(number):
        raise CaptureError("capture value is not an integer")
    return int(number)


def _numbers(value: object, length: int, low: float = -LIMIT, high: float = LIMIT) -> list[float]:
    if not isinstance(value, list) or len(value) != length:
        raise CaptureError("capture list has the wrong shape")
    return [_number(item, low, high) for item in value]


def _color(value: object, length: int) -> list[float]:
    numbers = _numbers(value, length, 0, 255)
    if length == 4 and numbers[3] > 1:
        raise CaptureError("alpha out of range")
    return numbers


def font_stack(raw: object) -> list[str]:
    """Family names that survive a tight filter; anything else (quotes, punctuation, long phrases) is dropped."""
    if not isinstance(raw, str):
        return []
    names: list[str] = []
    for part in raw[:200].split(","):
        name = part.strip().strip("'\"").strip()
        if FONT_NAME.fullmatch(name) and len(name.split()) <= FONT_WORDS:
            names.append(name)
        if len(names) == MAX_FONT_STACK:
            break
    return names


def _style(raw: object, fonts: int) -> dict:
    if not isinstance(raw, list) or len(raw) != len(STYLE_KEYS):
        raise CaptureError("capture text style has the wrong shape")
    ff, fw, it, wf = _integer(raw[0], -1, fonts - 1), _number(raw[1], 1, 1000), _integer(raw[2], 0, 1), \
        _integer(raw[3], 0, 1)
    return {"ff": ff, "fw": fw, "it": it, "wf": wf, "adv": _number(raw[4], 0, 50), "ink": _number(raw[5], 0, 1),
            "stem": _number(raw[6], 0, 0.5)}


def _element(raw: object, count: int, styles: int) -> dict:
    if not isinstance(raw, dict) or set(raw) != ELEMENT_KEYS:
        raise CaptureError("capture element has unexpected keys")
    out: dict = {key: _integer(raw[key]) for key in INT_KEYS}
    out.update({key: _number(raw[key]) for key in NUM_KEYS})
    out["r"] = min(_number(raw["r"], 0, 1e12), RADIUS_CLAMP)
    out["bw"] = _number(raw["bw"], 0, 1000)
    for key, length in LIST_KEYS.items():
        out[key] = _color(raw[key], length) if key in COLOR_KEYS else _numbers(raw[key], length)
    sides = raw["sd"]
    if not isinstance(sides, list) or len(sides) != 4:
        raise CaptureError("capture border sides have the wrong shape")
    out["sd"] = [[_number(_numbers(s, 5)[0], 0, 1000), *_color(s[1:], 4)] for s in sides]
    layers = raw["sl"]
    if not isinstance(layers, list) or len(layers) > MAX_LAYERS:
        raise CaptureError("capture shadow layers have the wrong shape")
    out["sl"] = [[*_numbers(layer, 9)[:4], *_color(layer[4:8], 4), _integer(layer[8], 0, 1)] for layer in layers]
    if not 0 <= out["ps"] <= 2 or not 0 <= out["ap"] <= 1:
        raise CaptureError("capture pseudo-element flags out of range")
    if not 0 <= out["k"] <= KIND_MEDIA:
        raise CaptureError("capture element kind out of range")
    if not 0 <= out["sm"] <= 2:
        raise CaptureError("capture element font smoothing out of range")
    if not 0 < out["sc"] <= MAX_SCALE:
        raise CaptureError("capture element render scale out of range")
    if not -1 <= out["s"] < styles:
        raise CaptureError("capture element text style out of range")
    if not 0 <= out["i"] < count or not -1 <= out["p"] < count:
        raise CaptureError("capture element index out of range")
    return out


def sanitize(raw: object, with_refs: bool = False) -> dict:
    """Rebuild a capture from the page's reply, keeping only schema numbers, filtered font names and (for our own
    master only) data-ref names. Raises CaptureError on anything else."""
    if isinstance(raw, dict) and raw.get("missing") == 1 and len(raw) == 1:
        raise CaptureError("the selector matched nothing on the page")
    expected = {"v", "vp", "root", "total", "fonts", "fm", "ts", "els"} | ({"refs"} if with_refs else set())
    if not isinstance(raw, dict) or set(raw) != expected or raw["v"] != SCHEMA_VERSION:
        raise CaptureError("capture reply has unexpected keys")
    vp, root, els, fonts = raw["vp"], raw["root"], raw["els"], raw["fonts"]
    if not isinstance(vp, dict) or set(vp) != {"w", "h", "sw", "cw"}:
        raise CaptureError("capture viewport has unexpected keys")
    if not isinstance(root, dict) or set(root) != {"x", "y", "w", "h"}:
        raise CaptureError("capture root has unexpected keys")
    if not isinstance(els, list) or not 0 < len(els) <= MAX_ELEMENTS + 1 + MAX_PSEUDO:
        raise CaptureError("capture element list has the wrong size")
    if not isinstance(fonts, list) or len(fonts) > MAX_FONTS:
        raise CaptureError("capture font list has the wrong size")
    if not isinstance(raw["fm"], list) or len(raw["fm"]) != len(fonts):
        raise CaptureError("capture font metrics have the wrong size")
    if not isinstance(raw["ts"], list) or len(raw["ts"]) > MAX_STYLES:
        raise CaptureError("capture text styles have the wrong size")
    out = {
        "vp": {key: _number(vp[key]) for key in ("w", "h", "sw", "cw")},
        "root": {key: _number(root[key]) for key in ("x", "y", "w", "h")},
        "total": _integer(raw["total"], 0),
        "fonts": [font_stack(item) for item in fonts],
        "fm": [_numbers(item, 3, 0, 100) for item in raw["fm"]],
        "ts": [_style(item, len(fonts)) for item in raw["ts"]],
        "els": [_element(item, len(els), len(raw["ts"])) for item in els],
    }
    for index, element in enumerate(out["els"]):
        if element["i"] != index:
            raise CaptureError("capture elements are out of order")
        element["u"] = 0
    if with_refs:
        refs = raw["refs"]
        if not isinstance(refs, dict):
            raise CaptureError("capture refs have the wrong shape")
        out["refs"] = {str(k): _integer(v, 0, len(els) - 1) for k, v in refs.items() if REF_NAME.fullmatch(str(k))}
    return out


def stabilize(samples: list[dict]) -> dict:
    """The first sample, with elements whose box moved between samples marked unstable (u=1)."""
    base = json.loads(json.dumps(samples[0]))
    for other in samples[1:]:
        for element in base["els"]:
            twin = other["els"][element["i"]] if element["i"] < len(other["els"]) else None
            if twin is None or any(abs(element[k] - twin[k]) > STABLE_PX for k in ("x", "y", "w", "h")) \
                    or element["v"] != twin["v"]:
                element["u"] = 1
    return base


# ---------- browser orchestration ----------

def _js(template: str, marker: str, value: object) -> str:
    return template.replace(marker, json.dumps(value))


def capture_args(selector: str | None, with_refs: bool, delay: int = 0) -> dict:
    return {"selector": selector, "withRefs": with_refs, "cap": MAX_ELEMENTS, "maxFonts": MAX_FONTS, "delay": delay,
            "metricSample": METRIC_SAMPLE, "maxStyles": MAX_STYLES,
            "maxPseudo": MAX_PSEUDO, "maxLayers": MAX_LAYERS}


def sample(session: Session, selector: str | None, with_refs: bool = False, delay: int = 0) -> dict:
    raw = session.eval(_js(CAPTURE_JS, "__ARGS__", capture_args(selector, with_refs, delay)), timeout=CAPTURE_TIMEOUT)
    return sanitize(raw, with_refs)


def position(cap_: dict, n: int) -> int:
    """List position of DOM node n (e<n> on the map and in manifests): painted pseudo-elements take list slots of
    their own (schema 8), node numbers don't count them. len(els) when there is no such node."""
    els = cap_["els"]
    if not any(e.get("ps") for e in els):
        return n if 0 <= n < len(els) else len(els)
    nodes = [e["i"] for e in els if not e.get("ps")]
    return nodes[n] if 0 <= n < len(nodes) else len(els)


def node_number(cap_: dict, index: int) -> int:
    """The e<N> number of the element at list position `index` (its pseudo-elements share it)."""
    els = cap_["els"]
    return sum(1 for e in els[:index + 1] if not e.get("ps")) - 1


def label_targets(cap: dict, prefix: str = "e") -> list[list]:
    """Boxes worth labelling on the map: visible, not tiny, not a wrapper with its parent's exact box."""
    root = cap["root"]
    area = max(root["w"] * root["h"], 1.0)
    els = cap["els"]
    picked = []
    for el in els[1:]:
        if el.get("ps") or not el["v"] or el["d"] > LABEL_MAX_DEPTH or el["w"] * el["h"] < area * LABEL_MIN_AREA:
            continue
        parent = els[el["p"]] if el["p"] >= 0 else None
        if parent and all(abs(el[k] - parent[k]) <= 1 for k in ("x", "y", "w", "h")):
            continue
        picked.append(el)
    picked = sorted(picked, key=lambda e: -e["w"] * e["h"])[:MAX_LABELS]
    picked.sort(key=lambda e: e["i"])
    return [[f"{prefix}{node_number(cap, el['i'])}", round(root["x"] + el["x"], 1), round(root["y"] + el["y"], 1), round(el["w"], 1),
             round(el["h"], 1), (el["i"] * 47) % 360, LABEL_PX] for el in picked]


def draw_map(session: Session, boxes: list[list], shot: Path, selector: str | None, full: bool = False) -> Path:
    session.eval(_js(MAP_ON_JS, "__BOXES__", boxes))
    try:
        session.screenshot(shot, selector=selector, full=full)
    finally:
        session.eval(MAP_OFF_JS)
    return shot


def capture_width(session: Session, width: int, selector: str | None, out: Path, with_refs: bool = False,
                  samples: int = SAMPLES, prefix: str = "") -> dict:
    """Viewport, settle, sample `samples` times with a screenshot diff between each, then the labelled map."""
    session.viewport(width, VIEWPORT_HEIGHTS.get(width, DEFAULT_HEIGHT))
    session.settle(selector)
    shot = session.screenshot(out / f"{prefix}{width}.png", selector=selector)
    taken = [sample(session, selector, with_refs)]
    flake = []
    for run in range(2, samples + 1):
        taken.append(sample(session, selector, with_refs, delay=SAMPLE_DELAY_MS))
        diff = session.diff(shot, out / f"{prefix}flake-{width}-{run}.png", selector=selector)
        flake.append(diff.get("mismatchPercentage"))
    cap = stabilize(taken)
    cap["flake"] = [round(float(f), 4) if isinstance(f, (int, float)) and not isinstance(f, bool) else None
                    for f in flake]
    cap["shot"] = str(shot)
    if not with_refs:
        cap["map"] = str(draw_map(session, label_targets(cap), out / f"{prefix}map-{width}.png", selector))
    return cap


SessionFactory = Callable[[], Session]


def capture(url: str, selector: str | None, widths: tuple[int, ...] = WIDTHS, run_id: str | None = None,
            session_factory: SessionFactory = Session) -> str:
    """Capture the reference section at each width into sekure_home()/ui/<run>/. Returns the run id."""
    run_id = run_id or new_run_id()
    directory = run_dir(run_id)
    ref_dir = directory / "ref"
    ref_dir.mkdir(parents=True, exist_ok=True)
    result: dict = {"version": SCHEMA_VERSION, "code": CAPTURE_CODE, "url": url, "selector": selector, "widths": {}}
    with session_factory() as session:
        session.open(url)
        session.reduced_motion()
        for width in widths:
            result["widths"][str(width)] = capture_width(session, width, selector, ref_dir)
    write_json(directory / "capture.json", result)
    return run_id


def root_selector(path: list[int]) -> str:
    return " > ".join(["body", *(f":nth-child({int(k)})" for k in path)])


def sanitize_roots(raw: object) -> tuple[list[dict], float]:
    if not isinstance(raw, dict) or set(raw) != {"v", "roots", "ph"} or not isinstance(raw["roots"], list):
        raise CaptureError("roots reply has unexpected keys")
    height = _number(raw["ph"], 0)
    out = []
    for item in raw["roots"][:MAX_ROOTS]:
        if not isinstance(item, dict) or set(item) != {"path", "x", "y", "w", "h"} or not isinstance(item["path"], list):
            raise CaptureError("roots entry has unexpected keys")
        path = [_integer(k, 1, 100000) for k in item["path"]][:12]
        out.append({"selector": root_selector(path), **{k: _number(item[k]) for k in ("x", "y", "w", "h")}})
    return out, height


def tile_offsets(height: float) -> list[int]:
    count = min(max(math.ceil(height / TILE_HEIGHT), 1), MAX_TILES)
    return [k * TILE_HEIGHT for k in range(count)]


def _tile_page(image: Path, offset: int, width: int) -> str:
    return ("<!doctype html><html><head><style>html,body{margin:0;background:#fff}"
            f"div{{width:{width}px;height:{TILE_HEIGHT}px;overflow:hidden}}img{{display:block;margin-top:-{offset}px}}"
            f'</style></head><body><div><img src="{image.resolve().as_uri()}" alt=""></div></body></html>')


def tile(session: Session, image: Path, height: float, width: int, prefix: str) -> list[Path]:
    """Cut a tall labelled screenshot into readable tiles by rendering it in a local page (no image library)."""
    tiles = []
    session.viewport(width, TILE_HEIGHT)
    for number, offset in enumerate(tile_offsets(height), 1):
        page = image.parent / f"{prefix}-{number}.html"
        page.write_text(_tile_page(image, offset, width), encoding="utf-8")
        session.open(page.resolve().as_uri())
        session.eval("Promise.all([...document.images].map(i => i.decode().catch(() => 0))).then(() => true)")
        tiles.append(session.screenshot(image.parent / f"{prefix}-{number}.png"))
    return tiles


def roots(url: str, width: int = WIDTHS[0], run_id: str | None = None,
          session_factory: SessionFactory = Session) -> tuple[str, list[dict], list[Path]]:
    """Candidate section roots as structural selectors (no page text), plus labelled map tiles of the page."""
    run_id = run_id or new_run_id()
    directory = run_dir(run_id)
    directory.mkdir(parents=True, exist_ok=True)
    with session_factory() as session:
        session.open(url)
        session.reduced_motion()
        session.viewport(width, VIEWPORT_HEIGHTS.get(width, DEFAULT_HEIGHT))
        session.settle(None)
        found, height = sanitize_roots(session.eval(ROOTS_JS.replace("__MAX__", str(MAX_ROOTS))))
        for number, item in enumerate(found, 1):
            item["label"] = f"r{number}"
            item["tile"] = min(int(item["y"] // TILE_HEIGHT) + 1, MAX_TILES)
        boxes = [[r["label"], r["x"], r["y"], r["w"], r["h"], (n * 67) % 360, ROOT_LABEL_PX] for n, r in enumerate(found)]
        shot = draw_map(session, boxes, directory / "roots.png", None, full=True)
        tiles = tile(session, shot, height, width, "roots")
    write_json(directory / "roots.json", {"url": url, "width": width, "roots": found,
                                          "tiles": [str(t) for t in tiles]})
    return run_id, found, tiles
