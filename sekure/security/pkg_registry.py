"""Public registry lookups for the package check. Network code: imported only once an install command is found.

Every lookup runs in a daemon thread joined against one shared deadline, so a hang in DNS, TLS or a slow body
can never hold the hook past its timeout (no ThreadPoolExecutor: its workers are joined at interpreter exit).
Inside a lookup every failure becomes an `error` result (an ask), never an exception the engine would turn into a
deny. Registry URLs are constants, never taken from the environment; requests carry no user or project data.
"""
from __future__ import annotations

import email.utils
import http.client
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterator, Mapping, NamedTuple

from .. import __version__
from .types import Lookup

NPM = "https://registry.npmjs.org/"
PYPI = "https://pypi.org/simple/"
YOUNG_DAYS = 14
MAX_RAW_BYTES = 8 * 1024 * 1024
MAX_DECODED_BYTES = 64 * 1024 * 1024
CHUNK = 64 * 1024
OVERLAP = 64  # longer than any match, so a match split across two chunks is still found
CERT_REASON = "TLS certificate check failed; is the Python certificate store installed?"
_CREATED = re.compile(rb'"time":\s?\{\s?"created":\s?"([^"]{1,40})"')
_UPLOAD = re.compile(rb'"upload-time":\s?"([^"]{1,40})"')
_FILENAME = b'"filename"'


class Reply(NamedTuple):
    status: int
    headers: Mapping[str, str]  # lower-case names
    read: Callable[[int], bytes]
    close: Callable[[], None]


class _Unknown(Exception):
    """The body ended, or a cap was hit, before the age was found."""


class _Late(Exception):
    """The shared deadline passed while reading."""


_OPENER: urllib.request.OpenerDirector | None = None


def _opener() -> urllib.request.OpenerDirector:
    global _OPENER
    if _OPENER is None:
        _OPENER = urllib.request.build_opener()  # honours HTTPS_PROXY; verifies TLS with the default context
    return _OPENER


def _open(url: str, headers: dict[str, str], timeout: float) -> Reply:
    """The only place that touches the network (tests replace it). HTTP error statuses come back as a Reply."""
    request = urllib.request.Request(url, headers=headers)
    try:
        response = _opener().open(request, timeout=timeout)
    except urllib.error.HTTPError as err:
        status, found = err.code, {k.lower(): v for k, v in (err.headers or {}).items()}
        err.close()
        return Reply(status, found, lambda _n: b"", lambda: None)
    read = getattr(response, "read1", response.read)
    return Reply(response.status, {k.lower(): v for k, v in response.headers.items()}, read, response.close)


# ---------- reading ----------

def _decoded(reply: Reply, deadline: float) -> Iterator[bytes]:
    """The body in chunks, gunzipped when needed, within the byte caps and the deadline."""
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS) if "gzip" in reply.headers.get("content-encoding", "") else None
    raw = decoded = 0
    while True:
        if time.monotonic() > deadline:
            raise _Late
        data = reply.read(CHUNK)
        if not data:
            break
        raw += len(data)
        if raw > MAX_RAW_BYTES:
            raise _Unknown
        if inflater is None:
            yield data
            continue
        piece = inflater.decompress(data, CHUNK)  # bounded output per call: a gzip bomb cannot pass the cap
        while True:
            decoded += len(piece)
            if decoded > MAX_DECODED_BYTES:
                raise _Unknown
            yield piece
            if not inflater.unconsumed_tail:
                break
            if time.monotonic() > deadline:
                raise _Late
            piece = inflater.decompress(inflater.unconsumed_tail, CHUNK)
    if inflater is not None:
        yield inflater.flush(CHUNK)


def _windows(reply: Reply, deadline: float) -> Iterator[bytes]:
    """Each chunk with the tail of the previous one in front, so no match is lost at a boundary."""
    carry = b""
    for piece in _decoded(reply, deadline):
        window = carry + piece
        yield window
        carry = window[-OVERLAP:]


class _Json(NamedTuple):
    """Where a JSON stream stands: bracket depth outside strings, inside a string, an odd backslash carried over."""

    depth: int = 0
    in_string: bool = False
    escape: bool = False


def _advance(state: _Json, data: bytes) -> _Json:
    """The state after `data`, using only C-speed bytes operations (a 31 MB packument takes ~0.2 s).

    Escaped backslash pairs go first, then escaped quotes, so every quote left delimits a string; the text
    between alternate quotes is outside strings, and only there are brackets counted. An odd backslash at the
    end of a chunk escapes the next chunk's first byte, so it is carried over."""
    depth, in_string, escape = state
    if escape:
        data = b"\\" + data
    escape = (len(data) - len(data.rstrip(b"\\"))) % 2 == 1
    if escape:
        data = data[:-1]
    parts = data.replace(b"\\\\", b"").replace(b'\\"', b"").split(b'"')
    outside = b"".join(parts[1::2] if in_string else parts[0::2])
    if len(parts) % 2 == 0:
        in_string = not in_string
    depth += outside.count(b"{") + outside.count(b"[") - outside.count(b"}") - outside.count(b"]")
    return _Json(depth, in_string, escape)


class TopLevelCreated:
    """Finds `time.created` of the top-level object only. A package's own fields can hold an object with the same
    shape (`"eslintConfig": {"time": {"created": ...}}` inside `versions`), so a match counts only at depth 1,
    outside any string. Fed chunk by chunk; the state carries across boundaries; work is linear in the body."""

    def __init__(self) -> None:
        self.tail = b""  # the last OVERLAP bytes seen, so a match split across chunks is still found
        self.tail_state = _Json()  # the state where `tail` starts

    def feed(self, piece: bytes) -> bytes | None:
        window = self.tail + piece
        keep = max(0, len(window) - OVERLAP)
        stops = sorted({m.start() for m in _CREATED.finditer(window)} | {keep})
        candidates = {m.start(): m.group(1) for m in _CREATED.finditer(window)}
        state, at, keep_state = self.tail_state, 0, self.tail_state
        for stop in stops:
            state, at = _advance(state, window[at:stop]), stop
            if stop in candidates and state.depth == 1 and not state.in_string:
                return candidates[stop]
            if stop == keep:
                keep_state = state
        self.tail, self.tail_state = window[keep:], keep_state
        return None


def _when(text: bytes | str) -> datetime:
    value = text.decode("ascii") if isinstance(text, bytes) else text
    stamp = datetime.fromisoformat(value.strip())
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _last_modified(headers: Mapping[str, str]) -> datetime | None:
    try:
        stamp = email.utils.parsedate_to_datetime(headers.get("last-modified", ""))
    except (TypeError, ValueError, IndexError):
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _aged(created: datetime, now: datetime, text: str) -> Lookup:
    return Lookup("young" if now - created < timedelta(days=YOUNG_DAYS) else "old", created=text)


# ---------- lookups ----------

def _headers(accept: str) -> dict[str, str]:
    return {"Accept": accept, "Accept-Encoding": "gzip", "User-Agent": f"sekure/{__version__}"}


def _status(reply: Reply) -> Lookup | None:
    if reply.status in (404, 410):
        return Lookup("missing")
    if reply.status != 200:
        return Lookup("error", f"registry answered HTTP {reply.status}")
    return None


def _npm(name: str, deadline: float, now: datetime) -> Lookup:
    reply = _open(NPM + name.replace("/", "%2f"), _headers("application/json"), _remaining(deadline))
    try:
        settled = _status(reply)
        if settled is not None:
            return settled
        modified = _last_modified(reply.headers)
        if modified is not None and now - modified >= timedelta(days=YOUNG_DAYS):
            return Lookup("old")  # unchanged for 14 days, so created at least that long ago
        scanner = TopLevelCreated()
        for piece in _decoded(reply, deadline):
            found = scanner.feed(piece)
            if found is not None:
                return _aged(_when(found), now, found.decode("ascii", "replace"))
        raise _Unknown
    finally:
        reply.close()


def _pypi(name: str, deadline: float, now: datetime) -> Lookup:
    reply = _open(f"{PYPI}{name}/", _headers("application/vnd.pypi.simple.v1+json"), _remaining(deadline))
    try:
        settled = _status(reply)
        if settled is not None:
            return settled
        oldest: tuple[datetime, str] | None = None
        files = False
        for window in _windows(reply, deadline):
            files = files or _FILENAME in window
            for match in _UPLOAD.finditer(window):
                when = _when(match.group(1))
                text = match.group(1).decode("ascii", "replace")
                if now - when >= timedelta(days=YOUNG_DAYS):
                    return Lookup("old", created=text)
                if oldest is None or when < oldest[0]:
                    oldest = (when, text)
        if oldest is not None:
            return Lookup("young", created=oldest[1])
        if not files:
            return Lookup("error", "project has no files")
        raise _Unknown
    finally:
        reply.close()


def _remaining(deadline: float) -> float:
    return max(0.05, deadline - time.monotonic())


def _cert_failure(exc: BaseException) -> bool:
    reason = getattr(exc, "reason", None)
    return isinstance(exc, ssl.SSLCertVerificationError) or isinstance(reason, ssl.SSLCertVerificationError)


def _failure(exc: Exception, budget_s: float) -> Lookup:
    """Every way a lookup can fail is an ask; only the wording differs."""
    late = f"registry did not answer within {budget_s:g} s"
    if _cert_failure(exc):
        return Lookup("error", CERT_REASON)
    if isinstance(exc, (_Late, TimeoutError)) or isinstance(getattr(exc, "reason", None), TimeoutError):
        return Lookup("error", late)
    if isinstance(exc, (_Unknown, ValueError)):
        return Lookup("error", "could not determine package age")
    if isinstance(exc, zlib.error):
        return Lookup("error", "registry sent an unreadable response")
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return Lookup("error", f"registry unreachable ({type(exc).__name__})")
    return Lookup("error", f"registry lookup failed ({type(exc).__name__})")


def _run(ecosystem: str, name: str, deadline: float, now: datetime, budget_s: float, slot: list[Lookup]) -> None:
    """Thread body: always stores a result, so the caller never mistakes a crash for a timeout."""
    try:
        found = (_npm if ecosystem == "npm" else _pypi)(name, deadline, now)
    except Exception as exc:  # noqa: BLE001 - inside a lookup every failure is an ask, never a deny
        found = _failure(exc, budget_s)
    if time.monotonic() > deadline and found.state == "error":
        found = _failure(_Late(), budget_s)
    slot.append(found)


def lookup_all(requests: list[tuple[str, str]], budget_s: float, now: datetime) -> dict[tuple[str, str], Lookup]:
    """Look up every (ecosystem, name) in parallel; whatever has not answered by the deadline is an error."""
    deadline = time.monotonic() + budget_s
    slots: dict[tuple[str, str], list[Lookup]] = {}
    threads = []
    for key in dict.fromkeys(requests):
        slot: list[Lookup] = []
        slots[key] = slot
        thread = threading.Thread(target=_run, args=(*key, deadline, now, budget_s, slot), daemon=True,
                                  name=f"sekure-pkg-{key[0]}")
        thread.start()
        threads.append(thread)
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    late = Lookup("error", f"registry did not answer within {budget_s:g} s")
    return {key: slot[0] if slot else late for key, slot in slots.items()}
