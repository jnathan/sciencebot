# Preliminary labeled-passage retrieval comparison

Run 2026-12-10 on the five PDFs and versions listed in the
[paper-length report](2026-12-10-paper-lengths.md). Ten questions and twelve
selected evidence chunks were manually defined in [retrieval_cases.json](retrieval_cases.json)
before running [retrieval_evaluate.py](retrieval_evaluate.py). Labels and queries
were created by the same person reviewing the paper extracts, and the corpus
and retrieval method were already used in a previous smoke test. This is not
an independent or representative held-out evaluation. Labels are incomplete:
an unmarked passage may support the answer. There is no answer generation,
citation-support scoring, no-answer classifier, or human agreement study.

The comparison uses SQLite FTS5 BM25 versus equal reciprocal-rank fusion
(constant 60) of its top 100 and FastEmbed 0.9.1 semantic top 100. FastEmbed
uses `BAAI/bge-small-en-v1.5`, the Qdrant quantized ONNX revision
`aa8f8b060edb00e03bfdd08813a2949946c8ba55`, CPU, two threads, ONNX Runtime
1.32.0. Both use the same 531 PDF page-bounded chunks, at most 160 whitespace
words, with a top-five passage budget. No LoRA, fine-tuning, model answer
generation or paid inference was used.

| Case | Keyword marked-passage rank(s) | Hybrid marked-passage rank(s) |
| --- | --- | --- |
| architecture | 4 | 2 |
| transformer_score | 1 | 1 |
| parallel | 2 | 1 |
| translation_bottleneck | 3 | 2 |
| alignment | 1 | 1 |
| degradation | 2 | 10 |
| shortcut | 2 | 1 |
| fewshot | 1 | 5 |
| bert_objective | 1, outside top 100 | 6, 58 |
| contrast | 17, 4 | 55, 3 |

At five passages, keyword returned 10 of 12 exact marked chunks versus 8 of
12 for hybrid. All marked chunks appeared for 8 of 10 cases with keyword and
7 of 10 with hybrid. These are **marked-chunk hit counts**, not evidence recall:
labels are incomplete and other passages can contain the same evidence.

Spot-checks show why the distinction matters. For `degradation`, hybrid's
first result (1512.03385 page 1 chunk 0) includes an example of a deeper plain
network with higher training error, even though the marked chunk was ranked 10.
For `bert_objective`, hybrid's page 4 chunk 0 describes masking and predicting
tokens, while the marked chunks were outside the top five. For `contrast`,
hybrid's fourth result (1706.03762 page 2 chunk 1) describes a Transformer
without recurrence, and its third result is the marked GPT-3 passage. These
are limited spot-checks, not complete assessment of every returned passage or
its full context. PDF `-layout` interleaves columns in parts of BERT and ResNet,
which can damage passage boundaries and interpretation.

In the single final run, PDF extraction took 0.344 s, in-memory FTS index build
0.0057 s, and embedding model load plus encoding 40.36 s. The float32 embedding
array occupied 815,616 bytes, excluding model, runtime, and index overhead.
Keyword query times were 0.15–0.58 ms; additional hybrid embedding, vector
scoring, and fusion took 3.39–6.42 ms. No power or dollar cost, memory peak,
disk persistence, model download time, generation, or repeated timing runs
were measured. This is not an end-to-end cost comparison.

Conclusion: the run demonstrates a working local hybrid retrieval path and
mixed ranking changes. Because of incomplete judgments, overlapping evidence,
small and narrow corpus, and no generated answers, it does not establish that
hybrid improves or worsens evidence coverage, citation quality, or total cost.
Use the stronger [evaluation plan](retrieval-evaluation-plan.md) with independent,
more complete judgments and representative questions before selecting defaults.

Reproduce by installing FastEmbed 0.9.1 separately, acquiring the model
revision and PDF hashes identified above, and running
`python3 experiments/retrieval_evaluate.py PDF...` with the five PDFs in the
same order as the length report. Model cache is `/tmp/sciencebot-rag-model`;
the script uses no network once the model is cached. Output includes per-case
ranks and locations. Versions and hardware can alter timings and rankings.
