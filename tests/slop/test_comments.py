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
    assert signals(text, lang) == []


def test_findings_carry_path_and_message():
    from sekure.slop.files import Source, lex
    src = Source("a.py", "python", "i = 0\n# increment i\ni += 1\n# ... rest of the code unchanged\n")
    found = comments.scan(src, lex(src.text, src.lang))
    assert [(f.path, f.rule) for f in found] == [("a.py", "sekure.narrating-comment"), ("a.py", "sekure.chat-residue")]
    assert all(f.message for f in found)


def test_very_long_comment_is_bounded():
    text = "x = 1\n# " + "rest of " * 50_000 + "\n"
    assert signals(text, "python") == []  # never hangs; only the first characters are matched
