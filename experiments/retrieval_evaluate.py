#!/usr/bin/env python3
"""Run a small, pre-labeled passage-target comparison on local PDFs."""
import json
import pathlib
import re
import sqlite3
import subprocess
import sys
import time

import numpy as np
from fastembed import TextEmbedding


def main(paths):
    cases = json.loads(pathlib.Path("experiments/retrieval_cases.json").read_text())
    start = time.perf_counter()
    rows = []
    for name in paths:
        path = pathlib.Path(name)
        paper = path.stem.removeprefix("sciencebot-paper-")
        raw = subprocess.run(["pdftotext", "-layout", str(path), "-"], check=True, capture_output=True).stdout.decode("utf-8", "replace")
        for page, content in enumerate(raw.split("\f"), 1):
            words = content.split()
            for number, offset in enumerate(range(0, len(words), 160)):
                rows.append((paper, page, number, " ".join(words[offset:offset + 160])))
    extraction = time.perf_counter() - start
    locations = {row[:3]: idx for idx, row in enumerate(rows)}
    for case in cases:
        for evidence in case["evidence"]:
            assert tuple(evidence) in locations, (case["id"], evidence)
    start = time.perf_counter()
    db = sqlite3.connect(":memory:")
    db.execute("create virtual table passages using fts5(text)")
    db.executemany("insert into passages(rowid,text) values (?,?)", [(i + 1, row[3]) for i, row in enumerate(rows)])
    keyword_index = time.perf_counter() - start
    start = time.perf_counter()
    model = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir="/tmp/sciencebot-rag-model", threads=2)
    vectors = np.array(list(model.embed([row[3] for row in rows], batch_size=32)))
    embedding_index = time.perf_counter() - start
    print(json.dumps({"passages":len(rows), "extraction_seconds":extraction, "keyword_index_seconds":keyword_index, "embedding_index_seconds_including_model_load":embedding_index, "embedding_bytes":vectors.nbytes}))
    for case in cases:
        start = time.perf_counter()
        terms = ' OR '.join('"' + word + '"' for word in re.findall(r"[A-Za-z0-9]+", case["question"]))
        keyword = [r[0] - 1 for r in db.execute("select rowid from passages where passages match ? order by bm25(passages) limit 100", (terms,))]
        keyword_time = time.perf_counter() - start
        start = time.perf_counter()
        query = np.asarray(list(model.query_embed([case["question"]]))[0])
        dense = np.argsort(-(vectors @ query))[:100].tolist()
        scores = {}
        for ranking in (keyword, dense):
            for rank, idx in enumerate(ranking, 1):
                scores[idx] = scores.get(idx, 0) + 1 / (60 + rank)
        hybrid = sorted(scores, key=lambda idx: (-scores[idx], idx))
        hybrid_time = time.perf_counter() - start
        targets = [locations[tuple(e)] for e in case["evidence"]]
        def result(ranking):
            return {"target_ranks": [ranking.index(i)+1 if i in ranking else None for i in targets], "top5": [rows[i][:3] for i in ranking[:5]]}
        print(json.dumps({"id":case["id"], "keyword":result(keyword), "hybrid":result(hybrid), "keyword_seconds":keyword_time, "hybrid_additional_seconds":hybrid_time}))


if __name__ == "__main__":
    main(sys.argv[1:])
