"""Save a workload forecast, then measure a held-out local literature workflow."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from time import process_time_ns

from cost_estimate_replay import Observation, load_json, split
from evidence_retrieval import DATA_SHA256, build_keyword_index, keyword_ranking, paragraphs


METRIC_DRIVERS = {
    "indexing_text_tokens": "papers",
    "retrieval_result_passages": "questions",
    "assembled_input_tokens": "questions",
    "evidence_report_tokens": "questions",
    "matched_quote_locators": "questions",
}
PROMPT = "Answer the question using only the supplied passages and cite the evidence."


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def write_new(path, data):
    with path.open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2, allow_nan=False)
        output.write("\n")


def measure(paper_id, paper, encode):
    started = process_time_ns()
    source = dict(paragraphs(paper))
    locations = list(source)
    indexed_tokens = sum(len(encode(passage)) for passage in source.values())
    questions = paper["qas"]
    with closing(build_keyword_index(source.values())) as index:
        indexed = process_time_ns()
        selections = [keyword_ranking(index, item["question"])[:5] for item in questions]
    retrieved = process_time_ns()
    input_tokens = 0
    evidence_report = []
    for item, selection in zip(questions, selections, strict=True):
        candidates = [locations[position] for position in selection]
        prompt = "\n\n".join([PROMPT, paper["title"], item["question"], *(
            f"[{locator}] {source[locator]}" for locator in candidates
        )])
        input_tokens += len(encode(prompt))
        cite = candidates[0] if candidates else None
        evidence_report.append({
            "question_id": item["question_id"],
            "locator": cite,
            "excerpt": source[cite][:240] if cite is not None else None,
        })
    report_tokens = len(encode(json.dumps(evidence_report, ensure_ascii=False)))
    reported = process_time_ns()
    citations = [row for row in evidence_report if row["locator"] is not None]
    for citation in citations:
        if not source[citation["locator"]].startswith(citation["excerpt"]):
            raise ValueError(f"Citation text does not match {paper_id}/{citation['locator']}")
    verified = process_time_ns()
    return {
        "paper": paper_id,
        "papers": 1,
        "questions": len(questions),
        "indexing_text_tokens": indexed_tokens,
        "retrieval_result_passages": sum(map(len, selections)),
        "assembled_input_tokens": input_tokens,
        "evidence_report_tokens": report_tokens,
        "matched_quote_locators": len(citations),
        "missing_citations": len(questions) - len(citations),
        "cpu_ns": {
            "index": indexed - started,
            "retrieve": retrieved - indexed,
            "prepare_input_and_report": reported - retrieved,
            "check_quotes": verified - reported,
        },
        "report": evidence_report,
    }


def project(pilot, planned):
    scenarios = {}
    for metric, driver in METRIC_DRIVERS.items():
        rates = [row[metric] / row[driver] for row in pilot if row[driver]]
        base = sum(row[metric] for row in pilot) / sum(row[driver] for row in pilot)
        scenarios[metric] = dict(zip(
            ("low", "base", "high"),
            (rate * planned[driver] for rate in (min(rates), base, max(rates))),
            strict=True,
        ))
    return scenarios


def plan(papers, encode, output):
    pilot_pool, holdout = split("prospective-local-validation", [
        Observation(key, None) for key in papers
    ], 0)
    pilot = [measure(row.key, papers[row.key], encode) for row in pilot_pool[:10]]
    planned = {"papers": len(holdout), "questions": sum(len(papers[row.key]["qas"]) for row in holdout)}
    write_new(output / "forecast.json", {
        "saved_at_utc": utc_now(),
        "dataset_sha256": DATA_SHA256,
        "planned": planned,
        "holdout_ids": [row.key for row in holdout],
        "reserved_ids": [row.key for row in pilot_pool[10:]],
        "pilot": pilot,
        "scenarios": project(pilot, planned),
    })


def run(papers, encode, output):
    started = utc_now()
    forecast_bytes = (output / "forecast.json").read_bytes()
    forecast = json.loads(forecast_bytes)
    if forecast["dataset_sha256"] != DATA_SHA256:
        raise ValueError("Forecast was produced for a different dataset")
    if (output / "observed.json").exists():
        raise FileExistsError("This forecast already has an observed result")
    rows = [measure(paper_id, papers[paper_id], encode) for paper_id in forecast["holdout_ids"]]
    observed = {key: sum(row[key] for row in rows) for key in forecast["planned"]}
    if observed != forecast["planned"]:
        raise ValueError("Observed scope does not match the saved forecast")
    comparison = {}
    for metric, prediction in forecast["scenarios"].items():
        actual = sum(row[metric] for row in rows)
        comparison[metric] = {
            **prediction,
            "actual": actual,
            "base_error_pct": 100 * (prediction["base"] - actual) / actual if actual else None,
            "inside_scenarios": prediction["low"] <= actual <= prediction["high"],
        }
    write_new(output / "observed.json", {
        "started_at_utc": started,
        "forecast_sha256": sha256(forecast_bytes).hexdigest(),
        "observed": observed,
        "comparison": comparison,
        "missing_citations": sum(row["missing_citations"] for row in rows),
        "provider_calls": 0,
        "provider_cost_usd": 0,
        "host_cost_usd": None,
        "rows": rows,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "run"))
    parser.add_argument("qasper", type=Path)
    parser.add_argument("output", type=Path, help="Existing directory for forecast and observed JSON")
    args = parser.parse_args()

    import tiktoken

    papers = load_json(args.qasper, DATA_SHA256)
    encode = tiktoken.get_encoding("o200k_base").encode_ordinary
    action = plan if args.action == "plan" else run
    action(papers, encode, args.output)


if __name__ == "__main__":
    main()
