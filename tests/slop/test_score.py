import json
import random

import pytest

from sekure.slop import comments, report, score
from sekure.slop.files import lex
from sekure.slop.model import Finding, ToolRun

GRADES = "ABCDE"


def f(path="a.py", line=1, signal="unused-code", tier="A", rule="F401"):
    return Finding(path, line, signal, tier, rule, "m")


def ruff(*findings, error=None):
    return ToolRun("ruff", ("unused-code", "swallowed-error"), tuple(findings), error)


def comment_run(*findings):
    return ToolRun("comments", ("chat-residue", "narrating-comment"), tuple(findings))


@pytest.mark.parametrize("density,grade", [(0, "A"), (2, "A"), (2.01, "B"), (5, "B"), (10, "C"), (20, "D"),
                                           (20.01, "E"), (500, "E")])
def test_bands(density, grade):
    assert score.grade(density) == grade


def test_weighted_density_per_kloc():
    result = score.score([ruff(f(line=1), f(line=2), f(line=3, signal="swallowed-error", tier="B", rule="X"))],
                         logical_lines=1000, files=1)
    assert result.weighted_density == pytest.approx(2.5)
    assert result.grade == "B"
    assert result.signals["unused-code"].count == 2 and result.signals["swallowed-error"].weighted == 0.5


def test_floor_keeps_tiny_inputs_from_jumping_to_e():
    result = score.score([ruff(f())], logical_lines=10, files=1)
    assert result.kloc == pytest.approx(0.2) and result.weighted_density == pytest.approx(5.0)
    assert result.grade == "B"


def test_duplicate_rules_on_one_line_count_once():
    a = f(line=7, signal="swallowed-error", rule="BLE001")
    b = f(line=7, signal="swallowed-error", rule="S110")
    c = f(line=7, signal="swallowed-error", tier="B", rule="Z")
    result = score.score([ruff(c, b, a)], logical_lines=1000, files=1)
    assert result.signals["swallowed-error"].count == 1 and result.weighted_density == pytest.approx(1.0)


def test_determinism_regardless_of_input_order():
    findings = [f(path=p, line=n, signal=s, rule=s) for p in ("b.py", "a.py") for n in (3, 1)
                for s in ("unused-code", "swallowed-error")]
    one = score.score([ruff(*findings)], logical_lines=400, files=2)
    shuffled = findings[:]
    random.Random(7).shuffle(shuffled)
    two = score.score([ruff(*shuffled)], logical_lines=400, files=2)
    assert report.to_json(one) == report.to_json(two)
    assert report.render_text(one) == report.render_text(two)


def test_monotonicity_one_more_finding_never_improves_the_grade():
    rng = random.Random(42)
    for _ in range(200):
        lines = rng.randint(1, 3000)
        findings = [f(line=i, tier=rng.choice("AB")) for i in range(rng.randint(0, 40))]
        before = score.score([ruff(*findings)], logical_lines=lines, files=1)
        extra = f(path="z.py", line=1, tier=rng.choice("AB"))
        after = score.score([ruff(*findings, extra)], logical_lines=lines, files=1)
        assert GRADES.index(after.grade) >= GRADES.index(before.grade)
        assert after.weighted_density >= before.weighted_density


BODY = "".join(f"value_{i} = compute({i})\n" for i in range(150)) + "# ... rest of the code unchanged\n" + \
    "count = 0\n# increment count\ncount += 1\n" + "".join(f"other_{i} = {i}\n" for i in range(100))


def _scan(text):
    lexed = lex(text, "python")
    run = ToolRun("comments", ("chat-residue", "narrating-comment"),
                  tuple(comments.scan_text(text, "python", "a.py")))
    return score.score([run], logical_lines=len(lexed.code_lines), files=1)


def test_size_invariance_file_concatenated_with_itself():
    once, twice = _scan(BODY), _scan(BODY + BODY)
    assert once.logical_lines > 200
    assert twice.weighted_density == pytest.approx(once.weighted_density)
    assert twice.grade == once.grade


def test_not_measured_signals_are_excluded_not_zero():
    result = score.score([ruff(error="ruff not installed"), comment_run(f(signal="chat-residue", rule="c"))],
                         logical_lines=1000, files=1)
    assert result.not_measured == {"ruff": "ruff not installed"}
    assert result.measured == ["comments"]
    assert not result.signals["unused-code"].measured
    assert result.weighted_density == pytest.approx(1.0)
    data = json.loads(report.to_json(result))
    assert data["signals"]["unused-code"] == "not measured"
    assert data["coverage"] == {"measured": ["comments"], "not_measured": {"ruff": "ruff not installed"}}
    text = report.render_text(result)
    assert "not measured: ruff (ruff not installed)" in text
    assert "unused-code" in text and "not measured" in text


def test_nothing_to_scan_has_no_grade():
    result = score.score([comment_run()], logical_lines=0, files=0)
    assert result.grade is None
    assert "nothing to scan" in report.render_text(result)
    assert json.loads(report.to_json(result))["grade"] is None


def test_report_text_lists_grade_signals_and_top_hotspots():
    findings = [f(path="hot.py", line=n) for n in range(1, 13)] + [f(path="cold.py", line=5, tier="B",
                                                                       signal="swallowed-error", rule="X")]
    result = score.score([ruff(*findings)], logical_lines=2000, files=2)
    text = report.render_text(result, scope="repo")
    assert "slop grade: C (uncalibrated)" in text
    assert "weighted density 6.25 per KLOC" in text
    hotspot_lines = [line for line in text.splitlines() if line.startswith("  hot.py:") or line.startswith("  cold.py:")]
    assert len(hotspot_lines) == report.TOP_HOTSPOTS
    assert hotspot_lines[0].startswith("  hot.py:1 unused-code")


def test_json_shape():
    result = score.score([ruff(f())], logical_lines=400, files=1)
    data = json.loads(report.to_json(result, scope="diff", base="abc123"))
    assert data["grade"] == "B" and data["uncalibrated"] is True
    assert data["scope"] == "diff" and data["base"] == "abc123"
    assert data["logical_lines"] == 400 and data["files"] == 1
    assert data["signals"]["unused-code"] == {"tier": "A", "count": 1, "weighted": 1.0}
    assert data["findings"] == [{"path": "a.py", "line": 1, "signal": "unused-code", "tier": "A", "rule": "F401",
                                 "message": "m"}]


# --- per-language denominators: "not measured" must never improve the grade ---

def lang_of(path):
    return "python" if path.endswith(".py") else "js"


def test_unlinted_language_lines_are_left_out_of_the_overall():
    findings = [f(path="a.py", line=n) for n in range(1, 11)]  # 10 weighted on 1 KLOC of Python
    residue = f(path="big.ts", line=1, signal="chat-residue", rule="c")
    languages = {"python": score.Lang(1000, 1, True), "js": score.Lang(5000, 1, False, "biome not installed")}
    result = score.score([ruff(*findings), comment_run(residue)], logical_lines=6000, files=2,
                         languages=languages, lang_of=lang_of)
    alone = score.score([ruff(*findings)], logical_lines=1000, files=1,
                        languages={"python": score.Lang(1000, 1, True)}, lang_of=lang_of)
    assert result.weighted_density == alone.weighted_density == pytest.approx(10.0)
    assert result.grade == alone.grade == "C"
    assert result.graded_lines == 1000 and result.logical_lines == 6000
    py, js = result.languages["python"], result.languages["js"]
    assert (py.grade, py.weighted_density, py.measured) == ("C", pytest.approx(10.0), True)
    assert (js.grade, js.measured, js.reason) == (None, False, "biome not installed")


def test_each_language_gets_its_own_grade():
    findings = [f(path="a.py", line=n) for n in range(1, 4)] + [f(path="b.ts", line=1)]
    languages = {"python": score.Lang(1000, 1, True), "js": score.Lang(1000, 1, True)}
    result = score.score([ruff(*findings)], logical_lines=2000, files=2, languages=languages, lang_of=lang_of)
    assert result.languages["python"].grade == "B" and result.languages["js"].grade == "A"
    assert result.weighted_density == pytest.approx(2.0) and result.grade == "A"


def test_no_linter_ran_means_no_grade():
    languages = {"python": score.Lang(1000, 1, False, "ruff not installed")}
    result = score.score([ruff(error="ruff not installed")], logical_lines=1000, files=1,
                         languages=languages, lang_of=lang_of)
    assert result.grade is None and result.files == 1
    text = report.render_text(result)
    assert "slop grade: not measured" in text and "nothing to scan" not in text
    assert "Python" in text and "ruff not installed" in text


def test_report_shows_languages_and_timing():
    languages = {"python": score.Lang(1000, 1, True), "js": score.Lang(500, 2, False, "biome not installed")}
    result = score.score([ruff()], logical_lines=1500, files=3, languages=languages, lang_of=lang_of)
    result.elapsed_s = 1.234
    text = report.render_text(result)
    assert "Python: A" in text and "TS/JS: not measured (biome not installed)" in text
    assert "scanned 3 files in 1.23 s" in text
    data = json.loads(report.to_json(result))
    assert data["languages"]["js"] == {"grade": None, "weighted_density": None, "files": 2, "logical_lines": 500,
                                       "measured": False, "reason": "biome not installed"}
    assert data["graded_lines"] == 1000


# --- absolute tier-A count: one swallowed error in a large diff must not hide behind the denominator ---

def test_tier_a_count_sits_next_to_the_density():
    findings = [f(path="a.py", line=n) for n in range(1, 4)] + [f(path="a.py", line=9, tier="B", rule="X",
                                                                   signal="broad-catch")]
    result = score.score([ruff(*findings)], logical_lines=5000, files=1)
    assert result.tier_a == 3
    assert "weighted density 0.70 per KLOC; 3 tier-A findings" in report.render_text(result)
    assert json.loads(report.to_json(result))["tier_a_count"] == 3


def test_diff_mode_lists_every_tier_a_finding_even_at_grade_a():
    findings = [f(path=f"m{i}.py", line=1, tier="B", rule="X", signal="broad-catch") for i in range(12)]
    findings.append(f(path="z.py", line=40, signal="swallowed-error", rule="sekure.swallowed-error"))
    result = score.score([ruff(*findings)], logical_lines=20_000, files=13)
    assert result.grade == "A"
    text = report.render_text(result, scope="diff", base="HEAD")
    assert "tier A findings (1):" in text and "  z.py:40 swallowed-error" in text
    assert "tier A findings" not in report.render_text(result, scope="repo")


def test_tier_a_count_covers_only_graded_languages():
    from sekure.slop.score import Lang
    langs = {"python": Lang(1000, 1, True), "js": Lang(1000, 1, False, "biome not installed")}
    found = [f(path="a.py", line=1), f(path="b.ts", line=1), f(path="b.ts", line=2)]
    result = score.score([ruff(*found)], 2000, 2, langs, lambda p: "python" if p.endswith(".py") else "js")
    assert result.tier_a == 1
    assert "1 tier-A findings" in report.render_text(result)
