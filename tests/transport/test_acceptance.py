"""Acceptance tests against controlled local endpoints.

These exercise the network policy with real sockets: route selection,
proxy-side DNS, environment proxy bypasses, fail-closed behaviour when the
proxy fails, redirect checks, credential scoping, deadlines and size limits.
See docs/research.md#shared-transport-verification.
"""

import functools
import gc
import os
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import types
import unittest
import warnings
from contextlib import contextmanager
from unittest import mock
from urllib.parse import quote

from curl_cffi.curl import CurlError

from sciencebot.transport import (
    API,
    CHROME,
    Credential,
    CredentialStore,
    DeadlineExceeded,
    PolicyViolation,
    RateLimiter,
    RedirectLimitExceeded,
    ResponseTooLarge,
    Route,
    RouteUnavailable,
    Transport,
    TransportError,
    TransportPolicy,
    TransportProfile,
    UpstreamError,
    origin_of,
)

from .servers import (
    H2Server,
    HttpProxy,
    OriginServer,
    ScriptedServer,
    Socks5Proxy,
    loopback_tls_context,
    unused_port,
)

HTTP = frozenset({"http", "https"})
ENV_PROXY_VARS = ("http_proxy", "https_proxy", "all_proxy", "no_proxy")


@contextmanager
def proxy_environment(**values):
    """Set proxy environment variables (both cases) for the duration."""
    saved = {k: os.environ.get(k) for v in ENV_PROXY_VARS for k in (v, v.upper())}
    try:
        for name, value in values.items():
            os.environ[name] = value
            os.environ[name.upper()] = value
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def self_signed_server(test):
    """An HTTPS origin with a self-signed certificate valid for 127.0.0.1.

    Returns (server, cert_path); the certificate acts as its own test CA.
    Skips if openssl is missing.
    """
    if shutil.which("openssl") is None:
        test.skipTest("openssl not available")
    directory = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, directory)
    cert, key = os.path.join(directory, "cert.pem"), os.path.join(directory, "key.pem")
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
         "-keyout", key, "-out", cert],
        check=True, capture_output=True,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server = OriginServer("tls", tls_context=context)
    test.addCleanup(server.close)
    return server, cert


@contextmanager
def ca_environment(path):
    """Point every CA-bundle environment variable the backend reads at path."""
    names = ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "SSL_CERT_FILE")
    saved = {name: os.environ.get(name) for name in names}
    try:
        for name in names:
            os.environ[name] = path
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def encoded(url):
    return quote(url, safe="")


def fast_limiter():
    return RateLimiter(min_interval=0)


class DirectRouteTests(unittest.TestCase):
    def setUp(self):
        self.a = OriginServer("a")
        self.b = OriginServer("b")
        self.events = []

    def tearDown(self):
        self.a.close()
        self.b.close()

    def transport(self, credentials=None, **policy):
        settings = dict(
            route=Route.direct(),
            allow_direct=True,
            allowed_schemes=HTTP,
            allow_private_destinations=True,
        )
        settings.update(policy)
        t = Transport(
            TransportPolicy(**settings),
            credentials=credentials,
            rate_limiter=fast_limiter(),
            on_event=self.events.append,
        )
        self.addCleanup(t.close)
        return t

    def test_basic_request_and_log_minimization(self):
        response = self.transport().session("src").get(self.a.url("/ok?secret=1"))
        self.assertEqual(response.status, 200)
        self.assertEqual(response.text(), "ok:a")
        for event in self.events:
            flat = repr(event)
            self.assertNotIn("/ok", flat)
            self.assertNotIn("secret", flat)

    def test_environment_proxies_are_ignored(self):
        dead = f"http://127.0.0.1:{unused_port()}"
        with proxy_environment(http_proxy=dead, https_proxy=dead, all_proxy=dead):
            response = self.transport().session("src").get(self.a.url("/ok"))
        self.assertEqual(response.status, 200)

    def test_credentials_do_not_follow_cross_origin_redirect(self):
        store = CredentialStore([Credential(self.a.url("/"), {"Authorization": "Bearer a-only"})])
        target = self.b.url("/ok")
        response = self.transport(credentials=store).session("src").get(
            self.a.url(f"/redirect?to={target}")
        )
        self.assertEqual(response.text(), "ok:b")
        self.assertEqual(self.a.requests[0]["headers"].get("authorization"), "Bearer a-only")
        self.assertNotIn("authorization", self.b.requests[0]["headers"])

    def test_redirect_to_disallowed_scheme_is_blocked_before_sending(self):
        t = self.transport()
        for target in ("ftp://127.0.0.1/x", "file:///etc/passwd"):
            with self.subTest(target=target), self.assertRaises(PolicyViolation):
                t.session("src").get(self.a.url(f"/redirect?to={target}"))
        self.assertTrue(any(e["event"] == "blocked_redirect" for e in self.events))

    def test_private_address_is_refused_when_not_allowed(self):
        t = self.transport(allow_private_destinations=False)
        with self.assertRaises(PolicyViolation):
            t.session("src").get(self.a.url("/ok"))
        self.assertEqual(self.a.requests, [])

    def test_tls_certificate_validation_cannot_be_skipped(self):
        server, _ = self_signed_server(self)
        with self.assertRaises(UpstreamError):
            self.transport().session("src").get(server.url("/ok"))
        self.assertEqual(server.requests, [], "no request may be sent over unverified TLS")

    def test_ca_environment_variables_cannot_replace_trust_store(self):
        server, cert = self_signed_server(self)
        with ca_environment(cert), self.assertRaises(UpstreamError):
            self.transport().session("src").get(server.url("/ok"))
        self.assertEqual(server.requests, [])

    def test_explicit_ca_bundle_is_used(self):
        server, cert = self_signed_server(self)
        response = self.transport(ca_bundle=cert).session("src").get(server.url("/ok"))
        self.assertEqual(response.text(), "ok:tls")

    def test_redirect_limit(self):
        with self.assertRaises(RedirectLimitExceeded):
            self.transport(max_redirects=3).session("src").get(self.a.url("/loop"))
        self.assertEqual(len(self.a.requests), 4)

    def test_303_turns_post_into_get_without_body(self):
        target = self.b.url("/ok")
        self.transport().session("src").post(
            self.a.url(f"/redirect?code=303&to={target}"), content=b"payload"
        )
        self.assertEqual(self.a.requests[0]["method"], "POST")
        self.assertEqual(self.b.requests[0]["method"], "GET")
        self.assertEqual(self.b.requests[0]["body"], b"")

    def test_deadline_covers_whole_redirect_chain(self):
        target = self.b.url("/slow?s=0.8")
        with self.assertRaises(DeadlineExceeded):
            self.transport(deadline=1.0).session("src").get(
                self.a.url(f"/redirect?sleep=0.6&to={target}")
            )

    def test_size_limit_with_and_without_content_length(self):
        t = self.transport(max_response_bytes=1_000_000)
        for path in ("/big?n=2000000", "/bigchunked?n=2000000"):
            with self.subTest(path=path), self.assertRaises(ResponseTooLarge):
                t.session("src").get(self.a.url(path))

    def test_inactivity_timeout_is_not_a_deadline(self):
        with self.assertRaises(UpstreamError) as caught:
            self.transport(read_inactivity_timeout=1, deadline=30).session("src").get(
                self.a.url("/stall?s=4")
            )
        self.assertTrue(caught.exception.sent, "the request was written before the stall")

    def test_credential_headers_from_caller_are_refused(self):
        with self.assertRaises(PolicyViolation):
            self.transport().session("src").get(
                self.a.url("/ok"), headers={"Authorization": "Bearer x"}
            )
        self.assertEqual(self.a.requests, [])

    def test_sessions_are_isolated_by_source_and_profile(self):
        t = self.transport()
        self.assertIsNot(t.session("one"), t.session("two"))
        self.assertIsNot(t.session("one"), t.session("one", CHROME))
        self.assertIs(t.session("one"), t.session("one"))

    def test_chrome_profile_sends_browser_navigation_headers(self):
        self.transport().session("src", CHROME).get(self.a.url("/ok"))
        headers = self.a.requests[0]["headers"]
        self.assertIn("Chrome/", headers.get("user-agent", ""))
        self.assertIn("sec-ch-ua", headers)
        self.assertIn("sec-fetch-mode", headers)

    def test_api_profile_does_not_impersonate(self):
        self.transport().session("src").get(self.a.url("/ok"))
        headers = self.a.requests[0]["headers"]
        self.assertNotIn("sec-ch-ua", headers)
        self.assertNotIn("Chrome/", headers.get("user-agent", ""))

    # --- H1: cross-origin redirects ------------------------------------

    def test_cross_origin_body_replay_is_refused(self):
        target = self.b.url("/ok")
        for code in (307, 308):
            with self.subTest(code=code), self.assertRaises(PolicyViolation):
                self.transport().session("src").post(
                    self.a.url(f"/redirect?code={code}&to={encoded(target)}"),
                    content=b"private-body",
                )
        self.assertEqual(self.b.requests, [], "nothing may reach the new origin")
        self.assertTrue(any(e["event"] == "blocked_redirect" for e in self.events))

    def test_cross_origin_redirect_of_unsafe_method_is_refused(self):
        target = self.b.url("/ok")
        for code in (301, 302, 307):
            with self.subTest(code=code), self.assertRaises(PolicyViolation):
                self.transport().session("src").request(
                    "PUT", self.a.url(f"/redirect?code={code}&to={encoded(target)}")
                )
        self.assertEqual(self.b.requests, [])

    def test_same_origin_307_and_308_preserve_body_and_headers(self):
        for code in (307, 308):
            with self.subTest(code=code):
                self.a.requests.clear()
                target = self.a.url("/ok")
                self.transport().session("src").post(
                    self.a.url(f"/redirect?code={code}&to={encoded(target)}"),
                    content=b"body",
                    headers={"X-Context": "marker"},
                )
                final = self.a.requests[1]
                self.assertEqual((final["method"], final["body"]), ("POST", b"body"))
                self.assertEqual(final["headers"].get("x-context"), "marker")

    def test_caller_headers_do_not_follow_cross_origin_redirect(self):
        profile = TransportProfile("custom", headers={"Accept": "text/html", "X-Profile": "p"})
        target = self.b.url("/ok")
        self.transport().session("src", profile).get(
            self.a.url(f"/redirect?to={encoded(target)}"), headers={"X-Context": "private"}
        )
        first = self.a.requests[0]["headers"]
        self.assertEqual((first.get("x-context"), first.get("x-profile")), ("private", "p"))
        received = self.b.requests[0]["headers"]
        self.assertNotIn("x-context", received)
        # Unapproved profile fields stop at the origin; the default list continues.
        self.assertNotIn("x-profile", received)
        self.assertEqual(received.get("accept"), "text/html")

    def test_profile_fields_cross_origins_only_when_approved(self):
        profile = TransportProfile(
            "custom", headers={"X-Profile": "p", "X-Other": "o"}, forward_headers={"x-profile"}
        )
        target = self.b.url("/ok")
        self.transport().session("src", profile).get(self.a.url(f"/redirect?to={encoded(target)}"))
        received = self.b.requests[0]["headers"]
        self.assertEqual(received.get("x-profile"), "p")
        self.assertNotIn("x-other", received)

    def test_builtin_chrome_profile_keeps_its_headers_across_origins(self):
        target = self.b.url("/ok")
        self.transport().session("src", CHROME).get(self.a.url(f"/redirect?to={encoded(target)}"))
        received = self.b.requests[0]["headers"]
        self.assertEqual(received.get("accept-language"), CHROME.headers["Accept-Language"])
        self.assertIn("sec-ch-ua", received, "impersonation headers are not profile fields")

    def test_body_headers_removed_from_every_layer_when_body_dropped(self):
        # The auditor's case: a profile declaring Content-Type and a custom
        # field, POST answered by a cross-origin 303.
        profile = TransportProfile(
            "custom", headers={"Content-Type": "text/plain", "X-Context": "profile-marker"}
        )
        target = self.b.url("/ok")
        self.transport().session("src", profile).post(
            self.a.url(f"/redirect?code=303&to={encoded(target)}"),
            content=b"body",
            headers={"Content-Language": "en", "X-Caller": "caller-marker"},
        )
        received = self.b.requests[0]
        self.assertEqual((received["method"], received["body"]), ("GET", b""))
        for name in ("content-type", "content-language", "x-context", "x-caller"):
            self.assertNotIn(name, received["headers"])

    def test_same_origin_rewrite_also_drops_profile_body_headers(self):
        profile = TransportProfile("custom", headers={"Content-Type": "text/plain"})
        target = self.a.url("/ok")
        self.transport().session("src", profile).post(
            self.a.url(f"/redirect?code=303&to={encoded(target)}"), content=b"body"
        )
        self.assertEqual(self.a.requests[0]["headers"].get("content-type"), "text/plain")
        self.assertNotIn("content-type", self.a.requests[1]["headers"])

    # --- sent: covers the whole chain --------------------------------------

    def test_sent_reports_an_earlier_dispatched_hop(self):
        # The auditor's case: POST reaches A, A answers 303 to itself, and the
        # next hop is refused by the deadline before dispatch.
        t = Transport(
            TransportPolicy(
                route=Route.direct(), allow_direct=True, allowed_schemes=HTTP,
                allow_private_destinations=True, deadline=0.5,
            ),
            rate_limiter=RateLimiter(min_interval=2),
        )
        self.addCleanup(t.close)
        target = self.a.url("/ok")
        with self.assertRaises(DeadlineExceeded) as caught:
            t.session("src").post(
                self.a.url(f"/redirect?code=303&to={encoded(target)}"), content=b"order"
            )
        self.assertEqual([r["method"] for r in self.a.requests], ["POST"])
        self.assertTrue(caught.exception.sent)

    def test_sent_after_refused_cross_origin_replay(self):
        target = self.b.url("/ok")
        with self.assertRaises(PolicyViolation) as caught:
            self.transport().session("src").post(
                self.a.url(f"/redirect?code=307&to={encoded(target)}"), content=b"body"
            )
        self.assertTrue(caught.exception.sent, "the POST reached the first origin")

    def test_not_sent_when_nothing_was_dispatched(self):
        t = self.transport()
        with self.assertRaises(PolicyViolation) as caught:
            t.session("src").get("ftp://127.0.0.1/x")
        self.assertFalse(caught.exception.sent)
        with self.assertRaises(UpstreamError) as caught:
            t.session("src").post(f"http://127.0.0.1:{unused_port()}/", content=b"x")
        self.assertFalse(caught.exception.sent, "connection refused before the request was written")

    def test_sent_when_failure_follows_dispatch(self):
        with self.assertRaises(ResponseTooLarge) as caught:
            self.transport().session("src").get(self.a.url("/big?n=5000"), max_response_bytes=100)
        self.assertTrue(caught.exception.sent)

    # --- policy is fixed for the transport's lifetime ----------------------

    def test_policy_and_ca_bundle_cannot_be_replaced(self):
        t = self.transport()
        with self.assertRaises(AttributeError):
            t.policy = TransportPolicy(route=Route.direct())
        with self.assertRaises(AttributeError):
            t.ca_bundle = "/tmp/other.pem"

    def test_caller_headers_are_not_restored_after_leaving_origin(self):
        # a -> a -> b -> a: caller headers on the first two hops only.
        back = self.a.url("/ok")
        via_b = self.b.url(f"/redirect?to={encoded(back)}")
        same = self.a.url(f"/redirect?to={encoded(via_b)}")
        response = self.transport().session("src").get(
            self.a.url(f"/redirect?to={encoded(same)}"), headers={"X-Context": "private"}
        )
        self.assertEqual(response.text(), "ok:a")
        seen = [r["headers"].get("x-context") for r in self.a.requests]
        self.assertEqual(seen, ["private", "private", None])
        self.assertNotIn("x-context", self.b.requests[0]["headers"])

    def test_303_drops_entity_headers_with_body(self):
        target = self.b.url("/ok")
        self.transport().session("src").post(
            self.a.url(f"/redirect?code=303&to={encoded(target)}"), json={"q": "private"}
        )
        self.assertEqual(self.a.requests[0]["headers"].get("content-type"), "application/json")
        self.assertNotIn("content-type", self.b.requests[0]["headers"])

    def test_303_preserves_head(self):
        target = self.b.url("/ok")
        self.transport().session("src").request(
            "HEAD", self.a.url(f"/redirect?code=303&to={encoded(target)}")
        )
        self.assertEqual(self.b.requests[0]["method"], "HEAD")

    def test_malformed_redirect_target_is_a_policy_violation(self):
        t = self.transport()
        for target in ("http://127.0.0.1:99999/", "http://127.0.0.1:0/"):
            with self.subTest(target=target), self.assertRaises(PolicyViolation):
                t.session("src").get(self.a.url(f"/redirect?to={encoded(target)}"))
        blocked = [e for e in self.events if e["event"] == "blocked_redirect"]
        self.assertEqual([e["origin"] for e in blocked], ["<invalid>", "<invalid>"])

    # --- M1: deadline covers rate-limit waits ----------------------------

    def test_rate_limit_wait_counts_against_deadline(self):
        t = Transport(
            TransportPolicy(
                route=Route.direct(), allow_direct=True, allowed_schemes=HTTP,
                allow_private_destinations=True, deadline=0.25,
            ),
            rate_limiter=RateLimiter(min_interval=0.65),
            on_event=self.events.append,
        )
        self.addCleanup(t.close)
        session = t.session("src")
        session.get(self.a.url("/ok"))
        started = time.monotonic()
        with self.assertRaises(DeadlineExceeded) as caught:
            session.get(self.a.url("/ok"))
        self.assertFalse(caught.exception.sent)
        self.assertLess(time.monotonic() - started, 0.2, "must refuse, not wait")
        self.assertEqual(len(self.a.requests), 1, "nothing may be dispatched after expiry")

    def test_saturated_slots_count_against_deadline(self):
        limiter = RateLimiter(min_interval=0, max_concurrency=1)
        t = Transport(
            TransportPolicy(
                route=Route.direct(), allow_direct=True, allowed_schemes=HTTP,
                allow_private_destinations=True, deadline=0.3,
            ),
            rate_limiter=limiter,
        )
        self.addCleanup(t.close)
        release = threading.Event()

        def hold():
            with limiter.slot(self.b.url("/")):
                release.wait(2)

        holder = threading.Thread(target=hold)
        holder.start()
        self.addCleanup(holder.join)
        self.addCleanup(release.set)
        time.sleep(0.05)
        with self.assertRaises(DeadlineExceeded) as caught:
            t.session("src").get(self.a.url("/ok"))
        self.assertFalse(caught.exception.sent)
        self.assertEqual(self.a.requests, [])

    # --- M2: size limits while receiving ---------------------------------

    def test_per_request_limit_stops_transfer(self):
        t = self.transport()
        for path in ("/big?n=65536", "/bigchunked?n=65536"):
            with self.subTest(path=path), self.assertRaises(ResponseTooLarge):
                t.session("src").get(self.a.url(path), max_response_bytes=32)
        self.assertFalse([e for e in self.events if e["event"] == "response"])
        # The session remains usable afterwards.
        self.assertEqual(t.session("src").get(self.a.url("/ok")).text(), "ok:a")

    def test_size_limit_boundary(self):
        session = self.transport().session("src")
        self.assertEqual(len(session.get(self.a.url("/big?n=100"), max_response_bytes=100).content), 100)
        with self.assertRaises(ResponseTooLarge):
            session.get(self.a.url("/big?n=101"), max_response_bytes=100)

    def test_size_limit_counts_decoded_bytes(self):
        session = self.transport().session("src")
        with self.assertRaises(ResponseTooLarge):
            session.get(self.a.url("/gzip?n=200000"), max_response_bytes=100000)
        response = session.get(self.a.url("/gzip?n=1000"), max_response_bytes=1000)
        self.assertEqual(response.content, b"x" * 1000)

    def test_size_limit_applies_to_redirect_bodies(self):
        target = self.b.url("/ok")
        with self.assertRaises(ResponseTooLarge):
            self.transport().session("src").get(
                self.a.url(f"/redirect?pad=5000&to={encoded(target)}"), max_response_bytes=1000
            )
        self.assertEqual(self.b.requests, [])

    def test_invalid_per_request_limits_are_rejected(self):
        session = self.transport().session("src")
        for value in (0, -1, 1.5, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                session.get(self.a.url("/ok"), max_response_bytes=value)
        self.assertEqual(self.a.requests, [])

    def test_concurrent_requests_keep_their_own_limits(self):
        session = self.transport().session("src")
        results = {}

        def fetch(name, limit):
            try:
                results[name] = len(session.get(self.a.url("/bigchunked?n=300000"), max_response_bytes=limit).content)
            except ResponseTooLarge:
                results[name] = "too large"

        threads = [
            threading.Thread(target=fetch, args=("small", 1000)),
            threading.Thread(target=fetch, args=("large", 1_000_000)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(results, {"small": "too large", "large": 300000})

    # --- M3 and profile identity -----------------------------------------

    def test_response_repr_omits_url_headers_and_body(self):
        response = self.transport().session("src").get(self.a.url("/ok?token=secret-marker"))
        self.assertNotIn("secret-marker", repr(response))
        self.assertNotIn("ok:a", repr(response))

    def test_conflicting_profile_definitions_are_refused(self):
        t = self.transport()
        t.session("src", TransportProfile("custom", headers={"X-A": "1"}))
        with self.assertRaises(PolicyViolation):
            t.session("src", TransportProfile("custom", headers={"X-A": "2"}))
        t.session("src", TransportProfile("custom", headers={"X-A": "1"}))


class SecondReviewTests(unittest.TestCase):
    """Regressions for docs/transport-audit-revision-review.md."""

    def setUp(self):
        self.a = OriginServer("a")
        self.b = OriginServer("b")
        self.events = []
        self.addCleanup(self.a.close)
        self.addCleanup(self.b.close)

    def transport(self, credentials=None, on_event=None, **policy):
        settings = dict(
            route=Route.direct(), allow_direct=True, allowed_schemes=HTTP,
            allow_private_destinations=True,
        )
        settings.update(policy)
        t = Transport(
            TransportPolicy(**settings),
            credentials=credentials,
            rate_limiter=fast_limiter(),
            on_event=on_event or self.events.append,
        )
        self.addCleanup(t.close)
        return t

    def scripted(self, respond):
        server = ScriptedServer(respond)
        self.addCleanup(server.close)
        return server

    @staticmethod
    def trace(server):
        """Close the fixture, check its threads ended, return the request trace."""
        server.close()
        assert server.leaked_threads == 0, "fixture handler threads outlived close()"
        assert server.open_connections == 0, "fixture connections left open"
        return [(r["conn"], r["method"], r["path"], r["body"], r["complete"]) for r in server.requests]

    # --- Finding 1: sent=False requires positive evidence ------------------

    def test_code_1_after_post_was_received_reports_sent(self):
        # The auditor's case: the server reads the whole POST, then answers
        # without an HTTP status line. libcurl reports code 1.
        server = self.scripted(lambda request, earlier: b"not http\n")
        with self.assertRaises(TransportError) as caught:
            self.transport().session("src").post(server.url("/"), content=b"abcd")
        self.assertEqual(self.trace(server), [(0, "POST", "/", b"abcd", True)])
        self.assertEqual(server.connections, 1)
        self.assertIsInstance(caught.exception, UpstreamError, "a server reply, not a policy refusal")
        self.assertEqual(caught.exception.curl_code, 1)
        self.assertTrue(caught.exception.sent)

    def test_libcurl_does_not_silently_resend_a_post(self):
        # The first POST read is answered by closing its connection, whichever
        # connection carries it. Over a reused keep-alive connection libcurl
        # would reconnect and send the POST again; the transport must not.
        def respond(request, earlier):
            first_post = request["method"] == "POST" and not any(
                r["method"] == "POST" for r in earlier
            )
            return None if first_post else ScriptedServer.OK

        server = self.scripted(respond)
        session = self.transport().session("src")
        session.get(server.url("/warm"))
        with self.assertRaises(TransportError) as caught:
            session.post(server.url("/order"), content=b"order-1")
        self.assertTrue(caught.exception.sent)
        self.assertEqual(
            self.trace(server),
            [(0, "GET", "/warm", b"", True), (1, "POST", "/order", b"order-1", True)],
            "exactly one POST, on a fresh connection",
        )
        self.assertEqual(server.connections, 2)

    def test_safe_method_on_dead_reused_connection_may_reconnect(self):
        # Documented behaviour, kept for safe methods: the second GET reuses
        # the warmed connection, that connection dies, and libcurl resends the
        # GET on a new one. The trace proves the reuse and the resend.
        def respond(request, earlier):
            if request["path"] == "/again" and not any(r["path"] == "/again" for r in earlier):
                return None
            return ScriptedServer.OK

        server = self.scripted(respond)
        session = self.transport().session("src")
        session.get(server.url("/warm"))
        self.assertEqual(session.get(server.url("/again")).status, 200)
        self.assertEqual(
            self.trace(server),
            [(0, "GET", "/warm", b"", True), (0, "GET", "/again", b"", True),
             (1, "GET", "/again", b"", True)],
        )

    def test_refused_connection_after_earlier_success_is_unsent(self):
        # REQUEST_SIZE must describe this transfer, not the handle's history.
        session = self.transport().session("src")
        session.get(self.a.url("/ok"))
        with self.assertRaises(UpstreamError) as caught:
            session.post(f"http://127.0.0.1:{unused_port()}/", content=b"x")
        self.assertFalse(caught.exception.sent)

    # --- Finding 2: preflight and event sinks keep delivery state --------

    def test_preflight_rejection_after_response_reports_sent(self):
        t = self.transport()
        with self.assertRaises(RouteUnavailable) as caught:
            t.preflight(self.a.url("/ok"), expect=lambda r: False)
        self.assertTrue(caught.exception.sent)

    def test_preflight_wrapping_preserves_sent(self):
        t = self.transport(max_response_bytes=32)
        with self.assertRaises(RouteUnavailable) as caught:
            t.preflight(self.a.url("/big?n=100"), expect=lambda r: True)
        self.assertTrue(caught.exception.sent)
        with self.assertRaises(RouteUnavailable) as caught:
            t.preflight(f"http://127.0.0.1:{unused_port()}/", expect=lambda r: True)
        self.assertFalse(caught.exception.sent)

    def test_event_sink_failure_does_not_mask_delivery_or_result(self):
        def failing_sink(event):
            raise TransportError("sink failure")

        target = self.a.url("/ok")
        with self.assertWarns(RuntimeWarning):
            response = self.transport(on_event=failing_sink).session("src").post(
                self.a.url(f"/redirect?code=303&to={encoded(target)}"), content=b"order"
            )
        self.assertEqual(response.text(), "ok:a")
        self.assertEqual([r["method"] for r in self.a.requests], ["POST", "GET"])

    def test_event_sink_failure_does_not_replace_primary_error(self):
        def failing_sink(event):
            raise RuntimeError("sink failure")

        with self.assertWarns(RuntimeWarning), self.assertRaises(ResponseTooLarge) as caught:
            self.transport(on_event=failing_sink).session("src").get(
                self.a.url("/big?n=100"), max_response_bytes=10
            )
        self.assertTrue(caught.exception.sent)

    # --- Finding 3: body headers from every layer, credentials included ----

    def test_credential_body_headers_removed_after_rewrite(self):
        store = CredentialStore([
            Credential(self.a.url("/"), {
                "Authorization": "Bearer synthetic",
                "Content-Type": "text/plain",
                "Digest": "sha-256=synthetic",
            })
        ])
        target = self.a.url("/ok")
        self.transport(credentials=store).session("src").post(
            self.a.url(f"/redirect?code=303&to={encoded(target)}"), content=b"body"
        )
        first, second = (r["headers"] for r in self.a.requests)
        self.assertEqual(first.get("content-type"), "text/plain")
        self.assertEqual(second.get("authorization"), "Bearer synthetic")
        self.assertNotIn("content-type", second)
        self.assertNotIn("digest", second)

    def test_approved_profile_body_header_removed_after_rewrite_on_later_hops(self):
        profile = TransportProfile(
            "custom", headers={"Digest": "sha-256=synthetic"}, forward_headers={"Digest"}
        )
        final = self.a.url("/ok")
        via_b = self.b.url(f"/redirect?to={encoded(final)}")
        self.transport().session("src", profile).post(
            self.a.url(f"/redirect?code=303&to={encoded(via_b)}"), content=b"body"
        )
        self.assertEqual(self.a.requests[0]["headers"].get("digest"), "sha-256=synthetic")
        self.assertNotIn("digest", self.b.requests[0]["headers"])
        self.assertNotIn("digest", self.a.requests[1]["headers"])

    # --- Finding 6: late completion is recorded, not converted ------------

    def test_late_completion_is_kept_and_marked(self):
        def slow_sink(event):
            if event["event"] == "response":
                time.sleep(0.3)

        response = self.transport(on_event=slow_sink, deadline=0.2).session("src").get(
            self.a.url("/ok")
        )
        self.assertEqual(response.text(), "ok:a")
        self.assertTrue(response.late)
        on_time = self.transport().session("src").get(self.a.url("/ok"))
        self.assertFalse(on_time.late)

    def test_transport_requires_monotonic_limiter_clock(self):
        with self.assertRaises(ValueError):
            Transport(
                TransportPolicy(route=Route.direct(), allow_direct=True),
                rate_limiter=RateLimiter(clock=lambda: 0.0),
            )


class ThirdReviewTests(unittest.TestCase):
    """Regressions for docs/transport-audit-third-review.md."""

    def setUp(self):
        self.a = OriginServer("a")
        self.addCleanup(self.a.close)

    def transport(self, on_event=None, **policy):
        settings = dict(
            route=Route.direct(), allow_direct=True, allowed_schemes=HTTP,
            allow_private_destinations=True,
        )
        settings.update(policy)
        t = Transport(TransportPolicy(**settings), rate_limiter=fast_limiter(), on_event=on_event)
        self.addCleanup(t.close)
        return t

    def h2_server(self, action):
        if shutil.which("openssl") is None:
            self.skipTest("openssl not available")
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory)
        context, cert = loopback_tls_context(directory, ["h2", "http/1.1"])
        server = H2Server(context, action)
        self.addCleanup(server.close)
        return server, cert

    @staticmethod
    def refuse_first(mode):
        return lambda record, done: mode if len(done) == 1 else "ok"

    # --- Finding 1: HTTP/2 REFUSED_STREAM retransmission ----------------

    def test_http2_refused_stream_is_retransmitted_by_libcurl(self):
        # Characterization (RFC 9113 §8.7 permits this retry): the body is
        # transmitted twice and the caller sees a single success.
        for profile in (API, CHROME):
            for mode in ("refuse", "refuse-close"):
                with self.subTest(profile=profile.name, mode=mode):
                    server, cert = self.h2_server(self.refuse_first(mode))
                    response = self.transport(ca_bundle=cert).session("src", profile).post(
                        server.url("/order"), content=b"abcd"
                    )
                    server.close()
                    self.assertEqual((server.leaked_threads, server.open_connections), (0, 0))
                    self.assertEqual(response.status, 200)
                    self.assertEqual(server.protocols, ["h2", "h2"])
                    self.assertEqual(
                        [(s["conn"], s["stream"], s["protocol"], s["body"]) for s in server.streams],
                        [(0, 1, "h2", b"abcd"), (1, 1, "h2", b"abcd")],
                        "the same stream body, transmitted on two connections",
                    )

    def test_force_http1_transmits_once_despite_refused_stream(self):
        # Round five: the HTTP/1.1 override is its own control (force_http1)
        # and, by operator decision B, is refused for impersonating profiles
        # (see test_force_http1_is_refused_for_impersonating_profiles).
        server, cert = self.h2_server(self.refuse_first("refuse"))
        with self.assertRaises(TransportError) as caught:
            self.transport(ca_bundle=cert).session("src", API).post(
                server.url("/order"), content=b"abcd", force_http1=True
            )
        server.close()
        self.assertTrue(caught.exception.sent)
        self.assertEqual(server.protocols, ["http/1.1"])
        self.assertEqual([s["body"] for s in server.streams], [b"abcd"])

    def test_refuse_replay_disables_reconnect_for_safe_methods(self):
        def respond(request, earlier):
            if request["path"] == "/again" and not any(r["path"] == "/again" for r in earlier):
                return None
            return ScriptedServer.OK

        server = ScriptedServer(respond)
        self.addCleanup(server.close)
        session = self.transport().session("src")
        session.get(server.url("/warm"))
        with self.assertRaises(TransportError) as caught:
            session.get(server.url("/again"), refuse_replay=True)
        self.assertTrue(caught.exception.sent)
        server.close()
        self.assertEqual(server.leaked_threads, 0)
        self.assertEqual(
            [(r["conn"], r["path"]) for r in server.requests], [(0, "/warm"), (1, "/again")],
            "a fresh connection and a single attempt",
        )

    # --- Finding 2: event sinks under strict warning policies ------------

    @staticmethod
    def failing_sink(event):
        raise ValueError("sink detail secret-marker")

    def test_sink_failure_under_warnings_as_errors_keeps_success(self):
        t = self.transport(on_event=self.failing_sink)
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            response = t.session("src").post(self.a.url("/ok"), content=b"x")
        self.assertEqual(response.text(), "ok:a")
        self.assertGreater(t.dropped_events, 0)

    def test_sink_failure_under_warnings_as_errors_keeps_primary_error(self):
        t = self.transport(on_event=self.failing_sink)
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            with self.assertRaises(ResponseTooLarge) as caught:
                t.session("src").get(self.a.url("/big?n=100"), max_response_bytes=10)
        self.assertTrue(caught.exception.sent)

    def test_failing_warning_hook_does_not_alter_outcome(self):
        t = self.transport(on_event=self.failing_sink)
        with warnings.catch_warnings():
            warnings.simplefilter("always", RuntimeWarning)
            with mock.patch("warnings.showwarning", side_effect=OSError("hook failed")):
                response = t.session("src").get(self.a.url("/ok"))
                with self.assertRaises(ResponseTooLarge):
                    t.session("src").get(self.a.url("/big?n=100"), max_response_bytes=10)
        self.assertEqual(response.text(), "ok:a")

    def test_sink_warning_names_only_the_exception_type(self):
        t = self.transport(on_event=self.failing_sink)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            t.session("src").get(self.a.url("/ok?token=query-marker"))
        text = " ".join(str(w.message) for w in caught)
        self.assertIn("ValueError", text)
        self.assertNotIn("secret-marker", text)
        self.assertNotIn("query-marker", text)

    def test_sink_process_control_exceptions_propagate(self):
        def interrupting_sink(event):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.transport(on_event=interrupting_sink).session("src").get(self.a.url("/ok"))

    # --- Finding 3: preflight predicates that raise ----------------------

    def test_preflight_predicate_raising_reports_delivered_failure(self):
        t = self.transport()
        for raised in (TransportError("predicate"), ValueError("predicate")):
            with self.subTest(raised=type(raised).__name__):
                def expect(response, raised=raised):
                    raise raised

                with self.assertRaises(RouteUnavailable) as caught:
                    t.preflight(self.a.url("/ok"), expect=expect)
                self.assertTrue(caught.exception.sent)
                self.assertIs(caught.exception.__cause__, raised)

    def test_preflight_predicate_process_control_propagates(self):
        def expect(response):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.transport().preflight(self.a.url("/ok"), expect=expect)

    # --- Finding 4: what sent=False covers --------------------------------

    def test_proxy_negotiation_without_destination_request_is_unsent(self):
        # The auditor's case: the proxy accepts CONNECT, then closes before
        # TLS completes. The destination request was never written (False),
        # but the proxy did learn the destination authority.
        proxy = HttpProxy({"origin-a.test": "127.0.0.1"}, mode="close-after-connect")
        self.addCleanup(proxy.close)
        t = Transport(TransportPolicy(route=Route.proxy(proxy.url)), rate_limiter=fast_limiter())
        self.addCleanup(t.close)
        with self.assertRaises(TransportError) as caught:
            t.session("src").post(f"https://origin-a.test:{self.a.port}/ok", content=b"x")
        self.assertFalse(caught.exception.sent)
        self.assertEqual(
            proxy.connections, [{"method": "CONNECT", "host": "origin-a.test", "port": self.a.port}]
        )
        self.assertEqual(self.a.requests, [])

    def test_handle_setup_failure_is_a_transport_error(self):
        t = self.transport()
        with mock.patch(
            "sciencebot.transport.client._prepare_handle", side_effect=CurlError("synthetic")
        ):
            with self.assertRaises(UpstreamError) as caught:
                t.session("src").post(self.a.url("/ok"), content=b"x")
        self.assertFalse(caught.exception.sent)
        self.assertEqual(self.a.requests, [])

    def test_handle_setup_failure_after_earlier_hop_reports_sent(self):
        from sciencebot.transport import client

        real = client._prepare_handle
        calls = []

        def fail_second(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                raise CurlError("synthetic")
            return real(*args, **kwargs)

        target = self.a.url("/ok")
        with mock.patch("sciencebot.transport.client._prepare_handle", side_effect=fail_second):
            with self.assertRaises(UpstreamError) as caught:
                self.transport().session("src").post(
                    self.a.url(f"/redirect?code=303&to={encoded(target)}"), content=b"x"
                )
        self.assertTrue(caught.exception.sent, "the POST reached the first hop")


class FourthReviewTests(unittest.TestCase):
    """Regressions for docs/transport-audit-fourth-review.md."""

    def setUp(self):
        self.a = OriginServer("a")
        self.b = OriginServer("b")
        self.addCleanup(self.a.close)
        self.addCleanup(self.b.close)
        self.events = []

    def transport(self, **policy):
        settings = dict(
            route=Route.direct(), allow_direct=True, allowed_schemes=HTTP,
            allow_private_destinations=True,
        )
        settings.update(policy)
        t = Transport(TransportPolicy(**settings), rate_limiter=fast_limiter(),
                      on_event=self.events.append)
        self.addCleanup(t.close)
        return t

    def proxied(self):
        """A transport whose route is a local HTTP forwarding proxy that maps
        origin-a.test and origin-b.test to the loopback origins."""
        proxy = HttpProxy({"origin-a.test": "127.0.0.1", "origin-b.test": "127.0.0.1"})
        self.addCleanup(proxy.close)
        t = Transport(TransportPolicy(route=Route.proxy(proxy.url), allowed_schemes=HTTP),
                      rate_limiter=fast_limiter())
        self.addCleanup(t.close)
        return t, proxy

    def h2_server(self, action):
        if shutil.which("openssl") is None:
            self.skipTest("openssl not available")
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory)
        context, cert = loopback_tls_context(directory, ["h2", "http/1.1"])
        server = H2Server(context, action)
        self.addCleanup(server.close)
        return server, cert, context

    @staticmethod
    def methods(server):
        return [r["method"] for r in server.requests]

    # --- Finding 1: application-level redirect replay ------------------

    def test_refuse_replay_refuses_body_preserving_redirect(self):
        # The fourth review's case: same-origin 307/308 after a POST. The
        # redirect control (refuse_replay, formerly part of single_attempt)
        # stops the chain after one transmission, with either profile and no
        # change of HTTP version.
        for profile in (API, CHROME):
            for code in (307, 308):
                with self.subTest(profile=profile.name, code=code, route="direct"):
                    self.a.requests.clear()
                    target = self.a.url("/ok")
                    with self.assertRaises(PolicyViolation) as caught:
                        self.transport().session("src", profile).post(
                            self.a.url(f"/redirect?code={code}&to={encoded(target)}"),
                            content=b"order", refuse_replay=True,
                        )
                    self.assertTrue(caught.exception.sent)
                    self.assertEqual(self.methods(self.a), ["POST"])
                with self.subTest(profile=profile.name, code=code, route="proxy"):
                    self.a.requests.clear()
                    t, proxy = self.proxied()
                    target = self.a.url("/ok", host="origin-a.test")
                    with self.assertRaises(PolicyViolation) as caught:
                        t.session("src", profile).post(
                            self.a.url(f"/redirect?code={code}&to={encoded(target)}",
                                       host="origin-a.test"),
                            content=b"order", refuse_replay=True,
                        )
                    self.assertTrue(caught.exception.sent)
                    self.assertEqual(self.methods(self.a), ["POST"])
                    self.assertEqual(len(proxy.connections), 1)

    def test_default_still_follows_same_origin_body_preserving_redirect(self):
        # Documented default, kept for compatibility: an application-followed
        # redirect, not a libcurl retry. The body is transmitted twice.
        target = self.a.url("/ok")
        response = self.transport().session("src").post(
            self.a.url(f"/redirect?code=307&to={encoded(target)}"), content=b"order"
        )
        self.assertEqual(response.text(), "ok:a")
        self.assertEqual([r["body"] for r in self.a.requests], [b"order", b"order"])

    def test_refuse_replay_refuses_method_preserving_redirect_without_body(self):
        target = self.a.url("/ok")
        for method, code in (("PUT", 307), ("PUT", 308), ("PUT", 301), ("PUT", 302)):
            with self.subTest(method=method, code=code):
                self.a.requests.clear()
                with self.assertRaises(PolicyViolation):
                    self.transport().session("src").request(
                        method, self.a.url(f"/redirect?code={code}&to={encoded(target)}"),
                        refuse_replay=True,
                    )
                self.assertEqual(self.methods(self.a), [method])

    def test_refuse_replay_follows_body_dropping_redirects(self):
        # 303 (and 301/302 for POST) end the submission: the follow-up is a
        # GET for the result, so it is a new request, not a replay.
        for code in (301, 302, 303):
            with self.subTest(code=code):
                self.a.requests.clear()
                target = self.a.url("/ok")
                response = self.transport().session("src").post(
                    self.a.url(f"/redirect?code={code}&to={encoded(target)}"),
                    content=b"order", refuse_replay=True,
                )
                self.assertEqual(response.text(), "ok:a")
                self.assertEqual(
                    [(r["method"], r["body"]) for r in self.a.requests],
                    [("POST", b"order"), ("GET", b"")],
                )

    def test_refuse_replay_follows_retrieval_redirect_chains(self):
        # GET a -> b -> a with every code, and HEAD with 307: retrieval
        # redirects keep working.
        for code in (301, 302, 303, 307, 308):
            with self.subTest(code=code):
                self.a.requests.clear()
                self.b.requests.clear()
                back = self.a.url("/ok")
                via_b = self.b.url(f"/redirect?code={code}&to={encoded(back)}")
                response = self.transport().session("src").get(
                    self.a.url(f"/redirect?code={code}&to={encoded(via_b)}"), refuse_replay=True
                )
                self.assertEqual(response.text(), "ok:a")
                self.assertEqual(response.redirect_origins, [origin_of(via_b), origin_of(back)])
        target = self.a.url("/ok")
        self.transport().session("src").request(
            "HEAD", self.a.url(f"/redirect?code=307&to={encoded(target)}"), refuse_replay=True
        )

    def test_refuse_replay_post_chain_stops_at_first_replay(self):
        # POST -> 303 -> GET -> 307 -> GET is allowed; the POST is sent once.
        final = self.a.url("/ok")
        middle = self.a.url(f"/redirect?code=307&to={encoded(final)}")
        response = self.transport().session("src").post(
            self.a.url(f"/redirect?code=303&to={encoded(middle)}"),
            content=b"order", refuse_replay=True,
        )
        self.assertEqual(response.text(), "ok:a")
        self.assertEqual(self.methods(self.a), ["POST", "GET", "GET"])

    # --- Finding 2: HTTP/2 GOAWAY ----------------------------------------

    def goaway_trace(self, profile, mode, **options):
        server, cert, _ = self.h2_server(lambda record, done: mode if len(done) == 1 else "ok")
        session = self.transport(ca_bundle=cert).session("src", profile)
        outcome = None
        try:
            outcome = session.post(server.url("/order"), content=b"abcd", **options).status
        except TransportError as exc:
            outcome = (type(exc).__name__, exc.sent)
        server.close()
        self.assertEqual((server.leaked_threads, server.open_connections), (0, 0))
        trace = [(s["conn"], s["stream"], s["protocol"], s["body"]) for s in server.streams]
        return outcome, trace

    def test_http2_goaway_below_stream_is_retransmitted(self):
        # RFC 9113 §6.8: streams above last-stream-id were not processed and
        # may be retried. libcurl does so; the caller sees one 200.
        for profile in (API, CHROME):
            with self.subTest(profile=profile.name):
                outcome, trace = self.goaway_trace(profile, "goaway-below")
                self.assertEqual(outcome, 200)
                self.assertEqual(trace, [(0, 1, "h2", b"abcd"), (1, 1, "h2", b"abcd")])

    def test_http2_goaway_covering_stream_is_not_retransmitted(self):
        # On a FRESH connection only: last-stream-id == the stream (it may
        # have been processed) was not retried. The fifth review showed a
        # resend on a reused connection; see FifthReviewTests.
        for profile in (API, CHROME):
            with self.subTest(profile=profile.name):
                outcome, trace = self.goaway_trace(profile, "goaway-equal")
                self.assertEqual(outcome[1], True)
                self.assertEqual(trace, [(0, 1, "h2", b"abcd")])

    def test_force_http1_transmits_once_against_goaway_server(self):
        for mode in ("goaway-below", "refuse-close"):
            with self.subTest(mode=mode):
                outcome, trace = self.goaway_trace(API, mode, force_http1=True)
                self.assertEqual(outcome[1], True)
                self.assertEqual(trace, [(0, None, "http/1.1", b"abcd")])

    # --- Finding 3: preflight predicate validation ------------------------

    def test_preflight_rejects_async_predicates_before_dispatch(self):
        async def async_check(response):
            return True

        class AsyncCallable:
            async def __call__(self, response):
                return True

        for expect in (async_check, AsyncCallable(), functools.partial(async_check), None, "yes"):
            with self.subTest(expect=type(expect).__name__):
                with self.assertRaises(TypeError):
                    self.transport().preflight(self.a.url("/ok"), expect=expect)
        self.assertEqual(self.a.requests, [], "rejected before dispatch")

    def test_preflight_requires_a_boolean_result(self):
        executed = []

        async def body():
            executed.append(True)
            return True

        class Awaitable:
            def __await__(self):
                yield
                return True

        class BoolRaises:
            def __bool__(self):
                raise ValueError("bool raised")

        results = {
            "coroutine": lambda: body(),
            "awaitable": Awaitable,
            "None": lambda: None,
            "int 1": lambda: 1,
            "int 0": lambda: 0,
            "str": lambda: "yes",
            "list": lambda: [1],
            "empty list": lambda: [],
            "object": object,
            "bool raises": BoolRaises,
        }
        t = self.transport()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            for name, make in results.items():
                with self.subTest(result=name):
                    with self.assertRaises(RouteUnavailable) as error:
                        t.preflight(self.a.url("/ok"), expect=lambda response, make=make: make())
                    self.assertTrue(error.exception.sent)
                    self.assertIn("not bool", str(error.exception))
            gc.collect()
        self.assertEqual(executed, [], "an async predicate body must not run")
        self.assertFalse(
            [w for w in caught if "never awaited" in str(w.message)], "coroutine left unawaited"
        )

    def test_preflight_accepts_true_and_rejects_false(self):
        t = self.transport()
        self.assertEqual(t.preflight(self.a.url("/ok"), expect=lambda r: True).status, 200)
        with self.assertRaises(RouteUnavailable) as caught:
            t.preflight(self.a.url("/ok"), expect=lambda r: False)
        self.assertTrue(caught.exception.sent)

    # --- Finding 4: fixture robustness ------------------------------------

    def test_h2_fixture_shuts_down_during_tls_handshake(self):
        server, _, _ = self.h2_server(lambda record, done: "ok")
        idle = socket.create_connection(("127.0.0.1", server.port))
        self.addCleanup(idle.close)
        time.sleep(0.2)  # accepted, handshake pending
        started = time.monotonic()
        server.close()
        self.assertLess(time.monotonic() - started, 1.5, "close() waited on a handshake")
        self.assertEqual((server.leaked_threads, server.open_connections), (0, 0))

    def tls_client(self, server, alpn):
        context = ssl.create_default_context(cafile=self._cert)
        context.set_alpn_protocols([alpn])
        raw = socket.create_connection(("127.0.0.1", server.port), timeout=5)
        conn = context.wrap_socket(raw, server_hostname="127.0.0.1")
        self.addCleanup(conn.close)
        return conn

    def test_h2_fixture_reports_truncated_http1_body(self):
        server, self._cert, _ = self.h2_server(lambda record, done: "ok")
        conn = self.tls_client(server, "http/1.1")
        conn.sendall(b"POST / HTTP/1.1\r\nHost: x\r\nContent-Length: 10\r\n\r\nabcd")
        conn.shutdown(socket.SHUT_WR)
        conn.recv(1)
        server.close()
        self.assertEqual(
            [(s["protocol"], s["body"], s["complete"]) for s in server.streams],
            [("http/1.1", b"abcd", False)],
        )

    def test_h2_fixture_keeps_body_across_trailers(self):
        server, self._cert, _ = self.h2_server(lambda record, done: "ok")
        conn = self.tls_client(server, "h2")
        frame = H2Server._frame
        conn.sendall(
            H2Server.PREFACE
            + frame(4, 0, 0)
            + frame(1, 0x4, 1, b"\x83")            # HEADERS, END_HEADERS (block not decoded)
            + frame(0, 0, 1, b"ab")                # DATA
            + frame(0, 0x8, 1, b"\x02cd\x00\x00")  # padded DATA
            + frame(1, 0x5, 1, b"\x40")            # trailing HEADERS, END_STREAM
        )
        time.sleep(0.3)
        server.close()
        self.assertEqual([(s["stream"], s["body"]) for s in server.streams], [(1, b"abcd")])

    # --- Finding 5: backend assumptions behind _proven_unsent -------------

    def test_backend_is_the_validated_version(self):
        # Tripwire: these internals were validated only for this pinned
        # backend. On upgrade, revalidate before changing the expected values:
        # the error path populating response.request and REQUEST_SIZE
        # (_proven_unsent), the per-thread handle and FRESH_CONNECT handling
        # (_prepare_handle), HTTP_VERSION set before impersonation, the Expect
        # header being blanked, and libcurl's retry paths.
        import curl_cffi
        from curl_cffi import Curl

        self.assertEqual(curl_cffi.__version__, "0.17.1")
        self.assertTrue(Curl().version().startswith(b"libcurl/8.23.0-IMPERSONATE"))

    def test_backend_error_path_populates_delivery_evidence(self):
        from curl_cffi import requests as curl_requests

        session = curl_requests.Session(trust_env=False)
        self.addCleanup(session.close)
        with self.assertRaises(CurlError) as caught:
            session.post(f"http://127.0.0.1:{unused_port()}/", data=b"x", timeout=5)
        response = caught.exception.response
        self.assertEqual(caught.exception.code, 7)
        self.assertIsNotNone(response.request)
        self.assertIs(type(response.request_size), int)
        self.assertEqual(response.request_size, 0)


class FifthReviewTests(unittest.TestCase):
    """Regressions for docs/transport-audit-fifth-review.md."""

    def setUp(self):
        self.a = OriginServer("a")
        self.addCleanup(self.a.close)

    def transport(self, **policy):
        settings = dict(
            route=Route.direct(), allow_direct=True, allowed_schemes=HTTP,
            allow_private_destinations=True,
        )
        settings.update(policy)
        t = Transport(TransportPolicy(**settings), rate_limiter=fast_limiter())
        self.addCleanup(t.close)
        return t

    def h2_server(self, action):
        if shutil.which("openssl") is None:
            self.skipTest("openssl not available")
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory)
        context, cert = loopback_tls_context(directory, ["h2", "http/1.1"])
        server = H2Server(context, action)
        self.addCleanup(server.close)
        return server, cert

    def warmed_trace(self, profile, mode, method="GET", content=None, **options):
        """Warm an HTTP/2 connection with a GET, then send one more request
        and answer that one (the second completed stream) with `mode`."""
        server, cert = self.h2_server(lambda record, done: mode if len(done) == 2 else "ok")
        session = self.transport(ca_bundle=cert).session("src", profile)
        session.get(server.url("/warm"))
        try:
            outcome = session.request(method, server.url("/x"), content=content, **options).status
        except TransportError as exc:
            outcome = (type(exc).__name__, exc.sent)
        server.close()
        self.assertEqual((server.leaked_threads, server.open_connections), (0, 0))
        return outcome, [(s["conn"], s["stream"], s["body"]) for s in server.streams], server

    # --- Finding 1: resend on a reused HTTP/2 connection -------------------

    def test_reused_http2_connection_resends_after_goaway_or_close(self):
        # Characterization of the pinned backend. A GET on a reused HTTP/2
        # connection is resent on a new connection whether the server sends
        # a covering GOAWAY, a GOAWAY below the stream, or simply closes. The
        # plain-close case shows the resend does not depend on GOAWAY.
        for profile in (API, CHROME):
            for mode in ("goaway-equal", "goaway-below", "close"):
                with self.subTest(profile=profile.name, mode=mode):
                    outcome, trace, server = self.warmed_trace(profile, mode)
                    self.assertEqual(outcome, 200)
                    self.assertEqual(trace, [(0, 1, b""), (0, 3, b""), (1, 1, b"")])
                    if mode != "close":
                        last = 3 if mode == "goaway-equal" else 1
                        self.assertEqual(server.goaways, [(0, last)])

    def test_fresh_http2_connection_is_not_resent_after_covering_goaway_or_close(self):
        # Control: on a fresh connection (POST) only "GOAWAY below" is resent.
        for profile in (API, CHROME):
            for mode in ("goaway-equal", "close"):
                with self.subTest(profile=profile.name, mode=mode):
                    server, cert = self.h2_server(lambda record, done: mode if len(done) == 1 else "ok")
                    with self.assertRaises(TransportError) as caught:
                        self.transport(ca_bundle=cert).session("src", profile).post(
                            server.url("/x"), content=b"marker"
                        )
                    server.close()
                    self.assertTrue(caught.exception.sent)
                    self.assertEqual([(s["conn"], s["stream"], s["body"]) for s in server.streams],
                                     [(0, 1, b"marker")])

    def test_request_with_a_body_never_reuses_a_connection(self):
        # OPTIONS is reconnect-safe, but an OPTIONS with a body was resent
        # with its body on a reused connection. Any request with a body now
        # gets a fresh connection.
        for profile in (API, CHROME):
            with self.subTest(profile=profile.name):
                outcome, trace, _ = self.warmed_trace(profile, "close", method="OPTIONS",
                                                      content=b"marker")
                self.assertEqual(outcome[1], True)
                self.assertEqual(trace, [(0, 1, b""), (1, 1, b"marker")])

    def test_refuse_replay_prevents_reused_connection_resend(self):
        for profile in (API, CHROME):
            with self.subTest(profile=profile.name):
                outcome, trace, _ = self.warmed_trace(profile, "goaway-equal", refuse_replay=True)
                self.assertEqual(outcome[1], True)
                self.assertEqual(trace, [(0, 1, b""), (1, 1, b"")], "fresh connection, sent once")

    # --- Finding 2: what the controls do not limit ------------------------

    def test_refuse_replay_still_follows_retrieval_redirect_to_same_url(self):
        # The fifth review's case: refuse_replay prevents submission replay,
        # not repeated retrieval. A GET or HEAD redirected to its own URL is
        # sent twice. follow_redirects=False bounds it to one request.
        # Corrected in round seven: the earlier version redirected to /ok, a
        # different URL. Only the first request is redirected, so there is
        # no loop.
        def respond(request, earlier):
            if not earlier:
                return b"HTTP/1.1 307 Temporary Redirect\r\nLocation: /same\r\nContent-Length: 0\r\n\r\n"
            return b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n"

        for method in ("GET", "HEAD"):
            for options, statuses in (({"refuse_replay": True}, 200),
                                      ({"refuse_replay": True, "follow_redirects": False}, 307)):
                with self.subTest(method=method, **options):
                    server = ScriptedServer(respond)
                    self.addCleanup(server.close)
                    url = server.url("/same")
                    response = self.transport().session("src").request(method, url, **options)
                    server.close()
                    self.assertEqual(response.status, statuses)
                    expected = 2 if options.get("follow_redirects", True) else 1
                    self.assertEqual([(r["method"], r["path"]) for r in server.requests],
                                     [(method, "/same")] * expected)

    def test_follow_redirects_false_returns_the_redirect_unfollowed(self):
        target = self.a.url("/ok")
        for method, content in (("GET", None), ("HEAD", None), ("POST", b"order")):
            for code in (301, 302, 303, 307, 308):
                with self.subTest(method=method, code=code):
                    self.a.requests.clear()
                    response = self.transport().session("src").request(
                        method, self.a.url(f"/redirect?code={code}&to={encoded(target)}"),
                        content=content, follow_redirects=False,
                    )
                    self.assertEqual(response.status, code)
                    self.assertEqual(response.headers.get("location"), target)
                    self.assertEqual(response.redirect_origins, [])
                    self.assertEqual(len(self.a.requests), 1)

    # --- Finding 3: separated controls and operator decision B -----------

    def test_force_http1_is_refused_for_impersonating_profiles(self):
        # Decision B: browser-profile traffic must not deviate from the
        # prevalent browser fingerprint. Forcing HTTP/1.1 changes the ALPN
        # offer, so it is refused before anything is sent.
        with self.assertRaises(PolicyViolation) as caught:
            self.transport().session("src", CHROME).post(
                self.a.url("/ok"), content=b"order", force_http1=True
            )
        self.assertFalse(caught.exception.sent)
        self.assertEqual(self.a.requests, [])

    def test_refuse_replay_keeps_http2_for_the_browser_profile(self):
        server, cert = self.h2_server(lambda record, done: "ok")
        response = self.transport(ca_bundle=cert).session("src", CHROME).post(
            server.url("/order"), content=b"order", refuse_replay=True
        )
        server.close()
        self.assertEqual(response.status, 200)
        self.assertEqual(server.protocols, ["h2"])

    def test_refuse_replay_on_browser_profile_leaves_http2_resend_paths(self):
        # The documented residual risk of decision B: without the HTTP/1.1
        # override, REFUSED_STREAM and GOAWAY-below still cause a libcurl
        # resend of the body (RFC 9113: the server did not process it).
        for mode in ("refuse", "goaway-below"):
            with self.subTest(mode=mode):
                server, cert = self.h2_server(lambda record, done: mode if len(done) == 1 else "ok")
                response = self.transport(ca_bundle=cert).session("src", CHROME).post(
                    server.url("/order"), content=b"order", refuse_replay=True
                )
                server.close()
                self.assertEqual(response.status, 200)
                self.assertEqual([s["body"] for s in server.streams], [b"order", b"order"])

    def test_single_attempt_is_no_longer_accepted(self):
        with self.assertRaises(TypeError):
            self.transport().session("src").post(self.a.url("/ok"), content=b"x", single_attempt=True)
        self.assertEqual(self.a.requests, [])

    # --- Finding 4: post-response validation of preflight results --------

    def test_preflight_result_class_property_cannot_hide_delivery(self):
        class Hostile:
            @property
            def __class__(self):
                raise TransportError("synthetic")

        with self.assertRaises(RouteUnavailable) as caught:
            self.transport().preflight(self.a.url("/ok"), expect=lambda r: Hostile())
        self.assertTrue(caught.exception.sent)
        self.assertEqual(len(self.a.requests), 1)

    def test_preflight_does_not_call_cleanup_on_disguised_awaitable(self):
        closed = []

        class Disguised:
            @property
            def __class__(self):
                return types.CoroutineType

            def close(self):
                closed.append(True)

        with self.assertRaises(RouteUnavailable) as caught:
            self.transport().preflight(self.a.url("/ok"), expect=lambda r: Disguised())
        self.assertTrue(caught.exception.sent)
        self.assertEqual(closed, [], "only a genuine native coroutine is closed")

    # --- Finding 5: async predicates detectable before dispatch ----------

    def test_preflight_rejects_more_async_callables_before_dispatch(self):
        class AsyncCallable:
            async def __call__(self, response):
                return True

        class AsyncGeneratorCallable:
            async def __call__(self, response):
                yield True

        for expect in (functools.partial(AsyncCallable()), AsyncGeneratorCallable(),
                       functools.partial(functools.partial(AsyncCallable()))):
            with self.subTest(expect=repr(expect)[:40]):
                with self.assertRaises(TypeError):
                    self.transport().preflight(self.a.url("/ok"), expect=expect)
        self.assertEqual(self.a.requests, [])

    def test_preflight_sync_wrapper_returning_coroutine_fails_closed_after_dispatch(self):
        # A synchronous wrapper may legitimately convert results, so it is not
        # rejected early. Its coroutine result fails closed and is closed
        # without running.
        executed = []

        async def check(response):
            executed.append(True)
            return True

        @functools.wraps(check)
        def wrapper(response):
            return check(response)

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            with self.assertRaises(RouteUnavailable) as error:
                self.transport().preflight(self.a.url("/ok"), expect=wrapper)
            gc.collect()
        self.assertTrue(error.exception.sent)
        self.assertEqual(executed, [])
        self.assertFalse([w for w in caught if "never awaited" in str(w.message)])

    def test_preflight_nested_coroutines_fail_closed_and_stay_with_the_caller(self):
        # Coroutines inside containers or custom awaitables belong to the
        # caller: the transport fails closed without inspecting or running
        # them. The test closes them itself.
        executed = []

        async def body():
            executed.append(True)
            return True

        for kind, make in (("list", lambda: [body()]), ("dict", lambda: {"result": body()})):
            with self.subTest(kind=kind):
                held = make()
                with self.assertRaises(RouteUnavailable) as caught:
                    self.transport().preflight(self.a.url("/ok"), expect=lambda r: held)
                self.assertTrue(caught.exception.sent)
                for value in (held if isinstance(held, list) else held.values()):
                    value.close()
        self.assertEqual(executed, [])

    # --- Finding 6: fixture failures are visible -------------------------

    def test_h2_fixture_unknown_action_is_reported(self):
        server, cert = self.h2_server(lambda record, done: "typo")
        with self.assertRaises(TransportError):
            self.transport(ca_bundle=cert).session("src").post(server.url("/x"), content=b"x")
        with self.assertRaisesRegex(AssertionError, "unknown action 'typo'"):
            server.close()

    def test_scripted_fixture_responder_failure_is_reported(self):
        def respond(request, earlier):
            raise RuntimeError("responder bug")

        server = ScriptedServer(respond)
        self.addCleanup(server.close)
        with self.assertRaises(TransportError):
            self.transport().session("src").get(server.url("/x"))
        with self.assertRaisesRegex(AssertionError, "responder bug"):
            server.close()

    # --- Finding 7: backend measurement tripwires --------------------------

    def test_backend_measures_request_size_after_receipt(self):
        # Positive counterpart to the refused-connection tripwire: after the
        # server read the whole POST, the original backend response carries
        # the request object and a positive integer REQUEST_SIZE.
        server = ScriptedServer(lambda request, earlier: b"not http\n")
        self.addCleanup(server.close)
        with self.assertRaises(UpstreamError) as caught:
            self.transport().session("src").post(server.url("/"), content=b"abcd")
        server.close()
        self.assertEqual([r["body"] for r in server.requests], [b"abcd"])
        backend = caught.exception.__cause__.response
        self.assertIsNotNone(backend.request)
        self.assertIs(type(backend.request_size), int)
        self.assertGreater(backend.request_size, 0)
        self.assertTrue(caught.exception.sent)

    def test_backend_blanks_expect_for_large_bodies(self):
        # Tripwire for the 417 analysis: libcurl would add Expect:
        # 100-continue for a large POST; curl_cffi blanks it, so the body is
        # sent once without waiting for a 100 or a 417.
        self.transport().session("src").post(self.a.url("/ok"), content=b"x" * 1_100_000)
        self.assertEqual(len(self.a.requests), 1)
        self.assertNotIn("expect", self.a.requests[0]["headers"])
        self.assertEqual(len(self.a.requests[0]["body"]), 1_100_000)


class _Truth:
    """A synthetic control value whose truth test is observable: it records
    each evaluation and answers from `answers` (or raises once they run
    out)."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.evaluated = 0

    def __bool__(self):
        self.evaluated += 1
        if not self.answers:
            raise RuntimeError("synthetic truth failure")
        return self.answers.pop(0)


class SixthReviewTests(unittest.TestCase):
    """Regressions for docs/transport-audit-sixth-review.md.

    Tests named test_characterize_* record what the pinned backend does; they
    are not guarantees made by this package. Every other test checks
    behaviour that the transport itself enforces."""

    CONTROLS = ("refuse_replay", "force_http1", "follow_redirects")

    def setUp(self):
        self.a = OriginServer("a")
        self.addCleanup(self.a.close)

    def transport(self, on_event=None, **policy):
        settings = dict(
            route=Route.direct(), allow_direct=True, allowed_schemes=HTTP,
            allow_private_destinations=True,
        )
        settings.update(policy)
        t = Transport(TransportPolicy(**settings), rate_limiter=fast_limiter(), on_event=on_event)
        self.addCleanup(t.close)
        return t

    def h2_server(self, action):
        if shutil.which("openssl") is None:
            self.skipTest("openssl not available")
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory)
        context, cert = loopback_tls_context(directory, ["h2", "http/1.1"])
        server = H2Server(context, action)
        self.addCleanup(server.close)
        return server, cert

    def trace(self, server):
        server.close()
        self.assertEqual((server.leaked_threads, server.open_connections), (0, 0))
        return [(s["conn"], s["stream"], s["body"]) for s in server.streams]

    # --- Finding 1: decision B and immutable session identity ------------

    def test_session_identity_cannot_be_reassigned(self):
        session = self.transport().session("src", CHROME)
        for name, value in (("profile", API), ("source", "other")):
            with self.subTest(attribute=name):
                with self.assertRaises(AttributeError):
                    setattr(session, name, value)
        self.assertIs(session.profile, CHROME)
        self.assertEqual(session.source, "src")
        # The reviewer's sequence: after the attempted reassignment the guard
        # still sees the backend's impersonation, so nothing is sent.
        with mock.patch.object(session._curl, "request") as backend:
            with self.assertRaises(PolicyViolation) as caught:
                session.post(self.a.url("/ok"), content=b"order", force_http1=True)
        self.assertFalse(caught.exception.sent)
        backend.assert_not_called()
        self.assertEqual(self.a.requests, [])

    def test_session_profile_must_be_a_transport_profile(self):
        t = self.transport()
        for profile in ("chrome", None, mock.Mock(impersonate=None)):
            with self.subTest(profile=type(profile).__name__):
                with self.assertRaises(TypeError):
                    t.session("src", profile)

    def test_request_controls_require_exact_booleans(self):
        # Checked before header, destination or decision-B policy: the
        # destination here uses a disallowed scheme and still gets TypeError.
        invalid = ("false", "", 0, 1, None, 1.0, [])
        for profile in (API, CHROME):
            session = self.transport().session("src", profile)
            for control in self.CONTROLS:
                for value in invalid:
                    with self.subTest(profile=profile.name, control=control, value=repr(value)):
                        with mock.patch.object(session._curl, "request") as backend:
                            with self.assertRaises(TypeError):
                                session.get(self.a.url("/ok"), **{control: value})
                            with self.assertRaises(TypeError):
                                session.get("ftp://127.0.0.1/x", **{control: value})
                        backend.assert_not_called()
        self.assertEqual(self.a.requests, [])

    def test_control_truth_values_are_never_evaluated(self):
        # The reviewer's synthetic value answered False to the guard and True
        # at dispatch. Neither changing nor raising truth values are read.
        for profile in (API, CHROME):
            session = self.transport().session("src", profile)
            for control in self.CONTROLS:
                for value in (_Truth(False, True), _Truth(True, False), _Truth()):
                    with self.subTest(profile=profile.name, control=control, answers=value.answers):
                        with mock.patch.object(session._curl, "request") as backend:
                            with self.assertRaises(TypeError):
                                session.post(self.a.url("/ok"), content=b"x", **{control: value})
                        backend.assert_not_called()
                        self.assertEqual(value.evaluated, 0)
        self.assertEqual(self.a.requests, [])

    def test_decision_b_refusal_is_before_dispatch_for_every_combination(self):
        session = self.transport().session("src", CHROME)
        for refuse_replay in (False, True):
            for follow_redirects in (False, True):
                with self.subTest(refuse_replay=refuse_replay, follow_redirects=follow_redirects):
                    with mock.patch.object(session._curl, "request") as backend:
                        with self.assertRaises(PolicyViolation) as caught:
                            session.get(self.a.url("/ok"), force_http1=True,
                                        refuse_replay=refuse_replay,
                                        follow_redirects=follow_redirects)
                    self.assertFalse(caught.exception.sent)
                    backend.assert_not_called()
        self.assertEqual(self.a.requests, [])

    def test_valid_control_combinations_keep_protocol_selection(self):
        # Local ALPN selection only; this cannot measure a TLS fingerprint.
        server, cert = self.h2_server(lambda record, done: "ok")
        expected = []
        for profile in (API, CHROME):
            for refuse_replay in (False, True):
                for follow_redirects in (False, True):
                    for force_http1 in ((False, True) if profile is API else (False,)):
                        t = self.transport(ca_bundle=cert)
                        response = t.session("src", profile).get(
                            server.url("/x"), refuse_replay=refuse_replay,
                            force_http1=force_http1, follow_redirects=follow_redirects,
                        )
                        t.close()
                        self.assertEqual(response.status, 200)
                        expected.append("http/1.1" if force_http1 else "h2")
        self.trace(server)
        self.assertEqual(server.protocols, expected)
        self.assertEqual(len(expected), 12)

    # --- Finding 2: what the retrieval controls bound --------------------

    def test_characterize_warmed_retrieval_without_following_is_resent(self):
        # follow_redirects=False bounds application hops only. A bodyless GET
        # on a warmed HTTP/2 connection is still resent by libcurl after a
        # covering GOAWAY, a lower GOAWAY or a plain close.
        for profile in (API, CHROME):
            for mode in ("goaway-equal", "goaway-below", "close"):
                with self.subTest(profile=profile.name, mode=mode):
                    server, cert = self.h2_server(
                        lambda record, done: mode if len(done) == 2 else "ok")
                    session = self.transport(ca_bundle=cert).session("src", profile)
                    session.get(server.url("/warm"))
                    response = session.get(server.url("/x"), follow_redirects=False)
                    self.assertEqual(response.status, 200)
                    self.assertEqual(self.trace(server), [(0, 1, b""), (0, 3, b""), (1, 1, b"")])

    def test_characterize_fresh_retrieval_with_both_controls(self):
        # refuse_replay=True with follow_redirects=False: a fresh connection
        # and one application hop. libcurl still resends after REFUSED_STREAM
        # or a GOAWAY below the stream (RFC 9113: not processed), and the
        # caller sees one 200. A covering GOAWAY or a plain close is not
        # resent and is reported with sent=True.
        for profile in (API, CHROME):
            for mode, resent in (("refuse", True), ("goaway-below", True),
                                 ("goaway-equal", False), ("close", False)):
                with self.subTest(profile=profile.name, mode=mode):
                    server, cert = self.h2_server(
                        lambda record, done: mode if len(done) == 1 else "ok")
                    session = self.transport(ca_bundle=cert).session("src", profile)
                    try:
                        outcome = session.get(server.url("/x"), refuse_replay=True,
                                              follow_redirects=False).status
                    except TransportError as exc:
                        outcome = ("error", exc.sent)
                    trace = self.trace(server)
                    if resent:
                        self.assertEqual(outcome, 200)
                        self.assertEqual(trace, [(0, 1, b""), (1, 1, b"")])
                    else:
                        self.assertEqual(outcome, ("error", True))
                        self.assertEqual(trace, [(0, 1, b"")])

    def test_force_http1_with_both_retrieval_controls_transmits_once(self):
        # The API-only combination that does bound wire transmissions on the
        # tested paths: the fixture serves HTTP/1.1 and closes without reply.
        for mode in ("refuse", "goaway-below", "goaway-equal", "close"):
            with self.subTest(mode=mode):
                server, cert = self.h2_server(lambda record, done: mode)
                with self.assertRaises(TransportError) as caught:
                    self.transport(ca_bundle=cert).session("src", API).get(
                        server.url("/x"), refuse_replay=True, force_http1=True,
                        follow_redirects=False,
                    )
                self.assertTrue(caught.exception.sent)
                self.assertEqual(self.trace(server), [(0, None, b"")])
                self.assertEqual(server.protocols, ["http/1.1"])

    def test_retrieval_controls_use_a_fresh_connection_and_one_hop(self):
        # The part the transport itself guarantees: refuse_replay makes the
        # request use a new connection, and follow_redirects=False returns the
        # 3xx without a second application request.
        def respond(request, earlier):
            if request["path"] == "/warm":
                return ScriptedServer.OK
            return b"HTTP/1.1 302 Found\r\nLocation: /warm\r\nContent-Length: 0\r\n\r\n"

        server = ScriptedServer(respond)
        self.addCleanup(server.close)
        session = self.transport().session("src")
        session.get(server.url("/warm"))
        response = session.get(server.url("/billed"), refuse_replay=True, follow_redirects=False)
        server.close()
        self.assertEqual(response.status, 302)
        self.assertEqual([(r["conn"], r["path"]) for r in server.requests],
                         [(0, "/warm"), (1, "/billed")])

    # --- Finding 3: preflight and sink diagnostics -----------------------

    @staticmethod
    def hostile_names():
        """Classes whose metaclass breaks type-name lookup or formatting."""

        class Unformattable:
            def __format__(self, spec):
                raise TransportError("synthetic format")

            def __str__(self):
                raise TransportError("synthetic str")

            __repr__ = __str__

        class RaisingName(type):
            @property
            def __name__(cls):
                raise TransportError("synthetic name")

        class BadName(type):
            @property
            def __name__(cls):
                return Unformattable()

        return RaisingName, BadName

    def test_preflight_exception_with_hostile_metaclass_reports_sent(self):
        for meta in self.hostile_names():
            with self.subTest(meta=meta.__qualname__):
                hostile = meta("Hostile", (Exception,), {})
                raised = hostile()

                def expect(response):
                    raise raised

                self.a.requests.clear()
                with self.assertRaises(RouteUnavailable) as caught:
                    self.transport().preflight(self.a.url("/ok"), expect=expect)
                self.assertTrue(caught.exception.sent)
                self.assertIs(caught.exception.__cause__, raised)
                self.assertEqual(len(self.a.requests), 1)

    def test_preflight_result_with_hostile_metaclass_reports_sent(self):
        for meta in self.hostile_names():
            with self.subTest(meta=meta.__qualname__):
                result = meta("Hostile", (), {})()
                with self.assertRaises(RouteUnavailable) as caught:
                    self.transport().preflight(self.a.url("/ok"), expect=lambda r: result)
                self.assertTrue(caught.exception.sent)

    def test_preflight_nested_transport_errors_cannot_lower_sent(self):
        # A predicate raising the transport's own errors with sent=False
        # (including PolicyViolation, which is re-raised unwrapped before a
        # response) is reported as a delivered failure, with the cause kept.
        for kind in (TransportError, PolicyViolation, RouteUnavailable, DeadlineExceeded):
            with self.subTest(kind=kind.__name__):
                raised = kind("synthetic secret-marker")
                raised.sent = False

                def expect(response):
                    raise raised

                with self.assertRaises(RouteUnavailable) as caught:
                    self.transport().preflight(self.a.url("/ok?token=query-marker"), expect=expect)
                self.assertTrue(caught.exception.sent)
                self.assertIs(caught.exception.__cause__, raised)
                self.assertNotIn("secret-marker", str(caught.exception))
                self.assertNotIn("query-marker", str(caught.exception))

    def test_preflight_messages_are_constant(self):
        class Named(Exception):
            pass

        def raising(response):
            raise Named("secret-marker")

        messages = set()
        for expect in (raising, lambda r: "secret-marker", lambda r: Named()):
            with self.assertRaises(RouteUnavailable) as caught:
                self.transport().preflight(self.a.url("/ok"), expect=expect)
            messages.add(str(caught.exception))
        self.assertEqual(messages, {"preflight check raised an exception",
                                    "preflight check returned a result that is not bool"})

    def test_sink_failure_with_hostile_metaclass_keeps_outcome(self):
        for meta in self.hostile_names():
            hostile = meta("SinkFailure", (Exception,), {})

            def sink(event, hostile=hostile):
                raise hostile("secret-marker")

            for strict in (False, True):
                with self.subTest(meta=meta.__qualname__, warnings_as_errors=strict):
                    t = self.transport(on_event=sink)
                    with warnings.catch_warnings(record=True) as seen:
                        warnings.simplefilter("error" if strict else "always", RuntimeWarning)
                        response = t.session("src").get(self.a.url("/ok"))
                        with self.assertRaises(ResponseTooLarge) as caught:
                            t.session("src").get(self.a.url("/big?n=100"), max_response_bytes=10)
                    self.assertEqual(response.text(), "ok:a")
                    self.assertTrue(caught.exception.sent)
                    self.assertGreater(t.dropped_events, 0)
                    text = " ".join(str(w.message) for w in seen)
                    self.assertNotIn("secret-marker", text)
                    if not strict:
                        # The real class name, read without the metaclass.
                        self.assertIn("SinkFailure", text)

    # --- Finding 4: static async predicate detection ---------------------

    def preflight_passes(self, expect):
        self.a.requests.clear()
        response = self.transport().preflight(self.a.url("/ok"), expect=expect)
        self.assertEqual(response.status, 200)
        self.assertEqual(len(self.a.requests), 1)

    def test_async_detection_does_not_run_instance_hooks(self):
        reads = []

        class CodeProperty:
            @property
            def __code__(self):
                reads.append("__code__")
                raise AttributeError("__code__")

            def __call__(self, response):
                return True

        class ClassProperty:
            @property
            def __class__(self):
                reads.append("__class__")
                raise RuntimeError("synthetic class")

            def __call__(self, response):
                return True

        class Dynamic:
            def __getattr__(self, name):
                reads.append(name)
                raise AttributeError(name)

            def __call__(self, response):
                return True

        class FakeFunction:
            # An instance claiming function-like attributes.
            __call__ = lambda self, response: True

            def __getattribute__(self, name):
                if name != "__call__":
                    reads.append(name)
                return object.__getattribute__(self, name)

        for kind in (CodeProperty, ClassProperty, Dynamic, FakeFunction):
            with self.subTest(kind=kind.__name__):
                self.preflight_passes(kind())
        self.assertEqual(reads, [])

    def test_async_detection_does_not_bind_call_descriptors(self):
        # A non-function __call__ descriptor cannot be classified without
        # running it, so it is left to the post-response checks. It is first
        # bound by the predicate call itself, after dispatch.
        bound_at = []
        requests = self.a.requests

        class Descriptor:
            def __get__(self, instance, owner=None):
                bound_at.append(len(requests))
                return lambda response: True

        class Callable:
            __call__ = Descriptor()

        self.preflight_passes(Callable())
        self.assertEqual(bound_at, [1], "bound once, after the request was sent")

    def test_async_detection_rejects_recognizable_async_forms(self):
        class Owner:
            async def check(self, response):
                return True

            @classmethod
            async def class_check(cls, response):
                return True

            @staticmethod
            async def static_check(response):
                return True

        class AsyncStaticCall:
            __call__ = staticmethod(Owner.static_check)

        class AsyncMeta(type):
            async def __call__(cls, response):
                return True

        class AsyncClass(metaclass=AsyncMeta):
            pass

        class AsyncCall:
            async def __call__(self, response):
                return True

        forms = {
            "bound method": Owner().check,
            "classmethod": Owner.class_check,
            "staticmethod": Owner.static_check,
            "partial of bound method": functools.partial(Owner().check),
            "staticmethod __call__": AsyncStaticCall(),
            "async metaclass __call__": AsyncClass,
            "method wrapping async instance": types.MethodType(AsyncCall(), object()),
        }
        for name, expect in forms.items():
            with self.subTest(form=name):
                with self.assertRaises(TypeError):
                    self.transport().preflight(self.a.url("/ok"), expect=expect)
        self.assertEqual(self.a.requests, [])

    def test_async_detection_accepts_synchronous_forms(self):
        class Owner:
            def check(self, response):
                return True

            @classmethod
            def class_check(cls, response):
                return True

            def __call__(self, response):
                return True

        class StaticCall:
            __call__ = staticmethod(lambda response: True)

        def check(response, expected=200):
            return response.status == expected

        forms = {
            "function": check,
            "lambda": lambda r: True,
            "bound method": Owner().check,
            "classmethod": Owner.class_check,
            "callable instance": Owner(),
            "staticmethod __call__": StaticCall(),
            "partial": functools.partial(check, expected=200),
            "partial of partial": functools.partial(functools.partial(check), expected=200),
            "builtin type": bool,
        }
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            for name, expect in forms.items():
                with self.subTest(form=name):
                    self.preflight_passes(expect)
            gc.collect()
        self.assertFalse([w for w in caught if "never awaited" in str(w.message)])

    # --- Finding 5: fixture callback failures ----------------------------

    CALLBACK_FAILURES = (RuntimeError("synthetic"), OSError("synthetic"),
                         ConnectionResetError("synthetic"))

    def test_scripted_fixture_surfaces_callback_failures(self):
        cases = [(exc, type(exc).__name__) for exc in self.CALLBACK_FAILURES]
        cases.append(("text", "respond returned str"))
        for outcome, expected in cases:
            with self.subTest(outcome=expected):
                def respond(request, earlier, outcome=outcome):
                    if isinstance(outcome, BaseException):
                        raise outcome
                    return outcome

                server = ScriptedServer(respond)
                self.addCleanup(server.close)
                with self.assertRaises(TransportError):
                    self.transport().session("src").get(server.url("/x"))
                with self.assertRaisesRegex(AssertionError, expected):
                    server.close()
                self.assertEqual((server.leaked_threads, server.open_connections), (0, 0))

    def test_h2_fixture_surfaces_callback_failures(self):
        cases = [(exc, type(exc).__name__) for exc in self.CALLBACK_FAILURES]
        cases.append((None, "unknown action None"))
        for outcome, expected in cases:
            with self.subTest(outcome=expected):
                def action(record, done, outcome=outcome):
                    if isinstance(outcome, BaseException):
                        raise outcome
                    return outcome

                server, cert = self.h2_server(action)
                with self.assertRaises(TransportError):
                    self.transport(ca_bundle=cert).session("src").post(server.url("/x"), content=b"x")
                with self.assertRaisesRegex(AssertionError, expected):
                    server.close()
                self.assertEqual((server.leaked_threads, server.open_connections), (0, 0))

    def test_fixtures_tolerate_client_disconnects_and_shutdown(self):
        # Expected network events are not failures: a client that closes mid
        # request, one that never finishes the TLS handshake, and an idle
        # connection still open at close().
        scripted = ScriptedServer(lambda request, earlier: ScriptedServer.OK)
        self.addCleanup(scripted.close)
        h2, _ = self.h2_server(lambda record, done: "ok")
        clients = []
        for port, payload in ((scripted.port, b"GET /x HTTP/1.1\r\nHo"), (scripted.port, b""),
                              (h2.port, b"\x16\x03\x01"), (h2.port, b"")):
            client = socket.create_connection(("127.0.0.1", port))
            if payload:
                client.sendall(payload)
            clients.append(client)
        clients[0].close()
        clients[2].close()
        time.sleep(0.2)
        for server in (scripted, h2):
            server.close()  # raises if a handler recorded a failure
            self.assertEqual((server.leaked_threads, server.open_connections), (0, 0))
        for client in clients:
            client.close()

    # --- Finding 6 (Expect): automatic, caller-supplied and 417 ----------

    def test_caller_expect_header_is_refused(self):
        # Expect is a framing field: libcurl resends a body after a 417 to a
        # request that carried it. Callers may not supply it.
        for value in ("100-continue", ""):
            with self.subTest(value=value):
                with self.assertRaises(PolicyViolation) as caught:
                    self.transport().session("src").post(
                        self.a.url("/ok"), content=b"x", headers={"Expect": value})
                self.assertFalse(caught.exception.sent)
        with self.assertRaises(PolicyViolation):
            TransportProfile("custom", headers={"expect": "100-continue"})
        self.assertEqual(self.a.requests, [])

    def test_characterize_backend_drops_caller_expect(self):
        # Backend tripwire behind the refusal: curl_cffi blanks Expect even
        # when a header is passed to it directly, so the body goes once.
        from curl_cffi import requests as curl_requests

        with curl_requests.Session(trust_env=False) as backend:
            backend.post(self.a.url("/ok"), data=b"y" * 2048,
                         headers={"Expect": "100-continue"})
        self.assertEqual(len(self.a.requests), 1)
        self.assertNotIn("expect", self.a.requests[0]["headers"])

    def test_unsolicited_417_is_returned_without_a_resend(self):
        # Without Expect on the wire, a 417 is an ordinary final response.
        def respond(request, earlier):
            return b"HTTP/1.1 417 Expectation Failed\r\nContent-Length: 0\r\n\r\n"

        server = ScriptedServer(respond)
        self.addCleanup(server.close)
        response = self.transport().session("src").post(server.url("/upload"),
                                                        content=b"z" * 1_100_000)
        server.close()
        self.assertEqual(response.status, 417)
        self.assertEqual([(r["conn"], len(r["body"])) for r in server.requests],
                         [(0, 1_100_000)])


class ProxyRouteTests(unittest.TestCase):
    def setUp(self):
        self.a = OriginServer("a")
        self.b = OriginServer("b")
        self.names = {"origin-a.test": "127.0.0.1", "origin-b.test": "127.0.0.1"}

    def tearDown(self):
        self.a.close()
        self.b.close()

    def transport(self, route, **policy):
        t = Transport(
            TransportPolicy(route=route, allowed_schemes=HTTP, **policy),
            rate_limiter=fast_limiter(),
        )
        self.addCleanup(t.close)
        return t

    def socks(self, mode="relay"):
        proxy = Socks5Proxy(self.names, mode=mode)
        self.addCleanup(proxy.close)
        return proxy

    def test_socks5h_resolves_names_at_the_proxy(self):
        proxy = self.socks()
        response = self.transport(Route.proxy(proxy.url)).session("src").get(
            self.a.url("/ok", host="origin-a.test")
        )
        self.assertEqual(response.text(), "ok:a")
        # The proxy received the name, so the client did not resolve it.
        self.assertEqual(proxy.connections, [{"kind": "domain", "host": "origin-a.test", "port": self.a.port}])

    def test_no_proxy_environment_cannot_bypass_required_proxy(self):
        proxy = self.socks()
        with proxy_environment(no_proxy="*"):
            self.transport(Route.proxy(proxy.url)).session("src").get(
                self.a.url("/ok", host="origin-a.test")
            )
        self.assertEqual(len(proxy.connections), 1)

    def test_unavailable_proxy_fails_closed(self):
        route = Route.proxy(f"socks5h://127.0.0.1:{unused_port()}")
        with self.assertRaises(RouteUnavailable):
            self.transport(route, allow_private_destinations=True).session("src").get(
                self.a.url("/ok")
            )
        self.assertEqual(self.a.requests, [], "no direct connection may be made")

    def test_proxy_failing_during_request_fails_closed_without_retry(self):
        proxy = self.socks(mode="drop")
        with self.assertRaises(TransportError):
            self.transport(Route.proxy(proxy.url)).session("src").get(
                self.a.url("/ok", host="origin-a.test")
            )
        self.assertEqual(self.a.requests, [], "no direct connection may be made")
        self.assertEqual(len(proxy.connections), 1, "the transport must not retry")

    def test_redirects_stay_on_the_proxy_route(self):
        proxy = self.socks()
        target = self.b.url("/ok", host="origin-b.test")
        response = self.transport(Route.proxy(proxy.url)).session("src").get(
            self.a.url(f"/redirect?to={target}", host="origin-a.test")
        )
        self.assertEqual(response.text(), "ok:b")
        self.assertEqual([c["host"] for c in proxy.connections], ["origin-a.test", "origin-b.test"])

    def test_redirect_to_private_literal_blocked_on_proxy_route(self):
        proxy = self.socks()
        target = self.b.url("/ok")  # 127.0.0.1 literal
        with self.assertRaises(PolicyViolation):
            self.transport(Route.proxy(proxy.url)).session("src").get(
                self.a.url(f"/redirect?to={target}", host="origin-a.test")
            )
        self.assertEqual(self.b.requests, [])
        self.assertEqual(len(proxy.connections), 1)

    def test_http_proxy_receives_names_not_addresses(self):
        proxy = HttpProxy(self.names)
        self.addCleanup(proxy.close)
        response = self.transport(Route.proxy(proxy.url)).session("src").get(
            self.a.url("/ok", host="origin-a.test")
        )
        self.assertEqual(response.text(), "ok:a")
        self.assertEqual(proxy.connections[0]["host"], "origin-a.test")

    def test_preflight(self):
        proxy = self.socks()
        t = self.transport(Route.proxy(proxy.url))
        t.preflight(self.a.url("/ok", host="origin-a.test"), expect=lambda r: r.text() == "ok:a")
        with self.assertRaises(RouteUnavailable):
            t.preflight(self.a.url("/ok", host="origin-a.test"), expect=lambda r: False)
        dead = self.transport(Route.proxy(f"socks5h://127.0.0.1:{unused_port()}"))
        with self.assertRaises(RouteUnavailable):
            dead.preflight(self.a.url("/ok", host="origin-a.test"), expect=lambda r: True)
        with self.assertRaises(TypeError, msg="an expectation is required"):
            t.preflight(self.a.url("/ok", host="origin-a.test"))


if __name__ == "__main__":
    unittest.main()
