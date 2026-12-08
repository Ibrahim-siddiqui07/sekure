"""Pick a free font for a captured family and fetch it once into the run, so the master renders in a real face.

Never fetches the reference site's own font files. Sources: Google Fonts' copies of free (OFL or Apache) families,
and a bundled allow-list of official open-licence releases (OFFICIAL), pinned to a commit, whose licence file is
fetched and verified before any font file. No URL is ever taken from the page or searched for at runtime.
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
MAX_LICENCE_BYTES = 64 * 1024
# Google serves either static paths or dynamic "kit" URLs (/l/font?kit=...&skey=...&v=...); both stay on its host.
SAFE_URL = re.compile(r"https://fonts\.gstatic\.com/(?!.*\.\.)[A-Za-z0-9/_.\-]{1,300}(\?[A-Za-z0-9_.\-=&]{1,300})?")
FONT_MAGIC = {b"wOF2": "woff2", b"wOFF": "woff", b"\x00\x01\x00\x00": "truetype", b"OTTO": "opentype",
              b"true": "truetype"}
GENERIC = frozenset({"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-sans-serif",
                     "ui-serif", "ui-monospace", "ui-rounded", "math", "emoji"})
# Metrics: canvas width of METRIC_SAMPLE at 1px (em units), x-height and cap height per em, weight 400.
# Measured in Chrome from Google Fonts on 2026-12-08 (86 families; 31 added in UI-2, including condensed text cuts). The sample string is Sekure's own, never page text.
METRIC_SAMPLE = "Sekure 0123456789 Hamburgefonstiv"
MEASURE_PX = 192          # large, so a 1px stem step is about 5%, under the 6% thickness limit
# Thickness of one font style, measured on Sekure's own string: [web font matched, advance (em), ink density
# (inked pixels / advance x size), stem (mean of the median inked run on five rows across the x-height, em)]. Shared by the capture script and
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
  const medians = [];
  for (const f of [0.3, 0.4, 0.5, 0.6, 0.7]) {
    const row = Math.max(0, Math.min(c.height - 1, base - Math.round(xh * f)));
    const runs = []; let run = 0;
    for (let px = 0; px < c.width; px++) {
      if (d[(row * c.width + px) * 4 + 3] >= 128) run++; else if (run) { runs.push(run); run = 0; }
    }
    if (run) runs.push(run);
    runs.sort((a, b) => a - b);
    if (runs.length) medians.push(runs[runs.length >> 1]);
  }
  const stem = medians.length ? medians.reduce((a, b) => a + b, 0) / medians.length : 0;
  const r4 = (v) => Number.isFinite(v) ? Math.round(v * 10000) / 10000 : 0;
  return [wf, r4(adv / SIZE), r4(adv > 0 ? inked / (adv * SIZE) : 0), r4(stem / SIZE)];
};""".replace("__PX__", str(MEASURE_PX))
FREE_FONTS: dict[str, tuple[str, str, tuple[float, float, float]]] = {
    "Archivo": ("OFL-1.1", "sans-serif", (16.868, 0.526, 0.686)),
    "Arimo": ("OFL-1.1", "sans-serif", (16.845, 0.528, 0.688)),
    "Barlow": ("OFL-1.1", "sans-serif", (15.926, 0.506, 0.7)),
    "Bricolage Grotesque": ("OFL-1.1", "sans-serif", (17.62, 0.517, 0.66)),
    "Cousine": ("OFL-1.1", "monospace", (19.803, 0.528, 0.659)),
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
    "Roboto": ("OFL-1.1", "sans-serif", (16.868, 0.528, 0.711)),
    "Roboto Mono": ("OFL-1.1", "monospace", (19.803, 0.528, 0.711)),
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
    "Inter Tight": ("OFL-1.1", "sans-serif", (16.308, 0.546, 0.728)),
    "Roboto Condensed": ("OFL-1.1", "sans-serif", (14.879, 0.528, 0.711)),
    "Archivo Narrow": ("OFL-1.1", "sans-serif", (13.858, 0.526, 0.686)),
    "Barlow Semi Condensed": ("OFL-1.1", "sans-serif", (14.22, 0.506, 0.7)),
    "Sofia Sans": ("OFL-1.1", "sans-serif", (16.309, 0.488, 0.655)),
    "Sofia Sans Semi Condensed": ("OFL-1.1", "sans-serif", (15.513, 0.487, 0.655)),
    "IBM Plex Sans Condensed": ("OFL-1.1", "sans-serif", (15.61, 0.516, 0.698)),
    "Albert Sans": ("OFL-1.1", "sans-serif", (17.388, 0.5, 0.7)),
    "Be Vietnam Pro": ("OFL-1.1", "sans-serif", (18.439, 0.53, 0.74)),
    "Public Sans": ("OFL-1.1", "sans-serif", (17.815, 0.517, 0.723)),
    "Red Hat Text": ("OFL-1.1", "sans-serif", (16.979, 0.488, 0.7)),
    "Red Hat Display": ("OFL-1.1", "sans-serif", (16.863, 0.501, 0.7)),
    "Golos Text": ("OFL-1.1", "sans-serif", (17.983, 0.53, 0.7)),
    "Rethink Sans": ("OFL-1.1", "sans-serif", (17.574, 0.496, 0.7)),
    "Nunito": ("OFL-1.1", "sans-serif", (17.388, 0.493, 0.712)),
    "Libre Franklin": ("OFL-1.1", "sans-serif", (18.139, 0.53, 0.742)),
    "Fira Sans": ("OFL-1.1", "sans-serif", (16.346, 0.527, 0.689)),
    "Fira Sans Condensed": ("OFL-1.1", "sans-serif", (14.798, 0.526, 0.688)),
    "PT Sans": ("OFL-1.1", "sans-serif", (16.234, 0.5, 0.7)),
    "Asap": ("OFL-1.1", "sans-serif", (16.441, 0.525, 0.702)),
    "Asap Condensed": ("OFL-1.1", "sans-serif", (13.886, 0.525, 0.702)),
    "Overpass": ("OFL-1.1", "sans-serif", (16.94, 0.511, 0.7)),
    "Heebo": ("OFL-1.1", "sans-serif", (16.896, 0.528, 0.711)),
    "Assistant": ("OFL-1.1", "sans-serif", (15.309, 0.485, 0.657)),
    "Hind": ("OFL-1.1", "sans-serif", (15.705, 0.508, 0.674)),
    "Mona Sans": ("OFL-1.1", "sans-serif", (17.579, 0.525, 0.729)),
    "Hubot Sans": ("OFL-1.1", "sans-serif", (17.72, 0.525, 0.729)),
    "Funnel Sans": ("OFL-1.1", "sans-serif", (16.888, 0.5, 0.675)),
    "Host Grotesk": ("OFL-1.1", "sans-serif", (18.013, 0.496, 0.7)),
    "Wix Madefor Text": ("OFL-1.1", "sans-serif", (17.755, 0.492, 0.715)),
    "Afacad": ("OFL-1.1", "sans-serif", (15.132, 0.417, 0.625)),
}
# Thickness per weight, measured with MEASURE_JS in Chrome (2026-12-08): weight -> (advance em, ink, stem em).
# Weights a family lacks are what the browser renders for them (nearest face or synthetic bold), as in a master.
MEASURED: dict[str, dict[int, tuple[float, float, float]]] = {
    "Archivo": {400: (16.8662, 0.2366, 0.0938), 500: (17.1094, 0.2646, 0.1094), 600: (17.383, 0.2963, 0.1281), 700: (17.9885, 0.3167, 0.1458)},
    "Arimo": {400: (16.8447, 0.2238, 0.0938), 500: (17.1217, 0.2519, 0.1094), 600: (17.3988, 0.2788, 0.126), 700: (17.6758, 0.3031, 0.1427)},
    "Barlow": {400: (15.926, 0.1907, 0.075), 500: (16.105, 0.2454, 0.1), 600: (16.258, 0.2857, 0.1219), 700: (16.45, 0.3322, 0.1479)},
    "Bricolage Grotesque": {400: (17.624, 0.2223, 0.0958), 500: (17.883, 0.2529, 0.1146), 600: (18.142, 0.2815, 0.1313), 700: (18.401, 0.3092, 0.149)},
    "Cousine": {400: (19.8032, 0.1923, 0.0938), 500: (19.8032, 0.1923, 0.0938), 600: (19.8032, 0.2702, 0.1438), 700: (19.8032, 0.2702, 0.1438)},
    "DM Sans": {400: (17.287, 0.2132, 0.0885), 500: (17.5868, 0.2412, 0.1052), 600: (17.9619, 0.2737, 0.126), 700: (18.2431, 0.2958, 0.1417)},
    "EB Garamond": {400: (14.599, 0.1667, 0.0729), 500: (15.0841, 0.1951, 0.0958), 600: (15.5191, 0.2188, 0.1146), 700: (15.9709, 0.2428, 0.1354)},
    "Figtree": {400: (17.0407, 0.2112, 0.0875), 500: (17.1658, 0.2397, 0.1021), 600: (17.3152, 0.2722, 0.1219), 700: (17.4923, 0.3083, 0.1438)},
    "Fira Code": {400: (19.7997, 0.183, 0.0885), 500: (19.7997, 0.2306, 0.1146), 600: (19.7997, 0.2639, 0.1354), 700: (19.7997, 0.3072, 0.1625)},
    "Fraunces": {400: (17.6698, 0.2202, 0.1094), 500: (18.0022, 0.2468, 0.1271), 600: (18.3347, 0.273, 0.1458), 700: (18.9999, 0.3214, 0.1813)},
    "Geist": {400: (17.328, 0.23, 0.0927), 500: (17.7464, 0.2672, 0.1135), 600: (18.1649, 0.3008, 0.1365), 700: (18.5832, 0.331, 0.1573)},
    "Geist Mono": {400: (19.8, 0.2106, 0.0917), 500: (19.7997, 0.2424, 0.1094), 600: (19.7997, 0.2721, 0.126), 700: (19.7997, 0.301, 0.1448)},
    "Gelasio": {400: (16.7676, 0.2152, 0.0979), 500: (17.2631, 0.2274, 0.1094), 600: (18.6048, 0.2578, 0.1406), 700: (19.4102, 0.2748, 0.1615)},
    "Hanken Grotesk": {400: (16.809, 0.2123, 0.0906), 500: (16.8934, 0.2392, 0.1042), 600: (16.9778, 0.2645, 0.1177), 700: (17.0622, 0.2887, 0.1323)},
    "IBM Plex Mono": {400: (19.8, 0.1885, 0.0844), 500: (19.8, 0.2388, 0.1146), 600: (19.8, 0.2698, 0.1344), 700: (19.8, 0.3017, 0.151)},
    "IBM Plex Sans": {400: (17.296, 0.2038, 0.0844), 500: (17.5501, 0.2578, 0.1146), 600: (17.7155, 0.2908, 0.1333), 700: (17.891, 0.3244, 0.1531)},
    "Instrument Sans": {400: (17.286, 0.2138, 0.0854), 500: (17.4943, 0.2578, 0.1115), 600: (17.7027, 0.2997, 0.1354), 700: (17.911, 0.339, 0.1604)},
    "Instrument Serif": {400: (12.416, 0.1966, 0.0719), 500: (12.416, 0.1966, 0.0719), 600: (12.416, 0.2865, 0.0958), 700: (12.416, 0.2865, 0.0958)},
    "Inter": {400: (17.916, 0.2265, 0.0948), 500: (18.1488, 0.2613, 0.1146), 600: (18.3816, 0.2938, 0.1333), 700: (18.6145, 0.3251, 0.1531)},
    "JetBrains Mono": {400: (19.8, 0.2027, 0.0938), 500: (19.7997, 0.2355, 0.1104), 600: (19.7997, 0.2511, 0.1198), 700: (19.7997, 0.2658, 0.1281)},
    "Jost": {400: (16.18, 0.2088, 0.0875), 500: (17.0207, 0.257, 0.1188), 600: (17.6213, 0.2869, 0.1417), 700: (18.2698, 0.3173, 0.1646)},
    "Karla": {400: (17.061, 0.1906, 0.0833), 500: (17.4056, 0.2224, 0.101), 600: (17.6487, 0.2439, 0.1125), 700: (17.8717, 0.263, 0.125)},
    "Lato": {400: (16.908, 0.2141, 0.0938), 500: (16.908, 0.2141, 0.0938), 600: (17.1565, 0.2813, 0.1302), 700: (17.1565, 0.2813, 0.1302)},
    "Lexend": {400: (17.956, 0.2496, 0.1115), 500: (18.2998, 0.2826, 0.1323), 600: (18.6125, 0.3096, 0.151), 700: (18.9251, 0.3338, 0.1708)},
    "Libre Baskerville": {400: (19.097, 0.2242, 0.1063), 500: (19.4165, 0.2516, 0.124), 600: (19.5763, 0.2647, 0.1333), 700: (19.8, 0.2828, 0.1469)},
    "Lora": {400: (17.093, 0.2028, 0.0906), 500: (17.266, 0.237, 0.1094), 600: (17.439, 0.2696, 0.1292), 700: (17.612, 0.2998, 0.1458)},
    "Manrope": {400: (17.2193, 0.2063, 0.0802), 500: (17.5185, 0.2376, 0.0958), 600: (17.8177, 0.2673, 0.1125), 700: (18.1168, 0.2935, 0.1292)},
    "Merriweather": {400: (17.7719, 0.2516, 0.1094), 500: (17.8357, 0.2586, 0.1146), 600: (17.9634, 0.274, 0.125), 700: (18.276, 0.3096, 0.149)},
    "Montserrat": {400: (18.6253, 0.1785, 0.0781), 500: (18.881, 0.2291, 0.1021), 600: (19.1719, 0.2808, 0.1323), 700: (19.4777, 0.3295, 0.1677)},
    "Mulish": {400: (17.7005, 0.199, 0.0854), 500: (17.7945, 0.2177, 0.0948), 600: (17.8884, 0.2356, 0.1052), 700: (18.114, 0.2778, 0.1313)},
    "Newsreader": {400: (16.478, 0.1833, 0.0823), 500: (16.969, 0.2132, 0.1042), 600: (17.5189, 0.2435, 0.126), 700: (18.0689, 0.2726, 0.1521)},
    "Noto Sans": {400: (17.687, 0.2145, 0.0938), 500: (17.9078, 0.2479, 0.1115), 600: (18.1532, 0.2831, 0.1333), 700: (18.4353, 0.3194, 0.1563)},
    "Noto Serif": {400: (17.802, 0.2216, 0.099), 500: (18.0298, 0.2441, 0.1146), 600: (18.3146, 0.2711, 0.1354), 700: (18.628, 0.299, 0.1552)},
    "Nunito Sans": {400: (17.3811, 0.197, 0.0844), 500: (17.4806, 0.2159, 0.0938), 600: (17.5801, 0.2336, 0.1052), 700: (17.819, 0.2757, 0.1323)},
    "Onest": {400: (17.586, 0.2234, 0.0906), 500: (17.709, 0.26, 0.1115), 600: (17.832, 0.2939, 0.1302), 700: (17.955, 0.3282, 0.15)},
    "Open Sans": {400: (17.5493, 0.2018, 0.0875), 500: (17.7672, 0.2339, 0.1042), 600: (17.9851, 0.2637, 0.1198), 700: (18.4209, 0.3185, 0.1552)},
    "Outfit": {400: (16.4955, 0.228, 0.0969), 500: (16.567, 0.2694, 0.1198), 600: (16.8505, 0.3034, 0.1406), 700: (17.134, 0.3355, 0.1615)},
    "Playfair Display": {400: (16.161, 0.186, 0.0938), 500: (16.414, 0.2118, 0.1094), 600: (16.667, 0.2372, 0.1302), 700: (16.92, 0.2622, 0.1458)},
    "Plus Jakarta Sans": {400: (17.903, 0.2032, 0.0833), 500: (18.025, 0.2429, 0.1021), 600: (18.147, 0.2781, 0.1219), 700: (18.269, 0.3129, 0.1438)},
    "Poppins": {400: (18.385, 0.2278, 0.0969), 500: (18.661, 0.2701, 0.1198), 600: (18.846, 0.3169, 0.15), 700: (19.058, 0.3659, 0.1823)},
    "Raleway": {400: (17.2576, 0.1788, 0.0729), 500: (17.491, 0.2198, 0.0938), 600: (17.6987, 0.2619, 0.1156), 700: (17.9253, 0.3033, 0.1406)},
    "Roboto": {400: (16.8677, 0.2272, 0.0938), 500: (17.0415, 0.2775, 0.1219), 600: (17.1149, 0.2981, 0.1344), 700: (17.1883, 0.3174, 0.1458)},
    "Roboto Mono": {400: (19.8032, 0.1982, 0.0938), 500: (19.8032, 0.2431, 0.1198), 600: (19.8032, 0.2593, 0.1302), 700: (19.8032, 0.2748, 0.1406)},
    "Rubik": {400: (17.6229, 0.2338, 0.1), 500: (18.3384, 0.2968, 0.1427), 600: (18.6859, 0.3244, 0.1635), 700: (19.0537, 0.3512, 0.1844)},
    "Schibsted Grotesk": {400: (17.3076, 0.221, 0.0938), 500: (17.5792, 0.2516, 0.1104), 600: (17.9224, 0.2872, 0.1313), 700: (18.3084, 0.3248, 0.1563)},
    "Sora": {400: (19.032, 0.2303, 0.101), 500: (19.1973, 0.2707, 0.1229), 600: (19.3625, 0.3099, 0.1458), 700: (19.5277, 0.3474, 0.1667)},
    "Source Code Pro": {400: (19.7997, 0.1704, 0.0875), 500: (19.7997, 0.1971, 0.1021), 600: (19.7997, 0.2226, 0.1198), 700: (19.7997, 0.2701, 0.151)},
    "Source Sans 3": {400: (15.4819, 0.2029, 0.0844), 500: (15.7289, 0.2331, 0.1042), 600: (15.9674, 0.2606, 0.1198), 700: (16.4358, 0.3081, 0.151)},
    "Source Serif 4": {400: (17.357, 0.21, 0.0958), 500: (17.5508, 0.2324, 0.1125), 600: (17.7448, 0.2545, 0.1302), 700: (18.1888, 0.301, 0.1677)},
    "Space Grotesk": {400: (18.0279, 0.2058, 0.0865), 500: (18.0589, 0.254, 0.1115), 600: (18.074, 0.2756, 0.1229), 700: (18.089, 0.2979, 0.1333)},
    "Space Mono": {400: (20.196, 0.1954, 0.0885), 500: (20.196, 0.1954, 0.0885), 600: (20.196, 0.2857, 0.1385), 700: (20.196, 0.2857, 0.1385)},
    "Tinos": {400: (15.2573, 0.1927, 0.0865), 500: (15.2573, 0.1927, 0.0865), 600: (15.9819, 0.2708, 0.1438), 700: (15.9819, 0.2708, 0.1438)},
    "Urbanist": {400: (16.177, 0.1992, 0.076), 500: (16.3387, 0.229, 0.0917), 600: (16.5696, 0.2684, 0.1135), 700: (16.7776, 0.3011, 0.1354)},
    "Work Sans": {400: (18.104, 0.1957, 0.0833), 500: (18.2131, 0.2399, 0.1115), 600: (18.3344, 0.2865, 0.1406), 700: (18.4661, 0.3329, 0.175)},
    "Inter Tight": {400: (16.3081, 0.2379, 0.0896), 500: (16.7495, 0.2797, 0.1115), 600: (17.191, 0.3175, 0.1365), 700: (17.6323, 0.3514, 0.1594)},
    "Roboto Condensed": {400: (14.8789, 0.2344, 0.0885), 500: (15.0538, 0.2894, 0.1198), 600: (15.1276, 0.3106, 0.1302), 700: (15.2014, 0.3322, 0.1406)},
    "Archivo Narrow": {400: (13.858, 0.2496, 0.0885), 500: (14.0588, 0.2749, 0.099), 600: (14.2764, 0.3003, 0.1125), 700: (14.494, 0.3235, 0.125)},
    "Barlow Semi Condensed": {400: (14.22, 0.2044, 0.074), 500: (14.474, 0.2606, 0.099), 600: (14.667, 0.3026, 0.1198), 700: (14.933, 0.3497, 0.1458)},
    "Sofia Sans": {400: (16.309, 0.2169, 0.0885), 500: (16.4151, 0.2368, 0.099), 600: (16.4682, 0.2471, 0.1042), 700: (16.6591, 0.2789, 0.1219)},
    "Sofia Sans Semi Condensed": {400: (15.513, 0.2122, 0.0833), 500: (15.6421, 0.2343, 0.0938), 600: (15.7125, 0.2462, 0.1), 700: (15.9121, 0.2777, 0.1156)},
    "IBM Plex Sans Condensed": {400: (15.61, 0.2076, 0.0802), 500: (15.853, 0.2612, 0.1083), 600: (16.015, 0.2957, 0.126), 700: (16.174, 0.33, 0.1458)},
    "Albert Sans": {400: (17.388, 0.1953, 0.0844), 500: (17.4481, 0.2331, 0.1063), 600: (17.5097, 0.2668, 0.1229), 700: (17.5746, 0.294, 0.1427)},
    "Be Vietnam Pro": {400: (18.439, 0.2348, 0.101), 500: (18.682, 0.2679, 0.1208), 600: (18.925, 0.2988, 0.1396), 700: (19.18, 0.3277, 0.1594)},
    "Public Sans": {400: (17.8148, 0.227, 0.0969), 500: (17.987, 0.2526, 0.1094), 600: (18.1591, 0.2772, 0.125), 700: (18.4461, 0.3151, 0.151)},
    "Red Hat Text": {400: (16.979, 0.1831, 0.0781), 500: (17.3619, 0.2254, 0.1), 600: (17.9061, 0.2785, 0.1313), 700: (18.541, 0.3359, 0.1698)},
    "Red Hat Display": {400: (16.863, 0.1917, 0.0781), 500: (17.0752, 0.2164, 0.0906), 600: (17.3325, 0.2439, 0.1052), 700: (17.6282, 0.2755, 0.1219)},
    "Golos Text": {400: (17.983, 0.2259, 0.0958), 500: (18.085, 0.273, 0.1188), 600: (18.2065, 0.3157, 0.1448), 700: (18.368, 0.3564, 0.1677)},
    "Rethink Sans": {400: (17.574, 0.2088, 0.0885), 500: (17.3195, 0.2563, 0.1115), 600: (17.2347, 0.2711, 0.1177), 700: (17.065, 0.3012, 0.1333)},
    "Nunito": {400: (17.3881, 0.1964, 0.0844), 500: (17.4895, 0.2155, 0.0948), 600: (17.5908, 0.2326, 0.1042), 700: (17.834, 0.2735, 0.1302)},
    "Libre Franklin": {400: (18.1389, 0.2131, 0.0896), 500: (18.3537, 0.2539, 0.1125), 600: (18.5882, 0.2953, 0.1375), 700: (18.8227, 0.3349, 0.1615)},
    "Fira Sans": {400: (16.346, 0.2244, 0.099), 500: (16.581, 0.2929, 0.1333), 600: (16.666, 0.3187, 0.1458), 700: (16.768, 0.3474, 0.1615)},
    "Fira Sans Condensed": {400: (14.798, 0.2316, 0.0938), 500: (15.075, 0.3035, 0.1302), 600: (15.177, 0.3301, 0.1417), 700: (15.29, 0.3595, 0.1583)},
    "PT Sans": {400: (16.234, 0.2005, 0.0833), 500: (16.234, 0.2005, 0.0833), 600: (16.438, 0.2956, 0.1354), 700: (16.438, 0.2956, 0.1354)},
    "Asap": {400: (16.441, 0.2136, 0.0885), 500: (16.441, 0.2499, 0.1094), 600: (16.441, 0.2935, 0.1313), 700: (16.441, 0.333, 0.1563)},
    "Asap Condensed": {400: (13.886, 0.2366, 0.0885), 500: (13.886, 0.2762, 0.1094), 600: (13.886, 0.3238, 0.1302), 700: (13.886, 0.368, 0.1521)},
    "Overpass": {400: (16.94, 0.2175, 0.0938), 500: (17.1726, 0.2419, 0.1052), 600: (17.4052, 0.265, 0.1188), 700: (17.6378, 0.2866, 0.1323)},
    "Heebo": {400: (16.896, 0.2278, 0.0938), 500: (16.9921, 0.257, 0.1094), 600: (17.1096, 0.2917, 0.1302), 700: (17.2165, 0.3216, 0.1469)},
    "Assistant": {400: (15.3086, 0.184, 0.076), 500: (15.5169, 0.21, 0.0885), 600: (15.725, 0.2354, 0.1042), 700: (16.2455, 0.2936, 0.1406)},
    "Hind": {400: (15.705, 0.2058, 0.0844), 500: (15.938, 0.2426, 0.1052), 600: (16.206, 0.2819, 0.1271), 700: (16.513, 0.3229, 0.1531)},
    "Mona Sans": {400: (17.5793, 0.2093, 0.0854), 500: (17.8771, 0.2533, 0.1094), 600: (18.1748, 0.294, 0.1323), 700: (18.4726, 0.3312, 0.1552)},
    "Hubot Sans": {400: (17.72, 0.229, 0.0938), 500: (18.2457, 0.2758, 0.1198), 600: (18.7712, 0.3166, 0.1479), 700: (19.2968, 0.3547, 0.174)},
    "Funnel Sans": {400: (16.8883, 0.2231, 0.0948), 500: (16.995, 0.2611, 0.1156), 600: (17.0528, 0.2803, 0.126), 700: (17.1283, 0.3052, 0.1417)},
    "Host Grotesk": {400: (18.013, 0.2212, 0.0948), 500: (18.013, 0.2603, 0.1146), 600: (18.013, 0.2792, 0.126), 700: (18.013, 0.2968, 0.1375)},
    "Wix Madefor Text": {400: (17.755, 0.1939, 0.0844), 500: (17.974, 0.2356, 0.1063), 600: (18.1264, 0.2639, 0.1219), 700: (18.2788, 0.2909, 0.1396)},
    "Afacad": {400: (15.1319, 0.1829, 0.0823), 500: (15.0938, 0.2249, 0.1063), 600: (15.0747, 0.2461, 0.1177), 700: (15.0556, 0.2661, 0.1281)},
}
# ---------- official open-licence releases (allow-list) ----------
# repo -> (pinned commit, licence, licence file, folder of static woff2 files named <Stem>-<Regular|Medium|...>.woff2).
# A family here supersedes a Google Fonts entry of the same name: calcom/font's Cal Sans 2.020 has four real weights
# and every cut (display, Text, UI, Micro, A11y, Geo, ...), where Google serves an older single-weight display cut.
OFFICIAL_REPOS = {
    "calcom/font": ("5f316830c1292e726ed2d619621091bd174ea406", "OFL-1.1", "OFL.txt", "fonts/calsans-static-full/woff2"),
    "rsms/inter": ("353b61b9f4430d5f420d56605a6e7993e0941470", "OFL-1.1", "LICENSE.txt", "docs/font-files"),
}
WEIGHT_FILES = {400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold"}
# SHA-256 of every allow-listed file at the pinned commits above ("repo/path" -> hex); a download must match exactly.
# Regenerate with the commit: every licence and every TABLE_WEIGHTS file of every OFFICIAL family.
OFFICIAL_SHA256: dict[str, str] = {
    "calcom/font/OFL.txt":
        "c6bd569e2bb98d55fcdaeb53918c023741772ea882d470844195f858a41c5551",
    "calcom/font/fonts/calsans-static-full/woff2/CalSans-Bold.woff2":
        "e5a781c9ca70ba1e09cce17838ac1e3c764a268bc97342b6be0714200a49935b",
    "calcom/font/fonts/calsans-static-full/woff2/CalSans-Medium.woff2":
        "b5315ee2a90bb25fe82c9c9b8e258fc0d7be24e8ae002fc660e5b88f65770d7f",
    "calcom/font/fonts/calsans-static-full/woff2/CalSans-Regular.woff2":
        "18a505bea335a2d4e321eafb88b4ab7919df6db24b59876a3261e999dea33943",
    "calcom/font/fonts/calsans-static-full/woff2/CalSans-SemiBold.woff2":
        "59c0ae03a8f0d62f920986bf67fdc181bc283eba9f43e6542d05059a854d418d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11y-Bold.woff2":
        "c77b056d5929851f374138a99fc32f7d55583950086fe5b349149a91e869bfa7",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11y-Medium.woff2":
        "c96528db6da83764ba294f9a5936505a1026554f2d83e12f2fac4724eb6bc2d3",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11y-Regular.woff2":
        "e2e226efe88b2623f36fd5bf6cbd3d306d70e8555673c626122def2ad599e3db",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11y-SemiBold.woff2":
        "a5f9f2f030c15824e6acfa8c95c15aab9b9bf60bf8bc1b7886101564d841dae4",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11ySharp-Bold.woff2":
        "b97b19c298410337ce1ad8a57416f1b74d4f658aa5c18d816f62cc13ad8c5c24",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11ySharp-Medium.woff2":
        "38650cc8f88cc54e5616e195edfa7bafe594548f9630e06e2fa145abb01fc7ea",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11ySharp-Regular.woff2":
        "b8d0289e3c2e2e0fa1faaa06c52dd73da2488880a3b8a08203e90f4ae1b7f237",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11ySharp-SemiBold.woff2":
        "6436acaafbe0f273f9a3ed5a48b3043e957c1c17e6863483013154da792c625f",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11yTall-Bold.woff2":
        "1c16fbd7ac9063986ef908aaab814c78807391fd66095beb5d24cbaaa7c407d7",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11yTall-Medium.woff2":
        "0a9765e4c25bb4566f75207fe135f90baec415cea7314312d182e23f1db6c6a0",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11yTall-Regular.woff2":
        "07bc2619d615b5364f963e50f4070504863246d057b398150ee99a91cf87b251",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11yTall-SemiBold.woff2":
        "4d5c1fa157779977d93c551d35b7c640a20abc8c7041727789470f04d06d0640",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11yTallSharp-Bold.woff2":
        "4e2b275b8d55212845f086e4b617a6b19466f78a2ffce44fbb85e81483bfa631",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11yTallSharp-Medium.woff2":
        "062d86557ce5a5828f431a91a78859000bbc7a50735911622dbb04e0c5ce658a",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11yTallSharp-Regular.woff2":
        "aa72396ef2efce4b86516f0e28734189d1ef899535d464381b40b8a3943cb18d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansA11yTallSharp-SemiBold.woff2":
        "6e3b284c30e1d9288d21369582e3aa1f11e502aa2c75f5dc905e87cd0faf0f8d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeo-Bold.woff2":
        "ad5e53be3ed32f9bb1ebc74b8b9307baa24455da7c3e47d621fd6075dc23d2b1",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeo-Medium.woff2":
        "c57a0b2d782e7bc81478dbea13f6648806deac06957b6d42dc630f5e7f0ad850",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeo-Regular.woff2":
        "1ddc38740e9baee268a9bb4d510a6e443847a11d5c7dbc3a01a565a771ee5931",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeo-SemiBold.woff2":
        "bf768c0a56272e5f3fdcc79ad1ef91f91ee6e332743b04abaec879d6aa53857d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoSharp-Bold.woff2":
        "22a0d01727a98b0a69054482abef85e288ca3277c8aac7530a23c3c6f35b0a34",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoSharp-Medium.woff2":
        "949becba2f9e7132f01059f915cfcc282218fef19a7f00bca8940bfdb6e94e5d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoSharp-Regular.woff2":
        "2d8f34afb713fcc4305dd2ccb19ed5656021e1c0dca399d9d71329dbc0c3142b",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoSharp-SemiBold.woff2":
        "906fc20f8b3173f4236b1d786570fbc8819ce477baae5d64ca1f9e337c322629",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoTall-Bold.woff2":
        "3be01692d888a4a72dbf7cc8ab2fe9561682a5d98f983b67a499715ecbb8a82d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoTall-Medium.woff2":
        "68764800fe1a70eccf37be3cf6b33cb991dada5e3fa30dd4e11df3f94c00d5a8",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoTall-Regular.woff2":
        "ec59717949f519340b8dfb05e5e6fa2463ac2d83dfa94531a486b4c6cfe215d4",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoTall-SemiBold.woff2":
        "dbd3a5a2448c80ce7835b106862764297643b999e243b3cd5c523c46446874bb",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoTallSharp-Bold.woff2":
        "c66c934b38c46296a476d21becd3275b71ab61a571d3b2ed9df5e3ec49127501",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoTallSharp-Medium.woff2":
        "a28a92b31baa5e6b8a5ade8faa443d121d305a0426618b512e663d3f72249980",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoTallSharp-Regular.woff2":
        "6381564c08f7131fe2c34d005ea8e4617074064998673d0f028bd4663d07c597",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansGeoTallSharp-SemiBold.woff2":
        "d5dd1effeeeef536cac5dfce1c234b9210702f19b261753465cf33b9cf3e3460",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicro-Bold.woff2":
        "ee4d648efb1d936988a552b8ef5d6e43038b4433a5a4ca56f405384cb46f6c1f",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicro-Medium.woff2":
        "99796ff976ec69dc131f68d371eaff30fd01f6c89e92f192889462f0609505f7",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicro-Regular.woff2":
        "ddb55cdd38d3274f15cc1005da275aa19d48e8b1e7d9f5b8866aca63d749b3f8",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicro-SemiBold.woff2":
        "5d421a64f105d790371cd37b4faa81854a488b21ef2199d9aa6f18c6f3e4452a",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11y-Bold.woff2":
        "07acb67d5a3aea87ed14021d9ff5b857670d96b572f834721c2719fa2bdd4674",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11y-Medium.woff2":
        "4e655521c3df2d2aed6478f27190ce3ca0eaed1e99dc5108c0aaeeb004bad531",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11y-Regular.woff2":
        "6cb9e47094c2a95f8919d1e4a572d5cff4de69bb907b4d026f7f082398963d59",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11y-SemiBold.woff2":
        "c6c183553391b53b2fc117f805fe2cfb609d5e0b5b982cd31b234e1a9c4f1889",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11ySharp-Bold.woff2":
        "4107f740dcd4401e60754e33e2ab419931fd2dbf327f634d1d1928078a3d4b03",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11ySharp-Medium.woff2":
        "284ccf4696cca6f172788343a9354aa3fcf73f39f0db1a9c17427b26db6d2994",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11ySharp-Regular.woff2":
        "f86c17b7acd786e7940b7ac2428ac0b5b4252f6a2390b53c9e5050c87780cb64",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11ySharp-SemiBold.woff2":
        "35f37b1412ab637f3a0e5d4bb2b5f0444ae5d32d26e3c88aae281dd5bd7ec5b0",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11yTall-Bold.woff2":
        "c0510443852e77c121b53d5dad666e027860d28cc30c439728dc752a3ce0405f",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11yTall-Medium.woff2":
        "b05110e5ed9c2989deebda6de50a3cd3834aef46681ed03e7271c3fe5dcc66ce",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11yTall-Regular.woff2":
        "5800059d5e5700cd9129d2e5ac5185dbfc6bec85960d52fafb17c259219717a8",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11yTall-SemiBold.woff2":
        "28ba19c22fd32d455302f52d5a4ece5973cf69b0a5a16801ca3536bc483b9e15",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11yTallSharp-Bold.woff2":
        "9410887263a1f640505996fa6e57f34e82d935043d5a5e64595fa2d730c098b1",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11yTallSharp-Medium.woff2":
        "e36ab5ac3b37ec4388e2deabe7f04830b2eeae7aa81050d713f8826141b6bbbe",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11yTallSharp-Regular.woff2":
        "ec39b4d8956b787c6dff5d9a6b79680fdcb9b2e24859c36b5fb015528cc971a3",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroA11yTallSharp-SemiBold.woff2":
        "98f915f8a8dba36ce691da604bb36266fb16127bf3d549b17c091ca9e0b75f50",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeo-Bold.woff2":
        "5aa57d09d21147b5fddfe130b0d0a3cf4d4bfcce3a3d405ab407122e483cd82d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeo-Medium.woff2":
        "f4c05caeeee1489e4d0b19a8bb17587540bbd99d2330206d27a6b205b2e28f5e",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeo-Regular.woff2":
        "0a972bb99ff6aa020a832648681ebdffaf51078e21dd9daba32730ebf53487e3",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeo-SemiBold.woff2":
        "e368eaff84f65a315236a83b2f896c6abea4c82038fad69aced1a2ede31391ab",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoSharp-Bold.woff2":
        "0f57dc72a1d0c577c2d3292ca6a8ca7d43d127d65035474c58eaef81c23b5c5c",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoSharp-Medium.woff2":
        "f618639ad69117b5784a480992c0ebd86691009071caa79a93a283dd3664f83d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoSharp-Regular.woff2":
        "868dbab42d6489ed2098687183bd8ce45d106711c24dbf551aec94d79a8a197a",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoSharp-SemiBold.woff2":
        "ae1ecf3dafb7e7b43d8a876d80b300e3d172324c0fb51ab1cd6f31087d030881",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoTall-Bold.woff2":
        "4c0f1457c3357a2b7aa9f2b8b94b6db6487ce11bfa56751bc7352291373cc72b",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoTall-Medium.woff2":
        "8bd8127bb6c062e80e0e71b728385343197c51751a9caf134ee27836eabf1777",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoTall-Regular.woff2":
        "3a8a7c13ba8e9445b029cf440806ccb9f7032b562139d0f8c3b2a5ce69af1212",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoTall-SemiBold.woff2":
        "14b1bc25e244d2906a64962bced5a43c392ba362a926d3649f7e7f6d9ad60721",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoTallSharp-Bold.woff2":
        "88917cee8abd9b1fa8819562c884fdb3bfa8464a19b0c28f6fff0106c407d76d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoTallSharp-Medium.woff2":
        "b188d53191f9c87f1ea5c0b4b136617fb715bca3541f68465a549ea8d8a601d1",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoTallSharp-Regular.woff2":
        "438a2a5e280fd19086e74698ccdea1fca04fe166bb733235960f5b700c35a571",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroGeoTallSharp-SemiBold.woff2":
        "684f70057378da0ee9c8329b50441beb9491888a7836a41e8d53eeaa798eb492",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroSharp-Bold.woff2":
        "8a40b896321153fec7260b55b5afd86ef24db21cd708ab8d7f8c0c63f61cdbe7",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroSharp-Medium.woff2":
        "277467a2a7b93e369115fbdbb6d4614579462f465570b7ca29046acd6df9eb2e",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroSharp-Regular.woff2":
        "6cd98126249fdc00f6bda6bf813d047611a6d275eb1bc2a13eaec8ceea34312e",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroSharp-SemiBold.woff2":
        "50760899cad8093ec1f61e20fbbc4242960ff56b442111fb8a3bf53a255b641e",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroTall-Bold.woff2":
        "2dbd12409f799374c964bd58d19381b48db7a50508a5538744e42bf36ef7319e",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroTall-Medium.woff2":
        "e91cac750c9c1cc5cbd45df2d1b2224e8442ee76ed83f434230f5e91eb5fd3a4",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroTall-Regular.woff2":
        "402268cfd86f20b0d023e7fcea76789e5743221c50530eb58345a354e1e71f02",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroTall-SemiBold.woff2":
        "4e41342bd656b2f4ba0920112d1bedda700d470155a00b1319ccb57939f91ee4",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroTallSharp-Bold.woff2":
        "cf516e027909ab773ab3f889334f5735765fe5dcae5da0ecb690d2af4e5724d3",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroTallSharp-Medium.woff2":
        "e7ee84afc90ca4aed8eacb7e431ff79bc96101a10187a7557fd7f27b9b2ea815",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroTallSharp-Regular.woff2":
        "d6e1e611372c0ec1e8aaac5ed6f2d4874dfe1a6adafaf74c5cf745d6728672f8",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroTallSharp-SemiBold.woff2":
        "b9687d71c63ec107de031413b3ba96f7c08ce18621cb875e711d921d696d584d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUI-Bold.woff2":
        "b65569ab3d4e365a2178651c7aef17f09301b378b04a4656fcc88d29c264faf9",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUI-Medium.woff2":
        "5ab9995a7851d34d370d5a4160617475352c5a28d9c326e866bd5e64e323bc44",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUI-Regular.woff2":
        "3863902efd491ca7e97596c2e5beca4dcd4cdf1a5937951f53e80231411c08e5",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUI-SemiBold.woff2":
        "6e35a53c314d3d787495e04ba1378a662e2aa424591d5be0883785225857d4c7",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUISharp-Bold.woff2":
        "e6b49e63aa84134ef5bafd8dd94f99c362bc69a24d7fd38cf5556087752b07f5",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUISharp-Medium.woff2":
        "1c8a00ea830758c9bba91eb91637ffc47be042e2cf03f4fd9b408dbec8dd2d19",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUISharp-Regular.woff2":
        "3dc6b553d8f8895feba07defb481468f34dbc2517d7bf9cf97bbfd6b3506ff63",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUISharp-SemiBold.woff2":
        "270612fad78fde2857dffe67febd577b1c3bcceece21ef58ede96f20f9160de9",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUITall-Bold.woff2":
        "7d0a785253fd0ccd204f03d4f20ce746b6712b2cfcb140bf67dc0bcbff9b8edc",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUITall-Medium.woff2":
        "7fcdaba0d45633ef157448ea0c2828efb426aed160e6a805f2f090c46595fb01",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUITall-Regular.woff2":
        "712bf70eca173ddf900b92db47f4d05a2100cd08cdf89312764104ff3235e715",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUITall-SemiBold.woff2":
        "801ea647f14b63581dfee757bfcab8e5166b786bda1967e7522e82f1c7939b40",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUITallSharp-Bold.woff2":
        "23b5de5f5770cebb4ea0ecced0df3913e3decd9bb0ef41eac8785ce0d2817222",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUITallSharp-Medium.woff2":
        "b7bd082c751763c36bd535da08a462b6c241f96b49b9c96b8b03ae2a61e20e2c",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUITallSharp-Regular.woff2":
        "73f1e9ab392911725c80b1923a0e960058e856138336699214a27d6cc489f388",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansMicroUITallSharp-SemiBold.woff2":
        "9c98c07c2bc930953600b59fdf8df0af24e6afaac79d2f23276ec6e47606c9dc",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansSharp-Bold.woff2":
        "b757bf9d9457ba97db4081a39614bccaed92a054ff70480d931d9ce5fdf49b9b",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansSharp-Medium.woff2":
        "39b85792ea25cea48d2e94431845a37bde18d954eabb635fcba4dae50c9ee6e3",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansSharp-Regular.woff2":
        "045e9d8cdead4bd82d647fd372ad14762bc2f83bb4ffd7a481be5855047afbdc",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansSharp-SemiBold.woff2":
        "16f5f28072338141c7543309215d0ff747763be95772940f1246f09dc09870b3",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTall-Bold.woff2":
        "d350bf36ce348859b46d0e99bd652ea863ffc5919e09f8badf8818ba0e8c1ad1",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTall-Medium.woff2":
        "69e7d6e10df00f7ad61b8587386f5989e12e8320b9b04845ccb9c84e8de97caa",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTall-Regular.woff2":
        "b9043614a81a5b46750b9d0272a782fc017de918fb040175ae9545c38fa4a9c0",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTall-SemiBold.woff2":
        "eee856a36b1d292d8228bc8e9fa83e7abea4ef6659b5b5382003e905c46d952c",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTallSharp-Bold.woff2":
        "5ca4bd32eb6616d09c9903ec9ae531fffdd5cdf0ffbfe0251ca9a77a1e94814c",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTallSharp-Medium.woff2":
        "452ed059e536e8cd24e8a6e969186993a29c80b7f5dc967d05a388d4e451e2c0",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTallSharp-Regular.woff2":
        "665e318c5d063815a766ef1d50f7092ad1f6314ce34d41e20b751cbfc6c644f2",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTallSharp-SemiBold.woff2":
        "6dcb0afcfe5106dcdccf3bbf8bdc3a4d0e7ff8523e1d545767e15bc9508d8883",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansText-Bold.woff2":
        "a87f760b28ea5082c09931b2edeadf87913edab2b5657714029eb8090b7b66f1",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansText-Medium.woff2":
        "4df1b00c53e7a882898ddf2dea4d74179bafa6a018a70b02f22d3b4981aff061",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansText-Regular.woff2":
        "290e574e5c5c261906ba00136bc45139b40f79653d2116fa2c7ca047a369f156",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansText-SemiBold.woff2":
        "49f4c5f3e22434f5f3feafba31657b79ae7ab302768aa88afd079c3211453a99",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11y-Bold.woff2":
        "2cbb5b768a0086f67fb8687537e970be721d1c51415894da9d20d62cedd1a654",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11y-Medium.woff2":
        "be9b76cc060eb936cfcfe1f45dbc9ddb78a019c57e6795106bd6ac1d073235cf",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11y-Regular.woff2":
        "c0479f9b3b27591e125dae3fd22e693f891caa1cb0237a89160fdd7c3b65ed78",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11y-SemiBold.woff2":
        "4f9dd07d9a681016dc60b56bd9704b18d45302bca545bb62e294bc733e9955da",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11ySharp-Bold.woff2":
        "78ede93aea4ad926a3b2343dc069563ef0ef3b21361be289bca3fa5018c7cf48",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11ySharp-Medium.woff2":
        "0bde033c6425b58fa44544ba552fc94a5630a41241da2ddd09e8367b113f5569",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11ySharp-Regular.woff2":
        "ae15ec757a9c7814ad1ee4e43f2af66d9893ec76ec1b220eccccd28468775646",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11ySharp-SemiBold.woff2":
        "8784ef490463fa58e3a1a09f4842de3ae215ae78321daadb103a760e35c2b64e",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11yTall-Bold.woff2":
        "202df6ee688e0c3322ca5cc42e1f29b9c0c15ce3b38083752cf3c6f03226e85c",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11yTall-Medium.woff2":
        "0bcede53df2a884d089e27dd1e6876e53935588f15528c7746fa3f83f264ef88",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11yTall-Regular.woff2":
        "ba9ab8c5dc3052e8a12b010d07b54ef9f433d346a5a75c81795f47f349563469",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11yTall-SemiBold.woff2":
        "854b0eae934e9eeb8842c4033b9176909beac94d960d2af5b04900dbd0e68451",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11yTallSharp-Bold.woff2":
        "0d55217e50e9dcbb65fa791b9b5b69191583d4dca2015af1bd9b532e247016db",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11yTallSharp-Medium.woff2":
        "d77cc8be25cea2ebe7db756425c768e26efddd894db49113a7384c953614ee5b",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11yTallSharp-Regular.woff2":
        "bdfb18088aa8ddcbf8c5cf48bfbfcb04352fdd0e7c9a2b501859e69754bf71ab",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextA11yTallSharp-SemiBold.woff2":
        "b0ddece40ad1bd8f4fdc41a71bc45d3290590eb8444f382e521bbabb5fb4efa5",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeo-Bold.woff2":
        "35602fa6ca647257b0696e79a339d371b63e2fa97ea0920423bc7e0c4f477ab0",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeo-Medium.woff2":
        "df0ef689fcc7de9d0b4cf544a815340d381023aa0f60094c6f28c5185bbfe3b1",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeo-Regular.woff2":
        "daaa9f8cb2255d8d262f13d7b1e578f5ad5c4dd350688b17c1d325df2b80c001",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeo-SemiBold.woff2":
        "37053f10a055645c79166acab053846ac97f8190f30e83ea8429ba67fc489cba",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoSharp-Bold.woff2":
        "15234d27fe8be946c3a88f4fe6e3fc35e3fe01e754dca10c5b955e36c8e8aa39",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoSharp-Medium.woff2":
        "cfc637ab995a8aad3c454d7956fd114e0ed06727b2d337b8eb83dc148e87c1b7",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoSharp-Regular.woff2":
        "aab21615f6c7f6095454e88ac537da78195631dd0f41a87c83c93b5a3de69691",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoSharp-SemiBold.woff2":
        "52820e200e5981c9002c90088cdfa2b2e0826d2efa73111901e743e1349e5f33",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoTall-Bold.woff2":
        "092ab6d0b0a35b426f0ee3bd4cf17a48240604838b37629eee30c66f42301e5f",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoTall-Medium.woff2":
        "2e90d8243558932880e0d320164ec681821bcff6bc2151f66eb3146bbbcdc17f",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoTall-Regular.woff2":
        "882818e3f7de4754c03cce305f8a3d84c4dbb378aaf93499d2d275ad6209f95d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoTall-SemiBold.woff2":
        "fd213219de75f328c185b37ded1a420fb1ae9f26565395c267f9b607a60fde89",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoTallSharp-Bold.woff2":
        "bd9340568f231196d74439cca11d4193d186285a8cc79795e645e52281c1b832",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoTallSharp-Medium.woff2":
        "e8c1db3187fc52d0b767e821975678c4503caa01ddd1b33928a6e57d6e1a5a7d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoTallSharp-Regular.woff2":
        "b39de54581de8d6efa58837a2724502c483c803f6f86e1579b7b752dc6f67e0c",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextGeoTallSharp-SemiBold.woff2":
        "d18933cecaf69acf22c662e77b33acdef2b899c09aed29dd5ce4598586dcf224",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextSharp-Bold.woff2":
        "669e6d02a5dcd7a26ba5a7fee98fe0d8216eea414d05345ee9415d42afa870ef",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextSharp-Medium.woff2":
        "4e4fe2d89a45c6dae685f0a011be30db3f7544c07e8cf42451cc606c8975c426",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextSharp-Regular.woff2":
        "217d556b4d5052e549e329bc830da806dcb088ba732a7ba0cd9cc9d29f01cf78",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextSharp-SemiBold.woff2":
        "4c3728d883dcc450793b11b92da1f15bdaecaed7ed7b798d43f5e7decced300b",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextTall-Bold.woff2":
        "05073433198642334411893cca3e334188bfca036fdde930f722da13c44eaaa2",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextTall-Medium.woff2":
        "e3c3f6e0ff1040f3a2a3c49b5cc3b0b1d497c3bc0d3525c4a0816184f108fcf9",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextTall-Regular.woff2":
        "9d4ff762ad63b2fb7943852d4b464550861e4e9f807b07745ead13430e633940",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextTall-SemiBold.woff2":
        "4d33b383637e2dba509e8140f75955686aaefef312b630b37a3e6f7aa468c392",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextTallSharp-Bold.woff2":
        "17b570abeb918fc5483c2839c906dccb094efbf3bd847e5cb71be683c5901ceb",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextTallSharp-Medium.woff2":
        "3dad96e4539976e8260061956507b764c7520982fe6a644a94153cfa4301a63e",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextTallSharp-Regular.woff2":
        "89a202c130c1361088c3ee2228a49a9d59ee9f7bfcc39bac21fc71b23fdee581",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextTallSharp-SemiBold.woff2":
        "2ea1d907e9619d780bf8006301a5d9de33ba8b8f3f914ac239df819422d4a377",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUI-Bold.woff2":
        "7ae65836a5cc71c03f7b8bb62bfe38199bd93c667ff0b6df04f092cfacc2598d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUI-Medium.woff2":
        "9ff04c1573ba90b7771bebbea49642b1e129e0c1dc05e78d112eb3756d0fad60",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUI-Regular.woff2":
        "794da58f5cb9380c0f7538e8d5279ec718910e629179b65a564ffe9399fc24c9",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUI-SemiBold.woff2":
        "ad039135af06ee70f54f25d3a62264ec7c723cbd7edff8b370188204b06c2eb7",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUISharp-Bold.woff2":
        "fe5a0fec4a9f91556a0a7e2eb920ee93b0f5d474ff02a69e401fc0f350d1ad3f",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUISharp-Medium.woff2":
        "0a5ecccb2ac68002b3f7757755a8bfa2fb67462f9a8259248381ff288286c5d8",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUISharp-Regular.woff2":
        "4718a0bd304d25a71687e2cd7a736882c5f97870f35ee10e605d78f3e8b3360a",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUISharp-SemiBold.woff2":
        "a198e68b1242e90702bc999ee3942bae17e9567b6bc0e15834270a10d02c17ee",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUITall-Bold.woff2":
        "5e7b70d4338c6a401932ab6d62d17ef57b458650f35b06c8f22e64a066176b30",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUITall-Medium.woff2":
        "a0bf29160638874fe1fc84da4a47093af9f36bf31ade676b65379de4e243d614",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUITall-Regular.woff2":
        "9cad38885d4fb465b4c72dad8f12fb6058d81dd7191f4123751d86973ead930f",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUITall-SemiBold.woff2":
        "59890a690bad5b9f1c6fb48805c3d2baec745310137a5c748d5f5e4443599270",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUITallSharp-Bold.woff2":
        "35dfbc762d03d9f0765eb5bbc92b1155880fbe70b61e93a4d931ef92e809ca96",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUITallSharp-Medium.woff2":
        "e665a50183295d7cff62eabe7257d67a61128e1db5fb7fea6f529c14afb5bc5a",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUITallSharp-Regular.woff2":
        "c4a7c5b7472d825aea9953f0038beaba533d00cd452886d3982004b383054e87",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansTextUITallSharp-SemiBold.woff2":
        "77f63cf31f9ab4bcfef310f1a5d180b455c22e87839fe1635f10884475d4dad0",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUI-Bold.woff2":
        "b1ec7d704572917d84d12e856043e4cfb4c374e2f299bea296425a4c203154d2",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUI-Medium.woff2":
        "eca490c5646d27e34fcd0a20c874c499ef3eb9fc11e5c90ce119ea5f06880822",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUI-Regular.woff2":
        "c439ea95dfcf83de738fbdee5b81a583c30b661337e59749731b88aa12924010",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUI-SemiBold.woff2":
        "b1f7b2ab8a23bb705bd323efec0e2cbda01e76b284a832de337d7f4319e7a653",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUISharp-Bold.woff2":
        "29c3874086e83dab62f7ef3cdcde23f088bbb2e0e206f9f5fed5793c0db235d1",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUISharp-Medium.woff2":
        "ea143bb19f161734f68c55aaf66e655fe4be4d7d3ea2d19f2016a8c026d8376d",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUISharp-Regular.woff2":
        "ad9b9d98de2558215aef78da48aaf93f6230469e901725f1c218e2350fbd9a4f",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUISharp-SemiBold.woff2":
        "62f50a8503daea7ae3fa8fcdf06dd6bd4ed94cd81c1ab4752a2af75e30ae04d6",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUITall-Bold.woff2":
        "38d227880d659d5982e4c347c55656f80d234623e2f2cbb62f4681153b78e0e9",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUITall-Medium.woff2":
        "5f99aee4f2594c178b138af035eaa0976c56f5b59f8d56e8eae171560a18f554",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUITall-Regular.woff2":
        "d595a2486d9b571332098bfe3d20ff4fa52e46a066ea7dedd747a87287dc2041",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUITall-SemiBold.woff2":
        "fc1756f07d806fc30e24daa5b38a158b81d8d3a96f8d73d5c7c6486fae95e130",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUITallSharp-Bold.woff2":
        "da808a7ff780f1334fe2723b311d02b139eba7863c2274b8e86d2a974041d48a",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUITallSharp-Medium.woff2":
        "bf801e783b9151b9f1f11f08f8edd32979298892967b4668b58c3999e1e36460",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUITallSharp-Regular.woff2":
        "3306a00e54f20bea8705c3ed3f0db919e51d7a7e8cf5c6aa2318fe76474c03c7",
    "calcom/font/fonts/calsans-static-full/woff2/CalSansUITallSharp-SemiBold.woff2":
        "dcdb506dc0255de59ac87958d3dc7613df42c6800572848ada440fd348bed2c6",
    "rsms/inter/LICENSE.txt":
        "262481e844521b326f5ecd053e59b98c8b2da78c8ee1bdbb6e8174305e54935a",
    "rsms/inter/docs/font-files/InterDisplay-Bold.woff2":
        "23bc37619593377e128f24660fedb2869d18277b4026cb46e5637be7643faf91",
    "rsms/inter/docs/font-files/InterDisplay-Medium.woff2":
        "f1227907684853882ad00d7f97ce9f64bc17b89a2a291a7d4ec84fccfa442934",
    "rsms/inter/docs/font-files/InterDisplay-Regular.woff2":
        "3a9463a58c3e7ba1e3cd65b5dbff91a35c508ff78a104cd1121feff83efeb787",
    "rsms/inter/docs/font-files/InterDisplay-SemiBold.woff2":
        "d9f63a82b826fb0117c92715c3a52a2d2247bc321bc39341420bf52d91e8277a",
}
# family -> (repo, file stem, metrics as in FREE_FONTS); measured like the Google table on 2026-12-08.
OFFICIAL = {
    "Cal Sans": ("calcom/font", "CalSans", (15.819, 0.52, 0.72)),
    "Cal Sans A11y": ("calcom/font", "CalSansA11y", (15.672, 0.52, 0.72)),
    "Cal Sans A11y Sharp": ("calcom/font", "CalSansA11ySharp", (15.705, 0.52, 0.72)),
    "Cal Sans A11y Tall": ("calcom/font", "CalSansA11yTall", (15.672, 0.52, 0.72)),
    "Cal Sans A11y Tall Sharp": ("calcom/font", "CalSansA11yTallSharp", (15.705, 0.52, 0.72)),
    "Cal Sans Geo": ("calcom/font", "CalSansGeo", (15.659, 0.52, 0.72)),
    "Cal Sans Geo Sharp": ("calcom/font", "CalSansGeoSharp", (15.673, 0.52, 0.72)),
    "Cal Sans Geo Tall": ("calcom/font", "CalSansGeoTall", (15.659, 0.52, 0.72)),
    "Cal Sans Geo Tall Sharp": ("calcom/font", "CalSansGeoTallSharp", (15.673, 0.52, 0.72)),
    "Cal Sans Micro": ("calcom/font", "CalSansMicro", (18.54, 0.515, 0.72)),
    "Cal Sans Micro A11y": ("calcom/font", "CalSansMicroA11y", (18.317, 0.515, 0.72)),
    "Cal Sans Micro A11y Sharp": ("calcom/font", "CalSansMicroA11ySharp", (18.282, 0.515, 0.72)),
    "Cal Sans Micro A11y Tall": ("calcom/font", "CalSansMicroA11yTall", (18.317, 0.515, 0.72)),
    "Cal Sans Micro A11y Tall Sharp": ("calcom/font", "CalSansMicroA11yTallSharp", (18.282, 0.515, 0.72)),
    "Cal Sans Micro Geo": ("calcom/font", "CalSansMicroGeo", (18.405, 0.515, 0.72)),
    "Cal Sans Micro Geo Sharp": ("calcom/font", "CalSansMicroGeoSharp", (18.367, 0.515, 0.72)),
    "Cal Sans Micro Geo Tall": ("calcom/font", "CalSansMicroGeoTall", (18.405, 0.515, 0.72)),
    "Cal Sans Micro Geo Tall Sharp": ("calcom/font", "CalSansMicroGeoTallSharp", (18.367, 0.515, 0.72)),
    "Cal Sans Micro Sharp": ("calcom/font", "CalSansMicroSharp", (18.505, 0.515, 0.72)),
    "Cal Sans Micro Tall": ("calcom/font", "CalSansMicroTall", (18.54, 0.515, 0.72)),
    "Cal Sans Micro Tall Sharp": ("calcom/font", "CalSansMicroTallSharp", (18.505, 0.515, 0.72)),
    "Cal Sans Micro UI": ("calcom/font", "CalSansMicroUI", (18.464, 0.515, 0.72)),
    "Cal Sans Micro UI Sharp": ("calcom/font", "CalSansMicroUISharp", (18.429, 0.515, 0.72)),
    "Cal Sans Micro UI Tall": ("calcom/font", "CalSansMicroUITall", (18.464, 0.515, 0.72)),
    "Cal Sans Micro UI Tall Sharp": ("calcom/font", "CalSansMicroUITallSharp", (18.429, 0.515, 0.72)),
    "Cal Sans Sharp": ("calcom/font", "CalSansSharp", (15.852, 0.52, 0.72)),
    "Cal Sans Tall": ("calcom/font", "CalSansTall", (15.819, 0.52, 0.72)),
    "Cal Sans Tall Sharp": ("calcom/font", "CalSansTallSharp", (15.852, 0.52, 0.72)),
    "Cal Sans Text": ("calcom/font", "CalSansText", (18.091, 0.515, 0.72)),
    "Cal Sans Text A11y": ("calcom/font", "CalSansTextA11y", (17.872, 0.515, 0.72)),
    "Cal Sans Text A11y Sharp": ("calcom/font", "CalSansTextA11ySharp", (17.837, 0.515, 0.72)),
    "Cal Sans Text A11y Tall": ("calcom/font", "CalSansTextA11yTall", (17.872, 0.515, 0.72)),
    "Cal Sans Text A11y Tall Sharp": ("calcom/font", "CalSansTextA11yTallSharp", (17.837, 0.515, 0.72)),
    "Cal Sans Text Geo": ("calcom/font", "CalSansTextGeo", (17.956, 0.515, 0.72)),
    "Cal Sans Text Geo Sharp": ("calcom/font", "CalSansTextGeoSharp", (17.918, 0.515, 0.72)),
    "Cal Sans Text Geo Tall": ("calcom/font", "CalSansTextGeoTall", (17.956, 0.515, 0.72)),
    "Cal Sans Text Geo Tall Sharp": ("calcom/font", "CalSansTextGeoTallSharp", (17.918, 0.515, 0.72)),
    "Cal Sans Text Sharp": ("calcom/font", "CalSansTextSharp", (18.056, 0.515, 0.72)),
    "Cal Sans Text Tall": ("calcom/font", "CalSansTextTall", (18.091, 0.515, 0.72)),
    "Cal Sans Text Tall Sharp": ("calcom/font", "CalSansTextTallSharp", (18.056, 0.515, 0.72)),
    "Cal Sans Text UI": ("calcom/font", "CalSansTextUI", (18.008, 0.515, 0.72)),
    "Cal Sans Text UI Sharp": ("calcom/font", "CalSansTextUISharp", (17.973, 0.515, 0.72)),
    "Cal Sans Text UI Tall": ("calcom/font", "CalSansTextUITall", (18.008, 0.515, 0.72)),
    "Cal Sans Text UI Tall Sharp": ("calcom/font", "CalSansTextUITallSharp", (17.973, 0.515, 0.72)),
    "Cal Sans UI": ("calcom/font", "CalSansUI", (15.723, 0.52, 0.72)),
    "Cal Sans UI Sharp": ("calcom/font", "CalSansUISharp", (15.756, 0.52, 0.72)),
    "Cal Sans UI Tall": ("calcom/font", "CalSansUITall", (15.723, 0.52, 0.72)),
    "Cal Sans UI Tall Sharp": ("calcom/font", "CalSansUITallSharp", (15.756, 0.52, 0.72)),
    "Inter Display": ("rsms/inter", "InterDisplay", (16.63, 0.516, 0.728)),
}
OFFICIAL_MEASURED = {
    "Cal Sans": {400: (15.8195, 0.2498, 0.0948), 500: (16.1305, 0.2799, 0.1083), 600: (16.6655, 0.3262, 0.1344), 700: (16.9735, 0.3485, 0.151)},
    "Cal Sans A11y": {400: (15.6725, 0.2537, 0.0958), 500: (15.9735, 0.2833, 0.1094), 600: (16.492, 0.3296, 0.1344), 700: (16.7905, 0.3516, 0.15)},
    "Cal Sans A11y Sharp": {400: (15.7055, 0.2509, 0.0958), 500: (16.011, 0.2799, 0.1104), 600: (16.5365, 0.3251, 0.1354), 700: (16.8395, 0.3475, 0.15)},
    "Cal Sans A11y Tall": {400: (15.6725, 0.2552, 0.0958), 500: (15.9735, 0.285, 0.1094), 600: (16.492, 0.3316, 0.1344), 700: (16.7905, 0.3537, 0.15)},
    "Cal Sans A11y Tall Sharp": {400: (15.7055, 0.2523, 0.0958), 500: (16.011, 0.2816, 0.1104), 600: (16.5365, 0.3271, 0.1354), 700: (16.8395, 0.3497, 0.15)},
    "Cal Sans Geo": {400: (15.6595, 0.2486, 0.0927), 500: (15.9835, 0.2785, 0.1083), 600: (16.543, 0.3244, 0.1344), 700: (16.8645, 0.3475, 0.15)},
    "Cal Sans Geo Sharp": {400: (15.6735, 0.2472, 0.0948), 500: (16.0045, 0.2761, 0.1083), 600: (16.5745, 0.3212, 0.1354), 700: (16.9025, 0.3439, 0.15)},
    "Cal Sans Geo Tall": {400: (15.6595, 0.2501, 0.0927), 500: (15.9835, 0.2802, 0.1083), 600: (16.543, 0.3264, 0.1344), 700: (16.8645, 0.3496, 0.15)},
    "Cal Sans Geo Tall Sharp": {400: (15.6735, 0.2487, 0.0948), 500: (16.0045, 0.2779, 0.1083), 600: (16.5745, 0.3231, 0.1354), 700: (16.9025, 0.3461, 0.15)},
    "Cal Sans Micro": {400: (18.5405, 0.2153, 0.0958), 500: (18.8395, 0.2411, 0.1115), 600: (19.348, 0.2817, 0.1365), 700: (19.642, 0.3035, 0.1521)},
    "Cal Sans Micro A11y": {400: (18.3175, 0.2175, 0.0958), 500: (18.6125, 0.2433, 0.1115), 600: (19.115, 0.2842, 0.1354), 700: (19.4055, 0.3057, 0.1521)},
    "Cal Sans Micro A11y Sharp": {400: (18.2825, 0.2171, 0.0958), 500: (18.5885, 0.2424, 0.1115), 600: (19.1115, 0.2832, 0.1375), 700: (19.4135, 0.3044, 0.1531)},
    "Cal Sans Micro A11y Tall": {400: (18.3175, 0.2189, 0.0958), 500: (18.6125, 0.2447, 0.1115), 600: (19.115, 0.2862, 0.1354), 700: (19.4055, 0.3076, 0.1521)},
    "Cal Sans Micro A11y Tall Sharp": {400: (18.2825, 0.2184, 0.0958), 500: (18.5885, 0.2439, 0.1115), 600: (19.1115, 0.2851, 0.1375), 700: (19.4135, 0.3063, 0.1531)},
    "Cal Sans Micro Geo": {400: (18.4055, 0.214, 0.0958), 500: (18.7115, 0.2393, 0.1104), 600: (19.2335, 0.2802, 0.1354), 700: (19.536, 0.3022, 0.1521)},
    "Cal Sans Micro Geo Sharp": {400: (18.3675, 0.2134, 0.0958), 500: (18.685, 0.2386, 0.1104), 600: (19.229, 0.2794, 0.1375), 700: (19.543, 0.3005, 0.1531)},
    "Cal Sans Micro Geo Tall": {400: (18.4055, 0.2152, 0.0958), 500: (18.7115, 0.2407, 0.1104), 600: (19.2335, 0.2819, 0.1354), 700: (19.536, 0.3041, 0.1521)},
    "Cal Sans Micro Geo Tall Sharp": {400: (18.3675, 0.2147, 0.0958), 500: (18.685, 0.24, 0.1104), 600: (19.229, 0.2811, 0.1375), 700: (19.543, 0.3023, 0.1531)},
    "Cal Sans Micro Sharp": {400: (18.5055, 0.2148, 0.0958), 500: (18.8155, 0.2405, 0.1115), 600: (19.3445, 0.2812, 0.1385), 700: (19.65, 0.3026, 0.1521)},
    "Cal Sans Micro Tall": {400: (18.5405, 0.2165, 0.0958), 500: (18.8395, 0.2425, 0.1115), 600: (19.348, 0.2834, 0.1365), 700: (19.642, 0.3054, 0.1521)},
    "Cal Sans Micro Tall Sharp": {400: (18.5055, 0.216, 0.0958), 500: (18.8155, 0.2419, 0.1115), 600: (19.3445, 0.2829, 0.1385), 700: (19.65, 0.3044, 0.1521)},
    "Cal Sans Micro UI": {400: (18.4645, 0.216, 0.0958), 500: (18.757, 0.242, 0.1115), 600: (19.255, 0.2828, 0.1354), 700: (19.543, 0.3045, 0.1521)},
    "Cal Sans Micro UI Sharp": {400: (18.4295, 0.2156, 0.0969), 500: (18.733, 0.2409, 0.1115), 600: (19.2515, 0.2821, 0.1385), 700: (19.551, 0.3035, 0.1521)},
    "Cal Sans Micro UI Tall": {400: (18.4645, 0.2173, 0.0958), 500: (18.757, 0.2435, 0.1115), 600: (19.255, 0.2847, 0.1354), 700: (19.543, 0.3064, 0.1521)},
    "Cal Sans Micro UI Tall Sharp": {400: (18.4295, 0.2171, 0.0969), 500: (18.733, 0.2423, 0.1115), 600: (19.2515, 0.2839, 0.1385), 700: (19.551, 0.3054, 0.1521)},
    "Cal Sans Sharp": {400: (15.8525, 0.2473, 0.0958), 500: (16.168, 0.2766, 0.1094), 600: (16.71, 0.3224, 0.1344), 700: (17.0225, 0.345, 0.15)},
    "Cal Sans Tall": {400: (15.8195, 0.2513, 0.0948), 500: (16.1305, 0.2816, 0.1083), 600: (16.6655, 0.3281, 0.1344), 700: (16.9735, 0.3507, 0.151)},
    "Cal Sans Tall Sharp": {400: (15.8525, 0.2488, 0.0958), 500: (16.168, 0.2782, 0.1094), 600: (16.71, 0.3244, 0.1344), 700: (17.0225, 0.3471, 0.15)},
    "Cal Sans Text": {400: (18.091, 0.22, 0.0958), 500: (18.39, 0.2466, 0.1104), 600: (18.899, 0.2889, 0.1354), 700: (19.1935, 0.3117, 0.1521)},
    "Cal Sans Text A11y": {400: (17.872, 0.2226, 0.0948), 500: (18.167, 0.2489, 0.1094), 600: (18.6695, 0.2909, 0.1354), 700: (18.96, 0.3134, 0.151)},
    "Cal Sans Text A11y Sharp": {400: (17.837, 0.2226, 0.0958), 500: (18.143, 0.2487, 0.1115), 600: (18.666, 0.2894, 0.1354), 700: (18.968, 0.3115, 0.1531)},
    "Cal Sans Text A11y Tall": {400: (17.872, 0.224, 0.0948), 500: (18.167, 0.2504, 0.1094), 600: (18.6695, 0.2927, 0.1354), 700: (18.96, 0.3154, 0.151)},
    "Cal Sans Text A11y Tall Sharp": {400: (17.837, 0.2239, 0.0958), 500: (18.143, 0.2501, 0.1115), 600: (18.666, 0.2911, 0.1354), 700: (18.968, 0.3134, 0.1531)},
    "Cal Sans Text Geo": {400: (17.956, 0.2192, 0.0958), 500: (18.262, 0.2453, 0.1115), 600: (18.7845, 0.2871, 0.1354), 700: (19.0875, 0.3095, 0.1521)},
    "Cal Sans Text Geo Sharp": {400: (17.918, 0.2183, 0.0958), 500: (18.2355, 0.2444, 0.1104), 600: (18.78, 0.2862, 0.1375), 700: (19.0945, 0.3078, 0.1531)},
    "Cal Sans Text Geo Tall": {400: (17.956, 0.2205, 0.0958), 500: (18.262, 0.2467, 0.1115), 600: (18.7845, 0.289, 0.1354), 700: (19.0875, 0.3114, 0.1521)},
    "Cal Sans Text Geo Tall Sharp": {400: (17.918, 0.2197, 0.0958), 500: (18.2355, 0.2457, 0.1104), 600: (18.78, 0.2879, 0.1375), 700: (19.0945, 0.3098, 0.1531)},
    "Cal Sans Text Sharp": {400: (18.056, 0.2201, 0.0958), 500: (18.366, 0.2467, 0.1115), 600: (18.8955, 0.2874, 0.1375), 700: (19.2015, 0.3092, 0.1521)},
    "Cal Sans Text Tall": {400: (18.091, 0.2213, 0.0958), 500: (18.39, 0.248, 0.1104), 600: (18.899, 0.2907, 0.1354), 700: (19.1935, 0.3136, 0.1521)},
    "Cal Sans Text Tall Sharp": {400: (18.056, 0.2214, 0.0958), 500: (18.366, 0.2481, 0.1115), 600: (18.8955, 0.2891, 0.1375), 700: (19.2015, 0.3111, 0.1521)},
    "Cal Sans Text UI": {400: (18.008, 0.2205, 0.0948), 500: (18.3035, 0.2473, 0.1115), 600: (18.8065, 0.2891, 0.1354), 700: (19.0975, 0.3115, 0.1521)},
    "Cal Sans Text UI Sharp": {400: (17.973, 0.2203, 0.0958), 500: (18.2795, 0.2468, 0.1115), 600: (18.803, 0.2879, 0.1354), 700: (19.1055, 0.31, 0.1521)},
    "Cal Sans Text UI Tall": {400: (18.008, 0.2218, 0.0948), 500: (18.3035, 0.2488, 0.1115), 600: (18.8065, 0.2911, 0.1354), 700: (19.0975, 0.3135, 0.1521)},
    "Cal Sans Text UI Tall Sharp": {400: (17.973, 0.2216, 0.0958), 500: (18.2795, 0.2483, 0.1115), 600: (18.803, 0.2897, 0.1354), 700: (19.1055, 0.312, 0.1521)},
    "Cal Sans UI": {400: (15.7235, 0.2513, 0.0948), 500: (16.0325, 0.281, 0.1104), 600: (16.565, 0.3275, 0.1354), 700: (16.8715, 0.3502, 0.151)},
    "Cal Sans UI Sharp": {400: (15.7565, 0.2489, 0.0958), 500: (16.07, 0.2777, 0.1104), 600: (16.6095, 0.3232, 0.1344), 700: (16.9205, 0.3458, 0.15)},
    "Cal Sans UI Tall": {400: (15.7235, 0.2528, 0.0948), 500: (16.0325, 0.2827, 0.1104), 600: (16.565, 0.3295, 0.1354), 700: (16.8715, 0.3524, 0.151)},
    "Cal Sans UI Tall Sharp": {400: (15.7565, 0.2504, 0.0958), 500: (16.07, 0.2793, 0.1104), 600: (16.6095, 0.3252, 0.1344), 700: (16.9205, 0.3479, 0.15)},
    "Inter Display": {400: (16.6304, 0.2304, 0.0885), 500: (16.9868, 0.2669, 0.1094), 600: (17.3423, 0.3007, 0.1292), 700: (17.6982, 0.3321, 0.151)},
}
for _family, (_repo, _stem, _metrics) in OFFICIAL.items():
    FREE_FONTS[_family] = (OFFICIAL_REPOS[_repo][1], "sans-serif", _metrics)
MEASURED.update(OFFICIAL_MEASURED)
GITHUB_RAW = "https://raw.githubusercontent.com/"
SAFE_OFFICIAL = re.compile(r"https://raw\.githubusercontent\.com/[a-z0-9-]{1,39}/[a-z0-9._-]{1,100}/[0-9a-f]{40}/"
                           r"(?!.*\.\.)[A-Za-z0-9/_.\-]{1,200}")
LICENCE_MARKERS = {"OFL-1.1": "sil open font license", "Apache-2.0": "apache license"}
# identifiers a licence text must contain (whitespace and case folded), and wording that negates them
LICENCE_IDS = {"OFL-1.1": ("sil open font license", "version 1.1"), "Apache-2.0": ("apache license", "version 2.0")}
LICENCE_NEGATIONS = ("not released under", "not licensed under", "not available under", "not under the",
                     "not distributed under", "isn't licensed", "is not licensed")
FIT_ADVANCE = 0.02   # the same limits as precision.ADVANCE_LIMIT and THICKNESS_LIMIT (a test keeps them equal)
FIT_STEM = 0.06

TABLE_WEIGHTS = (400, 500, 600, 700)
NAME_PREFERENCE = 0.03   # keep the named family unless another measures at least this much closer
LICENCE_BASE = "https://raw.githubusercontent.com/google/fonts/main/"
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
    reason: str          # free | measured | lookalike | metrics | none
    captured: tuple[str, ...]
    distance: float | None = None
    note: str = ""
    gap: dict | None = None   # the worst reference style: weight, advance, stem, ink (diagnostic) and whether all fit


def key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _category(stack: list[str]) -> str:
    for name in stack:
        if name in ("serif", "ui-serif"):
            return "serif"
        if name in ("monospace", "ui-monospace"):
            return "monospace"
    return "sans-serif"


def _table_weight(weight: float) -> int:
    return min(TABLE_WEIGHTS, key=lambda w: (abs(w - weight), -w))


def _errors(family: str, style: tuple) -> tuple[float, float, float]:
    """Relative error of advance, stem and ink (diagnostic) for one reference style (weight, adv, ink, stem, area)."""
    weight, adv, ink, stem, _area = style
    c_adv, c_ink, c_stem = MEASURED[family][_table_weight(weight)]
    rel = lambda c, r: c / r - 1 if r > 0 else 0.0  # noqa: E731
    return rel(c_adv, adv), rel(c_stem, stem), rel(c_ink, ink)


def distance(family: str, styles: list[tuple[float, float, float, float, float]]) -> float:
    """Area-weighted mean of |relative error| in advance and stem over the reference's styles (weight, advance,
    ink, stem, area), using what the family renders at each weight. Ink is not used: it moves with width, which
    advance already measures, so it would count the same error twice."""
    total = weight_sum = 0.0
    for style in styles:
        adv, stem, _ink = _errors(family, style)
        total += (abs(adv) + abs(stem)) * style[4]
        weight_sum += style[4]
    return round(total / weight_sum, 4) if weight_sum else 0.0


def gap(family: str, styles: list) -> dict:
    """The family's worst reference style against the gate limits, and whether every style fits."""
    rows = [(max(abs(a) / FIT_ADVANCE, abs(s) / FIT_STEM), style[0], a, s, i)
            for style in styles for a, s, i in [_errors(family, style)]]
    worst = max(rows, key=lambda r: (r[0], -r[1]))
    return {"family": family, "weight": int(_table_weight(worst[1])), "advance": round(worst[2], 4),
            "stem": round(worst[3], 4), "ink": round(worst[4], 4), "fits": all(r[0] <= 1.0 for r in rows)}


def _heavier(family: str, styles: list) -> str:
    stem = sum(_errors(family, s)[1] * s[4] for s in styles)
    return "heavier" if stem > 0 else "lighter"


def _rank(family: str, styles: list) -> tuple:
    return (not gap(family, styles)["fits"], distance(family, styles), family)


def _measured(stack: list[str], styles: list, category: str, captured: tuple, pool: dict) -> Choice | None:
    styles = [s for s in styles if s[4] > 0 and s[1] > 0]
    if not styles:
        return None
    names = [n for n in pool if pool[n][1] == category]
    best = min(names, key=lambda n: _rank(n, styles))
    named = next((key(n) for n in stack if n not in GENERIC and any(key(f).startswith(key(n)) for f in names)), None)
    cuts = [n for n in names if named and key(n).startswith(named)]
    chosen, reason, note = best, "measured", f"nearest by measured advance and stem (distance {distance(best, styles):.3f})"
    if cuts:
        cut = min(cuts, key=lambda n: _rank(n, styles))
        exact = key(cut) == named
        if gap(cut, styles)["fits"] or distance(cut, styles) <= distance(best, styles) + NAME_PREFERENCE:
            chosen, reason = cut, "free" if exact else "measured"
            note = "" if exact and len(cuts) == 1 else (f"{cut}: the {_display(cuts, named)} cut that measures closest "
                                                         f"(distance {distance(cut, styles):.3f})")
        else:
            note = (f"{cut} matches the name but measures {_heavier(cut, styles)} "
                    f"(distance {distance(cut, styles):.3f} vs {distance(best, styles):.3f})")
    licence, cat, _ = pool[chosen]
    return Choice(chosen, licence, cat, reason, captured, distance(chosen, styles), note, gap(chosen, styles))


def _display(cuts: list[str], named: str) -> str:
    return next((c for c in sorted(cuts, key=len) if key(c) == named), min(cuts, key=len).rsplit(" ", 1)[0])


def official_file_url(family: str, weight: int) -> str:
    repo, stem, _ = OFFICIAL[family]
    commit, _, _, folder = OFFICIAL_REPOS[repo]
    return f"{GITHUB_RAW}{repo}/{commit}/{folder}/{stem}-{WEIGHT_FILES[weight]}.woff2"


def source_url(family: str) -> str:
    if family in OFFICIAL:
        repo = OFFICIAL[family][0]
        commit, _, _, folder = OFFICIAL_REPOS[repo]
        return f"https://github.com/{repo}/tree/{commit}/{folder}"
    return f"https://fonts.google.com/specimen/{family.replace(' ', '+')}"


def licence_verified(text: str, licence: str) -> bool:
    """The text names the licence with its version and does not negate it (Google Fonts licences; official
    releases are checked by their pinned hash instead)."""
    ids = LICENCE_IDS.get(licence.split(" ")[0])
    folded = " ".join(text.lower().replace(",", " ").split())
    return bool(ids) and all(i in folded for i in ids) and not any(n in folded for n in LICENCE_NEGATIONS)


def _official_key(url: str) -> str | None:
    if not url.startswith(GITHUB_RAW):
        return None
    parts = url[len(GITHUB_RAW):].split("/")
    if len(parts) < 4:
        return None
    repo = "/".join(parts[:2])
    pinned = OFFICIAL_REPOS.get(repo)
    if not pinned or parts[2] != pinned[0]:
        return None
    return f"{repo}/{'/'.join(parts[3:])}"


def pinned_sha256(url: str) -> str | None:
    """The pinned hash for an allow-listed official file's URL (None for anything else)."""
    key_ = _official_key(url)
    return OFFICIAL_SHA256.get(key_) if key_ else None


def _check_pinned(url: str, data: bytes, what: str) -> None:
    import hashlib

    expected = pinned_sha256(url)
    if expected is None:
        raise FontError(f"{what}: no pinned SHA-256 for {url}")
    if hashlib.sha256(data).hexdigest() != expected:
        raise FontError(f"{what}: SHA-256 does not match the pinned hash for {url}")


def allowed_url(url: str) -> bool:
    """https only, and only the hosts and paths fonts are fetched from."""
    return bool(SAFE_URL.fullmatch(url) or SAFE_OFFICIAL.fullmatch(url)
                or url.startswith(("https://fonts.googleapis.com/css2?", LICENCE_BASE)))


def licence_url(family: str) -> str:
    if family in OFFICIAL:
        repo = OFFICIAL[family][0]
        commit, _, licence_file, _ = OFFICIAL_REPOS[repo]
        return f"{GITHUB_RAW}{repo}/{commit}/{licence_file}"
    folder = "apache" if FREE_FONTS[family][0].startswith("Apache") else "ofl"
    name = "LICENSE.txt" if folder == "apache" else "OFL.txt"
    return f"{LICENCE_BASE}{folder}/{re.sub(r'[^a-z0-9]', '', family.lower())}/{name}"


def choose(stack: list[str], metrics: list[float] | None = None, styles: list | None = None,
           force: str | None = None, pool: dict | None = None) -> Choice:
    """A free family for a captured stack. With the reference's measured styles (weight, advance, ink, stem, area):
    the family that fits the gate limits and measures closest, preferring a cut of the named family (every cut of an
    allow-listed release is a candidate). Without them: the family itself if free, a known look-alike, or the nearest
    by canvas metrics. `force` picks a family from the table by name (`sekure ui tokens --font`)."""
    captured = tuple(stack)
    category = _category(stack)
    pool = pool or FREE_FONTS
    usable = [s for s in styles or [] if s[4] > 0 and s[1] > 0]
    if force:
        family = _BY_KEY.get(key(force))
        if family is None:
            raise FontError(f"{force} is not in the font table (see sekure/ui/fonts.py FREE_FONTS)")
        licence, cat, _ = FREE_FONTS[family]
        return Choice(family, licence, cat, "forced", captured, distance(family, usable) if usable else None,
                      "chosen with --font", gap(family, usable) if usable else None)
    if usable and any(n not in GENERIC for n in stack):
        picked = _measured(stack, usable, category, captured, pool)
        if picked:
            return picked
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


def _open(url: str, timeout: float, limit: int, allowed=None) -> bytes:
    import http.client

    allowed = allowed or allowed_url
    shown = url.split("?")[0]
    if not allowed(url):
        raise FontError(f"{shown} is not an allowed font source (https, fixed hosts only)")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https hosts only
            final = response.geturl()
            if not allowed(final):
                raise FontError(f"{shown} redirected to {final.split('?')[0]}, which is not an allowed font source")
            length = response.headers.get("Content-Length")
            data = response.read(limit + 1)
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as exc:
        raise FontError(f"could not fetch {shown}: {exc}") from exc
    if len(data) > limit:
        raise FontError(f"{shown} is larger than {limit} bytes")
    if length is not None and length.isdigit() and len(data) != int(length):
        raise FontError(f"{shown}: short read ({len(data)} of {length} bytes)")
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


def licence_path(family: str, dest: Path) -> Path:
    return dest / f"{slug(family)}-LICENSE.txt"


def _licence_ok(family: str, text: str, data: bytes | None = None) -> bool:
    if family in OFFICIAL:
        import hashlib

        expected = pinned_sha256(licence_url(family))
        return expected is not None and hashlib.sha256(data if data is not None else text.encode("utf-8")).hexdigest() == expected
    return "\x00" not in text and len(text.strip()) >= 100 and licence_verified(text, FREE_FONTS[family][0])


def licence_status(family: str, dest: Path) -> bool:
    """Whether the licence file in dest is the verified licence text (not the fallback notice)."""
    path = licence_path(family, dest)
    try:
        data = path.read_bytes()
        return _licence_ok(family, data.decode("utf-8"), data)
    except (OSError, UnicodeDecodeError):
        return False


def _fetch_licence(family: str, dest: Path, opener: Opener) -> tuple[Path, bool]:
    """The family's licence text (Google Fonts repo, or the official release at its pinned commit); a generated
    notice and False if it cannot be had. A cached notice is retried, never reported as verified."""
    path = licence_path(family, dest)
    if licence_status(family, dest):
        return path, True
    url = licence_url(family)
    try:
        data = opener(url, FETCH_TIMEOUT, MAX_LICENCE_BYTES)
        text = data.decode("utf-8")
        if not _licence_ok(family, text, data):
            raise FontError(f"the licence file does not state {FREE_FONTS[family][0]}")
        path.write_bytes(data)
        return path, True
    except (FontError, UnicodeDecodeError):
        if family in OFFICIAL:   # an allow-listed release is used only with its verified licence
            raise FontError(f"{family}: the licence at {url} could not be verified as {FREE_FONTS[family][0]} "
                            "(its SHA-256 must match the pinned hash)") from None
        path.write_text(f"{family} is licensed under {FREE_FONTS[family][0]}.\nFull text: {url}\n"
                        "Sekure could not download the licence text; fetch it before shipping the font.\n",
                        encoding="utf-8")
        return path, False


def fetch(family: str, dest: Path, opener: Opener | None = None) -> list[tuple[int, Path, str]]:
    """Download the Latin faces of a free family, and its licence, into dest (once; later calls reuse the files).
    Every weight is written under a temporary name and renamed only when the whole family succeeded, so a partial
    set never becomes the cache."""
    if family not in FREE_FONTS:
        raise FontError(f"{family} is not in the free font table")
    opener = opener or _open
    dest.mkdir(parents=True, exist_ok=True)
    own = re.compile(rf"{re.escape(slug(family))}-(\d{{3}})\.(woff2|woff|ttf|otf)")
    cached = [(int(m.group(1)), p) for p in sorted(dest.iterdir()) if (m := own.fullmatch(p.name))]
    if cached:
        _fetch_licence(family, dest, opener)
        return [(weight, p, FONT_MAGIC.get(p.read_bytes()[:4], "woff2")) for weight, p in cached]
    if family in OFFICIAL:
        _fetch_licence(family, dest, opener)   # verified first: no font file is fetched without it
        faces = [(weight, official_file_url(family, weight)) for weight in TABLE_WEIGHTS]
        if not all(SAFE_OFFICIAL.fullmatch(url) for _, url in faces):
            raise FontError(f"{family}: unexpected source URL")
    else:
        sheet = opener(CSS_API.format(family=family.replace(" ", "+")), FETCH_TIMEOUT, MAX_CSS_BYTES)
        faces = latin_faces(sheet.decode("utf-8", errors="replace"))
    if not faces:
        raise FontError(f"{family}: no Latin faces")
    staged: list[tuple[int, Path, Path, str]] = []
    try:
        seen: dict[str, bytes] = {}
        for weight, url in faces:
            data = seen.get(url) or opener(url, FETCH_TIMEOUT, MAX_FONT_BYTES)  # variable fonts share one file
            seen[url] = data
            if family in OFFICIAL:
                _check_pinned(url, data, f"{family} {weight}")
            kind = FONT_MAGIC.get(data[:4])
            if kind is None:
                raise FontError(f"{family} {weight}: not a font file")
            ext = {"truetype": "ttf", "opentype": "otf"}.get(kind, kind)
            final = dest / f"{slug(family)}-{weight}.{ext}"
            part = dest / f".{final.name}.part"
            part.write_bytes(data)
            staged.append((weight, part, final, kind))
        _fetch_licence(family, dest, opener)
        for _, part, final, _ in staged:
            part.replace(final)
    finally:
        for _, part, _, _ in staged:
            part.unlink(missing_ok=True)
    return [(weight, final, kind) for weight, _, final, kind in staged]


def font_face_css(family: str, faces: list[tuple[int, Path, str]]) -> str:
    return "".join(f'@font-face {{ font-family: "{family}"; font-style: normal; font-weight: {weight}; '
                   f'font-display: block; src: url("{path.resolve().as_uri()}") format("{kind}"); }}\n'
                   for weight, path, kind in faces)
