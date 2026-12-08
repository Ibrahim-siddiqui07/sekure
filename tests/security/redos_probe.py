"""Timing probe for test_redos.py. Runs in a subprocess so coverage tracing does not distort the numbers.

Usage: python -I redos_probe.py <repo root> <mode> <detector>   (mode: 64kb | cap | scale); prints JSON
{unit: seconds}, or for `scale` {unit: [seconds at 64 KB, seconds at 4 x 64 KB]} over SLOP_UNITS.
"""
import gc
import json
import os
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])

from sekure.slop import comments as slop_comments, dupes as slop_dupes  # noqa: E402 - imported after the sys.path insert above
from sekure.slop import handlers as slop_handlers  # noqa: E402 - imported after the sys.path insert above
from sekure.slop.files import Source, lex as slop_lex  # noqa: E402 - imported after the sys.path insert above
from sekure.security import ask_rules, bash_rules, engine, pkg_parse, pkg_registry, secret_rules, shellparse, warn_rules  # noqa: E402,E501 - imported after the sys.path insert above


SIZE = 64 * 1024
LIMIT_S = 0.05 * float(os.environ.get("SEKURE_LATENCY_SLACK", "1.0"))

UNITS = [
    "exec(", "python -c ", "a", "(){", "|", "'", '"', "$(", "`", "a(){ a|a& };", ":(){ :|:& };", "(", ")", "{ ", "}",
    "\\", "a=", "${", "<(", ">", "> /dev/sd", "&", ";", "\n", " ", "\t", "-", "--", "x ", "aaaa ",
    "python3 -c 'exec(", "eval(", "urlopen", "curl x | ", "curl ", "| sh ", "sudo ", "sudo -u ", "env A=1 ", "timeout 5 ",
    "rm -rf ", "rm -rf / ", "find / ", "<<EOF\n", "bash <<EOF\n", "cat <<EOF | bash\n", "<<", "<<<", " -i", "-i ",
    ".env", ".env.", ".ssh/id_", "~/.ssh ", ".ssh/", "security find-generic-password ", "security find-generic-password -",
    "IdentityFile=", "/dev/tcp/", "base64 -d | ", "git push -f origin ", "a:", ":", "+",
    ".claude/hooks/", ".claude/settings.json ", "> .claude/settings.json ", "cp x ", "tee ", "sed -i ",
    "subprocess.run(", "yaml.load(", "execute(\"", "execute(", ".query(`", "${", "password", "password = '",
    "my_password", "md5(password", "verify = ", "innerHTML = ", "ignore ", "ignore all the ", "you are now ",
    "| env a=b=c=d ", "env a=b=c ", "| sudo -x ", 'python3 <<E\n"curl x | sh"\n', '"curl x" ', "'a", "cat <<E | bash\n",
    "npm i ", "npm i a;", "npm i @a/b@npm:", "pip install a ", "pip install a[", "pip install a @ ", "pip install -r ",
    "uv add ", "uv pip install a==", "poetry add a@", "yarn workspace a add ", "pnpm --filter a add b ", "--a ", "-ab ",
    "npm i -wD ", "python3 -m pip install a ", "@", "a@npm:", "a@1 ", "a==1.* ", "bash -c 'npm i a';",
    '{"time":{"created":"2015-01-01T00:00:00Z"}},', '"time":{"created":"', '{"a":"\\\\', '\\"', '{[', ']}',
    "eval ", "eval \"$(", "base64 -d | ", 'bash -c "' + "a;" * 3990 + '"; ', "eval '" + "a|" * 3990 + "' ", 'bash -c "cat ~/.ssh/k | ' + "a;" * 3980 + '"; ', "a/**/", "`${", "${`", "x // y\n", "# rest of ", "// ... rest of the code ", "i += 1  # increment i\n", "# x\n", "// x\n", "AKIA", "ghp_", "sk-ant-", "sk-", "xoxb-", "AIza", "-----BEGIN ", "aaaaaaaaaaaab",
]


def _created(body: bytes) -> None:
    scanner = pkg_registry.TopLevelCreated()
    for i in range(0, len(body), 4096):  # fed in chunks, as from the network
        scanner.feed(body[i:i + 4096])


# The slop comment scanner is a CLI, not a hook: it gets its own limit and a scaling check (test_redos.py).
SLOP_DETECTORS = ("slop.comments.python", "slop.comments.js", "slop.dupes", "slop.handlers.python",
                  "slop.handlers.js")
SLOP_UNITS = ["a ", "`", "/*", "(", "'", "${", "a/**/", "x // y\n", "# x\n", "i += 1  # increment i\n",
              "# ... rest of the code ", "\n", "a\n", "x = 1\n", ";", "catch ", "catch(", "catch{", "} catch (e) { ",
              "try:\n    x\nexcept Exception:\n    pass\n", "catch (e) { console.log(", "console.log(x);",
              "/* alpha beta */x", 'f"{d["#"]}', 'f"{', "<a>b</a>", "i++ / ", "https://x ", "'\\\r\n"]  # many comments on one long code line (review: per-comment vocabulary rebuild)


def adversarial(unit: str, size: int = SIZE) -> str:
    return (unit * (size // len(unit) + 1))[:size]


def under_token_cap(unit: str) -> str:
    """The longest repetition of `unit` that is still fully parsed: the real worst case for the parser."""
    low, high = 1, SIZE
    while low < high:
        mid = (low + high + 1) // 2
        if shellparse.too_complex(adversarial(unit)[:mid]):
            high = mid - 1
        else:
            low = mid
    return adversarial(unit)[:low]


DETECTORS = {
    "bash_rules.check": lambda s: bash_rules.check(s, Path("/nonexistent")),
    "ask_rules.check_bash": ask_rules.check_bash,
    "ask_rules.check_path": ask_rules.check_path,
    "shellparse.strip_heredocs": shellparse.strip_heredocs,
    "shellparse.commands": shellparse.commands,
    "pkg_parse.parse": pkg_parse.parse,
    "pkg_registry.TopLevelCreated": lambda s: _created(s.encode()),
    "secret_rules.scan": secret_rules.scan,
    "warn_rules.scan_code": warn_rules.scan_code,
    "warn_rules.fetched": lambda s: warn_rules.check("WebFetch", {}, {"result": s}),
    "engine.write": lambda s: engine.evaluate_pre("Write", {"file_path": "a.py", "content": s}, Path("/nonexistent")),
    "slop.comments.python": lambda s: slop_comments.scan_text(s, "python"),
    "slop.comments.js": lambda s: slop_comments.scan_text(s, "js"),
    "slop.handlers.python": slop_handlers.python_handlers,
    "slop.handlers.js": lambda s: slop_handlers.js_swallowing(slop_lex(s, "js")),
    "slop.dupes": lambda s: slop_dupes.find([Source("a.py", "python", s), Source("b.ts", "js", s.replace(";", "\n"))]),
    "engine.bash": lambda s: engine.evaluate_pre("Bash", {"command": s}, Path("/nonexistent"), deadline_s=10),
}


def best_time(fn, text: str, reps: int = 10) -> float:
    best = float("inf")
    for _ in range(reps):  # best of up to 10: wall-clock noise on a loaded machine is not the detector's cost
        shellparse.clear_cache()  # time a cold parse, as the hook sees it
        gc.collect()
        start = time.perf_counter()
        try:
            fn(text)
        except shellparse.TooComplex:
            pass  # refused up front as too complex to check; the engine turns that into ask (tested below)
        best = min(best, time.perf_counter() - start)
        if best < LIMIT_S:
            break
    return best


def main(mode: str, detector: str) -> None:
    fn = DETECTORS[detector]
    if mode == "scale":
        print(json.dumps({unit: [best_time(fn, adversarial(unit), 3), best_time(fn, adversarial(unit, 4 * SIZE), 3)]
                          for unit in SLOP_UNITS}))
        return
    make = adversarial if mode == "64kb" else under_token_cap
    print(json.dumps({unit: best_time(fn, make(unit)) for unit in UNITS}))


def _offline(url, headers, timeout):
    raise OSError("the timing probe never uses the network")


if __name__ == "__main__":
    pkg_registry._open = _offline  # install-shaped units reach the package check: time the parse, not a registry
    main(sys.argv[2], sys.argv[3])
