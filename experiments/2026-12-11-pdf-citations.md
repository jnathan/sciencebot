# Can a retrieved passage be cited in the original PDF?

On December 11, 2026 UTC, keyword retrieval reached the reference page for
six of six questions across five papers. In three cases a top-five result
contained the evidence needed for the citation. The other three required
opening the table, equation or plot on that page.

## First pass

We used the five hash-pinned PDFs from the [paper-length pilot](2026-12-10-paper-lengths.md).
Before ranking, we inspected rendered original pages and wrote the first six
[questions, claims, reference pages and acceptance criteria](pdf_citation_cases.json).
The named paper and question were the only search inputs. We indexed the
Markdown for each layout region in a paper with SQLite FTS5 BM25. Each query
used an OR of its quoted alphanumeric terms. Source order broke ties. There
was no neighboring context in this pass. The five PDFs yielded 133 pages
and 1,727 regions.

For each of the five returned regions, the [runner](pdf_citations.py) saved
the PDF hash, physical page (starting at 1), region index, rectangle and
extracted text. It reopened the PDF, checked its hash and rendered the exact
rectangle with Poppler. The same agent checked all 30 crops against the
prewritten criteria. A different passage could earn credit if it contained
the required evidence. For the equation and chart questions, the criteria
explicitly required seeing the formula or the plotted curves.

| Question | Reference page (first rank on page) | First crop sufficient for the citation |
| --- | --- | --- |
| Translation bottleneck | Bahdanau et al., p. 1 (1) | Rank 1, box 11. The paragraph connects compression to difficulty with long inputs and preserves the authors’ qualification. |
| BERT mask replacement | BERT, p. 4 (1) | Rank 1, box 4. The right-column paragraph distinguishes the 15% selected for prediction from the 80% of selected positions replaced by the mask token. |
| GPT-3 few-shot updates | GPT-3, p. 1 (4) | Rank 4, box 5. The abstract explicitly gives both the text demonstrations and the absence of gradient updates across tasks. Earlier results describe terminology or particular examples. |
| Transformer training cost | Transformer, p. 8 (1) | No complete crop. Rank 1 discusses training and rank 2 gives the table caption. Neither contains the base row and its FLOP value. |
| Scaled dot-product attention | Transformer, p. 4 (1) | No formula crop. Rank 3 explains the calculation in words and would support a prose citation for the scaling rule. |
| ResNet test-error curves | ResNet, p. 1 (1) | No plot crop. Rank 1 gives the caption and its interpretation. Verifying the endpoints requires the plotted lines, labels and axis. |

Two of six first results and three of six top-five lists contained a sufficient
region. The extracted text also preserved the required details in all three
successful prose cases.

## Testing a way to recover the visual evidence

After reviewing the misses, we tried a rule that uses the first keyword
result. When a question explicitly names a table, equation or figure, also
return one table, formula or picture region respectively on that page.
Choose the region whose center is nearest the first result’s center.
The rule uses neither the reference page nor the object number. This adds
one inspected candidate to the original five. A reviewer still checks the
crop and any caption or definition needed to interpret it.

| Visual citation | Physical page and rectangle in PDF points (left, top, right, bottom) | Finding from the original and its Markdown |
| --- | --- | --- |
| Transformer, Table 2 | p. 8, (136, 98, 476, 241) | The original shows **3.3 × 10¹⁸ FLOPs** in the base row. The big row shows **2.3 × 10¹⁹**. Markdown splits both the shared cost header and the base coefficient/exponent across cells. The rank-2 caption identifies the table. |
| Transformer, Eq. (1) | p. 4, (219, 465, 505, 491) | The crop shows the transposed key matrix and the square-root denominator inside softmax. The formula’s Markdown moves the denominator onto another line and loses the fraction structure. Rank 3 supplies the key-dimension definition. |
| ResNet, Fig. 1 | p. 1, (308, 224, 546, 303) | The right panel shows the 56-layer curve ending above the 20-layer curve. The rank-1 caption identifies the plain networks and CIFAR-10. Markdown has axis and depth labels but loses the curves. |

Two deliberately false claims were checked by the reviewer. The Transformer
table contradicts assigning the big model’s cost to the base model. The BERT
paragraph contradicts assigning the 80% replacement rate to all input
positions. Both errors would survive a check of paper and page alone.

### Two questions about different panels of the same figure

The extra region recovered the visual evidence in all three original misses.
We then kept the rule fixed and tested two questions about Transformer Fig. 2,
where one caption describes two adjacent diagrams. Both queries ranked that
caption first. Neither top-five list included the requested panel. The rule
returned the same right-hand panel on p. 4, (346, 82, 468, 268), for both
questions. Its Markdown was empty.

- **Right panel, pass.** The crop shows the arrow from Concat to Linear.
- **Left panel, fail.** The crop shows neither the optional mask nor its
  connection to SoftMax. Opening p. 4 and inspecting (174, 94, 240, 222)
  verified the claim separately. That manual correction earns no retrieval
  credit.

For the next test, resolve a figure reference to its caption and panel,
preserve the candidates when the caption refers to several panels, and
check the selected panel against the claim. Use previously unseen figures
with shared captions before making this a default.

## Reproduction

Use Python 3.14.4, PyMuPDF and its layout converter 2.2, SQLite 3.46.1
with FTS5, and Poppler 26.01.0 (`pdftoppm` on PATH). Extraction runs
locally with OCR disabled. No model API calls were made. Pass the five PDFs
listed in the [corpus manifest](pdf_citation_cases.json), in any order, and a
new output directory whose parent exists.

```sh
python3 experiments/pdf_citations.py /tmp/citation-review \
  /tmp/sciencebot-paper-1706.03762.pdf /tmp/sciencebot-calibration/*.pdf
```

The output contains `citations.json` and PNG crops named by question and rank
or by question and `visual`. To inspect a citation, match the paper SHA-256,
open its physical page, and compare the region with the case criteria. The
coordinates use the top-left origin, x increasing rightward and y downward.
This corpus has unrotated pages with coincident crop and media boxes. A
readable copy with a changed hash was rejected before results were published.
Across all eight questions, the 40 keyword crops and five added visual crops
were pixel-identical to the same rectangles cut from separate full-page
Poppler renders at 144 DPI. Rerunning reproduced all six initial ranked lists,
including their Markdown and rectangles.

This was a diagnostic with previously studied, digitally generated
machine-learning PDFs, project-authored questions and one reviewer. The
figures above measure this configuration on these cases. Scanned pages,
rotated pages, tables spanning pages, independent judgments and autonomous
claim verification remain untested.
