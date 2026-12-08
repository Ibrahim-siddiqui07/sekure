"""Canned capture replies in the exact shape the capture script returns."""
from __future__ import annotations

import copy

from sekure.ui.capture import SCHEMA_VERSION


def element(i: int, p: int = 0, **over) -> dict:
    base = {
        "i": i, "p": p, "d": 0 if p < 0 else 1, "v": 1, "x": 0, "y": 0, "w": 100, "h": 50,
        "c": [17, 17, 17, 1], "bg": [0, 0, 0, 0], "eb": [255, 255, 255], "bi": 0,
        "fs": 16, "fw": 400, "lh": 24, "ls": 0, "pd": [0, 0, 0, 0], "mg": [0, 0, 0, 0], "gp": [0, 0],
        "r": 0, "sh": 0, "ds": 1, "po": 0, "cl": 0, "t": 0, "rp": 0, "op": 1, "ff": 0, "k": 0,
        "s": -1, "sm": 0, "sc": 1, "ps": 0, "ap": 0, "sd": [[0, 0, 0, 0, 0]] * 4, "sl": [], "tb": [0, 0, 0, 0],
        "bw": 0, "bc": [0, 0, 0, 0], "bs": [0, 0, 0, 0], "bsc": [0, 0, 0, 0],
    }
    base.update(over)
    if over.get("t") and "s" not in over:
        base["s"] = 0
    return base


# One text style: [font index, weight, italic, web font matched, advance em, ink density, stem em].
STYLE = [0, 400, 0, 1, 17.916, 0.2265, 0.0948]   # Inter 400, as measured for the free font table


def reply(els: list[dict], width: float = 1440, height: float = 600, refs: dict | None = None,
          fonts: list | None = None, sw: float | None = None, styles: list | None = None) -> dict:
    out = {
        "v": SCHEMA_VERSION,
        "vp": {"w": width, "h": 900, "sw": width if sw is None else sw, "cw": width},
        "root": {"x": 0, "y": 100, "w": width, "h": height},
        "total": len(els),
        "fonts": ["Inter, system-ui, sans-serif"] if fonts is None else fonts,
        "fm": [[17.916, 0.546, 0.728]] * (1 if fonts is None else len(fonts)),
        "ts": copy.deepcopy([STYLE] if styles is None else styles),
        "els": copy.deepcopy(els),
    }
    if refs is not None:
        out["refs"] = refs
    return out


def section(width: float = 1440, cols: int = 3, shift: float = 0.0, card_h: float = 300, refs: bool = False,
            heading_fs: float = 40) -> dict:
    """A section: root, heading, a grid row with `cols` cards. Card 1 can be shifted right by `shift` px."""
    pad = width * 0.05
    card_w = (width - 2 * pad - (cols - 1) * 24) / cols
    els = [
        element(0, -1, w=width, h=card_h + 220, bg=[250, 250, 252, 1], eb=[250, 250, 252], pd=[64, pad, 64, pad]),
        element(1, 0, x=pad, y=64, w=width - 2 * pad, h=48, fs=heading_fs, fw=700, lh=heading_fs * 1.2, t=1,
                eb=[250, 250, 252]),
        element(2, 0, x=pad, y=150, w=width - 2 * pad, h=card_h, ds=6, cl=cols, gp=[24, 24], eb=[250, 250, 252]),
    ]
    for k in range(cols):
        x = pad + k * (card_w + 24) + (shift if k == 0 else 0)
        els.append(element(3 + k, 2, d=2, x=x, y=150, w=card_w, h=card_h, bg=[255, 255, 255, 1], eb=[255, 255, 255],
                           pd=[24, 24, 24, 24], r=12, sh=1, t=1, fs=16, c=[40, 40, 48, 1]))
    ref_map = {"root": 0, "title": 1, "grid": 2, **{f"card-{k + 1}": 3 + k for k in range(cols)}} if refs else None
    return reply(els, width=width, height=card_h + 220, refs=ref_map)
