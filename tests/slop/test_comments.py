"""Comment scanner corpus. Fixtures stay string literals here so the repo's own slop run doesn't flag them."""
import pytest

from sekure.slop import comments


def candidates(text, lang):
    from sekure.slop.files import lex
    return comments.narrating_lines(lex(text, lang))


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
def test_narrating_comment_is_a_candidate(lang, text, line):
    assert candidates(text, lang) == [line]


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
    assert candidates(text, lang) == []


def test_findings_carry_path_and_message():
    from sekure.slop.files import Source, lex
    src = Source("a.py", "python", THREE + "# ... rest of the code unchanged\n")
    found = comments.scan(src, lex(src.text, src.lang))
    assert [(f.line, f.rule) for f in found] == [(2, "sekure.narrating-comment"), (4, "sekure.narrating-comment"),
                                                 (6, "sekure.narrating-comment"), (8, "sekure.chat-residue")]
    assert all(f.path == "a.py" and f.message for f in found)


# --- the per-file threshold and step narration (research: MDPI Narrative Comment rule, >= 3 per file) ---

THREE = "i = 0\n# increment i\ni += 1\n# Step 2: return the total\ntotal = i\n# Initialize the cache\ncache = {}\n"


def test_fewer_than_three_narrating_comments_in_a_file_are_not_counted():
    two = "i = 0\n# increment i\ni += 1\n# Initialize the cache\ncache = {}\n"
    assert candidates(two, "python") == [2, 4]
    assert signals(two, "python") == []
    assert signals(THREE, "python") == [(2, "narrating-comment", "B"), (4, "narrating-comment", "B"),
                                        (6, "narrating-comment", "B")]


@pytest.mark.parametrize("lang,text", [
    ("python", "x = 1\n# Step 1: load the config\nload()\n"),
    ("python", "x = 1\n# First, we open the file\nopen_it()\n"),
    ("python", "x = 1\n# Now we loop over the rows\nrun()\n"),
    ("python", "x = 1\n# Here we build the index\nrun()\n"),
    ("js", "x();\n// This function returns the user\nfunction getUser() {}\n"),
    ("python", "x = 1\n# Calculate the result\nrun()\n"),
    ("js", "x();\n// Create a new session\nrun();\n"),
    ("python", "x = 1\n# Return the result\nreturn_it()\n"),
])
def test_step_narration_patterns(lang, text):
    assert candidates(text, lang) == [2]


@pytest.mark.parametrize("lang,text", [
    ("python", "x = 1\n# Step 1 must run before the lock is taken\nload()\n"),
    ("python", "x = 1\n# Now we can drop the lock because nobody else reads it\nrun()\n"),
    ("python", "x = 1\n# Return early: the cache is cold\nrun()\n"),
    ("python", "x = 1\n# Create a new session only on retry\nrun()\n"),
    ("python", 's = "# Step 1: load the config"\n'),
])
def test_not_step_narration(lang, text):
    assert candidates(text, lang) == []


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


# --- file-level suppressions silence a whole file: always counted (review item 4) ---

@pytest.mark.parametrize("lang,text,line", [
    ("python", "# ruff: noqa\nimport os\n", 1),
    ("python", "import os\n# ruff: noqa: F401\n", 2),
    ("python", "# flake8: noqa\nimport os\n", 1),
    ("python", "# mypy: ignore-errors\nimport os\n", 1),
    ("python", "# type: ignore\nimport os\n", 1),
    ("js", "/* eslint-disable */\nconst a = 1;\n", 1),
    ("js", "// @ts-nocheck\nconst a = 1;\n", 1),
    ("js", "// biome-ignore-all lint: x\nconst a = 1;\n", 1),
])
def test_unexplained_file_level_suppression_is_tier_a(lang, text, line):
    assert (line, "unexplained-suppression", "A") in signals(text, lang)


@pytest.mark.parametrize("lang,text", [
    ("python", "# ruff: noqa  generated by protoc, regenerated in CI\nimport os\n"),
    ("python", "# flake8: noqa - vendored upstream module\nimport os\n"),
    ("python", "# mypy: ignore-errors  vendored upstream module\nimport os\n"),
    ("js", "/* eslint-disable -- generated client, do not lint */\nconst a = 1;\n"),
    ("js", "// @ts-nocheck legacy module awaiting migration\nconst a = 1;\n"),
])
def test_explained_file_level_suppression_still_counts_as_tier_b(lang, text):
    assert signals(text, lang) == [(1, "file-suppression", "B")]


@pytest.mark.parametrize("lang,text", [
    ("python", "import os\nx = os.sep  # type: ignore[attr-defined]  stub is wrong\n"),
    ("python", "import os\n# type: ignore  only line-level once code started\nx = 1\n"),
    ("js", "const a = 1; // eslint-disable-line no-console -- debug build only\n"),
    ("js", "/* eslint-disable no-console -- CLI entry point prints */\nconst a = 1;\n"),
])
def test_line_level_or_rule_scoped_suppressions_are_not_file_level(lang, text):
    assert "file-suppression" not in {signal for _, signal, _ in signals(text, lang)}
