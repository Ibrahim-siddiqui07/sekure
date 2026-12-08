"""Pick a free font for a captured family and fetch it once into the run, so the master renders in a real face.

Never fetches the reference's own font files: only Google Fonts' copies of free (OFL or Apache) families.
"""
from __future__ import annotations

import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import css

CSS_API = "https://fonts.googleapis.com/css2?family={family}:wght@400;500;600;700&display=swap"
FONT_HOST = "https://fonts.gstatic.com/"
LATIN_RANGE = "U+0000-00FF"
# Google serves woff2 only to browsers it recognises; a generic Chrome UA, no identifying details.
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/130.0 Safari/537.36")
FETCH_TIMEOUT = 20.0
MAX_CSS_BYTES = 256 * 1024
MAX_FONT_BYTES = 2 * 1024 * 1024
SAFE_URL = re.compile(r"https://fonts\.gstatic\.com/[A-Za-z0-9/_.\-]{1,300}")
FONT_MAGIC = {b"wOF2": "woff2", b"wOFF": "woff", b"\x00\x01\x00\x00": "truetype", b"OTTO": "opentype",
              b"true": "truetype"}
GENERIC = frozenset({"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-sans-serif",
                     "ui-serif", "ui-monospace", "ui-rounded", "math", "emoji"})
# Metrics: canvas width of METRIC_SAMPLE at 1px (em units), x-height and cap height per em, weight 400.
# Measured in Chrome from Google Fonts on 2026-12-08. The sample string is Sekure's own, never page text.
METRIC_SAMPLE = "Sekure 0123456789 Hamburgefonstiv"
MEASURE_PX = 96
# Thickness of one font style, measured on Sekure's own string: [web font matched, advance (em), ink density
# (inked pixels / advance x size), stem (median inked run at half x-height, em)]. Shared by the capture script and
# the free-font table measurement, so both sides use exactly the same numbers.
MEASURE_JS = r"""const sekureMeasure = async (fam, weight, italic, sample) => {
  const SIZE = __PX__;
  const font = `${italic ? 'italic ' : ''}${weight} ${SIZE}px ${fam}`;
  let wf = 0;
  try { wf = (await document.fonts.load(font, sample)).length > 0 ? 1 : 0; } catch (e) { wf = 0; }
  const c = document.createElement('canvas');
  const x = c.getContext('2d', {willReadFrequently: true});
  x.font = font;
  const adv = x.measureText(sample).width, xh = x.measureText('x').actualBoundingBoxAscent;
  c.width = Math.max(1, Math.ceil(adv) + 16); c.height = Math.ceil(SIZE * 1.6);
  x.font = font; x.letterSpacing = '0px'; x.textBaseline = 'alphabetic'; x.fillStyle = '#000';
  const base = Math.round(SIZE * 1.2);
  x.fillText(sample, 8, base);
  const d = x.getImageData(0, 0, c.width, c.height).data;
  let inked = 0;
  for (let k = 3; k < d.length; k += 4) if (d[k] >= 128) inked++;
  const row = Math.max(0, Math.min(c.height - 1, base - Math.round(xh / 2)));
  const runs = []; let run = 0;
  for (let px = 0; px < c.width; px++) {
    if (d[(row * c.width + px) * 4 + 3] >= 128) run++; else if (run) { runs.push(run); run = 0; }
  }
  if (run) runs.push(run);
  runs.sort((a, b) => a - b);
  const stem = runs.length ? runs[runs.length >> 1] : 0;
  const r4 = (v) => Number.isFinite(v) ? Math.round(v * 10000) / 10000 : 0;
  return [wf, r4(adv / SIZE), r4(adv > 0 ? inked / (adv * SIZE) : 0), r4(stem / SIZE)];
};""".replace("__PX__", str(MEASURE_PX))
FREE_FONTS: dict[str, tuple[str, str, tuple[float, float, float]]] = {
    "Archivo": ("OFL-1.1", "sans-serif", (16.868, 0.526, 0.686)),
    "Arimo": ("Apache-2.0", "sans-serif", (16.845, 0.528, 0.688)),
    "Barlow": ("OFL-1.1", "sans-serif", (15.926, 0.506, 0.7)),
    "Bricolage Grotesque": ("OFL-1.1", "sans-serif", (17.62, 0.517, 0.66)),
    "Cal Sans": ("OFL-1.1", "sans-serif", (16.389, 0.52, 0.7)),
    "Cousine": ("Apache-2.0", "monospace", (19.803, 0.528, 0.659)),
    "DM Sans": ("OFL-1.1", "sans-serif", (17.287, 0.504, 0.7)),
    "EB Garamond": ("OFL-1.1", "serif", (14.599, 0.405, 0.653)),
    "Figtree": ("OFL-1.1", "sans-serif", (17.044, 0.5, 0.7)),
    "Fira Code": ("OFL-1.1", "monospace", (19.8, 0.526, 0.688)),
    "Fraunces": ("OFL-1.1", "serif", (17.667, 0.47, 0.7)),
    "Geist": ("OFL-1.1", "sans-serif", (17.328, 0.53, 0.71)),
    "Geist Mono": ("OFL-1.1", "monospace", (19.8, 0.53, 0.71)),
    "Gelasio": ("OFL-1.1", "serif", (16.768, 0.485, 0.693)),
    "Hanken Grotesk": ("OFL-1.1", "sans-serif", (16.809, 0.493, 0.697)),
    "IBM Plex Mono": ("OFL-1.1", "monospace", (19.8, 0.516, 0.698)),
    "IBM Plex Sans": ("OFL-1.1", "sans-serif", (17.296, 0.516, 0.698)),
    "Instrument Sans": ("OFL-1.1", "sans-serif", (17.286, 0.51, 0.72)),
    "Instrument Serif": ("OFL-1.1", "serif", (12.416, 0.51, 0.72)),
    "Inter": ("OFL-1.1", "sans-serif", (17.916, 0.546, 0.728)),
    "JetBrains Mono": ("OFL-1.1", "monospace", (19.8, 0.55, 0.73)),
    "Jost": ("OFL-1.1", "sans-serif", (16.18, 0.46, 0.7)),
    "Karla": ("OFL-1.1", "sans-serif", (17.061, 0.479, 0.628)),
    "Lato": ("OFL-1.1", "sans-serif", (16.908, 0.507, 0.717)),
    "Lexend": ("OFL-1.1", "sans-serif", (17.956, 0.525, 0.7)),
    "Libre Baskerville": ("OFL-1.1", "serif", (19.097, 0.53, 0.77)),
    "Lora": ("OFL-1.1", "serif", (17.093, 0.5, 0.7)),
    "Manrope": ("OFL-1.1", "sans-serif", (17.217, 0.54, 0.72)),
    "Merriweather": ("OFL-1.1", "serif", (17.772, 0.555, 0.743)),
    "Montserrat": ("OFL-1.1", "sans-serif", (18.622, 0.525, 0.7)),
    "Mulish": ("OFL-1.1", "sans-serif", (17.698, 0.502, 0.705)),
    "Newsreader": ("OFL-1.1", "serif", (16.478, 0.44, 0.676)),
    "Noto Sans": ("OFL-1.1", "sans-serif", (17.687, 0.536, 0.714)),
    "Noto Serif": ("OFL-1.1", "serif", (17.802, 0.536, 0.714)),
    "Nunito Sans": ("OFL-1.1", "sans-serif", (17.383, 0.486, 0.705)),
    "Onest": ("OFL-1.1", "sans-serif", (17.586, 0.527, 0.707)),
    "Open Sans": ("OFL-1.1", "sans-serif", (17.549, 0.535, 0.714)),
    "Outfit": ("OFL-1.1", "sans-serif", (16.505, 0.475, 0.694)),
    "Playfair Display": ("OFL-1.1", "serif", (16.161, 0.515, 0.708)),
    "Plus Jakarta Sans": ("OFL-1.1", "sans-serif", (17.903, 0.536, 0.745)),
    "Poppins": ("OFL-1.1", "sans-serif", (18.385, 0.548, 0.697)),
    "Raleway": ("OFL-1.1", "sans-serif", (17.258, 0.521, 0.71)),
    "Roboto": ("Apache-2.0", "sans-serif", (16.868, 0.528, 0.711)),
    "Roboto Mono": ("Apache-2.0", "monospace", (19.803, 0.528, 0.711)),
    "Rubik": ("OFL-1.1", "sans-serif", (17.623, 0.52, 0.7)),
    "Schibsted Grotesk": ("OFL-1.1", "sans-serif", (17.308, 0.527, 0.703)),
    "Sora": ("OFL-1.1", "sans-serif", (19.032, 0.534, 0.73)),
    "Source Code Pro": ("OFL-1.1", "monospace", (19.8, 0.486, 0.656)),
    "Source Sans 3": ("OFL-1.1", "sans-serif", (15.482, 0.486, 0.656)),
    "Source Serif 4": ("OFL-1.1", "serif", (17.357, 0.492, 0.67)),
    "Space Grotesk": ("OFL-1.1", "sans-serif", (18.028, 0.489, 0.7)),
    "Space Mono": ("OFL-1.1", "monospace", (20.196, 0.496, 0.7)),
    "Tinos": ("Apache-2.0", "serif", (15.257, 0.459, 0.655)),
    "Urbanist": ("OFL-1.1", "sans-serif", (16.177, 0.502, 0.7)),
    "Work Sans": ("OFL-1.1", "sans-serif", (18.104, 0.5, 0.66)),
}
# Common commercial families -> a free look-alike. Keys are normalised names (see `key`).
LOOKALIKES = {
    "helvetica": "Arimo", "helveticaneue": "Inter", "arial": "Arimo", "sfpro": "Inter", "sfprodisplay": "Inter",
    "sfprotext": "Inter", "applesystem": "Inter", "blinkmacsystemfont": "Inter", "segoeui": "Open Sans",
    "circular": "DM Sans", "circularxx": "DM Sans", "circularstd": "DM Sans", "graphik": "Inter", "gtamerica": "Inter",
    "gtwalsheim": "Figtree", "proximanova": "Montserrat", "avenir": "Nunito Sans", "avenirnext": "Nunito Sans",
    "futura": "Jost", "gotham": "Montserrat", "aeonik": "Manrope", "matter": "Figtree", "suisseintl": "Inter",
    "neuemontreal": "Hanken Grotesk", "basiergrotesk": "Hanken Grotesk", "sohne": "Inter", "akzidenzgrotesk": "Arimo",
    "timesnewroman": "Tinos", "times": "Tinos", "georgia": "Gelasio", "tiempos": "Source Serif 4",
    "tiemposheadline": "Playfair Display", "couriernew": "Cousine", "courier": "Cousine", "menlo": "JetBrains Mono",
    "monaco": "JetBrains Mono", "sfmono": "JetBrains Mono", "consolas": "JetBrains Mono", "berkeleymono": "JetBrains Mono",
}
_BY_KEY = {re.sub(r"[^a-z0-9]", "", name.lower()): name for name in FREE_FONTS}

Opener = Callable[[str, float, int], bytes]


class FontError(RuntimeError):
    """The free font could not be fetched; the master falls back to the generic stack."""


@dataclass(frozen=True)
class Choice:
    family: str | None
    licence: str
    category: str
    reason: str          # free | lookalike | metrics | none
    captured: tuple[str, ...]


def key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _category(stack: list[str]) -> str:
    for name in stack:
        if name in ("serif", "ui-serif"):
            return "serif"
        if name in ("monospace", "ui-monospace"):
            return "monospace"
    return "sans-serif"


def choose(stack: list[str], metrics: list[float] | None = None) -> Choice:
    """A free family for a captured stack: the family itself if free, a known look-alike, or the nearest by metrics."""
    captured = tuple(stack)
    category = _category(stack)
    for name in stack:
        if name in GENERIC:
            continue
        free = _BY_KEY.get(key(name))
        if free:
            licence, cat, _ = FREE_FONTS[free]
            return Choice(free, licence, cat, "free", captured)
        alike = LOOKALIKES.get(key(name))
        if alike:
            licence, cat, _ = FREE_FONTS[alike]
            return Choice(alike, licence, cat, "lookalike", captured)
    named = [n for n in stack if n not in GENERIC]
    if metrics and len(metrics) == 3 and all(m > 0 for m in metrics) and named:
        width, x_height, _cap = metrics
        pool = [(name, data) for name, data in FREE_FONTS.items() if data[1] == category]
        best = min(pool, key=lambda item: (abs(item[1][2][0] - width) / width + abs(item[1][2][1] - x_height) / x_height,
                                           item[0]))
        return Choice(best[0], best[1][0], category, "metrics", captured)
    return Choice(None, "", category, "none", captured)


def _open(url: str, timeout: float, limit: int) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https hosts only
            data = response.read(limit + 1)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise FontError(f"could not fetch {url.split('?')[0]}: {exc}") from exc
    if len(data) > limit:
        raise FontError(f"{url.split('?')[0]} is larger than {limit} bytes")
    return data


def latin_faces(stylesheet: str) -> list[tuple[int, str]]:
    """(weight, url) of each @font-face block covering Basic Latin, from Google's CSS (untrusted input)."""
    faces: list[tuple[int, str]] = []
    for block in stylesheet.split("@font-face")[1:]:
        if LATIN_RANGE not in block:
            continue
        tokens = [t for t in css.tokenize(block) if t.kind != "ws"]
        weight, url = 400, None
        for index, tok in enumerate(tokens):
            if tok.kind == "ident" and tok.value.lower() == "font-weight" and index + 2 < len(tokens) \
                    and tokens[index + 2].kind == "number":
                weight = int(tokens[index + 2].number)
            if tok.kind == "url" and url is None:
                url = tok.value.strip()
        if url and SAFE_URL.fullmatch(url) and 100 <= weight <= 900 and weight not in {w for w, _ in faces}:
            faces.append((weight, url))
    return sorted(faces)


def slug(family: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", family.lower()).strip("-")


def fetch(family: str, dest: Path, opener: Opener | None = None) -> list[tuple[int, Path, str]]:
    """Download the Latin faces of a free family into dest (once; later calls reuse the files)."""
    if family not in FREE_FONTS:
        raise FontError(f"{family} is not in the free font table")
    opener = opener or _open
    dest.mkdir(parents=True, exist_ok=True)
    own = re.compile(rf"{re.escape(slug(family))}-(\d{{3}})\.(woff2|woff|ttf|otf)")
    cached = [(int(m.group(1)), p) for p in sorted(dest.iterdir()) if (m := own.fullmatch(p.name))]
    if cached:
        return [(weight, p, FONT_MAGIC.get(p.read_bytes()[:4], "woff2")) for weight, p in cached]
    sheet = opener(CSS_API.format(family=family.replace(" ", "+")), FETCH_TIMEOUT, MAX_CSS_BYTES)
    faces = latin_faces(sheet.decode("utf-8", errors="replace"))
    if not faces:
        raise FontError(f"no Latin faces for {family}")
    out = []
    for weight, url in faces:
        data = opener(url, FETCH_TIMEOUT, MAX_FONT_BYTES)
        kind = FONT_MAGIC.get(data[:4])
        if kind is None:
            raise FontError(f"{family} {weight}: not a font file")
        ext = {"truetype": "ttf", "opentype": "otf"}.get(kind, kind)
        path = dest / f"{slug(family)}-{weight}.{ext}"
        path.write_bytes(data)
        out.append((weight, path, kind))
    return out


def font_face_css(family: str, faces: list[tuple[int, Path, str]]) -> str:
    return "".join(f'@font-face {{ font-family: "{family}"; font-style: normal; font-weight: {weight}; '
                   f'font-display: block; src: url("{path.resolve().as_uri()}") format("{kind}"); }}\n'
                   for weight, path, kind in faces)
