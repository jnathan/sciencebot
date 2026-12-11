# Preliminary paper-length experiment

Run 2026-12-10. Five well-known machine-learning preprints were selected
conveniently to include a longer paper; they are not a random or representative
sample. All PDFs were downloaded from arXiv into temporary storage. No model
API calls were made. This measures the extracted full PDF text, including
references and appendices, rather than the text Sciencebot would necessarily
send to a model. There was no prospective cost prediction or ground-truth
extraction-quality evaluation.

| arXiv paper | PDF pages | Characters | Whitespace words | o200k_base tokens | PDF SHA-256 |
| --- | ---: | ---: | ---: | ---: | --- |
| [1706.03762](https://arxiv.org/abs/1706.03762) | 15 | 58,953 | 6,167 | 10,765 | `bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697` |
| [1810.04805](https://arxiv.org/abs/1810.04805) | 16 | 94,149 | 10,195 | 18,414 | `5692a5514787a8c6727b4ff3b726a3385798bc68e12138d1d4af83947e2acf6e` |
| [1409.0473](https://arxiv.org/abs/1409.0473) | 15 | 66,127 | 8,511 | 13,690 | `84801c8410da51b449d379d2fa4939a416123f2c93991077a680f863026022a7` |
| [1512.03385](https://arxiv.org/abs/1512.03385) | 12 | 98,004 | 9,836 | 18,791 | `1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a` |
| [2005.14165](https://arxiv.org/abs/2005.14165) | 75 | 278,994 | 38,347 | 66,924 | `97fd272f1fdfc18677462d0292f5fbf26ca86b4d1b485c2dba03269b643a0e83` |

Procedure: Poppler `pdftotext` 26.01.0 using `-layout` and `pdfinfo`,
Python 3.14, and tiktoken 0.14.0 `o200k_base`. The script
[`paper_lengths.py`](paper_lengths.py) counts the extracted UTF-8 text, including
whitespace and form feeds. All five extracted strings had zero Unicode
replacement characters; this does not establish extraction fidelity. The first
page of 2005.14165 was inspected for readable title and abstract only. Full
reading order, figures, equations, tables and passage coordinates were not
evaluated. The exact tokenizer is not a guarantee of counts for a particular
model or a complete API request; message framing, tools, images, context reuse,
output and caching can change usage.

To repeat, install tiktoken 0.14.0 separately, obtain the exact PDFs (confirm
their hashes), and run `python3 experiments/paper_lengths.py PDF...`. First use
of the encoding may require a download. PDFs and tokenizer dependencies are
not stored in the repository. PDF revisions, Poppler versions and tokenizers
may affect results.

The observed range was 10,765–66,924 tokens (about 6.2-fold); the median was
18,414. The 75-page paper accounts for 66,924 of 128,584 tokens (52.0%).
These figures illustrate the importance of document size and outliers; they do
not justify general estimates, uncertainty weights, confidence intervals, or a
cost forecast. A useful next experiment would sample a defined literature
search across domains and formats, predict before measuring, assess extraction
quality, and then compare projected vs actual usage for a specified workflow.
