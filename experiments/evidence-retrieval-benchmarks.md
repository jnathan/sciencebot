# Evidence retrieval on independently annotated papers

Run on December 11, 2026 UTC (December 10 in Chicago). The earlier five-paper pilot used
questions and labels created by the project. This comparison uses published
annotations created independently of Sciencebot. The two tasks have different
search spaces and passage sizes. Compare methods within each task.

## What was tested

| Task | Search input and scope | Unit returned |
| --- | --- | --- |
| QASPER, Allen AI dev-eval v0.3 | Every one of the 500 questions, restricted to its source paper. The 141 NLP papers supplied 6,921 nonempty paragraphs including abstracts. | A paragraph identified by paper ID and abstract or section/paragraph position |
| SciFact, original release, development claims | Every one of the 300 claims searched against all 45,952 sentences from 5,183 abstracts. The retrievers received only the claim text. | A sentence identified by paper ID and its index in the abstract |

We used Allen AI's released development data. We did not tune on either
split or establish that these examples were absent from BGE's training data.
The protocols and dataset hashes are in the [evaluation plan](retrieval-evaluation-plan.md).
The authors describe the original tasks in the [QASPER paper](https://aclanthology.org/2021.naacl-main.365/),
[Allen AI release of the QASPER split](https://github.com/allenai/data-efficient-finetuning#evaluation-data)
and [SciFact paper and data](https://github.com/allenai/scifact).

Both methods returned up to five passages. The keyword method used SQLite
FTS5 BM25 with an OR of quoted alphanumeric query terms. Hybrid fused the top
100 keyword and top 100 dense results by summing reciprocal ranks with
constant 60. Both methods used identical passage text and search scope.
Source order broke ties. QASPER used a keyword index per paper, so its term
statistics were local to the paper. SciFact used a single index across all
sentences. The dense search scored every candidate in scope. No reranker,
neighbor expansion, answer generation or model API was used.

One successful retrieval means that the five results include every passage in
at least one published evidence set. A partial result receives fractional
credit only in the secondary recall measure, which takes the best fraction
among alternative references per query. SciFact's support and contradiction
labels are used in scoring only. A ranker can retrieve the right sentence
while still leaving its interpretation to a reader. The intervals below are
paired, percentile bootstrap intervals using 10,000 resamples of papers for
QASPER and groups connected by cited paper for SciFact (seed 20261210).

For QASPER, 388 questions had at least one complete, uniquely mappable text
reference. Of the other 112, every annotator marked 36 unanswerable and 76
lacked a usable complete text reference. Of 891 individual annotations, 634
mapped, 111 included visual evidence, 89 marked the question unanswerable,
30 included missing or ambiguous text and 27 had no marked evidence.
On 33 questions the annotators disagreed about answerability. Questions with a
usable text reference still counted in the scored set. Whitespace normalization
was the only text matching transformation. References
requiring a figure or table were excluded in full, even when some text mapped.

## Within-paper results

| Top five paragraphs | Keyword | Hybrid |
| --- | ---: | ---: |
| Questions with a complete annotated evidence set | 159/388 (41.0%) | 192/388 (49.5%) |
| Mean fraction of the best-matched evidence set retrieved | 46.1% | 55.6% |
| Complete set when every eligible reference needs multiple paragraphs | 4/74 | 5/74 |
| Unanimously unanswerable questions receiving candidates | 36/36 | 36/36 |

Hybrid alone found a complete marked set for 46 questions, keyword alone for
13. The paired gain was 8.5 percentage points (95% bootstrap interval +4.9
to +12.2 points, 136 papers represented among eligible questions). At this
budget even hybrid missed a complete marked set for just over half the
eligible questions. The fixed passage count allowed variable context length.

Summed over the 141 in-memory paper indexes, keyword indexing took 0.14 s
and adding vectors took 445.8 s, plus 0.22 s to load the model once. The
vectors totaled 10.1 MiB across papers. Median query latency was 0.21 ms
for keyword and 4.95 ms for hybrid, including keyword retrieval in the latter.

## Collection-wide results

The SciFact scorer reproduced the following results from the saved rankings.

| Top five abstract sentences | Keyword | Hybrid |
| --- | ---: | ---: |
| Claims with a complete annotated evidence set | 104/188 (55.3%) | 123/188 (65.4%) |
| Mean fraction of the best-matched evidence set retrieved | 56.1% | 66.1% |
| Complete evidence for supporting claims | 77/124 | 84/124 |
| Complete evidence for contradicting claims | 27/64 | 39/64 |
| Complete evidence for all labeled papers when multiple papers are labeled | 1/10 | 1/10 |
| Claims without annotated evidence receiving candidates | 112/112 | 112/112 |

Hybrid alone recovered a complete set for 24 claims and keyword alone for 5.
The paired gain was 10.1 percentage points (95% bootstrap interval +4.7 to +16.0
points, 164 groups). Keyword indexing took 0.23 s and adding vectors took
744.6 s, plus 1.16 s to load the model. Vectors totaled 67.3 MiB. Median query
latency was 16.1 ms for keyword and 25.8 ms for hybrid.

## Citation checks on retrieved passages

These are source-text spot checks of the first QASPER case of each type in
file order. Locations below use zero-based section and paragraph indices in
the published JSON.

- For paper `1910.07601`, question `c6a0b9b5dabcefda0233320dd1548518a0ae758e`
  asks which acoustic encoder performed better. Hybrid returned the annotated
  results paragraph `11/0` at rank five. Keyword search returned the conclusion
  at `13/0` first. Both locations identify CJFA and explain the comparison.
  Only hybrid received credit under the fixed labels.
- For paper `1611.04798`, question `897ba53ef44f658c128125edd26abf605060fb13`
  asks about commonly used translation pairs. Keyword search returned the
  annotated paragraph `8/0` at rank five. Hybrid omitted it. Both first
  returned `9/2`, which describes German–French evaluation. Whether that
  answers the precise question depends on whether English–German is required
  or is just an example. A citation should name the pair the source establishes.
- For paper `1910.07601`, question `b80a3fbeb49a8968e149955bdcf199556478eeff`
  asks for a state-of-the-art comparison. The annotator marked it unanswerable.
  Hybrid returned `11/0` first. It compares the paper's models with its
  baseline. Citing that comparison as a result against the state of the art
  would change the comparator.

The counts measure recovery of known evidence. Unmarked alternatives can
also answer a question. Neither dataset provides a Sciencebot-generated claim
with a verified PDF page citation. The run used dataset text and locators.
It did not exercise PDF conversion, page alignment, tables, multilingual
search, or full-text synthesis across multiple papers.

## Reproduction

Use the [retrieval script](evidence_retrieval.py) and [scorer](score_evidence_retrieval.py).
Download the [QASPER JSON](https://raw.githubusercontent.com/allenai/data-efficient-finetuning/main/data/qasper/qasper-dev-eval-v0.3.json)
and [SciFact archive](https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz).
The script checks their SHA-256 digests and reads the archive without unpacking
files. Use a local snapshot of [Qdrant's quantized BGE-small-en-v1.5](https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q/tree/aa8f8b060edb00e03bfdd08813a2949946c8ba55)
at the indicated revision. All inference runs locally.

The runs used Python 3.14.4, SQLite 3.46.1, FastEmbed 0.9.1, NumPy 2.5.5 and
ONNX Runtime 1.32.0 on an AMD Ryzen 9 9900X. FastEmbed used two CPU threads
and document batches of 32. With the snapshot tokenizer, seven QASPER
paragraphs and zero SciFact sentences exceeded the 512-token model window.
The keyword index used the full supplied text. The commands below take the
two dataset paths and the directory of the local model snapshot.

```sh
export HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=1
python3 experiments/evidence_retrieval.py qasper "$QASPER_JSON" "$BGE_SNAPSHOT" > /tmp/qasper-results.jsonl
python3 experiments/score_evidence_retrieval.py /tmp/qasper-results.jsonl
python3 experiments/evidence_retrieval.py scifact "$SCIFACT_ARCHIVE" "$BGE_SNAPSHOT" > /tmp/scifact-results.jsonl
python3 experiments/score_evidence_retrieval.py /tmp/scifact-results.jsonl
```
