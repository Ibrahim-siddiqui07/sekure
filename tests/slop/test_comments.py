"""Comment scanner corpus. Fixtures stay string literals here so the repo's own slop run doesn't flag them."""
import pytest

from sekure.slop import comments


def signals(text, lang):
    return [(f.line, f.signal, f.tier) for f in comments.scan_text(text, lang)]


RESIDUE = [
    ("python", "x = 1\n# ... rest of the code unchanged\n"),
    ("js", "const x = 1;\n// ... rest of the code unchanged\n"),
    ("python", "x = 1\n# Here's the updated function with error handling\n"),
    ("js", "x();\n// As an AI language model, I cannot run this\n"),
    ("python", "x = 1\n# rest of the file remains the same\n"),
    ("js", "x();\n// existing code here\n"),
    ("python", "x = 1\n# I hope this helps!\n"),
    ("js", "x();\n/* implementation omitted for brevity */\n"),
    ("python", "x = 1\n# your code goes here\n"),
    ("python", "x = 1\n# I've updated the parser to handle tabs\n"),
    ("js", "x();\n// ...existing methods\n"),
]


@pytest.mark.parametrize("lang,text", RESIDUE)
def test_chat_residue_is_tier_a(lang, text):
    assert signals(text, lang) == [(2, "chat-residue", "A")]


NOT_RESIDUE = [
    ("python", "x = 1\n# The rest of the function handles retries.\n"),
    ("python", "x = 1\n# keep the original order; callers rely on it\n"),
    ("js", 'const s = "// ... rest of the code unchanged";\n'),
    ("js", "const t = `\n// ... rest of the code unchanged\n`;\n"),
    ("python", 's = "# rest of the code unchanged"\n'),
    ("python", 's = """\n# rest of the code unchanged\n"""\n'),
    ("python", "x = 1\n# AI model weights are loaded lazily\n"),
    ("python", "x = 1\n# Here is where the retry loop starts\n"),
    ("js", "x();\n// Let the caller decide\n"),
]


@pytest.mark.parametrize("lang,text", NOT_RESIDUE)
def test_not_residue(lang, text):
    assert signals(text, lang) == []


NARRATING = [
    ("python", "i = 0\n# increment i\ni += 1\n", 2),
    ("python", "def f(result):\n    # return the result\n    return result\n", 2),
    ("python", "users = []\n# loop over users\nfor user in users:\n    pass\n", 2),
    ("python", "count = 0\ncount += 1  # increment count\n", 2),
    ("python", "import os\n# get the user\nuser = get_user(os)\n", 2),
    ("js", "let i = 0;\n// increment i\ni++;\n", 2),
    ("js", "let user;\n// check if user is null\nif (user === null) {}\n", 2),
    ("js", "const items = [];\n// return the items\nreturn items;\n", 2),
]


@pytest.mark.parametrize("lang,text,line", NARRATING)
def test_narrating_comment_is_tier_b(lang, text, line):
    assert signals(text, lang) == [(line, "narrating-comment", "B")]


NOT_NARRATING = [
    ("python", "# retry because the API rate-limits\nretry(call)\n"),
    ("python", "i = 0\n# increment i\n\ni += 1\n"),
    ("python", "# Walk the list in reverse so removals\n# do not shift indexes\nfor i in reversed(range(n)):\n    pass\n"),
    ("python", "# fallback for legacy clients\nclient = legacy_client()\n"),
    ("python", "import os  # noqa: F401\n"),
    ("python", "x = f()  # type: ignore\n"),
    ("python", "# TODO: increment i\ni += 1\n"),
    ("python", "# i += 1\ni += 1\n"),
    ("python", "# increment\ni += 1\n"),
    ("python", "#!/usr/bin/env python3\nimport sys\n"),
    ("js", "// eslint-disable-next-line no-console\nconsole.log(x);\n"),
    ("js", "/**\n * Returns the user.\n */\nfunction getUser() {}\n"),
    ("js", "// Must stay sorted: binary search depends on it\nitems.sort();\n"),
    ("js", "// see https://example.com/issue/12\nfixUser(user);\n"),
]


@pytest.mark.parametrize("lang,text", NOT_NARRATING)
def test_not_narrating(lang, text):
    assert "narrating-comment" not in {signal for _, signal, _ in signals(text, lang)}


def test_findings_carry_path_and_message():
    from sekure.slop.files import Source, lex
    src = Source("a.py", "python", "i = 0\n# increment i\ni += 1\n# ... rest of the code unchanged\n")
    found = comments.scan(src, lex(src.text, src.lang))
    assert [(f.path, f.rule) for f in found] == [("a.py", "sekure.narrating-comment"), ("a.py", "sekure.chat-residue")]
    assert all(f.message for f in found)


def test_very_long_comment_is_bounded():
    text = "x = 1\n# " + "rest of " * 50_000 + "\n"
    assert signals(text, "python") == []  # never hangs; only the first characters are matched


# --- suppressions without a reason (adapted from the user's earlier scorer) ---

UNEXPLAINED = [
    ("python", "x = 1  # noqa: S608\n"),
    ("python", "x = 1  # noqa\n"),
    ("python", "x = 1  # type: ignore[arg-type]\n"),
    ("python", "x = 1  # pyright: ignore\n"),
    ("python", "x = 1  # NOQA: F401, E501\n"),
    ("js", "x();  // eslint-disable-line no-console\n"),
    ("js", "x();  // @ts-ignore\n"),
    ("js", "x();  // @ts-expect-error\n"),
    ("js", "x();  /* eslint-disable */\n"),
    ("js", "x();  // biome-ignore lint/suspicious/noConsole:\n"),
]


@pytest.mark.parametrize("lang,text", UNEXPLAINED)
def test_suppression_without_a_reason_is_tier_a(lang, text):
    assert signals(text, lang) == [(1, "unexplained-suppression", "A")]


EXPLAINED = [
    ("python", "x = 1  # noqa: S608 (fixed query)\n"),
    ("python", "x = 1  # type: ignore[arg-type]  # asyncpg's stub is wrong\n"),
    ("python", "import os  # noqa: F401 - re-exported for callers\n"),
    ("js", "x();  // eslint-disable-line no-console -- a bench prints\n"),
    ("js", "x();  // @ts-expect-error the stub is wrong\n"),
    ("js", "x();  // biome-ignore lint/suspicious/noConsole: the CLI prints\n"),
    ("python", "x = 1  # we never noqa here\n"),
    ("python", 's = "# noqa"\n'),
    ("js", 'const s = "// @ts-ignore";\n'),
]


@pytest.mark.parametrize("lang,text", EXPLAINED)
def test_explained_or_absent_suppression(lang, text):
    assert signals(text, lang) == []


# --- work markers ---

@pytest.mark.parametrize("lang,text", [
    ("python", "x = 1\n# TODO: handle retries\n"),
    ("python", "x = 1  # FIXME later\n"),
    ("js", "x();\n// HACK around the parser\n"),
    ("js", "x();\n/* XXX unclear */\n"),
])
def test_markers_are_low_weight_tier_b(lang, text):
    found = comments.scan_text(text, lang)
    assert [(f.signal, f.tier) for f in found] == [("todo-marker", "B")]
    assert found[0].weight < 0.5


@pytest.mark.parametrize("lang,text", [
    ("python", 'x = "TODO"\n'),
    ("python", "x = 1\n# todos are tracked in the issue tracker\n"),
    ("js", "x();\n// the TODOS list\n"),
])
def test_not_markers(lang, text):
    assert signals(text, lang) == []
