"""Acceptance tests against controlled local endpoints.

These exercise the network policy with real sockets: route selection,
proxy-side DNS, environment proxy bypasses, fail-closed behaviour when the
proxy fails, redirect checks, credential scoping, deadlines and size limits.
See docs/research.md#shared-transport-verification.
"""

import os
import shutil
import ssl
import subprocess
import tempfile
import unittest
from contextlib import contextmanager

from sciencebot.transport import (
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
    UpstreamError,
)

from .servers import HttpProxy, OriginServer, Socks5Proxy, unused_port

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
    """An HTTPS origin with a self-signed certificate (skips if openssl is missing)."""
    if shutil.which("openssl") is None:
        test.skipTest("openssl not available")
    directory = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, directory)
    cert, key = os.path.join(directory, "cert.pem"), os.path.join(directory, "key.pem")
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=127.0.0.1", "-keyout", key, "-out", cert],
        check=True, capture_output=True,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server = OriginServer("tls", tls_context=context)
    test.addCleanup(server.close)
    return server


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
        server = self_signed_server(self)
        with self.assertRaises(UpstreamError):
            self.transport().session("src").get(server.url("/ok"))
        self.assertEqual(server.requests, [], "no request may be sent over unverified TLS")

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
        with self.assertRaises(UpstreamError):
            self.transport(read_inactivity_timeout=1, deadline=30).session("src").get(
                self.a.url("/stall?s=4")
            )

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
            dead.preflight(self.a.url("/ok", host="origin-a.test"))


if __name__ == "__main__":
    unittest.main()
