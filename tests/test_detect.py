import json

from sekure import detect


def test_detects_ts_next_vitest(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({
        "dependencies": {"next": "15", "react": "19"},
        "devDependencies": {"typescript": "5", "vitest": "3", "@playwright/test": "1"},
    }))
    stack = detect.detect_stack(tmp_path)
    assert stack.languages == ("typescript",)
    assert {"next", "react"} <= set(stack.frameworks)
    assert {"vitest", "playwright"} <= set(stack.test)
    assert stack.has_ui


def test_detects_python_fastapi_pytest(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["fastapi>=0.110"]\n[dependency-groups]\ndev = ["pytest"]\n')
    stack = detect.detect_stack(tmp_path)
    assert stack.languages == ("python",)
    assert stack.frameworks == ("fastapi",)
    assert stack.test == ("pytest",)
    assert not stack.has_ui


def test_invalid_package_json_is_ignored(tmp_path):
    (tmp_path / "package.json").write_text("{broken")
    assert detect.detect_stack(tmp_path).languages == ("javascript",)


def test_critical_paths_skip_defaults_and_vendor_dirs(tmp_path):
    for d in ("src/auth", "src/ledger/payouts", "node_modules/x/auth", "app/money"):
        (tmp_path / d).mkdir(parents=True)
    found = detect.detect_critical_paths(tmp_path)
    assert "src/ledger/payouts/**" in found
    assert not any(p.startswith("node_modules") for p in found)
    assert "src/auth/**" not in found  # already covered by **/auth/**


def test_symlinked_directories_are_never_followed(tmp_path):
    outside = tmp_path / "outside"
    (outside / "admin").mkdir(parents=True)
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "link").symlink_to(outside, target_is_directory=True)
    (repo / "wallet").symlink_to(outside / "admin", target_is_directory=True)
    (repo / "loop").symlink_to(repo, target_is_directory=True)
    found = detect.detect_critical_paths(repo)
    assert found == ()
