"""Offline tests for audit_engine.audit (ported from NegencyPro core/tests_audit.py).

The network layer (audit_engine.audit._fetch) is replaced by a configurable
fake site, so these tests never touch the network.
"""

from __future__ import annotations

import gzip
import http.client
import socket
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock
from urllib.parse import urlparse

from audit_engine import audit


GOOD_HOME_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<title>Example Robotics | Smart Factory Automation</title>
<meta name="description" content="Example Robotics builds smart factory
automation systems for manufacturers worldwide, from robotic arms to
AI-driven quality inspection lines.">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="canonical" href="https://example.com/">
<link rel="alternate" hreflang="en" href="https://example.com/en/">
<link rel="alternate" hreflang="zh" href="https://example.com/zh/">
<script type="application/ld+json">
{"@context": "https://schema.org", "@graph": [
  {"@type": "Organization", "name": "Example Robotics"},
  {"@type": "WebSite", "url": "https://example.com/"},
  {"@type": "FAQPage", "mainEntity": []}
]}
</script>
</head>
<body>
<h1>Smart factory automation</h1>
<h2>What can Example automate for you?</h2>
<p>Robotic arms, vision inspection and line integration.</p>
<a href="/contact">Contact us</a>
<a href="/privacy">Privacy policy</a>
<a href="mailto:hello@example.com">hello@example.com</a>
<a href="https://www.linkedin.com/company/example">LinkedIn</a>
<a href="https://x.com/example">X</a>
</body>
</html>
"""

GOOD_ROBOTS = "User-agent: *\nAllow: /\n\nSitemap: https://example.com/sitemap.xml\n"

BLOCKING_ROBOTS = (
    "User-agent: *\nAllow: /\n\n"
    "User-agent: GPTBot\nDisallow: /\n"
)


def _resp(url, status=200, body=b"", headers=None, elapsed=0.2, error=None):
    if isinstance(body, str):
        body = body.encode("utf-8")
    return {
        "url": url,
        "final_url": url,
        "status": status,
        "headers": {key.lower(): value for key, value in (headers or {}).items()},
        "body": body,
        "elapsed": elapsed,
        "attempt_elapsed": elapsed,
        "error": error,
    }


class FakeSite:
    """A stand-in origin server driven by audit_engine.audit._fetch's contract."""

    def __init__(
        self,
        *,
        robots=GOOD_ROBOTS,
        llms="# Example\n" + "- Verified company fact line.\n" * 80,
        sitemap_urls=12,
        ai_txt=True,
        home_html=GOOD_HOME_HTML,
        bot_statuses=None,
    ):
        self.robots = robots
        self.llms = llms
        self.sitemap_urls = sitemap_urls
        self.ai_txt = ai_txt
        self.home_html = home_html
        self.bot_statuses = bot_statuses or {}

    def fetch(self, url, ua, timeout=6):
        path = urlparse(url).path or "/"
        if path == "/":
            for token, status in self.bot_statuses.items():
                if token in ua:
                    return _resp(url, status=status, body="blocked")
            return _resp(
                url,
                body=self.home_html,
                headers={
                    "Content-Type": "text/html; charset=utf-8",
                    "Content-Encoding": "gzip",
                },
            )
        if path == "/robots.txt":
            return _resp(url, body=self.robots, headers={"Content-Type": "text/plain"})
        if path == "/llms.txt":
            if self.llms is None:
                return _resp(url, status=404, body="not found")
            return _resp(url, body=self.llms, headers={"Content-Type": "text/plain"})
        if path == "/sitemap.xml":
            locs = "".join(
                f"<url><loc>https://example.com/p{i}/</loc></url>"
                for i in range(self.sitemap_urls)
            )
            return _resp(url, body=f"<urlset>{locs}</urlset>")
        if path == "/ai.txt":
            if not self.ai_txt:
                return _resp(url, status=404, body="not found")
            return _resp(url, body="# ai\n", headers={"Content-Type": "text/plain"})
        if path in ("/contact", "/privacy"):
            return _resp(url, body="<html><body>ok</body></html>")
        return _resp(url, status=404, body="not found")


def _checks_by_id(result, category):
    return {check["id"]: check for check in result["categories"][category]["checks"]}


class RunAuditTests(unittest.TestCase):
    def run_with(self, site, domain="example.com"):
        with mock.patch("audit_engine.audit._fetch", site.fetch):
            return audit.run_audit(domain)

    def test_all_green_site_scores_high(self):
        result = self.run_with(FakeSite())
        self.assertIsNotNone(result["total_score"])
        self.assertGreaterEqual(result["total_score"], 85)
        self.assertEqual(
            set(result["categories"]),
            {
                "robots_access",
                "machine_readable",
                "entity_structure",
                "performance_basics",
                "trust_contact",
            },
        )
        total_checks = sum(
            len(category["checks"]) for category in result["categories"].values()
        )
        self.assertEqual(total_checks, 30)

    def test_https_url_input_accepted(self):
        result = self.run_with(FakeSite(), domain="https://example.com")
        self.assertEqual(result["domain"], "example.com")
        self.assertGreaterEqual(result["total_score"], 85)

    def test_gptbot_blocked_penalizes_robots_category(self):
        site = FakeSite(robots=BLOCKING_ROBOTS, bot_statuses={"GPTBot": 403})
        result = self.run_with(site)
        robots = result["categories"]["robots_access"]
        self.assertLessEqual(robots["score"], 80)
        checks = _checks_by_id(result, "robots_access")
        self.assertEqual(checks["robots_allows_gptbot"]["status"], "fail")
        self.assertEqual(checks["fetch_gptbot"]["status"], "fail")
        self.assertEqual(checks["robots_allows_claudebot"]["status"], "pass")
        top_ids = [issue["id"] for issue in result["top_issues"]]
        self.assertIn("robots_allows_gptbot", top_ids)

    def test_missing_llms_is_flagged(self):
        result = self.run_with(FakeSite(llms=None))
        checks = _checks_by_id(result, "machine_readable")
        self.assertNotEqual(checks["llms_exists"]["status"], "pass")
        self.assertEqual(checks["llms_substantial"]["status"], "info")
        top_ids = [issue["id"] for issue in result["top_issues"]]
        self.assertIn("llms_exists", top_ids)

    def test_unreachable_site_returns_error_not_exception(self):
        def dead_fetch(url, ua, timeout=6):
            return _resp(url, status=None, error="Name or service not known")

        with mock.patch("audit_engine.audit._fetch", dead_fetch):
            result = audit.run_audit("example.com")
        self.assertIsNone(result["total_score"])
        self.assertTrue(result["error"])
        self.assertEqual(result["categories"], {})

    def test_unreachable_error_text_is_customer_clean(self):
        def dead_fetch(url, ua, timeout=6):
            return _resp(url, status=None, error="[Errno -2] Name or service not known")

        with mock.patch("audit_engine.audit._fetch", dead_fetch):
            result = audit.run_audit("example.com")
        self.assertNotIn("Errno", result["error"])
        self.assertNotIn("Errno", result["error_en"])
        self.assertIn("域名解析失败", result["error"])
        self.assertIn("could not be resolved", result["error_en"])

    def test_invalid_domains_raise_value_error(self):
        for bad in ("", "not a domain", "http://", "nodot", "exa mple.com", "ftp://example.com"):
            with self.subTest(domain=bad):
                with self.assertRaises(ValueError):
                    audit.run_audit(bad)


class _FakeHTTPResponse:
    """Minimal stand-in for the object the opener's open() returns."""

    def __init__(self, status=200, body=b"", headers=None, read_exc=None):
        self.status = status
        self._body = body
        self._pos = 0
        self._headers = headers or {}
        self._read_exc = read_exc

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def geturl(self):
        return "https://example.com/"

    @property
    def headers(self):
        return self._headers

    def read(self, n=-1):
        if self._read_exc is not None:
            raise self._read_exc
        # Respect n and EOF like a real HTTPResponse: _read_limited
        # now reads in chunks until b"".
        if n is None or n < 0:
            chunk = self._body[self._pos :]
            self._pos = len(self._body)
            return chunk
        chunk = self._body[self._pos : self._pos + n]
        self._pos += len(chunk)
        return chunk


class DeadlineConcurrencyTests(unittest.TestCase):
    """Global budget, phase concurrency, and the fetch-slot bound.

    Fakes keep the old ``fetch(url, ua, timeout=6)`` signature on
    purpose: the patch must not break the patchable-_fetch contract.
    """

    def test_homepage_and_text_jobs_run_concurrently(self):
        barrier = threading.Barrier(2)
        site = FakeSite()

        def fetch(url, ua, timeout=6):
            path = urlparse(url).path or "/"
            is_bot = any(
                token in ua
                for token in ("GPTBot", "ClaudeBot", "OAI-SearchBot")
            )
            if path in ("/", "/robots.txt") and not is_bot:
                # Raises BrokenBarrierError if these run serially.
                barrier.wait(timeout=5)
            return site.fetch(url, ua, timeout)

        with mock.patch("audit_engine.audit._fetch", fetch):
            result = audit.run_audit("example.com")
        self.assertIsNotNone(result["total_score"])

    def test_slow_job_degrades_at_deadline_instead_of_blocking(self):
        release = threading.Event()
        site = FakeSite()

        def fetch(url, ua, timeout=6):
            if urlparse(url).path == "/robots.txt":
                release.wait(5)  # ignores its timeout budget
            return site.fetch(url, ua, timeout)

        started = time.monotonic()
        try:
            with mock.patch("audit_engine.audit._fetch", fetch):
                result = audit.run_audit("example.com", budget=0.6)
        finally:
            release.set()
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertIsNotNone(result["total_score"])

    def test_bot_fetches_wait_for_homepage(self):
        events = []
        site = FakeSite()

        def fetch(url, ua, timeout=6):
            is_bot = any(
                token in ua
                for token in ("GPTBot", "ClaudeBot", "OAI-SearchBot")
            )
            if is_bot:
                events.append(("bot", time.monotonic()))
            resp = site.fetch(url, ua, timeout)
            if (urlparse(url).path or "/") == "/" and not is_bot:
                time.sleep(0.2)
                events.append(("home_done", time.monotonic()))
            return resp

        with mock.patch("audit_engine.audit._fetch", fetch):
            result = audit.run_audit("example.com")
        self.assertIsNotNone(result["total_score"])
        home_done = next(t for kind, t in events if kind == "home_done")
        bot_starts = [t for kind, t in events if kind == "bot"]
        self.assertEqual(len(bot_starts), 3)
        self.assertTrue(all(t >= home_done for t in bot_starts))

    def test_fetch_timeout_is_total_budget_including_retries(self):
        calls = []

        def slow_timeout(request, timeout=6):
            calls.append(timeout)
            time.sleep(0.15)
            raise TimeoutError("timed out")

        with mock.patch.object(audit, "_assert_public_host", return_value=None), \
                mock.patch.object(audit._OPENER, "open", side_effect=slow_timeout):
            result = audit._fetch(
                "https://example.com/", audit.BROWSER_UA, timeout=0.2
            )
        self.assertIsNone(result["status"])
        # One attempt eats the budget; no retry is started after it.
        self.assertEqual(len(calls), 1)
        self.assertLessEqual(calls[0], 0.2)

    def test_fetch_slot_exhaustion_degrades_within_budget(self):
        slots = threading.BoundedSemaphore(1)
        slots.acquire()
        try:
            with mock.patch.object(audit, "_assert_public_host", return_value=None), \
                    mock.patch.object(audit, "_FETCH_SLOTS", slots), \
                    mock.patch.object(audit._OPENER, "open") as opener_open:
                result = audit._fetch(
                    "https://example.com/", audit.BROWSER_UA, timeout=0.2
                )
        finally:
            slots.release()
        self.assertIsNone(result["status"])
        self.assertIn("slot", result["error"])
        opener_open.assert_not_called()


class FetchRobustnessTests(unittest.TestCase):
    """_fetch under an egress proxy that cuts responses short (A02c).

    Observed failure: the homepage gzip stream cut at 8029 bytes, and
    flaky "Remote end closed connection without response" resets. The
    old code lost the whole fetch in both cases — truncated gzip raised
    an uncaught EOFError out of run_audit, and IncompleteRead.partial
    was discarded.
    """

    def setUp(self):
        # _fetch now SSRF-validates via DNS before opening; stub that out
        # so these tests stay offline (guard behaviour is tested below).
        patcher = mock.patch.object(
            audit, "_assert_public_host", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _gzip_home(self):
        return gzip.compress(GOOD_HOME_HTML.encode("utf-8"))

    def _gzip_headers(self):
        return {
            "Content-Type": "text/html; charset=utf-8",
            "Content-Encoding": "gzip",
        }

    def test_truncated_gzip_decodes_prefix_not_exception(self):
        raw = self._gzip_home()
        cut = raw[: len(raw) // 2]
        with self.assertRaises(EOFError):
            gzip.decompress(cut)
        decoded = audit._decode_body(cut, "gzip")
        self.assertTrue(decoded.startswith(b"<!DOCTYPE html>"))
        self.assertIn(b"<title>", decoded)

    def test_truncated_gzip_too_short_for_any_output_returns_empty(self):
        raw = self._gzip_home()
        decoded = audit._decode_body(raw[:10], "gzip")
        self.assertEqual(decoded, b"")

    def test_decode_body_caps_expansion(self):
        raw = gzip.compress(b"a" * 3_000_000)
        decoded = audit._decode_body(raw, "gzip")
        self.assertEqual(len(decoded), audit._MAX_DECODED_BYTES)

    def test_fetch_retries_remote_disconnect_then_succeeds(self):
        ok = _FakeHTTPResponse(
            status=200, body=b"hello", headers={"Content-Type": "text/plain"})
        calls = {"n": 0}

        def flaky(request, timeout=6):
            calls["n"] += 1
            if calls["n"] < 3:
                raise http.client.RemoteDisconnected(
                    "Remote end closed connection without response")
            return ok

        with mock.patch.object(audit._OPENER, "open", side_effect=flaky):
            result = audit._fetch("https://example.com/", audit.BROWSER_UA)
        self.assertEqual(result["status"], 200)
        self.assertEqual(result["body"], b"hello")
        self.assertIsNone(result["error"])
        self.assertGreaterEqual(result["attempt_elapsed"], 0)
        self.assertEqual(calls["n"], 3)

    def test_fetch_salvages_partial_after_repeated_truncation(self):
        gz = self._gzip_home()
        cut = gz[: len(gz) // 2]
        exc = http.client.IncompleteRead(partial=cut, expected=len(gz))
        resp = _FakeHTTPResponse(
            status=200, headers=self._gzip_headers(), read_exc=exc)
        with mock.patch.object(audit._OPENER, "open", return_value=resp):
            result = audit._fetch("https://example.com/", audit.BROWSER_UA)
        self.assertEqual(result["status"], 200)
        self.assertIsNone(result["error"])
        self.assertTrue(result["body"].startswith(b"<!DOCTYPE html>"))
        self.assertIn(b"<title>", result["body"])

    def test_fetch_empty_partial_after_retries_reports_error(self):
        exc = http.client.IncompleteRead(partial=b"", expected=20458)
        resp = _FakeHTTPResponse(
            status=200, headers=self._gzip_headers(), read_exc=exc)
        calls = {"n": 0}

        def counting(request, timeout=6):
            calls["n"] += 1
            return resp

        with mock.patch.object(audit._OPENER, "open", side_effect=counting):
            result = audit._fetch("https://example.com/", audit.BROWSER_UA)
        self.assertIsNone(result["status"])
        self.assertEqual(result["body"], b"")
        self.assertTrue(result["error"])
        self.assertEqual(calls["n"], 3)

    def test_fetch_does_not_retry_http_error(self):
        calls = {"n": 0}

        def erroring(request, timeout=6):
            calls["n"] += 1
            raise urllib.error.HTTPError(
                request.full_url, 404, "Not Found", {}, None)

        with mock.patch.object(audit._OPENER, "open", side_effect=erroring):
            result = audit._fetch("https://example.com/", audit.BROWSER_UA)
        self.assertEqual(result["status"], 404)
        self.assertEqual(calls["n"], 1)

    def test_run_audit_survives_truncated_homepage(self):
        gz = self._gzip_home()
        cut = gz[: len(gz) // 2]
        partial_exc = http.client.IncompleteRead(partial=cut, expected=len(gz))

        def fake_urlopen(request, timeout=6):
            path = urlparse(request.full_url).path or "/"
            if path == "/":
                return _FakeHTTPResponse(
                    status=200, headers=self._gzip_headers(),
                    read_exc=partial_exc)
            return _FakeHTTPResponse(status=200, body=b"", headers={})

        with mock.patch.object(audit._OPENER, "open", side_effect=fake_urlopen):
            result = audit.run_audit("example.com")
        self.assertIsNotNone(result["total_score"])
        checks = _checks_by_id(result, "entity_structure")
        self.assertEqual(checks["title_tag"]["status"], "pass")


def _addrinfo(*ips):
    infos = []
    for ip in ips:
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        sockaddr = (ip, 443, 0, 0) if family == socket.AF_INET6 else (ip, 443)
        infos.append((family, socket.SOCK_STREAM, 6, "", sockaddr))
    return infos


class SsrfGuardTests(unittest.TestCase):
    """DNS-to-private-address fetches are refused before any connection."""

    def _fetch_with_dns(self, ips):
        opener = mock.Mock(side_effect=AssertionError("must not connect"))
        with mock.patch("socket.getaddrinfo", return_value=_addrinfo(*ips)), \
                mock.patch.object(audit._OPENER, "open", opener):
            return audit._fetch("https://example.com/", audit.BROWSER_UA)

    def test_private_and_metadata_addresses_blocked(self):
        for ip in ("127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1",
                   "169.254.169.254", "100.64.0.1", "0.0.0.0",
                   "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1"):
            with self.subTest(ip=ip):
                result = self._fetch_with_dns([ip])
                self.assertIsNone(result["status"])
                self.assertIn("非公网", result["error"])

    def test_mixed_public_and_private_records_blocked(self):
        result = self._fetch_with_dns(["93.184.216.34", "127.0.0.1"])
        self.assertIsNone(result["status"])
        self.assertIn("非公网", result["error"])

    def test_public_address_passes_guard(self):
        with mock.patch("socket.getaddrinfo",
                        return_value=_addrinfo("93.184.216.34")):
            audit._assert_public_host("example.com", 443)  # no raise

    def test_redirect_to_private_host_blocked(self):
        handler = audit._SafeRedirectHandler()
        with mock.patch("socket.getaddrinfo",
                        return_value=_addrinfo("169.254.169.254")):
            with self.assertRaises(audit._BlockedHostError):
                handler.redirect_request(
                    None, None, 302, "Found", {},
                    "http://metadata.example/latest/meta-data/")

    def test_redirect_to_ip_literal_and_odd_port_blocked(self):
        handler = audit._SafeRedirectHandler()
        for url in ("http://169.254.169.254/", "https://example.com:8443/",
                    "ftp://example.com/", "https://user@example.com/"):
            with self.subTest(url=url):
                with self.assertRaises(audit._BlockedHostError):
                    handler.redirect_request(None, None, 302, "Found", {}, url)


class SafeRedirectTests(unittest.TestCase):
    """S2: every redirect hop is re-validated before it is followed."""

    def _redirect(self, from_url, to_url, dns):
        def fake_getaddrinfo(host, port, *args, **kwargs):
            return [(2, 1, 6, "", (ip, port)) for ip in dns[host]]

        handler = audit._SafeRedirectHandler()
        req = urllib.request.Request(from_url)
        with mock.patch(
            "audit_engine.audit.socket.getaddrinfo", side_effect=fake_getaddrinfo
        ):
            return handler.redirect_request(req, None, 302, "Found", {}, to_url)

    def test_public_cross_host_redirect_allowed(self):
        new = self._redirect(
            "https://example.com/",
            "https://www.example.com/",
            {"www.example.com": ["93.184.216.34"]},
        )
        self.assertEqual(new.full_url, "https://www.example.com/")

    def test_redirect_to_metadata_and_private_blocked(self):
        for target, dns in (
            ("http://169.254.169.254/latest/meta-data/",
             {"169.254.169.254": ["169.254.169.254"]}),
            ("https://evil.example/", {"evil.example": ["127.0.0.1"]}),
            # one private address among public ones still rejects
            ("https://evil.example/",
             {"evil.example": ["93.184.216.34", "10.0.0.5"]}),
            # IPv4-mapped IPv6 must not smuggle a loopback past the check
            ("https://evil.example/", {"evil.example": ["::ffff:127.0.0.1"]}),
        ):
            with self.subTest(target=target, dns=dns):
                with self.assertRaises(
                    (urllib.error.URLError, audit._BlockedHostError)
                ):
                    self._redirect("https://example.com/", target, dns)

    def test_downgrade_scheme_port_userinfo_blocked(self):
        for target in (
            "http://example.com/",                    # https -> http downgrade
            "ftp://example.com/",                     # stdlib allows ftp; we do not
            "https://example.com:8443/",              # non-standard port
            "https://example.com:99999/",             # malformed port
            "https://trusted.example@evil.example/",  # userinfo
        ):
            with self.subTest(target=target):
                with self.assertRaises(
                    (urllib.error.URLError, audit._BlockedHostError)
                ):
                    self._redirect(
                        "https://example.com/", target,
                        {"example.com": ["93.184.216.34"]},
                    )

    def test_blocked_redirect_is_not_retried_by_fetch(self):
        blocked = urllib.error.URLError("redirect blocked (test)")
        with mock.patch.object(audit, "_assert_public_host", return_value=None), \
                mock.patch.object(
                    audit._OPENER, "open", side_effect=blocked
                ) as opener_open:
            result = audit._fetch("https://example.com/", audit.BROWSER_UA)
        self.assertIsNone(result["status"])
        self.assertIn("redirect blocked", result["error"])
        self.assertEqual(opener_open.call_count, 1)

    def test_opener_ignores_environment_proxy(self):
        proxies = [
            h.proxies
            for h in audit._OPENER.handlers
            if isinstance(h, urllib.request.ProxyHandler)
        ]
        # build_opener may drop an empty ProxyHandler entirely; either
        # way no handler may carry a proxy from the environment.
        self.assertTrue(all(not proxy for proxy in proxies))


class BoundaryAndExceptionTests(unittest.TestCase):
    """Boundary/exception paths not covered by RunAuditTests/FetchRobustnessTests."""

    def test_normalize_domain_userinfo_port_trailing_dot_and_rejections(self):
        # Accepted: scheme + userinfo + upper-case host + trailing dot
        # + numeric port + path/query/fragment all reduce to the bare host.
        self.assertEqual(
            audit._normalize_domain(
                "  HTTPS://User:Pass@EXAMPLE.com.:8443/path?q=1#frag  "
            ),
            "example.com",
        )
        self.assertEqual(audit._normalize_domain("example.com:443"), "example.com")
        for bad in (
            None,                          # non-string input
            123,                           # non-string input
            b"example.com",                # bytes are not str
            "example.com:abc",             # non-numeric port
            "example.com:",                # empty port
            "//example.com",               # scheme-relative URL
            "-example.com",                # label starts with hyphen
            "example-.com",                # label ends with hyphen
            "exam_ple.com",                # underscore not allowed
            "example..com",                # empty label
            "example.c",                   # TLD shorter than 2 chars
            "127.0.0.1",                   # IP literal is not a public domain
            "a" * 64 + ".com",             # label longer than 63 chars
            "a." * 127 + "com",            # total length 257 > 253 chars
        ):
            with self.subTest(domain=bad):
                with self.assertRaises(ValueError):
                    audit._normalize_domain(bad)

    def test_robots_longest_match_specific_group_and_tie_break(self):
        groups = audit._parse_robots(
            "Disallow: /orphan\n"          # before any User-agent: ignored
            "User-agent: *\n"
            "Disallow: /private\n"
            "Allow: /private/public\n"
            "Disallow: /tie\n"
            "Allow: /tie\n"                # equal length: Allow wins
            "Allow: /tie2\n"
            "Disallow: /tie2\n"            # ...regardless of rule order
            "Disallow:\n"                  # empty Disallow disallows nothing
            "Crawl-delay: 10\n"            # unknown keys are ignored
            "\n"
            "User-agent: GPTBot\n"
            "Allow: /private\n"
        )
        # A bot-specific group replaces the "*" group entirely.
        self.assertTrue(audit._robots_allows(groups, "GPTBot", "/private/secret"))
        self.assertTrue(audit._robots_allows(groups, "gptbot", "/private/secret"))
        # Other bots fall back to "*": longest matching rule decides.
        self.assertFalse(audit._robots_allows(groups, "ClaudeBot", "/private/secret"))
        self.assertTrue(audit._robots_allows(groups, "ClaudeBot", "/private/public/page"))
        self.assertTrue(audit._robots_allows(groups, "ClaudeBot", "/tie"))
        self.assertTrue(audit._robots_allows(groups, "ClaudeBot", "/tie2"))
        self.assertTrue(audit._robots_allows(groups, "ClaudeBot", "/orphan"))
        self.assertTrue(audit._robots_allows(groups, "ClaudeBot", "/"))

    def test_decode_body_deflate_variants_and_corrupt_payloads(self):
        import zlib

        payload = b"<html><body>hello</body></html>" * 20
        # zlib-wrapped deflate.
        self.assertEqual(
            audit._decode_body(zlib.compress(payload), "deflate"), payload
        )
        # Raw deflate (no zlib wrapper) via the -MAX_WBITS fallback.
        compressor = zlib.compressobj(wbits=-zlib.MAX_WBITS)
        raw_deflate = compressor.compress(payload) + compressor.flush()
        self.assertEqual(audit._decode_body(raw_deflate, "deflate"), payload)
        # Encoding match is case-insensitive.
        self.assertEqual(
            audit._decode_body(gzip.compress(payload), "GZIP"), payload
        )
        # Corrupt gzip must not raise: the undecodable bytes come back as-is.
        corrupt = b"not-a-gzip-stream"
        self.assertEqual(audit._decode_body(corrupt, "gzip"), corrupt)
        # Corrupt deflate (reserved block type) likewise returns raw bytes.
        corrupt_deflate = b"\xff" * 20
        self.assertEqual(
            audit._decode_body(corrupt_deflate, "deflate"), corrupt_deflate
        )
        # Unknown/absent encoding (e.g. Brotli, which stdlib cannot decode,
        # or a missing header) passes the body through untouched.
        self.assertEqual(audit._decode_body(payload, "br"), payload)
        self.assertEqual(audit._decode_body(payload, ""), payload)
        self.assertEqual(audit._decode_body(payload, None), payload)

    def test_fetch_non_retryable_vs_retryable_url_errors(self):
        # DNS-style URLError is final: exactly one attempt, clean failure dict.
        calls = {"n": 0}

        def dns_failure(request, timeout=6):
            calls["n"] += 1
            raise urllib.error.URLError("Name or service not known")

        with mock.patch.object(audit, "_FETCH_RETRY_DELAY", 0), mock.patch.object(
            audit, "_assert_public_host", return_value=None
        ), mock.patch.object(audit._OPENER, "open", side_effect=dns_failure):
            result = audit._fetch("https://example.com/", audit.BROWSER_UA)
        self.assertEqual(calls["n"], 1)
        self.assertIsNone(result["status"])
        self.assertEqual(result["body"], b"")
        self.assertIn("Name or service not known", result["error"])

        # URLError wrapping a connection reset IS retryable; when every
        # attempt resets, _fetch gives up after _FETCH_ATTEMPTS tries and
        # still returns a failure dict instead of raising.
        calls = {"n": 0}

        def always_reset(request, timeout=6):
            calls["n"] += 1
            raise urllib.error.URLError(ConnectionResetError("reset by peer"))

        with mock.patch.object(audit, "_FETCH_RETRY_DELAY", 0), mock.patch.object(
            audit, "_assert_public_host", return_value=None
        ), mock.patch.object(audit._OPENER, "open", side_effect=always_reset):
            result = audit._fetch("https://example.com/", audit.BROWSER_UA)
        self.assertEqual(calls["n"], 3)  # audit._FETCH_ATTEMPTS
        self.assertIsNone(result["status"])
        self.assertEqual(result["body"], b"")
        self.assertIn("reset by peer", result["error"])

    def test_run_audit_https_failure_falls_back_to_http(self):
        site = FakeSite()
        seen = []

        def fetch(url, ua, timeout=6):
            seen.append(url)
            if url == "https://example.com/":
                return _resp(url, status=None, error="timed out")
            return site.fetch(url, ua, timeout)

        with mock.patch("audit_engine.audit._fetch", fetch):
            result = audit.run_audit("example.com")

        # The audit completes over plain HTTP instead of erroring out...
        self.assertEqual(result["domain"], "example.com")
        self.assertIsNotNone(result["total_score"])
        self.assertIsNone(result["error"])
        self.assertIsNone(result["error_en"])
        # ...the HTTPS homepage was probed first (concurrently with the
        # speculative https text jobs), then everything refetched on the
        # HTTP base. Order is thread-pool dependent, so membership is
        # checked instead of positions.
        self.assertIn("https://example.com/", seen)
        self.assertIn("http://example.com/", seen)
        self.assertIn("http://example.com/robots.txt", seen)
        # Serving over HTTP is scored, not hidden: https_enabled fails
        # while the homepage itself counts as reachable.
        checks = _checks_by_id(result, "performance_basics")
        self.assertEqual(checks["https_enabled"]["status"], "fail")
        self.assertEqual(checks["homepage_status"]["status"], "pass")
        self.assertIn(
            "https_enabled", [issue["id"] for issue in result["top_issues"]]
        )
