# AI Gateway streaming characterization

Run 2026-12-15 UTC with [`gateway_streaming_probe.py`](gateway_streaming_probe.py)
against Vercel AI Gateway's `/v1/chat/completions`, authorized by the operator
with a $0.25 cap. Four streamed requests with synthetic prompts, provider
pinned to `openai`, no retries. Total charge: **$0.00151195**, all settled.

```
Probe           Model         Headers  First    Longest  Billed      Lookup
                              and ID   content  silence  (USD)       ready after
fast            gpt-4o-mini    2.5 s    2.5 s   <0.1 s   0.00000480   6-14 s
reasoning       gpt-6-luna     0.7 s    2.0 s    1.3 s   0.00013670   6-14 s
long_reasoning  gpt-6-luna     0.5 s   13.0 s    5.8 s   0.00087710   6-14 s
abort           gpt-4o-mini    0.5 s    0.5 s      -     0.00049335  14-30 s
```

"Lookup ready after" is the polling interval in which `/v1/generation` first
returned the record, excluding request time. The polls before it returned 404.

## Findings

1. **The generation ID arrives early.** It was in the first data chunk of all
   four streams, in the form `/v1/generation` accepts. The response also has
   an `x-generation-id` header, seen with the same value in the one run whose
   headers were inspected. With the reasoning model, the ID came before any
   reasoning or content.
2. **Silence while reasoning.** No keepalive comments were seen. The longest
   silence was 5.8 s, at the start of 1,734 reasoning tokens; reasoning chunks
   then arrived before the answer. The whole call took 13 s, so this does not
   show what happens during minutes of reasoning, or whether a keepalive
   starts after a longer silence.
3. **Usage and cost arrive in the last data chunk** of completed streams, with
   `stream_options.include_usage` set. The stated cost equalled the
   `/v1/generation` cost in all three.
4. **`/v1/generation` covers streamed and aborted calls, with a delay.** An
   early 404 means "not recorded yet", not "no charge".
5. **Aborting did not stop generation or billing.** The client closed the
   connection after the first content chunk, at 0.5 s. The gateway recorded
   9.3 s of generation, 817 completion tokens, `finish_reason: stop`, and
   billed all of it. The generation record has no output text, so the result
   was paid for and lost.

A first connection, for the free model listing, was reset during the TLS
handshake. It carried no request, and later connections worked.

## Limits

One run per case, on two models from one provider. Other annotator providers
may differ, especially in abort billing and reasoning output. Upstream retries
by the gateway were not tested. The gateway's CORS headers list
`idempotency-key` and `ai-reporting-tags`; that does not show what either
does, and neither was tested.

## Repeat

With `AI_GATEWAY_API_KEY` set, from `experiments/`:

```
python3 -B gateway_streaming_probe.py run OUTPUT_DIR \
    --reasoning-model openai/gpt-6-luna --cap 0.25
```
