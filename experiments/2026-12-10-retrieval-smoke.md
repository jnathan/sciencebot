# Exploratory retrieval smoke test

Run 2026-12-10 on the five PDFs in [the length experiment](2026-12-10-paper-lengths.md).
This is an engineering smoke test, not an evidence-recall or citation-accuracy
evaluation: the five questions were written with knowledge of the target
papers, the corpus is tiny and all five papers are on machine learning, and
the only outcome is whether a passage from the designated paper is in the top
five. Other papers can also be relevant, including when citing the target; the
passages themselves were not evaluated for evidentiary support. An initial
incorrect query-to-paper mapping was caught and corrected before this final
run; questions are not held out and the earlier invalid run is excluded.

Poppler `pdftotext -layout` produced 531 non-overlapping chunks of up to 160
whitespace words each, constrained to one PDF page. Keyword search used
SQLite FTS5 BM25; the hybrid added cosine similarity from a CPU embedding
model using equal reciprocal-rank fusion with constant 60, taking the top 100
from each list. FastEmbed 0.9.1 used `BAAI/bge-small-en-v1.5`, with its
quantized [Qdrant model](https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q)
revision `aa8f8b060edb00e03bfdd08813a2949946c8ba55`, two CPU threads, and
ONNX Runtime 1.32.0. Model/index files were temporary and no paid calls were
made. Script: [retrieval_smoke.py](retrieval_smoke.py).

| Target paper | Keyword target rank | Hybrid target rank |
| --- | ---: | ---: |
| 1706.03762 | 1 | 1 |
| 1810.04805 | 1 | 2 |
| 1409.0473 | 1 | 1 |
| 1512.03385 | 1 | 1 |
| 2005.14165 | 1 | 1 |

Both methods placed a passage from each designated paper in the top five.
The 1810.04805 hybrid result ranked a passage from another paper first; that
alone does not establish an error. Keyword was first to find each target; the
sample and construction prevent any general comparison or inference about
scientific accuracy.

The final run's model-load plus passage-embedding wall time was 53.2 seconds;
keyword-only retrieval per query was about 0.3 ms, and the additional hybrid
query embedding, vector scoring and fusion took 3.2–5.8 ms. Extraction and
keyword indexing were outside the measured time; model download, storage,
power, peak memory and model generation were not measured. These are single
local observations without warmup or repeated runs, not benchmarks or monetary
costs. The index was held in memory and recomputed on each run; persistence
and actual production behavior were not tested.

Reproduce by installing FastEmbed 0.9.1 separately, acquiring the same model
revision and exact PDFs, then running `python3 experiments/retrieval_smoke.py
PDF...`. The script uses `/tmp/sciencebot-rag-model` for the model cache. Model
downloads, versions, hardware and PDF changes may change results; verify PDF
hashes against the length report. See [evaluation plan](retrieval-evaluation-plan.md)
for the substantially stronger test needed to decide on embeddings.
