#!/usr/bin/env python3
"""Exploratory CPU retrieval comparison; PDF paths are supplied on the CLI."""

import json
import pathlib
import sqlite3
import subprocess
import sys
import time

import numpy as np
from fastembed import TextEmbedding


QUERIES = [
    ("1706.03762", "sequence transduction using attention without recurrence"),
    ("1810.04805", "pretraining bidirectional contextual representations for language understanding"),
    ("1409.0473", "translation model aligns source words with target words"),
    ("1512.03385", "deep networks with shortcut connections avoid degradation"),
    ("2005.14165", "few shot learning from scaling autoregressive language models"),
]


def main(paths):
    rows = []
    for name in paths:
        path = pathlib.Path(name)
        paper = path.stem.removeprefix("sciencebot-paper-")
        text = subprocess.run(["pdftotext", "-layout", str(path), "-"], check=True, capture_output=True).stdout.decode("utf-8", "replace")
        for page, content in enumerate(text.split("\f"), 1):
            words = content.split()
            for start in range(0, len(words), 160):
                part = " ".join(words[start:start + 160])
                if part:
                    rows.append((paper, page, part))
    db = sqlite3.connect(":memory:")
    db.execute("create virtual table passages using fts5(text)")
    db.executemany("insert into passages(rowid,text) values (?,?)", [(i + 1, row[2]) for i, row in enumerate(rows)])
    start = time.perf_counter()
    model = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir="/tmp/sciencebot-rag-model", threads=2)
    vectors = np.array(list(model.embed([row[2] for row in rows], batch_size=32)))
    index_seconds = time.perf_counter() - start
    print(json.dumps({"passages": len(rows), "embedding_index_seconds_including_model_load": round(index_seconds, 3)}))
    for target, query in QUERIES:
        start = time.perf_counter()
        terms = ' OR '.join('"' + word + '"' for word in query.split())
        keyword = [row[0]-1 for row in db.execute("select rowid from passages where passages match ? order by bm25(passages) limit 100", (terms,))]
        key_time = time.perf_counter() - start
        start = time.perf_counter()
        q = np.asarray(list(model.query_embed([query]))[0])
        dense = np.argsort(-(vectors @ q))[:100].tolist()
        scores = {}
        for ranking in (keyword, dense):
            for rank, idx in enumerate(ranking, 1):
                scores[idx] = scores.get(idx, 0) + 1 / (60 + rank)
        hybrid = sorted(scores, key=lambda idx: (-scores[idx], idx))
        hybrid_time = time.perf_counter() - start
        def describe(ranking):
            return [{"paper": rows[i][0], "page": rows[i][1]} for i in ranking[:5]]
        print(json.dumps({"query": query, "target": target, "keyword_top5": describe(keyword),
                          "hybrid_top5": describe(hybrid), "keyword_seconds": round(key_time, 4),
                          "hybrid_extra_seconds": round(hybrid_time, 4)}))


if __name__ == "__main__":
    main(sys.argv[1:])
