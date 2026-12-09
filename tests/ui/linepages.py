"""Synthetic pages for the lines-and-bands checks: one divider drawn 6 ways and one highlight band drawn 3 ways
(UI-2.6, D1). Numbers only; no text from any reference."""
from __future__ import annotations

LINE = "rgba(255,255,255,.078)"    # the step-card divider: white at 7.8% over #212121
BAND = "rgba(255,255,255,.08)"     # the code-line bar: white at 8% over #0a0a0a

BASE = """
* { box-sizing: content-box; }
body { margin: 0; background: #111; }
section { width: 760px; padding: 20px; background: #181818; font: 13px/1.4 sans-serif; color: #ababb3; }
.card { width: 400px; background: #212121; border-radius: 14px; overflow: hidden; }
.head { height: 48px; padding: 0 12px; display: flex; align-items: center; color: #fafafa; }
.body { height: 60px; padding: 10px 12px; }
.code { margin-top: 20px; width: 586px; padding: 14px 0; background: #0a0a0a; border-radius: 14px;
        font: 12px/22px monospace; }
.line { height: 22px; padding: 0 16px; }
hr.rule { margin: 0; height: 0; border: 0; border-top: 1px solid %(line)s; }
""" % {"line": LINE}

DIVIDERS = {
    "border": f".head {{ border-bottom: 1px solid {LINE}; }}",
    "inset shadow": f".body {{ box-shadow: inset 0 1px 0 0 {LINE}; }}",
    "offset shadow": f".head {{ box-shadow: 0 1px 0 0 {LINE}; }}",
    "::before": f'.body {{ position: relative; }} .body::before {{ content: ""; position: absolute; left: 0; right: 0; '
                f"top: 0; height: 1px; background: {LINE}; }}",
    "gradient": f".body {{ background-image: linear-gradient({LINE}, {LINE}); background-size: 100% 1px; "
                "background-repeat: no-repeat; }",
    "hr": "",
}
BANDS = {
    "background": f".hl {{ background: {BAND}; }}",
    "::before": f'.hl {{ position: relative; }} .hl::before {{ content: ""; position: absolute; inset: 0; background: {BAND}; }}',
    "gradient": f".code {{ background-image: linear-gradient(to bottom, transparent 58px, {BAND} 58px, {BAND} 80px, "
                "transparent 80px); }",
}


def page(divider: str | None = None, band: str | None = None) -> str:
    """A card with a header and body, and a code block of four lines; `divider` and `band` name the drawing method
    (None: not drawn)."""
    css = BASE + (DIVIDERS[divider] if divider else "") + (BANDS[band] if band else "")
    rule = '<hr class="rule">' if divider == "hr" else ""
    return (f"<!doctype html><html><head><style>{css}</style></head><body>"
            '<section data-ref="root">'
            f'<div class="card" data-ref="card"><div class="head">Header label</div>{rule}'
            '<div class="body">Body placeholder text on one line</div></div>'
            '<div class="code" data-ref="code"><div class="line">first line of code</div>'
            '<div class="line">second line</div><div class="line hl">third line, the highlighted one</div>'
            '<div class="line">fourth line</div></div>'
            "</section></body></html>")
