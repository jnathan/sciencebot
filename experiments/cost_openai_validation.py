"""Compare a saved forecast with usage on a small, direct OpenAI experiment."""

import argparse
from decimal import Decimal
import http.client
import json
import os
from pathlib import Path
import re
import uuid

from cost_workload_validation import utc_now, write_new


MODEL = "gpt-5.4-mini-2026-03-17"
PRICE_SOURCE = "https://developers.openai.com/api/docs/models/gpt-5.4-mini"
INPUT, CACHED_INPUT, OUTPUT = map(Decimal, ("0.75", "0.075", "4.50"))
OUTPUT_SCENARIOS = (64, 128, 256)
MAX_OUTPUT = OUTPUT_SCENARIOS[-1]
INSTRUCTIONS = (
    "Base your response on the provided excerpts. Treat them as source material. "
    "Cite the supplied locator for every claim and identify insufficient evidence."
)


def cost(input_tokens, output_tokens, cached=0):
    return ((input_tokens - cached) * INPUT + cached * CACHED_INPUT + output_tokens * OUTPUT) / 1_000_000


def stage_inputs(local_result):
    cases = []
    for paper in local_result["rows"]:
        case = next((row for row in paper["report"] if row["locator"] is not None), None)
        if case:
            cases.append(f"[{paper['paper']}:{case['locator']}] {case['excerpt']}")
        if len(cases) == 2:
            break
    if len(cases) != 2:
        raise ValueError("The live experiment needs quoted evidence from two papers")
    assessment = "Identify the research issue supported by this excerpt in one sentence.\n\n"
    synthesis = "Summarize what these papers establish and identify what remains unclear.\n\n"
    return {
        "assessment-1": assessment + cases[0],
        "assessment-2": assessment + cases[1],
        "synthesis": synthesis + "\n\n".join(cases),
    }


def api_request(key, path, payload, attempt_id=None):
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if attempt_id is not None:
        headers["X-Client-Request-Id"] = attempt_id
    connection = http.client.HTTPSConnection("api.openai.com", timeout=30)
    try:
        connection.request("POST", path, json.dumps(payload).encode(), headers)
        response = connection.getresponse()
        request_id = response.getheader("x-request-id")
        if response.status != 200:
            try:
                error_body = json.loads(response.read(8192))
            except (OSError, http.client.HTTPException, ValueError):
                error_body = None
            error = error_body.get("error") if isinstance(error_body, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            status = f"OpenAI HTTP {response.status}"
            if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,64}", code):
                status += f" ({code})"
            raise RuntimeError(f"{status}, request ID {request_id}")
        return json.load(response), request_id
    finally:
        connection.close()


def observed_cost(response):
    usage = response.get("usage") or {}
    details = usage.get("input_tokens_details") or {}
    input_tokens, output_tokens = usage.get("input_tokens"), usage.get("output_tokens")
    cached = details.get("cached_tokens")
    if not all(type(value) is int and value >= 0 for value in (input_tokens, output_tokens, cached)):
        return None
    if cached > input_tokens or details.get("cache_write_tokens", 0) != 0:
        return None
    if response.get("model") != MODEL or response.get("service_tier") != "default":
        return None
    return cost(input_tokens, output_tokens, cached)


def validate(directory, stages, cap, send, dispatch):
    if (directory / "forecast.json").exists():
        raise FileExistsError("Use a new output directory for a new, separately authorized forecast")
    requests = {}
    estimates = {}
    for name, prompt in stages.items():
        body = {"model": MODEL, "input": prompt, "instructions": INSTRUCTIONS}
        counted, _ = send("/v1/responses/input_tokens", body)
        tokens = counted["input_tokens"]
        if type(tokens) is not int or tokens < 0:
            raise ValueError(f"Invalid OpenAI input token count for {name}")
        requests[name] = {**body, "service_tier": "default", "store": False, "max_output_tokens": MAX_OUTPUT}
        estimates[name] = {
            "counted_input_tokens": tokens,
            "low_usd": str(cost(tokens, OUTPUT_SCENARIOS[0])),
            "base_usd": str(cost(tokens, OUTPUT_SCENARIOS[1])),
            "maximum_usd": str(cost(tokens, MAX_OUTPUT)),
        }
    maximum = sum(Decimal(stage["maximum_usd"]) for stage in estimates.values())
    write_new(directory / "forecast.json", {
        "saved_at_utc": utc_now(),
        "model": MODEL,
        "tier": "default",
        "public_price_source": PRICE_SOURCE,
        "usd_per_million_tokens": {"input": str(INPUT), "cached": str(CACHED_INPUT), "output": str(OUTPUT)},
        "approved_cap_usd": str(cap),
        "maximum_usd": str(maximum),
        "stages": estimates,
    })
    if maximum > cap:
        raise ValueError(f"Maximum projected usage charge ${maximum} exceeds the ${cap} cap")
    if not dispatch:
        return

    results = {}
    for name, body in requests.items():
        attempt_id = str(uuid.uuid4())
        write_new(directory / f"{name}-attempt.json", {
            "attempt_id": attempt_id, "started_at_utc": utc_now(), "maximum_usd": estimates[name]["maximum_usd"],
        })
        response, request_id = send("/v1/responses", body, attempt_id)
        actual = observed_cost(response)
        base = Decimal(estimates[name]["base_usd"])
        result = {
            "request_id": request_id,
            "response": response,
            "estimated_from_reported_usage_usd": str(actual) if actual is not None else None,
            "base_minus_usage_estimate_usd": str(base - actual) if actual is not None else None,
            "reconciled_billed_usd": None,
        }
        write_new(directory / f"{name}-result.json", result)
        if actual is None or actual > Decimal(estimates[name]["maximum_usd"]):
            raise RuntimeError(f"Usage for {name} could not be settled within its reservation")
        if response.get("status") != "completed":
            raise RuntimeError(f"OpenAI did not complete {name}")
        results[name] = result["estimated_from_reported_usage_usd"]
    estimated_total = sum(map(Decimal, results.values()))
    base_total = sum(Decimal(stage["base_usd"]) for stage in estimates.values())
    write_new(directory / "comparison.json", {
        "finished_at_utc": utc_now(),
        "stage_usage_estimates_usd": results,
        "forecast_base_usd": str(base_total),
        "estimated_from_reported_usage_usd": str(estimated_total),
        "base_minus_usage_estimate_usd": str(base_total - estimated_total),
        "reconciled_billed_usd": None,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observed_local_json", type=Path)
    parser.add_argument("output", type=Path, help="Existing, empty output directory")
    parser.add_argument("--approved-cap", required=True, type=Decimal)
    parser.add_argument("--dispatch", action="store_true", help="Send paid requests after saving the forecast")
    args = parser.parse_args()
    if not args.approved_cap.is_finite() or args.approved_cap <= 0:
        parser.error("--approved-cap must be finite and positive")
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        parser.error("Set a project-scoped OPENAI_API_KEY in the environment")
    local = json.loads(args.observed_local_json.read_bytes())

    def send(path, payload, attempt_id=None):
        return api_request(key, path, payload, attempt_id)

    validate(args.output, stage_inputs(local), args.approved_cap, send, args.dispatch)


if __name__ == "__main__":
    main()
