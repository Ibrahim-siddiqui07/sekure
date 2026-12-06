from sekure import migrate


def test_config_loads_with_unique_nonempty_lists():
    cfg = migrate.load_config()
    for key in ("disable_plugins", "library_skills"):
        assert cfg[key]
        assert len(cfg[key]) == len(set(cfg[key]))
    assert cfg["archive_rules_dir"] == "rules"
