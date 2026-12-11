# Cost estimate replay

## Protocol fixed before scoring

Use four published AstaBench task/configuration pairs from three public result
summaries. Use the listed order of samples within each file as the source
identifier. Keep the complete submissions, including costly and zero-dollar
records. Compare like workflows and models within each task. The outcome is
the benchmark's historical per-sample model cost in USD. Each sample represents
one requested literature task. These totals can cover multiple calls and
models. They do not establish an invoice or total infrastructure cost.

1. Within each task, put records in SHA-256 order using the seed, task name and
   source index. Reserve the first 20 slots for possible pilots. Use all later
   slots as a common holdout. Test nested pilot sizes of 3, 5, 10, and 20.
   Treat missing costs as unknown. Report zero-cost records and missing usage,
   and keep them distinguishable from measured positive costs.
2. Estimate remaining cost as the number of remaining tasks times observed
   dollars per comparable task. Use the pilot minimum, arithmetic mean, and
   maximum for low, base, and high unit cost. These test choices give a
   deliberately simple baseline. At a planning checkpoint add completed pilot
   cost once. Score predictions on held-out work separately so known cost
   cannot dilute the forecast error.
3. For seed 0, report the ten-run pilot spend, per-task low/base/high, held-out
   count below and above range, per-task mean absolute error, and signed
   percentage error on total held-out spend. Repeat with seeds 0 through 99
   to check sensitivity to the choice of pilot. Compare pilot sizes by mean
   absolute percentage error on the held-out total and fraction of individual
   records inside the range. Weight the four workflows equally. These re-splits
   reuse the same records. They do not measure 100 independent deployments.
4. Separately test a Sciencebot workload driver on all 141 QASPER dev-eval
   papers. One paper and its predefined questions form a workload. Construct
   one answer-request text per question with a fixed instruction, title,
   question, and up to five BM25 paragraphs. Count the actual assembled text
   locally with o200k_base. Compare two estimates on the same papers, using
   the same split rule and ten-paper pilot. One uses tokens per paper. One
   multiplies the known question count by pilot tokens per question. For the
   second, use the minimum/maximum per-paper tokens per question for the
   scenarios and total pilot tokens divided by total pilot questions for the
   base. Report total error, per-paper absolute error and range misses.
   This stage measures input text only. The published cost replay separately
   exercises variability in the cost of complete benchmark tasks.

The split, scenarios, metrics, and workload definition above were written
before inspecting held-out cost or token outcomes. The earlier Sciencebot
retrieval experiments had already used QASPER for ranking evaluation.

## Results

Run on 2026-12-11 UTC, using the retrieval code at `382f022`. The four AstaBench
tasks contain 542 records. In the primary split, 40 records formed the pilots,
462 were scored, and 40 were reserved so the 20-run pilots could use the same
holdouts. Dollars below are historical model costs reported by the benchmark.

| Task | Holdout | 10-run pilot cost | Low / base / high USD per run | Forecast for holdout | Published holdout cost | Total error | Runs below / above | Mean absolute error per run |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| Cross-paper table synthesis | 80 | $3.61 | 0.064 / 0.361 / 0.816 | $28.87 | $27.41 | +5.3% | 0 / 2 | $0.140 |
| ScholarQA literature synthesis | 80 | $21.80 | 0.745 / 2.180 / 4.468 | $174.37 | $237.30 | −26.5% | 9 / 17 | $1.600 |
| Paper finding | 247 | $0.80 | 0.010 / 0.080 / 0.142 | $19.76 | $15.28 | +29.3% | 51 / 5 | $0.040 |
| LitQA2 full-text search | 55 | $1.10 | 0 / 0.110 / 0.135 | $6.04 | $6.04 | −0.08% | 0 / 6 | $0.023 |

The ten ScholarQA pilot runs averaged $2.18 each. Seventeen of the 80 held-out runs
exceeded even the pilot maximum of $4.47. The base forecast fell $62.93
short on that workload. Including the ten completed pilot runs brings the
checkpoint base to $196.16. The recorded total for the same scope was $259.09.

Two LitQA2 records reported $0 with an empty usage list. Their incurred cost
and completion status are unknown. One fell in the ten-run pilot and the
other in the holdout. Omitting both while preserving the split changes the
base forecast from $6.04 for 55 runs to $6.59 for the 54 with recorded usage.
The signed error rises to +9.0%, and 17 of 54 fall below the revised low
scenario. All four submissions have a numeric cost field for every sample.
Sample-level success and retry counts are unavailable in these summaries.

### Sensitivity to pilot size

Each row averages the four workflows equally across 100 deterministic splits.
The error column takes the absolute value of the error on each holdout
total before averaging, so overestimates cannot cancel underestimates.

| Pilot runs per workflow | Mean historical pilot cost | Mean absolute error on holdout total | Individual runs within low–high |
| ---: | ---: | ---: | ---: |
| 3 | $2.60 | 25.3% | 50.2% |
| 5 | $4.19 | 20.5% | 67.2% |
| 10 | $8.34 | 14.8% | 81.4% |
| 20 | $17.02 | 10.7% | 90.3% |

Going from 10 to 20 historical runs roughly doubled the pilot cost for about
a four percentage-point improvement in average absolute total error.
Some increase in individual coverage follows from taking extrema
over more observations. These percentages describe four specific historical
configurations. Their ranges have no established coverage on new objectives.

### Known question count as a workload driver

One QASPER answer request reuses the title and the retrieved passages for
each question. The primary pilot contained 10 papers with 41 questions and
30,777 input tokens. The 121 held-out papers had 423 questions and required
284,900 input tokens for the assembled request text. The remaining ten
papers were reserved by the common split rule.

| Driver | Pilot low / base / high tokens per unit | Holdout base forecast | Total error | Mean absolute error per paper | Papers below / above |
| --- | --- | ---: | ---: | ---: | ---: |
| Papers | 1,176 / 3,078 / 7,136 | 372,402 | +30.7% | 1,206 | 24 / 1 |
| Known questions | 541 / 751 / 932 | 317,529 | +11.5% | 518 | 27 / 8 |

The known number of requests improved the base forecast while its narrower
range missed more papers. A follow-up check across the same 100 split seeds
gave mean absolute total errors of 14.4% by paper and 6.9% by question.
Mean absolute per-paper errors were 1,069 and 480 tokens respectively.
In an actual plan the question count can change as evidence is uncovered.
This test fixes that count and leaves model output, API framing, cache
discounts, visual inputs and tool use unmeasured.

### Dollar arithmetic and remaining validation

A retrospective arithmetic check reconstructed the public cost field for
all 540 records that have model usage, within $0.000000001 per record.
For this check the input/output rates per million tokens were $2/$8 for
GPT-4.1 and o3, $2.50/$10 for GPT-4o and $0.10/$0.40 for Gemini 2.0 Flash.
The calculation sums input and output charges for each model used by a run.
Reasoning tokens are already included in the reported output total. The
cache read and write fields were null in these summaries. These figures
reproduce the historical records and provide no price quote for a new job.
The two records with absent usage cannot be checked this way.

For the prototype, expose the number of planned requests wherever it is
known, show pilot spend alongside forecast improvement, and display
unreported usage separately. Choosing a pilot size still depends on its
cost and how similar the work is. The first Sciencebot workflow with metering
should save its forecast before execution and record per-stage calls, actual
input and output, retries, incomplete work, and attributable charges. That
paired record is still needed to test discovery through synthesis under the
operator's own configuration. No paid model calls were made for this replay.

## Reproduction

Download these public JSONs into one directory using the filenames below.
The runner checks SHA-256 before reading each dataset. The AstaBench results
are version 1.0.0 test submissions. The table and ScholarQA summaries each
contain one task. The Paper Finder summary contains the other two tasks.

- `sciencebot-asta-tables.json` — [Asta Table Synthesis, GPT-4.1](https://huggingface.co/datasets/allenai/asta-bench-results/resolve/main/1.0.0/test/aakanksha19_Asta_Table_Synthesis__GPT-4.1__2025-07-11T21-23-03.json).
- `sciencebot-asta-sqa.json` — [Asta Scholar QA, o3](https://huggingface.co/datasets/allenai/asta-bench-results/resolve/main/1.0.0/test/aps6992_Asta_Scholar_QA_2025-07-23T22-30-16.json).
- `sciencebot-asta-finder.json` — [Asta Paper Finder, GPT-4o and Gemini 2.0 Flash](https://huggingface.co/datasets/allenai/asta-bench-results/resolve/main/1.0.0/test/aryeh_tiktinsky_ai2_Asta_Paper_Finder_2025-08-07T19-03-14.json).
- `qasper-dev-eval-v0.3.json` — [Ai2 QASPER evaluation split](https://raw.githubusercontent.com/allenai/data-efficient-finetuning/main/data/qasper/qasper-dev-eval-v0.3.json). The [retrieval evaluation plan](retrieval-evaluation-plan.md) records the paper format and source hash.

The dollar replay uses the Python standard library. The optional input-text
replay also uses SQLite FTS5 and tiktoken with the o200k_base vocabulary.
The run used Python 3.14.4, SQLite 3.46.1 and tiktoken 0.14.0.
Run from the repository root with the downloaded files.

```sh
python3 experiments/cost_estimate_replay.py "$DATA_DIR" --qasper "$DATA_DIR/qasper-dev-eval-v0.3.json"
```

The JSON output includes pilot spend, all three pilot-plus-holdout forecasts,
and the held-out outcomes separately. The totals cover the selected pilot
and holdout only. Unused pilot slots incur no cost in this comparison.

## Prospective local validation

On December 11, 2026 UTC, a [local workload runner](cost_workload_validation.py)
saved a timestamped forecast before processing a held-out set of 121 QASPER
papers and 427 questions. A separate run checked that scope and linked its
observations to the SHA-256 of the saved forecast. The deterministic split used
10 pilot papers with 46 questions and left 10 papers reserved. The pilot's
minimum, weighted mean, and maximum workload per unit defined the low, base,
and high scenarios. Indexing scaled by papers. Retrieval and report preparation
scaled by the known question count.

| Stage and unit | Low / base / high | Observed | Base error |
| --- | ---: | ---: | ---: |
| Indexing, source text tokens | 104,786 / 488,937 / 813,846 | 587,852 | −16.8% |
| Retrieval, passages selected | 1,708 / 2,098 / 2,135 | 2,128 | −1.4% |
| Request preparation, assembled text tokens | 170,983 / 268,026 / 370,921 | 302,462 | −11.4% |
| Evidence report, serialized text tokens | 34,160 / 39,126 / 46,970 | 37,423 | +4.6% |
| Quote checks, matching source locators | 427 / 427 / 427 | 427 | 0.0% |

The experiment indexed published dataset text, selected passages with local
BM25, assembled request text, and produced an extractive report. The quote
check verified that each reported excerpt matched the dataset text at its
locator. It measured quote integrity only. QASPER supplied the papers and
questions in advance. The run made zero API calls and incurred zero API charges.
It recorded local CPU time without assigning a dollar cost to the host.

Use the SHA-256-pinned QASPER JSON and the SQLite and tiktoken environment
described above. Use a fresh directory for each forecast and observation pair.

```sh
python3 experiments/cost_workload_validation.py plan "$QASPER_JSON" "$LOCAL_RUN_DIR"
python3 experiments/cost_workload_validation.py run "$QASPER_JSON" "$LOCAL_RUN_DIR"
```

### Direct OpenAI validation

The operator approved a $0.05 cap for direct OpenAI validation. The
[live runner](cost_openai_validation.py) prepares two evidence assessments and
one synthesis from fixed public excerpts. It uses the GPT-5.4 mini snapshot and
explicit standard service tier. The public rates checked for this snapshot were
$0.75 for uncached input, $0.075 for cached input, and $4.50 for output per
million tokens. These rates provide a public-price forecast. Account billing
must still be verified. [Model and pricing](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)

The runner counts the complete text inputs using the free input-count endpoint,
saves each forecast, and reserves against the sum of uncached input plus the
maximum output per request. It records an attempt before dispatch and stops on
a failed request, incomplete result, missing usage, or a charge estimate outside
the reservation. It sends no automatic retries. The comparison distinguishes
the price derived from returned usage from a reconciled bill. [OpenAI token counting](https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens)

Before live dispatch, the saved local forecast was checked against the 121-paper
observation file. Its timestamp precedes observation, its hash matches the one
recorded with the observations, and the stage totals reproduce the table above.
Simulated API responses verified forecast-only mode, the successful comparison,
rejection above the cap, and dispatch stopping after a timeout or missing usage.

On December 11, 2026 UTC, the operator authorized sending the two excerpts
from `1906.08593:abstract` and `1909.09534:3/0` to `api.openai.com`. Both were
checked against the hash-pinned public QASPER file. OpenAI counted 99, 104, and
157 input tokens for the three stages. The saved base estimate was $0.001998,
and the maximum was $0.003726 under the $0.05 cap. The first model request
returned HTTP 429 at 05:48 UTC. The paid run stopped before the second and third
model requests. The original runner retained the status and request ID but
discarded the API error code, so the specific rate or billing limit is unknown.
The runner now surfaces a valid error code when available.

The authorized retry at 05:51 UTC carried forward the first attempt's
$0.00122625 reservation. This left $0.04877375 available from the original cap.
OpenAI counted all three inputs again. The first model request returned
`credit_balance_exhausted` (HTTP 429), so the run stopped before either remaining
model request. Both model attempts remain unreconciled, with $0.00245250 held
in total at that point.

The operator then raised the objective cap to $1.00. The retry at 05:52 UTC
carried both reservations forward and had $0.99754750 available. The maximum
forecast remained $0.003726. OpenAI counted all three inputs and returned
`credit_balance_exhausted` on the first model request. With all three model
attempts unreconciled, the total held is $0.00367875. The live comparison
requires available API credits and attributable billing records.
[OpenAI error codes](https://developers.openai.com/api/docs/guides/error-codes)

With a project-scoped OpenAI API key already in the environment, run in a new
directory. Omit `--dispatch` for a forecast that calls the token-count endpoint
only. Use a new directory for the paid run.

```sh
python3 experiments/cost_openai_validation.py "$LOCAL_RUN_DIR/observed.json" \
  "$LIVE_RUN_DIR" --approved-cap 0.05 --dispatch
```

To finish the live comparison, match the recorded usage and UTC run window to
the project's billing records. Use the Spend view, a Cost data export, or the
organization Costs API, which supports daily buckets and filters for project
and API key. An isolated key or project makes the daily charge attributable to
the experiment. If the bucket includes other activity, reconcile that activity
before assigning the charge. Preserve the attributable amount and any difference
from the usage-derived estimate. [OpenAI dashboard guidance](https://help.openai.com/en/articles/10478918-reviewing-api-usage-and-costs) · [Costs API](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/usage/methods/costs)
