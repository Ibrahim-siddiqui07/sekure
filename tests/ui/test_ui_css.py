import json
import subprocess
import sys
from pathlib import Path

import pytest

from sekure.ui import css, gates

ROOT = Path(__file__).parents[2]
PROBE = Path(__file__).with_name("linear_probe.py")


def kinds(text):
    return [(t.kind, t.value) for t in css.tokenize(text) if t.kind != "ws"]


def test_tokens_basic():
    assert kinds("a{color:#fff;margin:4px 0 -1.5e1rem 50%}") == [
        ("ident", "a"), ("{", "{"), ("ident", "color"), (":", ":"), ("hash", "fff"), (";", ";"),
        ("ident", "margin"), (":", ":"), ("dimension", "4px"), ("number", "0"), ("dimension", "-1.5e1rem"),
        ("percentage", "50%"), ("}", "}")]


def test_tokens_functions_urls_strings_comments_at():
    got = kinds("/* x\n*/@media (min-width:1px){b{background:url(a.png) rgb(1 2 3);content:'a\\'b'}}")
    assert ("at", "media") in got and ("url", "a.png") in got and ("function", "rgb") in got
    assert ("string", "a\\'b") in got
    assert all(k != "delim" or v not in "/*" for k, v in got)
    assert kinds('url( "q.png" )')[0] == ("function", "url")


def test_line_numbers_follow_comments_and_strings():
    toks = [t for t in css.tokenize("a{\n/*\n\n*/color:\n#000}") if t.kind == "hash"]
    assert toks[0].line == 5


def test_dimension_units_lowercase_and_custom_idents():
    tok = [t for t in css.tokenize("--space-2:12PX") if t.kind == "dimension"][0]
    assert tok.unit == "px" and tok.number == 12
    assert kinds("--space-2")[0] == ("ident", "--space-2")


def test_parse_rules_declarations_and_at_rules():
    sheet = css.parse(
        "a:focus-visible{outline:2px solid var(--c)}\n"
        "@media (prefers-reduced-motion: reduce){*{animation:none!important}}\n"
        "@keyframes k{from{opacity:0}to{opacity:1}}\n"
        "@import url(x.css);\n"
        ".n{color:red;&:hover{color:blue}}\n")
    props = [(d.prop, d.keyframes) for d in sheet.declarations]
    assert ("outline", False) in props and ("animation", False) in props and ("opacity", True) in props
    assert [r.selector[0].value for r in sheet.rules if r.selector[0].kind == "ident"][:1] == ["a"]
    assert [name for name, _, _ in sheet.at_rules] == ["media", "keyframes", "import"]
    anim = [d for d in sheet.declarations if d.prop == "animation"][0]
    assert [t.value for t in anim.value] == ["none"], "!important is dropped"
    assert sum(d.prop == "color" for d in sheet.declarations) == 2, "nested rules are walked"
    assert sheet.errors == []


def test_parse_inline_and_errors():
    sheet = css.parse("color: var(--a); margin : 0 ", inline=True)
    assert [d.prop for d in sheet.declarations] == ["color", "margin"]
    bad = css.parse("a{color red}b{:x}}/* open")
    assert {msg for _, msg in bad.errors} >= {"expected ':' after color", "declaration without a property name",
                                               "unmatched }", "unterminated comment"}
    assert {m for _, m in css.parse("a{b:(c}").errors} >= {"unclosed ( or ["}
    assert {m for _, m in css.parse("a{b:c").errors} == {"unclosed {"}
    assert {m for _, m in css.parse("a{b:'c\n}").errors} == {"unterminated string"}
    assert {m for _, m in css.parse("a{b:url(c").errors} >= {"unterminated url()"}


@pytest.mark.skipif(gates.QUADRATIC_PARSER, reason="this Python's html.parser is quadratic on unclosed tags (fixed in "
                                                   "3.11.14, 3.12.12 and 3.13.6); the ui gates cap HTML at 256 KB here")
def test_parsers_are_linear_on_adversarial_64kb():
    proc = subprocess.run([sys.executable, "-I", str(PROBE), str(ROOT)], capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stderr[-2000:]
    slow = {unit: t for unit, t in json.loads(proc.stdout).items() if t >= 0.5}
    assert not slow, slow
