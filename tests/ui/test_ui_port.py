import json
from pathlib import Path

import pytest

from sekure.ui import capture as cap
from sekure.ui import port, tokens

from .canned import section
from .conftest import FakeFontServer


def project(tmp_path, deps=None, dev=None, files=None):
    root = tmp_path / "app"
    root.mkdir(parents=True)
    (root / "package.json").write_text(json.dumps({"name": "x", "dependencies": deps or {},
                                                    "devDependencies": dev or {}}))
    for name, text in (files or {}).items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    return root


NEXT_V4 = dict(deps={"next": "16.0.7", "react": "19.2.0"}, dev={"tailwindcss": "^4", "@tailwindcss/postcss": "^4"},
               files={"app/globals.css": '@import "tailwindcss";\n', "app/layout.tsx": "export default 1",
                      "package-lock.json": "{}"})


def test_detects_next_with_tailwind_v4(tmp_path):
    stack = port.detect(project(tmp_path, **NEXT_V4))
    assert (stack.framework, stack.tailwind, stack.app_dir, stack.css_entry, stack.package_manager) == \
        ("next", 4, "app", "app/globals.css", "npm")
    assert stack.describe() == "Next.js 16.0.7, Tailwind CSS v4 (app router in app/, CSS entry app/globals.css), npm"


def test_detects_src_app_vite_and_tailwind_v3(tmp_path):
    root = project(tmp_path, deps={"next": "15.1.0"}, files={"src/app/globals.css": "@theme { --x: 1 }",
                                                            "pnpm-lock.yaml": ""})
    stack = port.detect(root)
    assert (stack.app_dir, stack.tailwind, stack.package_manager) == ("src/app", 4, "pnpm")
    vite = project(tmp_path / "v", deps={"react": "19"}, dev={"vite": "^6", "tailwindcss": "^3.4.0"},
                   files={"tailwind.config.js": "module.exports = {}", "src/index.css": "@tailwind base;",
                          "vite.config.ts": ""})
    stack = port.detect(vite)
    assert (stack.framework, stack.tailwind, stack.css_entry) == ("vite", 3, "src/index.css")
    plain = project(tmp_path / "p", deps={"next": "16.0.0"}, files={"app/globals.css": "body{}"})
    assert port.detect(plain).tailwind is None


@pytest.mark.parametrize("make", [
    lambda t: t,                                                        # no package.json
    lambda t: project(t, deps={"express": "5"}),                        # not a front-end stack we know
    lambda t: (t / "package.json").write_text("{not json") and t,
    lambda t: (t / "package.json").write_text("[1, 2]") and t,
])
def test_unknown_stacks_stop(tmp_path, make):
    target = make(tmp_path)
    with pytest.raises(port.PortError):
        port.detect(target if isinstance(target, Path) else tmp_path)


def test_huge_package_json_is_refused(tmp_path):
    (tmp_path / "package.json").write_text('{"x": "' + "a" * (port.MAX_CONFIG_BYTES + 10) + '"}')
    with pytest.raises(port.PortError, match="too large"):
        port.detect(tmp_path)


def run_with_tokens(tmp_path):
    run = cap.new_run_id()
    cap.write_json(cap.run_dir(run) / "capture.json",
                   {"version": cap.SCHEMA_VERSION, "widths": {"1440": cap.sanitize(section())}})
    tokens.write_tokens(run, None, fetch=True, opener=FakeFontServer())
    return run


def test_emit_for_next_tailwind_v4_writes_theme_fonts_and_licence(tmp_path):
    root = project(tmp_path, **NEXT_V4)
    run = run_with_tokens(tmp_path)
    written = port.emit(port.detect(root), run, root)
    names = sorted(str(p.relative_to(root)) for p in written)
    assert names == ["app/sekure/fonts.ts", "app/sekure/fonts/inter-400.woff2", "app/sekure/fonts/inter-700.woff2",
                     "app/sekure/fonts/inter-LICENSE.txt", "app/sekure/theme.css"]
    theme = (root / "app/sekure/theme.css").read_text()
    assert ":root {" in theme and "--color-1: #" in theme and "--space-1:" in theme
    assert "@theme inline {" in theme and "--color-c1: var(--color-1);" in theme
    assert "--spacing-s1: var(--space-1);" in theme and "--text-t1: var(--text-1);" in theme
    assert '--font-1: var(--sekure-font-1), system-ui, sans-serif;' in theme and "--font-f1: var(--font-1);" in theme
    assert "file:" not in theme
    fonts_ts = (root / "app/sekure/fonts.ts").read_text()
    assert 'import localFont from "next/font/local";' in fonts_ts
    assert '{ path: "./fonts/inter-400.woff2", weight: "400", style: "normal" }' in fonts_ts
    assert 'variable: "--sekure-font-1"' in fonts_ts and "export const sekureFonts" in fonts_ts
    assert (root / "app/sekure/fonts/inter-LICENSE.txt").read_text().startswith("Copyright")


def test_emit_for_vite_and_tailwind_v3(tmp_path):
    root = project(tmp_path, deps={"react": "19"}, dev={"vite": "^6", "tailwindcss": "^3.4.0"},
                   files={"tailwind.config.js": "module.exports = {}", "src/index.css": "@tailwind base;"})
    run = run_with_tokens(tmp_path)
    written = {str(p.relative_to(root)) for p in port.emit(port.detect(root), run, root)}
    assert {"src/sekure/theme.css", "src/sekure/tailwind.theme.cjs", "src/sekure/fonts/inter-400.woff2"} <= written
    theme = (root / "src/sekure/theme.css").read_text()
    assert '@font-face { font-family: "Inter"; font-style: normal; font-weight: 400; font-display: block; ' \
           'src: url("./fonts/inter-400.woff2") format("woff2"); }' in theme
    assert '--font-1: "Inter", system-ui, sans-serif;' in theme and "@theme" not in theme
    extend = (root / "src/sekure/tailwind.theme.cjs").read_text()
    assert extend.startswith("// Generated by sekure ui port") and '"c1": "var(--color-1)"' in extend


def test_emit_refuses_symlinked_targets(tmp_path):
    root = project(tmp_path, **NEXT_V4)
    (tmp_path / "elsewhere").mkdir()
    (root / "app" / "sekure").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(Exception):
        port.emit(port.detect(root), run_with_tokens(tmp_path), root)
    assert not list((tmp_path / "elsewhere").iterdir())


def test_emit_without_fetched_fonts_uses_generic_fallbacks(tmp_path):
    root = project(tmp_path, **NEXT_V4)
    run = cap.new_run_id()
    cap.write_json(cap.run_dir(run) / "capture.json",
                   {"version": cap.SCHEMA_VERSION, "widths": {"1440": cap.sanitize(section())}})
    tokens.write_tokens(run, None)
    written = {str(p.relative_to(root)) for p in port.emit(port.detect(root), run, root)}
    assert written == {"app/sekure/theme.css"}
    assert '--font-1: "Inter", system-ui, sans-serif;' in (root / "app/sekure/theme.css").read_text()


def test_emit_refuses_to_overwrite_changed_files_without_force(tmp_path, capsys):
    from sekure import cli

    root = project(tmp_path, **NEXT_V4)
    run = run_with_tokens(tmp_path)
    stack = port.detect(root)
    first = port.emit(stack, run, root)
    assert sorted(port.emit(stack, run, root)) == sorted(first), "unchanged files are rewritten freely"
    (root / "app/sekure/theme.css").write_text("/* edited by hand */\n")
    (root / "app/sekure/fonts/inter-400.woff2").write_bytes(b"wOF2 other")
    with pytest.raises(port.PortError) as err:
        port.emit(stack, run, root)
    assert "app/sekure/fonts/inter-400.woff2" in str(err.value) and "app/sekure/theme.css" in str(err.value)
    assert "--force" in str(err.value) and "fonts.ts" not in str(err.value)
    assert (root / "app/sekure/theme.css").read_text() == "/* edited by hand */\n", "nothing was written"
    assert cli.main(["ui", "port", str(root), "--run", run]) == 2
    assert "--force" in capsys.readouterr().err
    assert cli.main(["ui", "port", str(root), "--run", run, "--force"]) == 0
    assert ":root {" in (root / "app/sekure/theme.css").read_text()
