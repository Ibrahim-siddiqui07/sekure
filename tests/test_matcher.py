import time

from sekure import matcher, skills


def index_for(skills_root):
    return matcher.build_index(skills.load_catalog(skills_root))


def test_matches_trigger_phrase(skills_root):
    hit = matcher.match("I have a failing test in login, help", index_for(skills_root))
    assert hit == matcher.Match(skill="debug", score=2)


def test_case_and_punctuation_insensitive(skills_root):
    hit = matcher.match("Can you CHECK the UI?!", index_for(skills_root))
    assert hit is not None and hit.skill == "browser"


def test_whole_words_only(skills_root):
    assert matcher.match("rebuilding cache", index_for(skills_root)) is None


def test_no_match_returns_none(skills_root):
    assert matcher.match("what time is it", index_for(skills_root)) is None


def test_tie_is_ambiguous(skills_root):
    assert matcher.match("build it, there's a bug", index_for(skills_root)) is None


def test_disabled_skills_skipped(skills_root):
    idx = index_for(skills_root)
    assert matcher.match("take a screenshot", idx, disabled=frozenset({"browser"})) is None


def test_fast_enough(skills_root):
    idx = index_for(skills_root)
    prompt = "please implement the feature " * 200
    start = time.perf_counter()
    for _ in range(100):
        matcher.match(prompt, idx)
    assert (time.perf_counter() - start) / 100 < 0.005
