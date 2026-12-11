#!/usr/bin/env python3
"""Compare page-level target hits for two extraction pipelines, not evidence recall."""
import json
import pathlib
import re
import sqlite3
import subprocess
import sys
import time

import numpy as np
from fastembed import TextEmbedding

cases = json.loads(pathlib.Path('experiments/retrieval_cases.json').read_text())
paths = [pathlib.Path(p) for p in sys.argv[1:]]
model = TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/tmp/sciencebot-rag-model', threads=2)
for mode in ('text', 'markdown'):
    rows = []
    for path in paths:
        name = path.stem.removeprefix('sciencebot-paper-')
        if mode == 'text':
            raw = subprocess.check_output(['pdftotext', '-layout', str(path), '-']).decode('utf-8', 'replace')
            pages = raw.split('\f')
        else:
            pages = [p['text'] for p in json.loads(pathlib.Path('/tmp/sciencebot-markdown', name + '.json').read_text())]
        for page, body in enumerate(pages, 1):
            words = body.split()
            for i in range(0, len(words), 160):
                rows.append((name, page, ' '.join(words[i:i+160])))
    db = sqlite3.connect(':memory:')
    db.execute('create virtual table passages using fts5(text)')
    db.executemany('insert into passages(rowid,text) values (?,?)', [(i+1, row[2]) for i, row in enumerate(rows)])
    started = time.perf_counter()
    vec = np.asarray(list(model.embed([r[2] for r in rows], batch_size=32)))
    print(json.dumps({'mode': mode, 'chunks': len(rows), 'embedding_seconds': time.perf_counter()-started}), flush=True)
    for case in cases:
        query = case['question']
        terms = ' OR '.join('"'+w+'"' for w in re.findall(r'[A-Za-z0-9]+', query))
        lexical = [r[0]-1 for r in db.execute('select rowid from passages where passages match ? order by bm25(passages) limit 100', (terms,))]
        v = np.asarray(list(model.query_embed([query]))[0])
        dense = np.argsort(-(vec @ v))[:100].tolist()
        scores = {}
        for ranking in (lexical, dense):
            for rank, idx in enumerate(ranking, 1):
                scores[idx] = scores.get(idx, 0) + 1/(60+rank)
        hybrid = sorted(scores, key=lambda i: (-scores[i], i))
        targets = list(dict.fromkeys((e[0], e[1]) for e in case['evidence']))
        def hits(ranking):
            top = {rows[i][:2] for i in ranking[:5]}
            return [target in top for target in targets]
        print(json.dumps({'mode':mode, 'id':case['id'], 'target_pages':targets,
                          'keyword':hits(lexical), 'hybrid':hits(hybrid)}), flush=True)
