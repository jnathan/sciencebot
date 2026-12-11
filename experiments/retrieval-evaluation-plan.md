# Evidence retrieval evaluation plan

Status: proposed. The first-version product includes RAG over locally stored
papers and source-linked passages. Whether embeddings are included by default
will be informed by this evaluation. This is distinct from discovery of papers
outside the local collection.

1. Select a documented corpus that reflects intended research domains and
   includes varied formats, paper lengths, negative findings and conflicting
   results. Preserve document versions, extraction outputs, page or section
   locations, access restrictions and known extraction failures.
2. Before inspecting system rankings, write representative questions and
   independently mark supporting and contradicting evidence spans, needed
   context and correct citations. Include exact terminology, paraphrases,
   multi-paper questions and questions without supporting evidence. Review
   judgments; record disagreement, corpus gaps and incomplete labeling.
3. Hold corpus, extraction, chunks, questions and context budget fixed while
   comparing keyword search and hybrid keyword-plus-embedding retrieval.
   Version models, index settings, fusion, and query handling. Separate
   development questions from held-out questions to avoid tuning to the test.
4. Report evidence recall at a fixed passage or token budget, complete-evidence
   coverage for multi-span questions, contradictory-evidence recall, and
   no-evidence behavior. Manually inspect passage context, citation location
   and support for claims; retrieval of the correct paper is not proof that a
   particular passage supports an answer.
5. Measure extraction and indexing time, CPU/memory/storage, embedding costs,
   per-query latency, model input and output usage, and end-to-end quality for
   both cold and reused indexes. Separate one-time and marginal costs; account
   for calls and retrieval failures. Use approved budgets for billable tests.

Choose or defer embeddings based on the observed quality/cost tradeoff on the
held-out set, with sample size and uncertainty reported. No universal threshold
or representative evaluation dataset has yet been agreed. The smoke experiment
is an engineering check, not this evaluation.

## Fixed QASPER comparison

Recorded before inspecting rankings. Use every paper and question in Allen AI's
QASPER dev-eval v0.3 file (SHA-256
`c235e35c3b6bfee06805cd5ecf421ad2ca73ef8ad44739cd2cc8a862e006176b`).
The primary task is finding evidence within the paper the reader is asking
about. Use the supplied abstract and nonempty full-text paragraphs, in source
order. Keep the paragraph as the unit of retrieval and use a five-paragraph
budget. This tests ranking separately from PDF extraction.

- Compare SQLite FTS5 BM25 with the existing CPU BGE-small model and equal
  reciprocal-rank fusion (constant 60, up to 100 candidates from each list).
  Both systems get the same question and paragraphs. Break ties by source
  order. Keep the configuration fixed for this comparison.
- Preserve each annotator's evidence set separately. An eligible reference
  has an answer and at least one evidence paragraph, each matched uniquely in
  the supplied paper after whitespace normalization. Count excluded questions,
  unmappable references, and disagreement on answerability. A figure or table
  requiring visual evidence cannot be credited by retrieving a caption.
- Primary outcome is the fraction of eligible questions for which the top five
  contain a complete reference from at least one annotator. Also report best
  reference fraction recovered per question, full-set recovery when every
  eligible reference needs multiple paragraphs, and paired wins and losses.
  Estimate uncertainty for the paired difference by resampling whole papers.
- For questions all annotators marked unanswerable, count how often each
  ranker still returns candidates. Inspect concrete source locations for
  examples of a gain, a loss and an unanswerable question. Record index build
  time, retrieval latency and vector storage. This run does not generate an
  answer, verify PDF coordinates, or measure cross-paper contradiction.

Use the result to choose a prototype default for the tested search scope.
Keep collection-wide search and citation verification as separate decisions.
See the [QASPER paper](https://aclanthology.org/2021.naacl-main.365/) and
[Allen AI split description](https://github.com/allenai/data-efficient-finetuning#evaluation-data).

## Fixed SciFact comparison

Recorded before running either ranker on SciFact. Use all abstracts in the
original SciFact release and all development claims. The release archive's
SHA-256 is `11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be`.
Index each supplied abstract sentence with its paper ID and sentence number.
Query the full collection with only the claim text. Use the same BM25, BGE,
fusion and top-five settings as above. Fit no thresholds.

Report retrieval of a complete annotated sentence set, broken down by support
and contradiction. For claims with evidence in multiple papers, report
coverage of at least one complete rationale per labeled paper. Count claims
without labeled evidence and whether they still receive candidates. These
scores measure retrieval of published rationales. Verifying the scientific
claim, classifying stance, and deciding to abstain are separate operations.
Group related claims by shared cited paper when resampling the paired
difference. See [SciFact](https://github.com/allenai/scifact).
