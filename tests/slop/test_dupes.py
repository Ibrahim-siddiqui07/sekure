import pytest

from sekure.slop import dupes
from sekure.slop.files import Source

BLOCK = "".join(f"total_{i} = compute(value_{i}, factor={i})\n" for i in range(10))


def src(path, text, lang="python"):
    return Source(path, lang, text)


def test_a_block_copied_across_files_is_found_in_both():
    blocks = dupes.find([src("a.py", "x = 1\n" + BLOCK), src("b.py", BLOCK + "y = 2\n")])
    assert [(b.path, b.start, b.end, b.lines) for b in blocks] == [("a.py", 2, 11, 10), ("b.py", 1, 10, 10)]
    assert blocks[0].other == ("b.py", 1)


def test_short_runs_are_not_duplicates():
    short = "".join(f"v_{i} = f({i})\n" for i in range(7))
    assert dupes.find([src("a.py", short), src("b.py", short)]) == []


def test_trivial_import_comment_and_blank_lines_are_skipped():
    padded = "import os\nfrom x import y\n# note\n\n}\n)\n" * 3
    assert dupes.find([src("a.py", padded), src("b.py", padded)]) == []


def test_whitespace_is_normalized_and_skipped_lines_do_not_break_a_run():
    spaced = BLOCK.replace(" = ", "   =   ").replace("\n", "\n\n# c\n", 3)
    blocks = dupes.find([src("a.py", BLOCK), src("b.py", spaced)])
    assert [b.path for b in blocks] == ["a.py", "b.py"]
    assert blocks[1].lines == 10


def test_a_block_repeated_in_one_file_counts():
    blocks = dupes.find([src("a.py", BLOCK + "z = 0\n" + BLOCK)])
    assert [(b.start, b.lines) for b in blocks] == [(1, 10), (12, 10)]


def test_test_files_are_left_out():
    assert dupes.find([src("tests/test_a.py", BLOCK), src("tests/test_b.py", BLOCK)]) == []


def test_over_the_line_cap_is_not_measured(monkeypatch):
    monkeypatch.setattr(dupes, "MAX_LINES", 15)
    with pytest.raises(dupes.TooLarge):
        dupes.find([src("a.py", BLOCK), src("b.py", BLOCK)])


def test_js_and_python_share_the_pass():
    js = "".join(f"const total{i} = compute(value{i}, {i});\n" for i in range(9))
    blocks = dupes.find([src("a.ts", js, "js"), src("b.js", js, "js")])
    assert [b.path for b in blocks] == ["a.ts", "b.js"]


@pytest.mark.parametrize("separator", ["\x0c", "\x85", " ", "\x1c"])
def test_unicode_line_breaks_do_not_shift_lines(separator):
    """Review: splitlines() splits on \\f, \\x85 and U+2028 too, so line numbers drifted from the linters'."""
    from sekure.slop import dupes as d
    from sekure.slop.files import Source
    block = "".join(f"v{i} = v{i-1} * {i} + {i}\n" for i in range(1, 9))
    found = d.find([Source("a.py", "python", f"x = 1  # page{separator}break\n" + block),
                    Source("b.py", "python", "x = 1\n" + block)])
    assert [(b.path, b.start, b.end) for b in found] == [("a.py", 2, 9), ("b.py", 2, 9)]


def test_generated_header_counts_real_lines():
    from sekure.slop import files
    assert files._generated("a = 1\x0c\x0c\x0c\x0c\x0c\n# @generated\n", "python")
