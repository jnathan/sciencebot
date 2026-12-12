"""Unit tests for policy, credentials and rate limiting (no network)."""

import math
import os
import ssl
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import certifi
from curl_cffi.requests.exceptions import RequestException

from sciencebot.transport import policy as policy_module
from sciencebot.transport import (
    Credential,
    CredentialStore,
    DeadlineExceeded,
    PolicyViolation,
    RateLimiter,
    Response,
    Route,
    Transport,
    TransportError,
    TransportPolicy,
    TransportProfile,
    origin_of,
)
from sciencebot.transport.credentials import (
    merge_headers,
    reject_sensitive_headers,
    validate_public_headers,
)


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

    def test_policy_repr_omits_proxy_credentials(self):
        policy = TransportPolicy(route=Route.proxy("socks5h://user:secret-marker@proxy.example:1080"))
        self.assertNotIn("secret-marker", repr(policy))
        self.assertNotIn("secret-marker", repr(policy.route))

    def test_invalid_proxy_ports_are_refused(self):
        for url in ("socks5h://127.0.0.1:99999", "socks5h://127.0.0.1:0", "socks5h://:1080"):
            with self.subTest(url=url), self.assertRaises(PolicyViolation):
                TransportPolicy(route=Route.proxy(url)).validate()

    def test_time_budgets_must_be_finite_and_at_least_a_millisecond(self):
        route = Route.proxy("socks5h://127.0.0.1:1080")
        for name in ("connect_timeout", "read_inactivity_timeout", "deadline"):
            for value in (0, 0.0005, math.inf, math.nan, -1):
                with self.subTest(name=name, value=value), self.assertRaises(PolicyViolation):
                    TransportPolicy(route=route, **{name: value}).validate()

    def test_malformed_proxy_host_is_a_policy_violation(self):
        for url in ("socks5h://[bad:1080", "socks5h://[::1:1080"):
            with self.subTest(url=url), self.assertRaises(PolicyViolation):
                TransportPolicy(route=Route.proxy(url)).validate()

    def test_default_ca_never_follows_environment(self):
        # The auditor's case: compiled CA file absent, SSL_CERT_FILE set.
        with tempfile.NamedTemporaryFile(suffix=".pem") as env_ca:
            fake = ssl.DefaultVerifyPaths(
                cafile=env_ca.name, capath=None,
                openssl_cafile_env="SSL_CERT_FILE", openssl_cafile="/nonexistent/cert.pem",
                openssl_capath_env="SSL_CERT_DIR", openssl_capath="/nonexistent/certs",
            )
            with mock.patch.dict(os.environ, {"SSL_CERT_FILE": env_ca.name}), mock.patch.object(
                policy_module.ssl, "get_default_verify_paths", return_value=fake
            ):
                self.assertEqual(policy_module.default_ca_bundle(), certifi.where())

    def test_default_ca_uses_compiled_file_when_present(self):
        with tempfile.NamedTemporaryFile(suffix=".pem") as compiled, tempfile.NamedTemporaryFile(
            suffix=".pem"
        ) as env_ca:
            fake = ssl.DefaultVerifyPaths(
                cafile=env_ca.name, capath=None,
                openssl_cafile_env="SSL_CERT_FILE", openssl_cafile=compiled.name,
                openssl_capath_env="SSL_CERT_DIR", openssl_capath="/nonexistent/certs",
            )
            with mock.patch.dict(os.environ, {"SSL_CERT_FILE": env_ca.name}), mock.patch.object(
                policy_module.ssl, "get_default_verify_paths", return_value=fake
            ):
                self.assertEqual(policy_module.default_ca_bundle(), compiled.name)

    def test_missing_ca_bundle_file_is_refused(self):
        with self.assertRaises(PolicyViolation):
            TransportPolicy(
                route=Route.proxy("socks5h://127.0.0.1:1080"), ca_bundle="/nonexistent/ca.pem"
            ).validate()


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

    def test_malformed_urls_raise_policy_violation(self):
        for url in ("https://example.org:99999/", "https://example.org:0/", "https:///path", "https://[::1/"):
            with self.subTest(url=url):
                with self.assertRaises(PolicyViolation):
                    origin_of(url)
                with self.assertRaises(PolicyViolation):
                    self.policy.check_destination(url)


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

    def test_header_syntax_and_reserved_fields(self):
        for headers in (
            {"X-A": "ok\r\nInjected: 1"},
            {"X-A": "nul\x00"},
            {"Bad Name": "v"},
            {"Host": "other.example"},
            {"content-length": "5"},
            {"Transfer-Encoding": "chunked"},
        ):
            with self.subTest(headers=headers), self.assertRaises(PolicyViolation):
                validate_public_headers(headers)
        validate_public_headers({"Accept": "text/html", "X-Tab": "a\tb"})

    def test_profiles_may_not_carry_credentials_or_invalid_headers(self):
        for headers in ({"Cookie": "session=1"}, {"AUTHORIZATION": "Bearer x"}, {"X-A": "a\nb"}):
            with self.subTest(headers=headers), self.assertRaises(PolicyViolation):
                TransportProfile("custom", headers=headers)

    def test_forward_headers_must_be_declared(self):
        with self.assertRaises(ValueError):
            TransportProfile("custom", headers={"X-A": "1"}, forward_headers={"X-B"})
        profile = TransportProfile("custom", headers={"X-A": "1", "Accept": "a"}, forward_headers={"X-A"})
        self.assertEqual(profile.cross_origin_headers(), {"X-A": "1", "Accept": "a"})
        self.assertEqual(TransportProfile("p", headers={"X-A": "1"}).cross_origin_headers(), {})

    def test_profile_repr_omits_header_values(self):
        profile = TransportProfile("custom", headers={"X-Tenant": "secret-marker"})
        self.assertNotIn("secret-marker", repr(profile))

    def test_credential_header_syntax_is_checked(self):
        with self.assertRaises(PolicyViolation):
            Credential("https://api.example.org", {"Authorization": "Bearer x\r\nX-Evil: 1"})

    def test_duplicate_case_insensitive_names_are_refused(self):
        # The auditor's case: Accept and accept in one mapping made profile
        # equality disagree with the headers actually sent.
        duplicate = {"Accept": "A", "accept": "B"}
        with self.assertRaises(PolicyViolation):
            TransportProfile("custom", headers=duplicate)
        with self.assertRaises(PolicyViolation):
            validate_public_headers(duplicate)
        with self.assertRaises(PolicyViolation):
            Credential("https://api.example.org", {"Authorization": "a", "authorization": "b"})

    def test_merge_headers_is_case_insensitive(self):
        merged = merge_headers({"Accept": "a"}, {"accept": "b"}, None, {"X-K": "1"})
        self.assertEqual(merged, {"accept": "b", "X-K": "1"})

    def test_response_repr_omits_private_fields(self):
        response = Response(
            url="https://example.org/?token=secret-url",
            status=200,
            headers={"set-cookie": "secret-header"},
            content=b"secret-body",
        )
        text = repr(response)
        for marker in ("secret-url", "secret-header", "secret-body"):
            self.assertNotIn(marker, text)
        self.assertIn("200", text)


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

    def test_reservation_past_deadline_is_refused_without_waiting(self):
        now = [0.0]
        waits = []
        limiter = RateLimiter(min_interval=2.0, clock=lambda: now[0], sleep=waits.append)
        with limiter.slot("https://a.example/", deadline=10.0):
            pass
        with self.assertRaises(DeadlineExceeded) as caught:
            with limiter.slot("https://a.example/", deadline=1.0):
                self.fail("must not enter the slot")
        self.assertFalse(caught.exception.sent)
        self.assertEqual(waits, [])
        # The refused attempt did not consume a reservation.
        with limiter.slot("https://a.example/", deadline=10.0):
            pass
        self.assertEqual(waits, [2.0])

    def test_spacing_is_measured_from_actual_admission(self):
        # The auditor's case: interval 1 s and every sleep overruns by 1 s.
        # Admissions used to land at 0, 2, 2.
        now = [0.0]

        def overrunning_sleep(seconds):
            now[0] += seconds + 1.0

        limiter = RateLimiter(min_interval=1.0, clock=lambda: now[0], sleep=overrunning_sleep)
        admitted = []
        for _ in range(4):
            with limiter.slot("https://a.example/"):
                admitted.append(now[0])
        gaps = [b - a for a, b in zip(admitted, admitted[1:])]
        self.assertTrue(all(gap >= 1.0 for gap in gaps), admitted)

    def test_concurrent_admissions_are_spaced(self):
        limiter = RateLimiter(min_interval=0.2, max_concurrency=4)
        admitted = []
        lock = threading.Lock()

        def take():
            with limiter.slot("https://a.example/"):
                with lock:
                    admitted.append(limiter.clock())

        threads = [threading.Thread(target=take) for _ in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
            self.assertFalse(thread.is_alive(), "admission did not finish")
        self.assertEqual(len(admitted), 3)
        admitted.sort()
        gaps = [b - a for a, b in zip(admitted, admitted[1:])]
        self.assertTrue(all(gap >= 0.2 for gap in gaps), gaps)

    def test_admission_refused_when_sleep_overruns_the_deadline(self):
        # The auditor's case: interval 1 s, sleeps overrun by 1 s, so
        # admissions land at 0, 2, 4, 6; a deadline of 7.5 must not be met by
        # an admission at 8, and the refused turn must not advance pacing.
        now = [0.0]

        def overrunning_sleep(seconds):
            now[0] += seconds + 1.0

        limiter = RateLimiter(min_interval=1.0, clock=lambda: now[0], sleep=overrunning_sleep)
        for _ in range(4):
            with limiter.slot("https://a.example/"):
                pass
        self.assertEqual(now[0], 6.0)
        with self.assertRaises(DeadlineExceeded) as caught:
            with limiter.slot("https://a.example/", deadline=7.5):
                self.fail("admitted after the deadline")
        self.assertFalse(caught.exception.sent)
        self.assertEqual(now[0], 8.0)
        # No turn was consumed: the next request is admitted at once.
        with limiter.slot("https://a.example/"):
            self.assertEqual(now[0], 8.0)

    def test_idle_origin_state_is_evicted(self):
        limiter = RateLimiter(min_interval=0)
        for i in range(1000):
            with limiter.slot(f"https://o{i}.example/"):
                pass
        self.assertLessEqual(limiter.tracked_origins(), RateLimiter.SWEEP_ABOVE + 1)

    def test_unexpired_intervals_are_not_evicted(self):
        now = [0.0]
        waits = []

        def sleep(seconds):
            waits.append(seconds)
            now[0] += seconds

        limiter = RateLimiter(min_interval=100.0, clock=lambda: now[0], sleep=sleep)
        with limiter.slot("https://kept.example/"):
            pass
        for i in range(RateLimiter.SWEEP_ABOVE * 2):
            with limiter.slot(f"https://o{i}.example/"):
                pass
        with limiter.slot("https://kept.example/"):
            pass
        self.assertEqual(waits, [100.0], "the pending interval must survive sweeps")

    def test_held_or_awaited_origin_is_not_evicted(self):
        # Interval 0, so this origin's interval has always expired: only its
        # holder/waiter count can keep it. White-box: _join/_leave are the
        # bookkeeping slot() does around waiting for the origin lock.
        limiter = RateLimiter(min_interval=0)
        origin = origin_of("https://busy.example/")
        state = limiter._join(origin)
        state.lock.acquire()
        try:
            for i in range(RateLimiter.SWEEP_ABOVE * 2):
                with limiter.slot(f"https://o{i}.example/"):
                    pass
            self.assertIs(limiter._origins.get(origin), state, "evicted while held")
        finally:
            state.lock.release()
            limiter._leave(state)
        for i in range(RateLimiter.SWEEP_ABOVE * 2):
            with limiter.slot(f"https://p{i}.example/"):
                pass
        self.assertNotIn(origin, limiter._origins, "idle, expired state should be evicted")

    def test_waiter_on_busy_origin_is_admitted_after_sweeps(self):
        # Black-box: a thread waiting for an origin's turn completes normally
        # while sweeps run on other origins.
        limiter = RateLimiter(min_interval=0.3)
        origin = "https://busy.example/"
        with limiter.slot(origin):
            pass
        done = threading.Event()

        def wait_turn():
            with limiter.slot(origin):
                done.set()

        waiter = threading.Thread(target=wait_turn)
        waiter.start()
        for i in range(RateLimiter.SWEEP_ABOVE * 2):
            with limiter.slot(f"https://o{i}.example/"):
                pass
        waiter.join(5)
        self.assertTrue(done.is_set())

    def test_expired_deadline_is_refused(self):
        limiter = RateLimiter(min_interval=0, clock=lambda: 5.0)
        with self.assertRaises(DeadlineExceeded):
            with limiter.slot("https://a.example/", deadline=5.0):
                pass

    def test_slot_is_released_on_error(self):
        limiter = RateLimiter(min_interval=0, max_concurrency=1)
        with self.assertRaises(RuntimeError):
            with limiter.slot("https://a.example/"):
                raise RuntimeError
        done = threading.Event()

        def take():
            with limiter.slot("https://a.example/"):
                done.set()

        thread = threading.Thread(target=take)
        thread.start()
        thread.join(1)
        self.assertTrue(done.is_set())

    def test_invalid_intervals_are_refused(self):
        for kwargs in (
            {"min_interval": -1},
            {"min_interval": math.nan},
            {"per_origin_interval": {"https://a.example": -1}},
            {"per_origin_interval": {"https://a.example": math.inf}},
            {"max_concurrency": 0},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                RateLimiter(**kwargs)


class DeliveryClassificationTests(unittest.TestCase):
    """sent=False needs positive evidence: a code that fails before the request
    is written AND libcurl reporting zero request bytes for the transfer."""

    def session(self):
        t = Transport(
            TransportPolicy(
                route=Route.direct(), allow_direct=True,
                allowed_schemes=frozenset({"http", "https"}), allow_private_destinations=True,
            ),
            rate_limiter=RateLimiter(min_interval=0),
        )
        self.addCleanup(t.close)
        return t.session("src")

    def outcome(self, code, response):
        session = self.session()
        error = RequestException("synthetic", code, response)
        with mock.patch.object(session._curl, "request", side_effect=error):
            with self.assertRaises(TransportError) as caught:
                session.post("http://127.0.0.1:9/", content=b"x")
        return caught.exception.sent

    @staticmethod
    def measured(size):
        """A response populated by curl_cffi's error path: it carries the
        request object and the REQUEST_SIZE read from libcurl."""
        return SimpleNamespace(request_size=size, request=object())

    def test_proven_unsent(self):
        for code in (5, 6, 7, 35, 60, 97):
            with self.subTest(code=code):
                self.assertFalse(self.outcome(code, self.measured(0)))

    def test_bytes_written_means_sent_whatever_the_code(self):
        for code in (1, 5, 6, 7, 35, 60, 97):
            with self.subTest(code=code):
                self.assertTrue(self.outcome(code, self.measured(50)))

    def test_missing_evidence_means_sent(self):
        for response in (None, SimpleNamespace(), self.measured(None)):
            with self.subTest(response=response):
                self.assertTrue(self.outcome(7, response))

    def test_non_integer_zero_is_not_evidence(self):
        # The auditor's case: False == 0 in Python, so a bool passed as 0.
        for size in (False, 0.0):
            with self.subTest(size=size):
                self.assertTrue(self.outcome(7, self.measured(size)))

    def test_unpopulated_response_is_not_evidence(self):
        # curl_cffi's Response initializes request_size to 0. Without the
        # request object set on its error path, a 0 was never measured.
        self.assertTrue(self.outcome(7, SimpleNamespace(request_size=0)))
        self.assertTrue(self.outcome(7, SimpleNamespace(request_size=0, request=None)))

    def test_ambiguous_codes_mean_sent(self):
        for code in (1, 18, 23, 28, 52, 55, 56):
            with self.subTest(code=code):
                self.assertTrue(self.outcome(code, self.measured(0)))


if __name__ == "__main__":
    unittest.main()
