# Matching shared captions to individual panels

## Evaluation protocol

Use the v1 arXiv PDFs of the GAN, auto-encoding variational Bayes,
GW150914 discovery, batch normalization, and neural style papers. These
paper IDs are outside the earlier Sciencebot PDF experiments. In each
paper, take the first numbered figure in document order whose shared
caption distinguishes at least two individually identifiable panels by
letter or position. Test the first two such panels in caption order. Record
papers without an eligible figure. Keep difficult figures and failed
extractions in the results. Record panel descriptions and reference regions
from the original pages before running the matcher.

The input is a paper, figure number, and panel cue from its caption. Search
the paper for the numbered caption. Compare a single picture selected by
proximity to that caption against a locator that uses the cue, picture
geometry and printed panel labels. Preserve the candidate regions when the
cue cannot be resolved. Neither system receives the reference page, panel
boxes or visual review notes. Inspect outputs rendered from the original PDF.

Count an exact panel only when the caption is correctly located, the crop
shows the evidence described by the caption, the crop covers at least 80%
of the annotated target area, and it includes at most 20% of the area of
each annotated sibling panel. Report exact, wrong/broad, and unresolved
outcomes separately. Also report whether both requested panels of a figure
are correctly assigned. An entire composite figure cannot earn two panel
hits. Test an absent figure and an absent panel cue separately.

## Results

Run on December 11, 2026 UTC. The numbered caption was correct for **5/5
figures**. The nearest-picture baseline provided **0/10** exact panel
citations. The panel-aware locator provided **4/10**. It returned two
incomplete crops and left four queries unresolved. Both sibling panels
were correct for two of the five figures.

| Original PDF | Requested panels in caption order | Nearest picture | Panel-aware result checked against the PDF |
| --- | --- | --- | --- |
| [Generative Adversarial Nets](https://arxiv.org/pdf/1406.2661v1), Fig. 1, p. 3 | (a) initial adversarial pair, (b) updated discriminator | Whole four-panel figure twice | **2/2.** The printed markers divided a single picture into two distinct crops. Each showed the correct curve and sample mapping, covered 100% of its target and included 0% of the other panels. |
| [Auto-Encoding Variational Bayes](https://arxiv.org/pdf/1312.6114v1), Fig. 3, p. 8 | (a) Frey face manifold, (b) handwritten digit manifold | Both crops came from Fig. 4 below the caption | **2/2.** The two subcaptions aligned with different picture boxes. Target coverage was 98.1% and 99.5%, with 0% sibling overlap. |
| [Observation of Gravitational Waves from a Binary Black Hole Merger](https://arxiv.org/pdf/1602.03837v1), Fig. 1, p. 2 | Top left, Hanford strain. Top right, Livingston with the shifted Hanford trace | Entire eight-panel figure twice | **0/2, both unresolved.** The extractor produced a single picture. The locator could not distinguish rows or columns. |
| [Batch Normalization](https://arxiv.org/pdf/1502.03167v1), Fig. 1, p. 6 | (a) accuracy with and without normalization, (b) activation percentiles without normalization | Whole three-panel figure twice | **0/2, both cropped incorrectly.** Midpoints between letter labels clipped the plots. The (a) crop covered 84.2%, yet clipped the end of the traces, the final tick and the legend. The (b) crop covered 72.2% and cut off the end of the curves. |
| [A Neural Algorithm of Artistic Style](https://arxiv.org/pdf/1508.06576v1), Fig. 1, p. 3 | Content reconstructions (a) and (b), each with its enlarged detail | Entire network and both reconstruction groups twice | **0/2, both unresolved.** The original reuses a–e for the style and content groups. The picture contained no native PDF words from which to read either group or panel label. |

The area thresholds alone passed five crops. Reviewing the required visual
evidence rejected the first Batch Normalization crop. The full reference
rectangles, sibling boxes and evidence criteria are in the
[case manifest](caption_panel_cases.json). One agent made the annotations and
reviewed the crops side by side. The two VAE panels use the authors’ attached
subcaptions. Fig. 1 has no letter or position cues and the Fig. 2 caption
explicitly identifies only the right plot.

### Negative controls

Both methods returned no crop for nonexistent Fig. 999 in every paper. For
nonexistent panel (z) of each real figure, proximity returned a picture in
5/5 papers. The panel-aware locator abstained in 4/5. In the GAN figure it
mistook the variable *z* beside the sample mapping for a panel label and
returned the whole figure. A citation checker should require evidence that
a letter belongs to the caption’s panel sequence before accepting it.

## What the matcher received

The [runner](caption_panels.py) searches native PDF text across the paper for
a unique line beginning with the numbered caption. The baseline reuses the
previous experiment’s nearest-picture rule with that caption as its anchor.
The panel-aware version groups picture regions above the caption, considers
native panel labels, aligns labels to separate pictures when possible, and
uses midpoints between consecutive labels to divide merged pictures. A
group-qualified letter also requires a nearby matching group heading. A
positional cue requires distinguishable picture rows and columns. It
returns the associated candidates for review when it cannot choose.

The only identifying inputs are the paper, figure number and explicit panel
cue. This tests how a reference such as “Fig. 1(b)” or “top row, left” resolves
to a PDF region. Finding a figure from a free-text scientific question is a
separate task. No gold rectangles or reference page enter prediction. All
cases were retained. The same agent saw the reference pages while designing
the rule and froze the matcher before its first scored run.
This small sample represents three machine-learning methods, one image
synthesis paper and one observational physics paper. All five PDFs were new
to the project's recorded PDF experiments. Model pretraining exposure is
unknown.

## Reproduction

Use Python 3.14.4, PyMuPDF and its layout converter 2.2, and Poppler 26.01.0.
OCR was disabled. Download the five linked PDFs from arXiv into one
directory, using the versioned IDs as filenames (for example,
`1406.2661v1.pdf`). The runner verifies their SHA-256 digests. Supply a
new directory for results.

```sh
python3 experiments/caption_panels.py "$PDF_DIRECTORY" "$REVIEW_DIRECTORY"
```

`results.json` records the caption, candidate and selected rectangles,
reason, overlap measurements and controls for each paper. PNG filenames
identify the paper, cue and method. Review each pair against its reference
crop and the manifest’s evidence requirement. The automated score reports
geometry only. A second run produced byte-identical results and all 26
PNG crops. Poppler emitted path warnings for the GAN PDF but produced
readable crops for every requested region. No paid model calls were used.

A future panel-citation experiment should test boundaries from the rendered figure,
including layouts with unequal plots, and validate printed labels against
the caption. It should include raster-only and multirow figures and keep the
missing-panel control.
