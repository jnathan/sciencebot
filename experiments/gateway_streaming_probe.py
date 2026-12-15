"""Characterize AI Gateway streaming before building the annotator client.

Answers five questions recorded in docs/decisions.md ("Operator interface and
annotator access"):
1. Does the generation ID arrive in the first streamed chunk?
2. Is anything sent while a reasoning model thinks (keepalives, reasoning)?
3. Does usage arrive in the final chunk?
4. Does /v1/generation cover streamed and aborted generations?
5. What is billed when the client aborts mid-stream?

Synthetic prompts only. Every request is reserved against a capped budget
ledger first. The key is read from AI_GATEWAY_API_KEY and never written.
"""

import argparse
from contextlib import closing
from decimal import Decimal
import http.client
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlencode

from budget_recovery import Budget, usd


HOST = "ai-gateway.vercel.sh"
GENERATION = re.compile(r"gen_[0-9A-Z]{26}")
FRAMING_TOKENS = 200  # bound for chat framing added to the serialized prompt
LOOKUP_WAITS = (0, 2, 4, 8, 16, 30)
BILLING_STRINGS = {"id", "model", "provider_name", "finish_reason", "origin"}

PROBES = {
    "fast": {
        "model": "fast", "max_tokens": 32, "read_timeout": 60, "abort": False,
        "prompt": "A fictional source states: The test flag is blue. Reply with only the color.",
    },
    "reasoning": {
        "model": "reasoning", "max_tokens": 6000, "read_timeout": 600, "abort": False,
        "effort": "high",
        "prompt": (
            "Fictional puzzle. Five synthetic labels A, B, C, D, E are placed in a row. "
            "B is somewhere left of D. C is not at either end. A is immediately right of E. "
            "D is not adjacent to C. E is at position 2. List every valid order, then "
            "reply with the number of valid orders on the last line."
        ),
    },
    "long_reasoning": {
        "model": "reasoning", "max_tokens": 40000, "read_timeout": 600, "abort": False,
        "effort": "high",
        "prompt": (
            "Synthetic exercise. Without code, count the permutations of 1 to 9 in which no two "
            "neighbouring entries differ by 1 and the first entry is smaller than the last. "
            "Derive the count two independent ways and check that they agree. "
            "Reply with only the final number."
        ),
    },
    "abort": {
        "model": "fast", "max_tokens": 1200, "read_timeout": 60, "abort": True,
        "prompt": "Write the integers from 1 to 400 separated by single spaces.",
    },
}


class Gateway:
    def __init__(self, key, connect=None):
        self._key = key
        self._connect = connect or (lambda timeout: http.client.HTTPSConnection(HOST, timeout=timeout))

    def _headers(self):
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}

    def get_json(self, path, timeout=30):
        with closing(self._connect(timeout)) as connection:
            connection.request("GET", path, headers=self._headers())
            response = connection.getresponse()
            body = response.read()
            try:
                return response.status, json.loads(body, parse_float=str)
            except ValueError:
                return response.status, None

    def stream(self, payload, read_timeout, abort_after_content=False, clock=time.monotonic):
        """Send one streamed completion and record when each line arrived."""
        connection = self._connect(read_timeout)
        started = clock()
        record = {"lines": []}
        try:
            connection.request("POST", "/v1/chat/completions", json.dumps(payload), self._headers())
            response = connection.getresponse()
            record["status"] = response.status
            record["response_seconds"] = round(clock() - started, 3)
            record["headers"] = {
                name.lower(): value for name, value in response.getheaders()
                if name.lower() not in ("set-cookie",)
            }
            if response.status != 200:
                record["error_body"] = response.read(4096).decode("utf-8", "replace")
                return record
            while True:
                raw = response.readline()
                if not raw:
                    record["ended"] = "eof"
                    break
                entry = classify(raw.decode("utf-8", "replace").rstrip("\r\n"))
                entry["t"] = round(clock() - started, 3)
                record["lines"].append(entry)
                if entry["kind"] == "done":
                    record["ended"] = "done"
                    break
                if abort_after_content and entry.get("content"):
                    record["ended"] = "aborted"
                    break
        except TimeoutError:
            record["ended"] = "read_timeout"
        except (OSError, http.client.HTTPException) as error:
            record["ended"] = f"error: {type(error).__name__}"
        finally:
            connection.close()
            record["closed_seconds"] = round(clock() - started, 3)
        return record


def classify(line):
    if line == "":
        return {"kind": "blank"}
    if line.startswith(":"):
        return {"kind": "comment", "text": line[:80]}
    if not line.startswith("data:"):
        return {"kind": "other", "text": line[:80]}
    data = line[5:].strip()
    if data == "[DONE]":
        return {"kind": "done"}
    try:
        chunk = json.loads(data, parse_float=str)
    except ValueError:
        return {"kind": "unparsed", "text": data[:80]}
    entry = {"kind": "data", "keys": sorted(chunk)}
    if isinstance(chunk.get("id"), str):
        entry["id"] = chunk["id"]
    if "error" in chunk:
        entry["error"] = chunk["error"]
    if chunk.get("usage"):
        entry["usage"] = chunk["usage"]
    for choice in chunk.get("choices") or []:
        delta = choice.get("delta") or {}
        entry.setdefault("delta_keys", sorted(set(delta)))
        if delta.get("content"):
            entry["content"] = entry.get("content", "") + delta["content"]
        if any(delta.get(name) for name in ("reasoning", "reasoning_content", "reasoning_details")):
            entry["reasoning"] = True
        if choice.get("finish_reason"):
            entry["finish_reason"] = choice["finish_reason"]
    return entry


def summarize(record):
    lines = record["lines"]
    times = [entry["t"] for entry in lines]
    data = [entry for entry in lines if entry["kind"] == "data"]
    ids = [entry["id"] for entry in data if "id" in entry]
    first = lambda key: next((entry["t"] for entry in lines if entry.get(key)), None)
    gaps = [later - earlier for earlier, later in zip([record.get("response_seconds", 0)] + times, times)]
    first_content = first("content")
    content_index = next((i for i, entry in enumerate(lines) if entry.get("content")), len(lines))
    return {
        "status": record.get("status"),
        "ended": record.get("ended"),
        "response_headers_seconds": record.get("response_seconds"),
        "first_line_seconds": times[0] if times else None,
        "id_in_first_data_chunk": bool(data) and "id" in data[0],
        "first_id": ids[0] if ids else None,
        "first_id_seconds": first("id"),
        "id_matches_generation_format": bool(ids) and GENERATION.fullmatch(ids[0]) is not None,
        "ids_consistent": len(set(ids)) <= 1,
        "first_reasoning_seconds": first("reasoning"),
        "first_content_seconds": first_content,
        "comment_lines": sum(entry["kind"] == "comment" for entry in lines),
        "comment_lines_before_content": sum(entry["kind"] == "comment" for entry in lines[:content_index]),
        "max_gap_seconds": round(max(gaps), 3) if gaps else None,
        "usage_chunks": sum("usage" in entry for entry in data),
        "usage_in_last_data_chunk": bool(data) and "usage" in data[-1],
        "usage": next((entry["usage"] for entry in reversed(data) if "usage" in entry), None),
        "finish_reason": next((entry["finish_reason"] for entry in data if "finish_reason" in entry), None),
        "delta_keys": sorted({key for entry in data for key in entry.get("delta_keys", [])}),
        "chunk_keys": sorted({key for entry in data for key in entry["keys"]}),
        "text": "".join(entry.get("content", "") for entry in data)[:400],
        "errors": [entry["error"] for entry in data if "error" in entry],
    }


def billing_fields(record):
    kept = {}
    for key, value in record.items():
        if isinstance(value, (bool, int)) or key in BILLING_STRINGS or (
            isinstance(value, str) and re.fullmatch(r"-?[0-9.]+(e-?[0-9]+)?", value)):
            kept[key] = value
    kept["all_keys"] = sorted(record)
    return kept


def lookup(gateway, generation, waits=LOOKUP_WAITS, sleep=time.sleep):
    path = "/v1/generation?" + urlencode({"id": generation})
    attempts = []
    for wait in waits:
        sleep(wait)
        status, body = gateway.get_json(path)
        attempts.append(status)
        if status == 200 and isinstance(body, dict) and isinstance(body.get("data"), dict):
            return attempts, body["data"]
    return attempts, None


def bound(prompt, max_tokens, pricing):
    input_bound = len(prompt.encode()) + FRAMING_TOKENS
    return input_bound * Decimal(pricing["input"]) + max_tokens * Decimal(pricing["output"])


def payload(probe, model, provider):
    body = {
        "model": model,
        "messages": [{"role": "user", "content": probe["prompt"]}],
        "max_completion_tokens": probe["max_tokens"],
        "stream": True,
        "stream_options": {"include_usage": True},
        "providerOptions": {"gateway": {"only": [provider]}},
    }
    if probe.get("effort"):
        body["reasoning_effort"] = probe["effort"]
    return body


def run(gateway, directory, models, cap, names=tuple(PROBES), sleep=time.sleep, clock=time.monotonic):
    status, catalogue = gateway.get_json("/v1/models")
    if status != 200:
        raise RuntimeError(f"Model listing failed with HTTP {status}")
    prices = {entry["id"]: entry.get("pricing") for entry in catalogue["data"]}
    for role, model in models.items():
        pricing = prices.get(model)
        if not pricing or "input" not in pricing or "output" not in pricing:
            raise RuntimeError(f"No verified price for the {role} model {model}")
    directory.mkdir(mode=0o700)
    observations = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "cap_usd": cap,
                    "models": models, "probes": {}}
    out = directory / "observations.json"
    with closing(Budget(directory / "ledger.sqlite")) as budget:
        budget.start(cap)
        for name in names:
            probe = PROBES[name]
            model = models[probe["model"]]
            maximum = bound(probe["prompt"], probe["max_tokens"], prices[model])
            attempt = budget.reserve(name, maximum)
            entry = observations["probes"][name] = {"model": model, "reservation_usd": str(maximum)}
            if attempt is None:
                entry["skipped"] = "reservation exceeds the remaining cap"
                continue
            record = gateway.stream(payload(probe, model, model.split("/")[0]), probe["read_timeout"],
                                    probe["abort"], clock)
            summary = entry["stream"] = summarize(record)
            entry["response_headers"] = record.get("headers")
            entry["error_body"] = record.get("error_body")
            entry["timeline"] = [{k: v for k, v in line.items() if k not in ("content", "usage")}
                                 for line in record["lines"][:400]]
            complete = summary["ended"] == "done" and summary["finish_reason"] is not None
            if complete:
                budget.save_result(attempt, {"text": summary["text"]})
            else:
                budget.mark_uncertain(attempt)
            generation = summary["first_id"]
            if generation:
                attempts, billing = lookup(gateway, generation, sleep=sleep)
                entry["lookup_statuses"] = attempts
                if billing is not None:
                    entry["billing"] = billing_fields(billing)
                    charge = billing.get("gateway_cost", billing.get("total_cost"))
                    if charge is not None and billing.get("id") == generation:
                        budget.settle(attempt, generation, Decimal(str(charge)))
            out.write_text(json.dumps(observations, indent=2) + "\n")
        balance = budget.balance()
        observations["ledger"] = {key: usd(balance[key]) for key in balance.keys()}
    out.write_text(json.dumps(observations, indent=2) + "\n")
    return observations


def list_models(gateway, provider):
    status, catalogue = gateway.get_json("/v1/models")
    if status != 200:
        raise RuntimeError(f"Model listing failed with HTTP {status}")
    for entry in catalogue["data"]:
        if entry["id"].startswith(provider + "/"):
            pricing = entry.get("pricing") or {}
            print(entry["id"], entry.get("type"), ",".join(entry.get("tags") or []),
                  pricing.get("input"), pricing.get("output"), sep="\t")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    models = sub.add_parser("models", help="list a provider's models with tags and prices")
    models.add_argument("--provider", default="openai")
    probe = sub.add_parser("run", help="run the probes and write DIRECTORY/observations.json")
    probe.add_argument("directory", type=Path)
    probe.add_argument("--fast-model", default="openai/gpt-4o-mini")
    probe.add_argument("--reasoning-model", required=True)
    probe.add_argument("--cap", default="0.25")
    probe.add_argument("--only", nargs="+", choices=sorted(PROBES))
    args = parser.parse_args()
    key = os.environ.get("AI_GATEWAY_API_KEY")
    if not key:
        parser.error("Set AI_GATEWAY_API_KEY in the environment")
    gateway = Gateway(key)
    if args.command == "models":
        list_models(gateway, args.provider)
        return
    observations = run(gateway, args.directory,
                       {"fast": args.fast_model, "reasoning": args.reasoning_model}, args.cap,
                       tuple(args.only or PROBES))
    for name, entry in observations["probes"].items():
        print(name, json.dumps({k: entry.get(k) for k in ("model", "stream", "lookup_statuses", "billing")},
                               indent=2))
    print("ledger", json.dumps(observations["ledger"]))


if __name__ == "__main__":
    main()
