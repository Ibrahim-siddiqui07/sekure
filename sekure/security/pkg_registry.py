"""Public registry lookups for the package check. Network code: imported only once an install command is found.

Every lookup runs in a daemon thread joined against one shared deadline, so a hang in DNS, TLS or a slow body
can never hold the hook past its timeout. Inside a lookup every failure becomes an `error` result (an ask),
never an exception the engine would turn into a deny.
"""
from __future__ import annotations

import urllib.error
import urllib.request
from typing import Callable, Mapping, NamedTuple

NPM = "https://registry.npmjs.org/"
PYPI = "https://pypi.org/simple/"


class Reply(NamedTuple):
    status: int
    headers: Mapping[str, str]  # lower-case names
    read: Callable[[int], bytes]
    close: Callable[[], None]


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
