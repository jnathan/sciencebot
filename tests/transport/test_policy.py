"""Unit tests for policy, credentials and rate limiting (no network)."""

import unittest

from sciencebot.transport import (
    Credential,
    CredentialStore,
    PolicyViolation,
    RateLimiter,
    Route,
    Transport,
    TransportPolicy,
    origin_of,
)
from sciencebot.transport.credentials import reject_sensitive_headers


class RoutePolicyTests(unittest.TestCase):
    def test_direct_route_requires_explicit_permission(self):
        with self.assertRaises(PolicyViolation):
            Transport(TransportPolicy(route=Route.direct()))
        Transport(TransportPolicy(route=Route.direct(), allow_direct=True)).close()

    def test_proxy_with_local_dns_is_refused_by_default(self):
        for url in ("socks5://127.0.0.1:1080", "socks4://127.0.0.1:1080"):
            with self.subTest(url=url), self.assertRaises(PolicyViolation):
                TransportPolicy(route=Route.proxy(url)).validate()
        TransportPolicy(
            route=Route.proxy("socks5://127.0.0.1:1080"), allow_local_dns_with_proxy=True
        ).validate()

    def test_remote_dns_proxies_are_accepted(self):
        for url in ("socks5h://127.0.0.1:1080", "http://127.0.0.1:3128"):
            with self.subTest(url=url):
                TransportPolicy(route=Route.proxy(url)).validate()

    def test_unsupported_proxy_and_url_schemes_are_refused(self):
        with self.assertRaises(PolicyViolation):
            TransportPolicy(route=Route.proxy("ftp://127.0.0.1:21")).validate()
        with self.assertRaises(PolicyViolation):
            TransportPolicy(
                route=Route.direct(), allow_direct=True, allowed_schemes=frozenset({"file"})
            ).validate()

    def test_route_description_omits_proxy_credentials(self):
        route = Route.proxy("socks5h://user:secret@proxy.example:1080")
        self.assertNotIn("secret", route.describe())
        self.assertNotIn("user", route.describe())


class DestinationTests(unittest.TestCase):
    policy = TransportPolicy(route=Route.proxy("socks5h://127.0.0.1:1080"))

    def test_https_names_are_allowed(self):
        self.policy.check_destination("https://example.org/paper.pdf")

    def test_disallowed_schemes(self):
        for url in ("http://example.org/", "ftp://example.org/", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(PolicyViolation):
                self.policy.check_destination(url)

    def test_embedded_credentials_refused(self):
        with self.assertRaises(PolicyViolation):
            self.policy.check_destination("https://user:pw@example.org/")

    def test_https_to_http_downgrade_refused(self):
        policy = TransportPolicy(
            route=Route.proxy("socks5h://127.0.0.1:1080"),
            allowed_schemes=frozenset({"http", "https"}),
        )
        with self.assertRaises(PolicyViolation):
            policy.check_destination("http://example.org/", previous_url="https://example.org/")
        policy.check_destination("https://example.org/", previous_url="http://example.org/")

    def test_local_and_private_destinations_refused(self):
        for url in (
            "https://localhost/",
            "https://api.localhost/",
            "https://127.0.0.1/",
            "https://10.1.2.3/",
            "https://192.168.0.1/",
            "https://169.254.169.254/latest/meta-data",
            "https://[::1]/",
            "https://0.0.0.0/",
        ):
            with self.subTest(url=url), self.assertRaises(PolicyViolation):
                self.policy.check_destination(url)

    def test_origin_normalization(self):
        self.assertEqual(origin_of("HTTPS://Example.org/a?b"), "https://example.org:443")
        self.assertEqual(origin_of("http://example.org:8080/"), "http://example.org:8080")
        self.assertEqual(origin_of("https://[::1]/"), "https://[::1]:443")


class CredentialTests(unittest.TestCase):
    def test_credentials_bound_to_exact_origin(self):
        store = CredentialStore([Credential("https://api.example.org", {"Authorization": "Bearer t"})])
        self.assertEqual(store.headers_for("https://api.example.org/v1/x"), {"Authorization": "Bearer t"})
        self.assertEqual(store.headers_for("https://api.example.org:8443/"), {})
        self.assertEqual(store.headers_for("http://api.example.org/"), {})
        self.assertEqual(store.headers_for("https://evil.example.org/"), {})

    def test_caller_may_not_pass_credential_headers(self):
        for name in ("Authorization", "cookie", "X-Api-Key", "Proxy-Authorization"):
            with self.subTest(name=name), self.assertRaises(PolicyViolation):
                reject_sensitive_headers({name: "secret"})
        reject_sensitive_headers({"Accept": "text/html"})

    def test_repr_redacts_secrets(self):
        credential = Credential("https://api.example.org", {"Authorization": "Bearer secret"})
        self.assertNotIn("secret", repr(credential))


class RateLimiterTests(unittest.TestCase):
    def test_same_origin_requests_are_spaced(self):
        now = [0.0]
        waits = []

        def sleep(seconds):
            waits.append(seconds)
            now[0] += seconds

        limiter = RateLimiter(min_interval=2.0, clock=lambda: now[0], sleep=sleep)
        with limiter.slot("https://a.example/1"):
            pass
        with limiter.slot("https://a.example/2"):
            pass
        with limiter.slot("https://b.example/1"):
            pass
        self.assertEqual(waits, [2.0])

    def test_per_origin_interval_override(self):
        now = [0.0]
        waits = []
        limiter = RateLimiter(
            min_interval=1.0,
            per_origin_interval={"https://slow.example": 5.0},
            clock=lambda: now[0],
            sleep=waits.append,
        )
        with limiter.slot("https://slow.example/"):
            pass
        with limiter.slot("https://slow.example/"):
            pass
        self.assertEqual(waits, [5.0])


if __name__ == "__main__":
    unittest.main()
