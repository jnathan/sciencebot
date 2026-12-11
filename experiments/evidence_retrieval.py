#!/usr/bin/env python3
"""Compare local BM25 and hybrid evidence retrieval on QASPER or SciFact."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tarfile
from time import perf_counter

DATA_SHA256 = "c235e35c3b6bfee06805cd5ecf421ad2ca73ef8ad44739cd2cc8a862e006176b"
SCIFACT_SHA256 = "11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be"
MODEL_REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"


def paragraphs(paper):
    """Yield original text and stable, zero-based section/paragraph locations."""
    if paper["abstract"].strip():
        yield "abstract", paper["abstract"]
    for section_id, section in enumerate(paper["full_text"]):
        for para_id, paragraph in enumerate(section["paragraphs"]):
            if paragraph.strip():
                yield f"{section_id}/{para_id}", paragraph


def references(answers, locations):
    valid = []
    dispositions = []
    for annotation in answers:
        answer = annotation["answer"]
        if answer["unanswerable"]:
            dispositions.append("unanswerable")
            continue
        evidence = [" ".join(item.split()) for item in answer["evidence"]]
        if not evidence:
            dispositions.append("empty")
        elif any(item.startswith("FLOAT SELECTED:") for item in evidence):
            dispositions.append("visual")
        elif any(len(locations.get(item, [])) != 1 for item in evidence):
            dispositions.append("missing_or_ambiguous")
        else:
            valid.append(sorted({locations[item][0] for item in evidence}))
            dispositions.append("mapped")
    return valid, dispositions


def keyword_ranking(db, question):
    words = re.findall(r"[A-Za-z0-9]+", question)
    if not words:
        return []
    expression = " OR ".join(f'"{word}"' for word in words)
    rows = db.execute(
        "select rowid from passages where passages match ? "
        "order by bm25(passages), rowid limit 100", (expression,)
    )
    return [row[0] - 1 for row in rows]


def fused_ranking(lexical, dense):
    scores = defaultdict(float)
    for ranking in (lexical, dense):
        for rank, idx in enumerate(ranking, 1):
            scores[idx] += 1 / (60 + rank)
    return sorted(scores, key=lambda idx: (-scores[idx], idx))


def build_keyword_index(texts):
    db = sqlite3.connect(":memory:")
    db.execute("create virtual table passages using fts5(text)")
    db.executemany("insert into passages(text) values (?)", ((s,) for s in texts))
    db.commit()
    return db


def rank(db, model, vectors, question, rows):
    import numpy as np

    start = perf_counter()
    lexical = keyword_ranking(db, question)
    keyword_seconds = perf_counter() - start
    start = perf_counter()
    vector = next(iter(model.query_embed([question])))
    dense = np.argsort(-(vectors @ vector), kind="stable")[:100].tolist()
    hybrid = fused_ranking(lexical, dense)
    return {
        "keyword_seconds": keyword_seconds, "hybrid_extra_seconds": perf_counter() - start,
        "keyword": [rows[i][0] for i in lexical[:5]],
        "hybrid": [rows[i][0] for i in hybrid[:5]],
    }


def evaluate_paper(paper_id, paper, model):
    import numpy as np

    rows = list(paragraphs(paper))
    texts = [text for _, text in rows]
    locations = defaultdict(list)
    for idx, text in enumerate(texts):
        locations[" ".join(text.split())].append(idx)

    start = perf_counter()
    db = build_keyword_index(texts)
    keyword_seconds = perf_counter() - start
    start = perf_counter()
    vectors = np.asarray(list(model.embed(texts, batch_size=32)))
    yield {
        "type": "index", "paper": paper_id, "paragraphs": len(rows),
        "keyword_seconds": keyword_seconds, "embedding_seconds": perf_counter() - start,
        "vector_bytes": vectors.nbytes,
    }
    for qa in paper["qas"]:
        result = rank(db, model, vectors, qa["question"], rows)
        gold, dispositions = references(qa["answers"], locations)
        yield {
            "type": "query", "paper": paper_id, "id": qa["question_id"],
            "gold": [[rows[i][0] for i in ref] for ref in gold],
            "annotations": dispositions,
            **result,
        }
    db.close()


def evaluate_scifact(path, model):
    import numpy as np

    with tarfile.open(path, "r:gz") as archive:
        corpus = map(json.loads, archive.extractfile("data/corpus.jsonl"))
        rows = [(f"{doc['doc_id']}/{idx}", sentence) for doc in corpus
                for idx, sentence in enumerate(doc["abstract"])]
        claims = list(map(json.loads, archive.extractfile("data/claims_dev.jsonl")))
    texts = [text for _, text in rows]
    start = perf_counter()
    db = build_keyword_index(texts)
    keyword_seconds = perf_counter() - start
    start = perf_counter()
    vectors = np.asarray(list(model.embed(texts, batch_size=32)))
    yield {
        "type": "index", "sentences": len(rows), "keyword_seconds": keyword_seconds,
        "embedding_seconds": perf_counter() - start, "vector_bytes": vectors.nbytes,
    }
    known = {loc for loc, _ in rows}
    for claim in claims:
        result = rank(db, model, vectors, claim["claim"], rows)
        gold, labels = [], []
        for doc_id, rationales in claim["evidence"].items():
            for rationale in rationales:
                spans = [f"{doc_id}/{idx}" for idx in rationale["sentences"]]
                if not spans or not known.issuperset(spans):
                    raise ValueError(f"unmapped rationale for claim {claim['id']}")
                gold.append(spans)
                labels.append(rationale["label"])
        yield {
            "type": "query", "id": claim["id"], "cited": claim["cited_doc_ids"],
            "gold": gold, "labels": labels, **result,
        }
    db.close()


def main():
    from fastembed import TextEmbedding

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", choices=("qasper", "scifact"))
    parser.add_argument("dataset", type=Path)
    parser.add_argument("model_snapshot", type=Path)
    args = parser.parse_args()
    data = args.dataset.read_bytes()
    expected = DATA_SHA256 if args.benchmark == "qasper" else SCIFACT_SHA256
    if hashlib.sha256(data).hexdigest() != expected:
        parser.error("expected the exact dataset file used in the report")
    if args.model_snapshot.name != MODEL_REVISION or not args.model_snapshot.is_dir():
        parser.error(f"expected a local Qdrant BGE-small snapshot at {MODEL_REVISION}")
    start = perf_counter()
    model = TextEmbedding("BAAI/bge-small-en-v1.5", threads=2, cuda=False,
                          specific_model_path=str(args.model_snapshot), local_files_only=True)
    print(json.dumps({"type": "model", "load_seconds": perf_counter() - start}), flush=True)
    if args.benchmark == "scifact":
        records = evaluate_scifact(args.dataset, model)
    else:
        records = (row for key, paper in json.loads(data).items()
                   for row in evaluate_paper(key, paper, model))
    for record in records:
        print(json.dumps(record), flush=True)


if __name__ == "__main__":
    main()
