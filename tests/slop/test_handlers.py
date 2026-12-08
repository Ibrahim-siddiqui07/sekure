"""Swallowed-error classification: Python handlers by `ast`, TS/JS catch bodies by the lexer."""
import pytest

from sekure.slop import handlers
from sekure.slop.files import lex


def py(body, catch="except Exception:"):
    return f"def f(items):\n    try:\n        g()\n    {catch}\n" + "".join(f"        {line}\n" for line in body)


@pytest.mark.parametrize("body,catch", [
    (["pass"], "except Exception:"),
    (["..."], "except Exception:"),
    (["return"], "except Exception:"),
    (["return None"], "except Exception as exc:"),
    (["return False"], "except BaseException:"),
    (["continue"], "except:"),
    (['"""docstring-like"""', "pass"], "except (ValueError, Exception):"),
    (["return 0"], "except builtins.Exception:"),
])
def test_broad_handlers_that_swallow(body, catch):
    found = handlers.python_handlers(py(body, catch))
    assert [(h.line, h.broad, h.swallows) for h in found] == [(4, True, True)]


@pytest.mark.parametrize("body", [
    # Logging is handling (research item 1: a broad catch that logs is tier B); worker loops log and go on.
    ['logger.exception("failed")'],
    ['log.warning("x %s", exc)', "return None"],
    ['print("oops", file=sys.stderr)'],
    ["traceback.print_exc()"],
    ['sys.stderr.write("x")', "pass"],
    ["cleanup()", "raise"],
    ["return fallback()"],
    ['log.error("x")', "raise"],
    ["result = None"],
    ["return []"],
])
def test_broad_handlers_that_do_real_work(body):
    assert [(h.broad, h.swallows) for h in handlers.python_handlers(py(body))] == [(True, False)]


@pytest.mark.parametrize("catch", ["except KeyError:", "except (KeyError, IndexError):", "except OSError as exc:"])
def test_narrow_handlers_are_not_broad(catch):
    """A narrow `except KeyError: pass` is everyday EAFP Python: never a swallowed-error finding."""
    assert [(h.broad, h.swallows) for h in handlers.python_handlers(py(["pass"], catch))] == [(False, True)]


@pytest.mark.parametrize("text", ["def f(:\n", "(" * 5000, "x = '\n", "\0"])
def test_unparsable_python_yields_nothing(text):
    assert handlers.python_handlers(text) == []


def js(text):
    return handlers.js_swallowing(lex(text, "js"))


@pytest.mark.parametrize("text,line", [
    ("try { f(); } catch (e) {}\n", 1),
    ("try { f(); } catch {}\n", 1),
    ("try {\n  f();\n} catch (e) {\n  console.error(e);\n}\n", 3),
    ("try { f(); } catch (e) { console.log('a', fmt(e)); console.warn(x) }\n", 1),
    ("try { f(); } catch (e) {\n  console.error(\n    'failed',\n    e,\n  );\n}\n", 1),
])
def test_js_catches_that_swallow(text, line):
    assert js(text) == [line]


@pytest.mark.parametrize("text", [
    "try { f(); } catch (e) { console.log(e); throw e; }\n",
    "try { f(); } catch (e) { handle(e); }\n",
    "try { f(); } catch (err) { /* a restricted viewer can still toggle */ }\n",  # explained, as Biome allows
    "try {\n  f();\n} catch {\n  // best effort: the cached copy stays usable\n}\n",
    "try { f(); } catch (e) {\n  console.log(e)\n  retry()\n}\n",
    "try { f(); } catch (e) { console.log(() => { x(); }); }\n",
    'const s = "catch (e) {}";\n',
    "// catch (e) {}\n",
    "promise.catch(() => {});\n",
])
def test_js_catches_that_do_work_or_are_not_catch_blocks(text):
    assert js(text) == []


def test_js_unterminated_catch_never_raises():
    for text in ("catch", "catch (", "catch (e) {", "catch (e) { console.log(", "} catch {" * 1000):
        js(text)


def test_parse_warnings_from_scanned_files_stay_silent():
    import warnings
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        found = handlers.python_handlers('x = "\\;"\ntry:\n    f()\nexcept Exception:\n    pass\n')
    assert [(h.line, h.swallows) for h in found] == [(4, True)]
    assert caught == []
