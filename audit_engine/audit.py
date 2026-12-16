"""AI visibility audit engine (Negency v1 体检引擎，独立版).

Standalone extraction of the audit engine behind Negency's public
"AI 可见度体检" tool, taken from the NegencyPro website repository
(commit f9721f2, file ``core/audit.py`` — V2-21 egress-truncation fix included). The only change from the
production copy is the removal of the single Django dependency
(``django.utils.timezone`` -> stdlib ``datetime``); all scoring logic,
weights and check definitions are byte-identical in behaviour.

Given a domain, it fetches the homepage (as a browser and as three AI
crawlers), robots.txt, llms.txt, sitemap.xml and a few well-known paths,
then scores about 30 signals in five weighted categories. Pure standard
library (urllib); the network layer is the single function ``_fetch`` so
tests can patch it and run fully offline.

Design notes:
- ``_fetch`` only offers ``Accept-Encoding: gzip, deflate`` because the
  standard library cannot decode Brotli; virtually all servers fall back
  to gzip when it is offered, so the compression check reads the homepage
  response's Content-Encoding header.
- ``run_audit`` has a global wall-clock budget (``AUDIT_BUDGET``); the
  homepage and the six text/status fetches run concurrently, the three
  bot homepage fetches follow once the homepage is confirmed reachable,
  and any fetch still outstanding at its phase deadline degrades to a
  ``status=None`` result instead of blocking the audit.
- An unreachable site is a result, not an exception: ``run_audit`` returns
  ``total_score=None`` plus an ``error`` field. ``ValueError`` is reserved
  for malformed domain input.
"""

from __future__ import annotations

import argparse
import html as html_lib
import http.client
import ipaddress
import json
import random
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as _FutureTimeoutError
from datetime import datetime, timezone
from typing import Final, Literal, Protocol, TypedDict


FETCH_TIMEOUT: Final = 6.0  # seconds; cap on a single attempt's socket timeout
# Global wall-clock budget for one run_audit call, in seconds.
AUDIT_BUDGET = 25.0
_PHASE_A_FRACTION = 0.6  # homepage + text/status fetches
_FALLBACK_FRACTION = 0.8  # http fallback must finish by here
_MIN_ATTEMPT_TIMEOUT = 0.5  # never start/sleep away the last attempt slot
# Bound total in-flight fetches across concurrent audits (not per audit).
_MAX_CONCURRENT_FETCHES = 32
_FETCH_SLOTS = threading.BoundedSemaphore(_MAX_CONCURRENT_FETCHES)
_MAX_BODY_BYTES = 800_000
_MAX_DECODED_BYTES = 2_000_000  # cap after decompression; see _decode_body
_READ_CHUNK_BYTES = 65_536

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)
GPTBOT_UA = "Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)"
CLAUDEBOT_UA = "Mozilla/5.0 (compatible; ClaudeBot/1.0; +https://claude.com/bot)"
OAI_SEARCHBOT_UA = (
    "Mozilla/5.0 (compatible; OAI-SearchBot/1.0; +https://openai.com/searchbot)"
)

# Category weights for the total score; keys are stable API surface.
CATEGORY_WEIGHTS: Final[dict[CategoryKey, float]] = {
    "robots_access": 0.30,
    "machine_readable": 0.25,
    "entity_structure": 0.20,
    "performance_basics": 0.15,
    "trust_contact": 0.10,
}
CATEGORY_LABELS: Final[dict[CategoryKey, tuple[str, str]]] = {
    "robots_access": ("机器人可达性", "Bot accessibility"),
    "machine_readable": ("机器可读面", "Machine-readable surface"),
    "entity_structure": ("实体与内容结构", "Entity & content structure"),
    "performance_basics": ("性能与基础", "Performance & basics"),
    "trust_contact": ("信任与联系", "Trust & contact"),
}

_STATUS_POINTS: Final[dict[Literal["pass", "warn", "fail"], float]] = {
    "pass": 1.0,
    "warn": 0.5,
    "fail": 0.0,
}  # "info" is excluded from scoring

_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
_CHALLENGE_MARKERS = (
    "just a moment",
    "cf-challenge",
    "challenge-platform",
    "/cdn-cgi/challenge",
    "attention required",
    "checking your browser",
)


# --- Types ------------------------------------------------------------------
# Plain dicts at runtime (JSON shape is the public contract); TypedDict gives
# mypy the key names so a typo'd key fails type-checking, not production.

Status = Literal["pass", "warn", "fail", "info"]

CategoryKey = Literal[
    "robots_access",
    "machine_readable",
    "entity_structure",
    "performance_basics",
    "trust_contact",
]


class FetchResult(TypedDict):
    url: str
    final_url: str
    status: int | None          # None = network failure, see error
    headers: dict[str, str]     # keys lower-cased
    body: bytes                 # decompressed
    elapsed: float              # seconds, whole fetch incl. retries
    attempt_elapsed: float      # seconds, final attempt only
    error: str | None


class Check(TypedDict):
    id: str
    label_zh: str
    label_en: str
    status: Status
    detail: str
    detail_en: str


class TopIssue(Check):
    category: CategoryKey


class CategoryResult(TypedDict):
    label_zh: str
    label_en: str
    score: int
    checks: list[Check]


class RobotsGroup(TypedDict):
    agents: set[str]                    # lower-cased user-agent tokens
    rules: list[tuple[str, str]]        # (kind, path); kind in {"allow", "disallow"}


class AuditContext(TypedDict):
    home: FetchResult
    home_text: str
    robots: FetchResult
    robots_groups: list[RobotsGroup]
    llms: FetchResult
    sitemap: FetchResult
    ai: FetchResult
    contact: FetchResult
    privacy: FetchResult
    bot_gptbot: FetchResult
    bot_claudebot: FetchResult
    bot_oai: FetchResult
    jsonld_types: set[str]
    hrefs: list[str]


class AuditResult(TypedDict):
    domain: str
    total_score: int | None     # None = site unreachable, see error/error_en
    error: str | None
    error_en: str | None
    categories: dict[CategoryKey, CategoryResult]
    top_issues: list[TopIssue]
    fetched_at: str             # ISO 8601 UTC


class _Readable(Protocol):
    """What _read_limited needs: HTTPResponse and HTTPError both qualify."""

    def read(self, size: int = ...) -> bytes: ...


# --- Input handling -------------------------------------------------------


def _normalize_domain(raw: str) -> str:
    """Accept ``example.com`` or ``https://example.com/...``; return the host.

    Raises ValueError for anything that is not a plausible public domain.
    """
    if not isinstance(raw, str):
        raise ValueError("域名必须是字符串")
    value = raw.strip().lower()
    if not value:
        raise ValueError("域名为空")
    if "://" in value:
        scheme, value = value.split("://", 1)
        if scheme not in ("http", "https"):
            raise ValueError(f"不支持的协议：{scheme}")
    host = value.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    host = host.rsplit("@", 1)[-1]  # drop any userinfo
    if ":" in host:
        host, _, port = host.partition(":")
        if not port.isdigit():
            raise ValueError(f"非法端口：{port}")
    host = host.strip().rstrip(".")
    if not _DOMAIN_RE.match(host):
        raise ValueError(f"非法域名：{raw!r}")
    return host


# --- SSRF guard -------------------------------------------------------------
#
# _normalize_domain only checks syntax: an attacker-controlled domain can
# still resolve to 127.0.0.1, 169.254.169.254 (cloud metadata) or any
# RFC1918 address. Every outbound fetch therefore re-validates the host
# after DNS resolution, and every redirect hop is re-validated the same
# way (plus: no https->http downgrade). NOTE: pre-resolution cannot
# fully stop DNS rebinding (the check and the connect resolve
# separately); an egress firewall/proxy denying non-public ranges
# remains the primary defence when this engine is exposed publicly.

_MAX_REDIRECTS = 5
_DEFAULT_PORTS = {"http": 80, "https": 443}


class _BlockedHostError(ValueError):
    """The fetch target was refused by the SSRF guard (never retried)."""


# Ranges some Python versions classify inconsistently via is_global /
# is_private; deny them explicitly. A public website never legitimately
# resolves into any of these.
_EXPLICIT_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "100.64.0.0/10",  # CGNAT shared address space
        "192.0.0.0/24",  # IETF protocol assignments
        "192.0.2.0/24",  # TEST-NET-1 (documentation)
        "198.18.0.0/15",  # benchmarking
        "198.51.100.0/24",  # TEST-NET-2 (documentation)
        "203.0.113.0/24",  # TEST-NET-3 (documentation)
        "240.0.0.0/4",  # reserved (incl. 255.255.255.255)
        "2001:db8::/32",  # documentation
    )
)


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.sixtofour is not None or ip.teredo is not None:
            return False  # tunnelled forms can embed a private IPv4 target
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped  # ::ffff:127.0.0.1 must be judged as IPv4
    if any(
        ip.version == network.version and ip in network
        for network in _EXPLICIT_BLOCKED_NETWORKS
    ):
        return False
    return bool(
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_reserved
        and not ip.is_multicast
        and not ip.is_unspecified
    )


def _assert_public_host(host: str, port: int) -> None:
    """Raise _BlockedHostError unless every resolved address is public."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise _BlockedHostError("域名解析失败") from exc
    if not infos:
        raise _BlockedHostError("域名解析失败")
    for info in infos:
        # sockaddr[0] may carry a zone id (fe80::1%eth0); strip it first.
        ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        if not _is_public_ip(ip):
            # Do not echo the host or address: that would aid probing.
            raise _BlockedHostError("域名解析到非公网地址，已拒绝")


def _validate_fetch_url(url: str) -> None:
    """SSRF-validate one outbound URL (initial fetch or redirect hop)."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in _DEFAULT_PORTS or not parts.hostname:
        raise _BlockedHostError("抓取目标已被拒绝")
    if parts.username or parts.password:
        raise _BlockedHostError("抓取目标已被拒绝")
    try:
        ipaddress.ip_address(parts.hostname)
    except ValueError:
        pass  # a domain name, as expected
    else:
        raise _BlockedHostError("抓取目标已被拒绝")  # IP-literal host
    try:
        port = parts.port
    except ValueError as exc:
        raise _BlockedHostError("抓取目标已被拒绝") from exc
    default_port = _DEFAULT_PORTS[parts.scheme]
    if port is not None and port != default_port:
        raise _BlockedHostError("抓取目标已被拒绝")  # non-standard port
    _assert_public_host(parts.hostname, default_port)


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow redirects only to SSRF-validated http(s) targets.

    Cross-host redirects stay allowed (apex -> www, domain migrations)
    as long as the target is public; https->http downgrades are not.
    """

    max_redirections = _MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urllib.parse.urlsplit(newurl)
        current_scheme = (
            urllib.parse.urlsplit(req.full_url).scheme.lower() if req else ""
        )
        if current_scheme == "https" and parts.scheme.lower() == "http":
            # URLError (not ValueError) so _fetch's existing branch
            # reports it sanitised and _is_retryable does not retry.
            raise urllib.error.URLError("redirect blocked (https downgrade)")
        if parts.hostname and "%" in parts.hostname:  # IPv6 zone id
            raise urllib.error.URLError("redirect blocked (zone id)")
        _validate_fetch_url(newurl)  # raises _BlockedHostError
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# ProxyHandler({}) : never inherit http_proxy/https_proxy from the
# environment -- a proxy would resolve DNS itself and bypass the guard.
# Configure a proxy explicitly here if a deployment needs one, and let
# the proxy/egress firewall enforce the non-public ranges then.
_OPENER = urllib.request.build_opener(
    _SafeRedirectHandler(),
    urllib.request.ProxyHandler({}),
)


# --- Fetch layer (patched by tests) ---------------------------------------


def _inflate_capped(raw: bytes, wbits: int) -> bytes | None:
    """Inflate at most ``_MAX_DECODED_BYTES``; ``None`` if the stream is invalid.

    Output beyond the cap is discarded (left in ``unconsumed_tail``), never
    materialised, so a small highly-compressible body cannot expand without
    bound in memory. A truncated stream yields its decompressed prefix
    instead of raising: an egress proxy once cut a gzip response short
    mid-body (A02c, observed at 8029 bytes), and keeping the prefix keeps
    the audit usable instead of failing the run. Concatenated gzip members
    (``unused_data`` after end-of-stream) are followed until the cap,
    matching ``gzip.decompress``. An empty-but-valid stream returns
    ``b""``, distinct from the ``None`` invalid-stream signal, so callers
    do not mistake a legitimate empty response for a decode failure.
    """
    out = bytearray()
    data = raw
    completed = False  # at least one member reached end-of-stream
    while data and len(out) < _MAX_DECODED_BYTES:
        decoder = zlib.decompressobj(wbits)
        try:
            out += decoder.decompress(data, _MAX_DECODED_BYTES - len(out))
        except zlib.error:
            return bytes(out) if out or completed else None
        completed = completed or decoder.eof
        if wbits != 31:
            break  # zlib/raw-deflate: unused_data is trailing junk, not a member
        data = decoder.unused_data
    return bytes(out)


def _decode_body(raw: bytes, content_encoding: str) -> bytes:
    """Decode a response body; the result never exceeds ``_MAX_DECODED_BYTES``."""
    encoding = (content_encoding or "").lower()
    if "gzip" in encoding:
        decoded = _inflate_capped(raw, 31)
        return raw[:_MAX_DECODED_BYTES] if decoded is None else decoded
    if "deflate" in encoding:
        decoded = _inflate_capped(raw, zlib.MAX_WBITS)
        if decoded is None:  # not zlib-wrapped; try raw deflate
            decoded = _inflate_capped(raw, -zlib.MAX_WBITS)
        return raw[:_MAX_DECODED_BYTES] if decoded is None else decoded
    return raw[:_MAX_DECODED_BYTES]



# How many times _fetch retries one URL when the connection is cut short
# or reset (egress proxy flakiness, A02c). HTTP status responses
# (including HTTPError) are final and are never retried.
_FETCH_ATTEMPTS = 3
_FETCH_RETRY_DELAY = 0.5  # base seconds; jitter cap doubles per retry


def _read_limited(
    stream: _Readable, deadline: float | None = None
) -> tuple[bytes, bool]:
    """Read up to _MAX_BODY_BYTES in chunks; return (raw, truncated).

    Chunked so a slow-drip body cannot outlive ``deadline``: the
    deadline is checked between chunks and whatever arrived is
    returned with ``truncated=True`` for the caller to salvage. When
    the connection is cut short mid-body, ``http.client`` raises
    IncompleteRead — its ``partial`` attribute still holds the bytes
    that arrived, which are appended the same way.
    """
    chunks: list[bytes] = []
    total = 0
    read1 = getattr(stream, "read1", None)
    while total < _MAX_BODY_BYTES:
        if deadline is not None and time.monotonic() >= deadline:
            return b"".join(chunks), True
        want = min(_READ_CHUNK_BYTES, _MAX_BODY_BYTES - total)
        try:
            chunk = read1(want) if read1 is not None else stream.read(want)
        except http.client.IncompleteRead as exc:
            if exc.partial:
                chunks.append(exc.partial[: _MAX_BODY_BYTES - total])
            return b"".join(chunks), True
        if not chunk:
            return b"".join(chunks), False
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks), False


def _is_retryable(exc: BaseException) -> bool:
    """True for transient connection failures worth one more attempt."""
    if isinstance(
        exc,
        (http.client.RemoteDisconnected, TimeoutError, ConnectionError),
    ):
        return True
    reason = getattr(exc, "reason", None)
    # ConnectionError covers reset/aborted/broken-pipe. DNS failures
    # (gaierror) are plain OSError and stay non-retryable.
    return isinstance(reason, (TimeoutError, ConnectionError))


def _retry_delay(attempt: int, deadline: float) -> float:
    """Full-jitter backoff that never consumes the last attempt's slot.

    Parallel fetches against one host failing together used to retry
    together on the same fixed schedule, doubling instantaneous load
    on the origin (and tripping WAFs); jitter decorrelates them.
    """
    cap = min(2.0, _FETCH_RETRY_DELAY * 2**attempt)
    remaining = deadline - time.monotonic()
    return max(
        0.0, min(random.uniform(0, cap), remaining - _MIN_ATTEMPT_TIMEOUT)
    )


def _fetch(url: str, ua: str, timeout: float = FETCH_TIMEOUT) -> FetchResult:
    """GET ``url`` and return a plain dict; network errors never raise.

    ``timeout`` is the total budget in seconds for this fetch,
    including retries and backoff sleeps — not a per-attempt timeout.
    Each attempt's socket timeout is capped at ``FETCH_TIMEOUT`` and
    at the budget remaining. (Previously the default allowed
    3 attempts x 6s + sleeps = 19.5s; ``run_audit`` now passes the
    remaining audit budget explicitly.) The target is SSRF-validated
    before connecting and on every redirect hop; a refused target is
    a failed fetch (``status=None``), never an exception.

    Keys: url, final_url, status (int or None), headers (lower-cased),
    body (bytes, decompressed), elapsed (seconds, whole fetch),
    attempt_elapsed (seconds, final attempt only — what response-time
    scoring reads, so proxy retries are not scored as site slowness),
    error (str or None).

    A response cut short by the network (egress proxy, A02c) is retried;
    if every attempt is cut short, the longest partial body received is
    still decoded (truncated gzip yields its decompressed prefix) and
    returned with its HTTP status instead of failing the fetch.
    """
    started = time.monotonic()
    deadline = started + max(timeout, 0.0)
    result: FetchResult = {
        "url": url,
        "final_url": url,
        "status": None,
        "headers": {},
        "body": b"",
        "elapsed": 0.0,
        "attempt_elapsed": 0.0,
        "error": None,
    }
    try:
        _validate_fetch_url(url)
    except _BlockedHostError as exc:
        result["error"] = str(exc)
        result["elapsed"] = round(time.monotonic() - started, 3)
        return result
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,text/plain,*/*",
            "Accept-Encoding": "gzip, deflate",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    best_raw = b""
    best_snapshot: tuple[int | None, str, dict[str, str]] | None = None
    last_error: str | None = None
    for attempt in range(_FETCH_ATTEMPTS):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            last_error = last_error or (
                "connection timed out (fetch deadline exceeded)"
            )
            break
        if not _FETCH_SLOTS.acquire(timeout=remaining):
            last_error = (
                "connection timed out waiting for a fetch concurrency slot"
            )
            break
        attempt_started = time.monotonic()
        retry = False
        try:
            try:
                attempt_timeout = min(
                    FETCH_TIMEOUT, deadline - attempt_started
                )
                if attempt_timeout <= 0:
                    raise TimeoutError(
                        "connection timed out (fetch deadline exceeded)"
                    )
                with _OPENER.open(
                    request, timeout=attempt_timeout
                ) as response:
                    result["status"] = response.status
                    result["final_url"] = response.geturl()
                    result["headers"] = {
                        key.lower(): value
                        for key, value in response.headers.items()
                    }
                    raw, truncated = _read_limited(response, deadline)
                    if truncated:
                        if len(raw) > len(best_raw):
                            best_raw = raw
                            best_snapshot = (
                                result["status"],
                                result["final_url"],
                                dict(result["headers"]),
                            )
                        last_error = f"incomplete read ({len(raw)} bytes)"
                        retry = attempt < _FETCH_ATTEMPTS - 1
                    else:
                        result["body"] = _decode_body(
                            raw,
                            result["headers"].get("content-encoding", ""),
                        )
                        result["elapsed"] = round(
                            time.monotonic() - started, 3
                        )
                        return result
            except _BlockedHostError as exc:
                # A redirect hop was refused: discard any salvaged
                # partial body and report a failed fetch.
                result["status"] = None
                result["headers"] = {}
                result["body"] = b""
                result["error"] = str(exc)
                result["elapsed"] = round(time.monotonic() - started, 3)
                return result
            except urllib.error.HTTPError as exc:
                result["status"] = exc.code
                result["final_url"] = exc.geturl() or url
                if exc.headers is not None:
                    result["headers"] = {
                        key.lower(): value
                        for key, value in exc.headers.items()
                    }
                try:
                    raw, _truncated = _read_limited(exc, deadline)
                    result["body"] = _decode_body(
                        raw, result["headers"].get("content-encoding", "")
                    )
                except Exception:
                    result["body"] = b""
                result["elapsed"] = round(time.monotonic() - started, 3)
                return result
            except (
                urllib.error.URLError,
                TimeoutError,
                OSError,
                http.client.HTTPException,
            ) as exc:
                last_error = str(getattr(exc, "reason", exc))
                retry = (
                    _is_retryable(exc) and attempt < _FETCH_ATTEMPTS - 1
                )
                if not retry:
                    result["error"] = last_error
        finally:
            # Runs before any return above propagates, so
            # attempt_elapsed is set on every exit path. The slot is
            # released before the backoff sleep below.
            result["attempt_elapsed"] = round(
                time.monotonic() - attempt_started, 3
            )
            _FETCH_SLOTS.release()
        if not retry:
            break
        if deadline - time.monotonic() <= _MIN_ATTEMPT_TIMEOUT:
            break
        delay = _retry_delay(attempt, deadline)
        if delay > 0:
            time.sleep(delay)
    if best_raw:
        # Every attempt was cut short: salvage the longest partial body.
        assert best_snapshot is not None  # guarded by best_raw
        status, final_url, headers = best_snapshot
        result["status"] = status
        result["final_url"] = final_url
        result["headers"] = headers
        result["body"] = _decode_body(
            best_raw, headers.get("content-encoding", "")
        )
        result["error"] = None
    else:
        # Nothing usable arrived: report a failed fetch, not a 200 with
        # an empty body (the old code left the status behind, which let
        # an empty body score as a successful bot fetch).
        if result["error"] is None and last_error is not None:
            result["error"] = last_error
        result["status"] = None
        result["body"] = b""
    result["elapsed"] = round(time.monotonic() - started, 3)
    return result



_ERROR_DETAILS = (
    (
        ("redirect blocked",),
        ("重定向目标不安全，已拒绝", "the redirect target was blocked as unsafe"),
    ),
    (
        ("非公网",),
        ("域名解析到非公网地址，已拒绝", "the domain resolves to a non-public address and was blocked"),
    ),
    (
        ("name or service not known", "name resolution", "getaddrinfo", "nodename nor servname"),
        ("域名解析失败", "the domain name could not be resolved"),
    ),
    (("timed out", "timeout"), ("连接超时", "the connection timed out")),
    (
        ("certificate", "ssl", "tls"),
        ("TLS 证书校验失败", "the TLS certificate could not be verified"),
    ),
    (("connection refused",), ("连接被拒绝", "the connection was refused")),
    (
        ("connection reset", "remote end closed", "connection aborted"),
        ("连接被对方中断", "the connection was closed by the site"),
    ),
)


def _describe_error(reason: str) -> tuple[str, str]:
    """Map a raw fetch exception string to a clean bilingual detail.

    Raw exception text (``[Errno -2] Name or service not known``) must
    never reach the customer-facing result page.
    """
    text = (reason or "").lower()
    for needles, pair in _ERROR_DETAILS:
        if any(needle in text for needle in needles):
            return pair
    return ("网络连接失败", "a network error occurred")


def _text(resp: FetchResult) -> str:
    if resp["status"] is None or not resp["body"]:
        return ""
    charset = "utf-8"
    match = re.search(r"charset=([\w-]+)", resp["headers"].get("content-type", ""))
    if match:
        charset = match.group(1)
    try:
        return resp["body"].decode(charset, errors="replace")
    except (LookupError, UnicodeDecodeError):
        return resp["body"].decode("utf-8", errors="replace")


def _looks_like_challenge(resp: FetchResult) -> bool:
    if resp["headers"].get("cf-mitigated", "").lower() == "challenge":
        return True
    text = _text(resp).lower()
    return any(marker in text for marker in _CHALLENGE_MARKERS)


# --- robots.txt ------------------------------------------------------------


def _parse_robots(text: str) -> list[RobotsGroup]:
    """Return groups: [{"agents": {lower token,...}, "rules": [(kind, path)]}]."""
    groups: list[RobotsGroup] = []
    current: RobotsGroup | None = None
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if current is None or current["rules"]:
                current = {"agents": set(), "rules": []}
                groups.append(current)
            current["agents"].add(value.lower())
        elif key in ("allow", "disallow") and current is not None:
            current["rules"].append((key, value))
    return groups


def _robots_allows(groups: list[RobotsGroup], agent: str, path: str = "/") -> bool:
    """Longest-match robots evaluation for one agent token and path."""
    matched = [g for g in groups if agent.lower() in g["agents"]]
    if not matched:
        matched = [g for g in groups if "*" in g["agents"]]
    if not matched:
        return True
    best_len = -1
    allowed = True
    for group in matched:
        for kind, rule_path in group["rules"]:
            if not rule_path or not path.startswith(rule_path):
                continue
            if len(rule_path) > best_len or (
                len(rule_path) == best_len and kind == "allow"
            ):
                best_len = len(rule_path)
                allowed = kind == "allow"
    return allowed


# --- Homepage HTML helpers --------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")
_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_LINK_TAG_RE = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
_JSONLD_RE = re.compile(
    r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)


def _attr(tag: str, name: str) -> str:
    match = re.search(rf"{name}\s*=\s*[\"']([^\"']*)[\"']", tag, re.IGNORECASE)
    return match.group(1) if match else ""


def _clean_text(fragment: str) -> str:
    return html_lib.unescape(_TAG_RE.sub(" ", fragment)).strip()


def _meta_content(text: str, name: str) -> str:
    for tag in _META_TAG_RE.findall(text):
        if _attr(tag, "name").lower() == name:
            return _attr(tag, "content")
    return ""


def _jsonld_types(text: str) -> set[str]:
    types: set[str] = set()

    def collect(node: object) -> None:
        if isinstance(node, dict):
            node_type = node.get("@type")
            if isinstance(node_type, str):
                types.add(node_type)
            elif isinstance(node_type, list):
                types.update(item for item in node_type if isinstance(item, str))
            for value in node.values():
                collect(value)
        elif isinstance(node, list):
            for item in node:
                collect(item)

    for block in _JSONLD_RE.findall(text):
        try:
            collect(json.loads(block.strip()))
        except (ValueError, RecursionError):
            continue
    return types


def _hrefs(text: str) -> list[str]:
    return re.findall(r"href\s*=\s*[\"']([^\"']*)[\"']", text, re.IGNORECASE)


# --- Check construction -----------------------------------------------------


def _check(
    check_id: str,
    label_zh: str,
    label_en: str,
    status: Status,
    detail: str,
    detail_en: str = "",
) -> Check:
    return {
        "id": check_id,
        "label_zh": label_zh,
        "label_en": label_en,
        "status": status,
        "detail": detail,
        "detail_en": detail_en,
    }


def _score_checks(checks: list[Check]) -> int:
    earned = 0.0
    applicable = 0
    for check in checks:
        status = check["status"]
        if status == "info":
            continue
        earned += _STATUS_POINTS[status]
        applicable += 1
    if applicable == 0:
        return 0
    return round(100 * earned / applicable)



def _bot_fetch_check(check_id: str, label_zh: str, label_en: str, resp: FetchResult) -> Check:
    if resp["status"] is None:
        return _check(check_id, label_zh, label_en, "warn", f"实测抓取失败：{resp['error']}", f"Live fetch failed: {resp['error']}")
    if resp["status"] in (401, 403):
        suffix = "（疑似防火墙/挑战拦截）" if _looks_like_challenge(resp) else ""
        suffix_en = " (possible firewall/challenge block)" if _looks_like_challenge(resp) else ""
        return _check(
            check_id, label_zh, label_en, "fail", f"实测抓取被拒绝：HTTP {resp['status']}{suffix}", f"Live fetch refused: HTTP {resp['status']}{suffix_en}"
        )
    if resp["status"] == 200:
        if _looks_like_challenge(resp):
            return _check(
                check_id, label_zh, label_en, "warn", "返回 200 但疑似验证码/挑战页，机器人可能拿不到正文", "Returned 200 but looks like a CAPTCHA/challenge page; bots may not get the real content"
            )
        return _check(check_id, label_zh, label_en, "pass", "实测抓取成功（HTTP 200）", "Live fetch succeeded (HTTP 200)")
    return _check(check_id, label_zh, label_en, "warn", f"实测抓取状态异常：HTTP {resp['status']}", f"Live fetch returned an unexpected status: HTTP {resp['status']}")


def _robots_checks(ctx: AuditContext) -> list[Check]:
    resp = ctx["robots"]
    checks: list[Check] = []
    exists = resp["status"] == 200
    checks.append(
        _check(
            "robots_exists",
            "robots.txt 存在",
            "robots.txt present",
            "pass" if exists else "fail",
            "已找到 robots.txt" if exists else "未找到 robots.txt，爬虫缺少官方抓取规则",
            "robots.txt found" if exists else "No robots.txt found; crawlers have no official crawling rules",
        )
    )
    bots = [
        ("gptbot", "GPTBot"),
        ("claudebot", "ClaudeBot"),
        ("oai-searchbot", "OAI-SearchBot"),
        ("perplexitybot", "PerplexityBot"),
        ("google-extended", "Google-Extended"),
    ]
    for token, display in bots:
        check_id = f"robots_allows_{token.replace('-', '_')}"
        if not exists:
            checks.append(
                _check(
                    check_id,
                    f"放行 {display}",
                    f"Allows {display}",
                    "warn",
                    "无 robots.txt：默认放行，但没有对 AI 爬虫做显式声明", "No robots.txt: allowed by default, but no explicit declaration for AI crawlers",
                )
            )
        elif _robots_allows(ctx["robots_groups"], token):
            checks.append(
                _check(check_id, f"放行 {display}", f"Allows {display}", "pass", f"robots.txt 放行 {display}", f"robots.txt allows {display}")
            )
        else:
            checks.append(
                _check(
                    check_id,
                    f"放行 {display}",
                    f"Allows {display}",
                    "fail",
                    f"robots.txt 对 {display} 设有 Disallow 规则，抓取被拒", f"robots.txt has a Disallow rule for {display}; crawling is refused",
                )
            )
    checks.append(_bot_fetch_check("fetch_gptbot", "GPTBot 实测抓取", "GPTBot live fetch", ctx["bot_gptbot"]))
    checks.append(_bot_fetch_check("fetch_claudebot", "ClaudeBot 实测抓取", "ClaudeBot live fetch", ctx["bot_claudebot"]))
    checks.append(
        _bot_fetch_check("fetch_oai_searchbot", "OAI-SearchBot 实测抓取", "OAI-SearchBot live fetch", ctx["bot_oai"])
    )
    return checks


def _machine_checks(ctx: AuditContext) -> list[Check]:
    checks: list[Check] = []
    llms = ctx["llms"]
    llms_text = _text(llms)
    if llms["status"] == 200:
        checks.append(
            _check("llms_exists", "llms.txt 存在", "llms.txt present", "pass", "已提供 llms.txt", "llms.txt is provided")
        )
        length = len(llms_text)
        if length >= 1500:
            status, detail, detail_en = "pass", f"llms.txt 内容充实（{length} 字符）", f"llms.txt is substantial ({length} characters)"
        elif length >= 300:
            status, detail, detail_en = "warn", f"llms.txt 内容偏薄（{length} 字符），建议补全公司事实与页面索引", f"llms.txt is thin ({length} characters); add company facts and a page index"
        else:
            status, detail, detail_en = "warn", f"llms.txt 内容过少（{length} 字符），接近空壳", f"llms.txt is nearly empty ({length} characters)"
        checks.append(_check("llms_substantial", "llms.txt 内容充实度", "llms.txt substance", status, detail, detail_en))
    else:
        checks.append(
            _check(
                "llms_exists",
                "llms.txt 存在",
                "llms.txt present",
                "warn",
                "未提供 llms.txt：AI 代理缺少一份机器可读的公司说明书", "No llms.txt: AI agents lack a machine-readable company fact sheet",
            )
        )
        checks.append(
            _check("llms_substantial", "llms.txt 内容充实度", "llms.txt substance", "info", "无 llms.txt，跳过", "No llms.txt; skipped")
        )
    sitemap = ctx["sitemap"]
    if sitemap["status"] == 200:
        checks.append(_check("sitemap_exists", "sitemap.xml 存在", "sitemap.xml present", "pass", "已提供 sitemap.xml", "sitemap.xml is provided"))
        count = _text(sitemap).count("<loc>")
        if count >= 10:
            status, detail, detail_en = "pass", f"sitemap 收录 {count} 个 URL", f"Sitemap lists {count} URLs"
        elif count >= 1:
            status, detail, detail_en = "warn", f"sitemap 仅收录 {count} 个 URL，覆盖不足", f"Sitemap lists only {count} URLs; coverage is incomplete"
        else:
            status, detail, detail_en = "fail", "sitemap.xml 中没有找到任何 URL", "No URLs found in sitemap.xml"
        checks.append(_check("sitemap_size", "sitemap 收录量", "Sitemap URL count", status, detail, detail_en))
    else:
        checks.append(
            _check("sitemap_exists", "sitemap.xml 存在", "sitemap.xml present", "fail", "未找到 sitemap.xml，搜索引擎难以完整发现页面", "No sitemap.xml found; search engines cannot discover all pages")
        )
        checks.append(_check("sitemap_size", "sitemap 收录量", "Sitemap URL count", "info", "无 sitemap，跳过", "No sitemap; skipped"))
    if ctx["ai"]["status"] == 200:
        checks.append(_check("ai_txt", "ai.txt 存在（加分）", "ai.txt present (bonus)", "pass", "已提供 ai.txt", "ai.txt is provided"))
    else:
        checks.append(
            _check("ai_txt", "ai.txt 存在（加分）", "ai.txt present (bonus)", "info", "未提供 ai.txt（加分项，不扣分）", "No ai.txt (bonus item; no points deducted)")
        )
    types = ctx["jsonld_types"]
    if types:
        checks.append(
            _check(
                "jsonld_exists",
                "JSON-LD 结构化数据",
                "JSON-LD structured data",
                "pass",
                f"检测到 JSON-LD 类型：{', '.join(sorted(types))}", f"JSON-LD types detected: {', '.join(sorted(types))}",
            )
        )
        entity = sorted(types & {"Organization", "WebSite"})
        if entity:
            checks.append(
                _check(
                    "jsonld_entity_types",
                    "实体型 schema",
                    "Entity schema types",
                    "pass",
                    f"包含实体型 schema：{', '.join(entity)}，有助 AI 确认公司实体", f"Includes entity schema ({', '.join(entity)}), helping AI confirm the company entity",
                )
            )
        else:
            checks.append(
                _check(
                    "jsonld_entity_types",
                    "实体型 schema",
                    "Entity schema types",
                    "warn",
                    "有 JSON-LD 但缺少 Organization/WebSite 实体型 schema", "JSON-LD present but no Organization/WebSite entity schema",
                )
            )
    else:
        checks.append(
            _check("jsonld_exists", "JSON-LD 结构化数据", "JSON-LD structured data", "fail", "首页未检测到 JSON-LD 结构化数据", "No JSON-LD structured data detected on the homepage")
        )
        checks.append(
            _check("jsonld_entity_types", "实体型 schema", "Entity schema types", "info", "无 JSON-LD，跳过", "No JSON-LD; skipped")
        )
    return checks


def _structure_checks(ctx: AuditContext) -> list[Check]:
    text = ctx["home_text"]
    checks: list[Check] = []
    title_match = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
    title = _clean_text(title_match.group(1)) if title_match else ""
    if not title:
        checks.append(_check("title_tag", "页面标题 title", "Title tag", "fail", "首页缺少 title 标签", "The homepage has no title tag"))
    elif 10 <= len(title) <= 65:
        checks.append(_check("title_tag", "页面标题 title", "Title tag", "pass", f"title 长度合适（{len(title)} 字符）", f"Title length is good ({len(title)} characters)"))
    else:
        checks.append(
            _check("title_tag", "页面标题 title", "Title tag", "warn", f"title 长度异常（{len(title)} 字符，建议 10–65）", f"Title length is off ({len(title)} characters; 10-65 recommended)")
        )
    description = _meta_content(text, "description").strip()
    if not description:
        checks.append(
            _check("meta_description", "页面描述 description", "Meta description", "warn", "首页缺少 meta description", "The homepage has no meta description")
        )
    elif 40 <= len(description) <= 170:
        checks.append(
            _check("meta_description", "页面描述 description", "Meta description", "pass", f"description 长度合适（{len(description)} 字符）", f"Description length is good ({len(description)} characters)")
        )
    else:
        checks.append(
            _check(
                "meta_description",
                "页面描述 description",
                "Meta description",
                "warn",
                f"description 长度异常（{len(description)} 字符，建议 40–170）", f"Description length is off ({len(description)} characters; 40-170 recommended)",
            )
        )
    h1_count = len(re.findall(r"<h1[\s>]", text, re.IGNORECASE))
    if h1_count == 1:
        checks.append(_check("h1_unique", "H1 唯一性", "Single H1", "pass", "首页恰好一个 H1", "Exactly one H1 on the homepage"))
    elif h1_count == 0:
        checks.append(_check("h1_unique", "H1 唯一性", "Single H1", "fail", "首页没有 H1，主题不明确", "No H1 on the homepage; the topic is unclear"))
    else:
        checks.append(
            _check("h1_unique", "H1 唯一性", "Single H1", "warn", f"首页有 {h1_count} 个 H1，主题信号被稀释", f"{h1_count} H1 tags on the homepage; the topic signal is diluted")
        )
    if any("hreflang" in tag.lower() for tag in _LINK_TAG_RE.findall(text)):
        checks.append(_check("hreflang", "hreflang 多语言标注", "hreflang annotations", "pass", "检测到 hreflang 标注", "hreflang annotations detected"))
    else:
        checks.append(
            _check(
                "hreflang",
                "hreflang 多语言标注",
                "hreflang annotations",
                "warn",
                "未检测到 hreflang：多语言站点应标注各语言版本对应关系", "No hreflang detected; multilingual sites should declare how language versions correspond",
            )
        )
    if any(_attr(tag, "rel").lower() == "canonical" for tag in _LINK_TAG_RE.findall(text)):
        checks.append(_check("canonical", "canonical 规范链接", "Canonical link", "pass", "已设置 canonical", "Canonical link is set"))
    else:
        checks.append(_check("canonical", "canonical 规范链接", "Canonical link", "warn", "未检测到 canonical 链接", "No canonical link detected"))
    headings = re.findall(r"<h[23][^>]*>(.*?)</h[23]>", text, re.IGNORECASE | re.DOTALL)
    has_question = any(("?" in _clean_text(h) or "？" in _clean_text(h)) for h in headings)
    if "FAQPage" in ctx["jsonld_types"] or has_question:
        checks.append(
            _check("faq_structure", "问答式内容结构", "Q&A content structure", "pass", "检测到 FAQ schema 或问句式标题，易被 AI 摘引", "FAQ schema or question-style headings detected; easy for AI to quote")
        )
    else:
        checks.append(
            _check(
                "faq_structure",
                "问答式内容结构",
                "Q&A content structure",
                "warn",
                "未检测到 FAQ schema 或问句式标题：问答结构更易被 AI 答案引用", "No FAQ schema or question-style headings; Q&A structure is quoted by AI answers more often",
            )
        )
    return checks


def _performance_checks(ctx: AuditContext) -> list[Check]:
    home = ctx["home"]
    checks: list[Check] = []
    if home["final_url"].startswith("https://"):
        checks.append(_check("https_enabled", "HTTPS", "HTTPS enabled", "pass", "首页经 HTTPS 提供", "The homepage is served over HTTPS"))
    else:
        checks.append(_check("https_enabled", "HTTPS", "HTTPS enabled", "fail", "首页未启用 HTTPS（或未跳转到 HTTPS）", "The homepage is not on HTTPS (or does not redirect to it)"))
    status = home["status"]
    if status == 200:
        checks.append(_check("homepage_status", "首页可访问", "Homepage reachable", "pass", "浏览器访问首页返回 200", "Homepage returns 200 to a browser"))
    elif status is not None and status < 400:
        checks.append(
            _check("homepage_status", "首页可访问", "Homepage reachable", "warn", f"首页最终状态码 {status}", f"Final homepage status code: {status}")
        )
    else:
        checks.append(
            _check("homepage_status", "首页可访问", "Homepage reachable", "fail", f"首页返回 HTTP {status}", f"Homepage returns HTTP {status}")
        )
    # Final attempt only: elapsed includes retries/backoff, which is
    # proxy flakiness, not site slowness. .get keeps old fakes working.
    elapsed = home.get("attempt_elapsed", home["elapsed"])
    if elapsed <= 1.0:
        checks.append(_check("response_time", "首页响应时间", "Homepage response time", "pass", f"响应时间 {elapsed:.2f}s", f"Response time {elapsed:.2f}s"))
    elif elapsed <= 2.5:
        checks.append(
            _check("response_time", "首页响应时间", "Homepage response time", "warn", f"响应时间 {elapsed:.2f}s，偏慢", f"Response time {elapsed:.2f}s - on the slow side")
        )
    else:
        checks.append(
            _check("response_time", "首页响应时间", "Homepage response time", "fail", f"响应时间 {elapsed:.2f}s，过慢", f"Response time {elapsed:.2f}s - too slow")
        )
    encoding = home["headers"].get("content-encoding", "").lower()
    if "gzip" in encoding or "deflate" in encoding or "br" in encoding:
        checks.append(
            _check("compression", "响应压缩", "Response compression", "pass", f"已启用压缩（{encoding}）", f"Compression enabled ({encoding})")
        )
    else:
        checks.append(
            _check("compression", "响应压缩", "Response compression", "warn", "未检测到 gzip/br 压缩，页面传输体积偏大", "No gzip/br compression detected; page transfer size is larger than needed")
        )
    if _meta_content(ctx["home_text"], "viewport"):
        checks.append(_check("viewport", "移动端 viewport", "Mobile viewport", "pass", "已设置 viewport", "Viewport meta is set"))
    else:
        checks.append(
            _check("viewport", "移动端 viewport", "Mobile viewport", "fail", "缺少 viewport meta，移动端渲染会出问题", "Missing viewport meta; mobile rendering will break")
        )
    return checks


def _trust_checks(ctx: AuditContext) -> list[Check]:
    hrefs = ctx["hrefs"]
    lowered = [h.lower() for h in hrefs]
    checks: list[Check] = []
    has_mailto = any(h.startswith("mailto:") for h in lowered)
    has_contact_link = any("contact" in h or "联系" in h for h in lowered)
    if has_mailto or has_contact_link or ctx["contact"]["status"] == 200:
        checks.append(_check("contact_reachable", "联系入口可达", "Contact entry reachable", "pass", "首页有联系入口且联系页可达", "The homepage has a contact entry and the contact page is reachable"))
    else:
        checks.append(
            _check(
                "contact_reachable",
                "联系入口可达",
                "Contact entry reachable",
                "warn",
                "首页未发现邮箱/联系页入口，联系页也不可达", "No email/contact entry on the homepage, and the contact page is unreachable",
            )
        )
    has_privacy_link = any("privacy" in h or "隐私" in h for h in lowered)
    if has_privacy_link or ctx["privacy"]["status"] == 200:
        checks.append(_check("privacy_exists", "隐私政策页", "Privacy page", "pass", "隐私政策页存在", "A privacy policy page exists"))
    else:
        checks.append(
            _check("privacy_exists", "隐私政策页", "Privacy page", "warn", "未发现隐私政策页，信任与合规信号缺失", "No privacy policy page found; a trust and compliance signal is missing")
        )
    social = re.compile(r"(?:https?:)?//(?:www\.)?(linkedin\.com|x\.com|twitter\.com)", re.IGNORECASE)
    found = sorted({match.group(1).lower() for match in (social.search(h) for h in hrefs) if match})
    if found:
        checks.append(
            _check("social_links", "社交主页链接", "Social profile links", "pass", f"检测到社交链接：{', '.join(found)}", f"Social links detected: {', '.join(found)}")
        )
    else:
        checks.append(
            _check("social_links", "社交主页链接", "Social profile links", "warn", "未检测到 LinkedIn/X 等社交主页链接", "No LinkedIn/X social profile links detected")
        )
    return checks


# --- Entry point -------------------------------------------------------------


def _text_jobs(base: str) -> dict[str, tuple[str, str]]:
    """Text/status fetches that only depend on ``base`` (phase A)."""
    return {
        "robots": (f"{base}/robots.txt", BROWSER_UA),
        "llms": (f"{base}/llms.txt", BROWSER_UA),
        "sitemap": (f"{base}/sitemap.xml", BROWSER_UA),
        "ai": (f"{base}/ai.txt", BROWSER_UA),
        "contact": (f"{base}/contact", BROWSER_UA),
        "privacy": (f"{base}/privacy", BROWSER_UA),
    }


def _bot_jobs(base: str) -> dict[str, tuple[str, str]]:
    """Bot homepage fetches; sent only after the homepage is confirmed."""
    return {
        "bot_gptbot": (f"{base}/", GPTBOT_UA),
        "bot_claudebot": (f"{base}/", CLAUDEBOT_UA),
        "bot_oai": (f"{base}/", OAI_SEARCHBOT_UA),
    }


def _remaining(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


def _deadline_response(url: str, budget: float) -> FetchResult:
    """Degraded fetch result for work outstanding at its deadline."""
    return {
        "url": url,
        "final_url": url,
        "status": None,
        "headers": {},
        "body": b"",
        "elapsed": round(budget, 3),
        "attempt_elapsed": 0.0,
        "error": "connection timed out (audit deadline exceeded)",
    }


def _collect(
    futures: dict, jobs: dict[str, tuple[str, str]], deadline: float, budget: float
) -> dict[str, FetchResult]:
    """Collect futures by ``deadline``; stragglers degrade, not block."""
    fetched: dict[str, FetchResult] = {}
    for name, future in futures.items():
        try:
            fetched[name] = future.result(timeout=_remaining(deadline))
        except _FutureTimeoutError:
            # A future that finished during the wait still counts;
            # only genuinely outstanding work degrades to status=None,
            # which the existing checks already handle as unreachable.
            fetched[name] = (
                future.result()
                if future.done()
                else _deadline_response(jobs[name][0], budget)
            )
    return fetched


def _run_jobs(
    jobs: dict[str, tuple[str, str]], deadline: float, budget: float
) -> dict[str, FetchResult]:
    pool = ThreadPoolExecutor(
        max_workers=len(jobs), thread_name_prefix="audit-fetch"
    )
    try:
        futures = {
            name: pool.submit(_fetch, url, ua, _remaining(deadline))
            for name, (url, ua) in jobs.items()
        }
        return _collect(futures, jobs, deadline, budget)
    finally:
        # Never wait for stragglers: their _fetch budget ends at the
        # same deadline, so they self-terminate; cancel_futures drops
        # any that never started, and _FETCH_SLOTS bounds the rest.
        pool.shutdown(wait=False, cancel_futures=True)


def run_audit(domain: str, budget: float = AUDIT_BUDGET) -> AuditResult:
    """Audit ``domain`` and return the structured result described above.

    Raises ValueError only for malformed input; an unreachable site yields
    ``total_score=None`` with an ``error`` message instead.

    ``budget`` is the global wall-clock budget in seconds. Phase A
    (homepage + six text/status fetches, concurrently) gets the first
    60%; the three bot fetches get the remainder, so a slow homepage
    cannot starve them. An http fallback must finish by 80%, leaving
    the final 20% to refetch on the http base. Fetches outstanding at
    their phase deadline degrade to ``status=None`` instead of
    extending the audit. The bound is soft only where a single socket
    operation (or a patched ``_fetch`` ignoring ``timeout``) overruns.
    """
    if budget <= 0:
        raise ValueError("budget 必须为正数")
    host = _normalize_domain(domain)
    fetched_at = datetime.now(timezone.utc).isoformat()
    started = time.monotonic()
    deadline = started + budget
    phase_a_deadline = started + budget * _PHASE_A_FRACTION

    base = f"https://{host}"
    text_jobs = _text_jobs(base)
    pool = ThreadPoolExecutor(
        max_workers=len(text_jobs) + 1, thread_name_prefix="audit-fetch"
    )
    try:
        # Speculative https base: text/status URLs only depend on
        # ``base``, so they run with the homepage instead of after it.
        home_future = pool.submit(
            _fetch, f"{base}/", BROWSER_UA, _remaining(phase_a_deadline)
        )
        text_futures = {
            name: pool.submit(
                _fetch, url, ua, _remaining(phase_a_deadline)
            )
            for name, (url, ua) in text_jobs.items()
        }
        home_timed_out = False
        try:
            home = home_future.result(timeout=_remaining(phase_a_deadline))
        except _FutureTimeoutError:
            home = _deadline_response(f"{base}/", budget)
            home_timed_out = True
        if home["status"] is None:
            fallback = None
            fallback_deadline = started + budget * _FALLBACK_FRACTION
            if (
                not home_timed_out
                and _remaining(fallback_deadline) > _MIN_ATTEMPT_TIMEOUT
            ):
                # Caller thread; any https text stragglers are bounded
                # by the phase-A deadline and _FETCH_SLOTS.
                fallback = _fetch(
                    f"http://{host}/",
                    BROWSER_UA,
                    _remaining(fallback_deadline),
                )
            if fallback is None or fallback["status"] is None:
                reason = home["error"] or (fallback or {}).get("error") or ""
                reason_zh, reason_en = _describe_error(reason)
                return {
                    "domain": host,
                    "total_score": None,
                    "error": f"无法访问该站点（{reason_zh}）",
                    "error_en": f"The site could not be reached ({reason_en})",
                    "categories": {},
                    "top_issues": [],
                    "fetched_at": fetched_at,
                }
            home, base = fallback, f"http://{host}"
            # https text results are for the wrong scheme; refetch all
            # nine on the http base inside the remaining budget. This
            # path is rare and previously cost up to ~58.5s serially.
            fetched: dict[str, FetchResult] = _run_jobs(
                {**_text_jobs(base), **_bot_jobs(base)}, deadline, budget
            )
        else:
            fetched = _collect(
                text_futures, text_jobs, phase_a_deadline, budget
            )
            # Bots only after the homepage is confirmed reachable:
            # avoids a 4x homepage burst against a WAF. Peak same-host
            # concurrency is 7, then 3 (previously 9 at once).
            fetched.update(_run_jobs(_bot_jobs(base), deadline, budget))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    home_text = _text(home)
    ctx: AuditContext = {
        "home": home,
        "home_text": home_text,
        "robots": fetched["robots"],
        "robots_groups": _parse_robots(_text(fetched["robots"])),
        "llms": fetched["llms"],
        "sitemap": fetched["sitemap"],
        "ai": fetched["ai"],
        "contact": fetched["contact"],
        "privacy": fetched["privacy"],
        "bot_gptbot": fetched["bot_gptbot"],
        "bot_claudebot": fetched["bot_claudebot"],
        "bot_oai": fetched["bot_oai"],
        "jsonld_types": _jsonld_types(home_text),
        "hrefs": _hrefs(home_text),
    }

    builders: dict[CategoryKey, Callable[[AuditContext], list[Check]]] = {
        "robots_access": _robots_checks,
        "machine_readable": _machine_checks,
        "entity_structure": _structure_checks,
        "performance_basics": _performance_checks,
        "trust_contact": _trust_checks,
    }
    categories: dict[CategoryKey, CategoryResult] = {}
    weighted_points = 0.0
    weight_total = 0.0
    issue_pool: list[tuple[int, float, TopIssue]] = []
    for key, builder in builders.items():
        checks = builder(ctx)
        score = _score_checks(checks)
        label_zh, label_en = CATEGORY_LABELS[key]
        categories[key] = {
            "label_zh": label_zh,
            "label_en": label_en,
            "score": score,
            "checks": checks,
        }
        if any(c["status"] != "info" for c in checks):
            weighted_points += score * CATEGORY_WEIGHTS[key]
            weight_total += CATEGORY_WEIGHTS[key]
        for check in checks:
            if check["status"] in ("fail", "warn"):
                severity = 0 if check["status"] == "fail" else 1
                issue_pool.append((
                    severity,
                    -CATEGORY_WEIGHTS[key],
                    TopIssue(
                        id=check["id"],
                        label_zh=check["label_zh"],
                        label_en=check["label_en"],
                        status=check["status"],
                        detail=check["detail"],
                        detail_en=check["detail_en"],
                        category=key,
                    ),
                ))
    issue_pool.sort(key=lambda item: (item[0], item[1]))
    total_score = round(weighted_points / weight_total) if weight_total else 0
    return {
        "domain": host,
        "total_score": total_score,
        "error": None,
        "error_en": None,
        "categories": categories,
        "top_issues": [item[2] for item in issue_pool[:5]],
        "fetched_at": fetched_at,
    }



# --- CLI ---------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: ``python -m audit_engine example.com``."""
    import argparse
    import sys

    from .export import render_audit

    parser = argparse.ArgumentParser(
        description="Run the Negency AI visibility audit (v1 engine) for a domain."
    )
    parser.add_argument("domain", help="Domain to audit, e.g. example.com")
    parser.add_argument("--format", default="json",
                        choices=("json", "csv", "md", "markdown"),
                        help="Output format (default: json)")
    parser.add_argument("--lang", default="zh", choices=("zh", "en"),
                        help="Markdown language (default: zh)")
    parser.add_argument("--output", default=None,
                        help="Write to this file instead of stdout")
    args = parser.parse_args(argv)
    try:
        result = run_audit(args.domain)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    rendered = render_audit(result, format=args.format, lang=args.lang)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(rendered)
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
