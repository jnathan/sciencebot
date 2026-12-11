"""Replay workload forecasts against pinned AstaBench costs and QASPER inputs."""

import argparse
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from math import isfinite
from pathlib import Path
from statistics import mean


# Pin the public result summaries used in the replay.
FILES = {
    "tables": "16e36245bd01336df845fd72a0e486d4e275de8553c9efb795c5dd904899bf1d",
    "sqa": "e0e2fe5ec8eec6fa99c3423bcc8098ca5c74d0c021a4eab5346f37cbc05c3a0f",
    "finder": "38f4a358c05a51278d229935fa51e41d9283b7b62add47fbb258ce2f44bcf0ab",
}
PILOTS = (3, 5, 10, 20)
# Retrospective arithmetic check, USD per million tokens. Only for these snapshots.
REPLAY_RATES = {
    "openai/gpt-4.1-2025-04-14": (2, 8),
    "openai/o3-2025-04-16": (2, 8),
    "openai/gpt-4o-2024-08-06": (2.5, 10),
    "gemini/gemini-2.0-flash": (0.1, 0.4),
}


def load_json(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {path}")
    return json.loads(data)


@dataclass(frozen=True)
class Observation:
    key: str
    actual: float | None
    units: int = 1


def split(task, rows, seed):
    def order(row):
        return hashlib.sha256(f"{seed}/{task}/{row.key}".encode()).digest()

    ordered = sorted(rows, key=order)
    return ordered[:max(PILOTS)], ordered[max(PILOTS):]


def score(pool, holdout, size):
    # Assign slots before dropping missing targets, including for sensitivity checks.
    pilot = [row for row in pool[:size] if row.actual is not None]
    test = [row for row in holdout if row.actual is not None]
    if not pilot or not test:
        raise ValueError("Pilot and holdout both need observations with known outcomes")
    spent = sum(row.actual for row in pilot)
    rates = [row.actual / row.units for row in pilot]
    low, base, high = min(rates), spent / sum(row.units for row in pilot), max(rates)
    count = len(test)
    actual = sum(row.actual for row in test)
    units = sum(row.units for row in test)
    predicted = base * units
    below = sum(row.actual < low * row.units for row in test)
    above = sum(row.actual > high * row.units for row in test)
    return {
        "pilot_count": len(pilot), "pilot_actual": spent, "test_count": count,
        "test_units": units, "unit_scenarios": [low, base, high],
        "test_actual": actual, "test_base": predicted,
        "pilot_plus_test_scenarios": [spent + rate * units for rate in (low, base, high)],
        "below": below, "above": above, "within_fraction": (count - below - above) / count,
        "mae": mean(abs(row.actual - base * row.units) for row in test),
        "total_error_pct": 100 * (predicted - actual) / actual if actual else None,
    }


def token_charge(model_usage):
    inputs, outputs = REPLAY_RATES[model_usage["model"]]
    usage = model_usage["usage"]
    return (inputs * usage["input_tokens"] + outputs * usage["output_tokens"]) / 1_000_000


def historical_costs(directory):
    tasks = {}
    audit = {}
    no_usage = defaultdict(set)
    for label, digest in FILES.items():
        result = load_json(directory / f"sciencebot-asta-{label}.json", digest)
        for task in result["results"]:
            name = task["task_name"]
            rows = []
            differences = []
            usages = task["model_usages"]
            for index, (cost, usage) in enumerate(zip(task["model_costs"], usages, strict=True)):
                if cost is not None and (not isfinite(cost) or cost < 0):
                    raise ValueError(f"Invalid cost in {name} at index {index}")
                if not usage:
                    no_usage[name].add(str(index))
                elif cost is not None:
                    differences.append(abs(cost - sum(token_charge(item) for item in usage)))
                rows.append(Observation(str(index), cost))
            tasks[name] = rows
            audit[name] = {
                "rows": len(rows), "unknown_cost": sum(row.actual is None for row in rows),
                "reported_zero": sum(row.actual == 0 for row in rows),
                "absent_usage": sorted(no_usage[name]),
                "reconstructed_costs": len(differences),
                "max_reconstruction_error_usd": max(differences, default=None),
                "models": sorted({item["model"] for usage in usages for item in usage}),
            }
    return tasks, audit, no_usage


def replay_costs(directory):
    tasks, audit, no_usage = historical_costs(directory)
    primary = {}
    known_usage = {}
    sensitivity = defaultdict(list)
    for task, rows in tasks.items():
        for seed in range(100):
            pool, test = split(task, rows, seed)
            for size in PILOTS:
                result = score(pool, test, size)
                sensitivity[size].append(result)
                if seed == 0 and size == 10:
                    primary[task] = result
        if no_usage[task]:
            adjusted = [Observation(r.key, None if r.key in no_usage[task] else r.actual)
                        for r in rows]
            known_usage[task] = score(*split(task, adjusted, 0), 10)
    by_size = {}
    for size, results in sensitivity.items():
        by_size[size] = {
            "mean_abs_total_error_pct": mean(abs(r["total_error_pct"]) for r in results),
            "mean_within_fraction": mean(r["within_fraction"] for r in results),
            "mean_pilot_spend": mean(r["pilot_actual"] for r in results),
        }
    return {"audit": audit, "seed_0": primary, "excluding_absent_usage": known_usage,
            "pilot_sensitivity": by_size}


def replay_inputs(path):
    import tiktoken
    from evidence_retrieval import DATA_SHA256, build_keyword_index, keyword_ranking, paragraphs

    papers = load_json(path, DATA_SHA256)
    encoding = tiktoken.get_encoding("o200k_base")
    rows = []
    for key, paper in papers.items():
        passages = [text for _, text in paragraphs(paper)]
        questions = paper["qas"]
        total = 0
        with closing(build_keyword_index(passages)) as db:
            for qa in questions:
                question = qa["question"]
                hits = keyword_ranking(db, question)[:5]
                prompt = "\n\n".join([
                    "Answer the question using only the supplied passages and cite the evidence.",
                    paper["title"], question, *(passages[i] for i in hits),
                ])
                total += len(encoding.encode_ordinary(prompt))
        rows.append(Observation(key, total, len(questions)))
    output = {"papers": len(rows), "questions": sum(row.units for row in rows)}
    per_paper = [Observation(row.key, row.actual) for row in rows]
    for name, dataset in (("per_paper", per_paper), ("per_question", rows)):
        results = [score(*split("QASPER", dataset, seed), 10) for seed in range(100)]
        output[name] = results[0]
        output[name]["resplit_mean_abs_total_error_pct"] = mean(
            abs(result["total_error_pct"]) for result in results
        )
        output[name]["resplit_mean_mae"] = mean(result["mae"] for result in results)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Directory with the three AstaBench JSONs")
    parser.add_argument("--qasper", type=Path, help="Also replay the QASPER input-text stage")
    args = parser.parse_args()
    output = {"historical_usd": replay_costs(args.directory)}
    if args.qasper:
        output["qasper_input_tokens"] = replay_inputs(args.qasper)
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
