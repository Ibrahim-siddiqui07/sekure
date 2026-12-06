import json

from evals import routing


def test_skill_from_stream_finds_first_skill_call():
    lines = [
        "not json",
        json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}}),
        json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Skill", "input": {"skill": "sekure:debug"}}]}}),
    ]
    assert routing.skill_from_stream(lines) == "sekure:debug"
    assert routing.as_sekure("sekure:debug") == "debug"
    assert routing.as_sekure("debug") == "other:debug"  # built-in with the same short name
    assert routing.as_sekure("none") == "none"
    assert routing.skill_from_stream(["{}"]) == "none"


def test_offline_scores(tmp_path):
    cases = [{"prompt": "fix this bug", "skill": "debug"}, {"prompt": "hello", "skill": "none"},
             {"prompt": "fix this bug", "skill": "build"}]
    index = (("bug", "debug"),)
    result = routing.score_offline(cases, index)
    assert result["fired"] == 2 and result["correct"] == 1 and result["precision"] == 0.5


def test_live_uses_runner():
    cases = [{"prompt": "x", "skill": "debug"}, {"prompt": "y", "skill": "none"}]
    def runner(prompt):
        return [json.dumps({"message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "sekure:debug"}}]}})] if prompt == "x" else []
    assert routing.score_live(cases, runner)["accuracy"] == 1.0


def test_dataset_offline_meets_precision_bar():
    assert routing.main(["offline"]) == 0
