"""Deterministic quality gates for an HTML/CSS master. Each gate returns pass/fail plus file:line findings."""
from __future__ import annotations

import sys
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from .. import fsutil
from . import css

MAX_HTML_BYTES = 2 * 1024 * 1024
# html.parser is quadratic on unclosed tags ("<a <a <a…") before these patch releases (measured with uv's CPython
# builds: 3.11.13, 3.12.11 and 3.13.5 are slow; 3.11.14, 3.12.12 and 3.13.6 are linear). On 3.11.0 hostile input
# takes 0.6 s at 8 KB, 2.6 s at 16 KB, 10 s at 32 KB and 50 s at 64 KB, so slow Pythons parse at most 16 KB.
PARSER_FIXED = {(3, 11): 14, (3, 12): 12, (3, 13): 6}
SLOW_PARSER_MAX_BYTES = 16 * 1024


def quadratic_parser(version: tuple = tuple(sys.version_info[:3])) -> bool:
    fixed = PARSER_FIXED.get(tuple(version[:2]))
    return fixed is not None and version[2] < fixed


QUADRATIC_PARSER = quadratic_parser()
MAX_CSS_BYTES = 1024 * 1024
CONTRAST_TEXT = 4.5
CONTRAST_LARGE = 3.0
LARGE_PX = 24.0
LARGE_BOLD_PX = 18.66
BOLD = 700

VOID = frozenset("area base br col embed hr img input link meta source track wbr".split())
UNLABELLED_INPUT_TYPES = frozenset({"hidden", "submit", "button", "reset", "image"})
COLOR_FUNCTIONS = frozenset({"rgb", "rgba", "hsl", "hsla", "hwb", "lab", "lch", "oklab", "oklch", "color",
                             "color-mix", "light-dark"})
NAMED_COLORS = frozenset((
    "aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood "
    "cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod "
    "darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon "
    "darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet deeppink deepskyblue dimgray "
    "dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gray green "
    "greenyellow grey honeydew hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon "
    "lightblue lightcoral lightcyan lightgoldenrodyellow lightgray lightgreen lightgrey lightpink lightsalmon "
    "lightseagreen lightskyblue lightslategray lightslategrey lightsteelblue lightyellow lime limegreen linen magenta "
    "maroon mediumaquamarine mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen "
    "mediumturquoise mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive "
    "olivedrab orange orangered orchid palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru "
    "pink plum powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen "
    "seashell sienna silver skyblue slateblue slategray slategrey snow springgreen steelblue tan teal thistle tomato "
    "turquoise violet wheat white whitesmoke yellow yellowgreen").split())
COLOR_PROPS = ("color", "background", "border", "outline", "box-shadow", "text-shadow", "fill", "stroke",
               "caret-color", "accent-color", "text-decoration", "column-rule", "text-emphasis")
SPACING_PROPS = ("margin", "padding", "gap", "row-gap", "column-gap")
FONT_SIZE_PROPS = frozenset({"font", "font-size"})
LENGTH_UNITS = frozenset({"px", "rem", "em", "pt", "pc", "cm", "mm", "in", "q", "ch", "ex", "ic", "lh", "rlh", "cap",
                          "vw", "vh", "vmin", "vmax", "svw", "svh", "lvw", "lvh", "dvw", "dvh", "cqw", "cqh", "cqi",
                          "cqb", "cqmin", "cqmax"})
MOTION_PROPS = ("animation", "transition")


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    message: str

    def render(self) -> str:
        return f"{self.file}:{self.line}: {self.message}" if self.line else f"{self.file}: {self.message}"


@dataclass
class Gate:
    name: str
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.findings

    def to_dict(self) -> dict:
        return {"name": self.name, "passed": self.passed, "findings": [asdict(f) for f in self.findings],
                "notes": self.notes}


# ---------- HTML ----------

@dataclass
class Stylesheet:
    file: str
    text: str
    line: int = 1
    inline: bool = False


class _MasterParser(HTMLParser):
    def __init__(self, name: str) -> None:
        super().__init__(convert_charrefs=True)
        self.name = name
        self.stack: list[tuple[str, int]] = []
        self.open_count: dict[str, int] = {}
        self.parse: list[Finding] = []
        self.a11y: list[Finding] = []
        self.ids: set[str] = set()
        self.label_for: set[str] = set()
        self.inputs: list[tuple[str, int]] = []
        self.has_main = False
        self.has_doctype = False
        self.styles: list[Stylesheet] = []
        self.links: list[tuple[str, int]] = []
        self._in_style = False

    def _finding(self, bucket: list[Finding], message: str) -> None:
        bucket.append(Finding(self.name, self.getpos()[0], message))

    def handle_decl(self, decl: str) -> None:
        if decl.lower().startswith("doctype"):
            self.has_doctype = True

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag, attrs)
        if tag not in VOID:
            self._push(tag)
        if tag == "style":
            self._in_style = True

    def _push(self, tag: str) -> None:
        self.stack.append((tag, self.getpos()[0]))
        self.open_count[tag] = self.open_count.get(tag, 0) + 1

    def _pop(self) -> tuple[str, int]:
        tag, line = self.stack.pop()
        self.open_count[tag] -= 1
        return tag, line

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._open(tag, attrs)

    def _open(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {k: (v or "") for k, v in attrs}
        line = self.getpos()[0]
        if "id" in attr:
            if attr["id"] in self.ids:
                self._finding(self.parse, f"duplicate id {attr['id']!r}")
            self.ids.add(attr["id"])
        if tag == "main" or attr.get("role") == "main":
            self.has_main = True
        if tag == "img" and "alt" not in attr:
            self._finding(self.a11y, "<img> without alt")
        if tag == "label" and attr.get("for"):
            self.label_for.add(attr["for"])
        if tag in ("input", "select", "textarea") and attr.get("type", "").lower() not in UNLABELLED_INPUT_TYPES:
            labelled = self.open_count.get("label", 0) or attr.get("aria-label") \
                or attr.get("aria-labelledby") or attr.get("title")
            if not labelled:
                self.inputs.append((attr.get("id", ""), line))
        if tag == "link" and "stylesheet" in attr.get("rel", "").lower().split():
            self.links.append((attr.get("href", ""), line))
        if "style" in attr:
            self.styles.append(Stylesheet(self.name, attr["style"], line, inline=True))

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self._in_style = False
        if tag in VOID:
            return
        if not self.open_count.get(tag):
            self._finding(self.parse, f"stray </{tag}>")
            return
        while self.stack[-1][0] != tag:  # each element is popped once: linear overall
            open_tag, line = self._pop()
            self.parse.append(Finding(self.name, line, f"<{open_tag}> is not closed"))
        self._pop()

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self.styles.append(Stylesheet(self.name, data, self.getpos()[0]))

    def finish(self) -> None:
        self.close()
        for tag, line in self.stack:
            self.parse.append(Finding(self.name, line, f"<{tag}> is not closed"))
        if not self.has_doctype:
            self.parse.append(Finding(self.name, 1, "missing <!doctype html>"))
        if not self.has_main:
            self.a11y.append(Finding(self.name, 0, "no <main> landmark"))
        for ident, line in self.inputs:
            if not ident or ident not in self.label_for:
                self.a11y.append(Finding(self.name, line, "form control without a label"))


def parse_master(html: str, name: str) -> _MasterParser:
    parser = _MasterParser(name)
    try:
        parser.feed(html)
    except AssertionError as exc:   # some html.parser versions (3.11.0) assert on malformed declarations like "<!["
        parser.parse.append(Finding(name, 0, f"the HTML could not be parsed ({exc}); fix malformed markup"))
        return parser
    parser.finish()
    return parser


def _linked_sheet(master: Path, href: str, line: int, problems: list[Finding]) -> Stylesheet | None:
    name = master.name
    if not href or "://" in href or href.startswith(("/", "//", "data:")) or ":" in href.split("/")[0]:
        problems.append(Finding(name, line, f"stylesheet {href!r} is not a local file next to the master"))
        return None
    base = master.parent.resolve()
    target = (base / href.split("?")[0].split("#")[0]).resolve()
    if not target.is_relative_to(base):
        problems.append(Finding(name, line, f"stylesheet {href!r} is outside the master's folder"))
        return None
    try:
        data = fsutil.read_capped(target, MAX_CSS_BYTES)
    except (OSError, ValueError) as exc:
        problems.append(Finding(name, line, f"stylesheet {href!r} unreadable: {exc}"))
        return None
    if data is None:
        problems.append(Finding(name, line, f"stylesheet {href!r} not found"))
        return None
    return Stylesheet(str(target.relative_to(base)), data.decode("utf-8", errors="replace"))


# ---------- CSS gates ----------

def _matches(prop: str, families: tuple[str, ...]) -> bool:
    return any(prop == f or prop.startswith(f + "-") for f in families)


def _literal_findings(decl: css.Declaration) -> list[str]:
    if decl.prop.startswith("--") or decl.keyframes:
        return []
    found = []
    color_prop = _matches(decl.prop, COLOR_PROPS)
    spacing_prop = decl.prop in FONT_SIZE_PROPS or _matches(decl.prop, SPACING_PROPS)
    for tok in decl.value:
        if tok.kind == "hash":
            found.append(f"literal colour #{tok.value} in {decl.prop}")
        elif tok.kind == "function" and tok.value in COLOR_FUNCTIONS:
            found.append(f"literal colour {tok.value}() in {decl.prop}")
        elif color_prop and tok.kind == "ident" and tok.value.lower() in NAMED_COLORS:
            found.append(f"literal colour {tok.value} in {decl.prop}")
        elif spacing_prop and tok.kind == "dimension" and tok.unit in LENGTH_UNITS and tok.number != 0:
            found.append(f"literal {tok.value} in {decl.prop}")
        elif spacing_prop and tok.kind == "percentage" and tok.number not in (0, 100):
            found.append(f"literal {tok.value} in {decl.prop}")
    return found


def _has_motion(decl: css.Declaration) -> bool:
    if not _matches(decl.prop, MOTION_PROPS):
        return False
    meaningful = [t for t in decl.value if t.kind not in ("ws", ",")]
    return not all((t.kind == "ident" and t.value.lower() in ("none", "initial", "unset", "inherit"))
                   or (t.kind == "dimension" and t.number == 0) or (t.kind == "number" and t.number == 0)
                   for t in meaningful)


def _focus_visible(rule: css.Rule) -> bool:
    sel = rule.selector
    return any(a.kind == ":" and b.kind == "ident" and b.value.lower() == "focus-visible" for a, b in zip(sel, sel[1:]))


def _reduced_motion_media(name: str, prelude: tuple[css.Token, ...]) -> bool:
    return name == "media" and any(t.kind == "ident" and t.value.lower() == "prefers-reduced-motion" for t in prelude)


# ---------- entry points ----------

def static_gates(master: Path) -> list[Gate]:
    """parse, tokens, a11y, focus and motion gates from the master's files."""
    name = master.name
    raw = fsutil.read_capped(master, MAX_HTML_BYTES)
    if raw is None:
        raise FileNotFoundError(f"{master} not found")
    if QUADRATIC_PARSER and len(raw) > SLOW_PARSER_MAX_BYTES:
        version = ".".join(str(v) for v in sys.version_info[:3])
        message = (f"{name} is {len(raw) // 1024} KB, over 16 KB: Python {version}'s html.parser is quadratic on "
                   "unclosed tags, so the ui gates refuse large HTML here (fixed in Python 3.11.14, 3.12.12 and "
                   "3.13.6). Split the master or use a newer Python.")
        return [Gate("parse", [Finding(name, 0, message)])]
    parser = parse_master(raw.decode("utf-8", errors="replace"), name)
    parse_gate = Gate("parse", list(parser.parse))
    sheets = list(parser.styles)
    for href, line in parser.links:
        sheet = _linked_sheet(master, href, line, parse_gate.findings)
        if sheet:
            sheets.append(sheet)
    token_gate, focus_gate, motion_gate = Gate("tokens"), Gate("focus"), Gate("motion")
    focus = reduced = False
    motion_line: tuple[str, int] | None = None
    for sheet in sheets:
        parsed = css.parse(sheet.text, sheet.line, inline=sheet.inline)
        parse_gate.findings.extend(Finding(sheet.file, line, f"CSS: {msg}") for line, msg in parsed.errors)
        for decl in parsed.declarations:
            token_gate.findings.extend(Finding(sheet.file, decl.line, m) for m in _literal_findings(decl))
            if motion_line is None and _has_motion(decl):
                motion_line = (sheet.file, decl.line)
        focus = focus or any(_focus_visible(rule) for rule in parsed.rules)
        reduced = reduced or any(_reduced_motion_media(n, p) for n, p, _ in parsed.at_rules)
    if not focus:
        focus_gate.findings.append(Finding(name, 0, "no :focus-visible style"))
    if motion_line and not reduced:
        motion_gate.findings.append(Finding(motion_line[0], motion_line[1],
                                            "animation/transition without @media (prefers-reduced-motion)"))
    return [parse_gate, token_gate, Gate("a11y", list(parser.a11y)), focus_gate, motion_gate]


def _luminance(rgb: list[float]) -> float:
    def channel(c: float) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(c) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: list[float], bg: list[float]) -> float:
    alpha = fg[3] if len(fg) > 3 else 1.0
    blended = [fg[k] * alpha + bg[k] * (1 - alpha) for k in range(3)]
    hi, lo = sorted((_luminance(blended), _luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def ref_name(cap: dict, index: int) -> str:
    """The nearest data-ref at or above an element, for readable findings."""
    names = {v: k for k, v in sorted(cap.get("refs", {}).items())}
    els = cap["els"]
    probe = index
    while probe >= 0:
        if probe in names:
            label = names[probe]
            return f"e{index} ({label})" if probe == index else f"e{index} (in {label})"
        probe = els[probe]["p"]
    return f"e{index}"


def capture_gates(name: str, caps: dict[str, dict]) -> list[Gate]:
    """overflow and contrast, from the master's own capture at each width."""
    overflow, contrast = Gate("overflow"), Gate("contrast")
    for width in sorted(caps, key=int, reverse=True):
        cap = caps[width]
        vp = cap["vp"]
        if vp["sw"] > vp["cw"]:
            overflow.findings.append(Finding(name, 0, f"{width}px: page scrolls sideways ({vp['sw']:.0f} > "
                                                      f"{vp['cw']:.0f})"))
        for el in cap["els"]:
            if not (el["v"] and el["t"]):
                continue
            if el["bi"]:
                contrast.notes.append(f"{width}px: {ref_name(cap, el['i'])} text over an image or gradient, "
                                      "contrast not checked")
                continue
            ratio = contrast_ratio(el["c"], el["eb"])
            large = el["fs"] >= LARGE_PX or (el["fs"] >= LARGE_BOLD_PX and el["fw"] >= BOLD)
            need = CONTRAST_LARGE if large else CONTRAST_TEXT
            if ratio < need:
                contrast.findings.append(Finding(name, 0, f"{width}px: {ref_name(cap, el['i'])} contrast "
                                                          f"{ratio:.2f} < {need}"))
    return [overflow, contrast]
