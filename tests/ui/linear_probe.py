"""Timing probe for the CSS tokenizer and the HTML gates on adversarial 64 KB input. Runs in a fresh interpreter (no
coverage tracing). Usage: python -I linear_probe.py <repo root>; prints JSON {"<parser> <unit>": best seconds}."""
import gc
import json
import sys
import tempfile
import time
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])

from sekure.ui import css, gates  # noqa: E402

SIZE = 64 * 1024
CSS_UNITS = ["/*", "'", '"', "url(", "url(a", "\\", "(", ")", "{", "}", "[", "a{", "a{b:", "@media{", "a:b;", "#",
             "1e", "1e+", "-", "--", "-.", ".1", "u", "<!--", "!", "a{b:c!important}", "@", "a{&{", "x(", "\n",
             "1px ", "#fff ", "rgb(", "a{color:red;}", "@keyframes k{", "from{", ":focus-visible"]
HTML_UNITS = ["<", "<a ", "<!--", "</", "&", "<![", "<a b='", "<!", "<?", "<div>", "</div>", '<a x="', "<a x=",
              "<img>", "<input>", "<style>", "<label>", '<p id="a">', "<main>", "<select>", '<b style="color:red">',
              "<link rel=stylesheet href=x.css>", "<div></p>",
              "<label><input>", "<div><span></div>"]


def adversarial(unit: str) -> str:
    return (unit * (SIZE // len(unit) + 1))[:SIZE]


def best(fn, text: str) -> float:
    times = []
    for _ in range(3):
        gc.collect()
        start = time.perf_counter()
        fn(text)
        times.append(time.perf_counter() - start)
    return min(times)


def main() -> None:
    out = {}
    for unit in CSS_UNITS:
        out[f"css {unit}"] = best(css.parse, adversarial(unit))
        out[f"css-inline {unit}"] = best(lambda t: css.parse(t, inline=True), adversarial(unit))
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "master.html"
        for unit in HTML_UNITS:
            text = adversarial(unit)

            def run(t: str) -> None:
                page.write_text(t)
                gates.static_gates(page)

            out[f"html {unit}"] = best(run, text)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
