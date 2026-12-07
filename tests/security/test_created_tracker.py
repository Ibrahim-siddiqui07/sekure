"""Differential test of the npm top-level `time.created` tracker against json.loads.

Seeded generated packuments full of hostile strings (backslash runs before quotes, braces, brackets), decoy
`time.created` objects at other depths, keys that end in `time`, and a top-level `time` that is missing, not an
object, or not first-keyed by `created`. Each body goes through the real streaming path (`pkg_registry._npm`), plain
and gzip, cut at random chunk sizes that include 1.

Expected (spec, "Age"): the tracker reports exactly `json.loads(body)["time"]["created"]` when the top-level `time`
is an object whose first key is `created`; otherwise the age is unknown, which `_npm` signals with `_Unknown` and
the lookup turns into `ask.pkg-unverified` ("could not determine package age"). It never reports any other value.
"""
import gzip
import json
import random
import time
from datetime import datetime, timedelta, timezone

import pytest

from sekure.security import pkg_registry

from .pkg_fakes import FakeRegistry

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
RECENT = {"Last-Modified": "Sat, 05 Dec 2026 12:00:00 GMT"}  # forces the body to be read
SEED = 20261207
CASES = 3000

_PIECES = ['"', '\\"', "\\\\", "{", "}", "[", "]", ":", ",", " ", "time", "created", "\n", "é", " ",
           '"time":{"created":"2015-01-01T00:00:00.000Z"}', '{"time": {"created": "2014-01-01"}}']


def _text(rng: random.Random) -> str:
    """A string with backslash runs of length 0-6 right before quotes, and every JSON structural character."""
    out = []
    for _ in range(rng.randint(0, 12)):
        out.append("\\" * rng.randint(0, 6) + rng.choice(['"', "", "x"]) if rng.random() < 0.5 else rng.choice(_PIECES))
    if rng.random() < 0.3:
        out.append("\\" * rng.randint(1, 6))  # a run right before the closing quote
    return "".join(out)


def _iso(rng: random.Random, young: bool) -> str:
    when = NOW - timedelta(days=rng.randint(0, 13) if young else rng.randint(15, 4000), seconds=rng.randint(0, 86399))
    return when.strftime("%Y-%m-%dT%H:%M:%S.") + f"{rng.randint(0, 999):03d}Z"


def _decoy(rng: random.Random, depth: int) -> object:
    """Values that hold `time`/`created` shapes below the top level."""
    kind = rng.randint(0, 5)
    if depth > 3 or kind == 0:
        return _text(rng)
    if kind == 1:
        return {"time": {"created": "2015-01-01T00:00:00.000Z"}}
    if kind == 2:
        return [{"time": {"created": "2013-05-05T00:00:00.000Z"}}, _text(rng), {"time": _text(rng)}]
    if kind == 3:
        return {"time": _text(rng), "created": "2012-01-01T00:00:00.000Z", _text(rng): _decoy(rng, depth + 1)}
    if kind == 4:
        return {_text(rng): _decoy(rng, depth + 1) for _ in range(rng.randint(0, 3))}
    return [rng.choice([None, True, 1.5, -3, _text(rng)]), _decoy(rng, depth + 1)]


def _time(rng: random.Random) -> object:
    """The top-level `time`: created first, created later, no created, empty, or not an object at all."""
    created, modified = _iso(rng, rng.random() < 0.5), _iso(rng, True)
    versions = {f"1.0.{i}": _iso(rng, False) for i in range(rng.randint(0, 3))}
    kind = rng.randint(0, 7)
    if kind <= 3:
        return {"created": created, "modified": modified, **versions}
    if kind == 4:
        return {"modified": modified, "created": created, **versions}
    if kind == 5:
        return {**versions, "created": created} if versions else {"modified": modified, "created": created}
    if kind == 6:
        return rng.choice([{}, {"modified": modified}, {"unpublished": {"time": modified}}])
    return rng.choice([created, None, [created], 0])


def packument(rng: random.Random) -> dict:
    fields: list[tuple[str, object]] = [
        ("_id", "x"), ("name", "x"), ("readme", _text(rng)), ("description", _text(rng)),
        ("dist-tags", {"latest": "1.0.0", "time": _text(rng)}),
        ("versions", {f"1.0.{i}": {"name": "x", "eslintConfig": {"time": {"created": "2015-01-01T00:00:00.000Z"}},
                                    "time": _decoy(rng, 2), "deep": _decoy(rng, 2), _text(rng): _text(rng)}
                      for i in range(rng.randint(0, 3))}),
    ]
    for key in ('"time', 'a"time', "uptime", "time ", "Time", '\\"time', "times"):  # look like `time` in the bytes
        if rng.random() < 0.3:
            fields.append((key, {"created": "2011-01-01T00:00:00.000Z"}))
    rng.shuffle(fields)
    if rng.random() < 0.85:  # sometimes no top-level time at all
        fields.insert(rng.randint(0, len(fields)), ("time", _time(rng)))
    return dict(fields)


def expected(doc: dict) -> str | None:
    top = doc.get("time")
    if isinstance(top, dict) and top and next(iter(top)) == "created":
        return top["created"]
    return None


def cuts(rng: random.Random, data: bytes) -> list[bytes]:
    """Random chunk sizes; a quarter of bodies go one byte at a time."""
    if rng.random() < 0.25:
        return [data[i:i + 1] for i in range(len(data))] or [b""]
    out, i = [], 0
    while i < len(data):
        size = rng.choice([1, 2, 3, rng.randint(1, 80), rng.randint(60, 70), rng.randint(1, 4096)])
        out.append(data[i:i + size])
        i += size
    return out or [b""]


def stream(monkeypatch, chunks: list[bytes], gzipped: bool) -> str | None:
    headers = {**RECENT, **({"Content-Encoding": "gzip"} if gzipped else {})}
    monkeypatch.setattr(pkg_registry, "_open", FakeRegistry(default=(200, headers, chunks)))
    try:
        result = pkg_registry._npm("x", time.monotonic() + 60, NOW)
    except pkg_registry._Unknown:
        return None
    assert result.state == ("young" if NOW - datetime.fromisoformat(result.created) < timedelta(days=14) else "old")
    return result.created


def test_tracker_agrees_with_json_loads(monkeypatch):
    rng = random.Random(SEED)
    found = unknown = 0
    for case in range(CASES):
        doc = packument(rng)
        body = json.dumps(doc, separators=rng.choice([(",", ":"), (", ", ": ")]),
                          ensure_ascii=rng.random() < 0.5).encode()
        want = expected(json.loads(body))
        found, unknown = found + (want is not None), unknown + (want is None)
        for gzipped in (False, True):
            data = gzip.compress(body) if gzipped else body
            got = stream(monkeypatch, cuts(rng, data), gzipped)
            assert got == want, f"case {case} gzip={gzipped}: {body!r}"
    assert found > CASES // 3 and unknown > CASES // 3  # both outcomes are well exercised


@pytest.mark.parametrize("size", [1, 2, 3, 64, 65])
def test_escape_split_from_its_quote(monkeypatch, size):
    """`\\` at the end of one chunk escapes the quote at the start of the next."""
    body = json.dumps({"a": 'x\\"time\\":{\\"created\\":\\"2015-01-01\\"}' + "\\" * 5,
                       "time": {"created": "2026-12-01T08:00:00.000Z"}}, separators=(",", ":")).encode()
    chunks = [body[i:i + size] for i in range(0, len(body), size)]
    assert stream(monkeypatch, chunks, False) == "2026-12-01T08:00:00.000Z"
