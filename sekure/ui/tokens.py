"""Capture -> design tokens: palette, type scale, leading, spacing, radii, fonts and shadows as CSS custom properties."""
from __future__ import annotations

import json
import math
from pathlib import Path

from .. import fsutil
from . import fonts as fontlib
from .capture import load_capture, run_dir

COLOR_MERGE_DELTA_E = 1.5  # CIE76 ΔE under which two colours are one token (#181818 vs #1c1c1c is 2.0)
MIN_ALPHA = 0.5           # fainter backgrounds are overlays, not palette colours
MAX_COLORS = 12
TEXT_REL, TEXT_ABS = 0.04, 0.5
LEADING_ABS = 0.04
SPACE_REL, SPACE_ABS, SPACE_MAX, MAX_SPACES = 0.08, 1.0, 400.0, 16
RADIUS_REL, RADIUS_ABS, MAX_RADII, PILL = 0.1, 1.0, 6, 999.0
MAX_FONTS = 3
GENERIC_FONTS = frozenset({"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-sans-serif",
                           "ui-serif", "ui-monospace", "ui-rounded", "math", "emoji"})
SHADOW_PLACEHOLDER = "0 1px 2px rgb(0 0 0 / 0.06), 0 4px 16px rgb(0 0 0 / 0.08)"


def cluster(values: list[tuple[float, float]], rel_tol: float, abs_tol: float) -> list[tuple[float, float]]:
    """Group sorted values within max(abs_tol, start * rel_tol) of the group's first value.
    Each group is (heaviest value, total weight); ties go to the smaller value."""
    groups: list[list[tuple[float, float]]] = []
    for value, weight in sorted(values):
        if groups and value - groups[-1][0][0] <= max(abs_tol, groups[-1][0][0] * rel_tol):
            groups[-1].append((value, weight))
        else:
            groups.append([(value, weight)])
    out = []
    for group in groups:
        totals: dict[float, float] = {}
        for value, weight in group:
            totals[value] = totals.get(value, 0.0) + weight
        best = min(totals, key=lambda v: (-totals[v], v))
        out.append((best, sum(totals.values())))
    return out


def _elements(data: dict, widths: list[str] | None = None):
    for width in widths or sorted(data["widths"], key=int, reverse=True):
        cap = data["widths"][width]
        for el in cap["els"]:
            if el["v"] and not el["u"]:
                yield cap, el


def _lab(rgb: tuple[float, ...]) -> tuple[float, float, float]:
    """sRGB (0-255) -> CIE Lab, D65."""
    def linear(c: float) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in rgb[:3])
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(v: float) -> float:
        return v ** (1 / 3) if v > (6 / 29) ** 3 else v / (3 * (6 / 29) ** 2) + 4 / 29

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return math.dist(_lab(a), _lab(b))


def _hex(rgb: list[float]) -> str:
    return "#" + "".join(f"{int(round(c)):02x}" for c in rgb[:3])


def palette(data: dict) -> list[dict]:
    widest = [max(data["widths"], key=int)]
    weighted: list[tuple[float, tuple[float, ...], str]] = []
    for _cap, el in _elements(data, widest):
        area = el["w"] * el["h"]
        if el["bg"][3] >= MIN_ALPHA:
            weighted.append((area, tuple(el["bg"][:3]), "bg"))
        if el["t"] and el["c"][3] >= MIN_ALPHA:
            weighted.append((area, tuple(el["c"][:3]), "text"))
    weighted.sort(key=lambda item: (-item[0], item[1], item[2]))
    clusters: list[dict] = []
    for area, rgb, role in weighted:
        home = next((c for c in clusters if delta_e(c["rgb"], rgb) <= COLOR_MERGE_DELTA_E), None)
        if home is None:
            home = {"rgb": rgb, "weight": 0.0, "roles": set()}
            clusters.append(home)
        home["weight"] += area
        home["roles"].add(role)
    clusters.sort(key=lambda c: (-c["weight"], c["rgb"]))
    total = sum(c["weight"] for c in clusters) or 1.0
    return [{"name": f"--color-{n}", "value": _hex(c["rgb"]), "share": round(c["weight"] / total, 4),
             "roles": sorted(c["roles"])} for n, c in enumerate(clusters[:MAX_COLORS], 1)]


def _scale(prefix: str, groups: list[tuple[float, float]], unit: str = "px", digits: int = 0) -> list[dict]:
    out = []
    for n, (value, weight) in enumerate(sorted(groups), 1):
        rounded = round(value, digits) if digits else int(round(value))
        entry = {"name": f"{prefix}-{n}", "value": rounded, "count": int(weight)}
        if unit:
            entry["px"] = rounded
        out.append(entry)
    return out


def _font_entry(number: int, stack: list[str], metrics: list[float] | None, styles: dict | None = None,
                force: str | None = None) -> dict:
    """A free family for the captured stack (never the reference's own files), with generic fallbacks. With the
    reference's measured text styles, the family is chosen by measured advance and stem (see fonts.choose)."""
    measured = [(*key, area) for key, area in sorted((styles or {}).items())]
    choice = fontlib.choose(stack, metrics, measured, force=force)
    generics = [name for name in stack if name in GENERIC_FONTS] or [choice.category]
    names = ([f'"{choice.family}"'] if choice.family else []) + generics
    return {"name": f"--font-{number}", "value": ", ".join(dict.fromkeys(names)), "family": choice.family,
            "licence": choice.licence, "reason": choice.reason, "captured": list(stack),
            "distance": choice.distance, "note": choice.note, "gap": choice.gap,
            "source": fontlib.source_url(choice.family) if choice.family else None}


def build(data: dict, font: str | None = None) -> dict:
    """Tokens from a capture. `font` forces the family of the main (largest) font stack."""
    sizes, leadings, spaces, radii, fonts, metrics, styles = [], [], [], [], {}, {}, {}
    shadows = 0
    for cap, el in _elements(data):
        if el["t"]:
            sizes.append((el["fs"], 1.0))
            if el["lh"] > 0 and el["fs"] > 0:
                leadings.append((round(el["lh"] / el["fs"], 2), 1.0))
            if 0 <= el["ff"] < len(cap["fonts"]) and cap["fonts"][el["ff"]]:
                key = tuple(cap["fonts"][el["ff"]])
                fonts[key] = fonts.get(key, 0.0) + el["w"] * el["h"]
                if el["ff"] < len(cap.get("fm", [])):
                    metrics.setdefault(key, cap["fm"][el["ff"]])
                if 0 <= el.get("s", -1) < len(cap.get("ts", [])):
                    st = cap["ts"][el["s"]]
                    shape = (st["fw"], st["adv"], st["ink"], st["stem"])
                    bucket = styles.setdefault(key, {})
                    bucket[shape] = bucket.get(shape, 0.0) + el["w"] * el["h"]
        spaces.extend((v, 1.0) for v in (*el["pd"], *el["mg"], *el["gp"]) if 0 < v <= SPACE_MAX)
        if el["r"] > 0:
            radii.append((min(el["r"], PILL), 1.0))
        shadows += el["sh"]
    space_groups = sorted(cluster(spaces, SPACE_REL, SPACE_ABS), key=lambda g: (-g[1], g[0]))[:MAX_SPACES]
    radius_groups = sorted(cluster(radii, RADIUS_REL, RADIUS_ABS), key=lambda g: (-g[1], g[0]))[:MAX_RADII]
    ranked_fonts = sorted(fonts, key=lambda k: (-fonts[k], k))[:MAX_FONTS]
    return {
        "colors": palette(data),
        "text": _scale("--text", cluster(sizes, TEXT_REL, TEXT_ABS)),
        "leading": _scale("--leading", cluster(leadings, 0.0, LEADING_ABS), unit="", digits=2),
        "space": _scale("--space", space_groups),
        "radius": [{**r, "value": 9999, "px": 9999} if r["px"] >= PILL else r
                   for r in _scale("--radius", radius_groups)],
        "font": [_font_entry(n, list(stack), metrics.get(stack), styles.get(stack), font if n == 1 else None)
                 for n, stack in enumerate(ranked_fonts, 1)],
        "shadow": [{"name": "--shadow-1", "value": SHADOW_PLACEHOLDER, "placeholder": True}] if shadows else [],
    }


def to_css(built: dict, font_faces: str = "") -> str:
    lines = ["/* Generated by sekure ui tokens from a numbers-only capture. Use these through var(); do not add",
             "   literal colours, spacing or font sizes elsewhere. --shadow-* is a neutral placeholder."]
    for font in built["font"]:
        if font["family"]:
            lines.append(f"   {font['name']}: {font['family']} ({font['licence']}, {font['reason']}; captured "
                         f"{', '.join(font['captured'])})." + (f" {font['note']}." if font.get("note") else "")
                         + (f" source {font['source']}" if font.get("source") else ""))
        else:
            lines.append(f"   {font['name']}: no free match for {', '.join(font['captured'])}; generic fallback.")
    lines[-1] += " */"
    if font_faces:
        lines.append(font_faces.rstrip("\n"))
    lines.append(":root {")
    for color in built["colors"]:
        lines.append(f"  {color['name']}: {color['value']}; /* {'+'.join(color['roles'])} {color['share']:.0%} */")
    for key in ("text", "space", "radius"):
        lines.extend(f"  {t['name']}: {t['value']}px;" for t in built[key])
    lines.extend(f"  {t['name']}: {t['value']};" for t in built["leading"])
    lines.extend(f"  {t['name']}: {t['value']};" for t in built["font"] + built["shadow"])
    lines.append("}")
    return "\n".join(lines) + "\n"


def fetch_fonts(built: dict, directory: Path, opener: fontlib.Opener | None = None) -> tuple[str, list[str]]:
    """Fetch each chosen free family once into <run>/fonts; returns @font-face rules and notes."""
    faces, notes = [], []
    for font in built["font"]:
        if not font["family"]:
            continue
        try:
            fetched = fontlib.fetch(font["family"], directory / "fonts", opener)
        except fontlib.FontError as exc:
            notes.append(f"{font['family']}: {exc}; the generic fallback will be used")
            continue
        font["files"] = [str(path) for _, path, _ in fetched]
        font["licence_file"] = str(fontlib.licence_path(font["family"], directory / "fonts"))
        font["licence_verified"] = fontlib.licence_status(font["family"], directory / "fonts")
        faces.append(fontlib.font_face_css(font["family"], fetched))
        note = f"{font['family']} ({font['licence']}): weights {', '.join(str(w) for w, _, _ in fetched)}"
        notes.append(note if font["licence_verified"] else note + "; licence text NOT verified: fetch it before shipping")
    _licence_record(built, directory / "fonts")
    return "".join(faces), notes


def _licence_record(built: dict, folder: Path) -> None:
    """fonts/LICENSE: every fetched family, its licence, where it came from, and the licence text itself."""
    parts = []
    for font in built["font"]:
        licence = Path(font.get("licence_file", ""))
        if not font.get("files") or not licence.is_file():
            continue
        parts.append(f"== {font['family']} ({font['licence']})\nsource: {font['source']}\n"
                     f"licence: {fontlib.licence_url(font['family'])}\n\n{licence.read_text(encoding='utf-8')}")
    if parts:
        (folder / "LICENSE").write_text("Fonts in this folder and their licences (written by sekure ui tokens).\n\n"
                                        + "\n\n".join(parts), encoding="utf-8")


def write_tokens(run_id: str, out_dir: Path | None = None, fetch: bool = False,
                 opener: fontlib.Opener | None = None, font: str | None = None) -> tuple[Path, list[str]]:
    """Write tokens.css/json into the run; with out_dir, also tokens.css there (through safe_write).
    With fetch, the chosen free fonts are downloaded once into the run and loaded by a local @font-face."""
    directory = run_dir(run_id)
    built = build(load_capture(run_id), font=font)
    faces, notes = fetch_fonts(built, directory, opener) if fetch else ("", [])
    css = to_css(built, faces)
    (directory / "tokens.json").write_text(json.dumps(built, indent=1, sort_keys=True), encoding="utf-8")
    (directory / "tokens.css").write_text(css, encoding="utf-8")
    if out_dir is None:
        return directory / "tokens.css", notes
    target = out_dir / "tokens.css"
    fsutil.safe_write(target, css, root=out_dir)
    return target, notes
