import pytest

from sekure import skills


def test_parse_frontmatter_scalars_lists_quotes_and_metadata():
    text = (
        '---\nname: x\ndescription: "Use when: things"\nallowed: [a, \'b c\']\n'
        'metadata:\n  triggers: "a, b c"\n  requires: [z]\n---\nbody'
    )
    meta = skills.parse_frontmatter(text)
    assert meta == {
        "name": "x",
        "description": "Use when: things",
        "allowed": ["a", "b c"],
        "metadata": {"triggers": "a, b c", "requires": ["z"]},
    }


def test_indented_line_without_section_is_ignored():
    assert skills.parse_frontmatter("---\nname: x\n  stray: 1\n---\n") == {"name": "x"}


def test_parse_frontmatter_absent_returns_empty():
    assert skills.parse_frontmatter("# no frontmatter") == {}


def test_parse_frontmatter_unterminated_raises():
    with pytest.raises(skills.SkillError, match="unterminated"):
        skills.parse_frontmatter("---\nname: x\n")


def test_load_catalog_sorted_with_fields(skills_root):
    catalog = skills.load_catalog(skills_root)
    assert [s.name for s in catalog] == ["browser", "build", "debug"]
    browser = catalog[0]
    assert browser.requires == ("agent-browser",)
    assert "screenshot" in browser.triggers


def test_load_catalog_missing_dir_returns_empty(tmp_path):
    assert skills.load_catalog(tmp_path / "missing") == ()


def test_name_must_match_folder(skills_root):
    md = skills_root / "debug" / "SKILL.md"
    md.write_text(md.read_text().replace("name: debug", "name: other"))
    with pytest.raises(skills.SkillError, match="does not match folder"):
        skills.load_catalog(skills_root)


def test_description_required(skills_root):
    md = skills_root / "build" / "SKILL.md"
    md.write_text("---\nname: build\n---\nbody")
    with pytest.raises(skills.SkillError, match="description"):
        skills.load_catalog(skills_root)
