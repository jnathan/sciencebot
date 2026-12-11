# PDF-to-Markdown pilot

Run 2026-12-10 on the same five PDFs, hashes and ten questions as the
[length](2026-12-10-paper-lengths.md) and
[retrieval](2026-12-10-retrieval-evaluation.md) experiments. This is an
exploratory comparison of one configuration on a small nonrepresentative
machine-learning corpus, not a comprehensive extraction or evidence benchmark.

## Extraction

Compared Poppler 26.01.0 `pdftotext -layout` with PyMuPDF 2.2's
`pymupdf4llm.to_markdown(page_chunks=True, use_ocr=False)` locally. Markdown
pages and dependencies were kept under `/tmp`; no external processing or model
API calls occurred. The extraction script is [pdf_markdown.py](pdf_markdown.py).
Conversion returned all 133 pages. In one run, conversion times were 2.40,
2.53, 1.84, 2.71 and 13.93 seconds respectively for 1706.03762, 1810.04805,
1409.0473, 1512.03385 and 2005.14165, about 23.4 seconds total. The prior
Poppler run took 0.34 seconds for all five, including process startup, measured
separately; these single-run timings are not a controlled performance benchmark.
The machine reported AMD Ryzen 9 9900X; available CPU resources and parallelism
may differ across environments. OCR and scanned PDFs were not tested.

Observed spot checks:

- On BERT PDF page 1, Poppler's layout-preserving text interleaves two columns;
  Markdown groups the abstract and introduction into readable paragraphs.
- On ResNet page 1, Markdown separates abstract and body substantially better,
  but a fragment of the body appears as a spurious heading after the figure.
- On BERT page 4, Markdown separates columns but places section headings after
  the corresponding content in the output. Reading order is not uniformly fixed.
- On Transformer page 8, visual inspection of the source PDF showed the table's
  shared training-cost value `3.3 × 10^18` in one cell. The Markdown table split
  the coefficient and exponent into separate cells and split `BLEU` across
  headers. Both formats need table and numeric verification against the PDF.
  The output also adds Markdown/HTML formatting and changes some hyphenation.

The script stores page numbers and text, not bounding boxes or a structured
document; page provenance is available for this experiment, but finer evidence
locations and reliable handling of images, equations and tables are untested.
PyMuPDF is AGPL-3.0 or commercially licensed according to its
[project documentation](https://pymupdf.io/blog/open-source-all-the-way-down-pymupdf4llm-goes-fully-agpl);
this temporary experiment does not select a production dependency.

## Retrieval check

[compare_pdf_markdown.py](compare_pdf_markdown.py) repeats keyword and hybrid
retrieval for both extractions, with the same parameters as the earlier test:
page-bounded, non-overlapping blocks of 160 whitespace words, SQLite FTS5
BM25, CPU FastEmbed BGE-small embeddings and rank fusion. Markdown syntax was
retained, so extraction, formatting and chunk boundaries all vary together.
The model revision and exact test questions are in the earlier report and
`retrieval_cases.json`. Existing labels identified source chunks in the text
pipeline; since chunk boundaries differ, they were mapped only to paper and
page here. A hit means *any* retrieved chunk came from the marked page, not
that it contains the evidence. Alternative supporting pages were not counted.

| Pipeline | Keyword marked-page hits | Hybrid marked-page hits |
| --- | ---: | ---: |
| Poppler text | 10/12 | 10/12 |
| PyMuPDF Markdown | 11/12 | 11/12 |

The extra marked page in Markdown was BERT page 2 on `bert_objective`; neither
pipeline returned the marked Transformer page 1 in the top five for the
multi-paper `contrast` question, although the earlier spot check found an
alternative relevant Transformer passage on page 2. These counts do not measure
evidence recall, citation correctness, or whether Markdown caused an improvement.
The modified content may affect either search approach. Embedding 531 Poppler
chunks took 40.0 seconds and 514 Markdown chunks took 57.0 seconds in this one
run, excluding model load; different input content and uncontrolled conditions
preclude attributing the difference to a single factor.

Next evaluate independently labeled spans and tables against the actual PDFs,
compare multiple extractors with held-out questions, and test evidence/citation
quality. Preserve original PDFs and structured provenance; do not assume a
Markdown conversion is faithful or adopt an extractor based on this pilot.
