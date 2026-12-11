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
