"""Executable budget and recovery acceptance cases for Objective 4."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from budget_recovery import Budget, nanos
import cost_vercel_validation as vercel


class BudgetRecoveryTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory) / "ledger.sqlite"
        self.budget = self.enterContext(closing(Budget(self.path)))

    def baseline(self, release_unknown=False, retry_limit=0):
        self.budget.start("10", retry_limit)
        planning = self.budget.reserve("planning", "2")
        self.budget.settle(planning, "plan-charge", "2")
        self.assertIsNotNone(self.budget.reserve("other-work", "3"))
        timed_out = self.budget.reserve("lookup", "1", release_unknown=release_unknown)
        self.budget.mark_uncertain(timed_out)
        return timed_out

    def assert_available(self, expected, budget=None):
        self.assertEqual((budget or self.budget).available(), nanos(expected))

    def test_default_hold_and_zero_charge(self):
        attempt = self.baseline()
        self.assert_available("4")
        self.assertEqual(self.budget.balance()["held"], nanos("1"))
        self.budget.settle(attempt, "no-charge", "0")
        self.assert_available("5")

    def test_release_and_zero_charge(self):
        attempt = self.baseline(release_unknown=True)
        self.assert_available("5")
        self.assertEqual(self.budget.balance()["possible"], nanos("1"))
        self.budget.settle(attempt, "no-charge", "0")
        self.assert_available("5")
        self.assertEqual(self.budget.balance()["possible"], 0)

    def check_settlement(self, release_unknown):
        attempt = self.baseline(release_unknown=release_unknown)
        self.assertTrue(self.budget.settle(attempt, "invoice", "0.60"))
        self.assert_available("4.40")
        self.assertFalse(self.budget.settle(attempt, "invoice", "0.60"))
        self.assert_available("4.40")
        self.assertTrue(self.budget.settle(attempt, "corrected-invoice", "0.65"))
        self.assertFalse(self.budget.settle(attempt, "invoice", "0.60"))
        self.assertFalse(self.budget.settle(attempt, "corrected-invoice", "0.65"))
        self.assert_available("4.35")

    def test_settle_held_charge_once(self):
        self.check_settlement(False)

    def test_settle_released_charge_once(self):
        self.check_settlement(True)

    def check_parallel_reservation(self, release_unknown, remaining):
        self.baseline(release_unknown=release_unknown)
        ready = Barrier(2)

        def reserve(index):
            with closing(Budget(self.path)) as budget:
                ready.wait(timeout=5)
                return budget.reserve(f"parallel-{index}", "3")

        with ThreadPoolExecutor(max_workers=2) as pool:
            attempts = list(pool.map(reserve, range(2)))
        self.assertEqual(sum(result is not None for result in attempts), 1)
        self.assert_available(remaining)

    def test_concurrent_reservations_with_held_funds(self):
        self.check_parallel_reservation(False, "1")

    def test_concurrent_reservations_with_released_funds(self):
        self.check_parallel_reservation(True, "2")

    def test_raise_cap_with_held_funds(self):
        self.baseline()
        self.budget.set_cap("12")
        self.assert_available("6")

    def test_raise_cap_with_released_funds(self):
        self.baseline(release_unknown=True)
        self.budget.set_cap("12")
        self.assert_available("7")

    def test_overrun_survives_restart_and_resumes_after_increase(self):
        original = self.baseline(release_unknown=True)
        attempt = self.budget.reserve("completed", "5")
        self.budget.save_result(attempt, {"status": "completed"})
        self.budget.settle(attempt, "completed-charge", "5")
        self.budget.settle(original, "late-charge", "0.60")
        with closing(Budget(self.path)) as reopened:
            self.assertEqual(reopened.available(), -nanos("0.60"))
            self.assertIsNone(reopened.reserve("next", "0.01"))
            reopened.set_cap("12")
            self.assert_available("1.40", reopened)
            saved, = reopened.attempts("completed")
            self.assertEqual(json.loads(saved["result"]), {"status": "completed"})
            self.assertIsNotNone(reopened.reserve("next", "0.01"))

    def test_saved_result_with_missing_usage_keeps_hold(self):
        self.budget.start("10", retry_limit=1)
        attempt = self.budget.reserve("lookup", "3", release_unknown=True)
        self.budget.save_result(attempt, {"answer": "saved"})
        with closing(Budget(self.path)) as reopened:
            self.assert_available("7", reopened)
            saved, = reopened.attempts("lookup")
            self.assertEqual(json.loads(saved["result"]), {"answer": "saved"})
            self.assertIsNone(reopened.reserve("lookup", "3", recovery_failed=True))

    def test_crash_before_page_commit_keeps_previous_cursor(self):
        self.budget.save_page("start", "page-2", [{"paper": "first"}])
        commands = """
import os, sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None)
db.execute('BEGIN IMMEDIATE')
db.execute('INSERT INTO discovery_page VALUES (?, ?, ?)', ('page-2', 'page-3', '["unsaved"]'))
os._exit(23)
"""
        process = subprocess.run([sys.executable, "-c", commands, str(self.path)], check=False)
        self.assertEqual(process.returncode, 23)
        with closing(Budget(self.path)) as reopened:
            self.assertEqual(reopened.next_cursor(), "page-2")
            discovered = [{"paper": "second", "source": "example"}]
            reopened.save_page("page-2", None, discovered)
            reopened.save_page("page-2", None, discovered)
            self.assertIsNone(reopened.next_cursor())
            result, = reopened.db.execute("SELECT records FROM discovery_page WHERE cursor = 'page-2'").fetchone()
            self.assertEqual(json.loads(result), discovered)

    def test_unknown_price_creates_no_attempt(self):
        self.baseline()
        self.assertIsNone(self.budget.reserve("unpriced", None))
        self.assertEqual(self.budget.attempts("unpriced"), [])
        self.assert_available("4")

    def test_authorized_replacement_is_reserved_once_across_restart(self):
        self.baseline(retry_limit=1)
        self.assertIsNone(self.budget.reserve("lookup", "3"))
        replacement = self.budget.reserve("lookup", "3", recovery_failed=True)
        self.assertIsNotNone(replacement)
        self.assert_available("1")
        with closing(Budget(self.path)) as reopened:
            self.assertEqual(reopened.attempts("lookup")[-1]["id"], replacement)
            self.assertIsNone(reopened.reserve("lookup", "3", recovery_failed=True))

    def test_unauthorized_replacement_stays_pending(self):
        self.baseline()
        self.assertIsNone(self.budget.reserve("lookup", "3", recovery_failed=True))
        self.assert_available("4")

    def test_gateway_reconciles_saved_answer_without_original_usage(self):
        directory = self.path.parent / "gateway"
        generation = "gen_01ARZ3NDEKTSV4RRFFQ69G5FAV"
        models = {"data": [{
            "id": vercel.MODEL, "context_window": 128_000,
            "pricing": {"input": "0.00000015", "output": "0.0000006"},
        }]}
        completion = {
            "id": generation, "choices": [{"message": {"content": "Blue"}, "finish_reason": "stop"}],
        }
        billing = {"data": {
            "id": generation, "provider_name": "openai", "model": vercel.MODEL, "is_byok": False,
            "gateway_cost": "0.0000048", "native_tokens_prompt": 24, "native_tokens_completion": 2,
            "native_tokens_cached": 0,
        }}
        with patch.object(vercel, "gateway", side_effect=[models, completion]) as send:
            with redirect_stdout(StringIO()):
                vercel.dispatch(directory)
            self.assertEqual([call.args[0] for call in send.call_args_list], ["/v1/models", "/v1/chat/completions"])
        with closing(Budget(directory / "ledger.sqlite")) as reopened:
            self.assertEqual(reopened.balance()["held"], nanos("0.0192192"))
        with patch.object(vercel, "gateway", return_value=billing) as fetch, redirect_stdout(StringIO()) as output:
            vercel.reconcile(directory)
        fetch.assert_called_once_with(f"/v1/generation?id={generation}")
        receipt = json.loads(output.getvalue())
        self.assertEqual(receipt["gateway_billed_usd"], "0.0000048")
        self.assertEqual(Decimal(receipt["cost_from_reported_tokens_usd"]), Decimal("0.0000048"))
        self.assertEqual(receipt["available_after_settlement_usd"], "0.0499952")


if __name__ == "__main__":
    unittest.main()
