# Quality-first operation

The scheduled and manually dispatched Actions delivery path is in scope. Legacy
Cloud Run deployments are not controlled by an Actions flag. Do not deploy
those services or link billing. No local inference server is required by CI.

## Before a controlled run

Keep `ENABLE_VALIDATED_PRODUCTION` unset. Use a dedicated **unbilled staging
project**, not a second key on the production project. Block billable Actions
overages and storage; use standard included runners. Set `STAGING_GEMINI_API_KEY`
as an Actions secret. Never paste the key into a workflow variable or a log.
The staging worker uses the existing state encryption secret to persist **only**
its quota ledger and success marker; it never checkpoints its episode cursor.

Set `STAGING_QUOTA_OBSERVATION` (and later `PRODUCTION_QUOTA_OBSERVATION`)
as JSON repository variables. An operator or trusted monitoring integration
must supply real values from the project. The following is a **deliberately
invalid template**. Repeat the model object for each of the three models.
Alternatively run `python3 scripts/quota_observation.py staging` in a local
terminal for a guided form (`production` for the production project). It
has no network access and outputs the JSON variable, never the key.
`remaining` is a conservative remaining daily request count, **not peak use**.
`max_input_tokens` bounds a single input, including multimodal media; reserve
a conservative upper bound, not an average. Times must include a UTC offset.

```json
{
  "environment": "staging",
  "source": "Google AI Studio",
  "billing": "unbilled",
  "dedicated_project": true,
  "no_paid_overages": true,
  "verified_at": null,
  "key_sha256": null,
  "models": {
    "gemini-3.8-flash": {"free": true, "rpm": null, "rpd": null, "tpm": null, "remaining": null, "max_input_tokens": null},
    "gemini-3.5-flash-lite": {},
    "gemini-3.8-flash-tts": {}
  }
}
```

Use the SHA-256 of the exact UTF-8 key bytes without a trailing newline.
This binds an observation to a key; it is **not** independent billing
verification. Check [active limits](https://aistudio.google.com/rate-limit)
and [Google's definitions](https://ai.google.dev/gemini-api/docs/rate-limits).
If today's usage or unbilled status is unknown, leave the observation unset.
Refresh after each midnight Pacific; no automatic assumption of a full refill.
Updating remaining capacity within a day conservatively also subtracts the
worker's recorded use. Shared use outside this worker invalidates the forecast.

The production planner claims one daily IST invocation under Actions concurrency.
It starts at A (Reel + separate Short, 16/22/6), then B (one documentary,
10/18/10). A date change never advances the bundle. All its publication IDs
must be confirmed. Pre-existing pending deliveries drain before cycle activation.
Reservations estimate calls, not
confirmed provider consumption. Model columns below: creative Flash,
structured Lite, approved expressive TTS. Budgets are **planning estimates**.

| Format | Flash | Lite | TTS |
| --- | ---: | ---: | ---: |
| Reel | 7 | 10 | 3 |
| Short | 9 | 12 | 3 |
| Documentary | 10 | 18 | 10 |
| Staging total across quota windows (not a single reservation) | 26 | 40 | 16 |

`TTS_RECOVERY_HEADROOM` (default/minimum 1) is held out of the daily
production balance, not treated as a provider limit. Day A is admitted together.
Day B may reserve a smaller positive speech tranche; no partial film is
published. On a normal quota stop, a separate 14-day artifact carries the
approved draft, hash-named source media, pinned voice/model and synthesized
chapters. The encrypted journal records the artifact only after successful
upload. An unavailable required artifact stops recovery. A hard runner loss
before artifact upload can lose work since the last checkpoint. Completed
final exports and platform receipts remain separate from work artifacts.

The job tracks approved inventory against targets of 5-7 Reels, 5 Shorts and 2
documentaries. Within a slot the lowest relative inventory is served first.
It does not pre-generate unpublished future episodes, advance the series
cursor before a publishing receipt, or launch extra jobs to fill buffers.
Three unsuccessful non-quota invocations hold the slot for operator review.
Reconcile uncertain uploads with the platform before any manual recovery;
do not reset receipts. Current-day observation and same-revision staging
approval rules still apply. Independent frozen-asset publication does not
require a fresh **generation** allowance.

Staging first reserves the Reel and Short together (16/22/6 plus speech
headroom). Only after both are approved does a new Pacific quota day admit
the documentary (10/18 plus a positive speech tranche after headroom).
Approved formats are tied to the SHA, stage worker, artifact and media hash.
An incomplete documentary resumes from its staging-only work artifact.
Do not lower estimates, change the voice or rotate keys to force admission.
Retryable starts and pronunciation pickups also consume reservations; failed
requests are never refunded. A crash leaves the balance conservative until
lease expiry. The Actions concurrency group and non-force encrypted Git push
protect this repository's worker; this is not a cross-repository quota broker.

Dispatch on main with dry run checked, **only after verification**. One
admitted attempt per SHA per Pacific day; after `STAGING INCOMPLETE`, refresh
the staging observation after reset and start a NEW dry run on the same SHA.
Stop after `STAGING COMPLETE`. Check each run's artifacts, listen to
Tamil/English, inspect subtitle sync and the job summary.
Only then set `ENABLE_VALIDATED_PRODUCTION=true`; Git also must contain an
encrypted staging success marker for the current SHA. A green push check
or an admission delay is not that marker.

## Benchmark and acceptance

Creative, final audiovisual and final SEO review stay on the previous Flash
route. No alternative voice, local model or Lite creative writer has passed
acceptance. For each format, generate original samples against identical
briefs/evidence with the reference and candidate under a verified quota.
`python scripts/blind_benchmark.py reference.txt candidate.txt brief.txt NEW_DIR`
shuffles labels. Give a fluent Tamil-English judge only the brief, A/B texts
and judge form, not the private key. Record scene-specific observations, scores
and vetoes before unblinding. Repeat across horror, sentimental, factual and
documentary material. A factual or continuity veto fails regardless of average.
Audio candidates require separate blind listening and recorded-caption checks;
text scores alone cannot qualify a voice. No benchmark auto-enables a model.

Not yet validated: provider-backed quotas, all-format E2E, human voice parity,
project billing telemetry, provider-measured tokens, future episode buffers,
or cross-host operation outside Actions concurrency. Keep production held.
