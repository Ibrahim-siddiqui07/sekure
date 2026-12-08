"""Colours read from screenshots as numbers: an eyedropper, region palettes, and the media colour check.

The screenshots are loaded into a local page as data: URIs and read through a canvas; only colour buckets (r, g, b,
pixel count) come back. Nothing of the image itself is kept or copied: a master's placeholder for a photo, video or
avatar is only asked to use the same few colours, so a warm video tile stays warm without copying the frame.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from . import capture as cap
from .browser import Session, UiError
from .similarity import _data_uri
from .tokens import delta_e

MERGE_DELTA_E = 6.0       # buckets this close are one colour
MEDIA_DELTA_E = 10.0      # each of the reference's main media colours needs a master colour this close
MEDIA_TOP = 3             # ...for its top three colours
MEDIA_MIN_SHARE = 0.10    # ...that cover at least 10% of the area
MASTER_MIN_SHARE = 0.03   # a master colour counts when it covers at least 3%
MEDIA_MIN_PX = 16
MAX_BUCKETS = 32
MAX_CROPS = 64

PALETTE_JS = r"""/* __SEKURE_PALETTE__ __COUNT__ */
(async (args) => {
  const imgs = {};
  for (const id of Object.keys(args.scale)) {
    const i = document.getElementById(id); await i.decode(); imgs[id] = i;
  }
  return args.crops.map(([id, x, y, w, h]) => {
    const img = imgs[id], s = img.naturalWidth / args.scale[id];
    const cx = Math.max(0, Math.round(x * s)), cy = Math.max(0, Math.round(y * s));
    const cw = Math.max(1, Math.min(img.naturalWidth - cx, Math.round(w * s)));
    const ch = Math.max(1, Math.min(img.naturalHeight - cy, Math.round(h * s)));
    const c = document.createElement('canvas'); c.width = cw; c.height = ch;
    const g = c.getContext('2d', {willReadFrequently: true});
    g.drawImage(img, cx, cy, cw, ch, 0, 0, cw, ch);
    const d = g.getImageData(0, 0, cw, ch).data, acc = new Map();
    for (let k = 0; k < d.length; k += 4) {
      const key = (d[k] >> 4) * 256 + (d[k + 1] >> 4) * 16 + (d[k + 2] >> 4);
      let b = acc.get(key); if (!b) { b = [0, 0, 0, 0]; acc.set(key, b); }
      b[0] += d[k]; b[1] += d[k + 1]; b[2] += d[k + 2]; b[3]++;
    }
    return [...acc.values()].sort((a, b) => b[3] - a[3]).slice(0, args.max)
      .map(b => [Math.round(b[0] / b[3]), Math.round(b[1] / b[3]), Math.round(b[2] / b[3]), b[3]]);
  });
})(__ARGS__)"""


class PaletteError(UiError):
    """The palette page answered with something other than colour buckets."""


def _hex(rgb) -> str:
    return "#" + "".join(f"{int(round(v)):02x}" for v in rgb[:3])


def sanitize(raw: object, count: int) -> list[list[list[float]]]:
    if not isinstance(raw, list) or len(raw) != count:
        raise PaletteError("palette reply has the wrong shape")
    out = []
    for crop in raw:
        if not isinstance(crop, list) or len(crop) > MAX_BUCKETS:
            raise PaletteError("palette reply has the wrong shape")
        buckets = []
        for b in crop:
            if not isinstance(b, list) or len(b) != 4 or any(
                    isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in b):
                raise PaletteError("palette bucket is not four numbers")
            if not all(0 <= v <= 255 for v in b[:3]) or b[3] < 0:
                raise PaletteError("palette value out of range")
            buckets.append([float(v) for v in b])
        out.append(buckets)
    return out


def merge(buckets: list[list[float]], count: int) -> list[dict]:
    """The `count` main colours by area: buckets within ΔE 6 join the larger one (which keeps its colour)."""
    total = sum(b[3] for b in buckets) or 1.0
    groups: list[list] = []
    for b in sorted(buckets, key=lambda b: (-b[3], b[:3])):
        for group in groups:
            if delta_e(tuple(group[0]), tuple(b[:3])) <= MERGE_DELTA_E:
                group[1] += b[3]
                break
        else:
            groups.append([b[:3], b[3]])
    groups.sort(key=lambda g: -g[1])
    return [{"hex": _hex(rgb), "rgb": [int(round(v)) for v in rgb], "share": round(n / total, 4)}
            for rgb, n in groups[:count]]


def read(session: Session, out_dir: Path, crops: list[tuple[str, tuple]], images: dict[str, tuple[Path, float]]
         ) -> list[list[list[float]]]:
    """Colour buckets for each (image id, (x, y, w, h) in CSS px of that capture's root)."""
    crops = crops[:MAX_CROPS]
    page = out_dir / "palette.html"
    page.write_text("<!doctype html><html><body>" + "".join(
        f'<img id="{name}" alt="" src="{_data_uri(path)}">' for name, (path, _) in images.items()) + "</body></html>",
        encoding="utf-8")
    session.open(page.resolve().as_uri())
    args = {"crops": [[name, *box] for name, box in crops], "scale": {k: v[1] for k, v in images.items()},
            "max": MAX_BUCKETS}
    script = PALETTE_JS.replace("__COUNT__", str(len(crops))).replace("__ARGS__", json.dumps(args))
    return sanitize(session.eval(script, timeout=120), len(crops))


# --- the media colour check --------------------------------------------------------------------------------------

def _media(cap_: dict, owner: dict[int, str], ident: str) -> list[dict]:
    return [el for el in cap_["els"] if owner.get(el["i"]) == ident and el["v"] and (el["k"] == 4 or el.get("bi"))
            and min(el["w"], el["h"]) >= MEDIA_MIN_PX]


def _placeholder(el: dict, r_region: dict, master: dict, m_owner: dict[int, str], ident: str,
                 m_region: dict) -> dict | None:
    """The master element standing in for a reference media element: same box within 25%, nearest centre."""
    from .inspector import BOX_SIZE, MAX_DISTANCE, _centre

    target = _centre(el, r_region)
    best = None
    for m in master["els"]:
        if m_owner.get(m["i"]) != ident or not m["v"] or m["i"] == m_region["i"]:
            continue
        if abs(m["w"] - el["w"]) > BOX_SIZE * max(m["w"], el["w"]) or abs(m["h"] - el["h"]) > BOX_SIZE * max(m["h"], el["h"]):
            continue
        distance = math.dist(target, _centre(m, m_region))
        if distance <= MAX_DISTANCE and (best is None or distance < best[0]):
            best = (distance, m)
    return best[1] if best else None


def media(session: Session, out_dir: Path, width: str, ref_shot: Path, master_shot: Path, ref: dict, master: dict,
          regions: list) -> tuple[list[str], list[dict]]:
    """Findings and a record for every photo, video or avatar of the reference in a paired region."""
    from . import precision

    in_ref = {r.id: r.index for r in regions if r.index < len(ref["els"])}
    in_master = {r.id: master["refs"][r.id] for r in regions if r.id in master.get("refs", {})}
    r_owner, m_owner = precision.owners(ref, in_ref), precision.owners(master, in_master)
    jobs, findings = [], []
    for region in regions:
        if region.id not in in_ref or region.id not in in_master:
            continue
        r_region, m_region = ref["els"][in_ref[region.id]], master["els"][in_master[region.id]]
        for el in _media(ref, r_owner, region.id):
            where = f"media {round(el['w'])}x{round(el['h'])} at {round(el['x'] - r_region['x'])},{round(el['y'] - r_region['y'])}"
            m = _placeholder(el, r_region, master, m_owner, region.id, m_region)
            if m is None:
                findings.append(f"{region.id}: {where} has no placeholder of that size in the master")
                continue
            jobs.append((region.id, where, el, m))
    if not jobs:
        return findings, []
    crops = []
    for _, _, el, m in jobs:
        crops += [("ref", (el["x"], el["y"], el["w"], el["h"])), ("master", (m["x"], m["y"], m["w"], m["h"]))]
    buckets = read(session, out_dir, crops, {"ref": (ref_shot, ref["root"]["w"]),
                                             "master": (master_shot, master["root"]["w"])})
    record = []
    for k, (ident, where, _, _) in enumerate(jobs):
        want = [c for c in merge(buckets[2 * k], MEDIA_TOP) if c["share"] >= MEDIA_MIN_SHARE]
        have = [c for c in merge(buckets[2 * k + 1], MAX_BUCKETS) if c["share"] >= MASTER_MIN_SHARE]
        record.append({"region": ident, "where": where, "reference": want, "master": have[:MEDIA_TOP]})
        for colour in want:
            nearest = min(have, key=lambda c: delta_e(tuple(c["rgb"]), tuple(colour["rgb"])), default=None)
            distance = delta_e(tuple(nearest["rgb"]), tuple(colour["rgb"])) if nearest else math.inf
            if distance > MEDIA_DELTA_E:
                findings.append(f"{ident}: {where}: reference colour {colour['hex']} ({colour['share']:.0%}) is not "
                                f"in the master's placeholder (nearest {nearest['hex'] if nearest else 'none'}, "
                                f"ΔE {distance:.1f}, limit {MEDIA_DELTA_E:g})")
    return findings, record


# --- the eyedropper ----------------------------------------------------------------------------------------------

def pick(run_id: str, at: tuple[float, float] | None = None, width: str | None = None, region: str | None = None,
         count: int = 5, session_factory=Session) -> dict:
    """The reference screenshot's colour at a point (section coordinates), or a region's main colours."""
    reference = cap.load_capture(run_id)["widths"]
    width = width or max(reference, key=int)
    if width not in reference:
        raise cap.CaptureError(f"width {width} was not captured")
    data = reference[width]
    shot = Path(data.get("shot", ""))
    root = data["root"]
    if region is not None:
        index = _region_index(run_id, region, data)
        el = data["els"][index]
        box = (el["x"], el["y"], el["w"], el["h"])
    else:
        if not at or not (0 <= at[0] < root["w"] and 0 <= at[1] < root["h"]):
            raise cap.CaptureError(f"point {at} is outside the {root['w']:g}x{root['h']:g} section")
        box = (at[0], at[1], 1, 1)
    with session_factory() as session:
        buckets = read(session, cap.run_dir(run_id), [("ref", box)], {"ref": (shot, root["w"])})[0]
    if region is not None:
        return {"width": width, "region": region, "palette": merge(buckets, max(1, min(count, 12)))}
    colour = merge(buckets, 1)[0]
    return {"width": width, "at": [at[0], at[1]], "hex": colour["hex"], "rgb": colour["rgb"]}


def _region_index(run_id: str, region: str, data: dict) -> int:
    if region.startswith("e") and region[1:].isdigit():
        index = int(region[1:])
    else:
        from .inspector import _round_inputs

        _, _, regions, _, _ = _round_inputs(run_id)
        found = next((r for r in regions if r.id == region), None)
        if found is None:
            raise cap.CaptureError(f"region {region!r} is not e<N> or an id in the latest round's manifest")
        index = found.index
    if not 0 <= index < len(data["els"]):
        raise cap.CaptureError(f"region {region} is not in the capture")
    return index
