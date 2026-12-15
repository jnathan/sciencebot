"""Local tests for the gateway streaming probe. No network beyond loopback."""

from contextlib import closing
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest

from budget_recovery import Budget
import gateway_streaming_probe as probe


GENS = [f"gen_01ABCDEFGHJKMNPQRSTVWXYZ{n:02d}" for n in range(10)]


class FakeGateway(BaseHTTPRequestHandler):
    seen = []
    issued = []

    def log_message(self, *args):
        pass

    def _json(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        FakeGateway.seen.append(("GET", self.path, self.headers.get("Authorization")))
        if self.path == "/v1/models":
            price = {"input": "0.0000001", "output": "0.0000004"}
            self._json(200, {"data": [{"id": "openai/fast", "pricing": price},
                                      {"id": "openai/think", "pricing": price}]})
        elif self.path.startswith("/v1/generation?id=") and self.path[18:] in FakeGateway.issued:
            self._json(200, {"data": {"id": self.path[18:], "total_cost": "0.0000123", "is_byok": False,
                                      "model": "fast", "tokens_prompt": 12, "secret_note": "x"}})
        else:
            self._json(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeGateway.seen.append(("POST", self.path, body))
        GEN = GENS[len(FakeGateway.issued)]
        FakeGateway.issued.append(GEN)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunks = [
            ": keepalive",
            "",
            "data: " + json.dumps({"id": GEN, "choices": [{"delta": {"role": "assistant"}}]}),
            "",
            "data: " + json.dumps({"id": GEN, "choices": [{"delta": {"reasoning": "hmm"}}]}),
            "",
            "data: " + json.dumps({"id": GEN, "choices": [{"delta": {"content": "blue"}}]}),
            "",
            "data: " + json.dumps({"id": GEN, "choices": [{"delta": {}, "finish_reason": "stop"}]}),
            "",
            "data: " + json.dumps({"id": GEN, "choices": [], "usage": {"prompt_tokens": 12}}),
            "",
            "data: [DONE]",
            "",
        ]
        for line in chunks:
            self.wfile.write((line + "\n").encode())
            self.wfile.flush()


class ProbeTests(unittest.TestCase):
    def setUp(self):
        FakeGateway.seen = []
        FakeGateway.issued = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeGateway)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        port = self.server.server_address[1]
        self.gateway = probe.Gateway(
            "synthetic-key", lambda timeout: http.client.HTTPConnection("127.0.0.1", port, timeout=timeout))
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def test_stream_summary_answers_the_questions(self):
        record = self.gateway.stream({"stream": True}, 5)
        summary = probe.summarize(record)
        self.assertEqual(summary["ended"], "done")
        self.assertTrue(summary["id_in_first_data_chunk"])
        self.assertTrue(summary["id_matches_generation_format"])
        self.assertTrue(summary["ids_consistent"])
        self.assertEqual(summary["comment_lines_before_content"], 1)
        self.assertIsNotNone(summary["first_reasoning_seconds"])
        self.assertTrue(summary["usage_in_last_data_chunk"])
        self.assertEqual(summary["finish_reason"], "stop")
        self.assertEqual(summary["text"], "blue")

    def test_abort_stops_after_first_content(self):
        summary = probe.summarize(self.gateway.stream({"stream": True}, 5, abort_after_content=True))
        self.assertEqual(summary["ended"], "aborted")
        self.assertEqual(summary["usage_chunks"], 0)
        self.assertEqual(summary["first_id"], GENS[0])

    def test_run_reserves_settles_and_never_writes_the_key(self):
        directory = Path(self.tmp.name) / "run"
        observations = probe.run(self.gateway, directory, {"fast": "openai/fast", "reasoning": "openai/think"},
                                 "0.25", sleep=lambda seconds: None)
        self.assertEqual(set(observations["probes"]), {"fast", "reasoning", "long_reasoning", "abort"})
        for entry, generation in zip(observations["probes"].values(), GENS):
            self.assertEqual(entry["billing"]["id"], generation)
            self.assertNotIn("secret_note", entry["billing"])
        posts = [body for method, _, body in FakeGateway.seen if method == "POST"]
        self.assertTrue(all(body["providerOptions"] == {"gateway": {"only": ["openai"]}} for body in posts))
        self.assertEqual(posts[1]["reasoning_effort"], "high")
        self.assertTrue(all(body["stream_options"] == {"include_usage": True} for body in posts))
        for path in directory.iterdir():
            self.assertNotIn(b"synthetic-key", path.read_bytes())
        with closing(Budget(directory / "ledger.sqlite")) as budget:
            balance = budget.balance()
            self.assertEqual((balance["settled"], balance["reserved"], balance["held"]), (4 * 12300, 0, 0))

    def test_reservation_beyond_cap_skips_the_probe(self):
        directory = Path(self.tmp.name) / "tiny"
        observations = probe.run(self.gateway, directory, {"fast": "openai/fast", "reasoning": "openai/think"},
                                 "0.0000001", names=("fast",), sleep=lambda seconds: None)
        self.assertIn("skipped", observations["probes"]["fast"])
        self.assertFalse(any(method == "POST" for method, _, _ in FakeGateway.seen))

    def test_missing_price_refuses_before_any_request(self):
        with self.assertRaises(RuntimeError):
            probe.run(self.gateway, Path(self.tmp.name) / "x", {"fast": "openai/unknown", "reasoning": "openai/think"},
                      "0.25", sleep=lambda seconds: None)
        self.assertFalse(any(method == "POST" for method, _, _ in FakeGateway.seen))


if __name__ == "__main__":
    unittest.main()
