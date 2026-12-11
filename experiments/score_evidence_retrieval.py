#!/usr/bin/env python3
"""Summarize paired top-five rankings emitted by evidence_retrieval.py."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np


METHODS = ("keyword", "hybrid")


def best_recall(row, method, references):
    top = set(row[method])
    return max(len(top.intersection(ref)) / len(set(ref)) for ref in references)


def full_hits(rows, references):
    """Count queries for which any of the selected alternatives is complete."""
    result = Counter()
    for row in rows:
        refs = references(row)
        if refs:
            result["eligible"] += 1
            for method in METHODS:
                result[method] += int(best_recall(row, method, refs) == 1)
    return dict(result)


def cluster_labels(rows):
    # Join overlapping cited-paper sets, including links through unscored queries.
    parent = {}

    def root(key):
        while parent.get(key, key) != key:
            key = parent[key]
        return key

    for row in rows:
        ids = row["cited"] if "cited" in row else [row["paper"]]
        for paper in ids[1:]:
            parent[root(paper)] = root(ids[0])
    return [root(row["cited"][0] if "cited" in row else row["paper"]) for row in rows]


def summarize(records):
    rows = [r for r in records if r["type"] == "query"]
    indexes = [r for r in records if r["type"] == "index"]
    qasper = "paper" in rows[0]
    expected = 500 if qasper else 300
    if len(rows) != expected or len({r["id"] for r in rows}) != expected:
        raise ValueError("incomplete or duplicated query output")
    groups = defaultdict(list)
    eligible = []
    fractions = []
    for row, group in zip(rows, cluster_labels(rows)):
        if row["gold"]:
            eligible.append(row)
            recall = [best_recall(row, method, row["gold"]) for method in METHODS]
            fractions.append(recall)
            groups[group].append(int(recall[1] == 1) - int(recall[0] == 1))

    # Resample paired groups with replacement, then average over their queries.
    counts = np.array([len(values) for values in groups.values()])
    sums = np.array([sum(values) for values in groups.values()])
    rng = np.random.default_rng(20261210)
    draws = rng.integers(len(counts), size=(10000, len(counts)))
    deltas = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)
    changes = [d for group in groups.values() for d in group]
    multi_span = [r for r in eligible if all(len(ref) > 1 for ref in r["gold"])]
    keyword_ms = np.array([r["keyword_seconds"] for r in rows]) * 1000
    hybrid_ms = keyword_ms + np.array([r["hybrid_extra_seconds"] for r in rows]) * 1000
    summary = {
        "queries": len(rows), "complete": full_hits(eligible, lambda r: r["gold"]),
        "mean_best_reference_recall": dict(zip(METHODS, np.mean(fractions, axis=0))),
        "multispan_complete": full_hits(multi_span, lambda r: r["gold"]),
        "paired": {"hybrid_only": changes.count(1), "keyword_only": changes.count(-1),
                   "groups": len(groups), "bootstrap95_difference": np.quantile(deltas, [.025, .975]).tolist()},
        "seconds": {key: sum(r[key] for r in indexes) for key in ("keyword_seconds", "embedding_seconds")},
        "model_load_seconds": records[0]["load_seconds"],
        "vector_bytes": sum(r["vector_bytes"] for r in indexes),
        "median_query_ms": {"keyword": float(np.median(keyword_ms)), "hybrid": float(np.median(hybrid_ms))},
    }
    if qasper:
        summary["annotations"] = dict(Counter(a for r in rows for a in r["annotations"]))
        summary["disagreement"] = sum("unanswerable" in r["annotations"] and
                                      len(set(r["annotations"])) > 1 for r in rows)
        empty = [r for r in rows if set(r["annotations"]) == {"unanswerable"}]
    else:
        for stance in ("SUPPORT", "CONTRADICT"):
            summary[stance] = full_hits(eligible, lambda r: [
                ref for ref, label in zip(r["gold"], r["labels"]) if label == stance
            ])
        multi = []
        for row in eligible:
            by_paper = defaultdict(list)
            for ref in row["gold"]:
                by_paper[ref[0].split("/")[0]].append(ref)
            if len(by_paper) > 1:
                multi.append([all(best_recall(row, m, refs) == 1 for refs in by_paper.values())
                              for m in METHODS])
        summary["all_labeled_papers"] = {"eligible": len(multi), **{
            method: sum(pair[i] for pair in multi) for i, method in enumerate(METHODS)}}
        empty = [r for r in rows if not r["gold"]]
    summary["no_evidence_candidates"] = {
        "queries": len(empty), **{m: sum(bool(r[m]) for r in empty) for m in METHODS}
    }
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rankings", type=Path)
    args = parser.parse_args()
    records = [json.loads(line) for line in args.rankings.read_text().splitlines()]
    print(json.dumps(summarize(records), indent=2))
