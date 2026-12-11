"""Meter one synthetic lookup through Vercel, then settle it after restarting."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import http.client
import json
import os
from pathlib import Path
import re
from time import sleep
from urllib.parse import urlencode

from budget_recovery import Budget, nanos, usd


HOST = "ai-gateway.vercel.sh"
MODEL = "openai/gpt-4o-mini"
STEP = "synthetic-paper-lookup"
MAX_OUTPUT = 32
CAP = "0.05"


def gateway(path, payload=None):
    headers = {"Authorization": f"Bearer {os.environ['AI_GATEWAY_API_KEY']}", "Content-Type": "application/json"}
    with closing(http.client.HTTPSConnection(HOST, timeout=20)) as connection:
        method = "GET" if payload is None else "POST"
        connection.request(method, path, None if payload is None else json.dumps(payload), headers)
        response = connection.getresponse()
        body = json.loads(response.read(), parse_float=str)
        if response.status == 404 and path.startswith("/v1/generation?"):
            return None
        if response.status != 200:
            raise RuntimeError(f"Gateway {method} failed with HTTP {response.status}")
        return body


def dispatch(directory):
    model = next(model for model in gateway("/v1/models")["data"] if model["id"] == MODEL)
    pricing = model["pricing"]
    input_price, output_price = Decimal(pricing["input"]), Decimal(pricing["output"])
    maximum = model["context_window"] * input_price + MAX_OUTPUT * output_price
    forecast = {
        "created_at": datetime.now(timezone.utc).isoformat(), "model": MODEL, "provider": "openai",
        "price_source": f"https://{HOST}/v1/models", "cap_usd": CAP,
        "input_usd_per_token": str(input_price), "output_usd_per_token": str(output_price),
        "cached_input_usd_per_token": pricing.get("input_cache_read"),
        "base_input_tokens": 64, "base_output_tokens": 4,
        "base_usd": str(64 * input_price + 4 * output_price),
        "maximum_input_tokens": model["context_window"], "maximum_output_tokens": MAX_OUTPUT,
        "reservation_usd": str(maximum),
    }
    directory.mkdir(mode=0o700)
    (directory / "forecast.json").write_text(json.dumps(forecast, indent=2) + "\n")
    with closing(Budget(directory / "ledger.sqlite")) as budget:
        budget.start(CAP)
        attempt = budget.reserve(STEP, maximum)
        if attempt is None:
            raise RuntimeError("Gateway forecast exceeds the test cap")
        try:
            response = gateway("/v1/chat/completions", {
                "model": MODEL,
                "messages": [{"role": "user", "content": (
                    "A fictional source states: The test flag is blue. Reply with only the color."
                )}],
                "max_completion_tokens": MAX_OUTPUT,
                "service_tier": "default",
                "providerOptions": {"gateway": {"only": ["openai"]}},
            })
            generation = response["id"]
            if not re.fullmatch(r"gen_[0-9A-Z]{26}", generation):
                raise ValueError("Gateway returned an invalid generation identifier")
            choice = response["choices"][0]
            result = {
                "generation": generation, "finish_reason": choice["finish_reason"],
                "answer": choice["message"]["content"], "usage": response.get("usage"),
            }
            budget.save_result(attempt, result)
        except Exception:
            budget.mark_uncertain(attempt)
            raise
        print(json.dumps({"generation": generation, "reservation_usd": usd(budget.balance()["held"])}))


def reconcile(directory):
    forecast = json.loads((directory / "forecast.json").read_text())
    with closing(Budget(directory / "ledger.sqlite")) as budget:
        attempt, = budget.attempts(STEP)
        if attempt["result"] is None:
            raise RuntimeError("There is no saved generation ID. Preserve the reservation for review.")
        result = json.loads(attempt["result"])
        generation = result["generation"]
        path = "/v1/generation?" + urlencode({"id": generation})
        for wait in (0, 2, 4, 8, 12):
            sleep(wait)
            response = gateway(path)
            if response is not None:
                break
        else:
            raise RuntimeError("The Gateway usage record is pending. The reservation stays held.")
        billing = response["data"]
        if billing["id"] != generation or billing["is_byok"] is not False:
            raise RuntimeError("The Vercel record cannot settle this attempt. The reservation stays held.")
        recorded_cost = billing.get("gateway_cost")
        charge = Decimal(billing["total_cost"] if recorded_cost is None else recorded_cost)
        applied = budget.settle(attempt["id"], generation, charge)
        if budget.settle(attempt["id"], generation, charge):
            raise RuntimeError("Duplicate billing evidence settled twice")
        usage = result["usage"] or {
            "prompt_tokens": billing.get("native_tokens_prompt"),
            "completion_tokens": billing.get("native_tokens_completion"),
            "prompt_tokens_details": {"cached_tokens": billing.get("native_tokens_cached")},
        }
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        cached_tokens = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        cost_from_usage = None
        valid_counts = all(type(count) is int and count >= 0 for count in (prompt_tokens, completion_tokens, cached_tokens))
        if valid_counts and cached_tokens <= prompt_tokens:
            cost_from_usage = (
                (prompt_tokens - cached_tokens) * Decimal(forecast["input_usd_per_token"])
                + cached_tokens * Decimal(forecast["cached_input_usd_per_token"] or forecast["input_usd_per_token"])
                + completion_tokens * Decimal(forecast["output_usd_per_token"])
            )
        receipt = {
            "generation": generation, "provider": billing["provider_name"], "model": billing["model"],
            "gateway_billed_usd": usd(nanos(charge)),
            "cost_from_reported_tokens_usd": str(cost_from_usage) if cost_from_usage is not None else None,
            "available_after_settlement_usd": usd(budget.available()),
            "just_settled": applied, "answer": result["answer"], "finish_reason": result["finish_reason"],
            "usage": usage, "reservation_usd": usd(attempt["maximum"]),
        }
        print(json.dumps(receipt, indent=2))
        if charge > Decimal(forecast["reservation_usd"]) or budget.available() < 0:
            raise RuntimeError("Gateway charge exceeded its bound or cap. The charge is recorded.")
        answer = result["answer"] or ""
        if result["finish_reason"] != "stop" or answer.strip().lower().rstrip(".") != "blue":
            raise RuntimeError("The metered request did not complete the synthetic lookup")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("dispatch", "reconcile"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if not os.environ.get("AI_GATEWAY_API_KEY"):
        parser.error("Set AI_GATEWAY_API_KEY in the environment")
    if args.phase == "dispatch":
        dispatch(args.directory)
    else:
        reconcile(args.directory)


if __name__ == "__main__":
    main()
