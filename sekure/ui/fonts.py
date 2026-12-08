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
    marker = LICENCE_MARKERS.get(licence.split(" ")[0])
    return bool(marker) and marker in text.lower()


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


def licence_path(family: str, dest: Path) -> Path:
    return dest / f"{slug(family)}-LICENSE.txt"


def _fetch_licence(family: str, dest: Path, opener: Opener) -> tuple[Path, bool]:
    """The family's licence text from the Google Fonts repo; a generated notice (and False) if it cannot be had."""
    path = licence_path(family, dest)
    if path.is_file():
        return path, True
    url = licence_url(family)
    try:
        text = opener(url, FETCH_TIMEOUT, MAX_LICENCE_BYTES).decode("utf-8")
        if "\x00" in text or len(text.strip()) < 100 or not licence_verified(text, FREE_FONTS[family][0]):
            raise FontError(f"the licence file does not state {FREE_FONTS[family][0]}")
        path.write_text(text, encoding="utf-8")
        return path, True
    except (FontError, UnicodeDecodeError):
        if family in OFFICIAL:   # an allow-listed release is used only with its verified licence
            raise FontError(f"{family}: the licence at {url} could not be verified as {FREE_FONTS[family][0]}") from None
        path.write_text(f"{family} is licensed under {FREE_FONTS[family][0]}.\nFull text: {url}\n"
                        "Sekure could not download the licence text; fetch it before shipping the font.\n",
                        encoding="utf-8")
        return path, False


def fetch(family: str, dest: Path, opener: Opener | None = None) -> list[tuple[int, Path, str]]:
    """Download the Latin faces of a free family, and its licence, into dest (once; later calls reuse the files)."""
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
        raise FontError(f"no Latin faces for {family}")
    out, seen = [], {}
    for weight, url in faces:
        data = seen.get(url) or opener(url, FETCH_TIMEOUT, MAX_FONT_BYTES)  # variable fonts share one file
        seen[url] = data
        kind = FONT_MAGIC.get(data[:4])
        if kind is None:
            raise FontError(f"{family} {weight}: not a font file")
        ext = {"truetype": "ttf", "opentype": "otf"}.get(kind, kind)
        path = dest / f"{slug(family)}-{weight}.{ext}"
        path.write_bytes(data)
        out.append((weight, path, kind))
    _fetch_licence(family, dest, opener)
    return out


def font_face_css(family: str, faces: list[tuple[int, Path, str]]) -> str:
    return "".join(f'@font-face {{ font-family: "{family}"; font-style: normal; font-weight: {weight}; '
                   f'font-display: block; src: url("{path.resolve().as_uri()}") format("{kind}"); }}\n'
                   for weight, path, kind in faces)
