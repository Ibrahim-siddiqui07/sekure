"""Region image similarity and zoomed crops, computed in a local browser page (no image library).

Both screenshots are embedded as data: URIs (file:// images taint a canvas), each paired region is cropped,
downscaled to about 64 px wide and blurred so text becomes texture, then compared with grayscale SSIM. The page only
ever holds our own screenshots; the reply is a list of numbers.
"""
from __future__ import annotations

import base64
import html
import json
import math
from pathlib import Path

from . import capture as cap
from .browser import Session

# Calibrated on the UI-1.5 proofs (spec, "UI-2 as built"), gated regions at three widths: cal.com round 3 min 0.746,
# median 0.896; pricing round 4 min 0.826, median 0.905; the UI-1 wireframe min 0.441, median 0.731 (9 of 21 under
# 0.70; the density gate is what rejects the wireframe). 0.75 failed a good master, so the limit is 0.70: it catches a
# wrong layout inside a region (0.69 in the synthetic test), not a single missing divider or moved icon.
SSIM_LIMIT = 0.70          # a gated region below this looks different from the reference
SSIM_SIZE = 32             # crops are box-averaged to this width
SSIM_BLUR_PX = 1.5         # Gaussian sigma at the compare size, so placeholder copy reads as texture
MEDIA_SHARE = 0.25         # photo or video over this share of a region: clean-room shapes never match it
SSIM_WINDOW = 7
SSIM_MIN_PX = 16           # regions smaller than this on either side are not compared
ZOOM_SCALE = 2.0
ZOOM_MAX_PX = 640          # a zoomed crop is at most this wide per side
ZOOM_LOWEST = 3            # zoom the three least similar regions as well as the failing ones
MAX_ZOOMS = 8
MAX_ZOOMS_EVERY = 12       # at the widest width the judge sees every region
MAX_SHOT_BYTES = 24 * 1024 * 1024

SSIM_JS = r"""/* __SEKURE_SSIM__ __COUNT__ */
(async (args) => {
  const load = (id) => { const i = document.getElementById(id); return i.decode().then(() => i); };
  const [ri, mi] = await Promise.all([load('ref'), load('master')]);
  const sr = ri.naturalWidth / args.refW, sm = mi.naturalWidth / args.masterW;
  // Deterministic: copy the crop 1:1, then box-average and blur in plain arithmetic (canvas scaling and filters
  // vary with GPU and cache state, which made repeated runs disagree in the third decimal).
  const gray = (img, s, x, y, w, h, W, H) => {
    const cw = Math.max(1, Math.round(w * s)), ch = Math.max(1, Math.round(h * s));
    const a = document.createElement('canvas'); a.width = cw; a.height = ch;
    const ax = a.getContext('2d', {willReadFrequently: true});
    ax.fillStyle = '#fff'; ax.fillRect(0, 0, cw, ch);
    ax.drawImage(img, Math.round(x * s), Math.round(y * s), cw, ch, 0, 0, cw, ch);
    const d = ax.getImageData(0, 0, cw, ch).data;
    const sum = new Float64Array(W * H), n = new Float64Array(W * H);
    for (let py = 0; py < ch; py++) {
      const ty = Math.min(H - 1, Math.floor(py * H / ch));
      for (let px = 0; px < cw; px++) {
        const tx = Math.min(W - 1, Math.floor(px * W / cw)), k = 4 * (py * cw + px);
        sum[ty * W + tx] += 0.299 * d[k] + 0.587 * d[k + 1] + 0.114 * d[k + 2]; n[ty * W + tx]++;
      }
    }
    const g = sum.map((v, k) => n[k] ? v / n[k] : 255);
    const r = Math.ceil(3 * args.blur), kern = [];
    for (let k = -r; k <= r; k++) kern.push(Math.exp(-(k * k) / (2 * args.blur * args.blur)));
    const total = kern.reduce((u, v) => u + v, 0);
    const pass = (src, horizontal) => {
      const out = new Float64Array(W * H);
      for (let yy = 0; yy < H; yy++) for (let xx = 0; xx < W; xx++) {
        let acc = 0;
        for (let k = -r; k <= r; k++) {
          const sx = horizontal ? Math.min(W - 1, Math.max(0, xx + k)) : xx;
          const sy = horizontal ? yy : Math.min(H - 1, Math.max(0, yy + k));
          acc += src[sy * W + sx] * kern[k + r];
        }
        out[yy * W + xx] = acc / total;
      }
      return out;
    };
    return pass(pass(g, true), false);
  };
  const C1 = (0.01 * 255) ** 2, C2 = (0.03 * 255) ** 2, N = args.window;
  const ssim = (p, q, W, H) => {
    let total = 0, count = 0;
    for (let y = 0; y + N <= H; y++) for (let x = 0; x + N <= W; x++) {
      let sp = 0, sq = 0, spp = 0, sqq = 0, spq = 0;
      for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
        const k = (y + j) * W + x + i, a = p[k], b = q[k];
        sp += a; sq += b; spp += a * a; sqq += b * b; spq += a * b;
      }
      const n = N * N, mp = sp / n, mq = sq / n;
      const vp = spp / n - mp * mp, vq = sqq / n - mq * mq, cv = spq / n - mp * mq;
      total += ((2 * mp * mq + C1) * (2 * cv + C2)) / ((mp * mp + mq * mq + C1) * (vp + vq + C2));
      count++;
    }
    return count ? total / count : 1;
  };
  return args.pairs.map(([rx, ry, rw, rh, mx, my, mw, mh]) => {
    const W = args.size, H = Math.max(8, Math.min(256, Math.round(args.size * rh / Math.max(rw, 1))));
    const v = ssim(gray(ri, sr, rx, ry, rw, rh, W, H), gray(mi, sm, mx, my, mw, mh, W, H), W, H);
    return Math.round(v * 10000) / 10000;
  });
})(__ARGS__)"""


class SimilarityError(RuntimeError):
    """The similarity page answered with something other than one number per region."""


def _data_uri(path: Path) -> str:
    data = path.read_bytes()
    if len(data) > MAX_SHOT_BYTES or not data.startswith(b"\x89PNG"):
        raise SimilarityError(f"{path.name} is not a usable PNG screenshot")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def text_only(cap: dict, index: int) -> bool:
    """A region whose visible content is only text: no fill, border, shadow or graphic anywhere inside."""
    els = cap["els"]
    if els[index]["bi"]:
        return False
    for el in [els[index], *_after(els, index, els[index]["d"])]:
        if el["v"] and (el["bg"][3] > 0 or el.get("bw", 0) > 0 or el["sh"] or el["rp"] or el.get("k") in (3, 4)):
            return False
    return True


def media_share(cap: dict, index: int) -> float:
    """Share of a region's area covered by photo, video, canvas or iframe elements in the reference."""
    els = cap["els"]
    region = els[index]
    x0, y0, x1, y1 = region["x"], region["y"], region["x"] + region["w"], region["y"] + region["h"]
    area, inside = 0.0, None   # inside: depth of the media element whose children are skipped (picture > img)
    for el in _after(els, index, region["d"]):
        if inside is not None and el["d"] > inside:
            continue
        inside = None
        if el["v"] and el.get("k") == 4:
            inside = el["d"]
            # clip to the region and to the parent box: avatars are large images cropped by a small round parent
            parent = els[el["p"]] if 0 <= el["p"] < len(els) else region
            left = max(x0, el["x"], parent["x"])
            top = max(y0, el["y"], parent["y"])
            right = min(x1, el["x"] + el["w"], parent["x"] + parent["w"])
            bottom = min(y1, el["y"] + el["h"], parent["y"] + parent["h"])
            area += max(0.0, right - left) * max(0.0, bottom - top)
    return min(1.0, area / max(region["w"] * region["h"], 1.0))


def ungated_reason(cap: dict, index: int) -> str:
    if text_only(cap, index):
        return "text-only region"
    if media_share(cap, index) > MEDIA_SHARE:
        return "mostly photo or video"
    return ""


def _after(els: list[dict], index: int, depth: int):
    for el in els[index + 1:]:
        if el["d"] <= depth:
            return
        yield el


def pairs(ref: dict, master: dict, regions: list) -> list[tuple]:
    """(region, reference box, master box) for each visible, comparable pair; boxes are relative to the root."""
    out = []
    for region in regions:
        m_index = master.get("refs", {}).get(region.id)
        r_index = cap.position(ref, region.index)
        if region.decorative or m_index is None or r_index >= len(ref["els"]):
            continue
        r, m = ref["els"][r_index], master["els"][m_index]
        if not (r["v"] and m["v"]) or min(r["w"], r["h"], m["w"], m["h"]) < SSIM_MIN_PX:
            continue
        out.append((region, (r["x"], r["y"], r["w"], r["h"]), (m["x"], m["y"], m["w"], m["h"]), m_index))
    return out


def _sanitize(raw: object, count: int) -> list[float]:
    if not isinstance(raw, list) or len(raw) != count:
        raise SimilarityError("similarity reply has the wrong shape")
    out = []
    for value in raw:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                or not -1 <= value <= 1:
            raise SimilarityError("similarity value out of range")
        out.append(float(value))
    return out


def measure(session: Session, out_dir: Path, width: str, ref_shot: Path, master_shot: Path, ref: dict,
            master: dict, regions: list) -> dict[str, dict]:
    """SSIM per paired region at one width: {id: {"ssim": v, "gated": bool, "why": reason}}. Text-only regions
    (different placeholder copy blurs into different blobs) and mostly-photo regions are reported but not gated."""
    found = pairs(ref, master, regions)
    if not found:
        return {}
    page = out_dir / f"ssim-{width}.html"
    page.write_text("<!doctype html><html><body>"
                    f'<img id="ref" alt="" src="{_data_uri(ref_shot)}">'
                    f'<img id="master" alt="" src="{_data_uri(master_shot)}"></body></html>', encoding="utf-8")
    session.open(page.resolve().as_uri())
    args = {"pairs": [[*r_box, *m_box] for _, r_box, m_box, _ in found], "refW": ref["root"]["w"],
            "masterW": master["root"]["w"], "size": SSIM_SIZE, "blur": SSIM_BLUR_PX, "window": SSIM_WINDOW}
    script = SSIM_JS.replace("__COUNT__", str(len(found))).replace("__ARGS__", json.dumps(args))
    values = _sanitize(session.eval(script, timeout=120), len(found))
    out = {}
    for (region, _, _, _), value in zip(found, values):
        why = ungated_reason(ref, cap.position(ref, region.index))
        out[region.id] = {"ssim": value, "gated": not why, **({"why": why} if why else {})}
    return out


def findings(width_result: dict, sims: dict[str, dict]) -> None:
    """Fold SSIM into one width's match result: a pair field, a finding per gated region under the limit."""
    for pair in width_result["pairs"]:
        sim = sims.get(pair["id"])
        pair["ssim"] = sim["ssim"] if sim else None
        if sim and sim["gated"] and sim["ssim"] < SSIM_LIMIT:
            pair["passed"] = False
            width_result["findings"].append(f"{pair['id']} ({pair['ref']}): looks different from the reference "
                                            f"(SSIM {sim['ssim']:.2f}, limit {SSIM_LIMIT:g})")
            width_result["passed"] = False
        elif sim and not sim["gated"]:
            width_result["notes"].append(f"{pair['id']} ({pair['ref']}): {sim.get('why', 'not gated')}, "
                                         f"SSIM {sim['ssim']:.2f} (reported, not gated)")


def zoom_targets(width_result: dict, every: bool = False) -> list[str]:
    """Failing regions, then the least similar; with `every` (the widest width, which the judge walks region by
    region) all regions, up to MAX_ZOOMS_EVERY."""
    failing = [p["id"] for p in width_result["pairs"] if not p["passed"]]
    lowest = [p["id"] for p in sorted((p for p in width_result["pairs"] if p.get("ssim") is not None),
                                      key=lambda p: (p["ssim"], p["id"]))[:None if every else ZOOM_LOWEST]]
    rest = [p["id"] for p in width_result["pairs"]] if every else []
    return list(dict.fromkeys(failing + lowest + rest))[:MAX_ZOOMS_EVERY if every else MAX_ZOOMS]


def _zoom_page(ref_shot: Path, master_shot: Path, crops: list[tuple[str, tuple, tuple, float]]) -> str:
    def pane(shot: Path, box: tuple, scale: float, title: str) -> str:
        x, y, w, h = box
        return (f'<div class="pane"><p>{html.escape(title)}</p><div class="crop" style="width:{w * scale:.0f}px;'
                f'height:{h * scale:.0f}px"><img alt="" src="{html.escape(shot.resolve().as_uri())}" style="'
                f'transform:translate({-x * scale:.1f}px,{-y * scale:.1f}px) scale({scale:g})"></div></div>')

    figures = "".join(f'<figure id="z-{k}">{pane(ref_shot, r, s, "reference " + ident)}'
                      f'{pane(master_shot, m, s, "master " + ident)}</figure>'
                      for k, (ident, r, m, s) in enumerate(crops))
    return ("<!doctype html><html><head><style>body{margin:0;background:#d7d7db;font:600 13px/1.4 system-ui}"
            "figure{display:inline-flex;gap:12px;margin:0;padding:12px;align-items:flex-start}p{margin:0 0 4px}"
            ".crop{overflow:hidden;position:relative;outline:1px solid #888}"
            ".crop img{position:absolute;left:0;top:0;transform-origin:0 0;image-rendering:auto}</style></head>"
            f"<body>{figures}</body></html>")


def zoom(session: Session, out_dir: Path, width: str, ref_shot: Path, master_shot: Path, ref: dict, master: dict,
         regions: list, ids: list[str]) -> list[str]:
    """2x side-by-side crops (reference left, master right) of the given regions, for the judge."""
    wanted = [(region, r_box, m_box) for region, r_box, m_box, _ in pairs(ref, master, regions) if region.id in ids]
    for region in regions:  # failing regions that are too small or hidden for SSIM still get a crop if visible
        if region.id in ids and region.id not in {r.id for r, _, _ in wanted} and not region.decorative:
            m_index = master.get("refs", {}).get(region.id)
            r_index = cap.position(ref, region.index)
            if m_index is not None and r_index < len(ref["els"]):
                r, m = ref["els"][r_index], master["els"][m_index]
                if r["v"] and m["v"] and min(r["w"], r["h"], m["w"], m["h"]) > 0:
                    wanted.append((region, (r["x"], r["y"], r["w"], r["h"]), (m["x"], m["y"], m["w"], m["h"])))
    if not wanted:
        return []
    crops = [(region.id, r_box, m_box, min(ZOOM_SCALE, ZOOM_MAX_PX / max(r_box[2], m_box[2], 1)))
             for region, r_box, m_box in wanted]
    page = out_dir / f"zoom-{width}.html"
    page.write_text(_zoom_page(ref_shot, master_shot, crops), encoding="utf-8")
    session.open(page.resolve().as_uri())
    session.viewport(2 * ZOOM_MAX_PX + 60, 900)
    session.eval("Promise.all([...document.images].map(i => i.decode().catch(() => 0))).then(() => true)")
    shots = []
    for k, (ident, *_rest) in enumerate(crops):
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in ident)
        shots.append(str(session.screenshot(out_dir / f"zoom-{width}-{safe}.png", selector=f"#z-{k}")))
    return shots
