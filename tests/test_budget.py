from sekure import budget


def test_estimate_tokens_rounds_up():
    assert budget.estimate_tokens("") == 0
    assert budget.estimate_tokens("abcde") == 2


def test_measure_counts_agents_md_and_descriptions(tmp_path, skills_root):
    (tmp_path / "AGENTS.md").write_text("x" * 400 + "\n")
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "scout.md").write_text("---\nname: scout\ndescription: " + "d" * 40 + "\n---\nbody " * 100)
    report = budget.measure(tmp_path / "AGENTS.md", skills_root, agents, "s" * 80)
    assert report.agents_md == 101
    assert report.session_start == 20
    assert report.descriptions > 10
    assert report.total == report.agents_md + report.descriptions + report.session_start
    assert report.violations() == []


def test_violations_reported(tmp_path, skills_root):
    (tmp_path / "AGENTS.md").write_text("line\n" * 150)
    report = budget.measure(tmp_path / "AGENTS.md", skills_root, tmp_path / "none", "s" * 4000)
    problems = " ".join(report.violations())
    assert "agents_md_lines" in problems and "session_start" in problems


def test_missing_files_count_zero(tmp_path):
    report = budget.measure(tmp_path / "AGENTS.md", tmp_path / "s", tmp_path / "a", "")
    assert report.total == 0
